"""Screenplay / prose scene segmentation (lucid-lines scene-parser port).

Pure regex — no LLM. Formats: screenplay slug lines, markdown headers, prose
paragraph blocks.
"""

from __future__ import annotations

import re
from typing import Any

# Slug: INT./EXT./INT-EXT. LOCATION -- TIME
SLUG_RE = re.compile(
    r"^(?:\d+\s+)?(?P<int_ext>INT\.|EXT\.|INT/EXT\.|INT\./EXT\.|I/E\.)\s*"
    r"(?P<location>.+?)(?:\s*[-—]+\s*(?P<time>.+?))?(?:\s+\d+)?\s*$",
    re.IGNORECASE | re.MULTILINE,
)

# Markdown scene headers
MD_SCENE_RE = re.compile(
    r"^#{1,3}\s+(?:Scene\s+\d+[:.\s-]+)?(?P<title>.+?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)

# Act/scene markers in prose
ACT_SCENE_RE = re.compile(
    r"^(?:ACT\s+[IVXLC\d]+|SCENE\s+\d+|CHAPTER\s+\d+)[.:\s-]*(?P<title>.*)$",
    re.IGNORECASE | re.MULTILINE,
)

TIME_KEYWORDS: dict[str, str] = {
    "NIGHT": "night",
    "EVENING": "night",
    "DUSK": "dusk",
    "DAY": "day",
    "MORNING": "morning",
    "DAWN": "dawn",
    "AFTERNOON": "afternoon",
    "SUNSET": "sunset",
    "SUNRISE": "dawn",
    "LATER": "day",
    "CONTINUOUS": "day",
    "MOMENTS LATER": "day",
    "PRESENT": "day",
    "PRESENT DAY": "day",
}


def normalize_time(raw: str | None) -> str:
    if not raw:
        return ""
    key = re.sub(r"\s+", " ", raw.strip().upper())
    if key in TIME_KEYWORDS:
        return TIME_KEYWORDS[key]
    for token, canon in TIME_KEYWORDS.items():
        if token in key:
            return canon
    return raw.strip().lower()


def _norm_int_ext(raw: str) -> str:
    t = (raw or "").upper().replace(" ", "")
    if "INT" in t and "EXT" in t:
        return "INT/EXT"
    if t.startswith("EXT") or t.startswith("E/"):
        return "EXT"
    if t.startswith("INT") or t.startswith("I/"):
        return "INT"
    return ""


def _window_fallback(text: str, *, max_chars: int = 1400) -> list[dict[str, Any]]:
    """Freeform: split into ~paragraph or token-window scenes."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", text or "") if p.strip()]
    if not paragraphs:
        body = (text or "").strip()
        if not body:
            return []
        paragraphs = [body]
    scenes: list[dict[str, Any]] = []
    buf: list[str] = []
    size = 0
    for para in paragraphs:
        if buf and size + len(para) > max_chars:
            scenes.append(_scene_dict(len(scenes) + 1, "\n\n".join(buf)))
            buf, size = [], 0
        buf.append(para)
        size += len(para) + 2
    if buf:
        scenes.append(_scene_dict(len(scenes) + 1, "\n\n".join(buf)))
    return scenes


def _scene_dict(
    index: int,
    body: str,
    *,
    title: str = "",
    location: str = "",
    int_ext: str = "",
    time_of_day: str = "",
    source_format: str = "prose",
) -> dict[str, Any]:
    body = (body or "").strip()
    heading = title or location or f"Scene {index}"
    return {
        "scene_index": index,
        "scene_id": f"scene_{index:02d}",
        "title": heading.strip(),
        "location_name": (location or "").strip(),
        "int_ext": int_ext,
        "time_of_day": time_of_day,
        "source_span": body,
        "char_start": 0,  # filled by caller if needed
        "char_end": len(body),
        "source_format": source_format,
    }


def parse_scenes(text: str) -> list[dict[str, Any]]:
    """Segment source into scenes. Prefer slug lines, then markdown, else windows."""
    source = text or ""
    if not source.strip():
        return []

    # ── Screenplay slug lines ──────────────────────────────────────────
    slug_matches = list(SLUG_RE.finditer(source))
    if len(slug_matches) >= 1:
        scenes: list[dict[str, Any]] = []
        for i, match in enumerate(slug_matches):
            start = match.start()
            end = slug_matches[i + 1].start() if i + 1 < len(slug_matches) else len(source)
            block = source[start:end].strip()
            loc = (match.group("location") or "").strip()
            # Strip trailing time if still embedded
            loc = re.split(r"\s+[-—]+\s+", loc)[0].strip()
            scenes.append(
                _scene_dict(
                    i + 1,
                    block,
                    title=loc or f"Scene {i + 1}",
                    location=loc,
                    int_ext=_norm_int_ext(match.group("int_ext") or ""),
                    time_of_day=normalize_time(match.group("time")),
                    source_format="screenplay",
                )
            )
        # Attach absolute offsets
        for i, match in enumerate(slug_matches):
            scenes[i]["char_start"] = match.start()
            end = slug_matches[i + 1].start() if i + 1 < len(slug_matches) else len(source)
            scenes[i]["char_end"] = end
        return scenes

    # ── Markdown / ACT SCENE headers ───────────────────────────────────
    header_re = re.compile(
        r"(?P<header>^(?:#{1,3}\s+.+|ACT\s+[IVXLC\d]+.*|SCENE\s+\d+.*)$)",
        re.IGNORECASE | re.MULTILINE,
    )
    headers = list(header_re.finditer(source))
    if len(headers) >= 2:
        scenes = []
        for i, match in enumerate(headers):
            start = match.start()
            end = headers[i + 1].start() if i + 1 < len(headers) else len(source)
            block = source[start:end].strip()
            title_line = match.group(0).lstrip("#").strip()
            scenes.append(
                _scene_dict(
                    i + 1,
                    block,
                    title=title_line,
                    source_format="markdown",
                )
            )
            scenes[-1]["char_start"] = start
            scenes[-1]["char_end"] = end
        return scenes

    # ── Freeform token windows ─────────────────────────────────────────
    scenes = _window_fallback(source)
    # Approximate offsets by sequential search
    cursor = 0
    for scene in scenes:
        span = scene["source_span"]
        pos = source.find(span, cursor)
        if pos < 0:
            pos = cursor
        scene["char_start"] = pos
        scene["char_end"] = pos + len(span)
        cursor = scene["char_end"]
    return scenes
