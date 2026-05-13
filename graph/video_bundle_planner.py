"""Deterministic Phase 6 video prompt bundle planning.

This module keeps video-bundle grouping programmatic. The REP agent may write
the natural-language bundle prompt, but it does not choose frame membership or
mutate the graph.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from graph.api import get_frame_cast_records
from graph.reference_collector import ReferenceImageCollector
from graph.schema import DialogueNode, FrameNode, NarrativeGraph
from graph.video_prompt_node import dump_video_prompt_node
from media_paths import cast_composite_path, frame_image_path


VIDEO_BUNDLE_AGENT_PROMPT = (
    "You are a cinematic video director. Write a single continuous camera-shot-list "
    "prompt for this video clip (at most 3 frames). Use /cut to: and /fade to: "
    "transitions between actions. Include: camera shot and movement, motion between "
    "frames, acting for all visible cast, cast members entering the frame, ambient "
    "sounds, and SFX. All in one flowing prompt. Target ~2500 characters. Do not "
    "write dialogue lines, subtitles, or captions; those are supplied separately."
)

DEFAULT_FALLBACK_BUNDLE_SIZE = 3
DEFAULT_SHARED_DIALOGUE_MAX_FRAMES = 3
_CAST_GRID_CELL = (512, 768)
_CAST_GRID_GAP = 24


def _safe_int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def _model_dump(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    if isinstance(value, dict):
        return dict(value)
    return {}


def _compact_text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _project_relative(project_dir: Path, value: str | Path | None) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    path = Path(raw)
    if path.is_absolute():
        try:
            return path.relative_to(project_dir).as_posix()
        except ValueError:
            return path.as_posix()
    return path.as_posix()


def _absolute_project_path(project_dir: Path, value: str | Path | None) -> Path | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = project_dir / path
    return path


def _ordered_frame_ids(graph: NarrativeGraph) -> list[str]:
    ordered = [frame_id for frame_id in graph.frame_order if frame_id in graph.frames]
    if ordered:
        return ordered
    return [
        frame_id
        for frame_id, _frame in sorted(
            graph.frames.items(),
            key=lambda item: (int(getattr(item[1], "sequence_index", 0) or 0), item[0]),
        )
    ]


def _ordered_dialogue_ids(graph: NarrativeGraph) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for dialogue_id in graph.dialogue_order:
        if dialogue_id in graph.dialogue and dialogue_id not in seen:
            seen.add(dialogue_id)
            ordered.append(dialogue_id)
    for dialogue_id, _dialogue in sorted(
        graph.dialogue.items(),
        key=lambda item: (int(getattr(item[1], "order", 0) or 0), item[0]),
    ):
        if dialogue_id not in seen:
            seen.add(dialogue_id)
            ordered.append(dialogue_id)
    for frame_id in _ordered_frame_ids(graph):
        frame = graph.frames.get(frame_id)
        if frame is None:
            continue
        for dialogue_id in _frame_dialogue_ids(frame, frame_id):
            if dialogue_id not in seen:
                seen.add(dialogue_id)
                ordered.append(dialogue_id)
    return ordered


def _frame_dialogue_ids(frame: FrameNode, frame_id: str) -> list[str]:
    ids = [str(value).strip() for value in (getattr(frame, "dialogue_ids", []) or []) if str(value).strip()]
    if ids:
        return list(dict.fromkeys(ids))
    generated: list[str] = []
    for index, turn in enumerate(getattr(frame, "dialogue", []) or [], start=1):
        if not str(getattr(turn, "text", "") or "").strip() and not str(getattr(turn, "cast_id", "") or "").strip():
            continue
        generated.append(str(getattr(turn, "text_coordinate", "") or f"{frame_id}_dialogue_{index:02d}"))
    return list(dict.fromkeys(generated))


def _chunk(values: list[str], size: int) -> list[list[str]]:
    return [values[index:index + size] for index in range(0, len(values), size)]


def _split_contiguous(values: list[str], index_by_frame: dict[str, int]) -> list[list[str]]:
    if not values:
        return []
    runs: list[list[str]] = [[values[0]]]
    for frame_id in values[1:]:
        current = index_by_frame.get(frame_id)
        previous = index_by_frame.get(runs[-1][-1])
        if current is not None and previous is not None and current == previous + 1:
            runs[-1].append(frame_id)
        else:
            runs.append([frame_id])
    return runs


def _dialogue_span_frames(
    dialogue: DialogueNode,
    dialogue_id: str,
    frame_ids: list[str],
    index_by_frame: dict[str, int],
    remaining: set[str],
    graph: NarrativeGraph,
) -> list[str]:
    start = str(getattr(dialogue, "start_frame", "") or "").strip()
    end = str(getattr(dialogue, "end_frame", "") or "").strip()
    span: list[str] = []
    if start in index_by_frame and end in index_by_frame:
        left = min(index_by_frame[start], index_by_frame[end])
        right = max(index_by_frame[start], index_by_frame[end])
        span = frame_ids[left:right + 1]
    else:
        span = [
            frame_id
            for frame_id in frame_ids
            if dialogue_id in set(_frame_dialogue_ids(graph.frames[frame_id], frame_id))
        ]
    return [frame_id for frame_id in span if frame_id in remaining]


def _frames_are_continuous(prev_frame_id: str, frame_id: str, graph: NarrativeGraph) -> bool:
    prev = graph.frames.get(prev_frame_id)
    frame = graph.frames.get(frame_id)
    if prev is None or frame is None:
        return False
    if str(getattr(prev, "beat_id", "") or "") != str(getattr(frame, "beat_id", "") or ""):
        return False
    return any((
        bool(getattr(prev, "continuity_chain", False)),
        bool(getattr(frame, "continuity_chain", False)),
        str(getattr(prev, "next_frame_id", "") or "") == frame_id,
        str(getattr(frame, "previous_frame_id", "") or "") == prev_frame_id,
    ))


def _dialogue_boundary_allows_push(prev_frame_id: str, frame_id: str, graph: NarrativeGraph) -> bool:
    prev = graph.frames.get(prev_frame_id)
    frame = graph.frames.get(frame_id)
    if prev is None or frame is None:
        return False
    prev_dialogue = set(_frame_dialogue_ids(prev, prev_frame_id))
    frame_dialogue = set(_frame_dialogue_ids(frame, frame_id))
    if not prev_dialogue and not frame_dialogue:
        return True
    return prev_dialogue == frame_dialogue


def _frame_media_path(frame: FrameNode, frame_id: str) -> str:
    return str(getattr(frame, "composed_image_path", "") or "").strip() or frame_image_path(frame_id)


def _cast_media_path(graph: NarrativeGraph, cast_id: str, frame_id: str) -> str:
    prompt_node = graph.frame_prompt_nodes.get(frame_id)
    if prompt_node is not None:
        media_path = str((getattr(prompt_node, "cast_media_paths", {}) or {}).get(cast_id, "") or "").strip()
        if media_path:
            return media_path
    cast = graph.cast.get(cast_id)
    if cast is not None:
        media_path = str(getattr(cast, "composite_path", "") or "").strip()
        if media_path:
            return media_path
    return cast_composite_path(cast_id)


def _visible_cast_payload(graph: NarrativeGraph, frame_id: str) -> list[dict[str, Any]]:
    frame = graph.frames[frame_id]
    authored_by_cast = {item.cast_id: item for item in getattr(frame, "cast_visible", []) or []}
    state_by_cast = {
        state.cast_id: state
        for state in get_frame_cast_records(graph, frame_id)
    }
    cast_ids = list(dict.fromkeys(
        list(authored_by_cast.keys())
        + list(state_by_cast.keys())
        + list(getattr(frame, "cast_ids", []) or [])
    ))
    payloads: list[dict[str, Any]] = []
    for cast_id in cast_ids:
        authored = authored_by_cast.get(cast_id)
        state = state_by_cast.get(cast_id)
        payload: dict[str, Any] = {
            "cast_id": cast_id,
            "media_path": _cast_media_path(graph, cast_id, frame_id),
        }
        if authored is not None:
            payload.update({
                "position": authored.position,
                "depth": authored.depth,
                "head_facing": authored.head_facing,
                "body_facing": authored.body_facing,
                "state": authored.state,
                "interaction_document": authored.interaction_document,
            })
        if state is not None:
            payload.update({
                "screen_position": state.screen_position,
                "spatial_position": state.spatial_position,
                "facing_direction": state.facing_direction,
                "eye_direction": state.eye_direction,
                "looking_at": state.looking_at,
                "action": state.action,
                "movement": state.movement,
                "emotion": state.emotion,
                "active_state_tag": state.active_state_tag,
            })
        payloads.append({key: value for key, value in payload.items() if value not in (None, "", [])})
    return payloads


def _dialogue_payload(graph: NarrativeGraph, dialogue_ids: list[str]) -> list[dict[str, Any]]:
    frame_dialogue: dict[str, dict[str, Any]] = {}
    for frame_id in _ordered_frame_ids(graph):
        frame = graph.frames.get(frame_id)
        if frame is None:
            continue
        for index, turn in enumerate(getattr(frame, "dialogue", []) or [], start=1):
            dialogue_id = str(getattr(turn, "text_coordinate", "") or f"{frame_id}_dialogue_{index:02d}")
            frame_dialogue.setdefault(dialogue_id, {
                "dialogue_id": dialogue_id,
                "speaker": getattr(turn, "speaker_tag", "") or "",
                "cast_id": getattr(turn, "cast_id", "") or "",
                "line": getattr(turn, "text", "") or "",
                "raw_line": getattr(turn, "text", "") or "",
                "performance_direction": getattr(turn, "tone_delivery", "") or "",
                "start_frame": frame_id,
                "end_frame": frame_id,
            })
    payloads: list[dict[str, Any]] = []
    for dialogue_id in dialogue_ids:
        dialogue = graph.dialogue.get(dialogue_id)
        if dialogue is None:
            payload = frame_dialogue.get(dialogue_id)
            if payload is not None:
                payloads.append(payload)
            continue
        payloads.append({
            "dialogue_id": dialogue_id,
            "speaker": getattr(dialogue, "speaker", "") or "",
            "cast_id": getattr(dialogue, "cast_id", "") or "",
            "line": getattr(dialogue, "line", "") or "",
            "raw_line": getattr(dialogue, "raw_line", "") or "",
            "performance_direction": getattr(dialogue, "performance_direction", "") or "",
            "start_frame": getattr(dialogue, "start_frame", "") or "",
            "end_frame": getattr(dialogue, "end_frame", "") or "",
        })
    return [
        {key: value for key, value in item.items() if value not in (None, "", [])}
        for item in payloads
    ]


def _video_reference_images_by_frame(
    graph: NarrativeGraph,
    project_dir: Path,
    frame_ids: list[str],
) -> dict[str, list[str]]:
    collector = ReferenceImageCollector(graph, project_dir)
    refs_by_frame: dict[str, list[str]] = {}
    for frame_id in frame_ids:
        refs_by_frame[frame_id] = [
            path.relative_to(project_dir).as_posix()
            for path in collector.get_video_reference_list(frame_id, max_refs=5)
            if path.exists()
        ]
    return refs_by_frame


def _cast_reference_inputs(
    graph: NarrativeGraph,
    project_dir: Path,
    frame_ids: list[str],
) -> list[tuple[str, Path]]:
    seen: set[str] = set()
    inputs: list[tuple[str, Path]] = []
    for frame_id in frame_ids:
        for item in _visible_cast_payload(graph, frame_id):
            cast_id = str(item.get("cast_id") or "").strip()
            path = _absolute_project_path(project_dir, item.get("media_path"))
            if not cast_id or path is None or not path.exists():
                continue
            key = f"{cast_id}:{path.resolve()}"
            if key in seen:
                continue
            seen.add(key)
            inputs.append((cast_id, path))
    return inputs


def _build_bundle_cast_reference_image(
    project_dir: Path,
    bundle_id: str,
    inputs: list[tuple[str, Path]],
    *,
    dry_run: bool = False,
) -> str:
    existing = [(cast_id, path) for cast_id, path in inputs if path.exists()]
    if not existing:
        return ""
    if len(existing) == 1:
        return _project_relative(project_dir, existing[0][1])

    digest_payload: list[str] = []
    for cast_id, path in existing:
        try:
            stat = path.stat()
            digest_payload.append(f"{cast_id}:{path}:{stat.st_mtime_ns}:{stat.st_size}")
        except OSError:
            digest_payload.append(f"{cast_id}:{path}")
    digest = hashlib.sha1("|".join(digest_payload).encode("utf-8")).hexdigest()[:10]
    out_dir = project_dir / "cast" / "composites" / "video_bundle_refs"
    out_path = out_dir / f"{bundle_id}_cast_grid_{digest}.png"
    if dry_run or out_path.exists():
        return _project_relative(project_dir, out_path)

    out_dir.mkdir(parents=True, exist_ok=True)
    cols = min(3, len(existing))
    rows = math.ceil(len(existing) / cols)
    cell_w, cell_h = _CAST_GRID_CELL
    gap = _CAST_GRID_GAP
    canvas = Image.new(
        "RGBA",
        (cols * cell_w + (cols + 1) * gap, rows * cell_h + (rows + 1) * gap),
        (245, 242, 236, 255),
    )
    for index, (_cast_id, path) in enumerate(existing):
        row = index // cols
        col = index % cols
        with Image.open(path) as src:
            tile = ImageOps.contain(src.convert("RGBA"), (cell_w, cell_h), Image.Resampling.LANCZOS)
        x = gap + col * (cell_w + gap) + max((cell_w - tile.width) // 2, 0)
        y = gap + row * (cell_h + gap) + max((cell_h - tile.height) // 2, 0)
        canvas.alpha_composite(tile, (x, y))

    tmp_path = out_path.with_name(f".{out_path.name}.{os.getpid()}.tmp")
    try:
        canvas.save(tmp_path, "PNG")
        os.replace(tmp_path, out_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return _project_relative(project_dir, out_path)


def _compiled_context(
    graph: NarrativeGraph,
    project_dir: Path,
    bundle_id: str,
    bundle_type: str,
    frame_ids: list[str],
    dialogue_ids: list[str],
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    frames: list[dict[str, Any]] = []
    frame_media_paths: dict[str, str] = {}
    for frame_id in frame_ids:
        frame = graph.frames[frame_id]
        frame_media_paths[frame_id] = _frame_media_path(frame, frame_id)
        frame_payload = {
            "frame_id": frame_id,
            "sequence_index": getattr(frame, "sequence_index", 0),
            "parent_beat_id": getattr(frame, "beat_id", "") or "",
            "beat_id": getattr(frame, "beat_id", "") or "",
            "scene_id": getattr(frame, "beat_id", "") or "",
            "cast_visible": _visible_cast_payload(graph, frame_id),
            "prop_visible": [_model_dump(item) for item in getattr(frame, "prop_visible", []) or []],
            "dialogue": [_model_dump(item) for item in getattr(frame, "dialogue", []) or []],
            "dialogue_ids": _frame_dialogue_ids(frame, frame_id),
            "text_coordinate": getattr(frame, "text_coordinate", "") or "",
            "speaker_tag": getattr(frame, "speaker_tag", "") or "",
            "tone_delivery": getattr(frame, "tone_delivery", "") or "",
            "background_visual_description": getattr(frame, "background_visual_description", "") or "",
            "sfx_description": getattr(frame, "sfx_description", "") or "",
            "atmospheric_sound_description": getattr(frame, "atmospheric_sound_description", "") or "",
            "shot_description": getattr(frame, "shot_description", "") or "",
            "lighting": getattr(frame, "lighting", "") or "",
            "emotion": getattr(frame, "emotion", "") or "",
            "action_summary": getattr(frame, "action_summary", "") or "",
            "narrative_beat": getattr(frame, "narrative_beat", "") or "",
            "video_optimized_prompt_block": getattr(frame, "video_optimized_prompt_block", "") or "",
            "suggested_duration": getattr(frame, "suggested_duration", None),
            "frame_media_path": frame_media_paths[frame_id],
        }
        frames.append({
            key: value
            for key, value in frame_payload.items()
            if value not in (None, "", [], {})
        })

    video_refs_by_frame = _video_reference_images_by_frame(graph, project_dir, frame_ids)
    cast_inputs = _cast_reference_inputs(graph, project_dir, frame_ids)
    bundle_cast_reference_image = _build_bundle_cast_reference_image(
        project_dir,
        bundle_id,
        cast_inputs,
        dry_run=dry_run,
    )

    # Up to 4 individual cast reference images for the REP bundle agent
    bundle_cast_reference_images: list[str] = []
    seen_cast_paths: set[str] = set()
    for _cast_id, path in cast_inputs:
        if path.exists():
            rel = _project_relative(project_dir, path)
            if rel and rel not in seen_cast_paths:
                seen_cast_paths.add(rel)
                bundle_cast_reference_images.append(rel)
        if len(bundle_cast_reference_images) >= 4:
            break

    # FramePromptNode context for each frame in the bundle
    frame_prompt_nodes: dict[str, dict[str, Any]] = {}
    for frame_id in frame_ids:
        fp_node = graph.frame_prompt_nodes.get(frame_id)
        if fp_node is not None:
            frame_prompt_nodes[frame_id] = fp_node.model_dump(mode="json", exclude_none=True)

    return {
        "bundle_id": bundle_id,
        "bundle_type": bundle_type,
        "frame_media_paths": frame_media_paths,
        "frames": frames,
        "dialogue_turns": _dialogue_payload(graph, dialogue_ids),
        "video_reference_images_by_frame": video_refs_by_frame,
        "bundle_cast_reference_image": bundle_cast_reference_image,
        "bundle_cast_reference_images": bundle_cast_reference_images,
        "bundle_cast_reference_policy": (
            "Send frame images as primary video inputs and send cast reference "
            "images through reference_images (up to 4)."
        ),
        "agent_prompt": VIDEO_BUNDLE_AGENT_PROMPT,
        "frame_prompt_nodes": frame_prompt_nodes,
    }


def _content_fingerprint(bundle: dict[str, Any]) -> str:
    payload = {
        "bundle_type": bundle.get("bundle_type"),
        "frame_ids": bundle.get("frame_ids"),
        "dialogue_ids": bundle.get("dialogue_ids"),
        "compiled_context": bundle.get("compiled_context"),
    }
    return hashlib.sha1(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()


def _make_bundle(
    graph: NarrativeGraph,
    project_dir: Path,
    bundle_index: int,
    bundle_type: str,
    frame_ids: list[str],
    dialogue_ids: list[str],
    reason: str,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    bundle_id = f"vpb_{bundle_index:03d}"
    sequence_indexes = [
        int(getattr(graph.frames[frame_id], "sequence_index", 0) or 0)
        for frame_id in frame_ids
        if frame_id in graph.frames
    ]
    bundle = {
        "bundle_id": bundle_id,
        "bundle_type": bundle_type,
        "frame_ids": frame_ids,
        "dialogue_ids": dialogue_ids,
        "sequence_start_index": min(sequence_indexes) if sequence_indexes else 0,
        "sequence_end_index": max(sequence_indexes) if sequence_indexes else 0,
        "reason": reason,
        "agent_input_locked": True,
        "video_bundle_prompt": "",
        "video_bundle_prompt_status": "pending",
        "prompted_by": "rep-video-bundle-agent",
        "token_budget": 250,
        "compiled_context": _compiled_context(
            graph,
            project_dir,
            bundle_id,
            bundle_type,
            frame_ids,
            dialogue_ids,
            dry_run=dry_run,
        ),
    }
    bundle["content_fingerprint"] = _content_fingerprint(bundle)
    return bundle


def plan_video_prompt_bundles(
    graph: NarrativeGraph,
    project_dir: Path,
    *,
    visual_push_decisions: list[dict[str, Any]] | None = None,
    fallback_bundle_size: int | None = None,
    shared_dialogue_max_frames: int | None = None,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Plan Phase 6 bundles from graph facts only.

    Priority:
      1. Continuous frames sharing the same dialogue node get their own bundle.
      2. REP visual-push decisions can group remaining adjacent frames.
      3. Explicit continuity chains get grouped.
      4. Any remaining adjacent frames fall back to chunks of three.
    """
    frame_ids = _ordered_frame_ids(graph)
    if not frame_ids:
        return []

    fallback_size = fallback_bundle_size or _safe_int_env(
        "MORPHEUSWIRE_VIDEO_FALLBACK_BUNDLE_SIZE",
        DEFAULT_FALLBACK_BUNDLE_SIZE,
    )
    shared_max = shared_dialogue_max_frames or _safe_int_env(
        "MORPHEUSWIRE_VIDEO_SHARED_DIALOGUE_MAX_FRAMES",
        DEFAULT_SHARED_DIALOGUE_MAX_FRAMES,
    )
    try:
        visual_confidence = float(os.getenv("MORPHEUSWIRE_REP_VIDEO_PUSH_MIN_CONFIDENCE", "0.55") or "0.55")
    except (TypeError, ValueError):
        visual_confidence = 0.55

    index_by_frame = {frame_id: index for index, frame_id in enumerate(frame_ids)}
    remaining = set(frame_ids)
    bundles: list[dict[str, Any]] = []

    def add_bundle(bundle_type: str, bundle_frame_ids: list[str], dialogue_ids: list[str], reason: str) -> None:
        if not bundle_frame_ids:
            return
        bundle = _make_bundle(
            graph,
            project_dir,
            len(bundles) + 1,
            bundle_type,
            bundle_frame_ids,
            dialogue_ids,
            reason,
            dry_run=dry_run,
        )
        bundles.append(bundle)
        for frame_id in bundle_frame_ids:
            remaining.discard(frame_id)

    for dialogue_id in _ordered_dialogue_ids(graph):
        dialogue = graph.dialogue.get(dialogue_id)
        if dialogue is None:
            continue
        span = _dialogue_span_frames(dialogue, dialogue_id, frame_ids, index_by_frame, remaining, graph)
        for run in _split_contiguous(span, index_by_frame):
            if len(run) < 2:
                continue
            for chunk in _chunk(run, shared_max):
                add_bundle(
                    "shared_dialogue",
                    chunk,
                    [dialogue_id],
                    "continuous frames share the same dialogue node",
                )

    visual_same_edges: dict[tuple[str, str], dict[str, Any]] = {}
    for decision in visual_push_decisions or []:
        left = str(decision.get("left_frame_id") or "").strip()
        right = str(decision.get("right_frame_id") or "").strip()
        try:
            confidence = float(decision.get("confidence") or 0.0)
        except (TypeError, ValueError):
            confidence = 0.0
        if not decision.get("same_video_push") or confidence < visual_confidence:
            continue
        if index_by_frame.get(right) != (index_by_frame.get(left, -100) + 1):
            continue
        visual_same_edges[(left, right)] = decision

    cursor = 0
    while cursor < len(frame_ids):
        frame_id = frame_ids[cursor]
        if frame_id not in remaining:
            cursor += 1
            continue
        run = [frame_id]
        reasons: list[str] = []
        next_index = cursor + 1
        while next_index < len(frame_ids):
            left = run[-1]
            right = frame_ids[next_index]
            if right not in remaining:
                break
            decision = visual_same_edges.get((left, right))
            if not decision:
                break
            if not _dialogue_boundary_allows_push(left, right, graph):
                break
            run.append(right)
            reasons.append(str(decision.get("reason") or "").strip())
            next_index += 1
        if len(run) >= 2:
            for chunk in _chunk(run, fallback_size):
                add_bundle(
                    "visual_video_push",
                    chunk,
                    sorted({
                        dialogue_id
                        for fid in chunk
                        for dialogue_id in _frame_dialogue_ids(graph.frames[fid], fid)
                    }),
                    "REP visual continuity judge marked adjacent frames as one video push"
                    + (": " + "; ".join(reason for reason in reasons if reason) if reasons else ""),
                )
        cursor = max(next_index, cursor + 1)

    cursor = 0
    while cursor < len(frame_ids):
        frame_id = frame_ids[cursor]
        if frame_id not in remaining:
            cursor += 1
            continue
        run = [frame_id]
        next_index = cursor + 1
        while next_index < len(frame_ids):
            next_frame_id = frame_ids[next_index]
            if next_frame_id not in remaining:
                break
            if not _dialogue_boundary_allows_push(run[-1], next_frame_id, graph):
                break
            if not _frames_are_continuous(run[-1], next_frame_id, graph):
                break
            run.append(next_frame_id)
            next_index += 1
        if len(run) >= 2:
            for chunk in _chunk(run, fallback_size):
                add_bundle(
                    "continuous_sequence",
                    chunk,
                    sorted({
                        dialogue_id
                        for fid in chunk
                        for dialogue_id in _frame_dialogue_ids(graph.frames[fid], fid)
                    }),
                    "explicit frame continuity chain",
                )
        cursor = max(next_index, cursor + 1)

    fallback_runs: list[list[str]] = []
    for run in _split_contiguous(
        [frame_id for frame_id in frame_ids if frame_id in remaining],
        index_by_frame,
    ):
        split_run: list[str] = []
        for frame_id in run:
            if split_run and not _dialogue_boundary_allows_push(split_run[-1], frame_id, graph):
                fallback_runs.append(split_run)
                split_run = [frame_id]
            else:
                split_run.append(frame_id)
        if split_run:
            fallback_runs.append(split_run)
    for run in fallback_runs:
        for chunk in _chunk(run, fallback_size):
            add_bundle(
                "fallback_sequence",
                chunk,
                sorted({
                    dialogue_id
                    for fid in chunk
                    for dialogue_id in _frame_dialogue_ids(graph.frames[fid], fid)
                }),
                "fallback sequential chunk",
            )

    return bundles


