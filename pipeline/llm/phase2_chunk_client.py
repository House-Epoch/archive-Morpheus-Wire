"""Client factory for Phase-2 REP chunk completions (hybrid authoring path).

`MORPHEUSWIRE_PHASE2_CHUNK_MODEL` selects the provider surface the chunk
calls (STORY / BLOCKING / IMAGE-START / VIDEO-RESOLVE) run on:

    deepseek   (default) — DeepSeek profile; the specific model comes from
                MORPHEUSWIRE_DEEPSEEK_MODEL (default deepseek-v4-flash)
    xai        — Grok profile (MORPHEUSWIRE_GROK_MODEL, default grok-latest);
                 useful for A/B'ing the chunk path on the incumbent model

Chunks always go through ``generate_plain_text`` — no response_format ever
(see the method docstring in xai_client.py). This module exists so
`MORPHEUSWIRE_LLM_PROVIDER` (the global default) and the chunk surface can
differ: the planned steady state is Grok for the round-0 work order and
DeepSeek for the chunk waves.

Used only when MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT=hybrid; inert otherwise.
"""

from __future__ import annotations

import logging
import os

from pipeline.llm.xai_client import SyncXAIClient, XAIClient

logger = logging.getLogger("pipeline.llm.phase2_chunk_client")

_VALID_PROVIDERS = ("deepseek", "xai")


def chunk_provider() -> str:
    """Resolve the chunk provider name from MORPHEUSWIRE_PHASE2_CHUNK_MODEL."""
    raw = (os.getenv("MORPHEUSWIRE_PHASE2_CHUNK_MODEL") or "deepseek").strip().lower()
    if raw not in _VALID_PROVIDERS:
        logger.warning(
            "MORPHEUSWIRE_PHASE2_CHUNK_MODEL=%r is not one of %s; falling back to deepseek",
            raw, _VALID_PROVIDERS,
        )
        return "deepseek"
    return raw


def get_chunk_client() -> XAIClient:
    """Async client pinned to the chunk provider (resolved per call, not cached,
    so tests and per-run env overrides take effect)."""
    return XAIClient(provider=chunk_provider())


def get_sync_chunk_client() -> SyncXAIClient:
    """Sync twin of :func:`get_chunk_client`."""
    return SyncXAIClient(provider=chunk_provider())
