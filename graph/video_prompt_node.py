"""Direct VideoPromptNode projection from FrameNode-authored fields."""

from __future__ import annotations

from typing import Any

from graph.schema import VideoPromptDialogueTurn, VideoPromptNode


VIDEO_PROMPT_SOURCE_ORDER = [
    "dialogue",
    "tone_delivery",
    "speaker_id",
    "video_bundle_prompt",
    "background_visual_description",
    "sfx_description",
    "atmospheric_sound_description",
    "shot_description",
    "lighting",
    "emotion",
]


def _compact_text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return dict(value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    return {}


def _ordered_frames(prompt_state: dict[str, Any]) -> list[dict[str, Any]]:
    context = _as_dict(prompt_state.get("video_bundle_compiled_context"))
    frames = [_as_dict(frame) for frame in context.get("frames") or []]
    if not frames:
        frames = [{
            "frame_id": prompt_state.get("frame_id") or "",
            "sequence_index": prompt_state.get("sequence_index") or 0,
            "dialogue": prompt_state.get("dialogue_turns") or [],
            "dialogue_line": prompt_state.get("dialogue_line") or prompt_state.get("dialogue") or "",
            "speaker_tag": prompt_state.get("speaker_tag") or "",
            "tone_delivery": prompt_state.get("tone_delivery") or "",
            "background_visual_description": prompt_state.get("background_visual_description") or "",
            "sfx_description": prompt_state.get("sfx_description") or "",
            "atmospheric_sound_description": prompt_state.get("atmospheric_sound_description") or "",
            "shot_description": prompt_state.get("shot_description") or "",
            "lighting": prompt_state.get("lighting") or "",
            "emotion": prompt_state.get("emotion") or "",
        }]

    frame_order = [
        str(frame_id)
        for frame_id in prompt_state.get("video_bundle_frame_ids") or []
        if str(frame_id).strip()
    ]
    order_by_frame = {frame_id: index for index, frame_id in enumerate(frame_order)}

    def sort_key(frame: dict[str, Any]) -> tuple[int, int, str]:
        frame_id = str(frame.get("frame_id") or "")
        try:
            sequence_index = int(frame.get("sequence_index") or 0)
        except (TypeError, ValueError):
            sequence_index = 0
        return (order_by_frame.get(frame_id, 10**9), sequence_index, frame_id)

    return sorted(frames, key=sort_key)


def _turn_from_payload(frame_id: str, payload: dict[str, Any]) -> VideoPromptDialogueTurn | None:
    text = _compact_text(payload.get("text") or payload.get("line") or payload.get("dialogue_line"))
    speaker_id = _compact_text(payload.get("speaker_id") or payload.get("cast_id"))
    speaker_tag = _compact_text(payload.get("speaker_tag") or payload.get("speaker") or payload.get("name"))
    tone_delivery = _compact_text(
        payload.get("tone_delivery")
        or payload.get("performance_direction")
        or payload.get("delivery")
    )
    text_coordinate = _compact_text(payload.get("text_coordinate") or payload.get("dialogue_id"))
    if not any((text, speaker_id, speaker_tag, tone_delivery, text_coordinate)):
        return None
    return VideoPromptDialogueTurn(
        frame_id=frame_id,
        cast_id=speaker_id,
        speaker_id=speaker_id,
        speaker_tag=speaker_tag,
        tone_delivery=tone_delivery,
        text=text,
        text_coordinate=text_coordinate,
    )


def _dialogue_turns_from_frames(
    frames: list[dict[str, Any]],
    prompt_state: dict[str, Any],
) -> list[VideoPromptDialogueTurn]:
    turns: list[VideoPromptDialogueTurn] = []
    for frame in frames:
        frame_id = str(frame.get("frame_id") or "")
        for raw_turn in frame.get("dialogue") or []:
            turn = _turn_from_payload(frame_id, _as_dict(raw_turn))
            if turn is not None:
                turns.append(turn)
        if not frame.get("dialogue"):
            fallback = {
                "dialogue_line": frame.get("dialogue_line") or "",
                "speaker_tag": frame.get("speaker_tag") or "",
                "tone_delivery": frame.get("tone_delivery") or "",
                "text_coordinate": frame.get("text_coordinate") or "",
            }
            turn = _turn_from_payload(frame_id, fallback)
            if turn is not None:
                turns.append(turn)

    if turns:
        return turns

    context = _as_dict(prompt_state.get("video_bundle_compiled_context"))
    for raw_turn in context.get("dialogue_turns") or []:
        payload = _as_dict(raw_turn)
        frame_id = _compact_text(payload.get("start_frame") or payload.get("frame_id"))
        turn = _turn_from_payload(frame_id, payload)
        if turn is not None:
            turns.append(turn)
    return turns


def _dedupe_dialogue_text(turns: list[VideoPromptDialogueTurn]) -> str:
    seen: set[str] = set()
    lines: list[str] = []
    for turn in turns:
        text = _compact_text(turn.text)
        if not text:
            continue
        key = _compact_text(turn.text_coordinate) or text.lower()
        if key in seen:
            continue
        seen.add(key)
        prefix = _compact_text(turn.speaker_tag or turn.speaker_id)
        lines.append(f'{prefix}: "{text}"' if prefix else f'"{text}"')
    return "\n".join(lines)


def _dialogue_audit_block(turns: list[VideoPromptDialogueTurn]) -> str:
    lines: list[str] = []
    for turn in turns:
        text = _compact_text(turn.text)
        speaker = _compact_text(turn.speaker_id or turn.speaker_tag)
        tag = _compact_text(turn.speaker_tag)
        tone = _compact_text(turn.tone_delivery)
        parts = []
        if speaker:
            parts.append(f"speaker_id {speaker}")
        if tag and tag != speaker:
            parts.append(f"speaker_tag {tag}")
        if tone:
            parts.append(f"tone_delivery {tone}")
        if text:
            parts.append(f'"{text}"')
        line = "; ".join(parts)
        if line:
            lines.append(f"{turn.frame_id}: {line}" if turn.frame_id else line)
    return "\n".join(lines)


def _dialogue_motion_block(turns: list[VideoPromptDialogueTurn]) -> str:
    lines: list[str] = []
    seen: set[tuple[str, str, str]] = set()
    for turn in turns:
        speaker = _compact_text(turn.speaker_id or turn.speaker_tag)
        tone = _compact_text(turn.tone_delivery)
        key = (turn.frame_id, speaker, tone)
        if key in seen or not any(key):
            continue
        seen.add(key)
        detail = []
        if speaker:
            detail.append(f"speaker_id {speaker}")
        if tone:
            detail.append(f"tone_delivery {tone}")
        if detail:
            lines.append(f"{turn.frame_id}: " + "; ".join(detail))
    return "\n".join(lines)


def _format_section(title: str, body: str | list[str]) -> str:
    if isinstance(body, list):
        cleaned = [_compact_text(line) for line in body if _compact_text(line)]
        content = "\n".join(cleaned)
    else:
        cleaned_lines = [_compact_text(line) for line in str(body or "").splitlines()]
        content = "\n".join(line for line in cleaned_lines if line)
    return f"{title}:\n{content}" if content else ""


def _sanitize_video_bundle_prompt(prompt: str, turns: list[VideoPromptDialogueTurn]) -> str:
    """Keep REP bundle text as the visual/motion middle only.

    The orchids experiment showed better visual motion when the middle prompt
    had time-coded camera and acting detail, but it also let audio/dialogue
    leak into that freeform body. Dialogue and sound stay deterministic here.
    """
    text = str(prompt or "").strip()
    if not text:
        return ""

    exact_dialogue = [
        _compact_text(turn.text)
        for turn in turns
        if _compact_text(turn.text)
    ]
    metadata_values = {
        _compact_text(value).lower()
        for turn in turns
        for value in (
            turn.text_coordinate,
        )
        if _compact_text(value)
    }
    section_stop_titles = {
        "AUDIO",
        "AUDIO DESCRIPTION",
        "DIALOGUE",
        "DIALOGUE FIRST",
        "SOUND",
        "SOUND DIRECTION",
    }
    metadata_markers = (
        "speaker_id=",
        "speaker_tag=",
        "text_coordinate=",
        "dialogue_id=",
        "dialogue=",
        "exact line",
        "exact text",
        "native audio",
        "lip-sync",
        "lipsync",
    )
    kept: list[str] = []
    skipping_section = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        title = line.rstrip(":").strip().upper()
        if title in section_stop_titles:
            skipping_section = True
            continue
        if skipping_section:
            if not line:
                skipping_section = False
            continue
        lower = line.lower()
        if any(marker in lower for marker in metadata_markers):
            continue
        if any(value and value in lower for value in metadata_values):
            continue
        for dialogue_line in exact_dialogue:
            if dialogue_line and dialogue_line in line:
                line = line.replace(f'"{dialogue_line}"', "the specified dialogue line")
                line = line.replace(dialogue_line, "the specified dialogue line")
        if line:
            kept.append(line)
    return "\n".join(kept).strip()


def _aggregate_frame_field(frames: list[dict[str, Any]], field_name: str) -> str:
    lines: list[str] = []
    for frame in frames:
        frame_id = str(frame.get("frame_id") or "")
        value = _compact_text(frame.get(field_name))
        if not value:
            continue
        lines.append(f"{frame_id}: {value}" if frame_id else value)
    return "\n".join(lines)


def _frame_actor_motion_block(frames: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for frame in frames:
        frame_id = str(frame.get("frame_id") or "")
        cast_lines: list[str] = []
        for cast in frame.get("cast_visible") or []:
            item = _as_dict(cast)
            cast_id = _compact_text(item.get("cast_id") or item.get("name"))
            parts = [
                _compact_text(item.get("position") or item.get("screen_position")),
                _compact_text(item.get("depth") or item.get("spatial_position")),
                _compact_text(item.get("head_facing") or item.get("facing_direction")),
                _compact_text(item.get("body_facing")),
                _compact_text(item.get("state") or item.get("active_state_tag")),
                _compact_text(item.get("interaction_document") or item.get("action") or item.get("movement")),
            ]
            detail = "; ".join(part for part in parts if part)
            if cast_id and detail:
                cast_lines.append(f"{cast_id}: {detail}")
            elif detail:
                cast_lines.append(detail)
        if cast_lines:
            prefix = f"{frame_id}: " if frame_id else ""
            lines.append(prefix + " | ".join(cast_lines))
    return "\n".join(lines)


def _join_prompt_parts(parts: list[str]) -> str:
    cleaned: list[str] = []
    for part in parts:
        lines = [_compact_text(line) for line in str(part or "").splitlines()]
        block = "\n".join(line for line in lines if line)
        if block:
            cleaned.append(block)
    return "\n\n".join(cleaned)


def build_video_prompt_node_from_prompt_state(prompt_state: dict[str, Any]) -> VideoPromptNode:
    """Build the direct video prompt packet in the operator-defined order."""
    frames = _ordered_frames(prompt_state)
    frame_ids = [
        str(frame.get("frame_id") or "")
        for frame in frames
        if str(frame.get("frame_id") or "").strip()
    ]
    anchor_frame_id = str(prompt_state.get("frame_id") or (frame_ids[0] if frame_ids else "") or "")
    bundle_id = _compact_text(prompt_state.get("video_bundle_id"))
    turns = _dialogue_turns_from_frames(frames, prompt_state)

    dialogue_audit = _dialogue_audit_block(turns)
    dialogue_motion = _format_section("DIALOGUE PERFORMANCE METADATA", _dialogue_motion_block(turns))
    video_bundle_prompt = _sanitize_video_bundle_prompt(
        str(prompt_state.get("video_bundle_prompt") or ""),
        turns,
    )
    background_visual_description = _aggregate_frame_field(frames, "background_visual_description")
    sfx_description = _aggregate_frame_field(frames, "sfx_description")
    atmospheric_sound_description = _aggregate_frame_field(frames, "atmospheric_sound_description")
    shot_description = _aggregate_frame_field(frames, "shot_description")
    lighting = _aggregate_frame_field(frames, "lighting")
    emotion = _aggregate_frame_field(frames, "emotion")
    actor_motion = _frame_actor_motion_block(frames)

    reference_frame_use = [
        "Use the supplied frame image as visual truth for faces, wardrobe, props, blocking, lighting, and location.",
        "Animate between frame anchors with natural gaze, hands, posture, breath, body weight, and camera motion.",
        "Keep continuity across all listed frame ids; avoid abrupt resets unless the video_bundle_prompt explicitly calls for /cut or /fade.",
    ]
    sound_direction = [
        "Use only the prefixed dialogue text, tone_delivery metadata, sfx_description, and atmospheric_sound_description.",
        "If dialogue is present, speak each authored line once with native audio, then hold non-dialogue ambience.",
        "If no dialogue is present, forbid voice and lip articulation; use ambience and action sound only.",
    ]
    guardrails = [
        "No subtitles, captions, speech bubbles, lyric text, labels, watermarks, UI overlays, or invented dialogue.",
        "Do not invent new plot events, extra speakers, modern objects, or identity/wardrobe changes.",
    ]

    motion_prompt = _join_prompt_parts([
        dialogue_motion,
        _format_section("VIDEO BUNDLE PROMPT", video_bundle_prompt),
        _format_section("BACKGROUND_VISUAL_DESCRIPTION", background_visual_description),
        _format_section("SFX_DESCRIPTION", sfx_description),
        _format_section("ATMOSPHERIC_SOUND_DESCRIPTION", atmospheric_sound_description),
        _format_section("SHOT_DESCRIPTION", shot_description),
        _format_section("LIGHTING", lighting),
        _format_section("EMOTION", emotion),
        _format_section("REFERENCE FRAME USE", reference_frame_use),
        _format_section("ACTING AND MOTION DIRECTION", actor_motion),
        _format_section("SOUND DIRECTION", sound_direction),
        _format_section("OUTPUT GUARDRAILS", guardrails),
    ])
    prompt_text = _join_prompt_parts([
        _format_section("DIALOGUE AUDIT", dialogue_audit),
        _format_section("VIDEO BUNDLE PROMPT", video_bundle_prompt),
        _format_section("BACKGROUND_VISUAL_DESCRIPTION", background_visual_description),
        _format_section("SFX_DESCRIPTION", sfx_description),
        _format_section("ATMOSPHERIC_SOUND_DESCRIPTION", atmospheric_sound_description),
        _format_section("SHOT_DESCRIPTION", shot_description),
        _format_section("LIGHTING", lighting),
        _format_section("EMOTION", emotion),
        _format_section("REFERENCE FRAME USE", reference_frame_use),
        _format_section("ACTING AND MOTION DIRECTION", actor_motion),
        _format_section("SOUND DIRECTION", sound_direction),
        _format_section("OUTPUT GUARDRAILS", guardrails),
    ])

    return VideoPromptNode(
        video_prompt_id=bundle_id or anchor_frame_id,
        frame_id=anchor_frame_id,
        frame_ids=frame_ids or ([anchor_frame_id] if anchor_frame_id else []),
        bundle_id=bundle_id,
        bundle_type=_compact_text(prompt_state.get("video_bundle_type")),
        dialogue_turns=turns,
        dialogue_text=_dedupe_dialogue_text(turns),
        dialogue_performance_prompt=dialogue_motion,
        video_bundle_prompt=video_bundle_prompt,
        background_visual_description=background_visual_description,
        sfx_description=sfx_description,
        atmospheric_sound_description=atmospheric_sound_description,
        shot_description=shot_description,
        lighting=lighting,
        emotion=emotion,
        source_order=list(VIDEO_PROMPT_SOURCE_ORDER),
        motion_prompt=motion_prompt,
        prompt_text=prompt_text,
    )


def dump_video_prompt_node(prompt_state: dict[str, Any]) -> dict[str, Any]:
    return build_video_prompt_node_from_prompt_state(prompt_state).model_dump(mode="json")
