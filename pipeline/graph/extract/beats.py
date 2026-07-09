"""Beat proposals inside a scene (deterministic).

A beat is a story atom: location/time shift (already scene), dialogue turn cluster,
or paragraph action unit. Under freeform, one paragraph ≈ one beat candidate.
"""

from __future__ import annotations

import re
from typing import Any

from pipeline.graph.extract.dialogue import extract_dialogue

# Soft location / setting transitions that should start a new beat in prose.
_LOCATION_CUE_RE = re.compile(
    r"(?:"
    r"(?:^|\n|[.!?]\s+)"
    r"(?:"
    r"(?:Stepping|Walking|Arriving|Entering|Leaving|Crossing|Reached|Reaching)\s+(?:out\s+)?(?:into|to|toward|through|the)\b|"
    r"(?:They|He|She|We)\s+(?:walked|drove|arrived|entered|left|reached|stepped)\b|"
    r"(?:[Tt]he\s+(?:market|hotel|park|hangar|shop|observatory|convention\s+center|docking\s+ramp)\b)|"
    r"(?:[Aa]\s+(?:market|hotel|park|hangar)\b)|"
    r"(?:docking\s+ramp|hangar\s+floor|International\s+Convention\s+Center)"
    r")"
    r")",
    re.MULTILINE,
)


def _prose_beat_units(body: str, *, target_chars: int = 1200, max_chars: int = 1800) -> list[str]:
    """Split long prose into beat-sized units (paragraph → location cue → sentence)."""
    text = (body or "").strip()
    if not text:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", text) if p.strip()]
    if not paragraphs:
        paragraphs = [text]

    units: list[str] = []
    for para in paragraphs:
        if len(para) <= max_chars:
            units.append(para)
            continue
        # Location-cue soft breaks inside a long paragraph
        cues = list(_LOCATION_CUE_RE.finditer(para))
        if len(cues) >= 1:
            cuts = [0]
            for m in cues:
                # Don't cut at the very start
                if m.start() > 80:
                    cuts.append(m.start())
            cuts.append(len(para))
            cuts = sorted(set(cuts))
            for i in range(len(cuts) - 1):
                piece = para[cuts[i] : cuts[i + 1]].strip()
                if piece:
                    units.extend(_prose_beat_units(piece, target_chars=target_chars, max_chars=max_chars)
                                 if len(piece) > max_chars else [piece])
            continue
        # Sentence pack
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", para)
        if len(sentences) <= 1:
            sentences = re.split(r"(?<=[.!?])\s+", para)
        batch: list[str] = []
        size = 0
        for sent in sentences:
            s = sent.strip()
            if not s:
                continue
            if size + len(s) > target_chars and batch:
                units.append(" ".join(batch).strip())
                batch, size = [s], len(s)
            else:
                batch.append(s)
                size += len(s) + 1
        if batch:
            units.append(" ".join(batch).strip())
    # Absolute safety: hard-window anything still oversized
    final: list[str] = []
    for u in units:
        if len(u) <= max_chars * 2:
            final.append(u)
            continue
        for i in range(0, len(u), target_chars):
            piece = u[i : i + target_chars].strip()
            if piece:
                final.append(piece)
    return final or [text[:max_chars]]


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
        # Prose / freeform: paragraph beats; long paras → location-cue / sentence units
        units = list(paragraphs or [body])
        # If the scene is one long block, prefer location-shift soft breaks
        if len(units) <= 2 and len(body) > 1800:
            units = _prose_beat_units(body)
        for para in units:
            # Cap unit size so one 40k chapter never becomes one beat
            sub_units = [para]
            if len(para) > 1600:
                sub_units = _prose_beat_units(para)
            for unit in sub_units:
                para_dlg = extract_dialogue(unit, scene_id=scene_id)
                has_dlg = bool(para_dlg)
                speakers = [d["speaker"] for d in para_dlg if d.get("speaker")]
                gist = para_dlg[0]["line"] if para_dlg else ""
                line = re.sub(r"\s+", " ", unit)[:200]
                beats.append(
                    {
                        "beat_index": len(beats) + 1,
                        "beat_id": (
                            f"{scene_id}_b{len(beats) + 1:02d}"
                            if scene_id
                            else f"b{len(beats) + 1:02d}"
                        ),
                        "scene_id": scene_id,
                        "kind_hint": "dialogue" if has_dlg else "action",
                        "line": line,
                        "has_dialogue": has_dlg,
                        "dialogue_gist": gist[:200],
                        "speakers": speakers,
                        "source_span": unit[:900],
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
