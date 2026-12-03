# Architecture

## Goals

1. **Functional first**: a reliable, resumable, consistent translation pipeline.
2. **Consumer app later**: the core must be reusable as-is by a desktop/web UI.
3. **Configurable & modular**: no hard-coded values, small replaceable components.

## Layers

Each layer only depends on the ones above it.

```
errors, config, tokens, languages, markup          pure helpers (no I/O)
epub/container.py, epub/documents.py               the book (ZIP level, XHTML/NCX/OPF)
segmentation.py, glossary.py, cache.py, prompts.py translation building blocks
providers/                                         LLM back-ends behind one interface
pipeline.py                                        orchestration, emits events
job.py                                             facade: JobSpec -> TranslationJob.run()/cancel()/estimate()
cli.py                                             one front-end (a GUI would be another)
```

## Data flow

```
EPUB --(container)--> XHTML docs --(documents)--> TextUnit[]   (one unit = one whole paragraph)
TextUnit[] --(cache lookup)--> pending units
pending --(segmentation.plan_chunks)--> requests of whole paragraphs
request = system prompt + <previous> context + <glossary> subset + <translate> segments
answer  --(prompts.parse_response)--> segments --(markup.validate)--> accepted | retried
accepted --> cache (immediately) --> TextUnit.apply() --> tree --> EPUB (ZIP copy + replaced docs)
```

## Key decisions

### 1. A paragraph is never cut (`segmentation.py`)
The unit of work is the paragraph. A chapter within `max_input_tokens` is a single request. Otherwise
the chapter is divided into `ceil(tokens / budget)` balanced parts; each cut is chosen among paragraph
boundaries near the ideal position, with a bonus for scene breaks (`<hr/>`, `* * *`) and headings.
A paragraph larger than the budget is sent alone: the budget is soft, the model's limit is far higher.
A property test checks on random inputs that every paragraph appears exactly once, in order, uncut.

Output-side safety: the budget is also capped by `max_output_tokens * 0.85 / output_expansion`.
If the answer is still truncated (`stop_reason = max_tokens`), the complete `<s>` segments are kept
and only the remaining paragraphs are requested again; if nothing was complete, the group is halved.

### 2. Inline markup codec (`markup.py`)
Paragraph content becomes text with numbered placeholders (`<gN>…</gN>`, `<xN/>`); attributes stay
on our side. Validation checks presence, uniqueness and nesting. Soft repair: if only `<gN>` wrappers
were damaged, they are dropped (text kept, italics lost) and reported; opaque `<xN/>` (images, `<br/>`)
are never fabricated, so a paragraph losing one is retried, then left untranslated and reported.
Wrapper-only paragraphs (`<p><em>…</em></p>`) are unwrapped to save tokens.

### 3. Resume = cache (`cache.py`)
SQLite, per paragraph, written as soon as an answer is validated. Key = hash(position scope, source,
languages, model, prompt version). The position scope prevents two identical lines in different
scenes from being forced to share a translation. The table of contents is the exception: it falls back
to "same source text anywhere", so titles match the chapter headings.

### 4. Glossary (`glossary.py`)
Two files on purpose: `glossary.yaml` (human, never written) and `glossary.auto.yaml` (machine).
This keeps hand edits and comments safe and makes "manual wins" trivial. Only entries present in a
request's text are injected (aliases supported; substring match for CJK, whole-word otherwise).

### 5. Providers (`providers/`)
`Provider.complete(LLMRequest) -> LLMResponse`, errors normalised to
`TransientProviderError` (retry with back-off), `RequestTooLargeError` (split), `FatalProviderError` (abort).
The Anthropic provider streams, sends `output_config.effort`, omits `temperature` by default (and
drops it automatically if the model rejects it). Adding a provider = one class + one line in the registry.

### 6. Events instead of printing (`events.py`)
The pipeline emits `JobStarted`, `DocumentStarted`, `ChunkTranslated`, `DocumentFinished`, `Notice`,
`JobFinished` to any callable. The CLI draws a progress bar from them.

## Preparing the consumer app (second phase)

What is already in place:

| Need | Where |
|---|---|
| Single entry point for any front-end | `job.TranslationJob` / `JobSpec` |
| Progress bar, log panel, notifications | event stream (`events.py`) |
| Stop button | `TranslationJob.cancel()` (safe: progress is cached) |
| Cost preview before starting | `TranslationJob.estimate()` + price settings |
| "Projects" list, open/delete a book | `project.Project` (one folder per book) |
| Glossary editor | `Glossary` + plain YAML; `Term` is a simple dataclass |
| Settings screen | `AppConfig` dataclasses (typed, validated, unknown keys reported) |
| Error messages for end users | every expected error is a `WebNovTransError` |
| API-key handling | environment only today; swap for the OS keychain behind `Provider` construction |

Suggested next steps:

1. **Desktop shell**: a thin PySide6 or Tauri/Electron+local-API layer calling `TranslationJob` in a worker thread.
   Screens: Library (projects) → Book (chapters, glossary editor, settings) → Run (progress, notices, stop) → Result (report, open folder).
2. **Review mode**: side-by-side source/translation per paragraph from the cache, manual edit written back as a
   cache entry (the unit key makes this trivial).
3. **Quality checks**: glossary-compliance check after translation, length-ratio outliers, untranslated paragraphs.
4. **Batch API / prompt caching** for a cheaper bulk mode; **parallel** translation of independent volumes.
5. More inputs (TXT, web scraping of chapters) as new `documents` producers: the pipeline only needs `units`/`apply`.
