"""DeepSeek / cheap plain-completion adapter for S4 field enrichment.

Default Phase 1 claim enrich uses ``mock_field_completer`` unless
``MORPHEUSWIRE_STAGE1_ENRICH_MOCK=0`` and a provider is configured.
"""

from __future__ import annotations

import os
from typing import Any

from pipeline.graph.field_enrichment import EnrichmentJob


def enrich_llm_enabled() -> bool:
    mock = (os.getenv("MORPHEUSWIRE_STAGE1_ENRICH_MOCK") or "1").strip().lower()
    if mock not in {"0", "false", "no", "off"}:
        return False
    return bool(
        (os.getenv("DEEPSEEK_API_KEY") or os.getenv("MORPHEUSWIRE_DEEPSEEK_API_KEY") or "").strip()
        or (os.getenv("XAI_API_KEY") or "").strip()
    )


def deepseek_field_completer(prompt: str, *, field_key: str, job: EnrichmentJob) -> str:
    """Plain-string completion — no JSON response_format (S4 contract)."""
    from pipeline.llm.xai_client import XAIClient

    model = (
        os.getenv("MORPHEUSWIRE_STAGE1_ENRICH_MODEL")
        or os.getenv("MORPHEUSWIRE_DEEPSEEK_MODEL")
        or "deepseek-chat"
    ).strip()
    client = XAIClient()
    # generate_text path: plain completion
    text = str(
        client.generate_text(
            prompt=prompt,
            system_prompt=(
                "You fill one production-graph field. Output ONLY the field value as "
                "plain text. No labels, no JSON, no markdown fences."
            ),
            model=model,
            task_hint=f"field_enrich:{field_key}",
            temperature=0.5,
            max_tokens=min(800, max(120, job.contract.max_words * 4)),
        )
        or ""
    ).strip()
    # Strip accidental fences
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:]).strip()
    return text


def resolve_enrich_completer() -> Any:
    """Return mock or live completer based on env."""
    from pipeline.graph.field_enrichment import mock_field_completer

    if enrich_llm_enabled():
        return deepseek_field_completer
    return mock_field_completer


__all__ = [
    "deepseek_field_completer",
    "enrich_llm_enabled",
    "resolve_enrich_completer",
]
