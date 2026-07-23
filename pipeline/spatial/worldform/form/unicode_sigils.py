"""Unicode WorldForm sigils (mapcog_v2) — normalized to ASCII family prefixes.

ASCII remains the canonical wire form. Unicode / fullwidth sigils are accepted
on input and rewritten before parse so the rest of the compiler stays ASCII.

Family map (canonical ASCII → Unicode aliases)::

    @  scene/domain/plate     ⌂  ＠  △
    +  static / unique mesh   ▣  ＋  ■
    &  actor / mannequin      ☺  ＆  ●
    ^  camera                 ◎  ＾  ◉

Level-stack relation markers (not family prefixes; documented for agent)::

    ↑  level up / next storey
    ↓  level down / basement
"""

from __future__ import annotations

from typing import Mapping

# Single-codepoint sigil → ASCII family prefix.
UNICODE_SIGIL_TO_ASCII: dict[str, str] = {
    # scene / domain
    "\u2302": "@",  # HOUSE ⌂
    "\uff20": "@",  # FULLWIDTH COMMERCIAL AT ＠
    "\u25b3": "@",  # WHITE UP-POINTING TRIANGLE △
    "\u25b2": "@",  # BLACK UP-POINTING TRIANGLE ▲
    # static / geometry
    "\u25a3": "+",  # WHITE SQUARE CONTAINING BLACK SMALL SQUARE ▣
    "\uff0b": "+",  # FULLWIDTH PLUS SIGN ＋
    "\u25a0": "+",  # BLACK SQUARE ■
    "\u25a1": "+",  # WHITE SQUARE □
    # actor
    "\u263a": "&",  # WHITE SMILING FACE ☺
    "\uff06": "&",  # FULLWIDTH AMPERSAND ＆
    "\u25cf": "&",  # BLACK CIRCLE ●
    "\u25cb": "&",  # WHITE CIRCLE ○
    # camera
    "\u25ce": "^",  # BULLSEYE ◎
    "\uff3e": "^",  # FULLWIDTH CIRCUMFLEX ACCENT ＾
    "\u25c9": "^",  # FISHEYE ◉
    "\u25c8": "^",  # WHITE DIAMOND CONTAINING BLACK SMALL DIAMOND ◈
}

# ASCII family prefixes remain valid.
ASCII_FAMILY_PREFIXES: frozenset[str] = frozenset("@+&^")

# All accepted statement-start characters after/before normalize.
ALL_FAMILY_PREFIXES: frozenset[str] = ASCII_FAMILY_PREFIXES | frozenset(
    UNICODE_SIGIL_TO_ASCII.keys()
)

# Level-stack markers (relationship / process — not statement family prefixes).
LEVEL_STACK_MARKERS: Mapping[str, str] = {
    "\u2191": "level_up",    # ↑
    "\u2193": "level_down",  # ↓
    "\u21d1": "level_up",    # ⇑
    "\u21d3": "level_down",  # ⇓
}


def normalize_unicode_sigils(text: str) -> str:
    """Rewrite Unicode/fullwidth family sigils to ASCII ``@+&^``.

    Idempotent for pure-ASCII WorldForm. Does not alter string content inside
    already-normalized aliases (only single-character sigil codepoints map).
    """
    if not text:
        return text
    # Fast path: no non-ascii
    if all(ord(ch) < 128 for ch in text):
        return text
    return "".join(UNICODE_SIGIL_TO_ASCII.get(ch, ch) for ch in text)


def family_for_sigil(ch: str) -> str | None:
    """Return family name for a sigil character, or None."""
    ascii_ch = UNICODE_SIGIL_TO_ASCII.get(ch, ch)
    return {
        "@": "scene",
        "+": "static",
        "&": "actor",
        "^": "camera",
    }.get(ascii_ch)


def primer_unicode_block() -> str:
    """Short primer section listing accepted Unicode family sigils."""
    return (
        "Unicode family sigils (normalized to ASCII before compile):\n"
        "  scene  @  also ⌂ ＠ △ ▲\n"
        "  static +  also ▣ ＋ ■ □\n"
        "  actor  &  also ☺ ＆ ● ○\n"
        "  camera ^  also ◎ ＾ ◉ ◈\n"
        "Level markers (relationship hints in agent text / future forms): ↑⇑ up, ↓⇓ down.\n"
        "Canonical emit may use either ASCII or Unicode; the compiler rewrites to ASCII."
    )
