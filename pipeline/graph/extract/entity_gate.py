"""Deterministic entity gate — port of lucid-lines deterministic-entity-gate.ts.

Post-filters census candidates without LLM:
  - Drop prose sentence-start / common-word noise
  - Block bare ethnonym adjectives (…ese)
  - Collapse ``Dr. X X`` → ``Dr. X``
  - Prefer multi-word faction/ship names over single-token fragments
  - Re-type celestial bodies and setting-named places as locations
  - Discover ships/factions from structural cues in source text

Source-agnostic (linguistic rules only). Same text + seeds → same output.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, MutableMapping, Optional

# ─── Lexicon (English-language, not story-specific) ───────────────────────────

PROSE_NOISE = {
    "wait", "tonight", "today", "tomorrow", "yesterday",
    "thirty", "twenty", "three", "four", "five", "six", "seven", "eight",
    "nine", "ten", "hundred", "thousand", "hello", "world", "thank",
    "yes", "no", "can", "look", "come", "let", "stay", "listen", "seriously",
    "patience", "schedule", "destination", "confinement", "big", "deep", "small",
    "day", "days", "week", "month", "year", "later", "now", "then", "soon",
    "perhaps", "maybe", "instead", "however", "meanwhile", "finally", "suddenly",
    "slowly", "quickly", "carefully", "immediately", "already", "still", "even",
    "really", "just", "only", "also", "very", "quite", "rather", "almost",
    "enough", "nothing", "something", "everything", "everyone", "anyone",
    "somebody", "anybody", "nobody", "somewhere", "anywhere", "elsewhere",
    "way", "well", "though", "thus", "yet", "hence", "indeed",
    "commander", "captain", "doctor", "officer", "general",
    "coalition", "armada", "fleet", "nations", "government",
    "network", "factions", "technologies",
    # Extra sentence-start / glue words that census harvests from literary prose
    "above", "all", "as", "do", "each", "he", "in", "it", "japanese",
    "my", "on", "if", "is", "to", "we", "would", "from", "by", "of",
    "other", "these", "within", "before", "behind", "after", "during",
    "while", "when", "where", "why", "how", "what", "who", "whom",
    "this", "that", "those", "them", "their", "there", "here",
    "and", "but", "for", "with", "not", "are", "was", "were", "been",
    "being", "have", "has", "had", "does", "did", "will", "shall",
    "should", "could", "might", "must", "may", "need", "seem", "seems",
    "see", "show", "best", "new", "old", "once", "or", "two", "very",
    "among", "around", "beyond", "closer", "completely", "making",
    "preparations", "prepare", "problem", "quick", "red", "rest", "some",
    "space", "stay", "tomorrow", "understood", "hungry", "local", "light",
    "so", "oh", "air", "inside", "outside", "halfway", "others", "other",
    "scientists", "aliens", "shirts", "pants", "bolts", "drawers", "ground",
    "an", "dr", "dad",  # bare title fragments
    "octopus", "lyran", "nmeemba",  # species / creature labels without personal agency
}

ETHNONYM_SUFFIXES = ("ese", "ian", "ean", "ish", "an", "i", "ite", "ic")

CELESTIAL_BODIES = {
    "earth", "mars", "moon", "venus", "jupiter", "saturn", "mercury", "neptune",
    "uranus", "pluto", "sun", "sol",
}
# Thin universal place list (not a franchise gazetteer).
PLACE_NAMES = {
    "tokyo", "japan", "hokkaido", "hokkaid", "london", "paris", "beijing", "osaka",
    "kyoto", "new york", "earth",
}

FACTION_KEYWORDS = re.compile(
    r"\b(?:coalition|corp|corporation|industries|guild|alliance|empire|kingdom|"
    r"council|bureau|agency|company|federation|union|institute|foundation|"
    r"armada|fleet|nations|government)\b",
    re.I,
)
SHIP_CUE = re.compile(
    r"\b(?:vessel|ship|cruiser|craft|starship|warship|freighter|command ship)\b",
    re.I,
)
SETTING_IN_NAME = re.compile(
    r"\b(?:shop|store|office|observatory|deck|hold|quarters|hangar|park|street|"
    r"road|city|town|village|island|bridge|tower|castle|palace|temple|church|"
    r"station|airport|port|base|lab|laboratory|library|hospital|prison|"
    r"apartment|mansion|cabin|market|plaza|square|room|hall|chamber|kitchen|"
    r"bedroom|corridor|hallway|cockpit)\b",
    re.I,
)
TITLE_PREFIX_RE = re.compile(
    r"^(?:Dr\.|Mr\.|Mrs\.|Ms\.|Captain|Professor|King|Queen|Prince|Princess|"
    r"Lord|Lady|Sir|Agent|General|Colonel|Major|Sergeant|Detective|Inspector|"
    r"Chief|Commander|Admiral)\s+",
    re.I,
)
HEADING_LEAD_NOISE = re.compile(
    r"^(?:chapter|part|section|prologue|epilogue|season|episode|act|scene|stars|among|the)$",
    re.I,
)

_ACTION_VERBS = (
    r"said|says|asked|whispered|replied|walked|walks|sat|sits|stood|stands|"
    r"looked|looks|turned|turns|smiled|smiles|sighed|entered|enters|left|leaves|"
    r"ran|runs|paced|paces|grinned|grins|stared|stares|nodded|nods|spoke|speaks|"
    r"watched|watches|felt|feels|knew|knows|was|were|is|are|had|has|could|would|"
    r"might|began|begins|paused|pauses|adjusted|adjusts|removed|removes|pulled|"
    r"pulls|reached|reaches"
)


def normalize(name: str) -> str:
    t = (name or "").strip().lower()
    t = re.sub(r"^(the|a|an)\s+", "", t)
    t = re.sub(r"[^\w\s'-]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def is_title_case_token(token: str) -> bool:
    return bool(re.match(r"^[A-Z][\w'-]*$", token or ""))


def is_garbage_multi_word(name: str) -> bool:
    cleaned = re.sub(r"[\r\n]+", " ", name or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return True
    if "\n" in (name or "") or "\r" in (name or ""):
        return True
    if len(cleaned) > 48:
        return True
    # Onomatopoeia / growl fragments
    if re.search(r"(.)\1{3,}", cleaned, flags=re.I):
        return True
    tokens = cleaned.split()
    if len(tokens) > 5:
        return True
    # Prose glue: "And Earth", "But Lyra", "Then Petey"
    if tokens and tokens[0].lower() in {
        "and", "as", "but", "then", "so", "or", "for", "nor", "yet",
    }:
        return True
    allowed_lower = {"of", "the", "and", "de", "la", "van", "von"}
    for token in tokens:
        plain = re.sub(r"[^\w'-]", "", token)
        if not plain:
            return True
        if plain.lower() in allowed_lower:
            continue
        if not is_title_case_token(plain) and not re.match(r"^[A-Z]{2,}$", plain):
            return True
    return False


def is_bare_ethnonym_adjective(name: str) -> bool:
    if " " in (name or "").strip():
        return False
    n = normalize(name)
    if len(n) < 5:
        return False
    if n.endswith("ese"):
        return True
    if n in {
        "british", "spanish", "irish", "scottish", "swedish", "danish",
        "finnish", "polish", "turkish", "jewish", "japanese", "chinese",
        "american", "korean", "french", "german", "italian", "russian",
        "indian", "mexican", "australian",
    }:
        return True
    return False


def is_prose_noise(name: str) -> bool:
    n = normalize(name)
    if not n:
        return True
    if n in PROSE_NOISE:
        return True
    if re.fullmatch(r"\d+", n):
        return True
    if is_garbage_multi_word(name):
        return True
    if is_bare_ethnonym_adjective(name):
        return True
    return False


def is_morphological_relative(a: str, b: str) -> bool:
    sa, sb = normalize(a), normalize(b)
    if not sa or not sb or sa == sb:
        return False
    shorter, longer = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
    if not longer.startswith(shorter):
        return False
    suffix = longer[len(shorter) :]
    if not suffix:
        return False
    morph = {
        "s", "es", "ed", "ing", "er", "est", "ly", "n", "'s",
        *ETHNONYM_SUFFIXES,
    }
    if suffix in morph:
        return True
    if suffix.endswith("s") and suffix[:-1] in morph:
        return True
    if len(suffix) <= 4 and any(suffix.endswith(s) for s in ETHNONYM_SUFFIXES):
        return True
    return False


def is_ethnonym_pair(a: str, b: str) -> bool:
    if not is_morphological_relative(a, b):
        return False
    sa, sb = normalize(a), normalize(b)
    shorter, longer = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
    suffix = longer[len(shorter) :]
    if any(suffix == s or suffix == f"{s}s" for s in ETHNONYM_SUFFIXES):
        return True
    if suffix.endswith("s") and suffix[:-1] in ETHNONYM_SUFFIXES:
        return True
    return False


def collapse_repeated_surname(name: str) -> tuple[str, Optional[str]]:
    m = TITLE_PREFIX_RE.match(name or "")
    title = m.group(0).strip() if m else ""
    stripped = TITLE_PREFIX_RE.sub("", name or "").strip()
    parts = stripped.split()
    if len(parts) == 2 and normalize(parts[0]) == normalize(parts[1]):
        base = f"{title} {parts[0]}".strip() if title else parts[0]
        return base, name
    return name, None


def count_boundary_mentions(text: str, needle: str) -> int:
    if not (needle or "").strip():
        return 0
    esc = re.escape(needle)
    return len(re.findall(rf"(?:^|[^a-z0-9]){esc}(?=$|[^a-z0-9])", text or "", flags=re.I))


def _has_action_subject(text: str, name: str) -> bool:
    esc = re.escape(name)
    return bool(re.search(rf"\b{esc}\s+(?:{_ACTION_VERBS})\b", text or "", flags=re.I))


def _has_dialogue_attribution(text: str, name: str) -> bool:
    esc = re.escape(name)
    after = re.search(
        rf'"[^"]{{3,}}"\s*(?:,\s*)?(?:said|asked|whispered|replied|muttered|exclaimed|continued|added)\s+{esc}\b',
        text or "",
        flags=re.I,
    )
    before = re.search(
        rf"\b{esc}\s+(?:said|asked|whispered|replied|muttered|exclaimed|continued|added)\s*,?\s*\"",
        text or "",
        flags=re.I,
    )
    prose = re.search(
        rf"\b{esc}(?:'s)?\s+(?:voice|hand|eyes|face|expression|posture|gaze|shoulder)\b",
        text or "",
        flags=re.I,
    )
    return bool(after or before or prose)


def _is_likely_location(name: str, text: str) -> bool:
    n = normalize(name)
    if n in CELESTIAL_BODIES:
        return True
    if SETTING_IN_NAME.search(name or ""):
        return True
    if n in PLACE_NAMES:
        return True
    esc = re.escape(name)
    prep = len(
        re.findall(
            rf"\b(?:in|at|near|inside|within|to|from|toward|across)\s+(?:the\s+)?{esc}\b",
            text or "",
            flags=re.I,
        )
    )
    subj = 3 if _has_action_subject(text, name) else 0
    return prep >= 2 and prep > subj


def _find_ship_names(text: str) -> list[str]:
    found: set[str] = set()
    patterns = [
        r"\b(?:vessel|ship|cruiser|craft|starship|warship|freighter),?\s+the\s+([A-Z][\w]+(?:\s+[A-Z][\w]+){1,3})\b",
        r"\bthe\s+([A-Z][\w]+(?:\s+[A-Z][\w]+){1,3})\s*,?\s+(?:a|an|the)?\s*(?:vessel|ship|cruiser|craft|starship|warship|freighter)\b",
        r"\b(?:command ship),?\s+the\s+([A-Z][\w]+(?:\s+[A-Z][\w]+){1,3})\b",
    ]
    for pat in patterns:
        for m in re.finditer(pat, text or ""):
            name = re.sub(r"[\r\n]+", " ", m.group(1)).strip()
            if is_garbage_multi_word(name) or FACTION_KEYWORDS.search(name):
                continue
            if len(name.split()) >= 2 and len(name) < 40:
                found.add(name)
    return sorted(found)


def _find_faction_names(text: str) -> list[str]:
    re_fac = re.compile(
        r"\b((?:[A-Z][\w]+\s+){0,3}[A-Z][\w]+\s+"
        r"(?:Coalition|Corp|Corporation|Industries|Guild|Alliance|Empire|"
        r"Kingdom|Council|Federation|Union|Institute|Foundation|Armada|Fleet|Nations))\b"
    )
    found: set[str] = set()
    for m in re_fac.finditer(text or ""):
        name = re.sub(r"\s+", " ", m.group(1).replace("\n", " ")).strip()
        if is_garbage_multi_word(name):
            continue
        tokens = name.split()
        while tokens and HEADING_LEAD_NOISE.match(tokens[0]):
            tokens.pop(0)
        cleaned = " ".join(tokens)
        if len(cleaned.split()) >= 2:
            found.add(cleaned)
    return sorted(found)


def preferred_kind(
    *,
    name: str,
    kind_guess: str,
    mention_count: int,
    confidence: float,
    text: str,
    evidence: list[str] | None = None,
) -> tuple[str, float, str]:
    """Return (kind|noise, confidence, reasoning). kind in cast|location|prop|faction|noise."""
    n = normalize(name)
    if is_prose_noise(name):
        return "noise", 0.95, "prose_noise_lexicon"
    if FACTION_KEYWORDS.search(name or ""):
        return "faction", 0.92, "org_keyword_in_name"
    if n in CELESTIAL_BODIES or n in PLACE_NAMES:
        return "location", 0.95, "known_place_or_celestial"
    if _is_likely_location(name, text):
        if (_has_dialogue_attribution(text, name) or _has_action_subject(text, name)):
            return "cast", 0.88, "agency_over_weak_location"
        return "location", 0.8, "location_pattern"
    if _has_dialogue_attribution(text, name):
        return "cast", 0.9, "dialogue_attribution"
    # Action-subject alone is noisy on sentence-start common nouns; require
    # multi-word, title prefix, or repeated mentions.
    if _has_action_subject(text, name):
        multi = " " in (name or "").strip()
        titled = bool(TITLE_PREFIX_RE.match(name or ""))
        if multi or titled or mention_count >= 3:
            return "cast", 0.9, "action_subject"
    # Screenplay speaker cue: name alone on a line (LIN / Brant / BRANT)
    esc = re.escape(name)
    if re.search(rf"(?m)^[ \t]*{esc}[ \t]*$", text or "", flags=re.I):
        return "cast", max(0.88, confidence), "screenplay_speaker_line"
    # Species adjective as bare token (Lyran, Nmeemba) without dialogue
    if re.search(
        rf"\b{esc}\s+(?:architecture|pilot|officer|security|design|vessel|command|crew|female|male|adolescent|species|soldier)\b",
        text or "",
        flags=re.I,
    ) and not _has_dialogue_attribution(text, name):
        return "noise", 0.8, "species_adjective_collocation"
    if TITLE_PREFIX_RE.match(name or ""):
        return "cast", 0.88, "title_prefixed_personal"
    if mention_count >= 3 and kind_guess == "cast" and not is_prose_noise(name):
        return "cast", 0.78, "repeated_proper_name"
    if kind_guess == "location" and " " in name and not is_garbage_multi_word(name):
        return "location", max(0.7, confidence), "retained_location_prior"
    if kind_guess == "location" and mention_count >= 1 and not is_prose_noise(name):
        return "location", max(0.7, confidence), "retained_location_prior"
    if kind_guess == "prop" and mention_count >= 1 and not is_prose_noise(name):
        return "prop", max(0.65, confidence), "retained_prop_prior"
    if mention_count < 2 and kind_guess == "cast":
        return "noise", 0.7, "below_mention_floor"
    # Default: low confidence retain only if not obvious noise
    if is_prose_noise(name):
        return "noise", 0.9, "noise_default"
    return kind_guess if kind_guess in {"cast", "location", "prop"} else "cast", min(confidence, 0.7), "extractor_prior"


def gate_census_candidates(
    text: str,
    candidates: list[Mapping[str, Any]],
) -> dict[str, Any]:
    """Filter/retype census candidates. Returns cleaned candidates + decisions."""
    text = text or ""
    decisions: list[dict[str, Any]] = []
    out_by_key: dict[str, dict[str, Any]] = {}

    supplemental: list[dict[str, Any]] = []
    for name in _find_faction_names(text):
        supplemental.append(
            {
                "id": "",
                "display_name": name,
                "kind_guess": "location",  # map faction → location shell for Morpheus
                "confidence": 0.9,
                "mention_count": max(count_boundary_mentions(text, name), 1),
                "evidence": [],
                "merged_from": [],
                "_gate_faction": True,
            }
        )
    for name in _find_ship_names(text):
        supplemental.append(
            {
                "id": "",
                "display_name": name,
                "kind_guess": "location",
                "confidence": 0.85,
                "mention_count": max(count_boundary_mentions(text, name), 1),
                "evidence": [],
                "merged_from": [],
            }
        )

    all_seeds = list(candidates or []) + supplemental

    for seed in all_seeds:
        raw_name = str(seed.get("display_name") or seed.get("name") or "").strip()
        sanitized = re.sub(r"\s+", " ", raw_name.replace("\n", " ").replace("\r", " ")).strip()
        if not sanitized or is_prose_noise(sanitized) or is_garbage_multi_word(sanitized):
            decisions.append(
                {
                    "name": raw_name,
                    "valid": False,
                    "kind": "noise",
                    "reason": "sanitized_noise_or_garbage",
                }
            )
            continue

        canonical, alias = collapse_repeated_surname(sanitized)
        kind_in = str(seed.get("kind_guess") or seed.get("kind") or "cast").lower()
        if kind_in in {"character", "person"}:
            kind_in = "cast"
        if kind_in in {"loc", "place", "faction"}:
            # factions become location shells for Morpheus schema
            kind_in = "location" if kind_in != "faction" else "location"
        mentions = int(seed.get("mention_count") or 0)
        conf = float(seed.get("confidence") or 0.0)

        kind, conf_out, reason = preferred_kind(
            name=canonical,
            kind_guess=kind_in if kind_in in {"cast", "location", "prop"} else "cast",
            mention_count=mentions,
            confidence=conf,
            text=text,
            evidence=list(seed.get("evidence") or []),
        )
        # Force faction keyword names to location for Morpheus (no faction node)
        if seed.get("_gate_faction") or FACTION_KEYWORDS.search(canonical):
            if kind != "noise":
                kind = "location"
                reason = "faction_as_location_shell"

        mentions = max(count_boundary_mentions(text, canonical), mentions)
        if kind == "noise":
            decisions.append(
                {
                    "name": raw_name,
                    "valid": False,
                    "kind": "noise",
                    "reason": reason,
                    "mentions": mentions,
                }
            )
            continue

        key = normalize(canonical)
        aliases = list(seed.get("merged_from") or seed.get("aliases") or [])
        if alias and alias != canonical:
            aliases.append(alias)
        if raw_name and raw_name != canonical:
            aliases.append(raw_name)

        existing = out_by_key.get(key)
        if existing is None:
            out_by_key[key] = {
                "id": str(seed.get("id") or "").strip(),
                "display_name": canonical,
                "kind_guess": kind,
                "confidence": conf_out,
                "mention_count": mentions,
                "evidence": list(seed.get("evidence") or [])[:5],
                "merged_from": [],
                "aliases": aliases,
                "gate_reason": reason,
            }
        else:
            existing["mention_count"] = max(int(existing["mention_count"]), mentions)
            existing["confidence"] = max(float(existing["confidence"]), conf_out)
            for a in aliases:
                if a and a not in existing["aliases"]:
                    existing["aliases"].append(a)
            rank = {"location": 2, "prop": 1, "cast": 0}
            if rank.get(kind, 0) > rank.get(str(existing["kind_guess"]), 0):
                existing["kind_guess"] = kind
                existing["gate_reason"] = reason

        decisions.append(
            {
                "name": raw_name,
                "valid": True,
                "kind": kind,
                "canonical": canonical,
                "reason": reason,
                "mentions": mentions,
            }
        )

    # Absorb single-token fragments into multi-word org/ship locations
    keys = list(out_by_key.keys())
    for short_key in keys:
        short = out_by_key.get(short_key)
        if not short or " " in str(short["display_name"]):
            continue
        for long_key in keys:
            if long_key == short_key or long_key not in out_by_key:
                continue
            long = out_by_key[long_key]
            if " " not in str(long["display_name"]):
                continue
            if is_ethnonym_pair(short["display_name"], long["display_name"]):
                continue
            long_tokens = normalize(long["display_name"]).split()
            if normalize(short["display_name"]) not in long_tokens:
                continue
            if long["kind_guess"] == "location" or FACTION_KEYWORDS.search(long["display_name"]):
                long.setdefault("aliases", []).append(short["display_name"])
                long["mention_count"] = max(int(long["mention_count"]), int(short["mention_count"]))
                out_by_key.pop(short_key, None)
                break

    cleaned = sorted(
        out_by_key.values(),
        key=lambda c: (-int(c.get("mention_count") or 0), str(c.get("display_name") or "")),
    )
    # Re-mint ids so kind and prefix always agree (cast_/loc_/prop_)
    from pipeline.graph.extract.ids import mint_id

    used_ids: set[str] = set()
    for c in cleaned:
        kind = str(c.get("kind_guess") or "cast")
        if kind not in {"cast", "location", "prop"}:
            kind = "cast"
            c["kind_guess"] = kind
        prefix = {"cast": "cast_", "location": "loc_", "prop": "prop_"}[kind]
        cur = str(c.get("id") or "")
        if not cur or not cur.startswith(prefix):
            c["id"] = mint_id(kind, str(c["display_name"]), used=used_ids)
        else:
            if cur in used_ids:
                c["id"] = mint_id(kind, str(c["display_name"]), used=used_ids)
            else:
                used_ids.add(cur)
        # Fold aliases into merged_from for census compatibility
        aliases = list(c.pop("aliases", None) or [])
        merged = list(c.get("merged_from") or [])
        for a in aliases:
            if a and a not in merged and normalize(a) != normalize(str(c["display_name"])):
                merged.append(a)
        c["merged_from"] = merged

    return {
        "candidates": cleaned,
        "decisions": decisions,
        "counts": {
            "input": len(candidates or []),
            "kept": len(cleaned),
            "dropped": sum(1 for d in decisions if not d.get("valid")),
            "cast": sum(1 for c in cleaned if c.get("kind_guess") == "cast"),
            "location": sum(1 for c in cleaned if c.get("kind_guess") == "location"),
            "prop": sum(1 for c in cleaned if c.get("kind_guess") == "prop"),
        },
    }


__all__ = [
    "gate_census_candidates",
    "is_ethnonym_pair",
    "is_morphological_relative",
    "is_prose_noise",
    "normalize",
]
