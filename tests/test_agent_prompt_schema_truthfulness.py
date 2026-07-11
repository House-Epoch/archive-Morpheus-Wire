"""Prompt corpus ↔ strict-schema truthfulness guards (2026-06-10 audit P1-P15).

The strict JSON schemas in pipeline/graph/phase2_node_rep.py are the arbiter
for what Stage-2 agents can emit. These tests pin the prompt corpus to that
reality so instruction blocks never again mandate unemittable fields, drift
on enum spellings, or contradict the directional-engine authority regime.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = ROOT / "agent_prompts"
STAGE2 = PROMPTS / "stage2" / "phase2"

LIVE_PROMPTS = (
    "prose_writer.md",
    "scene_stager.md",
    "frame_contract_writer.md",
    "spatial_distance_agent.md",
    "set_designer_agent.md",
    "per_cast_bundle_writer.md",
    "per_prop_bundle_writer.md",
)
ORPHANED_PROMPTS = (
    "eyeline_coordinator.md",
    "cast_state_tracker.md",
    "prop_continuity_tracker.md",
    "pace_shaper.md",
)


def _read(rel: str) -> str:
    return (PROMPTS / rel).read_text(encoding="utf-8")


def test_live_prompt_set_matches_runtime_loader() -> None:
    """phase2_node_rep loads the seven live prompts; orphans never load."""
    source = (ROOT / "pipeline" / "graph" / "phase2_node_rep.py").read_text(encoding="utf-8")
    for name in LIVE_PROMPTS:
        assert re.search(
            rf'load_system_prompt\(\s*"stage2/phase2/{re.escape(name)}"',
            source,
        ), name
    for name in ORPHANED_PROMPTS:
        assert f"stage2/phase2/{name}" not in source, f"{name} should not load at runtime"


def test_orphaned_prompts_carry_not_loaded_banner() -> None:
    for name in ORPHANED_PROMPTS:
        text = _read(f"stage2/phase2/{name}")
        assert "NOT LOADED — historical reference" in text, name


def test_readme_lists_true_active_set() -> None:
    text = _read("README.md")
    for name in LIVE_PROMPTS:
        assert f"{name}" in text and "ACTIVE" in text, name
    assert "creative_coordinator.md" not in text
    for name in ORPHANED_PROMPTS:
        assert name in text, name
    assert "Wardrobe-state continuity has no checking agent" in text


def test_fcw_eye_direction_enum_matches_code_vocab() -> None:
    from pipeline.graph.phase2_node_rep import EYE_DIR_VOCAB

    text = _read("stage2/phase2/frame_contract_writer.md")
    match = re.search(r'"eye_direction": "([a-z_|]+)"', text)
    assert match, "FCW inline eye_direction enum missing"
    assert match.group(1).split("|") == EYE_DIR_VOCAB
    assert "at_camera" in match.group(1)
    assert "away" not in match.group(1).split("|")


def _iter_required_field_names(schema: dict, prefix: str = "") -> set[str]:
    """Collect every field name in the schema's `required` lists, recursively."""
    names: set[str] = set()
    if isinstance(schema, dict):
        for name in schema.get("required", []) or []:
            names.add(name)
        for sub in (schema.get("properties") or {}).values():
            names |= _iter_required_field_names(sub)
        items = schema.get("items")
        if isinstance(items, dict):
            names |= _iter_required_field_names(items)
    return names


def test_fcw_documents_every_schema_required_field() -> None:
    """The FCW system prompt must name every field the strict schema REQUIRES.

    2026-06 the schema dropped the verbose environment/background fields and
    the prompt was trimmed to match; late-06 the schema regrew them (plus the
    rig camera + mannequin pose fields) and the prompt lagged. This walk pins
    prompt ⊇ schema.required so the drift class cannot reopen in either
    direction.
    """
    from pipeline.graph.phase2_node_rep import _frame_contract_schema

    text = _read("stage2/phase2/frame_contract_writer.md")
    for field in sorted(_iter_required_field_names(_frame_contract_schema())):
        assert field in text, f"schema-required field {field!r} missing from FCW prompt"


