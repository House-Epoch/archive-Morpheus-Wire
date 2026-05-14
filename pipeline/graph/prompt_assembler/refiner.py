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
import mimetypes
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from pipeline.llm.xai_client import XAIClient, build_prompt_cache_key

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

XAI_API_KEY = os.getenv("XAI_API_KEY", "")
GROK_VISION_MODEL = "grok-4-1-fast-reasoning"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default

# Max tokens for the refined prompt response body.
MAX_REFINE_TOKENS = 1200
MAX_REP_VIDEO_PROMPT_TOKENS = 1600
MAX_REP_VIDEO_BUNDLE_PROMPT_TOKENS = 2000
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
    except Exception:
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

You receive the full project manifest context, one frame's parsed fields,
the deterministic graph video prompt, the current frame image, and sometimes
the previous/next frame images. Apply REP internally:
- Decision: write the single best rep_video_prompt for this frame.
- Sensitivities: notice how the decision should change if visual anchoring,
  dialogue timing, speaker identity, tone_delivery, or neighbor continuity
  would shift.
- Aggregation: fold those sensitivities into one stable final prompt.

Output only one unstructured plain-text prompt. Do not output JSON, markdown,
field names, section headers, labels, bullets, analysis, or sensitivity notes.

Rules for the prompt:
- Treat the current frame image as the visual anchor for composition, identity,
  pose, wardrobe, props, lighting, and location.
- Use previous and next images as continuity anchors when provided, preserving
  spatial logic and visual flow between frames.
- Preserve the story intent from the manifest and deterministic prompt.
- Preserve spoken dialogue exactly when provided. Include speaker identity and
  tone_delivery as natural prose, not as a formatted field.
- Never add subtitles, captions, visible text, UI overlays, labels, watermarks,
  posters, or typography unless the frame image and manifest require them.
- Keep the prompt under 1000 characters including spaces.
"""

REP_VIDEO_CACHE_KEY = build_prompt_cache_key("rep-video-prompt-refiner", REP_VIDEO_SYSTEM_PROMPT)


REP_VIDEO_BUNDLE_SYSTEM_PROMPT = """\
You are the Phase 6 REP video-prompt director for a cinematic generation pipeline.
You are also a SENSITIVE AGENT tasked with keeping your output within a tight character budget.

You receive:
- Up to 3 frame images in sequence order
- Up to 4 cast reference images for identity lock
- Context from FramePromptNode (world, cast states, location, props)

Your job: write ONE continuous cinematic prompt in camera shot-list format.

CHARACTER BUDGET (self-enforced, no truncation allowed):
- Target: ~2500 characters
- Hard ceiling: 3000 characters
- You must monitor your own length as you write. If you near the ceiling, compress camera descriptions into tighter verbs, collapse redundant acting notes, and merge ambient sound with SFX into single phrases.
- Do not rely on downstream truncation. Your output is used verbatim.

Required elements (all in a single flowing prompt):
1. Camera / Shot — shot type, angle, lens, movement
2. Motion Between Frames — how action flows from frame N to frame N+1
3. Acting — what each visible cast member is doing
4. Cast Coming Onscreen — entrances: who enters, from where, how
5. Transitions — use /cut to: and /fade to: between actions
6. Ambient Sound — background atmosphere (wind, rain, crowd hum)
7. SFX — specific sound effects (door slam, glass break, footsteps)

Self-regulation heuristics:
- Lead with the camera move and the primary actor's action in one sentence.
- Secondary cast get one clause each; merge their motion with their entrance if simultaneous.
- Ambient + SFX share one line unless they contrast sharply.
- /cut to: and /fade to: each cost ~20 chars; use them only when the transition carries narrative weight.

Rules:
- This is Phase 6 only. Do not rewrite the graph, manifest, or frame outputs.
- Use the provided frame images as visual truth for composition, identity, pose, wardrobe, props, lighting, and location.
- Use cast reference images to keep faces consistent.
- Preserve the story intent from the FramePromptNode context.
- Do NOT write dialogue lines, speaker lines, subtitles, captions, or lip-sync text. Those are supplied separately as Part A.
- Output ONLY the final unstructured video_bundle_prompt text. No JSON, markdown, field names, or analysis.
"""

REP_VIDEO_BUNDLE_CACHE_KEY = build_prompt_cache_key(
    "rep-video-bundle-prompt-refiner",
    REP_VIDEO_BUNDLE_SYSTEM_PROMPT,
)


REP_VIDEO_PUSH_SYSTEM_PROMPT = """\
You are the Phase 6 REP video-push continuity judge for a cinematic generation
pipeline. You receive adjacent rendered frame images plus parsed frame facts.

