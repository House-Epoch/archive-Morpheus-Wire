"""Schema round-trip + validator tests for the Media-Tools pydantic types.

Lightweight, no I/O, no LLM. Confirms the schemas haven't drifted and the
declared validators still fire.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from pipeline.agent.context._envelope import ContextSnapshot
from pipeline.agent.evaluators._envelope import EvaluatorResult
from pipeline.agent.operations._envelope import OperationContext
from pipeline.agent.operations.mass_edit.schema import (
    ChunkEvaluationForm,
    ChunkResult,
    ChunkStatus,
    FrameEditDirective,
    FrameIssue,
    FrameScope,
    IssueKind,
    MassEditInput,
    MassEditResult,
    selected_frame_ids,
)
from pipeline.agent.skills.media_tools._schema import (
    EditMediaResult,
    FrameRef,
    MediaRef,
    ProjectRef,
)


# ---- skills/media_tools/_schema.py ----

def test_media_ref_frozen_and_strict():
    ref = MediaRef(project_id="p1", media_id="m1", kind="image", rel_path="frames/composed/f_001_gen.png")
    with pytest.raises(ValidationError):
        # frozen+extra=forbid: assigning an unknown attribute fails at validation
        MediaRef(project_id="p1", media_id="m1", kind="image", rel_path="x.png", oops=1)
    assert ref.kind == "image"


def test_frame_ref_round_trip():
    fr = FrameRef(project_id="p1", frame_id="f_003")
    assert fr.model_dump() == {"project_id": "p1", "frame_id": "f_003"}


def test_edit_media_result_optional_fields():
    res = EditMediaResult(
        media_ref=MediaRef(project_id="p1", media_id="m1", kind="image", rel_path="x.png"),
        artifact_id="abc",
        output_rel_path="x.png",
    )
    assert res.seed is None and res.model is None


# ---- mass_edit schemas ----

def test_frame_edit_directive_requires_prompt_when_editing():
    with pytest.raises(ValidationError):
        FrameEditDirective(frame_id="f_001", needs_edit=True)  # missing edit_prompt
    # Empty/whitespace prompt also fails
    with pytest.raises(ValidationError):
        FrameEditDirective(frame_id="f_001", needs_edit=True, edit_prompt="   ")
    # Skip case accepts no prompt
    FrameEditDirective(frame_id="f_001", needs_edit=False)


def test_chunk_evaluation_form_directive_alignment():
    # Directives must align with frame_ids by index AND id
    with pytest.raises(ValidationError):
        ChunkEvaluationForm(
            chunk_index=0,
            frame_ids=["f_001", "f_002"],
            directives=[
                FrameEditDirective(frame_id="f_002", needs_edit=False),
                FrameEditDirective(frame_id="f_001", needs_edit=False),
            ],
        )
    with pytest.raises(ValidationError):
        ChunkEvaluationForm(
            chunk_index=0,
            frame_ids=["f_001", "f_002"],
            directives=[FrameEditDirective(frame_id="f_001", needs_edit=False)],
        )


def test_chunk_evaluation_form_size_bounded():
    with pytest.raises(ValidationError):
        ChunkEvaluationForm(
            chunk_index=0,
            frame_ids=[f"f_{i:03d}" for i in range(9)],  # 9 > max_length=8
            directives=[
                FrameEditDirective(frame_id=f"f_{i:03d}", needs_edit=False)
                for i in range(9)
            ],
        )


def test_mass_edit_input_scope_and_chunk_size():
    inp = MassEditInput(project_id="p1", scope="all_frames", chunk_size=8)
    assert inp.chunk_size == 8
    scope = FrameScope(frame_ids=["f_001", "f_003"])
    inp2 = MassEditInput(project_id="p1", scope=scope, chunk_size=4)
    assert isinstance(inp2.scope, FrameScope)
    # chunk_size bounded
    with pytest.raises(ValidationError):
        MassEditInput(project_id="p1", chunk_size=0)
    with pytest.raises(ValidationError):
        MassEditInput(project_id="p1", chunk_size=9)


def test_selected_frame_ids_preserves_timeline_order():
    timeline = [FrameRef(project_id="p1", frame_id=f) for f in ["f_001", "f_002", "f_003", "f_004"]]
    # Scope referring to frames out of order: result still matches timeline order
    out = selected_frame_ids(FrameScope(frame_ids=["f_003", "f_001", "f_005"]), timeline)
    assert out == ["f_001", "f_003"]  # f_005 dropped; order = timeline order
    # all_frames returns the full timeline
    assert selected_frame_ids("all_frames", timeline) == [f.frame_id for f in timeline]


def test_issue_kind_literal_enforced():
    FrameIssue(kind="visual_mismatch", description="x")
    with pytest.raises(ValidationError):
        FrameIssue(kind="not_a_real_kind", description="x")  # type: ignore[arg-type]


# ---- envelopes ----

def test_context_snapshot_frozen():
    snap = ContextSnapshot(kind="manifest", project_id="p1", body={"a": 1})
    with pytest.raises(ValidationError):
        # frozen — can't mutate via constructor with extra
        ContextSnapshot(kind="manifest", project_id="p1", body={}, extras="nope")


def test_evaluator_result_has_call_id():
    res = EvaluatorResult(kind="x", body={"foo": "bar"})
    assert isinstance(res.evaluator_call_id, str) and len(res.evaluator_call_id) >= 8


def test_operation_context_snapshots_filter():
    snaps = [
        ContextSnapshot(kind="manifest", project_id="p1", body={}),
        ContextSnapshot(kind="creative_brief", project_id="p1", body={}),
        ContextSnapshot(kind="creative_brief", project_id="p1", body={"more": True}),
    ]
    ctx = OperationContext(project_id="p1", job_key="op:test", context_snapshots=snaps)
    assert len(ctx.snapshots_of("creative_brief")) == 2
    assert len(ctx.snapshots_of("timeline_state")) == 0
