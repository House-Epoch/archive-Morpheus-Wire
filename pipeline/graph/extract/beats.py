"""Beat proposals inside a scene (deterministic).

A beat is a story atom: location/time shift (already scene), dialogue turn cluster,
or paragraph action unit. Under freeform, one paragraph ≈ one beat candidate.
"""

from __future__ import annotations

import re
from typing import Any

from pipeline.graph.extract.dialogue import extract_dialogue


def extract_beats_for_scene(scene: dict[str, Any]) -> list[dict[str, Any]]:
    """Propose ordered beats for one scene dict from :mod:`scene_parser`."""
    body = str(scene.get("source_span") or "").strip()
    scene_id = str(scene.get("scene_id") or "")
    if not body:
        return []

    dialogue = extract_dialogue(body, scene_id=scene_id)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", body) if p.strip()]
    # Drop the slug line-only first paragraph when screenplay
    if paragraphs and re.match(
        r"^(?:\d+\s+)?(?:INT\.|EXT\.|INT/EXT\.|I/E\.)\b",
        paragraphs[0],
        re.I,
    ):
        if len(paragraphs[0].splitlines()) <= 2 and len(paragraphs) > 1:
            paragraphs = paragraphs[1:]

    beats: list[dict[str, Any]] = []

    if scene.get("source_format") == "screenplay" and dialogue:
        # Group consecutive dialogue + surrounding action into beats
        # Strategy: each dialogue turn is a beat; action paragraphs without
        # dialogue become action beats.
        used_offsets: set[int] = set()
        for di, dlg in enumerate(dialogue):
            speaker = dlg.get("speaker") or "Unknown"
            line = dlg.get("line") or ""
            beats.append(
                {
                    "beat_index": len(beats) + 1,
                    "beat_id": f"{scene_id}_b{len(beats) + 1:02d}" if scene_id else f"b{len(beats) + 1:02d}",
                    "scene_id": scene_id,
                    "kind_hint": "dialogue",
                    "line": f"{speaker}: {line}" if speaker else line,
                    "has_dialogue": True,
                    "dialogue_gist": line[:200],
                    "speakers": [speaker] if speaker else [],
                    "source_span": line,
                }
            )
            used_offsets.add(int(dlg.get("offset") or -1))
        # Action paragraphs that are not pure dialogue blocks
        for para in paragraphs:
            if CHAR_CUE_START.match(para.splitlines()[0].strip() if para else ""):
                continue
            if any(d.get("line") and d["line"][:40] in para for d in dialogue):
                continue
            if len(para) < 20:
                continue
            # Skip pure slug
            if re.match(r"^(?:\d+\s+)?(?:INT\.|EXT\.)\b", para, re.I) and len(para) < 80:
                continue
            beats.append(
                {
                    "beat_index": len(beats) + 1,
                    "beat_id": f"{scene_id}_b{len(beats) + 1:02d}" if scene_id else f"b{len(beats) + 1:02d}",
                    "scene_id": scene_id,
                    "kind_hint": "action",
                    "line": re.sub(r"\s+", " ", para)[:200],
                    "has_dialogue": False,
                    "dialogue_gist": "",
                    "speakers": [],
                    "source_span": para[:400],
                }
            )
    else:
        # Prose / freeform: one beat per paragraph (or dialogue-rich split)
        for para in paragraphs or [body]:
            para_dlg = extract_dialogue(para, scene_id=scene_id)
            has_dlg = bool(para_dlg)
            speakers = [d["speaker"] for d in para_dlg if d.get("speaker")]
            gist = para_dlg[0]["line"] if para_dlg else ""
            line = re.sub(r"\s+", " ", para)[:200]
            beats.append(
                {
                    "beat_index": len(beats) + 1,
                    "beat_id": f"{scene_id}_b{len(beats) + 1:02d}" if scene_id else f"b{len(beats) + 1:02d}",
                    "scene_id": scene_id,
                    "kind_hint": "dialogue" if has_dlg else "action",
                    "line": line,
                    "has_dialogue": has_dlg,
                    "dialogue_gist": gist[:200],
                    "speakers": speakers,
                    "source_span": para[:400],
                }
            )

    if not beats:
        beats.append(
            {
                "beat_index": 1,
                "beat_id": f"{scene_id}_b01" if scene_id else "b01",
                "scene_id": scene_id,
                "kind_hint": "action",
                "line": re.sub(r"\s+", " ", body)[:200],
                "has_dialogue": bool(dialogue),
                "dialogue_gist": dialogue[0]["line"] if dialogue else "",
                "speakers": [d["speaker"] for d in dialogue if d.get("speaker")],
                "source_span": body[:400],
            }
        )

    # Re-index stably
    for i, beat in enumerate(beats, start=1):
        beat["beat_index"] = i
        beat["beat_id"] = f"{scene_id}_b{i:02d}" if scene_id else f"b{i:02d}"
    return beats


CHAR_CUE_START = re.compile(
    r"^([A-Z][A-Z0-9\s'\-\.]{0,40}[A-Z0-9.])(?:\s*\([^)]+\))?\s*$"
)
