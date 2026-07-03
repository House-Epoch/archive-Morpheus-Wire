"""visual_consistency_chunk — single vision-LLM call evaluating ≤8 frames.

Inputs:
- media_metadata snapshots for each frame in the chunk (must include
  local_abs_path; frames missing locally are skipped from the LLM call
  and emitted as needs_edit=false directives)
- one creative_brief snapshot
- chunk_index (0-based)

Output:
- EvaluatorResult whose body is a ChunkEvaluationForm pydantic model
  dumped to dict. The form is validated before return.
"""

from __future__ import annotations

from typing import Any

from pipeline.agent.context._envelope import ContextSnapshot
from pipeline.agent.evaluators._envelope import EvaluatorResult
from pipeline.agent.operations.mass_edit.schema import (
    ChunkEvaluationForm,
    FrameEditDirective,
)
from pipeline.llm.xai_client import XAIClient


_SYSTEM_PROMPT = (
    "You are Morpheus, an automated visual-consistency evaluator for a film "
    "frame pipeline. You will be shown up to 8 frames from the same project "
    "in timeline order, along with the project's creative brief. For each "
    "frame, decide whether an edit is required to fix structural, "
    "compositional, or detail-level inconsistencies with the brief and the "
    "other frames in this chunk. Your output must be a ChunkEvaluationForm "
    "with one FrameEditDirective per input frame, in the same order. "
    "When needs_edit is true, supply a concrete edit_prompt and at least "
    "one issue. Use reference_frame_ids to name peer frames in this chunk "
    "the editor should align to. Never invent frame_ids outside the input."
)


def _build_user_prompt(
    chunk_index: int,
    frame_ids: list[str],
    brief_body: dict[str, Any],
) -> str:
    brief_summary = {
        "title": brief_body.get("title", ""),
        "logline": brief_body.get("logline", ""),
        "synopsis": brief_body.get("synopsis", ""),
        "tone": brief_body.get("tone", ""),
        "genre": brief_body.get("genre", ""),
    }
    return (
        f"chunk_index: {chunk_index}\n"
        f"frame_ids (in order, one per attached image): {frame_ids}\n"
        f"creative_brief: {brief_summary}\n\n"
        "Fill the ChunkEvaluationForm. Emit one FrameEditDirective per "
        "frame_id in the SAME ORDER. If a frame needs no edit, set "
        "needs_edit=false and leave edit_prompt empty. If it needs an edit, "
        "set needs_edit=true, list specific issues, write a clear "
        "edit_prompt, and optionally reference other frame_ids from this "
        "chunk for alignment."
    )


async def evaluate_visual_consistency_chunk(
    *,
    xai_client: XAIClient,
    chunk_index: int,
    media_snapshots: list[ContextSnapshot],
    creative_brief: ContextSnapshot,
) -> EvaluatorResult:
    if not media_snapshots:
        raise ValueError("media_snapshots must contain at least one frame")
    if len(media_snapshots) > 8:
        raise ValueError("chunk size exceeds 8 frames")
    for snap in media_snapshots:
        if snap.kind != "media_metadata":
            raise ValueError(f"expected media_metadata snapshot, got {snap.kind}")
    if creative_brief.kind != "creative_brief":
        raise ValueError(f"expected creative_brief snapshot, got {creative_brief.kind}")

    frame_ids: list[str] = [snap.body["frame_id"] for snap in media_snapshots]
    attached_frame_ids: list[str] = []
    image_paths: list[str] = []
    missing_frame_ids: list[str] = []
    for snap in media_snapshots:
        if snap.body.get("local_exists"):
            attached_frame_ids.append(snap.body["frame_id"])
            image_paths.append(str(snap.body["local_abs_path"]))
        else:
            missing_frame_ids.append(snap.body["frame_id"])

    if not image_paths:
        # Nothing for the LLM to look at; emit no-edit directives for all.
        form = ChunkEvaluationForm(
            chunk_index=chunk_index,
            frame_ids=frame_ids,
            directives=[
                FrameEditDirective(frame_id=fid, needs_edit=False)
                for fid in frame_ids
            ],
        )
        return EvaluatorResult(
            kind="visual_consistency_chunk",
            inputs_ref={
                "chunk_index": chunk_index,
                "frame_ids": frame_ids,
                "missing_frame_ids": missing_frame_ids,
            },
            body=form.model_dump(),
        )

    schema = ChunkEvaluationForm.model_json_schema()
    user_prompt = _build_user_prompt(chunk_index, attached_frame_ids, creative_brief.body)

    raw = await xai_client.generate_json_with_images(
        image_paths=image_paths,
        schema=schema,
        prompt=user_prompt,
        system_prompt=_SYSTEM_PROMPT,
        schema_name="chunk_evaluation_form",
    )

    attached_form = ChunkEvaluationForm.model_validate(raw)
    directives_by_frame_id = {
        directive.frame_id: directive for directive in attached_form.directives
    }
    form = ChunkEvaluationForm(
        chunk_index=chunk_index,
        frame_ids=frame_ids,
        directives=[
            directives_by_frame_id.get(frame_id)
            or FrameEditDirective(frame_id=frame_id, needs_edit=False)
            for frame_id in frame_ids
        ],
    )

    return EvaluatorResult(
        kind="visual_consistency_chunk",
        inputs_ref={
            "chunk_index": chunk_index,
            "frame_ids": frame_ids,
            "missing_frame_ids": missing_frame_ids,
        },
        body=form.model_dump(),
    )
