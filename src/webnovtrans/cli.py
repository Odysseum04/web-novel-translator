"""Command-line front-end.

Nothing here contains translation logic: it parses arguments, builds the
components, plugs a progress bar on the event stream and prints results.  A
GUI would replace this module and reuse everything else unchanged.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Optional

from tqdm import tqdm

from . import __version__
from .cache import TranslationCache
from .config import AppConfig, apply_overrides, load_config
from .epub.container import EpubPackage
from .epub.documents import load_document
from .errors import ConfigError, WebNovTransError
from .events import (
    DocumentFinished, DocumentStarted, Event, JobFinished, JobStarted, Notice,
)
from .glossary import Glossary
from .job import JobSpec, TranslationJob
from .languages import language_code
from .pipeline import select_chapters
from .project import Project
from .providers import create_provider

logger = logging.getLogger("webnovtrans")

EXIT_OK, EXIT_ERROR, EXIT_PARTIAL, EXIT_INTERRUPTED = 0, 1, 2, 130


# -- output helpers ----------------------------------------------------------


class _TqdmHandler(logging.Handler):
    """Log through tqdm so messages do not break the progress bar."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            tqdm.write(self.format(record), file=sys.stderr)
        except Exception:  # noqa: BLE001
            self.handleError(record)


def _setup_logging(cfg: AppConfig, verbose: bool) -> None:
    level = "DEBUG" if verbose else cfg.logging.level.upper()
    handler = _TqdmHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s" if not verbose else cfg.logging.format))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(getattr(logging, level, logging.INFO))
    for noisy in ("httpx", "httpcore", "anthropic", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class ProgressBar:
    """Event sink drawing a progress bar (one tick per document)."""

    def __init__(self) -> None:
        self.bar: Optional[tqdm] = None

    def __call__(self, event: Event) -> None:
        if isinstance(event, JobStarted):
            self.bar = tqdm(total=event.total_documents, unit="doc", desc="Translating")
        elif isinstance(event, DocumentStarted) and self.bar:
            note = f" ({event.cached}/{event.units} cached)" if event.cached else ""
            self.bar.set_postfix_str(event.label[:38] + note)
        elif isinstance(event, DocumentFinished) and self.bar:
            self.bar.update(1)
        elif isinstance(event, Notice):
            logger.log(logging.WARNING if event.level == "warning" else logging.INFO, event.message)
        elif isinstance(event, JobFinished) and self.bar:
            self.bar.close()


# -- argument parsing --------------------------------------------------------


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("input", nargs="?", help="Source .epub file.")
    p.add_argument("--input", dest="input_opt", metavar="EPUB", help=argparse.SUPPRESS)  # v1 compatibility
    p.add_argument("--config", metavar="FILE", help="YAML config (default: ./config.yaml if present).")
    p.add_argument("--project", metavar="DIR", help="Working folder (default: <book>.wnt next to the book).")
    p.add_argument("--glossary", metavar="FILE", help="Hand-written glossary (default: <project>/glossary.yaml).")
    p.add_argument("-v", "--verbose", action="store_true", help="Debug logging.")


def _add_range(p: argparse.ArgumentParser) -> None:
    p.add_argument("--from-chapter", type=int, default=1, metavar="N", help="First chapter (1-based). Default: 1.")
    p.add_argument("--to-chapter", type=int, default=None, metavar="N", help="Last chapter (inclusive). Default: all.")


def _add_lang(p: argparse.ArgumentParser, required: bool) -> None:
    p.add_argument("--from-lang", default="auto", help="Source language (default: auto-detect).")
    p.add_argument("--to-lang", required=required, help="Target language, e.g. French.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wnt", description="Translate EPUB web novels with an LLM. Paragraphs are never cut.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    tr = sub.add_parser("translate", help="Translate an EPUB (resumable).")
    _add_common(tr), _add_range(tr), _add_lang(tr, True)
    tr.add_argument("-o", "--output", help="Output .epub (default: <book>.<lang>.epub).")
    tr.add_argument("--model", help="Override provider.model.")
    tr.add_argument("--provider", help="Override provider.name (anthropic | openai | fake).")
    tr.add_argument("--force", action="store_true", help="Ignore the cache and translate everything again.")
    meta = tr.add_mutually_exclusive_group()
    meta.add_argument("--metadata", dest="metadata", action="store_true", default=None,
                      help="Also translate table of contents / title (default for a full book).")
    meta.add_argument("--no-metadata", dest="metadata", action="store_false")

    es = sub.add_parser("estimate", help="Dry run: paragraphs, tokens and requests (no API call).")
    _add_common(es), _add_range(es), _add_lang(es, False)

    ins = sub.add_parser("inspect", aliases=["show-chapters"], help="List the chapters of an EPUB.")
    _add_common(ins)

    mo = sub.add_parser("models", help="List the models available to your API key.")
    mo.add_argument("--config", metavar="FILE"), mo.add_argument("-v", "--verbose", action="store_true")
    mo.add_argument("--provider")

    gl = sub.add_parser("glossary", help="Show the glossary of a project.")
    _add_common(gl)

    ap = sub.add_parser("app", help="Open the graphical interface in your browser.")
    ap.add_argument("--no-browser", action="store_true", help="Do not open the browser automatically.")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("-v", "--verbose", action="store_true")

    ca = sub.add_parser("cache", help="Cache maintenance for a project.")
    ca.add_argument("action", choices=["stats", "clear"])
    _add_common(ca)
    return parser


# -- command implementations ---------------------------------------------------


def _load_cfg(args: argparse.Namespace) -> AppConfig:
    path = args.config
    if path is None and Path("config.yaml").is_file():
        path = "config.yaml"
    cfg = load_config(path)
    apply_overrides(cfg, {
        "provider.model": getattr(args, "model", None),
        "provider.name": getattr(args, "provider", None),
    })
    _setup_logging(cfg, getattr(args, "verbose", False))
    for w in cfg.warnings:
        logger.warning(w)
    return cfg


def _input_path(args: argparse.Namespace) -> str:
    path = args.input or args.input_opt
    if not path:
        raise ConfigError("No input EPUB given.")
    return path


def _project(args: argparse.Namespace) -> Project:
    return Project.for_book(_input_path(args), args.project, args.glossary)


def _default_output(args: argparse.Namespace) -> Path:
    src = Path(_input_path(args))
    suffix = language_code(args.to_lang) or args.to_lang.lower()
    return src.with_name(f"{src.stem}.{suffix}.epub")


def _spec(args: argparse.Namespace, output: Path) -> JobSpec:
    return JobSpec(
        input=Path(_input_path(args)), output=output, target_lang=args.to_lang or "",
        source_lang=args.from_lang, project_dir=Path(args.project) if args.project else None,
        glossary=Path(args.glossary) if args.glossary else None, from_chapter=args.from_chapter,
        to_chapter=args.to_chapter, metadata=getattr(args, "metadata", None),
        force=getattr(args, "force", False))


def cmd_translate(args: argparse.Namespace) -> int:
    cfg = _load_cfg(args)
    output = Path(args.output) if args.output else _default_output(args)
    job = TranslationJob(cfg, _spec(args, output), sink=ProgressBar())
    logger.info("Model: %s | project: %s", cfg.provider.model, job.project.directory)
    try:
        report = job.run()
    except KeyboardInterrupt:
        logger.warning("Interrupted. Everything translated so far is saved; run the same command to resume.")
        return EXIT_INTERRUPTED
    project = job.project

    cost = report.cost_usd(cfg)
    print(f"\nOutput: {output}")
    print(f"Paragraphs: {report.units_total} total | {report.units_cached} from cache | "
          f"{report.units_translated} translated | {report.units_failed} failed")
    print(f"Requests: {report.requests} | tokens in/out: {report.input_tokens:,}/{report.output_tokens:,}"
          + (f" | cost ~ ${cost:.2f}" if cost is not None else "")
          + f" | {report.elapsed_seconds}s")
    if report.glossary_terms_added:
        print(f"Glossary: {report.glossary_terms_added} new term(s) in {project.auto_glossary_path}")
    if report.units_failed:
        print(f"WARNING: {report.units_failed} paragraph(s) were left untranslated; see {project.report_path}. "
              f"Run the command again to retry them.")
        return EXIT_PARTIAL
    return EXIT_OK


def cmd_estimate(args: argparse.Namespace) -> int:
    cfg = _load_cfg(args)
    rows = TranslationJob(cfg, _spec(args, Path("unused.epub"))).estimate()
    print(f"Request budget: {cfg.chunk_budget():,} source tokens (paragraphs are never cut)\n")
    print(f"{'Ch':>4} {'paragraphs':>10} {'tokens':>8} {'requests':>8} {'cached':>7}  file")
    for r in rows:
        print(f"{r.number:>4} {r.units:>10} {r.tokens:>8} {r.requests:>8} {r.cached_units:>7}  {r.path}")
    tokens, requests = sum(r.tokens for r in rows), sum(r.requests for r in rows)
    print(f"\nTotal: {sum(r.units for r in rows)} paragraphs, ~{tokens:,} source tokens, {requests} request(s)")
    p = cfg.provider
    if p.price_input_per_mtok is not None and p.price_output_per_mtok is not None:
        out_tokens = tokens * cfg.translation.output_expansion
        cost = (tokens * p.price_input_per_mtok + out_tokens * p.price_output_per_mtok) / 1e6
        print(f"Rough cost (using your configured prices): ~${cost:.2f}")
    else:
        print("Set provider.price_input_per_mtok / price_output_per_mtok in the config to get a cost estimate.")
    return EXIT_OK


def cmd_inspect(args: argparse.Namespace) -> int:
    _load_cfg(args)
    with EpubPackage(_input_path(args)) as package:
        print(f"OPF: {package.opf_path}")
        nav, ncx = package.nav_item, package.ncx_item
        print(f"Navigation: {nav.path if nav else '-'} | NCX: {ncx.path if ncx else '-'}\n")
        for chapter in select_chapters(package.chapters()):
            doc = load_document("xhtml", chapter.path, package.read(chapter.path))
            first = doc.units[0].plain[:70] if doc.units else "(no text)"
            print(f"[{chapter.number:>4}] {chapter.path}  {chapter.size:>8} B  "
                  f"{len(doc.units):>4} paragraphs  | {first}")
    return EXIT_OK


def cmd_models(args: argparse.Namespace) -> int:
    cfg = _load_cfg(args)
    provider = create_provider(cfg.provider)
    models = provider.list_models()
    for m in models:
        print(("* " if m == cfg.provider.model else "  ") + m)
    if cfg.provider.model not in models:
        print(f"\nWARNING: configured model '{cfg.provider.model}' is not in this list.")
        return EXIT_PARTIAL
    return EXIT_OK


def cmd_glossary(args: argparse.Namespace) -> int:
    _load_cfg(args)
    project = _project(args)
    glossary = Glossary(project.glossary_path, project.auto_glossary_path)
    for t in glossary.terms():
        print(f"[{t.origin:6}] {t.source} => {t.target}" + (f"  ({t.kind})" if t.kind else ""))
    print(f"\n{len(glossary)} term(s). Manual file: {project.glossary_path}")
    return EXIT_OK


def cmd_cache(args: argparse.Namespace) -> int:
    _load_cfg(args)
    project = _project(args)
    if not project.cache_path.exists():
        print("No cache yet.")
        return EXIT_OK
    cache = TranslationCache(project.cache_path)
    if args.action == "clear":
        cache.clear()
        print("Cache cleared.")
    else:
        print(f"{cache.count()} translated paragraph(s) in {project.cache_path}")
    cache.close()
    return EXIT_OK


def cmd_app(args: argparse.Namespace) -> int:
    from .app.launcher import run_app
    return run_app(open_browser=not args.no_browser, port=args.port, verbose=args.verbose)


COMMANDS = {
    "app": cmd_app,
    "translate": cmd_translate, "estimate": cmd_estimate, "inspect": cmd_inspect,
    "show-chapters": cmd_inspect, "models": cmd_models, "glossary": cmd_glossary, "cache": cmd_cache,
}


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args)
    except WebNovTransError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
