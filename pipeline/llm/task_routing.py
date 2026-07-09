"""Per-task LLM provider routing for Stage 1 graph work vs enrichment.

Policy (product):
  * **Graph edit / graph correct / claim invent** → xAI **Grok 4.5**
    (structured CorrectionBatch / claim JSON). Model id: ``grok-4.5``
    (docs.x.ai / API models list). Override with
    ``MORPHEUSWIRE_GRAPH_EDIT_MODEL``.
  * **Field enrichment** (appearance, world prose after topology freeze) →
    **DeepSeek** (plain text completions).

Global ``MORPHEUSWIRE_LLM_PROVIDER=deepseek`` must **not** steal graph-edit
calls — those always pin ``provider="xai"`` + ``grok-4.5``.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pipeline.llm.xai_client import SyncXAIClient, XAIClient

# Official xAI API model id (verified via GET /v1/models on 2026-07-09).
DEFAULT_GRAPH_EDIT_MODEL = "grok-4.5"


def graph_edit_provider() -> str:
    return (os.getenv("MORPHEUSWIRE_GRAPH_EDIT_PROVIDER") or "xai").strip().lower() or "xai"


def graph_edit_model() -> str:
    return (
        os.getenv("MORPHEUSWIRE_GRAPH_EDIT_MODEL")
        or DEFAULT_GRAPH_EDIT_MODEL
    ).strip() or DEFAULT_GRAPH_EDIT_MODEL


def enrich_provider() -> str:
    return (os.getenv("MORPHEUSWIRE_ENRICH_PROVIDER") or "deepseek").strip().lower() or "deepseek"


def enrich_model() -> str:
    return (
        os.getenv("MORPHEUSWIRE_STAGE1_ENRICH_MODEL")
        or os.getenv("MORPHEUSWIRE_DEEPSEEK_MODEL")
        or "deepseek-v4-flash"
    ).strip() or "deepseek-v4-flash"


def get_sync_graph_edit_client() -> "SyncXAIClient":
    """Sync client pinned to Grok for graph-edit / corrector / claim invent."""
    from pipeline.llm.xai_client import SyncXAIClient

    return SyncXAIClient(provider=graph_edit_provider(), model=graph_edit_model())


def get_async_graph_edit_client() -> "XAIClient":
    from pipeline.llm.xai_client import XAIClient

    return XAIClient(provider=graph_edit_provider(), model=graph_edit_model())


def get_sync_enrich_client() -> "SyncXAIClient":
    """Sync client pinned to DeepSeek for field enrichment."""
    from pipeline.llm.xai_client import SyncXAIClient

    return SyncXAIClient(provider=enrich_provider(), model=enrich_model())


def get_async_enrich_client() -> "XAIClient":
    from pipeline.llm.xai_client import XAIClient

    return XAIClient(provider=enrich_provider(), model=enrich_model())


def enrich_keys_configured() -> bool:
    """True when DeepSeek (or override enrich provider) has an API key in env."""
    from pipeline.llm.xai_client import _build_provider_profile, _resolve_provider_api_key

    profile = _build_provider_profile(enrich_provider(), model=enrich_model())
    return bool(_resolve_provider_api_key(None, profile=profile))


__all__ = [
    "DEFAULT_GRAPH_EDIT_MODEL",
    "enrich_keys_configured",
    "enrich_model",
    "enrich_provider",
    "get_async_enrich_client",
    "get_async_graph_edit_client",
    "get_sync_enrich_client",
    "get_sync_graph_edit_client",
    "graph_edit_model",
    "graph_edit_provider",
]
