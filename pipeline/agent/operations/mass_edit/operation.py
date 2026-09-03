"""mass_edit operation body — sequential ≤8-frame chunks.

Per chunk:
  1. Read media_metadata for each frame in the chunk
  2. Reuse the creative_brief snapshot taken once at op start
  3. Call visual_consistency_chunk evaluator (single vision LLM call)
  4. For each directive with needs_edit=true, call edit_media in parallel
  5. Append ChunkResult

No manifest commit yet — that's slice B-2 (bridge route + orchestrator
commit + pipeline_jobs status updates). For B-1c the operation runs
synchronously and returns MassEditResult; chunk status is "committed"
when all skills succeed (even though no manifest write happens). Status
is "failed" when any skill raises; "skipped_no_edits" when the form
flags zero edits.

Halt-on-failure preserves earlier chunks: on a chunk failure the loop
stops and MassEditResult.halted_at_chunk_index is set.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from pipeline.agent.context.read_creative_brief import read_creative_brief
from pipeline.agent.context.read_media_metadata import read_media_metadata
from pipeline.agent.context.read_timeline_state import read_timeline_state
from pipeline.agent.evaluators.visual_consistency_chunk import (
    evaluate_visual_consistency_chunk,
)
from pipeline.agent.operations.media_tools.revisions import (
    ensure_media_head_local,
    sync_media_commit_to_cloud,
)
from pipeline.agent.skills.media_tools._schema import MediaRef
from pipeline.agent.skills.media_tools.edit_media import (
    EditMediaInput,
    run_edit_media,
)
from pipeline.llm.xai_client import XAIClient

from .commit import EditPair, commit_chunk_edits
from .schema import (
    ChunkEvaluationForm,
    ChunkResult,
    ChunkStatus,
    FrameEditDirective,
    MassEditInput,
    MassEditResult,
    selected_frame_ids,
)


logger = logging.getLogger("agent.operations.mass_edit")


def _chunks(seq: list[str], size: int) -> list[list[str]]:
    return [seq[i : i + size] for i in range(0, len(seq), size)]


async def _resolve_chunk_media_refs(
    project_id: str,
    project_dir: Path,
    frame_ids: list[str],
) -> list[Any]:
    snapshots = await asyncio.gather(
        *(read_media_metadata(project_id, project_dir, fid) for fid in frame_ids)
    )
    for snap in snapshots:
        if snap.body.get("local_exists"):
            continue
        rel_path = str(snap.body.get("rel_path") or "")
        if not rel_path:
            continue
        try:
            local_path = await ensure_media_head_local(project_dir, rel_path)
        except FileNotFoundError:
            continue
        snap.body["local_abs_path"] = local_path.as_posix()
        snap.body["local_exists"] = True
    return list(snapshots)


def _frame_id_to_media_ref(project_id: str, frame_id: str, media_body: dict[str, Any]) -> MediaRef:
    return MediaRef(
        project_id=project_id,
        media_id=media_body.get("asset_row_id") or f"frame:{frame_id}",
        kind=media_body.get("kind", "image"),
        rel_path=media_body["rel_path"],
    )


def _enrichment_context_from_directive(directive: FrameEditDirective) -> dict[str, Any]:
    return {"issues": [issue.model_dump() for issue in directive.issues]}


async def _run_one_edit(
    project_id: str,
    project_dir: Path,
    sidecar_url: str,
    http_client: httpx.AsyncClient,
    directive: FrameEditDirective,
    media_by_frame: dict[str, dict[str, Any]],
):
    head_body = media_by_frame[directive.frame_id]
    media_ref = _frame_id_to_media_ref(project_id, directive.frame_id, head_body)
    reference_refs = [
        _frame_id_to_media_ref(project_id, ref_fid, media_by_frame[ref_fid])
        for ref_fid in directive.reference_frame_ids
        if ref_fid in media_by_frame
    ]
    inp = EditMediaInput(
        media_ref=media_ref,
        user_prompt=directive.edit_prompt or "",
        enrichment_context=_enrichment_context_from_directive(directive),
        reference_media_refs=reference_refs,
    )
    return await run_edit_media(
        inp=inp,
        project_dir=project_dir,
        sidecar_url=sidecar_url,
        http_client=http_client,
    )


OnChunkComplete = Callable[[int, int, "ChunkResult"], Awaitable[None]]


async def run_mass_edit(
    *,
    inp: MassEditInput,
    project_dir: Path,
    sidecar_url: str,
    xai_client: XAIClient,
    http_client: httpx.AsyncClient | None = None,
    on_chunk_complete: OnChunkComplete | None = None,
) -> MassEditResult:
    timeline_snapshot = read_timeline_state(inp.project_id, project_dir)
    timeline_frames = timeline_snapshot.body.get("frames") or []
    timeline_frame_ids = [f.get("id") or f.get("frameId") or f.get("frame_id") for f in timeline_frames]
    timeline_frame_ids = [fid for fid in timeline_frame_ids if fid]
    if not timeline_frame_ids:
        logger.warning("mass_edit: project %s has no timeline frames", inp.project_id)
        return MassEditResult(project_id=inp.project_id)

    # Build minimal FrameRef list for selected_frame_ids ordering helper.
    from pipeline.agent.skills.media_tools._schema import FrameRef

    ordered_refs = [FrameRef(project_id=inp.project_id, frame_id=fid) for fid in timeline_frame_ids]
    selected = selected_frame_ids(inp.scope, ordered_refs)
    if not selected:
        logger.info("mass_edit: scope resolved to zero frames")
        return MassEditResult(project_id=inp.project_id)

    brief_snapshot = read_creative_brief(inp.project_id, project_dir)

    chunks = _chunks(selected, inp.chunk_size)
    total_chunks = len(chunks)
    own_http = http_client is None
    client = http_client or httpx.AsyncClient(timeout=180.0)
    result = MassEditResult(project_id=inp.project_id)

    async def _notify(chunk_result: ChunkResult) -> None:
        if on_chunk_complete is None:
            return
        try:
            await on_chunk_complete(chunk_result.chunk_index, total_chunks, chunk_result)
        except Exception:
            logger.exception(
                "mass_edit: on_chunk_complete callback raised; continuing chunk loop"
            )

    try:
        for chunk_index, chunk_frame_ids in enumerate(chunks):
            media_snapshots = await _resolve_chunk_media_refs(
                inp.project_id, project_dir, chunk_frame_ids
            )
            media_by_frame: dict[str, dict[str, Any]] = {
                snap.body["frame_id"]: snap.body for snap in media_snapshots
            }

            try:
                eval_result = await evaluate_visual_consistency_chunk(
                    xai_client=xai_client,
                    chunk_index=chunk_index,
                    media_snapshots=media_snapshots,
                    creative_brief=brief_snapshot,
                )
            except Exception as exc:  # evaluator failed (LLM error, schema reject, etc.)
                logger.exception("mass_edit: evaluator failed at chunk %d", chunk_index)
                result.chunks.append(
                    ChunkResult(
                        chunk_index=chunk_index,
                        evaluation=ChunkEvaluationForm(
                            chunk_index=chunk_index,
                            frame_ids=chunk_frame_ids,
                            directives=[
                                FrameEditDirective(frame_id=fid, needs_edit=False)
                                for fid in chunk_frame_ids
                            ],
                        ),
                        status="failed",
                        failure_reason=f"evaluator_error: {exc}",
                    )
                )
                result.halted_at_chunk_index = chunk_index
                await _notify(result.chunks[-1])
                break

            form = ChunkEvaluationForm.model_validate(eval_result.body)
            edit_directives = [d for d in form.directives if d.needs_edit]

            if not edit_directives:
                result.chunks.append(
                    ChunkResult(
                        chunk_index=chunk_index,
                        evaluation=form,
                        status="skipped_no_edits",
                    )
                )
                await _notify(result.chunks[-1])
                continue

            try:
                skill_results = await asyncio.gather(
                    *(
                        _run_one_edit(
                            inp.project_id,
                            project_dir,
                            sidecar_url,
                            client,
                            d,
                            media_by_frame,
                        )
                        for d in edit_directives
                    )
                )
            except Exception as exc:
                logger.exception("mass_edit: skill failed at chunk %d", chunk_index)
                result.chunks.append(
                    ChunkResult(
                        chunk_index=chunk_index,
                        evaluation=form,
                        status="failed",
                        failure_reason=f"skill_error: {exc}",
                    )
                )
                result.halted_at_chunk_index = chunk_index
                await _notify(result.chunks[-1])
                break

            # Build commit pairs: each skill_result's MediaRef has the
            # rendered (new) artifact at output_rel_path; the head we want
            # to displace is the directive's source frame head.
            edit_pairs = [
                EditPair(
                    head_rel_path=media_by_frame[d.frame_id]["rel_path"],
                    new_artifact_rel_path=sr.output_rel_path,
                )
                for d, sr in zip(edit_directives, skill_results, strict=True)
            ]
            outcome = commit_chunk_edits(project_dir, edit_pairs)

            chunk_status: ChunkStatus = (
                "committed" if not outcome.failed_pairs else "failed"
            )
            failure_reason = (
                None
                if not outcome.failed_pairs
                else "; ".join(reason for _, reason in outcome.failed_pairs)
            )

            result.chunks.append(
                ChunkResult(
                    chunk_index=chunk_index,
                    evaluation=form,
                    skill_results=list(skill_results),
                    manifest_commit_id=outcome.commit_id,
                    status=chunk_status,
                    failure_reason=failure_reason,
                )
            )
            result.total_frames_edited += len(outcome.committed_pairs)
            if outcome.committed_pairs:
                try:
                    await sync_media_commit_to_cloud(project_dir, outcome.committed_pairs)
                except Exception as exc:
                    chunk_status = "failed"
                    failure_reason = f"durable_publish_failed: {type(exc).__name__}: {exc}"
                    result.chunks[-1].status = chunk_status
                    result.chunks[-1].failure_reason = failure_reason
                    result.total_frames_edited -= len(outcome.committed_pairs)
                    result.halted_at_chunk_index = chunk_index
                    await _notify(result.chunks[-1])
                    break
            if outcome.failed_pairs:
                result.halted_at_chunk_index = chunk_index
                await _notify(result.chunks[-1])
                break
            await _notify(result.chunks[-1])
    finally:
        if own_http:
            await client.aclose()

    return result
