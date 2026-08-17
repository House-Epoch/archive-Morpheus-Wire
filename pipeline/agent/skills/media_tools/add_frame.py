"""add_frame skill â€” generate a candidate image AND splice it into the
project manifest so the new frame shows up in the studio timeline at
the chosen gap.

v2 scope:
1. Generate the image via /internal/fresh-generation with the user prompt.
2. Save at frames/composed/{new_frame_id}_gen.png (conventional head
   path so workspace_media's resolver picks it up).
3. Pick a fresh frame_id by parsing existing f_NNN ids and incrementing
   the max numeric suffix.
4. Read project_manifest.json. Determine the insertion index from the
   after_frame_id / before_frame_id anchors. Bump every subsequent
   frame's sequenceIndex by 1 to make room. Insert a new frame entry
   with the user's prompt as narrativeBeat, inheriting the neighboring
   scene's sceneId so the timeline-layout grouping stays sensible.
5. Atomically rewrite project_manifest.json and invalidate the
   workspace-snapshot cache so the next /api/projects/{id}/workspace
   call re-materializes the timeline with the new frame in place.

What stays out of scope: scene-pack graph nodes, cast/prop bibles,
prompt-sheet generation, graph-side cast_visible declarations â€” the
pipeline normally produces those during phase-3 graph build, and
populating them here would replicate too much pipeline logic.
The studio's frame resolver tolerates missing fields gracefully, so
the inserted frame renders cleanly with what we have.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

from core.service_ports import sidecar_url as _default_sidecar_url

import httpx
from pydantic import BaseModel, ConfigDict, Field

from core.usage_tracking import usage_job_forward_headers
from pipeline.agent.operations.edit_ledger import append_ledger_entry
from pipeline.agent.operations.media_tools.revisions import ensure_media_head_local
from pipeline.agent.operations.transaction import edited_project
from pipeline.agent.skills.media_tools._schema import MediaRef
from pipeline.graph.runtime_state import save_graph_projection
from pipeline.graph.schema import FrameNode
from pipeline.graph.store import GraphStore
from web.workspace_state import invalidate_workspace_snapshot_cache


logger = logging.getLogger("agent.skills.media_tools.add_frame")


DEFAULT_TIMEOUT_SECONDS = 180.0
FRAME_ID_RE = re.compile(r"^f_(\d+)$")


class AddFrameInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    project_id: str
    prompt: str = Field(min_length=1)
    after_frame_id: str | None = Field(
        default=None, description="The frame the candidate sits after",
    )
    before_frame_id: str | None = Field(
        default=None, description="The frame the candidate sits before",
    )
    size: str = "landscape_16_9"
    output_format: str = "png"
    reference_media_refs: list[MediaRef] = Field(default_factory=list)
    idempotency_key: str | None = None


class AddFrameResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    candidate_media_ref: MediaRef
    frame_id: str
    output_rel_path: str
    sequence_index: int
    artifact_id: str
    prediction_id: str | None = None
    model: str | None = None
    after_frame_id: str | None
    before_frame_id: str | None
    inserted_in_manifest: bool
    inserted_in_graph: bool = False
    rolled_back: bool = False
    error: str | None = None


def _next_frame_id(existing_ids: list[str]) -> str:
    max_n = 0
    for fid in existing_ids:
        m = FRAME_ID_RE.match(fid or "")
        if m:
            try:
                max_n = max(max_n, int(m.group(1)))
            except ValueError:
                pass
    return f"f_{max_n + 1:03d}"


def _splice_into_manifest(
    project_dir: Path,
    new_frame_id: str,
    user_prompt: str,
    after_frame_id: str | None,
    before_frame_id: str | None,
) -> int:
    """Insert new_frame_id into project_manifest.json with bumped sequenceIndex.

    Returns the assigned sequenceIndex. The caller has already written
    the candidate PNG; this just slots a manifest entry in.
    """

    manifest_path = project_dir / "project_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"project_manifest.json missing at {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    frames = manifest.get("frames")
    if not isinstance(frames, list):
        manifest["frames"] = []
        frames = manifest["frames"]

    # Determine insertion index by frame_id anchors. Prefer after_frame_id;
    # fall back to before_frame_id; fall back to append.
    insert_at = len(frames)
    if after_frame_id:
        for i, f in enumerate(frames):
            if isinstance(f, dict) and f.get("frameId") == after_frame_id:
                insert_at = i + 1
                break
    elif before_frame_id:
        for i, f in enumerate(frames):
            if isinstance(f, dict) and f.get("frameId") == before_frame_id:
                insert_at = i
                break

    # Bump sequenceIndex of frames at or after insert_at by 1.
    for i in range(insert_at, len(frames)):
        f = frames[i]
        if not isinstance(f, dict):
            continue
        try:
            current = int(f.get("sequenceIndex", i))
        except (TypeError, ValueError):
            current = i
        f["sequenceIndex"] = current + 1

    # Inherit sceneId / locationId from the neighbor that exists so the
    # grouping stays clean. Prefer the after_frame_id neighbor since the
    # new frame "continues" from it.
    inherit_from: dict[str, Any] = {}
    for ref_id in (after_frame_id, before_frame_id):
        if not ref_id:
            continue
        for f in frames:
            if isinstance(f, dict) and f.get("frameId") == ref_id:
                inherit_from = f
                break
        if inherit_from:
            break

    sequence_index = insert_at  # the new frame gets the freshly vacated slot
    new_entry: dict[str, Any] = {
        "frameId": new_frame_id,
        "beatId": inherit_from.get("beatId", ""),
        "sceneId": inherit_from.get("sceneId", ""),
        "sequenceIndex": sequence_index,
        "castIds": list(inherit_from.get("castIds", []) or []),
        "locationId": inherit_from.get("locationId", ""),
        "propIds": list(inherit_from.get("propIds", []) or []),
        "narrativeBeat": user_prompt,
        "videoOptimizedPromptBlock": "",
        "sourceText": "",
        "dialogue": "",
        "backgroundVisualDescription": "",
        "sfxDescription": "",
        "atmosphericSoundDescription": "",
        "shotDescription": "",
        "addedVia": "media-tools.add_frame",
        "addedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    frames.insert(insert_at, new_entry)

    tmp_path = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, manifest_path)
    try:
        invalidate_workspace_snapshot_cache(project_dir)
    except Exception:
        logger.warning("invalidate_workspace_snapshot_cache failed; UI may need a manual refresh")
    return sequence_index


def _splice_into_graph(
    project_dir: Path,
    new_frame_id: str,
    sequence_index: int,
    user_prompt: str,
    composed_image_rel: str,
    after_frame_id: str | None,
    before_frame_id: str | None,
) -> bool:
    """Create a FrameNode for the new frame in the project graph.

    Inherits scene_id / parent_beat_id / cast bindings / location from
    the neighbor so the new node slots into the same scene/beat
    grouping. Bumps sequence_index of every existing frame at or after
    the insertion point by +1 (mirrors the manifest splice). Returns
    True on success, False if the graph store is absent or the write
    fails (best-effort; the manifest splice is already committed).
    """

    store = GraphStore(project_dir)
    if not store.exists():
        # Manifest-only / legacy project: no graph to keep in sync. Not a
        # failure â€” the caller leaves the committed manifest entry in place.
        return False
    # From here the graph store exists, so any failure is a real
    # inconsistency risk and must propagate so the caller can roll the
    # manifest back rather than leaving manifest and graph disagreeing.
    graph = store.load()

    # Inherit from neighbor (prefer after_frame_id since the new frame
    # "continues from" it).
    inherit_frame_id = after_frame_id or before_frame_id
    inherit: FrameNode | None = None
    if inherit_frame_id:
        inherit = graph.frames.get(inherit_frame_id)

    # Bump sequence_index of frames at or after the insertion point.
    for fnode in graph.frames.values():
        try:
            current = int(fnode.sequence_index)
        except (TypeError, ValueError):
            continue
        if current >= sequence_index:
            fnode.sequence_index = current + 1

    new_node = FrameNode(
        frame_id=new_frame_id,
        scene_id=(inherit.beat_id if inherit else ""),
        sequence_index=sequence_index,
        parent_beat_id=(inherit.parent_beat_id if inherit else ""),
        cast_visible=list(inherit.cast_visible) if inherit else [],
        cast_ids=list(inherit.cast_ids) if inherit else [],
        prop_visible=list(inherit.prop_visible) if inherit else [],
        prop_ids=list(inherit.prop_ids) if inherit else [],
        location_id=(inherit.location_id if inherit else None),
        time_of_day=(inherit.time_of_day if inherit else None),
        narrative_beat=user_prompt,
        shot_description="",
        composed_image_path=composed_image_rel,
        status="image_composed",
    )

    graph.frames[new_frame_id] = new_node

    # The manifest is re-materialized from graph.frame_order, so a new frame
    # must be inserted into frame_order (and its beat's frame_ids) or it would
    # be dropped from the refreshed manifest and invisible to ordered reads.
    order = getattr(graph, "frame_order", None)
    if isinstance(order, list) and new_frame_id not in order:
        if after_frame_id and after_frame_id in order:
            order.insert(order.index(after_frame_id) + 1, new_frame_id)
        elif before_frame_id and before_frame_id in order:
            order.insert(order.index(before_frame_id), new_frame_id)
        else:
            order.append(new_frame_id)
    target_beat_id = getattr(new_node, "beat_id", "") or (inherit.beat_id if inherit else "")
    beat = (getattr(graph, "beats", None) or {}).get(target_beat_id) if target_beat_id else None
    beat_frame_ids = getattr(beat, "frame_ids", None) if beat is not None else None
    if isinstance(beat_frame_ids, list) and new_frame_id not in beat_frame_ids:
        if after_frame_id and after_frame_id in beat_frame_ids:
            beat_frame_ids.insert(beat_frame_ids.index(after_frame_id) + 1, new_frame_id)
        else:
            beat_frame_ids.append(new_frame_id)

    save_graph_projection(graph, project_dir, store=store)
    return True


async def run_add_frame(
    *,
    inp: AddFrameInput,
    project_dir: Path,
    sidecar_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> AddFrameResult:
    sidecar_url = (sidecar_url or _default_sidecar_url()).rstrip("/")
    project_dir_str = str(project_dir)

    manifest_path = project_dir / "project_manifest.json"
    existing_ids: list[str] = []
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for f in manifest.get("frames") or []:
                if isinstance(f, dict):
                    fid = str(f.get("frameId") or "").strip()
                    if fid:
                        existing_ids.append(fid)
        except Exception:
            logger.exception("add_frame: failed to read manifest while picking new frame id")
    new_frame_id = _next_frame_id(existing_ids)
    output_rel = f"frames/composed/{new_frame_id}_gen.{inp.output_format.lower().lstrip('.') or 'png'}"
    output_abs = os.path.join(project_dir_str, output_rel)
    os.makedirs(os.path.dirname(output_abs), exist_ok=True)

    body: dict[str, Any] = {
        "prompt": inp.prompt,
        "size": inp.size,
        "output_path": output_abs,
        "output_format": inp.output_format,
    }
    reference_abs: list[str] = []
    for ref in inp.reference_media_refs:
        try:
            abs_ref = await ensure_media_head_local(project_dir, ref.rel_path)
        except FileNotFoundError:
            logger.warning("add_frame skipping missing reference: %s", ref.rel_path)
            continue
        reference_abs.append(str(abs_ref))
    body["reference_images"] = reference_abs

    own = http_client is None
    client = http_client or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT_SECONDS)
    try:
        response = await client.post(f"{sidecar_url}/internal/fresh-generation", json=body, headers=usage_job_forward_headers())
        response.raise_for_status()
        result = response.json()
    finally:
        if own:
            await client.aclose()

    output_path_from_result = result.get("path") or output_abs
    output_rel_resolved = os.path.relpath(output_path_from_result, project_dir_str)

    inserted = False
    inserted_in_graph = False
    rolled_back = False
    error: str | None = None
    sequence_index = -1
    graph_present = GraphStore(project_dir).exists()

    # All-or-nothing: protect the manifest (and graph file when present) with
    # the shared transaction context so a graph-splice failure after the
    # manifest commit rolls BOTH back, instead of leaving them disagreeing.
    if manifest_path.exists():
        protected_paths: list[str] = ["project_manifest.json"]
        if graph_present:
            protected_paths.append("graph/narrative_graph.json")
        stage = "manifest"
        try:
            with edited_project(project_dir, protected_paths):
                sequence_index = _splice_into_manifest(
                    project_dir, new_frame_id, inp.prompt,
                    inp.after_frame_id, inp.before_frame_id,
                )
                if graph_present:
                    stage = "graph"
                    inserted_in_graph = _splice_into_graph(
                        project_dir,
                        new_frame_id=new_frame_id,
                        sequence_index=sequence_index,
                        user_prompt=inp.prompt,
                        composed_image_rel=output_rel_resolved,
                        after_frame_id=inp.after_frame_id,
                        before_frame_id=inp.before_frame_id,
                    )
            inserted = True
        except Exception:
            logger.exception("add_frame: %s splice failed; manifest/graph rolled back", stage)
            inserted = False
            inserted_in_graph = False
            sequence_index = -1
            rolled_back = stage == "graph"
            error = "graph_splice_failed_rolled_back" if stage == "graph" else "manifest_splice_failed"
            try:
                invalidate_workspace_snapshot_cache(project_dir)
            except Exception:
                logger.warning("add_frame: cache invalidation after rollback failed")

    # The frame did not land (splice failed or was rolled back): delete the
    # orphaned candidate image so it does not linger unreferenced.
    if not inserted:
        try:
            if os.path.exists(output_path_from_result):
                os.remove(output_path_from_result)
        except OSError:
            logger.warning("add_frame: could not remove orphaned candidate image %s", output_path_from_result)

    append_ledger_entry(
        project_dir,
        tool="add_frame",
        target_ids=[new_frame_id],
        result={
            "frame_id": new_frame_id,
            "output_rel_path": output_rel_resolved,
            "inserted_in_manifest": inserted,
            "inserted_in_graph": inserted_in_graph,
            "rolled_back": rolled_back,
            "sequence_index": sequence_index,
            "prediction_id": result.get("prediction_id"),
            "model": result.get("model"),
            "error": error,
        },
        idempotency_key=inp.idempotency_key,
    )

    media_ref = MediaRef(
        project_id=inp.project_id,
        media_id=f"frame:{new_frame_id}",
        kind="image",
        rel_path=output_rel_resolved,
    )
    return AddFrameResult(
        candidate_media_ref=media_ref,
        frame_id=new_frame_id,
        output_rel_path=output_rel_resolved,
        sequence_index=sequence_index,
        artifact_id=str(result.get("prediction_id") or media_ref.media_id),
        prediction_id=result.get("prediction_id"),
        model=result.get("model"),
        after_frame_id=inp.after_frame_id,
        before_frame_id=inp.before_frame_id,
        inserted_in_manifest=inserted,
        inserted_in_graph=inserted_in_graph,
        rolled_back=rolled_back,
        error=error,
    )
