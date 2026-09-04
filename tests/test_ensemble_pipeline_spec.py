from __future__ import annotations

from pipeline.ensemble.spec import (
    AGENT_PIPELINE,
    GATE_APPROVAL_KEYS,
    GATE_CONTRACTS,
    GATE_ORDER,
    continue_contract_for_status,
    pipeline_graph_payload,
)
from pipeline.ensemble.worker_bridge import DIRECT_PHASE_BY_OPERATION


def test_agent_pipeline_is_dependency_ordered_and_story_atom_shaped() -> None:
    seen: set[str] = set()
    for node in AGENT_PIPELINE:
        assert set(node.depends_on) <= seen
        seen.add(node.key)

    assert [node.key for node in AGENT_PIPELINE] == [
        "source_freeze",
        "story_foundation",
        "entity_enrichment",
        "scene_outline",
        "spatial_build",
        "reference_render",
        "scene_beats",
        "frame_images",
        "scope_media",
    ]
    assert next(node for node in AGENT_PIPELINE if node.key == "story_foundation").owners == (
        "world",
        "story",
    )
    assert next(node for node in AGENT_PIPELINE if node.key == "frame_images").execution == (
        "storyatom"
    )


def test_gate_continue_contracts_form_one_ordered_ladder() -> None:
    # The entity rung is the reference-upload park: spatial stops there so the
    # operator can drop their own references before reference_build renders
    # whatever is still missing.
    assert GATE_ORDER == ("outline", "entity", "references", "script", "timeline", "video")
    assert tuple(gate.gate for gate in GATE_CONTRACTS) == GATE_ORDER
    assert tuple(name for name, _key in GATE_APPROVAL_KEYS) == GATE_ORDER

    approved: list[str] = []
    for gate in GATE_CONTRACTS:
        assert list(gate.requires_approved) == approved
        assert gate.stop_after in {node.key for node in AGENT_PIPELINE}
        assert gate.evidence
        approved.append(gate.gate)


def test_directing_payload_exposes_stop_and_resume_contract() -> None:
    payload = pipeline_graph_payload()
    contract = continue_contract_for_status("script_review")

    assert payload["nodes"][0]["key"] == "source_freeze"
    assert payload["gates"][0]["stop_after"] == "scene_outline"
    assert contract is not None
    assert contract["gate"] == "script"
    assert contract["continue_operation"] == "frame_generation"
    assert contract["resume_phase"] is None
    assert continue_contract_for_status("generating_script") is None
    assert continue_contract_for_status("entity_review") is not None
    assert continue_contract_for_status("entity_review")["continue_operation"] == (
        "reference_build"
    )
    # reference_build stays a render-only operation (no authoring phase).
    assert continue_contract_for_status("entity_review")["resume_phase"] is None
    assert continue_contract_for_status("reference_review") is not None
    assert continue_contract_for_status("reference_review")["continue_operation"] == (
        "script_generation"
    )


def test_worker_resume_phases_are_derived_from_continue_contracts() -> None:
    expected = {
        "atom_outline": 1,
        "skeleton_generation": 1,
        "preproduction_build": 2,
        "reference_build": None,
    }
    # `export` is now a routable operation of its own: northstar stage 5 ends at
    # GATE video and stage 6 export is that gate's continuation, so it is no
    # longer chained as a child of the video_generation job.
    expected.update(
        {gate.continue_operation: gate.resume_phase for gate in GATE_CONTRACTS}
    )
    expected.update(
        {
            "preproduction_build": None,
            "frame_generation": 4,
            "media_restyle": None,
            "media_style_change": None,
            # WP-11 O6: edits rendered frames in place; no authoring phase.
            "entity_swap": None,
        }
    )
    assert DIRECT_PHASE_BY_OPERATION == expected
    assert expected["export"] is None
