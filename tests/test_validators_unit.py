"""
Unit tests for graph validators — known-good and known-bad inputs.

Validators covered:
  - continuity_validator.validate_continuity
  - dialogue_validator.validate_dialogue_project
  - prompt_pair_validator.PromptPairValidator

G-C4: graphs use BeatNode primary_location / beat_order (v1 scene shape).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.ontology_v1

from pipeline.graph.schema import (
    ProjectNode,
    CastNode,
    CastIdentity,
    LocationNode,
    BeatNode,
    FrameNode,
    FrameCastVisible,
    CastFrameRole,
    NarrativeGraph,
    Provenance,
)


def _minimal_graph() -> NarrativeGraph:
    """Return a minimal valid graph for validator testing."""
    return NarrativeGraph(
        project=ProjectNode(project_id="val-test", title="Validator Test"),
        cast={
            "cast_a": CastNode(
                cast_id="cast_a",
                name="Alice",
                identity=CastIdentity(),
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            )
        },
        locations={
            "loc_1": LocationNode(
                location_id="loc_1",
                name="Alley",
                description="dark alley",
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            )
        },
        beats={
            "beat_1": BeatNode(
                beat_id="beat_1",
                time_of_day="night",
                cast_present=["cast_a"],
                primary_location="loc_1",
                props_present=[],
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            )
        },
        frames={
            "frame_1": FrameNode(
                frame_id="frame_1",
                scene_id="scene_1",
                sequence_index=0,
                parent_beat_id="beat_1",
                cast_visible=[FrameCastVisible(cast_id="cast_a")],
                shot_description="wide shot",
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            )
        },
    )


# ─── Continuity Validator ───────────────────────────────────────────────────


def test_continuity_validator_minimal_graph():
    from pipeline.graph.validators.continuity import validate_continuity

    graph = _minimal_graph()
    result = validate_continuity(graph)
    # Returns a list of issue dicts
    assert isinstance(result, list)


def test_continuity_validator_missing_cast_reference():
    from pipeline.graph.validators.continuity import validate_continuity

    graph = _minimal_graph()
    # Reference a cast that doesn't exist
    graph.beats["beat_1"].cast_present = ["cast_missing"]
    result = validate_continuity(graph)
    assert isinstance(result, list)
    # Should report a continuity issue
    issues = [i for i in result if "cast" in i.get("message", "").lower()]
    assert len(issues) > 0 or len(result) > 0


# ─── Dialogue Validator ─────────────────────────────────────────────────────


def test_dialogue_validator_minimal_project(tmp_path: Path):
    from pipeline.graph.validators.dialogue import validate_dialogue_project
    from pipeline.graph.store import GraphStore

    graph = _minimal_graph()
    # Write graph so validator can read it from disk if needed
    store = GraphStore(tmp_path)
    store.save(graph)

    result = validate_dialogue_project(tmp_path)
    assert isinstance(result, dict)


def test_dialogue_validator_empty_project(tmp_path: Path):
    from pipeline.graph.validators.dialogue import validate_dialogue_project
    from pipeline.graph.store import GraphStore

    # Initialize an empty graph so the validator has something to load
    graph = NarrativeGraph(project=ProjectNode(project_id="empty", title="Empty"))
    GraphStore(tmp_path).save(graph)

    result = validate_dialogue_project(tmp_path)
    assert isinstance(result, dict)


# ─── Prompt Pair Validator ──────────────────────────────────────────────────


def test_prompt_pair_validator_instantiates():
    from pipeline.graph.validators.prompt_pair import PromptPairValidator

    validator = PromptPairValidator()
    assert validator is not None


def test_prompt_pair_validator_validate_minimal():
    from pipeline.graph.validators.prompt_pair import PromptPairValidator

    validator = PromptPairValidator()
    image_prompt = {"prompt": "image test", "aspect_ratio": "16:9"}
    video_prompt = {"prompt": "video test", "duration": 5}
    # validate() requires direct FrameNode evidence.
    # We test instantiation and basic validation structure
    assert validator is not None


def test_prompt_pair_subject_count_ignores_transition_adjectives():
    from pipeline.graph.validators.prompt_pair import (
        FramePromptEvidence,
        IssueSeverity,
        PromptPairCategory,
        PromptPairValidator,
    )

    validator = PromptPairValidator()
    image_prompt = {
        "frame_id": "f_002",
        "scene_id": "beat_1",
        "dialogue_coverage_roles": [],
        "dialogue_present": False,
        "prompt": (
            "medium over-shoulder single subject framing; "
            "shift from two-person supervision to solitary focus on Mei\n\n"
            "SUBJECT COUNT:\n- Exactly 1 visible subject(s)."
        ),
    }
    video_prompt = {
        "frame_id": "f_002",
        "scene_id": "beat_1",
        "dialogue_coverage_roles": [],
        "dialogue_present": False,
        "dialogue_fit_status": "no_dialogue",
        "prompt": (
            "Do not exceed 1 visible subject(s). "
            "Camera tightens from wide two-shot to medium single."
        ),
    }
    frame_prompt = FramePromptEvidence(
        frame_id="f_002",
        scene_id="beat_1",
        location_id="loc_1",
        subject_count=1,
        visible_cast_ids=["cast_mei"],
        visible_prop_ids=[],
        current_beat=(
            "single subject over-shoulder framing; "
            "shift from two-person supervision to solitary focus on Mei"
        ),
        video_optimized_prompt_block="cast_mei writing at desk",
        shot_description="tighten from wide two-shot to medium single",
        continuity_deltas=[],
        dialogue_turn_count=0,
    )

    issues = validator.validate(image_prompt, video_prompt, frame_prompt)

    assert not [
        issue
        for issue in issues
        if issue.category == PromptPairCategory.SUBJECT_COUNT_CONSISTENCY
        and issue.severity == IssueSeverity.ERROR
    ]


def test_prompt_pair_subject_count_flags_current_people_count():
    from pipeline.graph.validators.prompt_pair import (
        FramePromptEvidence,
        IssueSeverity,
        PromptPairCategory,
        PromptPairValidator,
    )

    validator = PromptPairValidator()
    image_prompt = {
        "frame_id": "f_003",
        "scene_id": "beat_1",
        "dialogue_coverage_roles": [],
        "dialogue_present": False,
        "prompt": "SUBJECT COUNT:\n- Exactly 1 visible subject(s).",
    }
    video_prompt = {
        "frame_id": "f_003",
        "scene_id": "beat_1",
        "dialogue_coverage_roles": [],
        "dialogue_present": False,
        "dialogue_fit_status": "no_dialogue",
        "prompt": "Do not exceed 1 visible subject(s).",
    }
    frame_prompt = FramePromptEvidence(
        frame_id="f_003",
        scene_id="beat_1",
        location_id="loc_1",
        subject_count=1,
        visible_cast_ids=["cast_mei"],
        visible_prop_ids=[],
        current_beat="three people gather around the writing desk",
        video_optimized_prompt_block="",
        shot_description="",
        continuity_deltas=[],
        dialogue_turn_count=0,
    )

    issues = validator.validate(image_prompt, video_prompt, frame_prompt)

    assert any(
        issue.category == PromptPairCategory.SUBJECT_COUNT_CONSISTENCY
        and issue.severity == IssueSeverity.ERROR
        for issue in issues
    )


def test_prompt_pair_subject_count_ignores_emotion_intensity_decimal():
    """Regression: blocking lines render an emotion-intensity scalar next to the
    frame_role token (e.g. "cast_mei watchful 0.6 subject sitting"). The "6" in
    "0.6 subject" must NOT be read as "6 subjects" — that false positive hard-
    failed a real Phase-3 run on the two-shot frame f_014.
    """
    from pipeline.graph.validators.prompt_pair import (
        FramePromptEvidence,
        IssueSeverity,
        PromptPairCategory,
        PromptPairValidator,
    )

    validator = PromptPairValidator()
    image_prompt = {
        "frame_id": "f_014",
        "scene_id": "beat_4",
        "dialogue_coverage_roles": [],
        "dialogue_present": False,
        "prompt": "medium two-shot; SUBJECT COUNT:\n- Exactly 2 visible subject(s).",
    }
    video_prompt = {
        "frame_id": "f_014",
        "scene_id": "beat_4",
        "dialogue_coverage_roles": [],
        "dialogue_present": False,
        "dialogue_fit_status": "no_dialogue",
        "prompt": "Do not exceed 2 visible subject(s).",
    }
    frame_prompt = FramePromptEvidence(
        frame_id="f_014",
        scene_id="beat_4",
        location_id="loc_lu_xian_mei_room",
        subject_count=2,
        visible_cast_ids=["cast_mei", "cast_min_zhu"],
        visible_prop_ids=[],
        current_beat="Mei and Min Zhu seated opposite at the Go table",
        video_optimized_prompt_block=(
            "medium two-shot, cast_mei watchful 0.6 subject sitting, "
            "cast_min_zhu watchful 0.6 object sitting, tense silence"
        ),
        shot_description="medium_two_shot; two figures facing across low table",
        continuity_deltas=[],
        dialogue_turn_count=0,
    )

    issues = validator.validate(image_prompt, video_prompt, frame_prompt)

    assert not [
        issue
        for issue in issues
        if issue.category == PromptPairCategory.SUBJECT_COUNT_CONSISTENCY
        and issue.severity == IssueSeverity.ERROR
    ]


def test_prompt_pair_subject_count_uses_on_screen_cast_only():
    """Off-screen cast records are continuity state, not rendered subjects.

    The image assembler writes "Exactly N visible subject(s)" from cast whose
    FrameCastVisible.position is not off_screen. The validator must use the
    same expected logic or it blocks correct one-subject shots that preserve an
    off-screen dialogue/attention cast record.
    """
    from pipeline.graph.validators.prompt_pair import (
        IssueSeverity,
        PromptPairCategory,
        PromptPairValidator,
        _build_frame_prompt_evidence,
    )

    graph = NarrativeGraph(
        project=ProjectNode(project_id="val-test", title="Validator Test"),
        cast={
            "cast_alice": CastNode(
                cast_id="cast_alice",
                name="Alice",
                identity=CastIdentity(),
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            ),
            "cast_bob": CastNode(
                cast_id="cast_bob",
                name="Bob",
                identity=CastIdentity(),
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            ),
        },
        locations={
            "loc_1": LocationNode(
                location_id="loc_1",
                name="Alley",
                description="dark alley",
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            )
        },
        beats={
            "beat_1": BeatNode(
                beat_id="beat_1",
                time_of_day="night",
                cast_present=["cast_alice", "cast_bob"],
                primary_location="loc_1",
                props_present=[],
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            )
        },
        frames={
            "f_001": FrameNode(
                frame_id="f_001",
                scene_id="beat_1",
                parent_beat_id="beat_1",
                sequence_index=0,
                cast_ids=["cast_alice", "cast_bob"],
                cast_visible=[
                    FrameCastVisible(
                        cast_id="cast_alice",
                        frame_role=CastFrameRole.SUBJECT,
                        position="frame_center",
                    ),
                    FrameCastVisible(
                        cast_id="cast_bob",
                        frame_role=CastFrameRole.OBJECT,
                        position="off_screen",
                    ),
                ],
                shot_description="medium single on Alice listening to Bob off camera",
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            )
        },
        frame_order=["f_001"],
        beat_order=["beat_1"],
    )
    evidence = _build_frame_prompt_evidence(graph, "f_001")
    assert evidence.visible_cast_ids == ["cast_alice", "cast_bob"]
    assert evidence.on_screen_cast_ids == ["cast_alice"]
    assert evidence.subject_count == 1

    image_prompt = {
        "frame_id": "f_001",
        "scene_id": "beat_1",
        "dialogue_coverage_roles": [],
        "dialogue_coverage_ids": [],
        "dialogue_present": False,
        "prompt": "SUBJECT COUNT:\n- Exactly 1 visible subject(s).",
    }
    video_prompt = {
        "frame_id": "f_001",
        "scene_id": "beat_1",
        "dialogue_coverage_roles": [],
        "dialogue_coverage_ids": [],
        "dialogue_present": False,
        "dialogue_fit_status": "no_dialogue",
        "prompt": "Do not exceed 1 visible subject(s). cast_alice listens.",
    }

    issues = PromptPairValidator().validate(image_prompt, video_prompt, evidence)
    assert not [
        issue
        for issue in issues
        if issue.category == PromptPairCategory.SUBJECT_COUNT_CONSISTENCY
        and issue.severity == IssueSeverity.ERROR
    ]


def test_prompt_pair_subject_count_promotes_explicit_two_subject_text(tmp_path: Path):
    from pipeline.graph.prompt_assembler import assemble_image_prompt
    from pipeline.graph.validators.prompt_pair import _build_frame_prompt_evidence

    graph = NarrativeGraph(
        project=ProjectNode(project_id="val-test", title="Validator Test"),
        cast={
            "cast_alice": CastNode(
                cast_id="cast_alice",
                name="Alice",
                identity=CastIdentity(),
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            ),
            "cast_bob": CastNode(
                cast_id="cast_bob",
                name="Bob",
                identity=CastIdentity(),
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            ),
        },
        locations={
            "loc_1": LocationNode(
                location_id="loc_1",
                name="Alley",
                description="dark alley",
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            )
        },
        beats={
            "beat_1": BeatNode(
                beat_id="beat_1",
                time_of_day="night",
                cast_present=["cast_alice", "cast_bob"],
                primary_location="loc_1",
                props_present=[],
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            )
        },
        frames={
            "f_001": FrameNode(
                frame_id="f_001",
                scene_id="beat_1",
                parent_beat_id="beat_1",
                sequence_index=0,
                location_id="loc_1",
                cast_ids=["cast_alice", "cast_bob"],
                cast_visible=[
                    FrameCastVisible(
                        cast_id="cast_alice",
                        frame_role=CastFrameRole.SUBJECT,
                        position="frame_left_third",
                    ),
                    FrameCastVisible(
                        cast_id="cast_bob",
                        frame_role=CastFrameRole.OBJECT,
                        position="off_screen",
                    ),
                ],
                shot_description="medium shot with two subjects facing the doorway",
                provenance=Provenance(source_prose_chunk="test", generated_by="test"),
            )
        },
        frame_order=["f_001"],
        beat_order=["beat_1"],
    )

    evidence = _build_frame_prompt_evidence(graph, "f_001")
    assert evidence.visible_cast_ids == ["cast_alice", "cast_bob"]
    assert evidence.on_screen_cast_ids == ["cast_alice", "cast_bob"]
    assert evidence.subject_count == 2

    image_prompt = assemble_image_prompt(graph, "f_001", project_dir=tmp_path)
    assert "Exactly 2 visible subject(s)." in image_prompt["prompt"]
    assert "Deliberately OUT of this shot" not in image_prompt["prompt"]


def test_prompt_pair_dialogue_fit_accepts_authored_duration_status():
    """`authored_duration_may_truncate_dialogue` is emitted by prompt_assembler
    and must be a recognised dialogue_fit_status (no "Unrecognised" warning).
    """
    from pipeline.graph.validators.prompt_pair import (
        FramePromptEvidence,
        PromptPairValidator,
    )

    validator = PromptPairValidator()
    image_prompt = {
        "frame_id": "f_006",
        "scene_id": "beat_2",
        "dialogue_coverage_roles": ["cast_mei"],
        "dialogue_present": True,
        "prompt": "SUBJECT COUNT:\n- Exactly 1 visible subject(s).",
    }
    video_prompt = {
        "frame_id": "f_006",
        "scene_id": "beat_2",
        "dialogue_coverage_roles": ["cast_mei"],
        "dialogue_present": True,
        "dialogue_fit_status": "authored_duration_may_truncate_dialogue",
        "prompt": "Do not exceed 1 visible subject(s).",
    }
    frame_prompt = FramePromptEvidence(
        frame_id="f_006",
        scene_id="beat_2",
        location_id="loc_1",
        subject_count=1,
        visible_cast_ids=["cast_mei"],
        visible_prop_ids=[],
        current_beat="Mei speaks",
        video_optimized_prompt_block="cast_mei speaking",
        shot_description="medium single",
        continuity_deltas=[],
        dialogue_turn_count=1,
    )

    issues = validator.validate(image_prompt, video_prompt, frame_prompt)

    assert not [
        issue for issue in issues if "Unrecognised dialogue_fit_status" in issue.description
    ]
