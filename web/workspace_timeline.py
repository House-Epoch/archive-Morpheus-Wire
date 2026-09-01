"""Workspace timeline and storyboard snapshot builders."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from pipeline.storyatom.graph_handle import _is_spoken_line_id
from pipeline.storyatom.production_state import get_artifact, load_production_state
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

logger = logging.getLogger(__name__)


def _annotate_planned_video_clips(
    timeline: list[dict[str, Any]],
    graph: dict[str, Any],
) -> None:
    """Expose graph clip plans before their paid media has finished rendering."""
    by_id = {str(frame.get("id") or ""): frame for frame in timeline}
    clips = list(graph.get("video_clips") or [])
    # Active Story Atom projects expose authored pictures as a keyed mapping,
    # with the shared wave-9 clip plan nested on each picture's video leaf.
    # De-duplicate those repeated rows into the same clip list used by v5.
    seen_clip_ids = {
        str(clip.get("clip_id") or "").strip()
        for clip in clips
        if isinstance(clip, dict)
    }
    # Current Story Atom Video v2 writes one authoritative package per clip.
    # The workspace graph exposes those packages separately from legacy
    # ``video_clips`` and per-frame ``video_prompt_plan`` rows. Ignoring this
    # family left every 1:1 placeholder on the frame-level 5s UI default even
    # though the renderer correctly requested and billed the package's
    # authored 2..10s duration.
    production_artifacts = ((graph.get("production_state") or {}).get("artifacts") or {})
    for package in graph.get("packages") or []:
        if not isinstance(package, dict):
            continue
        if (
            package.get("schema") != "storyatom.video_generation.v2"
            or package.get("package_kind") != "clip"
        ):
            continue
        clip_id = str(package.get("clip_id") or package.get("package_id") or "").strip()
        if not clip_id or clip_id in seen_clip_ids:
            continue
        artifact = production_artifacts.get(clip_id) or {}
        clips.append({
            "clip_id": clip_id,
            "hero_frame_id": (package.get("frames_consumed") or [None])[0],
            "frame_ids": package.get("frames_consumed") or [],
            "duration_seconds": package.get("duration_s") or 0,
            "status": artifact.get("status") or "pending",
        })
        seen_clip_ids.add(clip_id)
    graph_frames = graph.get("frames") or {}
    frame_rows = graph_frames.values() if isinstance(graph_frames, dict) else graph_frames
    for graph_frame in frame_rows or []:
        if not isinstance(graph_frame, dict):
            continue
        plan = graph_frame.get("video_prompt_plan")
        for row in (plan.get("clips") or []) if isinstance(plan, dict) else []:
            if not isinstance(row, dict):
                continue
            clip_id = str(row.get("clip_id") or "").strip()
            if not clip_id or clip_id in seen_clip_ids:
                continue
            artifact = production_artifacts.get(clip_id) or {}
            clips.append({
                **row,
                "hero_frame_id": (row.get("frame_ids") or row.get("frames_consumed") or [None])[0],
                "frame_ids": row.get("frame_ids") or row.get("frames_consumed") or [],
                "duration_seconds": row.get("duration_s") or row.get("duration_seconds") or 0,
                "status": artifact.get("status") or row.get("status") or "pending",
            })
            seen_clip_ids.add(clip_id)

    for clip in clips:
        if not isinstance(clip, dict):
            continue
        clip_id = str(clip.get("clip_id") or "").strip()
        frame_ids = [
            str(value).strip()
            for value in (clip.get("frame_ids") or [clip.get("hero_frame_id")])
            if str(value or "").strip() in by_id
        ]
        if not clip_id or not frame_ids:
            continue
        frames = [by_id[frame_id] for frame_id in frame_ids]
        sequences = [int(frame.get("sequence") or 0) for frame in frames]
        status = str(clip.get("status") or "pending").strip().lower()
        duration = _safe_float(clip.get("duration_seconds"), 0.0)
        if duration <= 0:
            duration = sum(_safe_float(frame.get("duration"), 0.0) for frame in frames)
        for index, frame in enumerate(frames):
            frame["videoPushId"] = clip_id
            frame["videoPushFrameIds"] = frame_ids
            frame["videoPushStartFrameId"] = frame_ids[0]
            frame["videoPushEndFrameId"] = frame_ids[-1]
            frame["videoPushStartSequence"] = min(sequences)
            frame["videoPushEndSequence"] = max(sequences)
            frame["videoPushSpan"] = len(frame_ids)
            frame["videoPushIndex"] = index
            frame["videoPushRole"] = (
                "single" if len(frames) == 1 else "start" if index == 0
                else "end" if index == len(frames) - 1 else "middle"
            )
            frame["videoPushDuration"] = round(duration, 1)
            frame["videoShape"] = "bundle" if len(frame_ids) > 1 else "single"
            frame["videoGenerationStatus"] = status


def _surface_rows(
    surface: dict[str, Any] | None,
    socket_id: str,
) -> list[dict[str, Any]]:
    value = ((surface or {}).get("values") or {}).get(socket_id)
    return [
        item
        for item in value or []
        if isinstance(item, dict)
    ] if isinstance(value, list) else []


def _socket_ids(value: Any, *keys: str) -> list[str]:
    values = value if isinstance(value, list) else ([value] if value not in (None, "") else [])
    out: list[str] = []
    for item in values:
        if isinstance(item, dict):
            text = next(
                (
                    str(item.get(key) or "").strip()
                    for key in keys
                    if str(item.get(key) or "").strip()
                ),
                "",
            )
        else:
            text = str(item or "").strip()
        if text and text not in out:
            out.append(text)
    return out


def _production_comic_pages(
    project_dir: Path,
    production: dict[str, Any],
) -> list[dict[str, Any]]:
    """Recover durable comic pages when the authored graph is unavailable.

    The asset-index overlay stamps canonical ``page_*`` rows into production
    state. That state is intentionally the durable media truth, so a cold
    Studio replica must still show paid pages even if its Story Atom socket
    projection cannot be decoded yet. Panel/beat enrichment stays empty until
    the authored graph returns; the page image itself must not disappear.
    """
    recovered: list[tuple[int, str, str, dict[str, Any]]] = []
    for cid, row in (production.get("artifacts") or {}).items():
        if not isinstance(row, dict):
            continue
        rel = str(row.get("image_artifact_id") or "").strip()
        if str(row.get("kind") or "") != "comic_page" and not rel.startswith(
            "comic/pages/"
        ):
            continue
        if not rel:
            continue
        page_id = str(cid or Path(rel).stem).strip() or Path(rel).stem
        match = re.search(r"page_(\d+)", page_id) or re.search(
            r"page_(\d+)", Path(rel).stem
        )
        number = int(match.group(1)) if match else len(recovered) + 1
        recovered.append((number, page_id, rel, row))

    built: list[dict[str, Any]] = []
    for sequence, (number, page_id, rel, row) in enumerate(
        sorted(recovered, key=lambda item: (item[0], item[1])),
        start=1,
    ):
        built.append(
            {
                "id": page_id,
                "sceneId": "",
                "number": number,
                "sequence": sequence,
                "frameIds": [],
                "beatIds": [],
                "imageUrl": _project_file_url(project_dir, rel),
                "thumbnailUrl": _project_thumbnail_url(
                    project_dir,
                    rel,
                    width=240,
                    height=320,
                ),
                "imagePath": rel,
                "status": str(row.get("status") or "complete"),
            }
        )
    return built


def _materialized_socket_frames(
    project_dir: Path,
    media_surface: dict[str, Any],
    script_surface: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Story Atom picture sockets + Morpheus production rows for Studio."""
    production = load_production_state(project_dir)
    images: dict[str, dict[str, Any]] = {}
    for item in _surface_rows(media_surface, "media.images"):
        cid = str(item.get("id") or "").strip()
        picture = str(item.get("of") or "").strip()
        if not picture and cid.startswith("image_"):
            picture = cid[len("image_") :]
        if picture:
            images[picture] = item
    videos: dict[str, dict[str, Any]] = {}
    for item in _surface_rows(media_surface, "media.videos"):
        cid = str(item.get("id") or "").strip()
        picture = str(item.get("of") or "").strip()
        if not picture and cid.startswith("video_"):
            picture = cid[len("video_") :]
        if picture:
            videos[picture] = item

    scenes = {
        str(item.get("id") or ""): item
        for item in _surface_rows(script_surface, "script.scenes")
    }
    beats = {
        str(item.get("id") or ""): item
        for item in _surface_rows(script_surface, "script.beats")
    }

    materialized: list[dict[str, Any]] = []
    pictures = [
        *_surface_rows(media_surface, "media.frames"),
        *_surface_rows(media_surface, "media.panels"),
    ]
    for index, item in enumerate(pictures, start=1):
        frame_id = str(item.get("id") or "").strip()
        if not frame_id:
            continue
        image_row = get_artifact(production, frame_id)
        video_row = get_artifact(production, f"video_{frame_id}")
        if not video_row.get("video_artifact_id"):
            candidate = get_artifact(production, frame_id)
            if candidate.get("video_artifact_id"):
                video_row = candidate
        image_leaf = images.get(frame_id) or {}
        video_leaf = videos.get(frame_id) or {}
        beat_id = str(
            item.get("beat_id")
            or (
                item.get("evt_id")
                if str(item.get("evt_id") or "").startswith("beat_")
                else ""
            )
            or ""
        ).strip()
        beat = beats.get(beat_id) or {}
        scene_id = str(
            item.get("scene_id")
            or beat.get("scene_id")
            or (
                item.get("of")
                if str(item.get("of") or "").startswith("scene_")
                else ""
            )
            or ""
        ).strip()
        scene = scenes.get(scene_id) or {}
        camera = item.get("camera") if isinstance(item.get("camera"), dict) else {}
        subjects = _socket_ids(item.get("subjects"), "cast_id", "prop_id", "id", "cid")
        dialogue_ids = _socket_ids(item.get("dialogue"), "dialogue_id", "id", "cid")
        for edge in item.get("edges") or []:
            if not isinstance(edge, dict):
                continue
            for key in ("to", "to_cid", "from", "from_cid", "cid"):
                dest = str(edge.get(key) or "").strip()
                if _is_spoken_line_id(dest) and dest not in dialogue_ids:
                    dialogue_ids.append(dest)
        location_ids = _socket_ids(item.get("location"), "location_id", "id", "cid")
        sequence = item.get("delivery_order")
        try:
            sequence_index = int(sequence) if sequence is not None else index
        except (TypeError, ValueError):
            sequence_index = index
        materialized.append(
            {
                "frameId": frame_id,
                "sceneId": scene_id,
                "beatId": beat_id,
                "sceneOrdinal": scene.get("number") or scene.get("ordinal") or 0,
                "beatOrdinal": beat.get("ordinal") or beat.get("number") or 0,
                "cameraOrdinal": index,
                "cameraRole": item.get("camera_role") or camera.get("role") or "",
                "cameraAngle": item.get("camera_angle") or camera.get("angle") or "",
                "cameraFocus": item.get("camera_focus") or camera.get("focus") or "",
                "sequenceIndex": sequence_index,
                "castIds": [
                    value
                    for value in subjects
                    if value.startswith(("cast_", "crd_", "xtr_"))
                ],
                "propIds": [
                    value
                    for value in subjects
                    if value.startswith("prop_")
                ],
                "locationId": next(
                    (value for value in location_ids if value.startswith("loc_")),
                    "",
                ),
                "sublocationId": next(
                    (value for value in location_ids if value.startswith("subloc_")),
                    "",
                ),
                "narrativeBeat": item.get("composition") or "",
                "suggestedDuration": item.get("suggested_duration") or 5,
                "dialogueIds": dialogue_ids,
                "dialogueRef": dialogue_ids[0] if dialogue_ids else None,
                "shotDescription": (
                    image_leaf.get("prompt")
                    or item.get("shot_description")
                    or item.get("composition")
                    or ""
                ),
                "generatedImagePath": image_row.get("image_artifact_id") or "",
                "videoPath": video_row.get("video_artifact_id") or "",
                "storage_object_path": image_row.get("storage_object_path") or "",
                "storage_bucket": image_row.get("storage_bucket") or "",
                "video_storage_object_path": video_row.get("storage_object_path") or "",
                "video_storage_bucket": video_row.get("storage_bucket") or "",
                "videoDialogueStatus": str(video_row.get("dialogue_status") or ""),
                "videoDialogueWarning": (
                    str(
                        video_row.get("dialogue_warning")
                        or video_row.get("dialogue_detail")
                        or "dialogue did not verify"
                    )
                    if str(video_row.get("status") or "")
                    == "complete_with_dialogue_verification_warning"
                    else ""
                ),
                "castBlocking": item.get("cast_blocking") or [],
                "propBlocking": item.get("prop_blocking") or [],
                "timeOfDay": item.get("time_of_day") or "",
                "videoPrompt": (
                    video_leaf.get("video_prompt")
                    or video_leaf.get("prompt")
                    or ""
                ),
            }
        )
    return _merge_story_atom_pictures(project_dir, materialized, media_surface, script_surface)