def test_fcw_documents_optional_camera_and_pose_authoring_fields() -> None:
    """The Part-A authored-placement fields are optional in the schema but are
    the method's core — the prompt must name them and their key enums."""
    from pipeline.graph.phase2_node_rep import _frame_contract_schema

    schema = _frame_contract_schema()
    text = _read("stage2/phase2/frame_contract_writer.md")
    camera_props = set((schema["properties"]["camera_intent"]["properties"]).keys())
    for field in sorted(camera_props):
        assert field in text, f"camera_intent.{field} missing from FCW prompt"
    assert '"rig"' in str(schema["properties"]["camera_intent"]["properties"]["mode"]["enum"]) or \
        "rig" in schema["properties"]["camera_intent"]["properties"]["mode"]["enum"]
    assert "rig|focus|global" in text
    cast_props = set(
        schema["properties"]["cast_bundles"]["items"]["properties"]["fields"]["properties"].keys()
    )
    for field in sorted(cast_props):
        assert field in text, f"cast_bundles.fields.{field} missing from FCW prompt"
    # The FCW camera_intent has no `ots`/`also` properties — the prompt must
    # not teach them (additionalProperties: False would reject the output).
    if "ots" not in camera_props:
        assert '"ots"' not in text
    assert '"also"' not in text


def test_scene_stager_does_not_author_camera_intent() -> None:
    text = _read("stage2/phase2/scene_stager.md")
    assert '"camera_intent"' not in text, "stager schema rejects camera_intent"
    assert "belongs to the **Frame Contract Writer**" in text


def test_spatial_distance_prompt_has_no_posture_field() -> None:
    text = _read("stage2/phase2/spatial_distance_agent.md")
    assert '"posture"' not in text, "spatial schema has no posture property"
    assert "You do not emit a `posture` field" in text


def test_profile_facing_convention_matches_repair_pass() -> None:
    """_facing_toward_half('left') == 'profile_left': a profile_left looker faces screen-left."""
    from pipeline.graph.phase2_node_rep import _facing_toward_half

    assert _facing_toward_half("left") == "profile_left"
    vocab = _read("shared/controlled_vocabularies.md")
    assert "a `profile_left` subject faces\nscreen-left" in vocab
    grammar = _read("shared/cinematic_grammar.md")
    assert "a profile_left looker\n  implies the target is on the left" in grammar


def test_time_of_day_vocab_matches_schema_enum() -> None:
    from pipeline.graph.schema_enums import TimeOfDay

    vocab = _read("shared/controlled_vocabularies.md")
    match = re.search(r"## Time of day.*?```\n(.*?)\n```", vocab, re.DOTALL)
    assert match, "time-of-day section missing"
    tokens = [t.strip() for t in match.group(1).replace("\n", " ").split("|")]
    assert tokens == [t.value for t in TimeOfDay]
    assert "time_of_day_variants" not in vocab
    assert "noon" not in tokens


def test_vocab_doc_mirror_claim_points_at_real_sources() -> None:
    vocab = _read("shared/controlled_vocabularies.md")
    assert "graph/schema.py" not in vocab
    assert "phase2_node_rep.py" in vocab
    assert "schema_enums.py" in vocab


def test_angle_guidance_stays_inside_angle_vocab() -> None:
    from pipeline.graph.phase2_node_rep import ANGLE_VOCAB, SHOT_TYPE_VOCAB

    grammar = _read("shared/cinematic_grammar.md")
    table_rows = re.findall(r"^\| (\w+) +\|", grammar, re.MULTILINE)
    angle_rows = [r for r in table_rows if r not in {"angle", "Pacing"}]
    for row in angle_rows:
        assert row in ANGLE_VOCAB, f"angle table recommends non-schema angle {row}"
    assert "over_shoulder" in SHOT_TYPE_VOCAB
    assert "shot_variation.shot_type: over_shoulder" in grammar