Run a multi-agent REP internally:
- Visual continuity agent: same location, lighting family, subject identity,
  wardrobe, prop state, and screen geography.
- Motion continuity agent: whether the action can be one continuous video take
  with /pan, /cut, /fade, camera move, or actor motion language.
- Dialogue exception agent: dialogue boundaries are hard exceptions. Frames
  sharing the same continuous dialogue can be one push; different dialogue
  sets or dialogue-to-non-dialogue boundaries should not be merged.
- Sensitivity aggregator: mark same_video_push only when that decision remains
  stable if one visual cue is ambiguous.

Return JSON only. No markdown, commentary, or prose outside JSON.
Schema:
{
  "decisions": [
    {
      "left_frame_id": "f_001",
      "right_frame_id": "f_002",
      "same_video_push": true,
      "confidence": 0.0,
      "reason": "short reason"
    }
  ]
}
"""

REP_VIDEO_PUSH_CACHE_KEY = build_prompt_cache_key(
    "rep-video-push-continuity-judge",
    REP_VIDEO_PUSH_SYSTEM_PROMPT,
)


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
    current_image_path: Path,
    previous_image_path: Path | None = None,
    next_image_path: Path | None = None,
    context_text: str,
    api_key: str = "",
) -> str:
    """Send neighboring visual anchors + manifest context to the REP video agent."""
    key = api_key or XAI_API_KEY
    if not key:
        raise RuntimeError("XAI_API_KEY not set — required for REP video prompt generation")

    content: list[dict[str, Any]] = []
    image_order: list[str] = []
    for label, image_path in (
        ("previous frame image", previous_image_path),
        ("current frame image", current_image_path),
        ("next frame image", next_image_path),
    ):
        if image_path and image_path.exists():
            image_order.append(label)
            content.append({"type": "image_url", "image_url": {"url": _image_to_data_url(image_path)}})
    content.append({
        "type": "text",
        "text": (
            "Images are provided in this order: "
            + (", ".join(image_order) if image_order else "current frame image only")
            + ". The current frame image is the primary visual truth.\n\n"
            + context_text
        ),
    })

    client = XAIClient(api_key=key)
    return await client.generate_text(
        messages=[
            {"role": "system", "content": REP_VIDEO_SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ],
        model=GROK_VISION_MODEL,
        task_hint="rep_video_prompt_generation",
        temperature=0.35,
        max_tokens=MAX_REP_VIDEO_PROMPT_TOKENS,
        cache_key=REP_VIDEO_CACHE_KEY,
    )


async def _call_rep_video_bundle_prompt_agent(
    *,
    bundle: dict[str, Any],
    project_dir: Path,
    api_key: str = "",
) -> str:
    """Send bundle context + frame images + cast refs + FramePromptNode context to the REP bundle agent."""
    key = api_key or XAI_API_KEY
    if not key:
        raise RuntimeError("XAI_API_KEY not set — required for REP video bundle prompt generation")

    compiled_context = bundle.get("compiled_context") or {}
    frame_media_paths = compiled_context.get("frame_media_paths") or {}

    # Frame images (up to 3, in sequence order)
    content: list[dict[str, Any]] = []
    image_labels: list[str] = []
    seen_images: set[str] = set()

    for frame_id, raw_value in list(frame_media_paths.items())[:3]:
        image_path = _resolve_project_path(project_dir, raw_value)
        if not image_path or not image_path.exists():
            continue
        key_path = str(image_path.resolve())
        if key_path in seen_images:
            continue
        seen_images.add(key_path)
        image_labels.append(f"frame:{frame_id}")
        content.append({"type": "image_url", "image_url": {"url": _image_to_data_url(image_path)}})

    # Cast reference images (up to 4)
    cast_refs = list(compiled_context.get("bundle_cast_reference_images") or [])
    if not cast_refs:
        cast_ref = str(compiled_context.get("bundle_cast_reference_image") or "").strip()
        if cast_ref:
            cast_refs = [cast_ref]

    for raw_value in cast_refs[:4]:
        image_path = _resolve_project_path(project_dir, raw_value)
        if not image_path or not image_path.exists():
            continue
        key_path = str(image_path.resolve())
        if key_path in seen_images:
            continue
        seen_images.add(key_path)
        image_labels.append(f"cast_ref:{raw_value}")
        content.append({"type": "image_url", "image_url": {"url": _image_to_data_url(image_path)}})

    # FramePromptNode context
    frame_prompt_nodes = compiled_context.get("frame_prompt_nodes") or {}
    context_parts: list[str] = []
    if frame_prompt_nodes:
        context_parts.append("FramePromptNode context:")
        for frame_id, fp_node in list(frame_prompt_nodes.items())[:3]:
            context_parts.append(f"Frame {frame_id}:")
            context_parts.append(json.dumps(fp_node, ensure_ascii=False, separators=(",", ":")))

    # Lightweight bundle metadata
    bundle_context = {
        "bundle_id": bundle.get("bundle_id"),
        "bundle_type": bundle.get("bundle_type"),
        "frame_ids": bundle.get("frame_ids"),
        "dialogue_ids": bundle.get("dialogue_ids"),
    }
    context_parts.append("Bundle metadata:")
    context_parts.append(json.dumps(bundle_context, ensure_ascii=False, separators=(",", ":")))

    content.append({
        "type": "text",
        "text": (
            "Images are provided in this order: "
            + (", ".join(image_labels) if image_labels else "none")
            + "\n\n"
            + "\n".join(context_parts)
            + "\n\nReturn only the final video_bundle_prompt."
        ),
    })

    client = XAIClient(api_key=key)
    return await client.generate_text(
        messages=[
            {"role": "system", "content": REP_VIDEO_BUNDLE_SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ],
        model=GROK_VISION_MODEL,
        task_hint="rep_video_bundle_prompt_generation",
        temperature=0.35,
        max_tokens=MAX_REP_VIDEO_BUNDLE_PROMPT_TOKENS,
        cache_key=REP_VIDEO_BUNDLE_CACHE_KEY,
    )


def _extract_json_payload(text: str) -> dict[str, Any]:
    payload = (text or "").strip()
    if not payload:
        return {}
    try:
        parsed = json.loads(payload)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        pass
    start = payload.find("{")
    end = payload.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        parsed = json.loads(payload[start:end + 1])
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _dialogue_ids_for_context(frame_context: dict[str, Any]) -> set[str]:
    return {
        str(value).strip()
        for value in frame_context.get("dialogue_ids") or []
        if str(value).strip()
    }


def _valid_video_push_decisions(
    raw: dict[str, Any],
    frame_contexts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    valid_pairs = {
        (
            str(frame_contexts[index].get("frame_id") or ""),
            str(frame_contexts[index + 1].get("frame_id") or ""),
        )
        for index in range(len(frame_contexts) - 1)
    }
    dialogue_by_frame = {
        str(context.get("frame_id") or ""): _dialogue_ids_for_context(context)
        for context in frame_contexts
    }
    decisions: list[dict[str, Any]] = []
    for item in raw.get("decisions") or []:
        if not isinstance(item, dict):
            continue
        left = str(item.get("left_frame_id") or "").strip()
        right = str(item.get("right_frame_id") or "").strip()
        if (left, right) not in valid_pairs:
            continue
        same = bool(item.get("same_video_push"))
        left_dialogue = dialogue_by_frame.get(left, set())
        right_dialogue = dialogue_by_frame.get(right, set())
        if same and (left_dialogue or right_dialogue) and left_dialogue != right_dialogue:
            same = False
        try:
            confidence = float(item.get("confidence") or 0.0)
        except (TypeError, ValueError):
            confidence = 0.0
        decisions.append({
            "left_frame_id": left,
            "right_frame_id": right,
            "same_video_push": same,
            "confidence": max(0.0, min(1.0, confidence)),
            "reason": _clip_text(str(item.get("reason") or "").strip(), 280),
        })
    return decisions


async def _call_rep_video_push_judge(
    *,
    frame_contexts: list[dict[str, Any]],
    project_dir: Path,
    api_key: str = "",
) -> list[dict[str, Any]]:
    key = api_key or XAI_API_KEY
    if not key:
        raise RuntimeError("XAI_API_KEY not set — required for REP video-push judging")

    content: list[dict[str, Any]] = []
    image_labels: list[str] = []
    for context in frame_contexts:
        image_path = _resolve_project_path(project_dir, context.get("image_path"))
        if not image_path or not image_path.exists():
            continue
        image_labels.append(str(context.get("frame_id") or "unknown"))
        content.append({"type": "image_url", "image_url": {"url": _image_to_data_url(image_path)}})

    adjacency = [
        {
            "left_frame_id": str(frame_contexts[index].get("frame_id") or ""),
            "right_frame_id": str(frame_contexts[index + 1].get("frame_id") or ""),
        }
        for index in range(len(frame_contexts) - 1)
    ]
    facts = {
        "frames": frame_contexts,
        "adjacent_pairs_to_judge": adjacency,
        "dialogue_exception_rule": (
            "Do not mark same_video_push across different dialogue id sets or "
            "dialogue-to-non-dialogue boundaries. Continuous shared dialogue "
            "can be the same push."
        ),
    }
    content.append({
        "type": "text",
        "text": (
            "Images are in this frame-id order: "
            + (", ".join(image_labels) if image_labels else "none")
            + "\n\nFrame facts and pairs:\n"
            + json.dumps(facts, ensure_ascii=False, separators=(",", ":"))
            + "\n\nReturn the JSON decisions only."
        ),
    })

    client = XAIClient(api_key=key)
    text = await client.generate_text(
        messages=[
            {"role": "system", "content": REP_VIDEO_PUSH_SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ],
        model=GROK_VISION_MODEL,
        task_hint="rep_video_push_continuity_judge",
        temperature=0.2,
        max_tokens=900,
        cache_key=REP_VIDEO_PUSH_CACHE_KEY,
    )
    return _valid_video_push_decisions(_extract_json_payload(text), frame_contexts)


async def judge_rep_video_push_boundaries(
    frame_contexts: list[dict[str, Any]],
    project_dir: Path,
    *,
    api_key: str = "",
    max_frames_per_call: int | None = None,
) -> dict[str, Any]:
    """Judge adjacent visual continuity boundaries using rendered images.

    The returned decisions are advisory. The planner still validates adjacency
    and enforces dialogue exceptions before using them.
    """
    if len(frame_contexts) < 2:
        return {"status": "skipped:not_enough_frames", "decisions": []}
    if not (api_key or XAI_API_KEY):
        return {"status": "skipped:no_api_key", "decisions": []}

    max_frames = max(2, min(8, max_frames_per_call or _env_int("MORPHEUSWIRE_REP_VIDEO_PUSH_MAX_FRAMES", 6)))
    all_decisions: list[dict[str, Any]] = []
    started = time.monotonic()
    try:
        index = 0
        while index < len(frame_contexts) - 1:
            chunk = frame_contexts[index:index + max_frames]
            if len(chunk) < 2:
                break
            all_decisions.extend(await _call_rep_video_push_judge(
                frame_contexts=chunk,
                project_dir=project_dir,
                api_key=api_key,
            ))
            index += max_frames - 1
    except Exception as exc:
        return {
            "status": f"failed:{type(exc).__name__}",
            "decisions": all_decisions,
            "error": str(exc),
            "model": GROK_VISION_MODEL,
        }

    deduped: dict[tuple[str, str], dict[str, Any]] = {}
    for decision in all_decisions:
        key = (decision["left_frame_id"], decision["right_frame_id"])
        existing = deduped.get(key)
        if existing is None or float(decision.get("confidence") or 0) >= float(existing.get("confidence") or 0):
            deduped[key] = decision
    return {
        "status": "complete",
        "model": GROK_VISION_MODEL,
        "elapsed_s": round(time.monotonic() - started, 1),
        "decisions": list(deduped.values()),
    }


async def refine_rep_video_bundle_prompt(
    bundle: dict[str, Any],
    project_dir: Path,
    *,
    api_key: str = "",
) -> dict[str, Any]:
    """Generate a phase-6-only REP prompt for a video bundle."""
    updated = dict(bundle)
    bundle_id = str(updated.get("bundle_id") or "unknown")
    existing = str(updated.get("video_bundle_prompt") or "").strip()
    if existing and str(updated.get("video_bundle_prompt_status") or "").strip():
        return updated
    if not (api_key or XAI_API_KEY):
        updated["video_bundle_prompt_status"] = "skipped:no_api_key"
        return updated

    compiled_context = updated.get("compiled_context") or {}
    media_values = list((compiled_context.get("frame_media_paths") or {}).values())
    if compiled_context.get("bundle_cast_reference_image"):
        media_values.append(compiled_context.get("bundle_cast_reference_image"))
    has_image = any(
        path is not None and path.exists()
        for path in (_resolve_project_path(project_dir, value) for value in media_values)
    )
    if not has_image:
        updated["video_bundle_prompt_status"] = "skipped:no_images"
        return updated

    _log(bundle_id, f"Generating REP video bundle prompt via {GROK_VISION_MODEL}")
    started = time.monotonic()
    try:
        prompt = await _call_rep_video_bundle_prompt_agent(
            bundle=updated,
            project_dir=project_dir,
            api_key=api_key,
        )
    except Exception as exc:
        updated["video_bundle_prompt_status"] = f"failed:{type(exc).__name__}"
        _log(bundle_id, f"REP video bundle prompt failed: {exc}")
        return updated

    text = (prompt or "").strip()
    if len(text) < 60:
        updated["video_bundle_prompt_status"] = "skipped:bundle_prompt_too_short"
        return updated

    updated["video_bundle_prompt"] = text
    updated["video_bundle_prompt_status"] = "complete"
    updated["video_bundle_prompt_model"] = GROK_VISION_MODEL
    updated["video_bundle_prompt_elapsed_s"] = round(time.monotonic() - started, 1)
    _log(bundle_id, f"REP video bundle prompt: {len(text)} chars")
    return updated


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
    previous_image_path: str | Path | None = None,
    next_image_path: str | Path | None = None,
    api_key: str = "",
) -> dict[str, Any]:
    """Generate a phase-6-only plain-text REP video prompt for one frame.

    This pass writes only `rep_video_prompt` and related phase-6 metadata.
    It intentionally leaves `prompt`, manifest/graph fields, and stage 1-3
    outputs untouched.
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

    previous_path = _resolve_project_path(project_dir, previous_image_path)
    next_path = _resolve_project_path(project_dir, next_image_path)
    if not manifest_context:
        manifest_context = _load_manifest_context(project_dir)

    context_text = _rep_video_context_text(video_prompt, manifest_context)
    _log(
        frame_id,
        "Generating REP video prompt via "
        f"{GROK_VISION_MODEL} ({len(context_text)} context chars)",
    )

    t0 = time.monotonic()
    try:
        rep_prompt = await _call_rep_video_prompt_agent(
            current_image_path=image_path,
            previous_image_path=previous_path if previous_path and previous_path.exists() else None,
            next_image_path=next_path if next_path and next_path.exists() else None,
            context_text=context_text,
            api_key=api_key,
        )
    except Exception as e:
        _log(frame_id, f"REP video prompt failed: {e}")
        video_prompt["refined_by"] = f"failed:{type(e).__name__}"
        video_prompt["rep_video_prompt_status"] = f"failed:{type(e).__name__}"
        return video_prompt

    elapsed = round(time.monotonic() - t0, 1)
    rep_text = (rep_prompt or "").strip()
    if len(rep_text) < 80:
        _log(frame_id, f"REP video prompt returned only {len(rep_text)} chars — keeping graph prompt")
        video_prompt["refined_by"] = "skipped:rep_prompt_too_short"
        video_prompt["rep_video_prompt_status"] = "skipped:rep_prompt_too_short"
        return video_prompt

    # Hard cap at 1000 characters including spaces to stay well under R2V's
    # 4096-character prompt limit after dialogue prefix is prepended.
    if len(rep_text) > 1000:
        rep_text = rep_text[:1000].rstrip()
    video_prompt["rep_video_prompt"] = rep_text
    video_prompt["rep_video_prompt_model"] = GROK_VISION_MODEL
    video_prompt["rep_video_prompt_elapsed_s"] = elapsed
    video_prompt["rep_video_prompt_status"] = "complete"
    video_prompt["refined_by"] = "rep-video"
    _log(frame_id, f"REP video prompt: {len(rep_text)} chars ({elapsed}s)")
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
    """Refine all video prompt JSONs under project_dir/video/prompts/.

    Reads each *_video.json, calls Grok vision, writes the refined version
    back. The original graph prompt is preserved in 'original_graph_prompt'.

    Args:
        project_dir: Project root directory
        api_key: Optional XAI API key override
        concurrency: Max parallel Grok vision calls (rate-limit friendly)

    Returns:
        Summary dict with counts
    """
    prompt_dir = project_dir / "video" / "prompts"
    if not prompt_dir.exists():
        return {"refined": 0, "skipped": 0, "failed": 0, "error": "no video/prompts dir"}

    json_files = sorted(prompt_dir.glob("*_video.json"))
    if not json_files:
        return {"refined": 0, "skipped": 0, "failed": 0}

    sem = asyncio.Semaphore(concurrency)
    results = {"refined": 0, "skipped": 0, "failed": 0}

    async def _process_one(json_path: Path):
        async with sem:
            data = json.loads(json_path.read_text(encoding="utf-8"))

            # Skip already-refined prompts
            if data.get("refined_by") == "grok-vision":
                results["skipped"] += 1
                return

            refined = await refine_video_prompt(
                data, project_dir, api_key=api_key
            )

            if refined.get("refined_by") == "grok-vision":
                results["refined"] += 1
            elif "failed" in refined.get("refined_by", ""):
                results["failed"] += 1
            else:
                results["skipped"] += 1

            json_path.write_text(
                json.dumps(refined, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    await asyncio.gather(*[_process_one(f) for f in json_files])

    _log("Batch", f"Done: {results['refined']} refined, "
         f"{results['skipped']} skipped, {results['failed']} failed")
    return results
