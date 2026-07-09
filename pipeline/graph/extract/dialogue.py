"""Dialogue inventory extraction (lucid-lines dialogue-parser port, simplified).

Three patterns: screenplay cue, quoted speech with attribution, bare quotes.
"""

from __future__ import annotations

import re
from typing import Any

# Speech verbs for prose attribution
_SPEECH_VERBS = (
    r"said|asked|replied|whispered|shouted|murmured|muttered|exclaimed|called|"
    r"yelled|cried|sighed|laughed|snapped|demanded|insisted|suggested|offered|"
    r"warned|promised|admitted|confessed|explained|announced|declared|noted|"
    r"added|continued|began|finished|interrupted|groaned|screamed|hissed|"
    r"growled|pleaded|begged|confirmed|argued|responded|answered|stated|"
    r"observed|remarked|repeated|urged|conceded|protested"
)

# Character cue: ALL-CAPS name (screenplay)
CHAR_CUE_RE = re.compile(
    r"^([A-Z][A-Z0-9\s'\-\.]{0,40}[A-Z0-9.])(?:\s*\([^)]+\))?\s*$"
)

SKIP_CUES = {
    "THE", "CUT TO", "FADE IN", "FADE OUT", "FLASH", "SMASH CUT",
    "END", "CONTINUED", "MONTAGE", "BACK TO", "INTERCUT", "INT", "EXT",
    "FADE", "DISSOLVE", "TITLE", "SUPER", "ANGLE", "CLOSE", "WIDE",
}

# "Hello," said Mei. / Mei said, "Hello."
POST_ATTR = re.compile(
    rf'(?P<q>[\"“”])(?P<line>.+?)(?P=q)\s*,?\s*(?P<verb>{_SPEECH_VERBS})\s+'
    rf"(?P<speaker>[A-Z][a-zA-Z'\-]+(?:\s+[A-Z][a-zA-Z'\-]+)?)",
    re.IGNORECASE | re.DOTALL,
)
PRE_ATTR = re.compile(
    rf"(?P<speaker>[A-Z][a-zA-Z'\-]+(?:\s+[A-Z][a-zA-Z'\-]+)?)\s+"
    rf'(?P<verb>{_SPEECH_VERBS})\s*,?\s*(?P<q>[\"“”])(?P<line>.+?)(?P=q)',
    re.IGNORECASE | re.DOTALL,
)

# Bare quoted lines
BARE_QUOTE = re.compile(r'[\"“”]([^\"“”]{2,400})[\"“”]')


def _clean_line(text: str) -> str:
    t = re.sub(r"\s*\([^)]*\)\s*", " ", text or "")
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()


def extract_dialogue(
    text: str,
    *,
    scene_id: str = "",
) -> list[dict[str, Any]]:
    """Return dialogue turns: speaker, line, pattern, scene_id, offset."""
    source = text or ""
    lines_out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def _add(speaker: str, line: str, pattern: str, offset: int) -> None:
        speaker = re.sub(r"\s+", " ", (speaker or "").strip())
        line = _clean_line(line)
        if not line or len(line) < 2:
            return
        if speaker.upper() in SKIP_CUES:
            speaker = ""
        key = (speaker.lower(), line.lower()[:80])
        if key in seen:
            return
        seen.add(key)
        lines_out.append(
            {
                "speaker": speaker,
                "line": line,
                "pattern": pattern,
                "scene_id": scene_id,
                "offset": offset,
            }
        )

    # 1) Screenplay: ALL-CAPS cue followed by dialogue line(s)
    raw_lines = source.splitlines()
    i = 0
    offset = 0
    while i < len(raw_lines):
        line = raw_lines[i]
        stripped = line.strip()
        cue = CHAR_CUE_RE.match(stripped)
        if cue:
            name = cue.group(1).strip()
            if name.upper() not in SKIP_CUES and not re.match(
                r"^(INT|EXT|I/E)\b", name, re.I
            ):
                # Collect following non-empty non-cue lines as dialogue
                j = i + 1
                dlg_parts: list[str] = []
                while j < len(raw_lines):
                    nxt = raw_lines[j].strip()
                    if not nxt:
                        if dlg_parts:
                            break
                        j += 1
                        continue
                    if CHAR_CUE_RE.match(nxt) or SLUG_HINT.match(nxt):
                        break
                    if nxt.isupper() and len(nxt) < 48 and not nxt.endswith("."):
                        break
                    dlg_parts.append(nxt)
                    j += 1
                if dlg_parts:
                    _add(name.title() if name.isupper() else name, " ".join(dlg_parts), "screenplay_cue", offset)
                    i = j
                    offset += sum(len(raw_lines[k]) + 1 for k in range(i, j) if k < len(raw_lines))
                    continue
        offset += len(line) + 1
        i += 1

    # 2) Prose attribution patterns
    for m in PRE_ATTR.finditer(source):
        _add(m.group("speaker"), m.group("line"), "pre_attr", m.start())
    for m in POST_ATTR.finditer(source):
        _add(m.group("speaker"), m.group("line"), "post_attr", m.start())

    # 3) Bare quotes only if we found few lines (prose without attribution)
    if len(lines_out) < 2:
        for m in BARE_QUOTE.finditer(source):
            _add("", m.group(1), "bare_quote", m.start())

    return lines_out


# Local import avoided: slug hint for interrupting screenplay blocks
SLUG_HINT = re.compile(
    r"^(?:\d+\s+)?(?:INT\.|EXT\.|INT/EXT\.|I/E\.)\b",
    re.IGNORECASE,
)
