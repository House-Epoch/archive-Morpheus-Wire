from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from web.workspace_state import load_json, load_timeline_overrides
from web.workspace_utils import _graph_registry, _safe_float, _safe_int


def _dialogue_text_of(record: dict[str, Any]) -> str:
    return str(
        record.get("text")
        or record.get("line")
        or record.get("dialogue")
        or record.get("rawLine")
        or record.get("raw_line")
        or ""
    ).strip()


def _dialogue_speaker_of(record: dict[str, Any]) -> str:
    return str(
        record.get("speaker")
        or record.get("speaker_tag")
        or record.get("character")
        # Before the ids: a speaker the graph never matched to a cast node has
        # only the name the vendor wrote, and an id is not a name.
        or record.get("speakerName")
        or record.get("speaker_name")
        or record.get("castId")
        or record.get("cast_id")
        or record.get("speaker_id")
        or ""
    ).strip()


def _dialogue_id_of(record: dict[str, Any]) -> str:
    return str(
        record.get("dialogueId")
        or record.get("dialogue_id")
        or record.get("id")
        or ""
    ).strip()


def dedupe_dialogue_records(records: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Collapse duplicate dialogue for Outline/Script/timeline rendering.

    Keyed on the dialogue id, so a re-linked beat/scene copy of one line does
    not paint twice.

    It used to fall back to a normalized speaker+text key for records carrying
    no id. That dropped real dialogue: a character who says "No." twice in a
    scene, or two characters sharing a short line, lost every occurrence after
    the first — a line vanishing from the script with nothing to explain it.
    The duplicate records that key compensated for are now collapsed where
    they were created (``translate._speaker_blocked_lines``), so an id-less
    record is treated as its own line.

    ``"no"`` is deliberately NOT in the sentinel list below: it is a word a
    character says. Only the machine placeholders are dropped.
    """
    if not records:
        return []
    out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            continue
        text = _dialogue_text_of(record)
        if not text or text.lower() in {"none", "false", "0", "silent"}:
            continue
        dialogue_id = _dialogue_id_of(record)
        if dialogue_id:
            if dialogue_id in seen_ids:
                continue
            seen_ids.add(dialogue_id)
        out.append(record)
    return out


def _graph_data(project_dir: Path) -> dict[str, Any]:
    """The graph this module reads dialogue out of, v5 included.

    This used to load `graph/narrative_graph.json` and nothing else — a file a
    graph-v5 project never writes. So `graph` was `{}` for every v5 project:
    no dialogue registry, no frames, and `_graph_dialogue_lines` returned an
    empty list before it could look at anything. That is the whole reason the
    workspace reported zero dialogue blocks on every v5 project of every scope
    while the graph held the lines (live 2026-08-05).

    `load_workspace_graph_data` is the loader the rest of the workspace already
    uses: it reads the legacy file when there is one and projects graph-v5 into
    the same registry shape on top, so both lineages arrive here identical.
    The name was previously a module-local shadow of it — workspace_snapshot
    imports the real one under this exact alias, which is why the difference
    was invisible from either side.
    """
    from web.workspace_graph_data import load_workspace_graph_data

    return load_workspace_graph_data(project_dir)


def _frame_dialogue_records_from_graph(frame: dict[str, Any], graph: dict[str, Any]) -> list[dict[str, str]]:
    def _record_from_turn(turn: Any) -> dict[str, str] | None:
        if isinstance(turn, str):
            line = turn.strip()
            if not line or line.lower() in {"none", "false", "0", "no", "silent"}:
                return None
            return {
                "speaker": str(frame.get("speaker_tag") or "").strip(),
                "castId": "",
                "line": line,
                "performanceNote": str(frame.get("tone_delivery") or "").strip(),
            }
        if not isinstance(turn, dict):
            return None
        line = str(
            turn.get("text")
            or turn.get("line")
            or turn.get("dialogue")
            or turn.get("raw_line")
            or ""
        ).strip()
        if not line or line.lower() in {"none", "false", "0", "no", "silent"}:
            return None
        return {
            "speaker": str(turn.get("speaker_tag") or turn.get("speaker") or frame.get("speaker_tag") or "").strip(),
            "castId": str(turn.get("cast_id") or "").strip(),
            "line": line,
            "performanceNote": str(
                turn.get("tone_delivery")
                or turn.get("performance_note")
                or turn.get("performanceDirection")
                or frame.get("tone_delivery")
                or ""
            ).strip(),
        }

    records: list[dict[str, str]] = []
    frame_dialogue = frame.get("dialogue")
    if isinstance(frame_dialogue, list):
        for turn in frame_dialogue:
            record = _record_from_turn(turn)
            if record:
                records.append(record)
    else:
        record = _record_from_turn(frame_dialogue)
        if record:
            records.append(record)
    if records:
        return dedupe_dialogue_records(records)

    graph_lines = {
        str(item.get("dialogueId") or ""): item
        for item in _graph_dialogue_lines(graph)
        if str(item.get("dialogueId") or "")
    }
    for dialogue_id in frame.get("dialogue_ids") or []:
        item = graph_lines.get(str(dialogue_id))
        if not item:
            continue
        line = str(item.get("rawLine") or item.get("line") or "").strip()
        if not line:
            continue
        records.append({
            "speaker": str(item.get("speaker") or "").strip(),
            "castId": str(item.get("castId") or "").strip(),
            "line": line,
            "performanceNote": str(item.get("performanceDirection") or item.get("performanceNote") or "").strip(),
            "dialogueId": str(dialogue_id),
        })
    if records:
        return dedupe_dialogue_records(records)

    dialogue_nodes = graph.get("dialogue") if isinstance(graph.get("dialogue"), dict) else {}
    for dialogue_id in frame.get("dialogue_ids") or []:
        node = dialogue_nodes.get(str(dialogue_id)) if isinstance(dialogue_nodes, dict) else None
        if not isinstance(node, dict):
            continue
        line = str(node.get("raw_line") or node.get("line") or node.get("text") or "").strip()
        if not line:
            continue
        records.append({
            "speaker": str(node.get("speaker") or "").strip(),
            "castId": str(node.get("cast_id") or "").strip(),
            "line": line,
            "performanceNote": str(node.get("performance_direction") or "").strip(),
            "dialogueId": str(dialogue_id),
        })
    return dedupe_dialogue_records(records)


def _graph_dialogue_lines(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """Return dialogue.json-shaped rows from frame-owned dialogue or legacy registry."""
    frames = _graph_registry(graph, "frames")
    legacy_dialogue = _graph_registry(graph, "dialogue")
    # Cast id -> the member's name, so a resolved speaker is shown by name and
    # an unresolved one falls through to the authored `speaker_name` rather
    # than to the raw id.
    cast_display_names = {
        str(cast_id): str(item.get("name") or "").strip()
        for cast_id, item in _graph_registry(graph, "cast").items()
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    }
    frame_order = [
        str(frame_id)
        for frame_id in (graph.get("frame_order") or [])
        if str(frame_id) in frames
    ]
    frame_order.extend(frame_id for frame_id in frames.keys() if frame_id not in frame_order)

    linked_frames_by_dialogue: dict[str, list[str]] = defaultdict(list)
    for frame_id in frame_order:
        frame = frames.get(frame_id) or {}
        for dialogue_id in frame.get("dialogue_ids") or []:
            dialogue_id = str(dialogue_id or "").strip()
            if dialogue_id and frame_id not in linked_frames_by_dialogue[dialogue_id]:
                linked_frames_by_dialogue[dialogue_id].append(frame_id)

    def _extension_prompts(frame: dict[str, Any], legacy: dict[str, Any]) -> list[str]:
        prompts = [
            str(prompt).strip()
            for prompt in (
                frame.get("video_extension_prompts")
                or legacy.get("video_extension_prompts")
                or []
            )
            if str(prompt).strip()
        ]
        single_prompt = str(legacy.get("video_extension_prompt") or "").strip()
        if single_prompt and single_prompt not in prompts:
            prompts.insert(0, single_prompt)
        return prompts

    def _segments(legacy: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for index, seg in enumerate(legacy.get("frame_segments") or []):
            if not isinstance(seg, dict):
                continue
            frame_id = str(seg.get("frame_id") or "").strip()
            text = str(seg.get("text") or "").strip()
            if not frame_id or not text:
                continue
            out.append({"frameId": frame_id, "text": text, "order": int(seg.get("order", index) or 0)})
        return out

    def _line_from_values(
        *,
        dialogue_id: str,
        frame_id: str,
        frame: dict[str, Any],
        legacy: dict[str, Any],
        turn: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        turn = turn or {}
        # `text` and `speaker_id` are the graph-v5 DialogueLine field names.
        # This reader was written against the legacy shape — `line`/`raw_line`
        # and `speaker` — which v5 never populates, so every row came out with
        # an empty line and was dropped by the filter at the end of this
        # function. That is why a v5 project of any scope reported zero
        # dialogue blocks while its graph held the lines (live 2026-08-05).
        line = str(
            turn.get("text")
            or turn.get("raw_line")
            or turn.get("line")
            or legacy.get("raw_line")
            or legacy.get("line")
            or legacy.get("text")
            or ""
        ).strip()
        cast_id = str(
            turn.get("cast_id")
            or legacy.get("cast_id")
            or legacy.get("speaker_id")
            or ""
        ).strip()
        speaker = str(
            turn.get("speaker_tag")
            or turn.get("speaker")
            or legacy.get("speaker")
            # The cast member's own name whenever the id resolves to one.
            or cast_display_names.get(cast_id, "")
            # `speaker_name` is the graph-v5 DialogueLine field holding whoever
            # the vendor said is speaking when that did not resolve to a cast
            # node — a guard, a radio, a voice in the crowd. Without it those
            # lines fell through to the bare id, or to "UNKNOWN" when there was
            # not even one, and the script tab attributed authored speech to
            # nobody.
            or turn.get("speaker_name")
            or legacy.get("speaker_name")
            # Empty, not "UNKNOWN", and deliberately not the id either. This
            # field is a *label*, and an id reads as a character called
            # "cast_9". Leaving it blank lets the `character` chain below fall
            # through to `castId` — still the only identifier a line with no
            # name anywhere has — instead of a placeholder that short-circuits
            # it into "UNKNOWN".
            or ""
        ).strip()
        # Where the line is spoken. Story Atom places every spoken line on the
        # moment that speaks it — a comic panel, a cut's shot, a film frame —
        # and `FrameNode.dialogue_ids` is that placement; the beat and scene
        # lists are rollups built from it. `linked_frames_by_dialogue` is that
        # assignment read back off the frames, in authored order, so it is the
        # answer whenever the legacy pointers are absent.
        placed = linked_frames_by_dialogue.get(dialogue_id, [])
        primary_frame = str(
            legacy.get("primary_visual_frame")
            or legacy.get("start_frame")
            or frame_id
            or (placed[0] if placed else "")
        ).strip()
        start_frame = str(legacy.get("start_frame") or primary_frame).strip()
        end_frame = str(
            legacy.get("end_frame")
            or (placed[-1] if placed else "")
            or start_frame
        ).strip()
        reaction_ids = [
            str(fid).strip()
            for fid in list(legacy.get("reaction_frame_ids") or []) + linked_frames_by_dialogue.get(dialogue_id, [])
            if str(fid).strip() and str(fid).strip() != primary_frame
        ]
        reaction_ids = list(dict.fromkeys(reaction_ids))
        environment = frame.get("dialogue_environment") if isinstance(frame.get("dialogue_environment"), dict) else {}
        prompts = _extension_prompts(frame, legacy)
        return {
            "dialogueId": dialogue_id,
            "line": line,
            "rawLine": str(legacy.get("raw_line") or line).strip(),
            "speaker": speaker,
            "castId": cast_id,
            "performanceDirection": str(
                turn.get("tone_delivery")
                or turn.get("performance_direction")
                or legacy.get("performance_direction")
                # graph-v5 calls it `delivery`.
                or legacy.get("delivery")
                or ""
            ).strip(),
            "primaryVisualFrame": primary_frame,
            "reactionFrameIds": reaction_ids,
            "frameId": primary_frame,
            "startFrameId": start_frame,
            "endFrameId": end_frame,
            "frameSegments": _segments(legacy),
            "estimatedDurationSec": legacy.get("estimated_duration_sec") or frame.get("estimated_dialogue_duration_sec"),
            "primaryClipDurationSec": legacy.get("primary_clip_duration_sec") or frame.get("primary_clip_duration_sec"),
            "videoExtensionRequired": bool(legacy.get("video_extension_required") or frame.get("video_extension_required")),
            "videoExtensionCount": int(legacy.get("video_extension_count") or frame.get("video_extension_count") or 0),
            "videoExtensionTotalDurationSec": _safe_float(
                legacy.get("video_extension_total_duration_sec") or frame.get("video_extension_total_duration_sec"),
                0.0,
            ),
            "videoExtensionSegmentDurationSec": int(legacy.get("video_extension_segment_duration_sec") or 0),
            "videoExtensionPrompt": str(legacy.get("video_extension_prompt") or (prompts[0] if prompts else "") or ""),
            "videoExtensionPaths": list(legacy.get("video_extension_paths") or frame.get("video_extension_paths") or []),
            "envMedium": legacy.get("env_medium") or environment.get("medium"),
            "envIntensity": legacy.get("env_intensity") or environment.get("intensity"),
            "envAtmosphere": legacy.get("env_atmosphere") or environment.get("atmosphere") or [],
        }

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for frame_id in frame_order:
        frame = frames.get(frame_id) or {}
        turns = frame.get("dialogue") or []
        if not isinstance(turns, list):
            turns = [turns]
        for index, raw_turn in enumerate(turns, start=1):
            if isinstance(raw_turn, str):
                turn = {"text": raw_turn}
            elif isinstance(raw_turn, dict):
                turn = raw_turn
            else:
                continue
            line = str(turn.get("text") or turn.get("raw_line") or turn.get("line") or "").strip()
            cast_id = str(turn.get("cast_id") or "").strip()
            if not line and not cast_id:
                continue
            dialogue_id = str(
                turn.get("text_coordinate")
                or turn.get("dialogue_id")
                or f"{frame_id}_dialogue_{index:02d}"
            ).strip()
            if not dialogue_id:
                continue
            # One saying, one row. A line that spans frames is carried on every
            # frame it covers, so without this guard it was emitted once per
            # frame and the Script tab and the timeline both painted it two or
            # three times over (live 2026-08-21). `seen` was already here and
            # already meant this -- it was only consulted by the registry pass
            # below, which is why the frame pass could repeat itself.
            #
            # The span is not lost by keeping the first frame: it is the one
            # Story Atom placed the line on, and `linked_frames_by_dialogue`
            # plus the start/end frame ids on the row carry every frame it
            # reaches.
            if dialogue_id in seen:
                continue
            rows.append(
                _line_from_values(
                    dialogue_id=dialogue_id,
                    frame_id=frame_id,
                    frame=frame,
                    legacy=legacy_dialogue.get(dialogue_id, {}),
                    turn=turn,
                )
            )
            seen.add(dialogue_id)

    dialogue_order = [
        str(dialogue_id)
        for dialogue_id in (graph.get("dialogue_order") or [])
        if str(dialogue_id) in legacy_dialogue
    ]
    dialogue_order.extend(
        dialogue_id
        for dialogue_id, _item in sorted(
            legacy_dialogue.items(),
            key=lambda item: (int(item[1].get("order") or 0), item[0]),
        )
        if dialogue_id not in dialogue_order
    )
    for dialogue_id in dialogue_order:
        if dialogue_id in seen:
            continue
        legacy = legacy_dialogue.get(dialogue_id) or {}
        primary_frame = str(legacy.get("primary_visual_frame") or legacy.get("start_frame") or "").strip()
        if not primary_frame:
            # The frame Story Atom placed it on. Without this the row is built
            # against an empty frame, so its atmosphere, extension prompts and
            # dialogue environment all come back blank for a v5 project.
            placed_frames = linked_frames_by_dialogue.get(dialogue_id, [])
            primary_frame = placed_frames[0] if placed_frames else ""
        frame = frames.get(primary_frame) or {}
        rows.append(
            _line_from_values(
                dialogue_id=dialogue_id,
                frame_id=primary_frame,
                frame=frame,
                legacy=legacy,
            )
        )
    return [row for row in rows if str(row.get("line") or row.get("rawLine") or "").strip()]


def _build_dialogue_blocks(
    project_dir: Path,
    timeline_frames: list[dict[str, Any]],
    storyboard_frames: list[dict[str, Any]] | None = None,
    *,
    script_surface: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    overrides = load_timeline_overrides(project_dir)
    dialogue_overrides = overrides.get("dialogueOverrides") or {}
    if (script_surface or {}).get("ready"):
        value = ((script_surface or {}).get("values") or {}).get("script.dialogue")
        lines = [
            {
                "dialogueId": str(item.get("id") or ""),
                "line": item.get("text") or item.get("line") or "",
                "rawLine": item.get("text") or item.get("line") or "",
                "speaker": item.get("speaker") or "",
                "castId": item.get("speaker") or "",
                "startFrameId": item.get("start_frame_id") or item.get("frame_id"),
                "endFrameId": item.get("end_frame_id") or item.get("frame_id"),
                "performanceDirection": (
                    item.get("delivery")
                    or item.get("performance")
                    or ""
                ),
            }
            for item in value or []
            if isinstance(item, dict) and str(item.get("id") or "").strip()
        ] if isinstance(value, list) else []
    else:
        dialogue_path = project_dir / "dialogue.json"
        graph = _graph_data(project_dir)
        raw = load_json(dialogue_path, {"dialogue": []})
        lines = raw.get("dialogue", []) if isinstance(raw, dict) else raw
        if not lines:
            lines = _graph_dialogue_lines(graph)
    # The render boundary this whole module feeds, and what
    # `dedupe_dialogue_records` was written for -- its own docstring names
    # Outline/Script/timeline. It was never actually called here, so a repeated
    # id from any of the three sources above became a repeated block. Keyed on
    # the id alone, so a character who says "No." twice still says it twice.
    lines = dedupe_dialogue_records(lines if isinstance(lines, list) else [])
    # Every frame the project has, storyboard first and timeline merged over
    # the top: the two lists share ids for a scope that renders both, and the
    # timeline entry is the richer one (it carries a real duration). A comic
    # has only the storyboard half — it draws panels and never renders a clip —
    # and indexing the timeline alone left its dialogue with nothing to hang
    # on, so every line fell out at the `not linked_frame_ids` guard below.
    merged: dict[str, dict[str, Any]] = {}
    for frame in [*(storyboard_frames or []), *timeline_frames]:
        frame_id = str(frame.get("id") or "")
        if not frame_id:
            continue
        merged[frame_id] = {**merged.get(frame_id, {}), **frame}
    # Sorted, because the span walk below reads this in frame order and a
    # merged list is otherwise in list-concatenation order.
    indexed = sorted(merged.values(), key=lambda frame: frame.get("sequence") or 0)
    frame_index = {frame["id"]: frame.get("sequence") or 0 for frame in indexed}
    # `.get`, not `[...]`: a storyboard frame is a drawn panel and carries no
    # duration. The per-line fallback below covers a zero.
    frame_duration = {frame["id"]: frame.get("duration") or 0.0 for frame in indexed}

    # Forward-compat back-reference: still pick up frame.dialogueId linkage
    # for any dialogue authored via the legacy dialogue.json flow that
    # hasn't been updated to carry startFrameId/endFrameId yet.
    legacy_frames_by_dialogue: dict[str, list[str]] = {}
    for frame in indexed:
        dialogue_ids = [
            str(dialogue_id).strip()
            for dialogue_id in (frame.get("dialogueIds") or [])
            if str(dialogue_id).strip()
        ]
        dialogue_id = str(frame.get("dialogueId") or "").strip()
        if dialogue_id:
            dialogue_ids.insert(0, dialogue_id)
        for dialogue_id in dict.fromkeys(dialogue_ids):
            legacy_frames_by_dialogue.setdefault(dialogue_id, []).append(frame["id"])

    blocks: list[dict[str, Any]] = []
    for item in lines:
        if not isinstance(item, dict):
            continue
        dialogue_id = item.get("dialogueId")
        if not dialogue_id:
            continue

        # Build linkedFrameIds from the dialogue's OWN span, not the
        # frame-side back-reference. The prior implementation ran
        # back-references through `frame.dialogueId` — one frame per
        # dialogue — which hid multi-frame spans and, combined with the
        # parser's "pile onto last frame" fallback, produced
        # 3-lines-stacked-on-one-frame duplication.
        start_frame_id = item.get("startFrameId") or item.get("primaryVisualFrame") or item.get("frameId")
        end_frame_id = item.get("endFrameId") or start_frame_id
        reaction_ids = [fid for fid in (item.get("reactionFrameIds") or []) if fid in frame_index]

        span_ids: list[str] = []
        # Walk timeline_frames in order and include every frame whose
        # sequence sits inside [start_frame_id..end_frame_id]. This covers
        # spans even when reaction_frame_ids wasn't populated.
        if start_frame_id and end_frame_id and start_frame_id in frame_index and end_frame_id in frame_index:
            start_seq = frame_index[start_frame_id]
            end_seq = frame_index[end_frame_id]
            span_ids = [
                frame["id"]
                for frame in indexed
                if start_seq <= (frame.get("sequence") or 0) <= end_seq
            ]

        # Union with explicit reaction frame ids and legacy back-ref.
        linked_frame_ids = list(dict.fromkeys(span_ids + reaction_ids))
        if not linked_frame_ids:
            linked_frame_ids = [
                fid for fid in legacy_frames_by_dialogue.get(dialogue_id, []) if fid in frame_index
            ]
        if not linked_frame_ids and start_frame_id and start_frame_id in frame_index:
            linked_frame_ids = [start_frame_id]
        if not linked_frame_ids:
            continue

        sequences = sorted(frame_index[fid] for fid in linked_frame_ids)
        duration = round(sum(_safe_float(frame_duration.get(fid), 0.0) for fid in linked_frame_ids), 1) or float(max(2, len(linked_frame_ids) * 2))
        override = dialogue_overrides.get(dialogue_id) or {}

        # frame_segments: emit only the parser's authored per-frame chunks
        # (long lines the line-splitter spread across a span). A short line
        # carries no segments — we intentionally leave the list empty rather
        # than synthesize one, and the UI captions the whole line once on its
        # anchor frame (primaryVisualFrameId, falling back to the first
        # linkedFrameId). See dialogueDisplay.ts:dialogueCaptionForFrame.
        raw_segments = list(item.get("frameSegments") or [])
        frame_segments: list[dict[str, Any]] = []
        if raw_segments:
            for seg in raw_segments:
                if not isinstance(seg, dict):
                    continue
                seg_fid = seg.get("frameId")
                seg_text = seg.get("text")
                if not seg_fid or not seg_text:
                    continue
                if seg_fid not in frame_index:
                    continue
                frame_segments.append(
                    {
                        "frameId": seg_fid,
                        "text": seg_text,
                        "order": int(seg.get("order", len(frame_segments))),
                    }
                )

        blocks.append(
            {
                "id": dialogue_id,
                "text": override.get("text") or item.get("line") or item.get("rawLine") or "",
                "character": override.get("character") or item.get("speaker") or item.get("castId") or "UNKNOWN",
                "startFrame": _safe_int(override.get("startFrame"), sequences[0]),
                "endFrame": _safe_int(override.get("endFrame"), sequences[-1]),
                "duration": round(_safe_float(override.get("duration"), duration), 1),
                "linkedFrameIds": linked_frame_ids,
                "primaryVisualFrameId": start_frame_id,
                "reactionFrameIds": reaction_ids,
                "frameSegments": frame_segments,
                "estimatedDurationSec": item.get("estimatedDurationSec"),
                "primaryClipDurationSec": item.get("primaryClipDurationSec"),
                "videoExtensionRequired": bool(item.get("videoExtensionRequired")),
                "videoExtensionCount": int(item.get("videoExtensionCount") or 0),
                "videoExtensionTotalDurationSec": _safe_float(item.get("videoExtensionTotalDurationSec"), 0.0),
                "videoExtensionSegmentDurationSec": int(item.get("videoExtensionSegmentDurationSec") or 0),
                "videoExtensionPrompt": item.get("videoExtensionPrompt") or "",
                "videoExtensionPaths": item.get("videoExtensionPaths") or [],
            }
        )

    return blocks
