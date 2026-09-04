"""Look at a rendered picture and say what is wrong with it (WP-11 O2).

The assistant could read every field of a frame and never see the pixels.
This sends the frame **and the plates it was rendered from** to the vision
seat (the same Grok model the WP-10 directors use) and returns structured
findings: who is actually in the shot, whether each figure matches its
plate, what is off, and an edit prompt that would fix it. Read-only: it
spends LLM usage, never media.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from pathlib import Path
from typing import Any

from pipeline.media.references import frame_reference_paths
from pipeline.storyatom.graph_handle import open_story_atom_graph

LOGGER = logging.getLogger("morpheuswire.vision_review")

#: The vision seat. WP-10 pins the director seat to grok-4.3; reviews use the same.
VISION_MODEL = "grok-4.3"

REVIEW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["ok", "needs_edit", "needs_redraw"]},
        "summary": {"type": "string"},
        "entities_seen": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "entity_id": {"type": "string"},
                    "present": {"type": "boolean"},
                    "matches_reference": {"type": "boolean"},
                    "where": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": ["entity_id", "present", "matches_reference", "where", "note"],
                "additionalProperties": False,
            },
        },
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": [
                            "identity_mismatch",
                            "duplicate_identity",
                            "missing_entity",
                            "extra_entity",
                            "wardrobe",
                            "staging",
                            "text_artifact",
                            "quality",
                            "other",
                        ],
                    },
                    "description": {"type": "string"},
                },
                "required": ["kind", "description"],
                "additionalProperties": False,
            },
        },
        "suggested_edit_prompt": {"type": "string"},
        "confidence": {"type": "number"},
    },
    "required": ["verdict", "summary", "entities_seen", "issues", "suggested_edit_prompt", "confidence"],
    "additionalProperties": False,
}

_SYSTEM_PROMPT = (
    "You are the picture reviewer for a film production tool. Image 1 is a rendered frame. "
    "The images after it are the reference plates the frame was supposed to be drawn from, "
    "each labelled by the character or prop it depicts. Judge only what is visible. Name every "
    "figure in the frame by the entity id whose plate it matches; when two figures share one "
    "plate's face, report duplicate_identity. Do not invent people who are not there. The "
    "suggested_edit_prompt must be an instruction for an image-edit model that changes only "
    "what is wrong and keeps everything else."
)


def _run_sync(coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    box: dict[str, Any] = {}

    def _runner() -> None:
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as exc:  # noqa: BLE001 - re-raised on the caller thread
            box["error"] = exc

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _name(sa: Any, cid: str) -> str:
    node = sa.node(cid) or {}
    return _text(node.get("name") or node.get("title")) or cid


def _prop_ids(references: dict[str, Any]) -> list[str]:
    """Prop ids from the reference set; production graphs list dict rows here too."""
    out: list[str] = []
    for item in references.get("props") or []:
        if isinstance(item, dict):
            cid = _text(item.get("prop_id") or item.get("cid") or item.get("entity_id"))
        else:
            cid = _text(item)
        if cid and cid.startswith("prop_") and cid not in out:
            out.append(cid)
    return out


def _plate_labels(sa: Any, references: dict[str, Any], plates: list[Path]) -> list[dict[str, str]]:
    """Which entity each plate stands for, in the order the plates are sent."""
    labels: list[dict[str, str]] = []
    owners: list[str] = []
    for entry in references.get("cast") or []:
        if isinstance(entry, dict) and _text(entry.get("cast_id")):
            owners.append(_text(entry.get("cast_id")))
    owners.extend(_prop_ids(references))
    location = _text(references.get("location"))
    for plate in plates:
        stem = plate.stem
        owner = next((cid for cid in owners if cid and cid in stem), "")
        if not owner and location and (location in stem or "/locations/" in plate.as_posix()):
            owner = location
        labels.append({"path": plate.as_posix(), "entity_id": owner, "name": _name(sa, owner) if owner else plate.stem})
    return labels


def build_review_prompt(
    *,
    frame_id: str,
    plate_labels: list[dict[str, str]],
    expected: list[dict[str, str]],
    blocking: str,
    question: str,
) -> str:
    lines = [f"Image 1 is frame {frame_id}."]
    for index, label in enumerate(plate_labels, start=2):
        who = label.get("name") or label.get("entity_id") or "reference"
        lines.append(f"Image {index} is the reference plate for {who} ({label.get('entity_id') or 'unlabelled'}).")
    if expected:
        lines.append(
            "The frame was meant to show: "
            + "; ".join(f"{row['name']} ({row['entity_id']})" for row in expected)
            + "."
        )
    if blocking:
        lines.append("The blocking the frame was drawn from:")
        lines.append(blocking[:1500])
    lines.append(
        question.strip()
        or "Review the frame: who is actually in it, does each figure match its plate, what is wrong, "
        "and what single edit instruction would fix it?"
    )
    return "\n".join(lines)


def review_picture(
    project_dir: Path | str,
    frame_id: str,
    *,
    question: str = "",
    client: Any = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Structured findings for one rendered frame, or why it could not be reviewed."""
    root = Path(project_dir)
    target = _text(frame_id)
    sa = open_story_atom_graph(root)
    if not sa.ready:
        return {"available": False, "frame_id": target, "reason": "no Story Atom graph"}
    picture = next((item for item in sa.pictures() if item.cid == target), None)
    if picture is None:
        return {"available": False, "frame_id": target, "reason": "not a frame or panel"}
    frame_rel = _text(sa.image_artifact(picture.cid))
    if not frame_rel:
        return {"available": False, "frame_id": target, "reason": "frame has no rendered image yet"}
    try:
        from pipeline.agent.operations.media_tools.revisions import ensure_media_head_local_sync

        local = ensure_media_head_local_sync(root, frame_rel)
    except Exception as exc:  # noqa: BLE001 - name the miss, never guess at pixels
        return {"available": False, "frame_id": target, "reason": f"frame image unavailable: {exc}"}

    references = sa.frame_reference_ids(picture)
    plates = [path for path in frame_reference_paths(root, references) if Path(path).is_file()]
    labels = _plate_labels(sa, references, [Path(p) for p in plates])
    expected: list[dict[str, str]] = []
    for entry in references.get("cast") or []:
        cid = _text(entry.get("cast_id")) if isinstance(entry, dict) else ""
        if cid:
            expected.append({"entity_id": cid, "name": _name(sa, cid)})
    for cid in _prop_ids(references):
        expected.append({"entity_id": cid, "name": _name(sa, cid)})
    blocking = _text(picture.image_prompt)
    prompt = build_review_prompt(
        frame_id=target,
        plate_labels=labels,
        expected=expected,
        blocking=blocking,
        question=question,
    )

    if client is None:
        key = _text(api_key) or _text(os.environ.get("XAI_API_KEY"))
        if not key:
            return {
                "available": False,
                "frame_id": target,
                "image": frame_rel,
                "reason": "vision review needs XAI_API_KEY on this runtime",
                "prompt": prompt,
            }
        from pipeline.llm.xai_client import XAIClient

        client = XAIClient(api_key=key)

    result = _run_sync(
        client.generate_json_with_images(
            image_paths=[local, *plates],
            schema=REVIEW_SCHEMA,
            prompt=prompt,
            system_prompt=_SYSTEM_PROMPT,
            model=VISION_MODEL,
            task_hint="frame_review",
            schema_name="morpheuswire_frame_review",
        )
    )
    payload = dict(result) if isinstance(result, dict) else {"raw": result}
    payload.update(
        {
            "available": True,
            "frame_id": target,
            "image": frame_rel,
            "plates": labels,
            "expected_entities": expected,
            "model": VISION_MODEL,
        }
    )
    LOGGER.info(
        "vision_review frame=%s verdict=%s issues=%d",
        target,
        payload.get("verdict"),
        len(payload.get("issues") or []),
    )
    return payload


__all__ = ["REVIEW_SCHEMA", "VISION_MODEL", "build_review_prompt", "review_picture"]
