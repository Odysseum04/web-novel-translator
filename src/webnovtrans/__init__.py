"""web-novel-translator: translate EPUB web novels with an LLM.

Layers (each one only depends on those above it):

    markup, tokens, languages, errors, config      pure helpers
    epub.container / epub.documents                 the book
    segmentation, glossary, cache, prompts          translation building blocks
    providers                                       LLM back-ends
    pipeline                                        orchestration (emits events)
    cli                                             one front-end among others
"""

__version__ = "2.0.0"
