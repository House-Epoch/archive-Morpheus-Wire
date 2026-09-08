"""Render-time frame direction over Story Atom-authored shots.

Story Atom remains the sole authority for authored truth.  This module reads
its current picture package plus already-rendered Morpheus media and returns a
render-only overlay: visual continuity guidance and optional prior-frame
references.  It never mutates Story Atom, never changes readiness, and never
causes a second render.
"""

from __future__ import annotations

import json
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from media.paths import frame_image_path
from pipeline.llm.task_routes import specialist_model
from pipeline.llm.xai_client import XAIClient
from pipeline.storyatom.graph_handle import PictureUnit, open_story_atom_graph

LOGGER = logging.getLogger(__name__)

FRAME_DIRECTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "render_guidance": {"type": "string"},
        "reference_frame_ids": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 4,
        },
        "changes": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 8,
        },
        "reason": {"type": "string"},
    },
    "required": ["render_guidance", "reference_frame_ids", "changes", "reason"],
}

_SYSTEM_PROMPT = """You are Morpheus Frame Director, a render-time visual director.
Story Atom is the sole authority for story facts and the authored shot. You may
NOT change the event, characters, identities, location, props, wardrobe/state,
shot intent, camera intent, dialogue, chronology, or action authored for the
current frame. You do not write Story Atom and you do not critique or request a
rerender.

Your job is to look at the media that actually exists and sharpen how the NEXT
image should be rendered: continuity of pose and screen direction, established
lighting, spatial relationships, visual progression, framing precision, and
what should visibly change from the previous shot. Return concise render
GUIDANCE that supplements the complete authored prompt, not a replacement
story. Do not restate character appearance already carried by identity plates.

You may select 0-4 PRIOR FRAME ids from the supplied prior-frame legend when a
specific rendered frame would materially help continuity. Never invent an id.
Required Story Atom identity/location/prop plates are mandatory and are not for
you to remove. A prior frame is a continuity reference, not an instruction to
copy its composition unless the authored shot itself calls for continuation.
"""


@dataclass(frozen=True)
class FrameDirection:
    authored_prompt: str
    submitted_prompt: str
    reference_frame_ids: tuple[str, ...] = ()
    reference_paths: tuple[Path, ...] = ()
    changes: tuple[str, ...] = ()
    status: str = "skipped"
    reason: str = ""
    callsheets: tuple[Path, ...] = ()

    @property
    def applied(self) -> bool:
        return self.status == "applied"

    @classmethod
    def unchanged(cls, prompt: str, reason: str) -> "FrameDirection":
        return cls(
            authored_prompt=prompt,
            submitted_prompt=prompt,
            status="skipped",
            reason=reason,
        )


def _frame_path(root: Path, sa: Any, picture: PictureUnit) -> Path | None:
    rel = str(sa.image_artifact(picture.cid) or "").strip()
    candidates = []
    if rel:
        candidates.append(root / rel)
    candidates.append(root / frame_image_path(picture.cid))
    for candidate in candidates:
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        except OSError:
            continue
    return None


def _font() -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", 20)
    except Exception:
        return ImageFont.load_default()


def _build_callsheets(
    root: Path,
    current_frame_id: str,
    prior: list[tuple[PictureUnit, Path]],
) -> tuple[Path, ...]:
    """Build LLM-only contact sheets. They are never provider references."""
    if not prior:
        return ()
    out_dir = root / "reports" / "frame_director" / "context"
    out_dir.mkdir(parents=True, exist_ok=True)
    sheets: list[Path] = []
    cell_w, cell_h, label_h = 320, 180, 28
    per_sheet, columns = 24, 4
    for page_index in range(0, len(prior), per_sheet):
        chunk = prior[page_index : page_index + per_sheet]
        rows = (len(chunk) + columns - 1) // columns
        canvas = Image.new("RGB", (columns * cell_w, rows * (cell_h + label_h)), "black")
        draw = ImageDraw.Draw(canvas)
        font = _font()
        for idx, (picture, path) in enumerate(chunk):
            col, row = idx % columns, idx // columns
            x, y = col * cell_w, row * (cell_h + label_h)
            try:
                with Image.open(path) as source:
                    tile = ImageOps.fit(source.convert("RGB"), (cell_w, cell_h))
            except Exception:
                continue
            canvas.paste(tile, (x, y))
            label = picture.cid[:44]
            draw.rectangle((x, y + cell_h, x + cell_w, y + cell_h + label_h), fill="black")
            draw.text((x + 6, y + cell_h + 4), label, fill="white", font=font)
        path = out_dir / f"{current_frame_id}_prior_{page_index // per_sheet + 1:02d}.jpg"
        canvas.save(path, format="JPEG", quality=88, optimize=True)
        sheets.append(path)
    return tuple(sheets)


