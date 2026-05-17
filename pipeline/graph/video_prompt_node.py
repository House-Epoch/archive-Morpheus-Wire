"""Direct VideoPromptNode projection from FrameNode-authored fields."""

from __future__ import annotations

from typing import Any

from pipeline.graph.schema import VideoPromptDialogueTurn, VideoPromptNode


VIDEO_PROMPT_SOURCE_ORDER = [
    "dialogue",
    "speaker_id",
    "tone_delivery",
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


def _single_frame_from_state(prompt_state: dict[str, Any]) -> list[dict[str, Any]]:
    return [{
        "frame_id": prompt_state.get("frame_id") or "",
        "sequence_index": prompt_state.get("sequence_index") or 0,
        "dialogue": prompt_state.get("dialogue_turns") or [],
        "dialogue_line": prompt_state.get("dialogue_line") or prompt_state.get("dialogue") or "",
        "speaker_tag": prompt_state.get("speaker_tag") or "",
        "tone_delivery": prompt_state.get("tone_delivery") or "",
    }]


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
        tone = _compact_text(turn.tone_delivery)
        line = f'{prefix}: "{text}"' if prefix else f'"{text}"'
        if tone:
            line += f" | delivery: {tone}"
        lines.append(line)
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


def _join_prompt_parts(parts: list[str]) -> str:
    cleaned: list[str] = []
    for part in parts:
        lines = [_compact_text(line) for line in str(part or "").splitlines()]
        block = "\n".join(line for line in lines if line)
        if block:
            cleaned.append(block)
    return "\n\n".join(cleaned)


def build_video_prompt_node_from_prompt_state(prompt_state: dict[str, Any]) -> VideoPromptNode:
    """Build the direct video prompt packet from a single frame's prompt state."""
    frame_id = str(prompt_state.get("frame_id") or "")
    frames = _single_frame_from_state(prompt_state)
    turns = _dialogue_turns_from_frames(frames, prompt_state)

    # Part A: dialogue + speaker + delivery (direct from FrameNode)
    part_a = _dedupe_dialogue_text(turns)

    # Part B: per-frame REP video prompt
    part_b = str(prompt_state.get("rep_video_prompt") or "").strip()

    # Final prompt = Part A + Part B
    prompt_text = _join_prompt_parts([part_a, part_b])

    # motion_prompt is Part B only (the cinematic direction)
    motion_prompt = part_b

    rep_duration = 5
    try:
        rep_duration = max(1, min(10, int(prompt_state.get("rep_duration") or 5)))
    except (TypeError, ValueError):
        pass

    return VideoPromptNode(
        video_prompt_id=frame_id,
        frame_id=frame_id,
        dialogue_turns=turns,
        dialogue_text=part_a,
        dialogue_performance_prompt="",
        rep_duration=rep_duration,
        rep_duration_reason=_compact_text(prompt_state.get("rep_duration_reason")),
        rep_sensitivities=_compact_text(prompt_state.get("rep_sensitivities")),
        background_visual_description="",
        sfx_description="",
        atmospheric_sound_description="",
        shot_description="",
        lighting="",
        emotion="",
        source_order=list(VIDEO_PROMPT_SOURCE_ORDER),
        motion_prompt=motion_prompt,
        prompt_text=prompt_text,
    )


def dump_video_prompt_node(prompt_state: dict[str, Any]) -> dict[str, Any]:
    return build_video_prompt_node_from_prompt_state(prompt_state).model_dump(mode="json")
