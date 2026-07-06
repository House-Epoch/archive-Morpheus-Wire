"""Shared visible-subject count helpers for prompt assembly and validation."""

from __future__ import annotations

import re
from collections.abc import Iterable


_NUMBER_WORDS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
}
_NUMBER_PATTERN = r"(?:\d+|" + "|".join(_NUMBER_WORDS.keys()) + r")"
_GROUP_COUNT_RE = re.compile(
    rf"\b(?:group|ensemble|cluster|crowd)\s+of\s+(?<![\d.])({_NUMBER_PATTERN})\b",
    re.IGNORECASE,
)
_PEOPLE_COUNT_RE = re.compile(
    rf"(?<![\d.])\b({_NUMBER_PATTERN})\s+(?:person|people|subject|subjects|face|faces|figure|figures)\b",
    re.IGNORECASE,
)
_COLLECTIVE_VISIBLE_TOKENS: tuple[str, ...] = (
    "entire group",
    "gathered group",
    "surrounding group",
    "tight gathering",
    "forms a cluster",
    "crowds around",
    "in unison",
    "all together",
    "tightens into intimate cluster",
)
_EMPTY_TRANSITION_TOKENS: tuple[str, ...] = (
    "empty room",
    "empty hallway",
    "empty frame",
    "pure transition",
    "pure black",
    "loading wheel",
    "title card",
    "no one visible",
)


def _parse_number_token(token: str) -> int | None:
    token = (token or "").strip().lower()
    if not token:
        return None
    if token.isdigit():
        return int(token)
    return _NUMBER_WORDS.get(token)


def implied_subject_floor_from_text(text: str) -> int:
    """Infer explicit current-frame visible subject counts from prose.

    This deliberately ignores hyphenated coverage terms such as "two-shot" or
    "two-person supervision"; those often describe coverage history or a shot
    type. Direct phrases like "two subjects", "three people", or "group of 4"
    are current-frame subject-count claims and should line up with prompt
    subject limits.
    """
    lowered = (text or "").lower()
    if any(token in lowered for token in _EMPTY_TRANSITION_TOKENS):
        return 0

    counts: list[int] = []
    for regex in (_GROUP_COUNT_RE, _PEOPLE_COUNT_RE):
        for match in regex.finditer(lowered):
            value = _parse_number_token(match.group(1))
            if value is not None:
                counts.append(value)

    if counts:
        return max(counts)
    if any(token in lowered for token in _COLLECTIVE_VISIBLE_TOKENS):
        return 2
    return 0


def effective_rendered_cast_ids(
    *,
    visible_cast_ids: Iterable[str],
    position_on_screen_cast_ids: Iterable[str],
    current_frame_text: str,
) -> list[str]:
    """Return cast ids that should be counted as rendered subjects.

    Position fields are authoritative unless the current-frame text explicitly
    requires more visible subjects and those cast records are present. This
    repairs graph states where a directional/blocking pass marked a cast
    ``off_screen`` while the frame contract still says "two subjects" or
    similar. It does not invent cast ids: promotion is capped by the visible
    cast records already on the frame.
    """
    visible = list(dict.fromkeys(cid for cid in visible_cast_ids if cid))
    rendered = list(dict.fromkeys(cid for cid in position_on_screen_cast_ids if cid))
    implied = implied_subject_floor_from_text(current_frame_text)
    if implied > len(rendered) and implied <= len(visible):
        return visible[:implied]
    return rendered