def _picture_summary(picture: PictureUnit, bindings: dict[str, Any]) -> str:
    fields = dict(picture.fields or {})
    # Keep the director context bounded while preserving authored structure.
    serialized = json.dumps(fields, ensure_ascii=False, default=str)
    if len(serialized) > 7000:
        serialized = serialized[:7000] + "…"
    return "\n".join(
        [
            f"frame_id: {picture.cid}",
            f"scene_id: {picture.scene_id}",
            f"beat_id: {picture.beat_id}",
            f"event_id: {picture.evt_id}",
            f"dialogue_ids: {list(picture.dialogue_ids)}",
            "required Story Atom bindings: " + json.dumps(bindings, ensure_ascii=False, default=str),
            "authored picture fields: " + serialized,
        ]
    )


def _write_audit(root: Path, frame_id: str, payload: dict[str, Any]) -> None:
    try:
        out = root / "reports" / "frame_director" / f"{frame_id}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    except Exception:  # noqa: BLE001 - observability never blocks a render
        LOGGER.debug("frame_director_audit_write_failed frame=%s", frame_id, exc_info=True)


def _materialize_prior_refs(
    root: Path,
    current_frame_id: str,
    selected: list[tuple[str, Path]],
) -> tuple[Path, ...]:
    """Copy director picks outside frames/ so the global speculative-prior gate
    cannot drop them. These are explicit per-call selections, not the legacy
    automatic previous-frame ladder.
    """
    if not selected:
        return ()
    out_dir = root / "reports" / "frame_director" / "selected" / current_frame_id
    out_dir.mkdir(parents=True, exist_ok=True)
    materialized: list[Path] = []
    for index, (frame_id, source) in enumerate(selected, start=1):
        suffix = source.suffix.lower() if source.suffix else ".png"
        target = out_dir / f"prior_{index:02d}_{frame_id}{suffix}"
        shutil.copy2(source, target)
        materialized.append(target)
    return tuple(materialized)


