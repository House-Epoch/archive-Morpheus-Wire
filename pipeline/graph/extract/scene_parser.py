"""Screenplay / prose scene segmentation (lucid-lines scene-parser port).

Pure regex — no LLM. Formats: screenplay slug lines, markdown headers, chapter
markers (incl. mid-paragraph), freeform paragraph windows.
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

# Lucid-lines prose structural breaks (chapter / part / HR / markdown).
# Allows mid-paragraph: "…awaited. Chapter 5: The Long Journey"
STRUCTURAL_RE = re.compile(
    r"(?:^|\n|[.!?]\s+)"
    r"([ \t]*(?:"
    r"#{1,4} [^\n]+|"
    r"(?:CHAPTER|Chapter|PART|Part) [\dIVXivxA-Za-z]+(?:[:.\s][^\n]*)?|"
    r"(?:ACT|Act)\s+[IVXLC\d]+[^\n]*|"
    r"(?:SCENE|Scene)\s+\d+[^\n]*|"
    r"[-*=]{3,}[ \t]*"
    r"))(?=\n|$)",
    re.MULTILINE,
)

PROSE_TARGET_CHARS = 1500
PROSE_MAX_CHARS = 3000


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
        "char_start": 0,
        "char_end": len(body),
        "source_format": source_format,
    }


def _force_window_text(text: str, *, max_chars: int = PROSE_TARGET_CHARS) -> list[str]:
    """Hard-split a long undivided block by sentence, then hard char windows."""
    body = (text or "").strip()
    if not body:
        return []
    if len(body) <= max_chars:
        return [body]
    # Prefer sentence boundaries
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", body)
    if len(sentences) <= 1:
        sentences = re.split(r"(?<=[.!?])\s+", body)
    out: list[str] = []
    batch: list[str] = []
    size = 0
    for sent in sentences:
        s = sent.strip()
        if not s:
            continue
        if size + len(s) > max_chars and batch:
            out.append(" ".join(batch).strip())
            batch, size = [s], len(s)
        else:
            batch.append(s)
            size += len(s) + 1
    if batch:
        out.append(" ".join(batch).strip())
    # Absolute floor: never leave a chunk larger than PROSE_MAX_CHARS
    final: list[str] = []
    for chunk in out:
        if len(chunk) <= PROSE_MAX_CHARS:
            final.append(chunk)
            continue
        for i in range(0, len(chunk), PROSE_TARGET_CHARS):
            piece = chunk[i : i + PROSE_TARGET_CHARS].strip()
            if piece:
                final.append(piece)
    return final or [body[:PROSE_MAX_CHARS]]


def _split_body_into_paragraph_chunks(body: str, header: str) -> list[tuple[str, str]]:
    """Split long body into ~PROSE_TARGET_CHARS paragraph / sentence batches."""
    chunks: list[tuple[str, str]] = []
    paragraphs = [p for p in re.split(r"\n[ \t]*\n", body or "") if p.strip()]
    # Single giant paragraph (common in dense novel prose) → force sentence windows
    if len(paragraphs) <= 1 and len((body or "").strip()) > PROSE_MAX_CHARS:
        windows = _force_window_text(body, max_chars=PROSE_TARGET_CHARS)
        first = True
        for w in windows:
            chunks.append((header if first else "", w))
            first = False
        return [(h, b) for h, b in chunks if b.strip()]

    batch: list[str] = []
    batch_len = 0
    first = True
    for para in paragraphs or [body or ""]:
        p_len = len(para.strip())
        # Oversized single paragraph: flush batch, then force-window the para
        if p_len > PROSE_MAX_CHARS:
            if batch:
                chunks.append((header if first else "", "\n\n".join(batch).strip()))
                first = False
                batch, batch_len = [], 0
            for w in _force_window_text(para, max_chars=PROSE_TARGET_CHARS):
                chunks.append((header if first else "", w))
                first = False
            continue
        if batch_len + p_len > PROSE_TARGET_CHARS and batch_len > 0:
            chunks.append((header if first else "", "\n\n".join(batch).strip()))
            first = False
            batch = [para]
            batch_len = p_len
        else:
            batch.append(para)
            batch_len += p_len + 2
    if batch:
        chunks.append((header if first else "", "\n\n".join(batch).strip()))
    return [(h, b) for h, b in chunks if b.strip()]


def _window_fallback(text: str, *, max_chars: int = PROSE_TARGET_CHARS) -> list[dict[str, Any]]:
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


def _parse_prose_structural(source: str) -> list[dict[str, Any]]:
    """Chapter/part-aware prose split (lucid-lines parseProse)."""
    # Strip markdown # markers per line (keep content)
    cleaned_lines: list[str] = []
    for line in (source or "").split("\n"):
        stripped = line.strip()
        if stripped.startswith("# "):
            stripped = stripped[2:]
        cleaned_lines.append(stripped)
    cleaned = "\n".join(cleaned_lines)

    breaks: list[tuple[int, str, int]] = []  # index, header, endIndex
    for m in STRUCTURAL_RE.finditer(cleaned):
        raw = (m.group(1) or "").strip()
        heading = re.sub(r"^#{1,4}\s+", "", raw)
        heading = re.sub(r"^[-*=]{3,}\s*$", "", heading).strip()
        # Skip pure HR markers with empty heading if they create empty shells
        breaks.append((m.start(), heading, m.start() + len(m.group(0))))

    raw_segments: list[tuple[str, str]] = []
    if breaks:
        pre = cleaned[: breaks[0][0]].strip()
        if pre:
            raw_segments.append(("", pre))
        for i, (_idx, header, end_idx) in enumerate(breaks):
            body_end = breaks[i + 1][0] if i + 1 < len(breaks) else len(cleaned)
            body = cleaned[end_idx:body_end].strip()
            if body or header:
                raw_segments.append((header, body))
    else:
        # Coarser triple-newline split then windows
        triple = re.split(r"\n[ \t]*\n[ \t]*\n", cleaned)
        for block in triple:
            b = block.strip()
            if b:
                raw_segments.append(("", b))
        if not raw_segments:
            raw_segments.append(("", cleaned.strip()))

    # Structural chapters/parts stay ONE scene each — even when long.
    # Subdividing long chapters is the job of beat extract, not scene count.
    # (Force-windowing chapters into dozens of "Scene N" shells blew up Stage 1
    # UI scene counters and made the outline unreadable.)
    chunks: list[tuple[str, str]] = []
    for header, body in raw_segments:
        if not body and not header:
            continue
        chunks.append((header, body))

    if not chunks:
        chunks.append(("", cleaned.strip()))

    scenes: list[dict[str, Any]] = []
    cursor = 0
    for header, body in chunks:
        if not (body or "").strip() and not (header or "").strip():
            continue
        title = header or f"Scene {len(scenes) + 1}"
        # Prefer chapter title as scene title; keep full chapter span on the scene
        scene = _scene_dict(
            len(scenes) + 1,
            body if not header else f"{header}\n\n{body}".strip(),
            title=title,
            source_format="prose",
        )
        span = scene["source_span"]
        pos = cleaned.find(span[: min(80, len(span))], cursor)
        if pos < 0:
            pos = cursor
        scene["char_start"] = pos
        scene["char_end"] = pos + len(span)
        cursor = scene["char_end"]
        scenes.append(scene)
    return scenes


def parse_scenes(text: str) -> list[dict[str, Any]]:
    """Segment source into scenes. Prefer slug lines, then structural prose, else windows."""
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
        for i, match in enumerate(slug_matches):
            scenes[i]["char_start"] = match.start()
            end = slug_matches[i + 1].start() if i + 1 < len(slug_matches) else len(source)
            scenes[i]["char_end"] = end
        return scenes

    # ── Structural prose: CHAPTER / PART / ACT / SCENE / markdown / HR ─
    # Count chapter-like hits; ≥1 chapter OR ≥2 any structural → prose path
    chapter_hits = list(
        re.finditer(
            r"(?:^|\n|[.!?]\s+)[ \t]*(?:CHAPTER|Chapter|PART|Part)\s+[\dIVXivxA-Za-z]+",
            source,
        )
    )
    structural_hits = list(STRUCTURAL_RE.finditer(source))
    if len(chapter_hits) >= 1 or len(structural_hits) >= 2:
        scenes = _parse_prose_structural(source)
        if len(scenes) >= 1:
            return scenes

    # ── Markdown-only headers (legacy path when no chapters) ───────────
    header_re = re.compile(
        r"(?P<header>^(?:#{1,3}\s+.+|ACT\s+[IVXLC\d]+.*|SCENE\s+\d+.*|CHAPTER\s+\d+.*)$)",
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