def test_looking_at_never_instructed_to_null() -> None:
    grammar = _read("shared/cinematic_grammar.md")
    assert "null `looking_at`" not in grammar
    assert "NEVER be empty/null" in grammar
    vocab = _read("shared/controlled_vocabularies.md")
    assert "ALWAYS required and non-empty" in vocab


def test_physics_grounding_sensitivity_contract_matches_fcw_schema() -> None:
    text = _read("shared/physics_grounding.md")
    assert '"physical_basis"' not in text
    for field in ("relation_axis", "rhythm_role", "counterfactual",
                  "predicted_delta", "communication_target", "confidence"):
        assert field in text, field


def test_engine_authority_text_is_single_regime() -> None:
    """All inlined Logic/Shape/Instruction copies carry the canonical point 3."""
    canonical = _read("shared/output_chain_discipline.md")
    match = re.search(r"3\. \*\*INSTRUCTION\.\*\*.*?desynchronizes the chain\.",
                      canonical, re.DOTALL)
    assert match, "canonical INSTRUCTION text missing"
    instruction = match.group(0)
    assert "The engine never overrides the\n   authored placement" in instruction
    for rel in ("stage2/phase2/scene_stager.md",
                "stage2/phase2/set_designer_agent.md",
                "stage2/phase2/spatial_distance_agent.md",
                "stage2/phase2/frame_contract_writer.md",
                "manifest_hermetic_frame.md"):
        assert instruction in _read(rel), f"{rel} INSTRUCTION copy drifted from canonical"
    # The retired "engine WINS over anything free-authored" phrasing is gone
    # from EVERY prompt file (the 2026-06 fix missed the Phase-1 prompts by
    # only checking Stage 2 — scan the whole corpus so it cannot recur).
    for path in sorted(PROMPTS.rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        assert "WIN over any" not in text, str(path)
        assert "WIN over anything" not in text, str(path)


def test_field_definitions_use_bare_cast_id_convention() -> None:
    text = _read("shared/field_definitions.md")
    assert "use the **bare `cast_id`**" in text
    assert "use the full composite ID" not in text


def test_set_designer_documents_every_schema_required_field() -> None:
    """Same guard as the FCW walk: the set-designer prompt must name every
    field its strict schema REQUIRES (zones/buildings/barriers/stairs/paths/
    floor_patches/marks/claimed_props and the real-meter dims were all
    schema-only until 2026-07-02)."""
    from pipeline.graph.phase2_node_rep import _set_designer_schema

    text = _read("stage2/phase2/set_designer_agent.md")
    for field in sorted(_iter_required_field_names(_set_designer_schema())):
        assert field in text, f"schema-required field {field!r} missing from set-designer prompt"


def test_set_designer_shape_enum_matches_schema() -> None:
    from pipeline.graph.phase2_node_rep import _set_designer_schema

    schema = _set_designer_schema()
    objects = schema["properties"]["floorplan"]["properties"]["objects"]["items"]
    shape_enum = set(objects["properties"]["shape"]["enum"])
    text = _read("stage2/phase2/set_designer_agent.md")
    for token in sorted(shape_enum):
        assert f"`{token}`" in text, f"shape token {token!r} missing from set-designer prompt"
    # The old 6-value enum must not survive anywhere as the full list.
    for rel in ("shared/output_chain_discipline.md",
                "stage2/phase2/scene_stager.md",
                "stage2/phase2/spatial_distance_agent.md",
                "stage2/phase2/frame_contract_writer.md",
                "stage2/phase2/prose_writer.md",
                "manifest_hermetic_frame.md"):
        body = _read(rel)
        assert "tall_box" in body, f"{rel} still lists the retired 6-shape enum"


def test_all_live_prompts_load_with_includes_resolved() -> None:
    from agent_prompts import load_system_prompt

    for name in LIVE_PROMPTS:
        text = load_system_prompt(f"stage2/phase2/{name}")
        assert "missing prompt file" not in text, name
        assert "missing include" not in text, name
