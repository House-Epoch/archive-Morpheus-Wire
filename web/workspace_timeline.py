"""Workspace timeline and storyboard snapshot builders."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from web.workspace_assets import project_file_url as _project_file_url
from web.workspace_assets import project_thumbnail_url as _project_thumbnail_url
from web.workspace_media import (
    _annotate_timeline_video_pushes,
    _build_expanded_frame,
    _resolve_frame_image_display_rel,
    _resolve_frame_image_rel,
    _resolve_frame_video_rel,
)
from web.workspace_graph_data import load_workspace_graph_data as _load_graph_data
from web.workspace_state import load_json, load_timeline_overrides
from web.workspace_utils import _graph_registry, _safe_float


def _sequence_for_frame(frame: dict[str, Any], fallback: int) -> int:
    value = frame.get("sequenceIndex", fallback)
    try:
        return int(value)
    except Exception:
        return fallback


def _prompt_path(project_dir: Path, frame_id: str, kind: str) -> Path:
    return project_dir / ("video" if kind == "video" else "frames") / "prompts" / f"{frame_id}_{kind}.json"


def _visible_cast_ids_for_frame(graph: dict[str, Any], frame_id: str) -> list[str]:
    frames = graph.get("frames") or {}
    if not isinstance(frames, dict):
        return []
    frame = frames.get(frame_id) or {}
    if not isinstance(frame, dict):
        return []
    ids: list[str] = []
    for state in frame.get("cast_visible") or []:
        if not isinstance(state, dict):
            continue
        cast_id = str(state.get("cast_id") or "").strip()
        frame_role = str(state.get("frame_role") or "").strip().lower()
        if cast_id and frame_role != "referenced":
            ids.append(cast_id)
    return sorted(dict.fromkeys(ids))


def _prop_ids_for_frame(graph: dict[str, Any], frame_id: str) -> list[str]:
    frames = graph.get("frames") or {}
    if not isinstance(frames, dict):
        return []
    frame = frames.get(frame_id) or {}
    if not isinstance(frame, dict):
        return []
    ids: list[str] = []
    for state in frame.get("prop_visible") or []:
        if not isinstance(state, dict):
            continue
        prop_id = str(state.get("prop_id") or "").strip()
        if prop_id:
            ids.append(prop_id)
    return sorted(dict.fromkeys(ids))


def _dialogue_ids_for_graph_frame(frame: dict[str, Any]) -> list[str]:
    ids = [
        str(dialogue_id).strip()
        for dialogue_id in (frame.get("dialogue_ids") or [])
        if str(dialogue_id).strip()
    ]
    turns = frame.get("dialogue") or []
    if not isinstance(turns, list):
        turns = [turns]
    for index, turn in enumerate(turns, start=1):
        if isinstance(turn, dict):
            dialogue_id = str(
                turn.get("text_coordinate")
                or turn.get("dialogue_id")
                or ""
            ).strip()
            line = str(turn.get("text") or turn.get("raw_line") or turn.get("line") or "").strip()
            cast_id = str(turn.get("cast_id") or "").strip()
            if not dialogue_id and (line or cast_id):
                dialogue_id = f"{str(frame.get('frame_id') or '').strip()}_dialogue_{index:02d}"
            if dialogue_id:
                ids.append(dialogue_id)
    return list(dict.fromkeys(ids))


def _materialized_manifest_frames(manifest: dict[str, Any], graph: dict[str, Any]) -> list[dict[str, Any]]:
    graph_frames = _graph_registry(graph, "frames")
    manifest_frames: list[dict[str, Any]] = []
    for frame in (manifest.get("frames") or []):
        if not isinstance(frame, dict) or not frame.get("frameId"):
            continue
        materialized = dict(frame)
        frame_id = str(frame.get("frameId") or "").strip()
        graph_frame = graph_frames.get(frame_id) or {}
        if isinstance(graph_frame, dict):
            graph_dialogue_ids = _dialogue_ids_for_graph_frame(graph_frame)
            materialized_dialogue_ids = [
                str(dialogue_id).strip()
                for dialogue_id in (materialized.get("dialogueIds") or [])
                if str(dialogue_id).strip()
            ]
            dialogue_ids = list(dict.fromkeys(materialized_dialogue_ids + graph_dialogue_ids))
            if dialogue_ids:
                materialized["dialogueIds"] = dialogue_ids
                if not materialized.get("dialogueRef"):
                    materialized["dialogueRef"] = dialogue_ids[0]
            if not materialized.get("generatedImagePath") and graph_frame.get("composed_image_path"):
                materialized["generatedImagePath"] = graph_frame.get("composed_image_path")
            if not materialized.get("videoPath") and graph_frame.get("video_path"):
                materialized["videoPath"] = graph_frame.get("video_path")
            if not materialized.get("beatId"):
                materialized["beatId"] = (
                    graph_frame.get("parent_beat_id")
                    or graph_frame.get("beat_id")
                    or frame.get("parentBeatId")
                )
            for source_key, target_key in (
                ("scene_ordinal", "sceneOrdinal"),
                ("beat_ordinal", "beatOrdinal"),
                ("camera_ordinal", "cameraOrdinal"),
                ("camera_role", "cameraRole"),
                ("sublocation_id", "sublocationId"),
            ):
                if materialized.get(target_key) in (None, "") and graph_frame.get(source_key) not in (None, ""):
                    materialized[target_key] = graph_frame.get(source_key)
            for key in (
                "storage_object_path",
                "storage_bucket",
                "video_storage_object_path",
                "video_storage_bucket",
            ):
                if not materialized.get(key) and graph_frame.get(key):
                    materialized[key] = graph_frame.get(key)
            materialized.update(_frame_qc_summary(graph_frame))
        manifest_frames.append(materialized)
    scene_registry = _graph_registry(graph, "scenes")
    beat_registry = _graph_registry(graph, "beats")
    order = list(graph.get("frame_order") or [])

    existing_ids = {
        str(frame.get("frameId") or "").strip()
        for frame in manifest_frames
        if str(frame.get("frameId") or "").strip()
    }

    for fallback_index, frame_id in enumerate(order or sorted(graph_frames.keys()), start=1):
        frame = graph_frames.get(frame_id)
        if not frame or frame_id in existing_ids:
            continue
        scene = scene_registry.get(str(frame.get("scene_id") or ""), {})
        cast_ids = _visible_cast_ids_for_frame(graph, frame_id) or list(scene.get("cast_present") or [])
        prop_ids = _prop_ids_for_frame(graph, frame_id)
        dialogue_ids = _dialogue_ids_for_graph_frame(frame)
        manifest_frames.append(
            {
                "frameId": frame_id,
                "sceneId": frame.get("scene_id"),
                "beatId": frame.get("parent_beat_id") or frame.get("beat_id"),
                "sceneOrdinal": frame.get("scene_ordinal") or scene.get("ordinal") or 0,
                "beatOrdinal": frame.get("beat_ordinal") or (beat_registry.get(str(frame.get("beat_id") or "")) or {}).get("ordinal") or 0,
                "cameraOrdinal": frame.get("camera_ordinal") or 0,
                "cameraRole": frame.get("camera_role") or ((frame.get("camera") or {}).get("role") if isinstance(frame.get("camera"), dict) else ""),
                "sequenceIndex": frame.get("sequence_index") or fallback_index,
                "castIds": cast_ids,
                "locationId": frame.get("location_id"),
                "sublocationId": frame.get("sublocation_id") or (beat_registry.get(str(frame.get("beat_id") or "")) or {}).get("sublocation_id"),
                "propIds": prop_ids,
                "narrativeBeat": frame.get("narrative_beat") or frame.get("source_text") or "",
                "actionSummary": frame.get("action_summary") or "",
                "suggestedDuration": frame.get("suggested_duration") or 5,
                "dialogueIds": dialogue_ids,
                "dialogueRef": dialogue_ids[0] if dialogue_ids else None,
                "sourceText": frame.get("source_text") or "",
                "shotDescription": frame.get("shot_description") or "",
                "backgroundVisualDescription": frame.get("background_visual_description") or "",
                "sfxDescription": frame.get("sfx_description") or "",
                "atmosphericSoundDescription": frame.get("atmospheric_sound_description") or "",
                "lighting": frame.get("lighting") or "",
                "generatedImagePath": frame.get("composed_image_path"),
                "videoPath": frame.get("video_path"),
                "storage_object_path": frame.get("storage_object_path"),
                "storage_bucket": frame.get("storage_bucket"),
                "video_storage_object_path": frame.get("video_storage_object_path"),
                "video_storage_bucket": frame.get("video_storage_bucket"),
                **_frame_qc_summary(frame),
            }
        )

    return manifest_frames


def _frame_qc_summary(frame: Any) -> dict[str, Any]:
    """Compact Phase 5 QC surface for the timeline (priority-0 only).

    Reads the FrameNode.frame_qc sidecar so the workspace can flag frames the
    automated QC pass corrected or left flagged for the user. Returns a stable
    shape (status None when QC never ran).
    """
    qc = frame.get("frame_qc") if isinstance(frame, dict) else getattr(frame, "frame_qc", None)
    if not isinstance(qc, dict):
        return {"qcStatus": None, "qcIssues": [], "qcFixTasks": [], "qcEdited": False}
    issues = qc.get("issues") or []
    return {
        "qcStatus": qc.get("status"),
        "qcIssues": [
            str(item.get("kind"))
            for item in issues
            if isinstance(item, dict) and item.get("kind")
        ],
        "qcFixTasks": [str(task) for task in (qc.get("fix_tasks") or [])],
        "qcEdited": bool(qc.get("edited")),
    }


def _build_timeline_frames(project_dir: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    graph = _load_graph_data(project_dir)
    overrides = load_timeline_overrides(project_dir)
    hidden_ids = set(str(item) for item in overrides.get("hiddenFrameIds") or [])
    frame_overrides = overrides.get("frameOverrides") or {}
    frames = sorted(
        _materialized_manifest_frames(manifest, graph),
        key=lambda item: _sequence_for_frame(item, 10**9),
    )

    timeline: list[dict[str, Any]] = []
    base_by_id: dict[str, dict[str, Any]] = {}
    for frame in frames:
        frame_id = frame.get("frameId")
        if not frame_id:
            continue
        image_prompt = load_json(_prompt_path(project_dir, frame_id, "image"), {})
        video_prompt = load_json(_prompt_path(project_dir, frame_id, "video"), {})

        # Prefer graph-stamped composed path. When the stamp has not synced
        # yet but media already landed (common mid frame_generation), still
        # expose the canonical frames/composed/{id}_gen.png display URL so the
        # file route can Storage-sign it; keep readiness strict so unrendered
        # frames stay "pending".
        from media.paths import frame_image_path as _canonical_frame_image_path

        declared_from_graph = str(frame.get("generatedImagePath") or "").strip() or None
        canonical_image = _canonical_frame_image_path(frame_id)
        # A graph-declared filename is not proof that media exists. Only a
        # durable Storage pointer (or an actual local file, below) may mark
        # the frame ready; otherwise the UI renders its intentional pending
        # placeholder instead of issuing a guaranteed 404.
        storage_hint = frame.get("storage_object_path")
        image_ready_rel = _resolve_frame_image_rel(
            project_dir,
            frame_id,
            declared_from_graph,
            storage_object_path=storage_hint,
        )
        image_display_rel = _resolve_frame_image_display_rel(
            project_dir,
            frame_id,
            declared_from_graph or canonical_image,
            storage_object_path=storage_hint,
        )
        # Local worker cache or freshly hydrated PNG: treat as ready even when
        # the graph stamp has not yet been re-hydrated onto this web pod.
        if not image_ready_rel and image_display_rel:
            try:
                if (project_dir / image_display_rel).is_file():
                    image_ready_rel = image_display_rel
            except OSError:
                pass
        video_rel = _resolve_frame_video_rel(
            project_dir,
            frame_id,
            frame.get("videoPath"),
            storage_object_path=frame.get("video_storage_object_path"),
        )

        frame_override = frame_overrides.get(frame_id) or {}
        dialogue_id = frame_override.get("dialogueId", frame.get("dialogueRef"))
        dialogue_ids = list(frame.get("dialogueIds") or [])
        if dialogue_id and dialogue_id not in dialogue_ids:
            dialogue_ids = [dialogue_id, *dialogue_ids]
        base_duration = _safe_float(video_prompt.get("duration") or frame.get("suggestedDuration"), 5.0)

        base = {
            "id": frame_id,
            "storyboardId": frame_id,
            "sceneId": frame.get("sceneId") or "",
            "beatId": frame.get("beatId") or frame.get("parentBeatId") or frame.get("sceneId") or "",
            "sceneOrdinal": frame.get("sceneOrdinal") or 0,
            "beatOrdinal": frame.get("beatOrdinal") or 0,
            "cameraOrdinal": frame.get("cameraOrdinal") or 0,
            "cameraRole": frame.get("cameraRole") or "",
            "sequence": _sequence_for_frame(frame, len(timeline) + 1),
            "imageUrl": _project_file_url(project_dir, image_ready_rel),
            "thumbnailUrl": _project_thumbnail_url(project_dir, image_ready_rel),
            "videoUrl": _project_file_url(project_dir, video_rel),
            "imagePath": image_display_rel,
            "videoPath": video_rel,
            "mediaShape": "image_frame",
            "prompt": (
                image_prompt.get("prompt")
                or frame.get("shotDescription")
                or frame.get("shot_description")
                or frame.get("image_prompt")
                or frame.get("narrativeBeat")
                or frame.get("sourceText")
                or ""
            ),
            "cameraAngle": frame.get("cameraAngle") or frame.get("camera_angle") or frame.get("cameraRole") or "",
            "cameraFocus": frame.get("cameraFocus") or frame.get("camera_focus") or "",
            "castBlocking": frame.get("castBlocking") or frame.get("cast_blocking") or frame.get("cast_visible") or [],
            "propBlocking": frame.get("propBlocking") or frame.get("prop_blocking") or frame.get("prop_visible") or [],
            "timeOfDay": frame.get("timeOfDay") or frame.get("time_of_day") or frame.get("time_of_day_note") or "",
            "status": "complete" if image_ready_rel else "pending",
            "duration": max(2, min(10, base_duration)),
            "dialogueId": dialogue_id,
            "dialogueIds": dialogue_ids,
            "trimStart": max(0.0, _safe_float(frame_override.get("trimStart"), 0.0)),
            "trimEnd": max(0.0, _safe_float(frame_override.get("trimEnd"), 0.0)),
            "sourceFrameId": frame_id,
            "isExpanded": False,
        }
        base_by_id[frame_id] = base

    expanded_before: dict[str, list[dict[str, Any]]] = {}
    expanded_after: dict[str, list[dict[str, Any]]] = {}
    for override in overrides.get("expandedFrames") or []:
        if not isinstance(override, dict):
            continue
        source_frame_id = override.get("sourceFrameId")
        if not source_frame_id or source_frame_id not in base_by_id:
            continue
        expanded_frame = _build_expanded_frame(project_dir, base_by_id[source_frame_id], override)
        expanded_frame["beatId"] = base_by_id[source_frame_id].get("beatId") or ""
        bucket = expanded_before if override.get("direction") == "before" else expanded_after
        bucket.setdefault(source_frame_id, []).append(expanded_frame)

    for frame in frames:
        frame_id = frame.get("frameId")
        if not frame_id or frame_id not in base_by_id:
            continue
        timeline.extend(expanded_before.get(frame_id, []))
        if frame_id not in hidden_ids:
            timeline.append(base_by_id[frame_id])
        timeline.extend(expanded_after.get(frame_id, []))

    for index, frame in enumerate(timeline, start=1):
        frame["sequence"] = index

    # Hero selection is a persisted production decision, not transient UI
    # state. Group semantically by beat id; frames remain in authored order.
    hero_by_beat = dict(overrides.get("heroFrameByBeat") or {})
    grouped: dict[str, list[dict[str, Any]]] = {}
    legacy_counts: dict[str, int] = {}
    for frame in timeline:
        beat_id = str(frame.get("beatId") or "").strip()
        if not beat_id:
            scene_key = str(frame.get("sceneId") or "unknown").strip() or "unknown"
            scene_index = legacy_counts.get(scene_key, 0)
            legacy_counts[scene_key] = scene_index + 1
            beat_id = f"legacy_beat_{scene_key}_{scene_index + 1:02d}"
            frame["beatId"] = beat_id
        grouped.setdefault(beat_id, []).append(frame)
    for beat_id, beat_frames in grouped.items():
        beat_frames.sort(key=lambda item: int(item.get("sequence") or 0))
        selected_id = str(hero_by_beat.get(beat_id) or "").strip()
        candidate_ids = {str(item.get("id") or "") for item in beat_frames}
        if selected_id not in candidate_ids:
            ready = next((item for item in beat_frames if item.get("status") == "complete" and item.get("imageUrl")), None)
            selected_id = str((ready or beat_frames[0]).get("id") or "")
        for item in beat_frames:
            item["isHero"] = item.get("id") == selected_id

    _annotate_timeline_video_pushes(timeline)

    return timeline


def _build_beat_frame_sets(timeline: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for frame in timeline:
        beat_id = str(frame.get("beatId") or "").strip()
        if not beat_id:
            continue
        grouped.setdefault(beat_id, []).append(frame)

    result: list[dict[str, Any]] = []
    ordered_groups = sorted(
        grouped.items(),
        key=lambda item: (
            int(next((frame.get("sceneOrdinal") for frame in item[1] if frame.get("sceneOrdinal")), 0) or 0),
            int(next((frame.get("beatOrdinal") for frame in item[1] if frame.get("beatOrdinal")), 0) or 0),
            int(next((frame.get("sequence") for frame in item[1] if frame.get("sequence")), 0) or 0),
        ),
    )
    for sequence, (beat_id, frames) in enumerate(ordered_groups, start=1):
        frames = sorted(frames, key=lambda item: int(item.get("sequence") or 0))
        selected = next((frame for frame in frames if frame.get("isHero")), None)
        ready_count = sum(
            1 for frame in frames
            if frame.get("status") == "complete" and bool(frame.get("imageUrl"))
        )
        result.append(
            {
                "beatId": beat_id,
                "sequence": sequence,
                "sceneId": next((str(frame.get("sceneId") or "") for frame in frames if frame.get("sceneId")), ""),
                "sceneOrdinal": next((frame.get("sceneOrdinal") for frame in frames if frame.get("sceneOrdinal")), 0),
                "beatOrdinal": next((frame.get("beatOrdinal") for frame in frames if frame.get("beatOrdinal")), sequence),
                "frameIds": [str(frame.get("id") or "") for frame in frames if frame.get("id")],
                "selectedFrameId": str(selected.get("id") or "") if selected else None,
                "expectedFrameCount": len(frames),
                "readyFrameCount": ready_count,
                # Existing projects predate explicit board events. V2 runs can
                # override this when the board-approval ledger is available.
                "boardApproved": True,
                "ready": bool(frames) and ready_count == len(frames) and selected is not None,
            }
        )
    return result


def _build_storyboard_frames(project_dir: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    graph = _load_graph_data(project_dir)
    frames = _build_timeline_frames(project_dir, manifest)
    storyboard: list[dict[str, Any]] = []
    manifest_frames = {
        frame.get("frameId"): frame
        for frame in _materialized_manifest_frames(manifest, graph)
        if isinstance(frame, dict) and frame.get("frameId")
    }
    for frame in frames:
        source_frame_id = frame.get("sourceFrameId") or frame["id"]
        manifest_frame = manifest_frames.get(source_frame_id, {})
        shot_description = str(manifest_frame.get("shotDescription") or "").strip()
        storyboard.append(
            {
                "id": frame["id"],
                "sceneId": manifest_frame.get("sceneId") or "",
                "sequence": frame["sequence"],
                "description": (
                    manifest_frame.get("narrativeBeat")
                    or manifest_frame.get("sourceText")
                    or shot_description
                    or frame["prompt"]
                ),
                "prompt": frame.get("prompt") or shot_description or "",
                "shotDescription": shot_description,
                "beatId": frame.get("beatId") or manifest_frame.get("beatId") or "",
                "locationId": manifest_frame.get("locationId") or "",
                "sublocationId": manifest_frame.get("sublocationId") or "",
                "castIds": list(manifest_frame.get("castIds") or []),
                "propIds": list(manifest_frame.get("propIds") or []),
                "dialogueIds": list(frame.get("dialogueIds") or manifest_frame.get("dialogueIds") or []),
                # Frames are authored image records, not a camera-plan review
                # surface. Keep the card label semantic and leave shot detail
                # in the prompt text for the prompt/image toggle.
                "shotType": ("expanded" if frame.get("isExpanded") else "frame").title(),
                "imageUrl": frame["imageUrl"],
                "thumbnailUrl": frame.get("thumbnailUrl"),
                "status": "approved" if frame.get("status") == "complete" else "pending",
            }
        )
    return storyboard


def _build_comic_pages(project_dir: Path) -> list[dict[str, Any]]:
    """Rendered comic pages in reading order, for the studio Pages tab.

    Comic is a first-class scope end to end -- comic_page_render_set plans the
    pages, --comic-pages schedules the render, and the Output tab already
    groups the pages zip + PDF under the "comic" form -- but the pages
    themselves never reached the workspace snapshot. The studio therefore had
    no page data at all and showed a comic project a Video tab whose panel
    reads timelineFrames[].videoUrl, which a comic-only project never
    populates because it renders no clips.
    """
    from web.workspace_progress_v5 import _page_panel_ids

    graph = _load_graph_data(project_dir)
    pages = graph.get("pages") if isinstance(graph, dict) else None
    if not isinstance(pages, list):
        return []
    beats = [item for item in (graph.get("beats") or []) if isinstance(item, dict)]

    def _order(item: dict[str, Any]) -> tuple[str, int]:
        return (str(item.get("scene_id") or ""), int(item.get("number") or 0))

    built: list[dict[str, Any]] = []
    for index, page in enumerate(sorted(
        (item for item in pages if isinstance(item, dict)), key=_order
    ), start=1):
        rel = str(page.get("media_artifact_id") or "").strip()
        built.append(
            {
                "id": str(page.get("page_id") or f"page_{index:03d}"),
                "sceneId": str(page.get("scene_id") or ""),
                "number": int(page.get("number") or index),
                "sequence": index,
                # The panels the page actually draws, not just the authored
                # list. `page_panel_frame_ids` (and its `_page_panel_ids`
                # mirror) falls back to the page's beats' timeline selections
                # when `frame_ids` is empty, and that fallback is what the
                # renderer draws and what the pages spend plan prices. Emitting
                # the raw field made a beats-authored page report zero panels
                # to the studio -- the Pages card read "0 panels" under a page
                # that had just been drawn from six of them.
                "frameIds": list(_page_panel_ids(page, beats)),
                "beatIds": [str(value) for value in (page.get("beat_ids") or [])],
                "imageUrl": _project_file_url(project_dir, rel) if rel else None,
                # Portrait, because a page is not a frame. project_thumbnail_url
                # defaults to the 200x113 16:9 timeline-tile policy, and a
                # `cover` fit at that aspect crops the top and bottom off a page
                # drawn 3:4 (RESOLUTION_SPECS "comic_page") -- the strip sizes
                # its tiles from the page aspect, so the thumbnail has to match
                # or every page is a letterboxed middle band. ~2x the expanded
                # strip tile (156px tall) for retina.
                "thumbnailUrl": (
                    _project_thumbnail_url(project_dir, rel, width=240, height=320)
                    if rel
                    else None
                ),
                "imagePath": rel,
                "status": str(page.get("render_status") or "pending"),
            }
        )
    return built