def _merge_story_atom_pictures(
    project_dir: Path,
    materialized: list[dict[str, Any]],
    media_surface: dict[str, Any],
    script_surface: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Add Story Atom pictures the media.frames/panels sockets omitted.

    ``sa.pictures()`` falls back to ``evt_`` when a film authored events and
    no ``frame_`` nodes. The socket list only reads ``frame_`` / ``panel_``,
    so those event stills never reached the timeline. If any ``frame_`` rows
    already exist, ``pictures()`` stays on them and this merge is a no-op.
    """
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        sa = open_story_atom_graph(project_dir)
        if not sa.ready:
            return materialized
        pictures = sa.pictures()
    except Exception:  # noqa: BLE001 - sockets must still render
        logger.warning("story_atom_picture_merge_failed dir=%s", project_dir, exc_info=True)
        return materialized

    known = {
        str(item.get("frameId") or "").strip()
        for item in materialized
        if str(item.get("frameId") or "").strip()
    }
    if not pictures or all(unit.cid in known for unit in pictures):
        return materialized

    production = load_production_state(project_dir)
    images = {
        str(item.get("of") or "").strip() or (
            str(item.get("id") or "")[len("image_") :]
            if str(item.get("id") or "").startswith("image_")
            else ""
        ): item
        for item in _surface_rows(media_surface, "media.images")
        if isinstance(item, dict)
    }
    videos = {
        str(item.get("of") or "").strip() or (
            str(item.get("id") or "")[len("video_") :]
            if str(item.get("id") or "").startswith("video_")
            else ""
        ): item
        for item in _surface_rows(media_surface, "media.videos")
        if isinstance(item, dict)
    }
    scenes = {
        str(item.get("id") or ""): item
        for item in _surface_rows(script_surface, "script.scenes")
    }
    beats = {
        str(item.get("id") or ""): item
        for item in _surface_rows(script_surface, "script.beats")
    }
    merged = list(materialized)
    for index, unit in enumerate(pictures, start=len(merged) + 1):
        frame_id = str(unit.cid or "").strip()
        if not frame_id or frame_id in known:
            continue
        known.add(frame_id)
        image_row = get_artifact(production, frame_id)
        video_row = get_artifact(production, f"video_{frame_id}")
        if not video_row.get("video_artifact_id"):
            candidate = get_artifact(production, frame_id)
            if candidate.get("video_artifact_id"):
                video_row = candidate
        image_leaf = images.get(frame_id) or {}
        video_leaf = videos.get(frame_id) or {}
        beat_id = str(unit.beat_id or "").strip()
        beat = beats.get(beat_id) or {}
        scene_id = str(unit.scene_id or beat.get("scene_id") or "").strip()
        scene = scenes.get(scene_id) or {}
        fields = unit.fields if isinstance(unit.fields, dict) else {}
        camera = fields.get("camera") if isinstance(fields.get("camera"), dict) else {}
        subjects = list(unit.subjects)
        dialogue_ids = list(unit.dialogue_ids)
        location_ids = _socket_ids(fields.get("location"), "location_id", "id", "cid")
        if unit.location_id and unit.location_id not in location_ids:
            location_ids.append(unit.location_id)
        sequence = unit.delivery_order if unit.delivery_order is not None else index
        merged.append(
            {
                "frameId": frame_id,
                "sceneId": scene_id,
                "beatId": beat_id,
                "sceneOrdinal": scene.get("number") or scene.get("ordinal") or 0,
                "beatOrdinal": beat.get("ordinal") or beat.get("number") or 0,
                "cameraOrdinal": index,
                "cameraRole": fields.get("camera_role") or camera.get("role") or "",
                "cameraAngle": fields.get("camera_angle") or camera.get("angle") or "",
                "cameraFocus": fields.get("camera_focus") or camera.get("focus") or "",
                "sequenceIndex": sequence,
                "castIds": [
                    value
                    for value in subjects
                    if value.startswith(("cast_", "crd_", "xtr_"))
                ],
                "propIds": [
                    value
                    for value in subjects
                    if value.startswith("prop_")
                ],
                "locationId": next(
                    (value for value in location_ids if value.startswith("loc_")),
                    unit.location_id,
                ),
                "sublocationId": next(
                    (value for value in location_ids if value.startswith("subloc_")),
                    "",
                ),
                "narrativeBeat": fields.get("composition") or unit.image_prompt or "",
                "suggestedDuration": fields.get("suggested_duration") or 5,
                "dialogueIds": dialogue_ids,
                "dialogueRef": dialogue_ids[0] if dialogue_ids else None,
                "shotDescription": (
                    image_leaf.get("prompt")
                    or fields.get("shot_description")
                    or fields.get("composition")
                    or unit.image_prompt
                    or ""
                ),
                "generatedImagePath": image_row.get("image_artifact_id") or "",
                "videoPath": video_row.get("video_artifact_id") or "",
                "storage_object_path": image_row.get("storage_object_path") or "",
                "storage_bucket": image_row.get("storage_bucket") or "",
                "video_storage_object_path": video_row.get("storage_object_path") or "",
                "video_storage_bucket": video_row.get("storage_bucket") or "",
                # Advisory dialogue verdict (docs/Architecture/PIPELINE_RELIABILITY.md
                # rule 2): a delivered clip whose spoken line did not verify
                # carries the reason so the Studio can badge it and offer a
                # per-clip re-roll instead of the job failing.
                "videoDialogueStatus": str(video_row.get("dialogue_status") or ""),
                "videoDialogueWarning": (
                    str(
                        video_row.get("dialogue_warning")
                        or video_row.get("dialogue_detail")
                        or "dialogue did not verify"
                    )
                    if str(video_row.get("status") or "")
                    == "complete_with_dialogue_verification_warning"
                    else ""
                ),
                "castBlocking": fields.get("cast_blocking") or [],
                "propBlocking": fields.get("prop_blocking") or [],
                "timeOfDay": fields.get("time_of_day") or "",
                "videoPrompt": (
                    video_leaf.get("video_prompt")
                    or video_leaf.get("prompt")
                    or unit.video_prompt
                    or ""
                ),
            }
        )
    return merged


def _apply_consumed_clip_videos(project_dir: Path, timeline: list[dict[str, Any]]) -> None:
    """Stamp the clip artifact onto every frame that clip consumed.

    Native execute aliases the mp4 onto each ``frames_consumed`` id, but older
    hero-frame overlays and v5 clip nodes only attached video to the opening
    still. Video view then skipped the owned later frames, so a 3-frame clip
    showed as one cell.
    """
    try:
        from pipeline.storyatom.consumption import consume_handoff

        consumed = consume_handoff(project_dir)
    except Exception:  # noqa: BLE001 - timeline still renders without clips
        logger.warning("consumed_clip_video_join_failed dir=%s", project_dir, exc_info=True)
        return
    if not consumed.clips:
        return
    production = load_production_state(project_dir)
    by_id = {
        str(frame.get("id") or "").strip(): frame
        for frame in timeline
        if str(frame.get("id") or "").strip()
    }
    for clip in consumed.clips:
        video_rel = ""
        storage_hint = ""
        lookup_keys = [
            clip.clip_id,
            clip.package_id,
            *(f"video_{frame_id}" for frame_id in clip.frame_ids),
            *clip.frame_ids,
        ]
        for key in dict.fromkeys(key for key in lookup_keys if key):
            row = get_artifact(production, key)
            rel = str(row.get("video_artifact_id") or "").strip()
            if rel:
                video_rel = rel
                storage_hint = str(row.get("storage_object_path") or "").strip()
                break
        if not video_rel:
            continue
        for frame_id in clip.frame_ids:
            frame = by_id.get(frame_id)
            if frame is None:
                continue
            resolved = _resolve_frame_video_rel(
                project_dir,
                frame_id,
                video_rel,
                storage_object_path=storage_hint or None,
            )
            if not resolved:
                continue
            frame["videoPath"] = resolved
            frame["videoUrl"] = _project_file_url(project_dir, resolved)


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


#: Authored frame fields that are structure rather than content — already
#: carried as their own keys on the card, or meaningless to a reader.
_STORY_ATOM_FRAME_SKIP = frozenset({"cid", "id", "tags"})


def _story_atom_frame_details(project_dir: Path) -> dict[str, dict[str, Any]]:
    """Every authored field of every frame/panel, keyed by its Story Atom cid.

    The card used to show the composition and nothing else: `cameraAngle`,
    `cameraFocus`, `castBlocking`, `propBlocking` and `timeOfDay` all read the
    translated record and all came back empty, while Story Atom held `shot`,
    `view`, `focus`, `subjects`, `props`, `position` (the staging), `bearing`
    (which way the camera faces and why), `light`, `weather`, `sound`,
    `palette_roles` and `motion_phase`.

    Everything that goes into the picture should be visible beside it, so this
    hands the whole authored node over rather than a chosen subset — a field
    Story Atom adds later reaches the card without anyone re-listing it here.
    The rehydrated `*_display` companions are dropped: they repeat ids that are
    already present, in human words, and showing both reads as two facts.
    """
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        sa = open_story_atom_graph(project_dir)
        if not sa.ready:
            return {}
        details: dict[str, dict[str, Any]] = {}
        for unit in sa.pictures():
            fields = {
                key: value
                for key, value in (unit.fields or {}).items()
                if not str(key).endswith("_display") and key not in _STORY_ATOM_FRAME_SKIP
            }
            if not fields:
                continue
            # The authored node states its cast as one phrase ("cast_keeper at
            # age_keeper_adult") and a comic states it in a different field
            # again. Resolving it here means the card shows who is in the shot
            # and which state they are in -- the thing that actually picks the
            # reference image -- instead of a string the reader has to parse.
            fields["references"] = sa.frame_reference_ids(unit)
            # What the renderer is actually sent. Everything above is why this
            # says what it says, so showing the reasons without the result
            # leaves the one line that matters off the card.
            if unit.image_prompt:
                fields["image_prompt"] = unit.image_prompt
            if unit.video_prompt:
                fields["video_prompt"] = unit.video_prompt
            details[unit.cid] = fields
        return details
    except Exception:  # noqa: BLE001 - a card detail must never blank the tab
        logger.warning("story_atom_frame_details_failed dir=%s", project_dir, exc_info=True)
        return {}


def _build_timeline_frames(
    project_dir: Path,
    manifest: dict[str, Any],
    *,
    media_surface: dict[str, Any] | None = None,
    script_surface: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    sockets_ready = bool((media_surface or {}).get("ready"))
    # The socket surface is the preferred frame source, but graph-v5 remains
    # the authoritative clip plan. Load it even while sockets are ready so
    # planned/rendering clips do not disappear until an MP4 exists.
    graph = _load_graph_data(project_dir)
    overrides = load_timeline_overrides(project_dir)
    hidden_ids = set(str(item) for item in overrides.get("hiddenFrameIds") or [])
    frame_overrides = overrides.get("frameOverrides") or {}
    source_frames = (
        _materialized_socket_frames(project_dir, media_surface or {}, script_surface)
        if sockets_ready
        else _materialized_manifest_frames(manifest, graph)
    )
    frames = sorted(
        source_frames,
        key=lambda item: _sequence_for_frame(item, 10**9),
    )

    story_atom_by_cid = _story_atom_frame_details(project_dir)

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
        if image_ready_rel:
            # The production overlay is authoritative when a retired renderer
            # named the file with its translated id. Keep the inspect/download
            # path aligned with the URL instead of exposing a nonexistent
            # canonical guess beside a working image.
            image_display_rel = image_ready_rel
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
        atom = story_atom_by_cid.get(str(frame_id)) or {}
        for extra in _socket_ids(atom.get("dialogue"), "dialogue_id", "id", "cid"):
            if _is_spoken_line_id(extra) and extra not in dialogue_ids:
                dialogue_ids.append(extra)
        for edge in atom.get("edges") or []:
            if not isinstance(edge, dict):
                continue
            for key in ("to", "to_cid", "from", "from_cid", "cid"):
                dest = str(edge.get(key) or "").strip()
                if _is_spoken_line_id(dest) and dest not in dialogue_ids:
                    dialogue_ids.append(dest)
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
            "videoDialogueStatus": str(frame.get("videoDialogueStatus") or ""),
            "videoDialogueWarning": str(frame.get("videoDialogueWarning") or ""),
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
            "castBlocking": (
                frame.get("castBlocking")
                or frame.get("cast_blocking")
                or frame.get("cast_visible")
                # Story Atom names who is in the shot AND the age band they are
                # in there ("cast_keeper at age_keeper_adult"), which is the tag
                # the card is meant to show. The translated record carried none
                # of it, so every frame reported an empty cast.
                or (story_atom_by_cid.get(str(frame_id)) or {}).get("subjects")
                or []
            ),
            "propBlocking": (
                frame.get("propBlocking")
                or frame.get("prop_blocking")
                or frame.get("prop_visible")
                or (story_atom_by_cid.get(str(frame_id)) or {}).get("props")
                or []
            ),
            "timeOfDay": (
                frame.get("timeOfDay")
                or frame.get("time_of_day")
                or frame.get("time_of_day_note")
                or str(((story_atom_by_cid.get(str(frame_id)) or {}).get("light") or {}).get("hour") or "")
            ),
            # Everything else the shot was written from, verbatim: shot, view,
            # angle, focus, staging, bearing, light, weather, sound, palette and
            # motion phase. The card renders the prompt's whole provenance
            # rather than the one line that happened to be mapped.
            "storyAtom": story_atom_by_cid.get(str(frame_id)) or {},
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
            # Story Atom names the beat on the frame's event: an `evt_id` of
            # `evt_beat_scene_0001_0001_0001` is event 1 of `beat_scene_0001_0001`.
            # Without reading it, every frame fell to a synthetic
            # `legacy_beat_<scene>_NN` of its own — so a 34-frame film reported
            # 34 beats of one frame each, hero selection had nothing to choose
            # between, and beat-ordered display numbering could not group.
            beat_id = _beat_id_from_event(
                (frame.get("storyAtom") or {}).get("evt_id")
            ) or _beat_id_from_event(frame.get("id"))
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

    # Socket delivery_order can be column-interleaved across scenes (every
    # scene's first frame, then every scene's second frame). That is useful to
    # the authored grid but is not playback order: it splits one consumed clip
    # into several cards and makes play-through jump between scenes. The
    # timeline is always narrative, so group its frames by ordered beat first.
    _assign_display_numbers(timeline, grouped, preserve_order=False)
    _annotate_planned_video_clips(timeline, graph)
    _apply_consumed_clip_videos(project_dir, timeline)
    _annotate_timeline_video_pushes(timeline)

    return timeline


def _beat_id_from_event(evt_id: Any) -> str:
    """The beat an event belongs to: `evt_beat_scene_0001_0001_0001` → `beat_scene_0001_0001`.

    Story Atom hangs a frame off its event, and the event id carries its beat as
    a prefix with the event's own ordinal on the end. Returns "" for anything
    that is not shaped like an event id rather than guessing, so the caller can
    fall back rather than group frames under a beat that does not exist.
    """
    text = str(evt_id or "").strip()
    if not text.startswith("evt_beat_"):
        return ""
    parts = text[len("evt_") :].rsplit("_", 1)
    return parts[0] if len(parts) == 2 and parts[1].isdigit() else ""


def _assign_display_numbers(
    timeline: list[dict[str, Any]],
    grouped: dict[str, list[dict[str, Any]]],
    *,
    preserve_order: bool = False,
) -> None:
    """Friendly, linear frame numbers — a display translation, nothing more.

    A reader should be able to say "frame 7" and be understood. What they have
    instead is ``frame_beat_scene_0001_01_frame_scene_0001_0003``, which is
    precise, load-bearing for editing, and unusable in a sentence.

    So: number the frames 1..N in beat order — beat 1's frames first, then beat
    2's continuing from where those left off — and hand back the beat number and
    the position within it alongside. Nothing here renames or reorders anything.
    The cid stays the id, ``sequence`` stays the timeline position, ``beatId``
    stays the container, and every edit, hero choice and render still keys on
    those. Only the labels are new, which is why a project can gain a frame in
    the middle and renumber the display without a single stored reference
    moving.
    """
    # Beats in story order, not first-appearance order. The authored sequence
    # walked ACROSS scenes -- scene 1 frame 1, scene 2 frame 1, scene 3 frame 1,
    # then back to scene 1 frame 2 -- so a viewer scrubbing the timeline moved
    # between four places and back rather than through one. `beat_scene_0001_0002`
    # sorts after `beat_scene_0001_0001` and before `beat_scene_0002_0001`, which
    # is the order the story is read in.
    seen_beats = sorted({str(frame.get("beatId") or "") for frame in timeline if frame.get("beatId")})
    beat_number_by_id = {beat_id: index for index, beat_id in enumerate(seen_beats, start=1)}

    if preserve_order:
        # Story Atom delivery_order is already story playback order. The old
        # six-camera-per-beat interleave needed a regroup; applying that here
        # hid later stills behind one hero and broke multi-frame clip spans.
        in_beat: dict[str, int] = {}
        for index, frame in enumerate(timeline, start=1):
            beat_id = str(frame.get("beatId") or "")
            in_beat[beat_id] = in_beat.get(beat_id, 0) + 1
            beat_number = beat_number_by_id.get(beat_id, 0)
            frame["displayNumber"] = index
            frame["displayLabel"] = f"Frame {index}"
            frame["beatNumber"] = beat_number
            frame["beatLabel"] = f"Beat {beat_number}" if beat_number else ""
            frame["frameInBeat"] = in_beat[beat_id]
            frame["frameInBeatLabel"] = (
                f"Beat {beat_number} · Frame {in_beat[beat_id]}" if beat_number else f"Frame {index}"
            )
            frame["sequence"] = index
        return

    ordered: list[dict[str, Any]] = []
    number = 0
    for beat_number, beat_id in enumerate(seen_beats, start=1):
        for position, frame in enumerate(grouped.get(beat_id) or [], start=1):
            number += 1
            ordered.append(frame)
            frame["displayNumber"] = number
            frame["displayLabel"] = f"Frame {number}"
            frame["beatNumber"] = beat_number
            frame["beatLabel"] = f"Beat {beat_number}"
            frame["frameInBeat"] = position
            frame["frameInBeatLabel"] = f"Beat {beat_number} · Frame {position}"

    # Reorder the timeline itself to match, and renumber `sequence` with it, so
    # the list a reader scrolls is the order the story plays. Frames the beat
    # pass could not place (no beat id at all) keep their original position at
    # the end rather than being dropped. Legacy six-camera beats only.
    if ordered:
        placed = {id(frame) for frame in ordered}
        ordered.extend(frame for frame in timeline if id(frame) not in placed)
        timeline[:] = ordered
        for index, frame in enumerate(timeline, start=1):
            frame["sequence"] = index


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


def _build_storyboard_frames(
    project_dir: Path,
    manifest: dict[str, Any],
    *,
    media_surface: dict[str, Any] | None = None,
    script_surface: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    sockets_ready = bool((media_surface or {}).get("ready"))
    graph = {} if sockets_ready else _load_graph_data(project_dir)
    frames = _build_timeline_frames(
        project_dir,
        manifest,
        media_surface=media_surface,
        script_surface=script_surface,
    )
    source_frames = (
        _materialized_socket_frames(project_dir, media_surface or {}, script_surface)
        if sockets_ready
        else _materialized_manifest_frames(manifest, graph)
    )
    storyboard: list[dict[str, Any]] = []
    manifest_frames = {
        frame.get("frameId"): frame
        for frame in source_frames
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
                # The Frames tab renders these records, not the timeline ones,
                # so the authored detail has to travel with them too. It was
                # only ever attached to the timeline frame, which is why the
                # frame card kept showing one composition line while the whole
                # node sat in a payload the card never read.
                "storyAtom": frame.get("storyAtom") or {},
                "imageUrl": frame["imageUrl"],
                "thumbnailUrl": frame.get("thumbnailUrl"),
                "status": "approved" if frame.get("status") == "complete" else "pending",
            }
        )
    return storyboard


def _build_comic_pages(
    project_dir: Path,
    *,
    media_surface: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Rendered comic pages in reading order, for the studio Pages tab.

    Comic is a first-class scope end to end -- comic_page_render_set plans the
    pages, --comic-pages schedules the render, and the Output tab already
    groups the pages zip + PDF under the "comic" form -- but the pages
    themselves never reached the workspace snapshot. The studio therefore had
    no page data at all and showed a comic project a Video tab whose panel
    reads timelineFrames[].videoUrl, which a comic-only project never
    populates because it renders no clips.
    """
    production = load_production_state(project_dir)
    if (media_surface or {}).get("ready"):
        pages = _surface_rows(media_surface, "media.pages")
        try:
            from pipeline.storyatom.graph_handle import open_story_atom_graph

            story_atom = open_story_atom_graph(project_dir)
            if not story_atom.ready:
                story_atom = None
        except Exception:  # noqa: BLE001 - socket rows still render without enrichment
            story_atom = None
        built: list[dict[str, Any]] = []
        for index, page in enumerate(
            sorted(
                pages,
                key=lambda item: (
                    str(item.get("scene_id") or ""),
                    int(item.get("number") or item.get("ordinal") or 0),
                    str(item.get("id") or ""),
                ),
            ),
            start=1,
        ):
            page_id = str(page.get("id") or f"page_{index:03d}")
            production_row = get_artifact(production, page_id)
            rel = str(production_row.get("image_artifact_id") or "").strip()
            frame_ids = _socket_ids(
                page.get("panel_ids")
                or page.get("panels")
                or page.get("frame_ids")
                or page.get("frames"),
                "panel_id",
                "frame_id",
                "id",
                "cid",
            )
            panels = story_atom.panels_for_page(page_id) if story_atom is not None else []
            if not frame_ids:
                frame_ids = [panel.cid for panel in panels]
            beat_ids = _socket_ids(
                page.get("beat_ids") or page.get("beats"),
                "beat_id",
                "id",
                "cid",
            )
            if not beat_ids:
                beat_ids = list(dict.fromkeys(panel.beat_id for panel in panels if panel.beat_id))
            built.append(
                {
                    "id": page_id,
                    "sceneId": str(page.get("scene_id") or ""),
                    "number": int(page.get("number") or page.get("ordinal") or index),
                    "sequence": index,
                    "frameIds": frame_ids,
                    "beatIds": beat_ids,
                    "imageUrl": _project_file_url(project_dir, rel) if rel else None,
                    "thumbnailUrl": (
                        _project_thumbnail_url(
                            project_dir,
                            rel,
                            width=240,
                            height=320,
                        )
                        if rel
                        else None
                    ),
                    "imagePath": rel,
                    "status": str(production_row.get("status") or "pending"),
                }
            )
        return built or _production_comic_pages(project_dir, production)

    from web.workspace_progress_v5 import _page_panel_ids

    graph = _load_graph_data(project_dir)
    pages = graph.get("pages") if isinstance(graph, dict) else None
    if not isinstance(pages, list):
        return _production_comic_pages(project_dir, production)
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
    return built or _production_comic_pages(project_dir, production)
