"""Q2: hermetic JSON + DSL skeleton lockstep for narrative fields."""

from __future__ import annotations

from pathlib import Path

from pipeline.manifest_language import MANIFEST_SKELETON_SCHEMA
from pipeline.phases.stage1_flags import story_spine_enabled

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = ROOT / "agent_prompts"

# Mandated narrative keys (Q1 field names) — both prompt corpora must name them.
MANDATED_JSON_KEYS = (
    "story_spine",
    "logline",
    "throughline",
    "beat_intent",
    "entry_state",
    "exit_state",
    "arc_position",
    "kind_hint",
)
MANDATED_DSL_MARKERS = (
    "///StorySpine",
    "/:logline=",
    "/:throughline=",
    "/:beat_intent=",
    "/:entry_state=",
    "/:exit_state=",
    "/:kind_hint=",
)


def test_story_spine_flag_defaults_on(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STORY_SPINE", raising=False)
    assert story_spine_enabled() is True


def test_story_spine_flag_opt_out(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_SPINE", "off")
    assert story_spine_enabled() is False


def test_json_skeleton_prompt_mandates_narrative_fields() -> None:
    text = (PROMPTS / "manifest_hermetic_skeleton.md").read_text(encoding="utf-8")
    for key in MANDATED_JSON_KEYS:
        assert key in text, f"JSON skeleton prompt missing {key!r}"
    assert "story_spine" in text
    assert "Reciprocity" in text or "entry_state" in text


def test_dsl_skeleton_prompt_mandates_narrative_fields() -> None:
    text = (PROMPTS / "manifest_hermetic_skeleton_dsl.md").read_text(encoding="utf-8")
    for marker in MANDATED_DSL_MARKERS:
        assert marker in text, f"DSL skeleton prompt missing {marker!r}"


def test_manifest_schema_has_spine_and_beat_narrative() -> None:
    props = MANIFEST_SKELETON_SCHEMA.get("properties") or {}
    assert "story_spine" in props
    spine_props = (props["story_spine"].get("properties") or {})
    for key in ("logline", "arc", "throughline"):
        assert key in spine_props, key
    beats = props.get("beats") or {}
    beat_item = (beats.get("items") or {}).get("properties") or {}
    for key in (
        "beat_intent",
        "entry_state",
        "exit_state",
        "arc_position",
        "kind_hint",
        "line",
        "what_happens",
        "dialogue_gist",
    ):
        assert key in beat_item, key


def test_json_dsl_narrative_field_lockstep() -> None:
    """CI truth-pass: if JSON schema names a narrative field, DSL prompt must too."""
    json_prompt = (PROMPTS / "manifest_hermetic_skeleton.md").read_text(encoding="utf-8")
    dsl_prompt = (PROMPTS / "manifest_hermetic_skeleton_dsl.md").read_text(encoding="utf-8")
    beat_props = (
        (MANIFEST_SKELETON_SCHEMA.get("properties") or {})
        .get("beats", {})
        .get("items", {})
        .get("properties")
        or {}
    )
    narrative_keys = {
        "beat_intent",
        "entry_state",
        "exit_state",
        "arc_position",
        "kind_hint",
        "line",
        "what_happens",
        "dialogue_gist",
    }
    for key in narrative_keys:
        assert key in beat_props, f"schema missing {key}"
        assert key in json_prompt, f"JSON prompt missing schema field {key}"
        # DSL uses /:key= form
        assert f"/:{key}" in dsl_prompt or key in dsl_prompt, (
            f"DSL prompt diverges from schema on {key}"
        )
    assert "story_spine" in json_prompt
    assert "///StorySpine" in dsl_prompt
