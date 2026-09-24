"""Provider-readiness checks for authored featured-cast wardrobe states."""

from __future__ import annotations

import re
from typing import Any


_ABSENT_UPPER = re.compile(
    r"^(?:bare|naked|unclothed|undressed|shirtless|topless|"
    r"bare (?:chest|torso|upper body)|naked (?:chest|torso|upper body)|"
    r"no (?:shirt|top|upper garment))(?:[.,; ]*)$",
    re.IGNORECASE,
)
_ABSENT_LOWER = re.compile(
    r"^(?:bare|naked|unclothed|undressed|bottomless|"
    r"bare (?:legs|lower body)|naked (?:legs|lower body)|"
    r"no (?:bottoms|pants|trousers|skirt|lower garment))(?:[.,; ]*)$",
    re.IGNORECASE,
)


def uncovered_body_slots(wardrobe: Any) -> list[str]:
    """Return upper/lower slots that explicitly leave a generated cast body uncovered.

    A source can genuinely specify exposure, so this is a media-readiness check,
    not a claim that the graph fact is false. The media provider cannot treat an
    unspecified slot as permission to undress a person.
    """
    if not isinstance(wardrobe, dict):
        return []
    return [
        slot
        for slot, pattern in (("top", _ABSENT_UPPER), ("bottoms", _ABSENT_LOWER))
        if pattern.fullmatch(str(wardrobe.get(slot) or "").strip())
    ]
