"""Beat proposals inside a scene (deterministic).

A beat is a story atom: location/time shift, dialogue turn cluster, or action unit.
Long prose chapters stay **one scene**; this module subdivides into a small set of
beats (capped) so Stage 1 / Studio outline stays readable.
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

# Stage 1 shells: few beats per scene so UI scene/beat counts stay human.
MAX_BEATS_PER_SCENE = 6
TARGET_BEAT_CHARS = 2800  # ~2–4k keeps chapter-scale beats, not micro-windows
MIN_BEAT_CHARS = 400

CHAR_CUE_START = re.compile(
    r"^([A-Z][A-Z0-9\s'\-\.]{0,40}[A-Z0-9.])(?:\s*\([^)]+\))?\s*$"
)


def _pack_units(units: list[str], *, max_n: int, target_chars: int) -> list[str]:
    """Merge units into at most max_n spans of roughly target_chars."""
    cleaned = [u.strip() for u in units if (u or "").strip()]
    if not cleaned:
        return []
    if len(cleaned) <= max_n:
        # Still merge tiny fragments
        out: list[str] = []
        buf = ""
        for u in cleaned:
            if buf and len(buf) + len(u) < MIN_BEAT_CHARS:
                buf = f"{buf}\n\n{u}"
            else:
                if buf:
                    out.append(buf)
                buf = u
        if buf:
            out.append(buf)
        if len(out) <= max_n:
            return out
        cleaned = out

    # Greedy pack by target size, then force-merge down to max_n
    packed: list[str] = []
    buf = ""
    for u in cleaned:
        if buf and len(buf) + len(u) + 2 > target_chars and len(packed) + 1 < max_n:
            packed.append(buf)
            buf = u
        else:
            buf = f"{buf}\n\n{u}" if buf else u
    if buf:
        packed.append(buf)

    while len(packed) > max_n:
        # Merge the shortest adjacent pair
        best_i = 0
        best_len = len(packed[0]) + len(packed[1])
        for i in range(len(packed) - 1):
            pair = len(packed[i]) + len(packed[i + 1])
            if pair < best_len:
                best_len = pair
                best_i = i
        packed[best_i] = f"{packed[best_i]}\n\n{packed[best_i + 1]}"
        del packed[best_i + 1]
    return packed


def _prose_beat_units(body: str, *, target_chars: int = TARGET_BEAT_CHARS) -> list[str]:
    """Split long prose into coarse units (paragraph → location cue → sentence packs)."""
    text = (body or "").strip()
    if not text:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", text) if p.strip()]
    if not paragraphs:
        paragraphs = [text]

    units: list[str] = []
    for para in paragraphs:
        if len(para) <= target_chars:
            units.append(para)
            continue
        cues = list(_LOCATION_CUE_RE.finditer(para))
        if len(cues) >= 1:
            cuts = [0]
            for m in cues:
                if m.start() > 120:
                    cuts.append(m.start())
            cuts.append(len(para))
            cuts = sorted(set(cuts))
            for i in range(len(cuts) - 1):
                piece = para[cuts[i] : cuts[i + 1]].strip()
                if piece:
                    if len(piece) > target_chars * 1.5:
                        units.extend(_sentence_pack(piece, target_chars=target_chars))
                    else:
                        units.append(piece)
            continue
        units.extend(_sentence_pack(para, target_chars=target_chars))
    return units or [text]


def _sentence_pack(text: str, *, target_chars: int) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", text)
    if len(sentences) <= 1:
        sentences = re.split(r"(?<=[.!?])\s+", text)
    out: list[str] = []
    batch: list[str] = []
    size = 0
    for sent in sentences:
        s = sent.strip()
        if not s:
            continue
        if size + len(s) > target_chars and batch:
            out.append(" ".join(batch).strip())
            batch, size = [s], len(s)
        else:
            batch.append(s)
            size += len(s) + 1
    if batch:
        out.append(" ".join(batch).strip())
    return out or [text[:target_chars]]


def _beat_title(unit: str, scene_title: str, index: int, total: int) -> str:
    """Readable title: first sentence or chapter + beat index."""
    line = re.sub(r"\s+", " ", (unit or "").strip())
    # Drop leading "Chapter N: …" noise for mid-chapter beats
    line = re.sub(r"^(?:CHAPTER|Chapter|PART|Part)\s+[\dIVXivx]+[:.\s—-]*", "", line).strip()
    first = re.split(r"(?<=[.!?])\s+", line, maxsplit=1)[0].strip()
    if 12 <= len(first) <= 90:
        return first
    if scene_title and total > 1:
        return f"{scene_title} · beat {index}"
    return first[:80] if first else f"Beat {index}"


def extract_beats_for_scene(scene: dict[str, Any]) -> list[dict[str, Any]]:
    """Propose ordered beats for one scene dict from :mod:`scene_parser`."""
    body = str(scene.get("source_span") or "").strip()
    scene_id = str(scene.get("scene_id") or "")
    scene_title = str(scene.get("title") or "").strip()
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
        for dlg in dialogue:
            speaker = dlg.get("speaker") or "Unknown"
            line = dlg.get("line") or ""
            beats.append(
                {
                    "beat_index": len(beats) + 1,
                    "beat_id": f"{scene_id}_b{len(beats) + 1:02d}" if scene_id else f"b{len(beats) + 1:02d}",
                    "scene_id": scene_id,
                    "kind_hint": "dialogue",
                    "line": f"{speaker}: {line}" if speaker else line,
                    "title": f"{speaker}: {line}"[:80] if speaker else line[:80],
                    "has_dialogue": True,
                    "dialogue_gist": line[:200],
                    "speakers": [speaker] if speaker else [],
                    "source_span": line,
                }
            )
        for para in paragraphs:
            if CHAR_CUE_START.match(para.splitlines()[0].strip() if para else ""):
                continue
            if any(d.get("line") and d["line"][:40] in para for d in dialogue):
                continue
            if len(para) < 20:
                continue
            if re.match(r"^(?:\d+\s+)?(?:INT\.|EXT\.)\b", para, re.I) and len(para) < 80:
                continue
            beats.append(
                {
                    "beat_index": len(beats) + 1,
                    "beat_id": f"{scene_id}_b{len(beats) + 1:02d}" if scene_id else f"b{len(beats) + 1:02d}",
                    "scene_id": scene_id,
                    "kind_hint": "action",
                    "line": re.sub(r"\s+", " ", para)[:200],
                    "title": re.sub(r"\s+", " ", para)[:80],
                    "has_dialogue": False,
                    "dialogue_gist": "",
                    "speakers": [],
                    "source_span": para[:1200],
                }
            )
        # Cap screenplay density too
        if len(beats) > MAX_BEATS_PER_SCENE * 2:
            # Keep first + evenly sample
            step = max(1, len(beats) // MAX_BEATS_PER_SCENE)
            beats = beats[::step][:MAX_BEATS_PER_SCENE]
    else:
        # Prose: coarse units → pack to ≤ MAX_BEATS_PER_SCENE
        if len(body) <= TARGET_BEAT_CHARS and len(paragraphs) <= 2:
            units = [body]
        else:
            units = _prose_beat_units(body, target_chars=TARGET_BEAT_CHARS)
        packed = _pack_units(units, max_n=MAX_BEATS_PER_SCENE, target_chars=TARGET_BEAT_CHARS)
        for unit in packed:
            para_dlg = extract_dialogue(unit, scene_id=scene_id)
            has_dlg = bool(para_dlg)
            speakers = [d["speaker"] for d in para_dlg if d.get("speaker")]
            gist = para_dlg[0]["line"] if para_dlg else ""
            line = re.sub(r"\s+", " ", unit)[:200]
            idx = len(beats) + 1
            beats.append(
                {
                    "beat_index": idx,
                    "beat_id": f"{scene_id}_b{idx:02d}" if scene_id else f"b{idx:02d}",
                    "scene_id": scene_id,
                    "kind_hint": "dialogue" if has_dlg else "action",
                    "line": line,
                    "title": _beat_title(unit, scene_title, idx, len(packed)),
                    "has_dialogue": has_dlg,
                    "dialogue_gist": gist[:200],
                    "speakers": speakers,
                    "source_span": unit[:2500],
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
                "title": scene_title or re.sub(r"\s+", " ", body)[:80],
                "has_dialogue": bool(dialogue),
                "dialogue_gist": dialogue[0]["line"] if dialogue else "",
                "speakers": [d["speaker"] for d in dialogue if d.get("speaker")],
                "source_span": body[:2500],
            }
        )

    for i, beat in enumerate(beats, start=1):
        beat["beat_index"] = i
        beat["beat_id"] = f"{scene_id}_b{i:02d}" if scene_id else f"b{i:02d}"
        beat.setdefault("title", beat.get("line") or f"Beat {i}")
    return beats
