from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_prompt_index_documents_grok_latest_structured_contract() -> None:
    text = (ROOT / "agent_prompts" / "README.md").read_text(encoding="utf-8")

    assert "All runtime text agents use `grok-latest` with structured JSON output" in text
    assert "strict JSON schema" in text
    assert "`text` field" in text


def test_manifest_cleanup_prompt_uses_structured_text_wrapper() -> None:
    text = (ROOT / "agent_prompts" / "manifest_canonical_cleanup.md").read_text(encoding="utf-8")

    assert "`grok-latest`" in text
    assert "strict structured output" in text
    assert "corrected manifest block in the `text` field" in text
    assert "nested JSON" in text


def test_retired_manifest_prompt_no_longer_requests_raw_non_json_output() -> None:
    text = (ROOT / "agent_prompts" / "manifest_agent_prompt.md").read_text(encoding="utf-8")

    assert "`grok-latest` with strict JSON schema structured output" in text
    assert "canonical manifest text in\n`manifest_md`" in text
    assert "Emit no raw marker text outside the JSON object" in text
    assert "Never invent alternate formatting" in text
