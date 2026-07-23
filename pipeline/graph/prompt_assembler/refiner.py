"""
Frame Prompt Refiner — phase-6 video prompt grounding
======================================================

Takes a rendered frame image + the deterministic video prompt assembled
from pipeline.graph data and sends both to Grok's vision model (xAI API) to
produce a refined video prompt that is coherent with what is actually
visible in the frame.

The deterministic prompt carries narrative intent (dialogue, blocking,
emotional beats). The vision pass grounds that intent in the real pixel
content — fixing hallucinated positions, correcting character counts,
and tightening camera/motion cues to match the actual frame image.

Flow:
  1. assemble_video_prompt() builds the graph-derived prompt (unchanged)
  2. refine_video_prompt() can ground the legacy prompt in the frame image
  3. refine_rep_video_prompt() runs a phase-6-only REP wave over manifest
     context + neighboring images and writes rep_video_prompt without changing
     stage 1-3 graph construction
"""

from __future__ import annotations

import asyncio
import base64
import json
import math
import mimetypes
import os
import time
from datetime import datetime
from pathlib import Path
import re
from typing import Any

from pipeline.llm.xai_client import XAIClient, build_prompt_cache_key

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

XAI_API_KEY = os.getenv("XAI_API_KEY", "")
GROK_VISION_MODEL = "grok-latest"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default

# Max tokens for the refined prompt response body.
MAX_REFINE_TOKENS = 1200
MAX_REP_VIDEO_PROMPT_TOKENS = 1600
DEFAULT_MANIFEST_CONTEXT_CHARS = _env_int("MORPHEUSWIRE_REP_VIDEO_MANIFEST_CONTEXT_CHARS", 60000)


def _log(tag: str, msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"  [{ts}] [FrameRefiner:{tag}] {msg}")


# ---------------------------------------------------------------------------
# Image encoding
# ---------------------------------------------------------------------------

def _image_to_data_url(path: Path) -> str:
    """Encode a local image file as a data URL for the vision API."""
    mime = mimetypes.guess_type(str(path))[0] or "image/png"
    data = base64.b64encode(path.read_bytes()).decode()
    return f"data:{mime};base64,{data}"


