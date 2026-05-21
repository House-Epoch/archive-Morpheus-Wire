"""Morpheus DSL — mechanical graphing format for the new pipeline schema.

This package implements the four-prefix DSL (///, //:, /::, /:) defined in
morpheuswire_plan.md §3.  It provides:

  - ``preamble``: The system-prepend block every agent prompt receives.
  - ``parser``: Tag-aware extractor that reads DSL text into structured dicts.
  - ``emitter``: Serialiser that writes structured dicts back to DSL text.
  - ``schema``: Pydantic models for every canonical entity in §3.3.
"""
