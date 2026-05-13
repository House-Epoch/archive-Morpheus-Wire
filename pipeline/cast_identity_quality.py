from __future__ import annotations

import re


CAST_LOCATION_SUFFIXES = {
    "arizona",
    "california",
    "topanga",
    "sedona",
    "canyon",
    "ranch",
    "room",
    "hall",
}

AGGREGATE_CAST_TOKENS = {
    "all",
    "audience",
    "bystanders",
    "children",
    "citizens",
    "civilians",
    "classmates",
    "cohort",
    "crowd",
    "crowds",
    "crew",
    "ensemble",
    "extras",
    "family",
    "fighters",
    "guards",
    "henchmen",
    "kids",
    "monsters",
    "officers",
    "parents",
    "patrons",
    "police",
    "rangers",
    "reporters",
    "soldiers",
    "spectators",
    "staff",
    "students",
    "team",
    "teams",
    "villagers",
    "villains",
    "warriors",
}

ORDINAL_CAST_ROLE_TOKENS = {
    "alpha",
    "anchor",
    "announcer",
    "cadet",
    "civilian",
    "guard",
    "officer",
    "ranger",
    "reporter",
    "soldier",
    "student",
    "technician",
    "worker",
}


def is_allowed_numbered_cast_name(name: str) -> bool:
    tokens = [token for token in re.split(r"\s+", (name or "").strip().lower()) if token]
    return len(tokens) == 2 and tokens[0] in ORDINAL_CAST_ROLE_TOKENS and tokens[1].isdigit()


def is_aggregate_cast_identifier(cast_id: str) -> bool:
    slug = str(cast_id or "").strip().lower()
    if slug.startswith("cast_"):
        slug = slug[5:]
    tokens = [token for token in re.split(r"[^a-z0-9]+", slug) if token]
    return any(token in AGGREGATE_CAST_TOKENS for token in tokens)


def edit_distance_le_one(a: str, b: str) -> bool:
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = j = edits = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        edits += 1
        if edits > 1:
            return False
        if len(a) == len(b):
            i += 1
            j += 1
        else:
            j += 1
    if i < len(a) or j < len(b):
        edits += 1
    return edits <= 1


def suspicious_cast_name_reasons(name: str) -> list[str]:
    lowered = (name or "").strip().lower()
    if not lowered:
        return ["empty"]
    reasons: list[str] = []
    if any(char.isdigit() for char in lowered) and not is_allowed_numbered_cast_name(lowered):
        reasons.append("contains digits")
    tokens = [token for token in re.split(r"\s+", lowered) if token]
    if len(tokens) >= 2 and tokens[-1] in CAST_LOCATION_SUFFIXES:
        reasons.append("ends with location-like token")
    return reasons