def _resolve_project_path(project_dir: Path, value: str | Path | None) -> Path | None:
    """Resolve a stored relative/absolute project media path."""
    raw = str(value or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = project_dir / path
    return path


def _clip_text(value: str, max_chars: int) -> str:
    text = (value or "").strip()
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return text[:max_chars].rstrip() + f"\n...[truncated {omitted} chars for phase-6 prompt context]"


def _load_manifest_context(project_dir: Path, max_chars: int = DEFAULT_MANIFEST_CONTEXT_CHARS) -> str:
    """Load the full project manifest as bounded context for phase-6 REP video prompting."""
    manifest_path = project_dir / "project_manifest.json"
    if not manifest_path.exists():
        return ""
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        text = json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
    except Exception:  # noqa: bare-except-ok
        text = manifest_path.read_text(encoding="utf-8", errors="replace")
    return _clip_text(text, max_chars)


def _cast_bible_context(video_prompt: dict[str, Any]) -> str:
    snapshot = video_prompt.get("cast_bible_snapshot")
    if not isinstance(snapshot, dict):
        return ""

    lines: list[str] = []
    for character in snapshot.get("characters", []):
        pose = character.get("pose") or {}
        pose_name = (pose.get("pose") or "").strip()
        if not pose_name:
            continue
        name = (character.get("name") or character.get("character_id") or "Character").strip()
        modifiers = [
            str(item).strip()
            for item in pose.get("modifiers", [])
            if str(item).strip()
        ]
        line = f"- {name}: locked pose {pose_name}"
        if modifiers:
            line += f" | modifiers: {', '.join(modifiers)}"
        lines.append(line)

    if not lines:
        return ""

    return (
        "Locked cast bible pose references for this frame:\n"
        + "\n".join(lines)
        + "\nPreserve these pose locks unless the prompt explicitly calls for a transition."
    )


# ---------------------------------------------------------------------------
# System prompt for the vision refiner
# ---------------------------------------------------------------------------

REFINER_SYSTEM_PROMPT = """\
You are a video prompt refiner for a cinematic AI pipeline. You receive:
1. A rendered composed frame image
2. A graph-assembled video prompt containing narrative intent

Your job: produce a REFINED video prompt that is grounded in what is \
actually visible in the frame image while preserving the narrative intent.

Rules:
- LOOK at the image carefully. Describe what you actually see, not what \
  the graph prompt claims.
- Preserve dialogue lines exactly as given — never alter spoken words.
- Preserve the audio/ambient section — it comes from the script.
- Fix character positions, counts, poses, body facing directions, and eye/gaze \
  directions to match \
  the actual image.
- Preserve the distinction between body facing and gaze: a character can face \
  camera while eyes glance toward an off-center target.
- Tighten camera motion cues to match the actual composition (e.g. if the \
  frame shows a close-up, don't describe a wide establishing shot).
- Keep the emotional beat and dramatic purpose — just ground them in the \
  visible scene.
- Keep the prompt under 4000 characters (grok-video limit).
- Output ONLY the refined prompt text. No commentary, no markdown, no \
  explanation.
- Write in the same style as the input prompt: present-tense, cinematic \
  direction language.
"""

REFINER_CACHE_KEY = build_prompt_cache_key("frame-prompt-refiner", REFINER_SYSTEM_PROMPT)


REP_VIDEO_SYSTEM_PROMPT = """\
You are the Phase 6 REP video-prompt agent for a cinematic generation
pipeline. This is an exclusive video-generation wave. Do not rewrite,
repair, summarize, or mutate stage 1, stage 2, stage 3, the graph, the
manifest, image prompts, asset prompts, retired storyboard artifacts, or final-frame
image outputs.

You receive a rolling window of up to 5 frame images labeled
[i-2, i-1, i(target), i+1, i+2] plus the target frame's full context and
neighbor frame facts (action_summary, dialogue presence, cinematic_tag family,
visual_flow_element).

Apply REP internally with these sensitivity factors:
1. Importance — narrative weight of the target frame (climax, reveal, b-roll)
2. B-roll classification — atmospheric/filler frames should be shorter (2-4s)
3. Action complexity — complex physical action needs more time
4. Neighboring shots' role & action — how left/right neighbors affect pacing
5. Dialogue presence — dialogue frames auto-extend; if dialogue present, floor at 5s

Output TWO things:
1. A plain-text rep_video_prompt (max 1000 chars) — the cinematic motion/action
   prompt for the target frame only.
2. On the LAST line, a duration tag: ///DURATION: N  (N = integer 1–10)

Rules for the prompt:
- Treat the target frame image as the visual anchor for composition, identity,
  pose, wardrobe, props, lighting, and location.
- Use neighbor images as continuity anchors, preserving spatial logic and
  visual flow between frames.
- The TARGET frame image is the START pose of this clip; the i+1 neighbor
  image (and its frame_state / action in the neighbor facts) is the END pose.
  Write the motion so it BEGINS at the target pose and RESOLVES INTO the
  i+1 pose — that is how the action carries forward to the next frame.
- Carry only the motion. Do not re-describe the held target pose as if it
  were a still; describe the change that moves it toward the next frame.
- If the target frame is a settled/resolved pose (the motion already
  completed), the clip is the coda — the consequence that follows (a door
  shutting, dust settling), not a repeat of the completed action.
- Preserve the story intent from the manifest and deterministic prompt.
- Preserve spoken dialogue exactly when provided. Include speaker identity and
  tone_delivery as natural prose, not as a formatted field.
- Never add subtitles, captions, visible text, UI overlays, labels, watermarks,
  posters, or typography unless the frame image and manifest require them.
- Keep the prompt text under 1000 characters including spaces.
- The ///DURATION tag must be the very last line.
"""

REP_VIDEO_CACHE_KEY = build_prompt_cache_key("rep-video-prompt-refiner", REP_VIDEO_SYSTEM_PROMPT)

_DURATION_RE = re.compile(r"///DURATION:\s*(\d+)")

# REP prompt character budget (mirrors the system-prompt rule above).
REP_VIDEO_PROMPT_MAX_CHARS = 1000

# grok-video native clip bounds (kept local: refiner runs against prompt JSON,
# not the assembler module).
_REP_MIN_DURATION = 1
_REP_MAX_DURATION = 10


def _truncate_at_boundary(text: str, limit: int = REP_VIDEO_PROMPT_MAX_CHARS) -> str:
    """Trim to ``limit`` chars at a sentence boundary, falling back to a word
    boundary — never mid-word/mid-sentence (audit G8)."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    sentence_end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), cut.rfind("…"))
    if sentence_end >= limit // 2:
        return cut[: sentence_end + 1].rstrip()
    word_end = cut.rfind(" ")
    if word_end > 0:
        return cut[:word_end].rstrip()
    return cut.rstrip()


def _dialogue_min_duration_seconds(video_prompt: dict[str, Any]) -> float:
    """Dialogue-timing-derived minimum clip length for this frame.

    Derived from the assembler's `_estimate_dialogue_timing` outputs carried on
    the prompt dict. 0.0 when the frame has no spoken dialogue.
    """
    if not str(video_prompt.get("dialogue_line") or video_prompt.get("dialogue") or "").strip():
        return 0.0
    try:
        speech = float(video_prompt.get("estimated_speech_seconds") or 0.0)
    except (TypeError, ValueError):
        speech = 0.0
    try:
        pause = float(video_prompt.get("estimated_pause_seconds") or 0.0)
    except (TypeError, ValueError):
        pause = 0.0
    required = speech + pause
    if required <= 0.0:
        try:
            required = float(video_prompt.get("recommended_duration") or 0.0)
        except (TypeError, ValueError):
            required = 0.0
    return max(0.0, required)


# ---------------------------------------------------------------------------
# Core API call
# ---------------------------------------------------------------------------

async def _call_grok_vision(
    image_path: Path,
    graph_prompt: str,
    *,
    cast_bible_context: str = "",
    api_key: str = "",
    timeout_s: float | None = None,
) -> str:
    """Send frame image + graph prompt to Grok vision, return refined prompt."""
    key = api_key or XAI_API_KEY
    if not key:
        raise RuntimeError(
            "XAI_API_KEY not set — required for Grok vision frame refinement"
        )

    image_url = _image_to_data_url(image_path)

    messages = [
        {"role": "system", "content": REFINER_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {"url": image_url},
                },
                {
                    "type": "text",
                    "text": (
                        "Here is the graph-assembled video prompt for this frame:\n\n"
                        + f"{graph_prompt}\n\n"
                        + (
                            f"{cast_bible_context}\n\n"
                            if cast_bible_context
                            else ""
                        )
                        + "Refine this prompt based on what you actually see in the "
                        + "image. Output only the refined prompt."
                    ),
                },
            ],
        },
    ]

    payload = {
        "messages": messages,
    }

    client = XAIClient(api_key=key)
    return await client.generate_text(
        messages=payload["messages"],
        model=GROK_VISION_MODEL,
        task_hint="vision_prompt_refinement",
        schema_name="vision_prompt_refinement_text",
        temperature=0.3,
        max_tokens=MAX_REFINE_TOKENS,
        cache_key=REFINER_CACHE_KEY,
    )


def _rep_video_context_text(video_prompt: dict[str, Any], manifest_context: str) -> str:
    frame_id = str(video_prompt.get("frame_id") or "").strip()
    lines = [
        "Phase 6 REP video prompt input.",
        f"frame_id: {frame_id}",
        f"sequence_index: {video_prompt.get('sequence_index', '')}",
        f"anchor_role: {video_prompt.get('anchor_role', '')}",
        f"frame_state (this frame's held pose — the clip STARTS here): {video_prompt.get('frame_state', '')}",
        f"transition_action (the motion the clip carries out of this pose): {video_prompt.get('transition_action', '')}",
        f"transition_hint (advisory continuity nudge): {video_prompt.get('transition_hint', '')}",
        f"shot_type: {video_prompt.get('shot_type', '')}",
        f"camera_motion: {video_prompt.get('camera_motion', '')}",
        f"dialogue: {video_prompt.get('dialogue') or video_prompt.get('dialogue_line') or ''}",
        f"speaker_tag: {video_prompt.get('speaker_tag') or ''}",
        f"tone_delivery: {video_prompt.get('tone_delivery') or video_prompt.get('voice_delivery') or ''}",
        "",
        "Deterministic graph video prompt:",
        str(video_prompt.get("prompt") or ""),
    ]
    prompt_sheet = str(video_prompt.get("prompt_sheet_video_text") or "").strip()
    if prompt_sheet:
        lines.extend(["", "Prompt-sheet video context:", _clip_text(prompt_sheet, 16000)])
    if manifest_context:
        lines.extend(["", "Full project manifest context:", manifest_context])
    lines.append("")
    lines.append("Return only the final unstructured rep_video_prompt text.")
    return "\n".join(str(line) for line in lines)


async def _call_rep_video_prompt_agent(
    *,
    target_frame_index: int,
    window_image_paths: list[Path],
    window_frame_ids: list[str],
    window_context: list[dict[str, Any]],
    target_context_text: str,
    api_key: str = "",
) -> tuple[str, int]:
    """Send rolling-5 visual window + manifest context to the REP video agent.

    Returns (rep_video_prompt, duration) where duration is 1–10.
    """
    key = api_key or XAI_API_KEY
    if not key:
        raise RuntimeError("XAI_API_KEY not set — required for REP video prompt generation")

    content: list[dict[str, Any]] = []
    image_labels: list[str] = []
    for i, image_path in enumerate(window_image_paths):
        if not image_path.exists():
            continue
        label = f"frame {window_frame_ids[i]}" if i < len(window_frame_ids) else f"frame {i}"
        if i == target_frame_index:
            label += " (TARGET)"
        image_labels.append(label)
        content.append({"type": "image_url", "image_url": {"url": _image_to_data_url(image_path)}})

    neighbor_facts_lines: list[str] = []
    for ctx in window_context:
        fid = str(ctx.get("frame_id") or "")
        parts = [f"frame_id={fid}"]
        if ctx.get("anchor_role"):
            parts.append(f"anchor_role={ctx['anchor_role']}")
        if ctx.get("frame_state"):
            parts.append(f"frame_state(pose)={ctx['frame_state']}")
        if ctx.get("transition_action"):
            parts.append(f"transition={ctx['transition_action']}")
        if ctx.get("action_summary"):
            parts.append(f"action={ctx['action_summary']}")
        parts.append(f"dialogue={'yes' if ctx.get('dialogue_present') else 'no'}")
        if ctx.get("cinematic_tag"):
            parts.append(f"cinematic_tag={ctx['cinematic_tag']}")
        if ctx.get("visual_flow_element"):
            parts.append(f"visual_flow={ctx['visual_flow_element']}")
        neighbor_facts_lines.append("; ".join(parts))

    content.append({
        "type": "text",
        "text": (
            "Images in order: "
            + (", ".join(image_labels) if image_labels else "target frame only")
            + "\n\nNeighbor frame facts:\n"
            + "\n".join(neighbor_facts_lines)
            + "\n\n"
            + target_context_text
        ),
    })

    client = XAIClient(api_key=key)
    raw = await client.generate_text(
        messages=[
            {"role": "system", "content": REP_VIDEO_SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ],
        model=GROK_VISION_MODEL,
        task_hint="rep_video_prompt_generation",
        schema_name="rep_video_prompt_text",
        temperature=0.35,
        max_tokens=MAX_REP_VIDEO_PROMPT_TOKENS,
        cache_key=REP_VIDEO_CACHE_KEY,
    )

    return _parse_rep_video_response(raw)


def _parse_rep_video_response(raw: str) -> tuple[str, int]:
    """Parse REP agent response into (prompt_text, duration)."""
    text = (raw or "").strip()
    duration = 5
    match = _DURATION_RE.search(text)
    if match:
        try:
            duration = max(1, min(10, int(match.group(1))))
        except (TypeError, ValueError):
            duration = 5
        text = text[:match.start()].rstrip()
    if len(text) < 80:
        return (text, duration)
    return (text, duration)


# ---------------------------------------------------------------------------
# Single frame refinement
# ---------------------------------------------------------------------------

async def refine_video_prompt(
    video_prompt: dict,
    project_dir: Path,
    *,
    api_key: str = "",
) -> dict:
    """Refine a single video prompt dict using the frame's rendered image.

    Args:
        video_prompt: The dict returned by assemble_video_prompt()
        project_dir: Project root (frame images are relative to this)
        api_key: Optional XAI API key override

    Returns:
        Updated video_prompt dict with:
          - prompt: the vision-refined text
          - original_graph_prompt: the pre-refinement prompt (preserved)
          - refined_by: "grok-vision"
    """
    frame_id = video_prompt["frame_id"]
    image_rel = video_prompt.get("input_image_path", "")
    image_path = project_dir / image_rel

    if not image_path.exists():
        _log(frame_id, f"Frame image not found at {image_path}, skipping refinement")
        video_prompt["refined_by"] = "skipped:no_image"
        return video_prompt

    if not (api_key or XAI_API_KEY):
        _log(frame_id, "XAI_API_KEY missing, skipping refinement")
        video_prompt["refined_by"] = "skipped:no_api_key"
        return video_prompt

    graph_prompt = video_prompt["prompt"]
    cast_bible_context = _cast_bible_context(video_prompt)
    _log(frame_id, f"Refining via {GROK_VISION_MODEL} ({len(graph_prompt)} chars)")

    t0 = time.monotonic()
    try:
        refined = await _call_grok_vision(
            image_path,
            graph_prompt,
            cast_bible_context=cast_bible_context,
            api_key=api_key,
        )
    except Exception as e:
        _log(frame_id, f"Vision refinement failed: {e}")
        video_prompt["refined_by"] = f"failed:{type(e).__name__}"
        return video_prompt

    elapsed = round(time.monotonic() - t0, 1)

    # Reject empty or near-empty refines — Grok occasionally returns a
    # bare safety-refusal blank or a short ack that, when written back
    # to video_prompt["prompt"], would propagate as an empty payload to
    # Replicate r2v and trip "prediction aborted (PA)". Keep the
    # original graph prompt in that case and tag the failure so the
    # worker can warn but still ship something.
    refined_text = (refined or "").strip()
    if len(refined_text) < 80:
        _log(frame_id, f"Refiner returned only {len(refined_text)} chars — keeping graph prompt")
        video_prompt["refined_by"] = "skipped:refined_too_short"
        return video_prompt

    video_prompt["original_graph_prompt"] = graph_prompt
    video_prompt["prompt"] = refined_text
    video_prompt["refined_by"] = "grok-vision"
    video_prompt["refine_model"] = GROK_VISION_MODEL
    video_prompt["refine_elapsed_s"] = elapsed

    _log(frame_id, f"Refined: {len(graph_prompt)} → {len(refined_text)} chars ({elapsed}s)")
    return video_prompt


async def refine_rep_video_prompt(
    video_prompt: dict[str, Any],
    project_dir: Path,
    *,
    manifest_context: str = "",
    window_prompts: list[dict[str, Any]] | None = None,
    window_image_paths: list[Path | None] | None = None,
    window_frame_ids: list[str] | None = None,
    target_index: int = 2,
    api_key: str = "",
) -> dict[str, Any]:
    """Generate a phase-6-only plain-text REP video prompt for one frame.

    Uses a rolling-5 window of neighboring frame images and context for
    continuity-aware prompt generation with ///DURATION consensus.

    This pass writes ``rep_video_prompt``, ``rep_duration``, and related
    phase-6 metadata.  It intentionally leaves ``prompt``, manifest/graph
    fields, and stage 1-3 outputs untouched.
    """
    frame_id = str(video_prompt.get("frame_id") or "unknown")
    image_path = _resolve_project_path(project_dir, video_prompt.get("input_image_path"))

    if not image_path or not image_path.exists():
        _log(frame_id, f"Frame image not found at {image_path}, skipping REP video prompt")
        video_prompt["refined_by"] = "skipped:no_image"
        video_prompt["rep_video_prompt_status"] = "skipped:no_image"
        return video_prompt

    if not (api_key or XAI_API_KEY):
        _log(frame_id, "XAI_API_KEY missing, skipping REP video prompt")
        video_prompt["refined_by"] = "skipped:no_api_key"
        video_prompt["rep_video_prompt_status"] = "skipped:no_api_key"
        return video_prompt

    if not manifest_context:
        manifest_context = _load_manifest_context(project_dir)

    # Build window context from neighbor prompts
    window_context: list[dict[str, Any]] = []
    for wp in (window_prompts or []):
        dialogue_present = bool(
            str(wp.get("dialogue_line") or wp.get("dialogue") or "").strip()
            or wp.get("dialogue_turns")
        )
        window_context.append({
            "frame_id": str(wp.get("frame_id") or ""),
            "action_summary": str(wp.get("action_summary") or wp.get("shot_description") or "").strip(),
            "frame_state": str(wp.get("frame_state") or "").strip(),
            "transition_action": str(wp.get("transition_action") or "").strip(),
            "anchor_role": str(wp.get("anchor_role") or "").strip(),
            "dialogue_present": dialogue_present,
            "cinematic_tag": str(wp.get("cinematic_tag") or wp.get("cinematic_tag_family") or "").strip(),
            "visual_flow_element": str(wp.get("visual_flow_element") or "").strip(),
        })

    # Filter window images to only existing files, adjust target_index
    valid_paths: list[Path] = []
    valid_ids: list[str] = []
    adjusted_target = target_index
    raw_paths = window_image_paths or []
    raw_ids = window_frame_ids or []
    for i, raw_path in enumerate(raw_paths):
        if raw_path is not None and Path(raw_path).exists():
            valid_paths.append(Path(raw_path))
            valid_ids.append(raw_ids[i] if i < len(raw_ids) else str(i))
        elif i < target_index:
            adjusted_target -= 1
    if not valid_paths:
        valid_paths = [image_path]
        valid_ids = [frame_id]
        adjusted_target = 0

    context_text = _rep_video_context_text(video_prompt, manifest_context)
    _log(
        frame_id,
        f"Generating REP video prompt via {GROK_VISION_MODEL} "
        f"(window={len(valid_paths)} images, {len(context_text)} context chars)",
    )

    t0 = time.monotonic()
    try:
        rep_text, duration = await _call_rep_video_prompt_agent(
            target_frame_index=adjusted_target,
            window_image_paths=valid_paths,
            window_frame_ids=valid_ids,
            window_context=window_context,
            target_context_text=context_text,
            api_key=api_key,
        )
    except Exception as e:
        _log(frame_id, f"REP video prompt failed: {e}")
        video_prompt["refined_by"] = f"failed:{type(e).__name__}"
        video_prompt["rep_video_prompt_status"] = f"failed:{type(e).__name__}"
        return video_prompt

    elapsed = round(time.monotonic() - t0, 1)
    rep_text = (rep_text or "").strip()
    if len(rep_text) < 80:
        _log(frame_id, f"REP video prompt returned only {len(rep_text)} chars — keeping graph prompt")
        video_prompt["refined_by"] = "skipped:rep_prompt_too_short"
        video_prompt["rep_video_prompt_status"] = "skipped:rep_prompt_too_short"
        return video_prompt

    rep_text = _truncate_at_boundary(rep_text, REP_VIDEO_PROMPT_MAX_CHARS)

    # G8: never let the REP consensus shrink the clip below what the authored
    # dialogue needs to be spoken. Clamp up to the dialogue-timing-derived
    # minimum (capped at the model max) and keep dialogue_fit_status honest
    # when the override changes the duration story.
    rep_duration_reason = "rep_consensus"
    dialogue_min = _dialogue_min_duration_seconds(video_prompt)
    if dialogue_min > 0:
        required = min(_REP_MAX_DURATION, max(_REP_MIN_DURATION, math.ceil(dialogue_min)))
        if duration < required:
            _log(
                frame_id,
                f"REP duration {duration}s below dialogue minimum "
                f"{dialogue_min:.1f}s — clamping to {required}s",
            )
            duration = required
            rep_duration_reason = "rep_consensus_clamped_to_dialogue_minimum"
        if dialogue_min > _REP_MAX_DURATION and not video_prompt.get("dialogue_extension_required"):
            video_prompt["dialogue_fit_status"] = "capped_to_model_max"

    video_prompt["rep_video_prompt"] = rep_text
    video_prompt["rep_duration"] = duration
    video_prompt["rep_duration_reason"] = rep_duration_reason
    video_prompt["rep_video_prompt_model"] = GROK_VISION_MODEL
    video_prompt["rep_video_prompt_elapsed_s"] = elapsed
    video_prompt["rep_video_prompt_status"] = "complete"
    video_prompt["duration"] = duration
    video_prompt["refined_by"] = "rep-video"

    # G8: rebuild the VideoPromptNode payload so node consumers see the
    # refined motion prompt + duration instead of the stale pre-REP packet.
    try:
        from pipeline.graph.video_prompt_node import dump_video_prompt_node

        video_prompt["video_prompt_node"] = dump_video_prompt_node(video_prompt)
    except Exception as e:  # noqa: BLE001 — refinement result must still ship
        _log(frame_id, f"video_prompt_node refresh failed: {e}")

    _log(frame_id, f"REP video prompt: {len(rep_text)} chars, duration={duration}s ({elapsed}s)")
    return video_prompt


# ---------------------------------------------------------------------------
# Batch refinement — all frames in a project
# ---------------------------------------------------------------------------

async def refine_all_video_prompts(
    project_dir: Path,
    *,
    api_key: str = "",
    concurrency: int = 3,
) -> dict:
    """Run per-frame REP wave with rolling-5 window over all video prompts.

    Reads each ``*_video.json`` from ``video/prompts/`` in frame order,
    builds a rolling-5 image window per frame, dispatches REP agents in
    parallel (bounded by *concurrency*), and writes updated JSONs back.

    Returns:
        Summary dict with counts.
    """
    prompt_dir = project_dir / "video" / "prompts"
    if not prompt_dir.exists():
        return {"refined": 0, "skipped": 0, "failed": 0, "error": "no video/prompts dir"}

    # Natural (numeric) ordering — a lexicographic sort breaks the i±2 REP
    # window past 999 frames ("f_1000" < "f_999"), see audit G17.
    def _natural_key(path: Path) -> tuple:
        return (
            tuple(int(token) for token in re.findall(r"\d+", path.name)),
            path.name,
        )

    json_files = sorted(prompt_dir.glob("*_video.json"), key=_natural_key)
    if not json_files:
        return {"refined": 0, "skipped": 0, "failed": 0}

    # Load all prompts in frame order
    all_prompts: list[tuple[Path, dict[str, Any]]] = []
    for json_path in json_files:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        all_prompts.append((json_path, data))

    manifest_context = _load_manifest_context(project_dir)
    sem = asyncio.Semaphore(concurrency)
    results = {"refined": 0, "skipped": 0, "failed": 0}

    async def _process_one(idx: int):
        async with sem:
            json_path, data = all_prompts[idx]
            n = len(all_prompts)

            # Build rolling-5 window: [max(0, i-2) .. min(n-1, i+2)]
            win_start = max(0, idx - 2)
            win_end = min(n - 1, idx + 2)
            target_in_window = idx - win_start

            window_prompts = [all_prompts[j][1] for j in range(win_start, win_end + 1)]
            window_image_paths: list[Path | None] = []
            window_frame_ids: list[str] = []
            for j in range(win_start, win_end + 1):
                wp = all_prompts[j][1]
                fid = str(wp.get("frame_id") or "")
                window_frame_ids.append(fid)
                img_rel = wp.get("input_image_path", "")
                if img_rel:
                    img_path = _resolve_project_path(project_dir, img_rel)
                    window_image_paths.append(img_path)
                else:
                    window_image_paths.append(None)

            refined = await refine_rep_video_prompt(
                data,
                project_dir,
                manifest_context=manifest_context,
                window_prompts=window_prompts,
                window_image_paths=window_image_paths,
                window_frame_ids=window_frame_ids,
                target_index=target_in_window,
                api_key=api_key,
            )

            refined_by = str(refined.get("refined_by") or "")
            if refined_by == "rep-video":
                results["refined"] += 1
            elif "failed" in refined_by:
                results["failed"] += 1
            else:
                results["skipped"] += 1

            json_path.write_text(
                json.dumps(refined, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    await asyncio.gather(*[_process_one(i) for i in range(len(all_prompts))])

    _log("Batch", f"Done: {results['refined']} refined, "
         f"{results['skipped']} skipped, {results['failed']} failed")
    return results
