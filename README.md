# web-novel-translator

Translate EPUB web novels and light novels with an LLM (default agent: **Claude Haiku 5.5**), keeping
names consistent over hundreds of chapters, **never cutting a paragraph**, and leaving the EPUB
byte-for-byte intact except for the text.

> Version 2 is a rewrite of the first prototype (a single script around the OpenAI API).
> See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design and the UI roadmap.

## Use it without touching code (desktop app)

Download the app for your system from the **Releases** page, unzip it and double-click
**WebNovelTranslator**. Your browser opens a local interface (nothing is sent anywhere except the text to
translate, to Anthropic): add your API key, drop an `.epub`, pick chapters, translate, download.
Step-by-step guide in French: [docs/GUIDE_UTILISATEUR.md](docs/GUIDE_UTILISATEUR.md).
From source: `pip install -e ".[app]"` then `wnt app`.

## Highlights

| Problem in v1 | Solution in v2 |
|---|---|
| Chapters cut by token count, sometimes mid-paragraph | **Whole paragraphs only.** A chapter is one request when it fits (24k tokens by default, 1M context available); otherwise balanced parts cut between paragraphs, preferably at scene breaks. A truncated answer keeps its complete paragraphs and only the rest is re-requested. |
| Same character, different names from chapter to chapter | **Glossary** (YAML, hand-editable, reusable across volumes) injected per request, enriched automatically by the model. Hand-written entries always win. |
| Crash / quota error = start over | **SQLite cache**: every paragraph is stored as soon as received. Re-run the same command to resume; it costs nothing for what is done. |
| Raw HTML sent to the model (tokens, corrupted tags) | **Inline-markup codec**: `<em>`, `<br/>`... become `<g1>`, `<x2/>` placeholders, validated after translation. Attributes never reach the model. |
| Book rewritten by `ebooklib` | **ZIP-level copy**: covers, fonts, CSS, reading order are untouched; only translated documents are replaced. |
| Chapter titles inconsistent with the table of contents | TOC, NCX, title and description are translated from the chapter-title cache. |
| Context lost between chapters | The end of the already-translated text is sent as read-only context with each request. |

## Install

Python 3.10+.

```bash
python -m venv .venv            # tip: keep the venv outside cloud-synced folders
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e .                # add [openai] for the OpenAI provider, [dev] for the tests
export ANTHROPIC_API_KEY=...    # Windows PowerShell: $env:ANTHROPIC_API_KEY = "..."
```

The key is read from the environment only; it is never stored in a file.

## Quick start

```bash
wnt models                                   # check that claude-haiku-5-5 is available to your key
wnt inspect novel.epub                       # chapters, paragraphs
wnt estimate novel.epub --to-lang French     # paragraphs / tokens / requests, no API call
wnt translate novel.epub --to-lang French --from-chapter 1 --to-chapter 3   # test on 3 chapters
wnt translate novel.epub --to-lang French    # whole book -> novel.fr.epub (resumable)
```

`python -m webnovtrans ...` works too. The old `translate --input X --output Y` form is still accepted.

### Commands

| Command | Purpose |
|---|---|
| `translate` | Translate (resumable). `--from-lang` defaults to auto-detect. Options: `-o`, `--from-chapter`, `--to-chapter`, `--model`, `--provider`, `--project`, `--glossary`, `--force` (ignore cache), `--metadata/--no-metadata`, `-v`. |
| `estimate` | Dry run: per-chapter paragraphs, tokens, requests (cache-aware). |
| `inspect` | List chapters in reading order (numbers used by `--from/--to-chapter`). |
| `models` | List the model IDs your API key can use. |
| `glossary` | Show manual and automatic terms of a project. |
| `cache stats` / `cache clear` | Inspect or reset the paragraph cache of a project. |

Exit codes: `0` ok, `1` error, `2` finished but some paragraphs stayed untranslated (rerun to retry them), `130` interrupted.

## Project folder

Each book gets a working folder `<book>.wnt/` next to it:

```
novel.wnt/
  cache.sqlite         translated paragraphs (resume)
  glossary.yaml        YOUR glossary (never modified by the tool)
  glossary.auto.yaml   terms discovered by the model; copy entries you like into glossary.yaml
  report.json          result of the last run (counts, tokens, untranslated paragraphs)
```

Start from [glossary.example.yaml](glossary.example.yaml). Put the names of your main characters,
places and skills in it *before* translating: it is the strongest lever on consistency.

## Configuration

[config.yaml](config.yaml) documents every key (it is loaded automatically from the current directory,
or with `--config`). The important ones:

* `provider.model`: `claude-haiku-5-5` by default (1M context, 128K max output).
* `provider.effort`: `low` by default. Haiku 5.5 thinks adaptively (default `medium`) and thinking tokens are
  billed as output; low is enough for translation. Raise it if quality disappoints.
* `translation.max_input_tokens`: size of a request. Bigger = fewer cuts and more context per call.
* `translation.style_notes`: free-text instructions (tu/vous, honorifics, tone...).

## Tests

```bash
pip install -e .[dev]
pytest
```

The suite (70+ tests) runs offline with a fake provider and a generated EPUB. **It has not been run
against the live Anthropic API**: see "Known limits" below.

## Known limits

* The Claude Haiku 5.5 ID and limits were taken from Anthropic's models overview; no end-to-end call with a real key
  has been made in this repository. Run a 2-3 chapter test first (`--from-chapter 1 --to-chapter 3`) and read the result.
* Token counts are *estimates* (no local tokenizer for Claude); the real usage is reported after each run.
* Only EPUB with XHTML chapters is supported (no PDF/TXT/web scraping yet).
* Chapters are translated sequentially (context continuity); there is no parallelism yet.
* DRM-protected EPUBs are not supported.

## License

MIT.
