"""The payload — contract §4. Most-stable-first, and the role prompt goes late.

`standing` holds the two strings every call carries, `registries` turns the store
into the registry segments, `assembly` puts them in order and proves it did. The
one rule the three of them exist to keep is that **nothing variable may appear
before anything stable**, because breaking it is silent: the answers still come
back, and only the bill says anything went wrong.
"""

from storyatom.context.assembly import (
    IMAGE_WAVES,
    PREFIX_THROUGH,
    SEG_ANCHOR,
    SEG_ASK,
    SEG_CUT,
    SEG_DIALOGUE,
    SEG_EXPAND,
    SEG_LENSES,
    SEG_MANDATE,
    SEG_POLICY,
    SEG_ROLE,
    SEG_SLICE,
    SEG_SOURCE,
    SEG_SYSTEM,
    SEG_WAVE1,
    SEG_WAVE2,
    SEGMENT_ORDER,
    SHARED_THROUGH,
    Payload,
    Segment,
    build,
    wave_number,
)
from storyatom.context.registries import (
    CUT_PREFIXES,
    DIALOGUE_PREFIXES,
    WAVE_1_PREFIXES,
    WAVE_2_PREFIXES,
    WAVE_3_5_PREFIXES,
    WAVE_3_PREFIXES,
    serialize,
    wave_registries,
)
from storyatom.context.standing import GENERIC_SYSTEM, STANDING_INSTRUCTION

__all__ = [
    "CUT_PREFIXES",
    "DIALOGUE_PREFIXES",
    "GENERIC_SYSTEM",
    "IMAGE_WAVES",
    "PREFIX_THROUGH",
    "SEGMENT_ORDER",
    "SEG_ANCHOR",
    "SEG_ASK",
    "SEG_CUT",
    "SEG_DIALOGUE",
    "SEG_EXPAND",
    "SEG_LENSES",
    "SEG_MANDATE",
    "SEG_POLICY",
    "SEG_ROLE",
    "SEG_SLICE",
    "SEG_SOURCE",
    "SEG_SYSTEM",
    "SEG_WAVE1",
    "SEG_WAVE2",
    "SHARED_THROUGH",
    "STANDING_INSTRUCTION",
    "WAVE_1_PREFIXES",
    "WAVE_2_PREFIXES",
    "WAVE_3_5_PREFIXES",
    "WAVE_3_PREFIXES",
    "Payload",
    "Segment",
    "build",
    "serialize",
    "wave_number",
    "wave_registries",
]