def build_video_push_judge_contexts(
    graph: NarrativeGraph,
    project_dir: Path,
    frame_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Build compact frame facts for REP visual-push continuity judging."""
    ordered = [frame_id for frame_id in (frame_ids or _ordered_frame_ids(graph)) if frame_id in graph.frames]
    contexts: list[dict[str, Any]] = []
    for frame_id in ordered:
        frame = graph.frames[frame_id]
        image_path = _frame_media_path(frame, frame_id)
        abs_image_path = _absolute_project_path(project_dir, image_path)
        contexts.append({
            "frame_id": frame_id,
            "sequence_index": getattr(frame, "sequence_index", 0),
            "beat_id": getattr(frame, "beat_id", "") or "",
            "scene_id": getattr(frame, "beat_id", "") or "",
            "image_path": image_path,
            "image_exists": bool(abs_image_path and abs_image_path.exists()),
            "dialogue_ids": _frame_dialogue_ids(frame, frame_id),
            "speaker_tag": getattr(frame, "speaker_tag", "") or "",
            "tone_delivery": getattr(frame, "tone_delivery", "") or "",
            "cast_visible": _visible_cast_payload(graph, frame_id),
            "prop_visible": [_model_dump(item) for item in getattr(frame, "prop_visible", []) or []],
            "background_visual_description": getattr(frame, "background_visual_description", "") or "",
            "sfx_description": getattr(frame, "sfx_description", "") or "",
            "shot_description": getattr(frame, "shot_description", "") or "",
            "lighting": getattr(frame, "lighting", "") or "",
            "emotion": getattr(frame, "emotion", "") or "",
            "action_summary": getattr(frame, "action_summary", "") or "",
            "narrative_beat": getattr(frame, "narrative_beat", "") or "",
        })
    return contexts


def merge_existing_video_bundle_prompts(project_dir: Path, bundles: list[dict[str, Any]]) -> int:
    """Reuse bundle REP prompts when the deterministic input fingerprint matches."""
    reused = 0
    bundle_dir = project_dir / "video" / "bundles"
    for bundle in bundles:
        bundle_path = bundle_dir / f"{bundle.get('bundle_id')}.json"
        if not bundle_path.exists():
            continue
        try:
            existing = json.loads(bundle_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if existing.get("content_fingerprint") != bundle.get("content_fingerprint"):
            continue
        prompt = _compact_text(existing.get("video_bundle_prompt"))
        if not prompt:
            continue
        bundle["video_bundle_prompt"] = prompt
        bundle["video_bundle_prompt_status"] = existing.get("video_bundle_prompt_status") or "checkpoint_reused"
        bundle["video_bundle_prompt_model"] = existing.get("video_bundle_prompt_model") or ""
        bundle["video_bundle_prompt_elapsed_s"] = existing.get("video_bundle_prompt_elapsed_s")
        reused += 1
    return reused


def write_video_prompt_bundles(project_dir: Path, bundles: list[dict[str, Any]]) -> None:
    bundle_dir = project_dir / "video" / "bundles"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "bundle_count": len(bundles),
        "bundles": [
            {
                "bundle_id": bundle.get("bundle_id"),
                "bundle_type": bundle.get("bundle_type"),
                "frame_ids": bundle.get("frame_ids") or [],
                "dialogue_ids": bundle.get("dialogue_ids") or [],
                "video_bundle_prompt_status": bundle.get("video_bundle_prompt_status") or "",
                "bundle_cast_reference_image": (
                    (bundle.get("compiled_context") or {}).get("bundle_cast_reference_image") or ""
                ),
                "content_fingerprint": bundle.get("content_fingerprint") or "",
            }
            for bundle in bundles
        ],
    }
    for bundle in bundles:
        bundle_path = bundle_dir / f"{bundle.get('bundle_id')}.json"
        bundle_path.write_text(json.dumps(bundle, indent=2, ensure_ascii=False), encoding="utf-8")
    (bundle_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _is_cast_reference(ref: str) -> bool:
    normalized = str(ref or "").replace("\\", "/").lower()
    return normalized.startswith("cast/composites/") or "/cast/composites/" in normalized


def _dedupe_refs(refs: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for ref in refs:
        text = str(ref or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        deduped.append(text)
    return deduped


def apply_video_bundle_to_prompt(prompt_state: dict[str, Any], bundle: dict[str, Any]) -> dict[str, Any]:
    """Attach bundle facts to a per-frame video prompt without mutating graph data."""
    updated = dict(prompt_state)
    compiled_context = dict(bundle.get("compiled_context") or {})
    frame_id = str(updated.get("frame_id") or "").strip()
    bundle_refs_by_frame = compiled_context.get("video_reference_images_by_frame") or {}
    bundle_cast_ref = str(compiled_context.get("bundle_cast_reference_image") or "").strip()
    try:
        frame_ref_max = max(0, int(os.getenv("MORPHEUSWIRE_VIDEO_BUNDLE_FRAME_REF_MAX", "2") or "2"))
    except (TypeError, ValueError):
        frame_ref_max = 2
    bundle_frame_refs = [
        str(path)
        for ref_frame_id, path in (compiled_context.get("frame_media_paths") or {}).items()
        if str(ref_frame_id) != frame_id and str(path).strip()
    ][:frame_ref_max]
    existing_refs = [str(ref) for ref in updated.get("reference_images") or [] if str(ref).strip()]
    non_cast_refs = [ref for ref in existing_refs if not _is_cast_reference(ref)]
    frame_cast_refs = [
        ref
        for ref in bundle_refs_by_frame.get(frame_id, [])
        if _is_cast_reference(ref)
    ]
    if bundle_cast_ref:
        reference_images = non_cast_refs + bundle_frame_refs + [bundle_cast_ref]
    else:
        reference_images = non_cast_refs + bundle_frame_refs + frame_cast_refs

    updated.update({
        "video_bundle_id": bundle.get("bundle_id") or "",
        "video_bundle_type": bundle.get("bundle_type") or "",
        "video_bundle_frame_ids": list(bundle.get("frame_ids") or []),
        "video_bundle_dialogue_ids": list(bundle.get("dialogue_ids") or []),
        "video_bundle_prompt": bundle.get("video_bundle_prompt") or "",
        "video_bundle_prompt_status": bundle.get("video_bundle_prompt_status") or "",
        "video_bundle_agent_prompt": VIDEO_BUNDLE_AGENT_PROMPT,
        "video_bundle_compiled_context": compiled_context,
        "video_bundle_content_fingerprint": bundle.get("content_fingerprint") or "",
        "reference_images": _dedupe_refs(reference_images),
        # Part B (video_bundle_prompt) now carries all cinematic direction;
        # prompt_sheet_video.png is redundant and consumes a reference slot.
        "prompt_sheet_video_text": "",
    })
    updated["video_prompt_node"] = dump_video_prompt_node(updated)
    return updated