async def direct_frame(
    root: Path | str,
    *,
    frame_id: str,
    authored_prompt: str,
    required_reference_images: list[Path],
    xai_key: str = "",
    client: Any | None = None,
) -> FrameDirection:
    """Direct one frame from Story Atom truth + media rendered before it.

    Failure is deliberately fail-open: any unavailable context/model/schema
    leaves the authored prompt and required references untouched.
    """
    project = Path(root)
    if not frame_id or not authored_prompt.strip():
        return FrameDirection.unchanged(authored_prompt, "missing_frame_or_prompt")

    try:
        sa = open_story_atom_graph(project)
        frames = sa.frames()
        target_index = next((i for i, p in enumerate(frames) if p.cid == frame_id), None)
        if target_index is None:
            return FrameDirection.unchanged(authored_prompt, "frame_not_in_story_atom")
        target = frames[target_index]
        prior: list[tuple[PictureUnit, Path]] = []
        for picture in frames[:target_index]:
            path = _frame_path(project, sa, picture)
            if path is not None:
                prior.append((picture, path))
        bindings = sa.frame_reference_ids(target)
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("frame_director_context_failed frame=%s error=%s", frame_id, exc)
        return FrameDirection.unchanged(authored_prompt, f"context_failed:{type(exc).__name__}")

    required_refs = [p for p in required_reference_images if p.is_file()]
    callsheets = _build_callsheets(project, frame_id, prior)
    last_frame = prior[-1][1] if prior else None

    # Vision is the point of the director. If absolutely no visual context is
    # available, do not replace it with another text-only authoring agent.
    image_paths: list[Path] = []
    if last_frame is not None:
        image_paths.append(last_frame)
    image_paths.extend(callsheets)
    image_paths.extend(required_refs[:8])
    # Stable de-duplication.
    seen: set[Path] = set()
    image_paths = [p for p in image_paths if not (p.resolve() in seen or seen.add(p.resolve()))]
    if not image_paths:
        result = FrameDirection.unchanged(authored_prompt, "no_visual_context")
        _write_audit(project, frame_id, {"status": result.status, "reason": result.reason})
        return result

    prior_legend = [
        {
            "frame_id": picture.cid,
            "scene_id": picture.scene_id,
            "beat_id": picture.beat_id,
            "delivery_order": picture.delivery_order,
        }
        for picture, _ in prior
    ]
    attachment_lines: list[str] = []
    cursor = 1
    if last_frame is not None:
        attachment_lines.append(f"image {cursor}: immediately previous rendered frame {prior[-1][0].cid}")
        cursor += 1
    for sheet in callsheets:
        attachment_lines.append(f"image {cursor}: prior-frame callsheet {sheet.name}; ids are also in PRIOR FRAME LEGEND")
        cursor += 1
    for ref in required_refs[:8]:
        attachment_lines.append(f"image {cursor}: mandatory Story Atom-bound reference plate {ref.name}")
        cursor += 1

    user_prompt = "\n\n".join(
        [
            "AUTHORITATIVE STORY ATOM FRAME CONTEXT\n" + _picture_summary(target, bindings),
            "AUTHORED PROVIDER PROMPT (must remain authoritative)\n" + authored_prompt,
            "PRIOR FRAME LEGEND\n" + json.dumps(prior_legend, ensure_ascii=False, default=str),
            "VISION ATTACHMENTS\n" + "\n".join(attachment_lines),
            (
                "Return render guidance for THIS frame and 0-4 prior frame ids that materially help the image model. "
                "Use the visible progression; do not invent story facts or change the authored shot."
            ),
        ]
    )

    try:
        vision = client or XAIClient(api_key=xai_key or None, provider="xai")
        raw = await vision.generate_json_with_images(
            image_paths=image_paths,
            schema=FRAME_DIRECTION_SCHEMA,
            prompt=user_prompt,
            system_prompt=_SYSTEM_PROMPT,
            model=specialist_model(),
            temperature=0.0,
            max_tokens=1200,
            schema_name="frame_direction",
        )
        guidance = str(raw.get("render_guidance") or "").strip()
        requested_ids = [str(value or "").strip() for value in raw.get("reference_frame_ids") or []]
        changes = tuple(str(value or "").strip() for value in raw.get("changes") or [] if str(value or "").strip())
        reason = str(raw.get("reason") or "").strip()
    except Exception as exc:  # noqa: BLE001 - director is advisory/fail-open
        LOGGER.warning("frame_director_failed frame=%s error=%s", frame_id, exc)
        result = FrameDirection.unchanged(authored_prompt, f"director_failed:{type(exc).__name__}")
        _write_audit(project, frame_id, {"status": result.status, "reason": result.reason})
        return result

    prior_paths = {picture.cid: path for picture, path in prior}
    valid_ids: list[str] = []
    for candidate in requested_ids:
        if candidate in prior_paths and candidate not in valid_ids:
            valid_ids.append(candidate)
        if len(valid_ids) >= 4:
            break
    selected = [(candidate, prior_paths[candidate]) for candidate in valid_ids]
    materialized = _materialize_prior_refs(project, frame_id, selected)

    if not guidance:
        submitted = authored_prompt
        status = "skipped"
        final_reason = reason or "empty_render_guidance"
    else:
        submitted = (
            authored_prompt.rstrip()
            + "\n\nFRAME DIRECTOR VISUAL CONTINUITY — render-only guidance; Story Atom above remains authoritative:\n"
            + guidance
        )
        status = "applied"
        final_reason = reason

    result = FrameDirection(
        authored_prompt=authored_prompt,
        submitted_prompt=submitted,
        reference_frame_ids=tuple(valid_ids),
        reference_paths=materialized,
        changes=changes,
        status=status,
        reason=final_reason,
        callsheets=callsheets,
    )
    _write_audit(
        project,
        frame_id,
        {
            "status": result.status,
            "reason": result.reason,
            "authored_prompt": result.authored_prompt,
            "submitted_prompt": result.submitted_prompt,
            "changes": list(result.changes),
            "reference_frame_ids": list(result.reference_frame_ids),
            "required_reference_images": [str(p) for p in required_refs],
            "callsheets": [str(p) for p in result.callsheets],
            "story_atom_is_authority": True,
        },
    )
    LOGGER.info(
        "frame_director_%s frame=%s prior_refs=%s",
        result.status,
        frame_id,
        list(result.reference_frame_ids),
    )
    return result


__all__ = ["FRAME_DIRECTION_SCHEMA", "FrameDirection", "direct_frame"]
