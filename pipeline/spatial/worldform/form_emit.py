"""LLM → compact WorldForm / ActForm emission (rich input, short output).

Pipeline (product model / Mapcog.mmap)::

    brief + primer + catalog  →  LLM  →  !mc1 / !a only  →  parse (fail-closed)

The compiler never asks another model what a symbol means. Mock mode maps
keywords to locked packs for offline tests.

No post-emit LLM may reinterpret symbols: once a form is accepted it is
compiled mechanically. Invalid extraction fails closed or repairs, never
silently drops semantics.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Optional

from . import worldform


_FORM_RE = re.compile(
    r"(!mc1(?::[0-9]+)?(?:[ \t]+[^\n#!]+)*)",
    re.IGNORECASE,
)
_ACT_RE = re.compile(
    r"(!(?:a|a1|ma1)(?::[0-9]+)?\s*(?:\n|.)*?)(?=!(?:mc1|a|a1|ma1)|$)",
    re.IGNORECASE,
)


def _normalize_worldform_source(src: str) -> str:
    """Collapse LLM multi-line / fence noise into a single parseable program.

    WorldForm allows whitespace between records; models often emit one record
    per line. Join with single spaces and drop markdown fences / comments.

    Also strips ActForm-only ``~relation`` tokens (models often mix ``~t:h:g``
    into ``!mc1``; those belong on ``!a`` timelines, not world construct).
    """
    lines: list[str] = []
    for line in (src or "").strip().splitlines():
        s = line.strip()
        if not s or s.startswith("```"):
            continue
        if s.startswith("#"):
            continue
        lines.append(s)
    if not lines:
        return ""
    joined = " ".join(lines)
    joined = re.sub(r"\s+", " ", joined).strip()
    # Drop act-only relation statements: ~s:h:tt ~t:h:g etc.
    joined = re.sub(r"(?<!\S)~[^\s]+", "", joined)
    joined = re.sub(r"\s+", " ", joined).strip()
    return joined


def extract_worldform(text: str) -> Optional[str]:
    """Pull the complete !mc1 program from model prose (fail soft).

    Preserves every statement after the header until an ActForm header or
    trailing prose fence. Prefaced / fenced multi-line forms must not be
    truncated to the first ``!mc1`` line alone.
    """
    if not text:
        return None
    cleaned = text.strip()
    # strip markdown fences but keep interior lines
    cleaned = re.sub(r"```(?:\w+)?", "", cleaned)
    if not (worldform.is_worldform_candidate(cleaned) or "!mc1" in cleaned.lower()):
        return None
    m = re.search(r"!mc1(?::[0-9]+)?", cleaned, re.I)
    if not m:
        return None
    chunk = cleaned[m.start():]
    # stop at act header (next magic family)
    stop = re.search(r"\n\s*!(?:a|a1|ma1)\b", chunk, re.I)
    if stop:
        chunk = chunk[: stop.start()]
    # also stop at a second !mc1 header (models sometimes restate)
    second = re.search(r"\n\s*!mc1(?::[0-9]+)?\b", chunk[1:], re.I)
    if second:
        chunk = chunk[: second.start() + 1]
    # drop trailing non-form prose lines that do not look like form tokens
    kept: list[str] = []
    for line in chunk.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("```") or s.startswith("#"):
            continue
        # Form records are sigil-led or single compact tokens; English prose stops.
        formish = bool(re.match(r"^(!mc1(?::\d+)?|[@+&^~])", s, re.I)) or bool(
            re.fullmatch(r"[A-Za-z0-9_.:()>,\-]+", s)
        )
        if kept and not formish:
            break
        kept.append(s)
    norm = _normalize_worldform_source("\n".join(kept) if kept else chunk)
    # Strip trailing non-token prose that may have been joined on one line.
    if norm:
        # Keep from !mc1 through the last form-like token only.
        tokens = norm.split()
        if tokens and tokens[0].lower().startswith("!mc1"):
            end = 1
            for i, tok in enumerate(tokens[1:], start=1):
                if re.match(r"^[@+&^]", tok) or re.fullmatch(
                    r"[A-Za-z0-9_.:()>,\-]+", tok
                ):
                    end = i + 1
                else:
                    break
            norm = " ".join(tokens[:end])
    if norm and worldform.is_worldform_candidate(norm):
        return norm
    return None


def extract_actform(text: str) -> Optional[str]:
    if not text:
        return None
    cleaned = text.strip()
    if worldform.is_actform(cleaned):
        return cleaned
    m = re.search(r"!(?:a|a1|ma1)(?::[0-9]+)?", cleaned, re.I)
    if not m:
        return None
    body = cleaned[m.start():].split("```")[0].strip()
    # stop at next !mc1
    cut = re.search(r"\n\s*!mc1", body)
    if cut:
        body = body[: cut.start()]
    return body if worldform.is_actform(body) else None


# ---------------------------------------------------------------------------
# Place-name / scenario negation (twin-stream matcher) — clause scoped.
# Person cast uses the separate targeted intent scanner below.
# ---------------------------------------------------------------------------
_NEG_WORD_RE = re.compile(
    r"\b(?:"
    r"no|not|never|without|zero|empty|absent|except|unlike|"
    r"exclude|excluded|excluding|exclusion|"
    r"remove|removed|removing|"
    r"don't|dont|isn't|isnt|aren't|arent|wasn't|wasnt|weren't|werent|"
    r"shouldn't|shouldnt|won't|wont|cannot|can't|cant"
    r")\b"
)
_NEG_PHRASE_RE = re.compile(
    r"\b(?:"
    r"do not|does not|did not|should not|shall not|must not|may not|"
    r"is not|are not|was not|were not|definitely is not|definitely not|"
    r"empty of|free of|devoid of|absent of|none of"
    r")\b"
)
_CLAUSE_SPLIT_RE = re.compile(
    r"(?<=[.!?;:\n])\s+|(?<=,)\s+(?=(?:and|but|while|whereas|although|though)\b)"
    r"|\s+(?:but|while|whereas|although|though)\s+",
    re.IGNORECASE,
)

# --- Targeted person-intent scanner (finite rules; token indices) -----------
# Named people → city cast short-id. Product @s path uses full ``noah`` id.
_PERSON_NAME_TO_CAST: dict[str, str] = {
    "noah": "n",
}
# Pronouns: subject forms can imply generic cast; possessives modify objects.
_SUBJECT_PRONOUNS = frozenset({"he", "she", "they"})
_OBJECT_PRONOUNS = frozenset({"him", "her", "them"})
_POSSESSIVE_DETERMINERS = frozenset({"his", "her", "hers", "their"})
_PRONOUN_TOKENS = frozenset(
    _SUBJECT_PRONOUNS | _OBJECT_PRONOUNS | _POSSESSIVE_DETERMINERS
)
# Generic collective / role tokens — need explicit presence predicate.
_GENERIC_PERSON_TOKENS = frozenset({
    "resident", "residents", "person", "people", "someone", "somebody",
    "man", "woman", "child", "visitor", "guest", "host", "npc",
})
# Positive presence / life / action verbs for a person.
_PRESENCE_VERBS = frozenset({
    "live", "lives", "lived", "living", "reside", "resides", "resided",
    "stand", "stands", "standing", "walk", "walks", "walking",
    "appear", "appears", "appearing", "present", "presents", "presenting",
    "sit", "sits", "sitting", "work", "works", "working",
    "stay", "stays", "staying", "dwell", "dwells", "dwelling",
})
# Negative status complements / predicates — never positive existential.
_NEGATIVE_STATUS = frozenset({
    "absent", "excluded", "removed", "missing", "gone", "away", "unavailable",
})
# Existential be / container predicates for people|residents.
_EXISTENTIAL_BE = frozenset({"is", "are", "was", "were", "be", "being", "been"})
_CONTAINER_VERBS = frozenset({
    "has", "have", "had", "having",
    "contains", "contain", "containing", "contained",
    "holds", "hold", "holding", "held",
})
# Presence/render verbs whose negation targets person when aimed at name/pronoun.
_RENDER_VERBS = frozenset({
    "include", "includes", "including", "included",
    "show", "shows", "showing", "shown",
    "feature", "features", "featuring", "featured",
    "appear", "appears", "appearing",
    "present", "presents", "presenting",
    "depict", "depicts", "depicting", "depicted",
    "add", "adds", "adding", "added",
    "remove", "removes", "removing", "removed",
    "exclude", "excludes", "excluding", "excluded",
})
_POSITIVE_GROUP_CUES = frozenset({
    "with", "populated", "crowded", "busy", "featuring", "feature", "features",
})
# Depicted / reported media — person inside is not a live scene actor.
_REFERENCE_MEDIA = frozenset({
    "statue", "photo", "photograph", "poster", "portrait", "image", "images",
    "sign", "signs", "screen", "book", "books", "census", "list", "lists",
    "record", "records", "painting", "drawing", "mural", "billboard",
    "plaque", "monument", "sculpture", "figurine", "banner",
})
_REFERENCE_CONNECTORS = frozenset({
    "of", "with", "shows", "show", "showing", "shown",
    "says", "say", "said", "depicts", "depict", "depicting", "depicted",
    "listed", "lists", "list", "mentions", "mention", "mentioned",
    "reads", "read", "reports", "report", "reported",
})
_NEG_SINGLE = frozenset({
    "no", "not", "never", "without", "zero", "empty", "absent", "except",
    "unlike", "don't", "dont", "isn't", "isnt", "aren't", "arent",
    "wasn't", "wasnt", "weren't", "werent", "shouldn't", "shouldnt",
    "won't", "wont", "cannot", "can't", "cant", "nobody", "none",
})
_NEG_MULTI_PREFIX = (
    ("do", "not"), ("does", "not"), ("did", "not"),
    ("should", "not"), ("shall", "not"), ("must", "not"), ("may", "not"),
    ("is", "not"), ("are", "not"), ("was", "not"), ("were", "not"),
)
_FUNCTION_WORDS = frozenset({
    "a", "an", "the", "any", "some", "all", "of", "from", "in", "at", "to",
    "into", "on", "for", "with", "by", "as", "and", "or",
})
_LOCATION_WORDS = frozenset({
    "downtown", "plaza", "city", "town", "here", "there", "home", "hill",
})
# Negation about these nouns does NOT suppress positive person evidence.
# Location words are deliberately NOT in this set — "not downtown" denies
# person presence; object negation is cars/shops/buildings only.
_NONPERSON_OBJECTS = frozenset({
    "car", "cars", "vehicle", "vehicles", "truck", "trucks", "bus", "buses",
    "shop", "shops", "store", "stores", "building", "buildings", "house",
    "houses", "traffic", "noise", "music", "tree", "trees", "road", "roads",
    "street", "streets", "bridge", "bridges", "stream", "streams", "river",
    "rivers", "bike", "bikes", "bicycle", "bicycles", "parking",
    "light", "lights", "furniture", "table", "tables", "chair",
    "chairs", "dog", "dogs", "cat", "cats", "item", "items", "object",
    "objects", "prop", "props", "stall", "stalls", "market", "markets",
    "grid", "lane", "lanes",
})
_WORD_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?", re.IGNORECASE)


def _is_nonperson_noun(w: str) -> bool:
    if w in _NONPERSON_OBJECTS:
        return True
    if w.endswith("s") and w[:-1] in _NONPERSON_OBJECTS:
        return True
    return False


def _is_person_ref_token(w: str) -> bool:
    """True for names, generic people, and person pronouns (not pure possessives alone)."""
    if w in _PERSON_NAME_TO_CAST or w in _GENERIC_PERSON_TOKENS:
        return True
    if w in _SUBJECT_PRONOUNS or w in _OBJECT_PRONOUNS:
        return True
    return False


def _clause_list(t: str) -> list[str]:
    """Split text into clause/sentence units (punctuation + contrastives)."""
    parts = [p.strip() for p in _CLAUSE_SPLIT_RE.split(t or "") if p and p.strip()]
    return parts if parts else ([t.strip()] if (t or "").strip() else [])


def _clause_has_negation(clause: str) -> bool:
    """True when the clause carries exclusion / absence / negation cues."""
    c = clause or ""
    if _NEG_PHRASE_RE.search(c) or _NEG_WORD_RE.search(c):
        return True
    if re.search(r"\b(empty|zero|none|nobody|no[\s-]?one)\b", c):
        return True
    return False


def _token_in_negated_clause(t: str, token: str) -> bool:
    """True when ``token`` shares a clause with negation (place/scenario scope)."""
    tok_re = re.compile(rf"\b{re.escape(token)}\b", re.IGNORECASE)
    if not tok_re.search(t or ""):
        return False
    for clause in _clause_list(t):
        if not tok_re.search(clause):
            continue
        if _clause_has_negation(clause):
            return True
    return False


def _has_negation_around(t: str, *phrases: str) -> bool:
    """True when a place/scenario phrase appears under negation/exclusion scope."""
    for phrase in phrases:
        if not phrase:
            continue
        if " " in phrase or "-" in phrase or "_" in phrase or "." in phrase:
            if phrase not in t:
                continue
            for clause in _clause_list(t):
                if phrase in clause and _clause_has_negation(clause):
                    return True
            for m in re.finditer(re.escape(phrase), t):
                start = max(0, m.start() - 64)
                end = min(len(t), m.end() + 48)
                window = t[start:end]
                if _clause_has_negation(window):
                    return True
            continue
        if _token_in_negated_clause(t, phrase):
            return True
    return False


def _tokenize_tokens(text: str) -> list[tuple[int, int, str]]:
    """Return (start, end, lower_token) spans for word tokens."""
    out: list[tuple[int, int, str]] = []
    for m in _WORD_RE.finditer(text or ""):
        out.append((m.start(), m.end(), m.group(0).lower()))
    return out


def _split_clause_spans(text: str) -> list[tuple[int, int, str]]:
    """Clause spans with character offsets; split on .!?;: and newlines."""
    t = text or ""
    if not t.strip():
        return []
    spans: list[tuple[int, int, str]] = []
    start = 0
    for m in re.finditer(r"[.!?;:\n]+", t):
        end = m.start()
        chunk = t[start:end].strip()
        if chunk:
            # real offsets of stripped chunk
            rel = t[start:end].find(chunk)
            cs = start + max(0, rel)
            spans.append((cs, cs + len(chunk), chunk))
        start = m.end()
    tail = t[start:].strip()
    if tail:
        rel = t[start:].find(tail)
        cs = start + max(0, rel)
        spans.append((cs, cs + len(tail), tail))
    return spans if spans else [(0, len(t), t)]


def _tokens_in_span(
    tokens: list[tuple[int, int, str]], start: int, end: int
) -> list[tuple[int, int, str]]:
    return [tok for tok in tokens if tok[0] >= start and tok[1] <= end]


def _is_neg_at(tokens: list[tuple[int, int, str]], i: int) -> int:
    """If tokens[i] starts a negator, return width in tokens (1 or 2); else 0."""
    if i < 0 or i >= len(tokens):
        return 0
    w = tokens[i][2]
    if i + 1 < len(tokens):
        pair = (w, tokens[i + 1][2])
        if pair in _NEG_MULTI_PREFIX:
            return 2
    if w in _NEG_SINGLE or w in {"excluded", "excluding", "exclude", "exclusion"}:
        return 1
    return 0


def _lookahead_nouns(
    tokens: list[tuple[int, int, str]], start: int, limit: int = 6
) -> list[str]:
    out: list[str] = []
    for j in range(start, min(len(tokens), start + limit)):
        out.append(tokens[j][2])
    return out


def _negation_is_person_targeted(
    tokens: list[tuple[int, int, str]],
    neg_i: int,
    neg_width: int,
    *,
    person_token_indices: set[int],
) -> bool:
    """Negation suppresses cast only when aimed at person/name/pronoun/render.

    Negation of cars/shops/buildings (non-person objects) does not suppress.
    Possessive his/her/their after without/no modifies the following object and
    is NOT a person-exclusion target (``without his car`` keeps Noah/residents).
    Only without/exclude/remove PERSON/people/name/pronoun as direct object, or
    a negative presence/render predicate, suppresses.
    """
    after = neg_i + neg_width
    if after >= len(tokens):
        # Bare trailing never/not after a name is handled via adjacency.
        return True
    window = _lookahead_nouns(tokens, after, 8)

    def _next_content(from_k: int) -> list[str]:
        return [
            window[j]
            for j in range(from_k, len(window))
            if window[j] not in _FUNCTION_WORDS
        ]

    # Direct person / pronoun after negator (optionally after render verb).
    for k, w in enumerate(window):
        if w in _FUNCTION_WORDS:
            continue
        # Possessive determiner + non-person object → object negation only.
        # ``her`` is dual-use: ``without her`` (person) vs ``without her car``.
        if w in _POSSESSIVE_DETERMINERS:
            content = _next_content(k + 1)
            if content and _is_nonperson_noun(content[0]):
                return False
            if w in {"his", "hers", "their"}:
                # Pure possessives are not person direct objects.
                if not content or _is_nonperson_noun(content[0]) or content[0] in _LOCATION_WORDS:
                    return False
                # ``without his people`` still person-targeted.
                if content[0] in _GENERIC_PERSON_TOKENS or content[0] in _PERSON_NAME_TO_CAST:
                    return True
                return False
            # ``her`` without a following non-person noun → object pronoun.
            if w == "her":
                return True
            continue
        if (after + k) in person_token_indices and _is_person_ref_token(w):
            return True
        if w in _PERSON_NAME_TO_CAST or w in _GENERIC_PERSON_TOKENS:
            return True
        if w in _SUBJECT_PRONOUNS or w in _OBJECT_PRONOUNS:
            return True
        if w in _RENDER_VERBS or w in _PRESENCE_VERBS:
            # "do not include him" / "Noah should not appear …"
            rest = window[k + 1 :]
            if any(
                r in _SUBJECT_PRONOUNS
                or r in _OBJECT_PRONOUNS
                or r in _PERSON_NAME_TO_CAST
                or r in _GENERIC_PERSON_TOKENS
                for r in rest
            ):
                return True
            # Render/presence verb negation with a person elsewhere in-clause.
            if person_token_indices:
                return True
            # "excluded from downtown" without explicit object still person-scope
            # when the neg token itself is exclude/remove family.
            if tokens[neg_i][2] in {
                "exclude", "excluded", "excluding", "exclusion",
                "remove", "removed", "removing",
            }:
                return True
            continue
        # Negative status after be/not family (absent/excluded/missing)
        if w in _NEGATIVE_STATUS or w in {"excluded", "removed", "missing", "absent"}:
            return True
        # Location after never/not ("never downtown") → person presence denial.
        # Checked before non-person objects so location is never treated as a
        # non-person direct object that would cancel exclusion.
        if w in _LOCATION_WORDS:
            return True
        if _is_nonperson_noun(w):
            return False
    # "never downtown" / "not present" style with only function/location words
    if any(w in _PRESENCE_VERBS or w in _RENDER_VERBS for w in window):
        return True
    if any(w in _NEGATIVE_STATUS for w in window):
        return True
    if window and all(
        w in _LOCATION_WORDS or w in _FUNCTION_WORDS or _is_nonperson_noun(w)
        for w in window
    ):
        # pure location → person presence denial; pure object → not
        if any(w in _LOCATION_WORDS for w in window) and not any(
            _is_nonperson_noun(w) for w in window if w not in _LOCATION_WORDS
        ):
            return True
        if any(_is_nonperson_noun(w) for w in window):
            return False
        return True
    # Leading exclude/absent/not with person subject earlier in-clause
    neg_tok = tokens[neg_i][2]
    if neg_tok in _NEGATIVE_STATUS or neg_tok in {
        "not", "never", "absent", "excluded", "exclude", "exclusion",
        "removed", "missing", "nobody", "none", "no", "without",
    }:
        if person_token_indices:
            # Person subject before this negator → person-targeted
            if any(pi < neg_i for pi in person_token_indices):
                return True
    return False


def _person_indices_in_clause(words: list[str]) -> set[int]:
    """Local token indices that count as person references for negation scope."""
    out: set[int] = set()
    for i, w in enumerate(words):
        if w in _PERSON_NAME_TO_CAST or w in _GENERIC_PERSON_TOKENS:
            out.add(i)
        elif w in _SUBJECT_PRONOUNS or w in _OBJECT_PRONOUNS:
            out.add(i)
        # Possessives alone are not person-exclusion targets; omit from set.
    return out


def _clause_has_positive_person_predicate(words: list[str], person_local: set[int]) -> bool:
    """True when clause has a positive presence/life/existential/container cue.

    Negative status complements (``is absent`` / ``are excluded``) are never
    positive existential — checked via co-occurring negative status tokens.
    """
    if not words:
        return False
    # Presence / life / action verbs co-clause with a person ref.
    if person_local and any(w in _PRESENCE_VERBS for w in words):
        # "is present" is positive; bare "present" as adjective after person too.
        return True
    # Group cues: crowded/populated/with + people/residents.
    if person_local and any(w in _POSITIVE_GROUP_CUES for w in words):
        return True
    # Existential: there + be + people/residents — not be + absent/excluded.
    has_person = bool(person_local) or any(w in _GENERIC_PERSON_TOKENS for w in words)
    if has_person and any(w in _EXISTENTIAL_BE for w in words):
        if any(w in _NEGATIVE_STATUS or w == "not" for w in words):
            return False
        if "there" in words or person_local:
            return True
    # Container: plaza/place has|contains residents|people.
    if has_person and any(w in _CONTAINER_VERBS for w in words):
        return True
    # Feature/include with person object.
    for i, w in enumerate(words):
        if w in {"featuring", "feature", "features", "include", "includes", "including"}:
            if any(j > i and j in person_local for j in person_local):
                return True
            if any(j < i and j in person_local for j in person_local) and w.startswith("includ"):
                return True
    return False


def _clause_has_person_negation(
    ctoks: list[tuple[int, int, str]], words: list[str]
) -> bool:
    person_local = _person_indices_in_clause(words)
    for i, _w in enumerate(words):
        width = _is_neg_at(ctoks, i)
        if width and _negation_is_person_targeted(
            ctoks, i, width, person_token_indices=person_local
        ):
            return True
    # Subject + copula + negative status (absent/excluded/missing) even when
    # the status token is not classified as a leading negator of an object.
    for i, w in enumerate(words):
        if i not in person_local:
            continue
        if _mention_has_negative_subject_predicate(ctoks, i):
            return True
    return False


def _mention_is_depicted_or_reported(
    ctoks: list[tuple[int, int, str]], li: int
) -> bool:
    """Person inside a depicted/reported NP or reported clause is not live cast.

    Patterns:
    * media + of/with + person (statue of Noah, poster with Noah)
    * container has media of person (plaza has a statue of Noah)
    * media + says/shows/depicts + person clause (sign says he lives)
    * census/list/record + person + listed / listed near person
    """
    words = [t[2] for t in ctoks]
    n = len(words)
    if li < 0 or li >= n:
        return False
    # Look left for media noun + connector (of/with) immediately before person.
    for j in range(max(0, li - 6), li):
        if words[j] in _REFERENCE_MEDIA:
            between = words[j + 1 : li]
            # statue of Noah / photograph of Noah / poster with Noah
            if any(b in {"of", "with"} for b in between):
                # Ensure no live container person object pattern overrode:
                # only the media chain matters when media is the head.
                return True
            # sign says he / census has residents listed
            if any(b in _REFERENCE_CONNECTORS for b in between):
                return True
            # A census has residents — media subject + container + person object
            # with listed nearby, or media subject governing person.
            if words[j] in {"census", "list", "lists", "record", "records", "book", "books", "sign", "signs", "screen"}:
                after = words[li + 1 : min(n, li + 4)]
                if "listed" in after or "listed" in between or any(
                    b in _REFERENCE_CONNECTORS for b in between
                ):
                    return True
                # "census has residents listed" — listed after person
                if any(w in _CONTAINER_VERBS for w in between) and (
                    "listed" in after or "listed" in words[j:li]
                ):
                    return True
                if any(w in _CONTAINER_VERBS for w in between) and words[j] in {
                    "census", "list", "lists", "record", "records",
                }:
                    # census/list/record has residents → listed inventory, not live
                    return True
    # Person followed by listed (residents listed)
    if li + 1 < n and words[li + 1] == "listed":
        return True
    # Reported speech/show verbs before person without requiring media token
    # when explicit say/depicts chain: "says he lives"
    for j in range(max(0, li - 4), li):
        if words[j] in {"says", "say", "said", "depicts", "depict", "shows", "show"}:
            # Only if a reference media noun is nearby left of the verb
            left = words[max(0, j - 4) : j]
            if any(w in _REFERENCE_MEDIA for w in left):
                return True
    return False


def _mention_is_negated_object(
    ctoks: list[tuple[int, int, str]], li: int
) -> bool:
    """True when this person occurrence is the direct object of without/no/exclude."""
    words = [t[2] for t in ctoks]
    if li <= 0 or li >= len(words):
        return False
    # Scan left for nearest negator that targets this token as person object.
    for j in range(li - 1, max(-1, li - 8), -1):
        width = _is_neg_at(ctoks, j)
        if not width:
            # exclude/remove family as verbs targeting following person
            if words[j] in {
                "exclude", "excluded", "excluding", "exclusion",
                "remove", "removed", "removing",
            }:
                # person after this verb
                between = words[j + 1 : li]
                if all(
                    b in _FUNCTION_WORDS or b in _LOCATION_WORDS or b == "from"
                    for b in between
                ):
                    return True
            continue
        # Negator at j with width; object window starts at j+width
        after = j + width
        if after > li:
            continue
        if after == li:
            return True
        window = words[after:li + 1]
        # Possessive + nonperson between neg and something else — not this person
        # unless this person token is the direct object.
        # ``without his car`` — person not object
        # ``without Noah`` / ``no residents`` / ``without him`` — person is object
        content = [w for w in words[after:li] if w not in _FUNCTION_WORDS]
        if content and content[0] in _POSSESSIVE_DETERMINERS:
            rest = [w for w in words[after:li] if w not in _FUNCTION_WORDS and w not in _POSSESSIVE_DETERMINERS]
            if rest and _is_nonperson_noun(rest[0]):
                return False
        # If only function words / possessives between neg and this person → object
        if all(
            w in _FUNCTION_WORDS
            or w in _POSSESSIVE_DETERMINERS
            or w in _LOCATION_WORDS
            or w == "from"
            for w in words[after:li]
        ):
            # But "without his car" already handled; bare person object:
            return True
        # ``do not include him`` — render verb then person
        if any(w in _RENDER_VERBS for w in words[after:li]):
            return True
        # First content after neg is this person (li)
        first_content_i = None
        for k in range(after, li + 1):
            if words[k] not in _FUNCTION_WORDS:
                first_content_i = k
                break
        if first_content_i == li:
            return True
        # First content is another person — that other is the object, not us
        if first_content_i is not None and first_content_i < li:
            if _is_person_ref_token(words[first_content_i]):
                return False
            if _is_nonperson_noun(words[first_content_i]):
                return False
    return False


def _mention_has_negative_subject_predicate(
    ctoks: list[tuple[int, int, str]], li: int
) -> bool:
    """Subject occurrence governs is/are absent|not|excluded|removed|missing.

    Location complements do not turn exclusion into non-person object negation.
    """
    words = [t[2] for t in ctoks]
    n = len(words)
    if li < 0 or li >= n:
        return False
    # Look right for copula + negative status / not
    j = li + 1
    # skip function words between subject and predicate (rare)
    while j < n and words[j] in _FUNCTION_WORDS:
        j += 1
    if j >= n:
        return False
    # Multi-word "is not" / "are not"
    if j + 1 < n and (words[j], words[j + 1]) in _NEG_MULTI_PREFIX:
        return True
    if words[j] in _EXISTENTIAL_BE:
        k = j + 1
        while k < n and words[k] in _FUNCTION_WORDS:
            k += 1
        if k < n and (
            words[k] in _NEGATIVE_STATUS
            or words[k] == "not"
            or words[k] in {"excluded", "removed", "missing", "absent"}
        ):
            return True
        # "is excluded downtown" — excluded may be past participle after be
        if k < n and words[k] in {
            "excluded", "removed", "missing", "absent", "gone",
        }:
            return True
    # Bare "excluded" / "absent" as predicate without explicit be (rare)
    if words[j] in _NEGATIVE_STATUS or words[j] in {
        "excluded", "exclude", "excluding",
    }:
        return True
    # "should not appear" / "do not live" after subject
    width = _is_neg_at(ctoks, j)
    if width and j + width < n:
        rest = words[j + width : j + width + 3]
        if any(r in _PRESENCE_VERBS or r in _RENDER_VERBS for r in rest):
            return True
        if rest and rest[0] in _LOCATION_WORDS:
            return True
    return False


def _mention_has_positive_subject_predicate(
    ctoks: list[tuple[int, int, str]], li: int
) -> bool:
    """Subject occurrence immediately governs a live presence/action predicate."""
    words = [t[2] for t in ctoks]
    n = len(words)
    if li < 0 or li >= n:
        return False
    j = li + 1
    while j < n and words[j] in _FUNCTION_WORDS:
        j += 1
    if j >= n:
        return False
    # Negative subject predicate wins — never positive.
    if _mention_has_negative_subject_predicate(ctoks, li):
        return False
    # Noah lives / residents live / He lives
    if words[j] in _PRESENCE_VERBS:
        return True
    # Noah is present (positive status) — not is absent
    if words[j] in _EXISTENTIAL_BE:
        k = j + 1
        while k < n and words[k] in _FUNCTION_WORDS:
            k += 1
        if k < n and words[k] in _PRESENCE_VERBS:
            return True
        # "are downtown" with person subject and no negative — weak location
        # presence only when not a bare name without clear presence verb.
        # Require explicit presence or "present"; bare "is downtown" is positive
        # location copula for live subject (product: people are downtown).
        if k < n and words[k] in _LOCATION_WORDS:
            return True
        # trailing end after be with only location already handled
        if k >= n:
            return False
    return False


def _mention_is_existential_or_container_object(
    ctoks: list[tuple[int, int, str]], li: int
) -> bool:
    """Existential there-are people; container has/contains residents (live).

    ``plaza has a statue of Noah`` is NOT live — depicted check runs first.
    """
    words = [t[2] for t in ctoks]
    n = len(words)
    if li < 0 or li >= n:
        return False
    # Existential: there + be + ... + this person token
    for j in range(0, li):
        if words[j] == "there" and j + 1 < n and words[j + 1] in _EXISTENTIAL_BE:
            between = words[j + 2 : li]
            if all(
                b in _FUNCTION_WORDS or b in _LOCATION_WORDS or _is_nonperson_noun(b)
                for b in between
            ) or not between:
                return True
            if all(b in _FUNCTION_WORDS for b in between):
                return True
            # there are people — person is first content after be
            content = [b for b in between if b not in _FUNCTION_WORDS]
            if not content:
                return True
    # Container: has/contains/holds + this person as direct object
    for j in range(max(0, li - 6), li):
        if words[j] not in _CONTAINER_VERBS:
            continue
        between = words[j + 1 : li]
        # Skip if media noun in between (has a statue of …)
        if any(b in _REFERENCE_MEDIA for b in between):
            continue
        if all(
            b in _FUNCTION_WORDS or b in _LOCATION_WORDS
            for b in between
        ):
            return True
        content = [b for b in between if b not in _FUNCTION_WORDS]
        if not content:
            return True
        # "has residents" — person is first content
        if content and content[0] == words[li]:
            return True
    # Group cues: crowded/populated/with + people
    for j in range(max(0, li - 5), li):
        if words[j] in _POSITIVE_GROUP_CUES:
            between = words[j + 1 : li]
            if all(b in _FUNCTION_WORDS for b in between):
                return True
        if words[j] in {"featuring", "feature", "features", "include", "includes", "including"}:
            between = words[j + 1 : li]
            if all(b in _FUNCTION_WORDS for b in between):
                return True
    return False


def _classify_mention_occurrence(
    ctoks: list[tuple[int, int, str]],
    li: int,
    kind: str,
) -> str:
    """Classify one person-mention occurrence: positive|negative|reference|none.

    Per-occurrence intent — not clause-global flags. A live-positive subject is
    not cancelled by excluding a different occurrence/group in the same clause.
    """
    if _mention_is_depicted_or_reported(ctoks, li):
        return "reference"
    if _mention_is_negated_object(ctoks, li):
        return "negative"
    if kind in {"name", "generic", "subject_pronoun"}:
        if _mention_has_negative_subject_predicate(ctoks, li):
            return "negative"
        if _mention_has_positive_subject_predicate(ctoks, li):
            return "positive"
    # Object pronouns are positive only via rare passives; default none/neg handled
    if _mention_is_existential_or_container_object(ctoks, li):
        # Guard: still not positive if subject of negative status somehow missed
        if _mention_has_negative_subject_predicate(ctoks, li):
            return "negative"
        return "positive"
    return "none"


def _targeted_person_intent(text: str) -> Optional[str]:
    """Deterministic per-occurrence person intent → cast id or None.

    Single tested path for person cast decisions (fail closed):

    * Tokenize each person mention (name, subject pronoun, group people/residents).
      Classify **that occurrence** as positive / negative / reference / none using
      local predicate and direct-object structure — not clause-global flags.
    * Overall cast exists if **at least one** occurrence is live-positive.
      Excluding another occurrence or group does **not** cancel a live subject
      (``No residents, Noah lives downtown`` → Noah; ``without him`` leaves Noah).
    * Negative subject predicates (``is/are absent|not|excluded|removed|missing``)
      never count as positive existential. Location words do not make exclusion
      a non-person object.
    * Depicted/reported mentions (statue/photo/poster/sign/census + of/with/says/
      listed) are not live cast.
    * Name context carries across adjacent punctuation for positive continuations
      and exclusions (``Noah: lives downtown``; ``Noah? Never``).
    * Bare name/people without presence predicate → no cast. Ambiguous → fail closed.
    """
    raw = (text or "").lower().strip()
    if not raw:
        return None
    tokens = _tokenize_tokens(raw)
    if not tokens:
        return None
    clauses = _split_clause_spans(raw)
    if not clauses:
        return None

    clause_toks: list[list[tuple[int, int, str]]] = []
    # mentions: (clause_idx, local_tok_idx, kind, cast_id|None)
    mentions: list[tuple[int, int, str, Optional[str]]] = []
    for ci, (cs, ce, _ct) in enumerate(clauses):
        ctoks = _tokens_in_span(tokens, cs, ce)
        clause_toks.append(ctoks)
        for li, (_s, _e, w) in enumerate(ctoks):
            if w in _PERSON_NAME_TO_CAST:
                mentions.append((ci, li, "name", _PERSON_NAME_TO_CAST[w]))
            elif w in _GENERIC_PERSON_TOKENS:
                mentions.append((ci, li, "generic", "h"))
            elif w in _SUBJECT_PRONOUNS:
                mentions.append((ci, li, "subject_pronoun", None))
            elif w in _OBJECT_PRONOUNS:
                mentions.append((ci, li, "object_pronoun", None))

    if not mentions:
        return None

    name_by_clause: dict[int, str] = {}
    for ci, _li, kind, cast_id in mentions:
        if kind == "name" and cast_id:
            name_by_clause[ci] = cast_id

    def _resolve_cast(ci: int, kind: str, cast_id: Optional[str]) -> Optional[str]:
        if cast_id:
            return cast_id
        if kind not in {"subject_pronoun", "object_pronoun"}:
            return None
        for j in range(ci - 1, -1, -1):
            if j in name_by_clause:
                return name_by_clause[j]
        for j in range(ci + 1, len(clauses)):
            if j in name_by_clause:
                return name_by_clause[j]
        if kind == "subject_pronoun":
            return "h"
        # Object pronoun without name context → generic person slot for exclusion
        # tracking only; not a cast id unless also positive (rare).
        if kind == "object_pronoun":
            return "h"
        return None

    # Per-occurrence labels: live-positive cast ids (exclusion of other
    # occurrences never removes these).
    live_positive: set[str] = set()
    # Occurrences that are purely negative with no separate live-positive
    # for that id are used only when we need fail-closed for single-mention
    # exclusion briefs — live_positive already handles mixed targets.
    any_negative_only: set[str] = set()

    for ci, li, kind, cast_id in mentions:
        resolved = _resolve_cast(ci, kind, cast_id)
        if not resolved:
            continue
        ctoks = clause_toks[ci]
        label = _classify_mention_occurrence(ctoks, li, kind)
        if label == "positive":
            live_positive.add(resolved)
        elif label == "negative":
            any_negative_only.add(resolved)
        # reference / none → no cast contribution

    # Adjacent-clause exclusion / positive continuations for name-led fragments.
    # "Noah? Never downtown." / "Noah: lives downtown" / "Noah. Do not include him"
    for ci, ctoks in enumerate(clause_toks):
        words = [t[2] for t in ctoks]
        if not words:
            continue
        name_ids = [
            _PERSON_NAME_TO_CAST[w] for w in words if w in _PERSON_NAME_TO_CAST
        ]
        content = [w for w in words if w not in _FUNCTION_WORDS]
        short_name_clause = bool(name_ids) and len(content) <= 2

        # Exclusion continuation from adjacent clause onto name
        if _clause_has_person_negation(ctoks, words):
            for adj in (ci - 1, ci + 1):
                if adj < 0 or adj >= len(clauses):
                    continue
                for w in (t[2] for t in clause_toks[adj]):
                    if w in _PERSON_NAME_TO_CAST:
                        any_negative_only.add(_PERSON_NAME_TO_CAST[w])
            # Pronoun exclusion clause binds adjacent name
            if not name_ids and any(
                w in _OBJECT_PRONOUNS or w in _SUBJECT_PRONOUNS for w in words
            ):
                for adj in (ci - 1, ci + 1):
                    if adj < 0 or adj >= len(clauses):
                        continue
                    for w in (t[2] for t in clause_toks[adj]):
                        if w in _PERSON_NAME_TO_CAST:
                            any_negative_only.add(_PERSON_NAME_TO_CAST[w])

        if not short_name_clause or ci + 1 >= len(clause_toks):
            continue
        ntoks = clause_toks[ci + 1]
        nwords = [t[2] for t in ntoks]
        # Exclusion: "Noah? Never downtown"
        if _clause_has_person_negation(ntoks, nwords):
            for cid in name_ids:
                any_negative_only.add(cid)
            continue
        # Positive continuation: treat carried name as subject of next predicate
        # Build synthetic classification against next-clause tokens with name
        # inserted as leading subject when the next clause lacks the name.
        if any(
            w in _PRESENCE_VERBS
            or w in _EXISTENTIAL_BE
            or w in _CONTAINER_VERBS
            or w in _RENDER_VERBS
            or w in _POSITIVE_GROUP_CUES
            for w in nwords
        ):
            # Negative status in continuation → not positive
            if _clause_has_person_negation(ntoks, nwords):
                for cid in name_ids:
                    any_negative_only.add(cid)
            elif any(w in _NEGATIVE_STATUS for w in nwords):
                for cid in name_ids:
                    any_negative_only.add(cid)
            else:
                # "lives downtown" / "Present downtown" / "is present"
                if any(w in _PRESENCE_VERBS for w in nwords) or (
                    any(w in _EXISTENTIAL_BE for w in nwords)
                    and not any(w in _NEGATIVE_STATUS or w == "not" for w in nwords)
                ):
                    for cid in name_ids:
                        live_positive.add(cid)

    # Same-clause name with only adjacent exclusion already handled.
    # Live positive wins even if the same cast id was also excluded as a
    # different occurrence (subject lives + without him → still cast).
    if not live_positive:
        return None
    # Prefer named cast over generic host id.
    if "n" in live_positive:
        return "n"
    if "h" in live_positive:
        return "h"
    return next(iter(sorted(live_positive)))


def _explicit_positive_person(t: str) -> Optional[str]:
    """Return cast id only for targeted positive person presence (no cast otherwise)."""
    return _targeted_person_intent(t)


def _is_named_or_quoted_reference(t: str, *phrases: str) -> bool:
    """True when twin-stream appears only as title/sign/quote/name mention."""
    for phrase in phrases:
        if phrase not in t:
            continue
        for m in re.finditer(re.escape(phrase), t):
            start = max(0, m.start() - 40)
            end = min(len(t), m.end() + 40)
            window = t[start:end]
            if re.search(
                r"\b(sign|title|named|called|quote|quoted|book|movie|film|"
                r"episode|chapter|label|poster|menu)\b",
                window,
            ):
                return True
            # Quoted / code-fenced mention
            if re.search(r"['\"`].{0,40}" + re.escape(phrase), t) or re.search(
                re.escape(phrase) + r".{0,40}['\"`]", t
            ):
                return True
    return False


def _explicit_two_count(t: str, singular: str, plural: str) -> bool:
    """Require explicit two/twin/N=2 for a noun — bare plurals do not qualify."""
    if re.search(rf"\b(two|twin|2)\s+{re.escape(plural)}\b", t):
        return True
    if re.search(rf"\b(two|twin|2)\s+{re.escape(singular)}\b", t):
        return True
    # two distinct mentions of the singular token with a numeral cue nearby
    if t.count(singular) >= 2 and re.search(r"\b(two|twin|both|pair)\b", t):
        return True
    return False


def _twin_stream_scenario_match(t: str) -> bool:
    """Full positive conjunction or trusted structured id only.

    Accepts:
    * structured scenario id from trusted code (plate.twin_stream_town@1 / @1)
    * full positive conjunction of:
      - explicit two streams
      - explicit two bridges
      - explicit east town with barber + grocery + drive-through
      - explicit west dojo with courtyard/practice rooms
      - explicit Noah + hill/home (optional person; plate still matches without
        inventing a cast when only the layout conjunction is complete)

    Rejects:
    * bare plural "streams" without explicit two/twin
    * generic town without east-town business triad
    * negated phrases ("not a twin stream town")
    * named/quoted/sign/title references only
    """
    # Negation / named-reference guards first.
    id_phrases = (
        "plate.twin_stream_town@1",
        "plate.twin_stream_town",
        "twin_stream_town@1",
    )
    prose_names = (
        "twin stream town", "twin-stream town", "twin_stream_town",
        "twin-stream-town", "twin stream plate", "twin-stream scenario",
        "twin stream scenario",
    )
    if _has_negation_around(t, *id_phrases, *prose_names, "twin-stream", "twin stream"):
        return False
    if _is_named_or_quoted_reference(t, *prose_names, "twin-stream", "twin stream"):
        return False

    # Trusted structured scenario identifier (code, not free prose nickname).
    if any(k in t for k in id_phrases) or re.search(
        r"\bplate\.twin_stream_town(?:@\d+)?\b", t
    ):
        return True

    two_streams = _explicit_two_count(t, "stream", "streams")
    two_bridges = _explicit_two_count(t, "bridge", "bridges")
    east_town = "east town" in t or "east-town" in t
    barber = "barber" in t
    grocery = "grocery" in t
    drive = any(k in t for k in (
        "drive-through", "drive through", "drive-thru", "drivethru",
    ))
    east_businesses = barber and grocery and drive and east_town
    west_dojo = (
        ("dojo" in t)
        and ("west" in t or "west-side" in t or "west side" in t)
        and ("courtyard" in t)
        and ("practice" in t or "practice room" in t or "practice rooms" in t)
    )
    noah_hill_home = (
        "noah" in t
        and ("hill" in t)
        and ("home" in t or "house" in t or "lives" in t or "lived" in t)
    )
    # Full layout without requiring Noah: two streams + two bridges + east
    # business triad + west dojo courtyard/practice.
    full_layout = (
        two_streams and two_bridges and east_businesses and west_dojo
    )
    # Product Noah brief: Noah+hill/home plus the same full layout cues.
    noah_full = noah_hill_home and two_streams and two_bridges and (
        east_businesses or (east_town and barber and grocery and drive)
    ) and west_dojo
    return bool(full_layout or noah_full)


def mock_emit(brief: str) -> str:
    """Deterministic offline encoder — keyword → locked micro packs.

    Order is specificity-first so nested keywords do not demote:
    twin-stream product scenario (strong conjunction only) → lantern quarter →
    regional valley → generic town/city → suburb/apartment/room kits.
    """
    t = (brief or "").lower()
    person_id = _explicit_positive_person(t)

    # 1) Product twin-stream / Noah hill-home scenario (conservative).
    # Never invent &h / generic residents. Explicit Noah → cast+focus; else bare @s.
    if _twin_stream_scenario_match(t):
        # Cast only on targeted positive Noah (person-intent scanner; not generic negation).
        if re.search(r"\bnoah\b", t) and _targeted_person_intent(t) == "n":
            return "!mc1 @s &noah@room_hill_home:c ^f>noah"
        return "!mc1 @s"

    # 2) Explicit lantern-quarter prose (before generic city/market collapse).
    lanternish = (
        "lantern quarter" in t
        or "lantern-quarter" in t
        or (
            "lantern" in t
            and any(k in t for k in ("quarter", "market street", "inn", "tea house", "teahouse"))
            and not any(k in t for k in (
                "64 km", "48 km", "km by", "river-valley", "river valley",
                "flood-safe", "flood safe",
            ))
        )
        or ("market street" in t and "lantern" in t)
    )
    if lanternish:
        return "!mc1 @q"

    # 3) Explicit regional scale / rich valley — before city amenity keywords
    # that often appear nested inside valley briefs.
    if any(k in t for k in (
        "valley", "terrain", "region", "64 km", "48 km",
        "km by", "flood-safe", "flood safe", "river-valley", "river valley",
    )):
        return "!mc1 @v"

    # 4) Generic town / city amenities (generic city plate — not twin-stream).
    # Place-only briefs (dojo courtyard, plaza, market) → bare @c. Cast only
    # when a person/name is explicitly and positively present.
    townish = any(k in t for k in (
        "plaza", "downtown", "urban", "district", "grid",
        "hair cut", "haircut", "town", "shop", "store", "market",
        "dojo", "grocery", "barber", "drive-through", "drive through",
        "drive-thru", "drivethru",
    ))
    if townish or any(k in t for k in ("city",)):
        if person_id is not None:
            # Unrelated Noah downtown / explicit resident → city market, never @s.
            return f"!mc1 @c &{person_id}@room_market:c ^f>{person_id}"
        return "!mc1 @c"

    # 5) Rivers/bridges alone (no town) → valley plate.
    if any(k in t for k in ("river", "stream", "bridge", "mountain", "hill")):
        if person_id is not None:
            return f"!mc1 @c &{person_id}@room_market:c ^f>{person_id}"
        return "!mc1 @v"

    if any(k in t for k in ("suburb", "neighborhood", "driveway", "garage")):
        return "!mc1 @u"
    if any(k in t for k in ("apartment", "walk-up", "walkup", "courtyard")):
        return "!mc1 @a"
    if any(k in t for k in ("farm", "barn", "rural", "countryside")):
        return "!mc1 @f"
    if any(k in t for k in ("kitchen",)):
        return "!mc1 @k"
    if any(k in t for k in ("office", "desk")):
        return "!mc1 @o"
    if any(k in t for k in ("bath", "toilet")):
        return "!mc1 @b"
    # tea + cast
    if any(k in t for k in ("tea", "tatami", "shoji", "ceremony")):
        if any(k in t for k in ("guest", "host", "sit", "talk", "conversation", "two")):
            return (
                "!mc1 @t "
                "&h@tt:w(i,j) &g@tt:e(i,m) ^f>g"
            )
        return "!mc1 @t"
    if any(k in t for k in ("studio", "blank room", "empty room")):
        return "!mc1 @r:studio(8,6,3) +t:desk@0,0 +c:seat@desk:n ^g"
    # default: modest tea room — but positive person intent still emits cast
    # (e.g. "Noah is present", "There are people without a host").
    if person_id is not None:
        return f"!mc1 @c &{person_id}@room_market:c ^f>{person_id}"
    return "!mc1 @t"


def build_encoder_messages(
    brief: str,
    *,
    include_catalog: bool = True,
    include_micro: bool = True,
) -> tuple[str, str]:
    """System (cached form language) + user (brief only) for the form agent."""
    from . import form_agent

    cached = form_agent.cached_system_prompt(
        include_catalog=include_catalog,
        include_micro=include_micro,
    )
    return cached["system"], form_agent.user_message(brief)


def _compile_form(form: str) -> dict[str, Any]:
    """Parse + compile; raises WorldFormError on any failure."""
    return worldform.compile_text(form)


def _try_accept(form: Optional[str]) -> tuple[Optional[str], Optional[dict[str, Any]], Optional[Exception]]:
    if not form:
        return None, None, None
    try:
        compiled = _compile_form(form)
        return form, compiled, None
    except Exception as exc:  # noqa: BLE001 — surface as compile failure
        return form, None, exc


def _mechanical_repair_form(form: str, err: Optional[Exception] = None) -> Optional[str]:
    """Deterministic repair when the model invents placement ids (hill, dojo…).

    Twin-stream (@s) invents resolve to room_hill_home; generic city stories
    still map onto room_market. Invalid anchors fail closed when unrepairable.
    """
    src = _normalize_worldform_source(form or "")
    if not src or not worldform.is_worldform_candidate(src):
        return None
    msg = str(err or "").lower()
    twin = bool(re.search(r"@s\b", src))
    # Regional plate + cast often invents terrain ids; prefer city for town stories
    # unless the form already selected the twin-stream plate.
    if re.search(r"@v\b", src) and re.search(r"&", src) and not twin:
        src = re.sub(r"@v\b", "@c", src)
    multi_site = bool(re.search(r"@(c|q|s|v|a|u)\b", src))
    if twin:
        default_room = "room_hill_home"
    elif multi_site:
        default_room = "room_market"
    else:
        # Single room kits use default instance id "room"
        default_room = "room"
    # Rewrite cast/static placements that are not known furniture/room tokens.
    known = {
        "room", "room_market", "room_tea", "room_tea_kit", "room_tea_hall",
        "room_inn_lobby", "room_inn_bed", "room_shop", "room_off_a",
        "room_hill_home", "room_dojo_courtyard", "room_dojo_practice_a",
        "room_dojo_practice_b", "room_barbershop", "room_grocery",
        "room_drive_through",
        "tea_table", "desk", "lounge", "tatami", "host_seat", "guest_seat",
        "counter_n", "stall_a", "stall_b", "sofa", "bed",
        # room-qualified dojo mats (never bare practice_mat — ambiguous)
        "room_dojo_practice_a_practice_mat",
        "room_dojo_practice_b_practice_mat",
    }

    def _fix_static_tok(tok: str) -> str:
        """Bare ``+alias`` / ``+alias(w,d,h)`` → place at origin."""
        if not tok.startswith("+") or "@" in tok:
            return tok
        m = re.match(r"\+([A-Za-z0-9][\w.-]*)(\([^)]*\))?$", tok)
        if not m:
            return tok
        return f"+{m.group(1)}@0,0{m.group(2) or ''}"

    # First pass: ensure statics have placements (needed to know instance stems).
    parts0 = [_fix_static_tok(p) if p.startswith("+") else p for p in src.split()]
    src = " ".join(parts0)

    # Collect authored static instance ids so cast can anchor to them.
    static_ids: list[str] = []
    static_idx = 1
    for tok in src.split():
        if not tok.startswith("+") or "@" not in tok:
            continue
        head = tok[1:].split("@", 1)[0]
        # +alias:id or +alias
        if ":" in head:
            static_ids.append(head.split(":", 1)[1])
            static_idx += 1
            continue
        alias = re.split(r"[\(]", head)[0]
        try:
            preset_id = worldform._resolve_alias("static", alias, tok)  # noqa: SLF001
            stem = worldform._default_instance_id_stem("static", preset_id)  # noqa: SLF001
            static_ids.append(f"{stem}_{static_idx}")
        except Exception:
            static_ids.append(alias)
        static_idx += 1

    def _fix_actor_tok(tok: str) -> str:
        if not tok.startswith("&"):
            return tok
        if "@" not in tok:
            # bare cast → origin
            who = tok[1:] or "h"
            return f"&{who}@0,0"
        left, place = tok.split("@", 1)
        # Numeric point placement already honest
        if re.match(r"-?[\d.]+,-?[\d.]+", place):
            return tok
        # place may be ref:side:off(args) or ref(args)
        m = re.match(
            r"([A-Za-z_][\w.]*)(?::([nsewc])(?::([\d.]+))?)?(.*)$",
            place,
        )
        if not m:
            return f"{left}@0,0"
        ref, side, off, rest = m.group(1), m.group(2), m.group(3), m.group(4) or ""
        if ref in known or ref.startswith("room_") or ref in static_ids:
            return tok
        # invented id (hill, home, dojo, plaza…) → scenario default room
        if twin and ref in {"hill", "home", "hill_home", "noah_home", "house"}:
            return f"{left}@room_hill_home:c{rest}"
        # Prefer first authored static instance id (door_1 / desk_1 / …)
        if static_ids:
            return f"{left}@{static_ids[0]}:c{rest}"
        # Last resort: world point at origin (always valid in a room)
        return f"{left}@0,0{rest}"

    parts = src.split()
    fixed: list[str] = []
    for p in parts:
        if p.startswith("&"):
            fixed.append(_fix_actor_tok(p))
        else:
            fixed.append(p)
    out = " ".join(fixed)
    # Exactly one @ scene: keep the first scene token, drop extras.
    scene_toks = [p for p in out.split() if p.startswith("@")]
    if len(scene_toks) > 1 or "exactly one" in msg or "mcg-e-root-001" in msg:
        if scene_toks:
            keep = scene_toks[0]
            head = []
            rest = []
            for p in out.split():
                if p.startswith("!mc1"):
                    head.append(p)
                elif p.startswith("@"):
                    if p == keep and keep not in head:
                        head.append(p)
                else:
                    rest.append(p)
            out = " ".join(head + rest)

    # Bounds overflows: force a larger studio envelope for freeform mesh dumps
    if "bounds" in msg or "mcg-e-bounds" in msg:
        if not re.search(r"@r:studio\b", out):
            out2 = re.sub(
                r"@(workshop|g|o|k|t|loft|warehouse|garage|r)\b",
                "@r:studio(28,28,8)",
                out,
                count=1,
            )
            if out2 != out:
                out = out2
            else:
                # No known phase to replace — inject studio after header
                out = re.sub(
                    r"^(!mc1(?::\d+)?)\s+",
                    r"\1 @r:studio(28,28,8) ",
                    out,
                    count=1,
                )
    if twin:
        # Never invent/keep generic &h/&n residents on @s. Explicit Noah only;
        # other named casts keep their id; otherwise drop cast to bare @s.
        has_noah = bool(
            re.search(r"\bnoah\b", out, re.I) or re.search(r"&noah\b", out, re.I)
        )
        cast_ids = re.findall(r"&([A-Za-z_][\w]*)", out)
        generic_only = cast_ids and all(c.lower() in {"h", "n"} for c in cast_ids)
        named_other = [
            c for c in cast_ids if c.lower() not in {"h", "n", "noah"}
        ]
        if has_noah:
            out = "!mc1 @s &noah@room_hill_home:c ^f>noah"
        elif named_other:
            who = named_other[0]
            # Ensure placement is the product leaf
            out = re.sub(
                r"&" + re.escape(who) + r"@[^\s]+",
                f"&{who}@room_hill_home:c",
                out,
            )
            if f"^f>{who}" not in out:
                out = out.rstrip() + f" ^f>{who}"
        elif generic_only or (
            ("unknown placement" in msg or "mcg-e-ref-001" in msg)
            and not cast_ids
        ):
            out = "!mc1 @s"
        elif not cast_ids and ("unknown placement" in msg or "mcg-e-ref-001" in msg):
            out = "!mc1 @s"
    if out == _normalize_worldform_source(form):
        # Known placement errors: drop to bare plate — never invent &h/unnamed cast.
        if "unknown placement" in msg or "mcg-e-ref-001" in msg:
            if twin:
                return "!mc1 @s"
            return "!mc1 @c"
        return None
    return out


def _mock_policy_guard(*, allow_mock: bool, use_provider: str) -> None:
    """Fail closed when mock is requested/resolved but policy forbids it."""
    from . import llm_policy

    if use_provider != "mock":
        return
    if not allow_mock:
        raise RuntimeError(
            "form_emit resolved to provider=mock but allow_mock=False. "
            "Pass an explicit live provider or set allow_mock=True / MAPCOG_ALLOW_MOCK=1."
        )
    llm_policy.assert_live_or_mock_ok("mock", role="form_emit")


def emit_worldform(
    brief: str,
    *,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    include_catalog: bool = True,
    allow_mock: bool = True,
    repair: bool = True,
) -> dict[str, Any]:
    """Emit and validate a WorldForm program from a natural-language brief.

    Returns dict with keys: form, plan, hashes, provider, model, raw, repaired.

    Acceptance requires full extract → parse → compile. Syntax/semantic failures
    attempt one repair pass (live providers only); otherwise fail closed.
    Mock output is still compiled before acceptance.
    """
    from . import agent as agent_mod
    from . import llm_policy

    brief = (brief or "").strip()
    if not brief:
        raise ValueError("brief is required")

    # resolve provider
    agent_mod.load_env_file()
    use_provider = (provider or "").lower() or None
    if use_provider is None:
        # prefer live when keyed
        st = llm_policy.llm_status()
        keys = st.get("keys_present") or {}
        if keys.get("xai"):
            use_provider = "xai"
        elif keys.get("deepseek"):
            use_provider = "deepseek"
        elif keys.get("openai"):
            use_provider = "openai"
        elif allow_mock and llm_policy.allow_mock():
            use_provider = "mock"
        else:
            # no key and mock forbidden → still attempt xai so the live path
            # fails with a clear key error rather than silent mock
            if allow_mock:
                use_provider = "mock"
            else:
                use_provider = "xai"

    # Explicit mock must still respect allow_mock + environment policy.
    if use_provider == "mock":
        _mock_policy_guard(allow_mock=allow_mock, use_provider="mock")

    raw = ""
    form: Optional[str] = None
    compiled: Optional[dict[str, Any]] = None
    repaired = False
    model_name = model or ""
    last_error: Optional[Exception] = None

    if use_provider == "mock":
        form = mock_emit(brief)
        raw = form
        model_name = "mock-keyword-encoder"
        form, compiled, last_error = _try_accept(form)
        if compiled is None:
            raise worldform.WorldFormError(
                "MCG-E-EMIT-002",
                f"mock encoder produced a non-compiling form: {last_error}",
                statement=(form or "")[:200],
            )
    else:
        llm_policy.assert_live_or_mock_ok(use_provider, role="form_emit")
        ag = agent_mod.ScopeAgent(provider=use_provider, model=model)
        model_name = ag.model
        system, user = build_encoder_messages(
            brief, include_catalog=include_catalog, include_micro=True,
        )
        raw = ag._complete(user, sysprompt=system)
        form = extract_worldform(raw)
        form, compiled, last_error = _try_accept(form)

        # Repair when extract fails OR extracted form fails compile/semantics.
        if compiled is None and repair:
            prior = (raw or "")[:800]
            err_note = f"{type(last_error).__name__}: {last_error}" if last_error else "unparseable"
            repair_user = (
                user
                + "\n\nYour previous output was not a valid complete !mc1 program.\n"
                + f"Error: {err_note}\n"
                + "Previous output:\n"
                + prior
                + "\n\nUse ONLY real catalog placement ids (examples: room_hill_home, "
                "room_market, room_tea, tea_table, desk, lounge, "
                "room_dojo_practice_b_practice_mat). "
                "Never invent terrain ids like hill/river/dojo/plaza as anchors.\n"
                "Noah twin-stream / hill-home product scenario → "
                "!mc1 @s &noah@room_hill_home:c ^f>noah\n"
                "Generic multi-site town (no twin-stream plate) → "
                "!mc1 @c &noah@room_market:c ^f>noah\n"
                "Output ONLY the complete !mc1 program. No markdown, no prose."
            )
            raw2 = ag._complete(repair_user, sysprompt=system)
            form2 = extract_worldform(raw2)
            form2, compiled2, last_error2 = _try_accept(form2)
            if compiled2 is not None:
                form, compiled, raw = form2, compiled2, raw2
                repaired = True
                last_error = None
            else:
                form = form2 or form
                raw = raw2
                last_error = last_error2 or last_error
                # Deterministic last resort: rewrite invented anchors / bare
                # statics / bounds overflows (may need 2 passes: ref then bounds).
                cur_form = form or ""
                cur_err = last_error
                for _pass in range(3):
                    mech = _mechanical_repair_form(cur_form, cur_err)
                    if not mech or mech == cur_form:
                        break
                    form3, compiled3, last_error3 = _try_accept(mech)
                    if compiled3 is not None:
                        form, compiled, raw = (
                            form3, compiled3,
                            (raw or "") + f"\n# mech:{mech}",
                        )
                        repaired = True
                        last_error = None
                        break
                    cur_form = mech
                    cur_err = last_error3 or cur_err
                    last_error = cur_err

    if not form or compiled is None:
        detail = f"{type(last_error).__name__}: {last_error}" if last_error else "no form"
        raise worldform.WorldFormError(
            "MCG-E-EMIT-001",
            f"model did not return a valid !mc1 WorldForm program ({detail})",
            statement=(raw or form or "")[:200],
        )

    construct = compiled["construct"]
    world = construct.get("world") or construct
    return {
        "form": form,
        "canonical": worldform.render(worldform.parse(form)),
        "plan": compiled["plan"],
        "hashes": compiled["hashes"],
        "construct_root": world.get("root"),
        "node_count": len(world.get("nodes") or {}),
        "provider": use_provider,
        "model": model_name,
        "raw": raw,
        "repaired": repaired,
        "form_chars": len(form.replace(" ", "").replace("\n", "")),
    }


def emit_and_construct(
    brief: str,
    *,
    project: str = "form_emit",
    out_dir: Optional[str] = None,
    width: int = 900,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    include_catalog: bool = True,
    allow_mock: bool = True,
    max_rooms: int = 16,
) -> dict[str, Any]:
    """Product path: brief → !mc1 emit → mechanical construct pack.

    ``max_rooms`` bounds zoom-ladder room renders during pack construction.
    Large plates (city/region) auto-cap rooms so the UI worker does not die.
    """
    from . import pipeline_simple as pipe
    from .paths import DEFAULT_OUT_ROOT, resolve_run_dir

    emitted = emit_worldform(
        brief,
        provider=provider,
        model=model,
        include_catalog=include_catalog,
        allow_mock=allow_mock,
    )
    token = project or "world"
    if out_dir:
        run = out_dir
    else:
        root = os.environ.get("MAPCOG_OUTPUT_DIR") or DEFAULT_OUT_ROOT
        run = resolve_run_dir(root, token, create=True)
    run = os.path.abspath(run)
    os.makedirs(run, exist_ok=True)

    # Persist brief + form for provenance
    try:
        with open(os.path.join(run, "scene.brief.txt"), "w", encoding="utf-8") as f:
            f.write(brief.strip() + "\n")
        with open(os.path.join(run, "world.form"), "w", encoding="utf-8") as f:
            f.write(emitted["form"] + "\n")
        with open(os.path.join(run, "emit.json"), "w", encoding="utf-8") as f:
            json.dump(
                {k: v for k, v in emitted.items() if k not in ("plan",)},
                f, indent=2, default=str,
            )
    except OSError:
        pass

    # High-ROI render policy: per-scale width + max_rooms (soft-GL safety)
    from . import render_policy
    form_s = str(emitted.get("form") or "")
    # Infer scale hint from form aliases before construct (node_count may be post-compile)
    scale_hint = ""
    if any(t in form_s for t in ("@c", "@city")):
        scale_hint = "city"
    elif any(t in form_s for t in ("@v", "@valley", "@region")):
        scale_hint = "regional"
    elif any(t in form_s for t in ("@s", "@twin", "@q", "@a", "@u", "@f")):
        scale_hint = "provenance"
    elif any(t in form_s for t in ("@t", "@k", "@o", "@b", "@h", "@r")):
        scale_hint = "room"
    pol = render_policy.policy_for_scale(scale_hint or "default")
    rooms_cap = min(int(max_rooms), int(pol["max_rooms"]))
    nodes = int(emitted.get("node_count") or 0)
    if nodes >= 80:
        rooms_cap = min(rooms_cap, 4)
    elif nodes >= 40:
        rooms_cap = min(rooms_cap, 6)
    width_use = min(int(width or 900), int(pol["width_3d"]) + 80)
    width_use = max(256, width_use)

    built = pipe.construct(
        emitted["form"],
        project=token,
        out_dir=run,
        width=width_use,
        max_rooms=rooms_cap,
    )
    # Flatten product response (UI-friendly)
    body = {k: v for k, v in built.items() if k not in ("world", "world_doc", "plan")}
    body["complete"] = bool(built.get("complete"))
    body["ok"] = body["complete"]
    body["form"] = emitted["form"]
    body["form_chars"] = emitted.get("form_chars")
    body["canonical_form"] = emitted.get("canonical")
    body["emit"] = {
        "provider": emitted.get("provider"),
        "model": emitted.get("model"),
        "repaired": emitted.get("repaired"),
        "form_chars": emitted.get("form_chars"),
        "raw_head": (emitted.get("raw") or "")[:400],
    }
    body["pipeline"] = {
        "mode": "worldform_emit",
        "product": "form-do",
        "steps": ["brief", "llm_emit", "parse", "compile", "render"],
        "max_rooms": int(rooms_cap),
        "render_width": int(width_use),
        "render_policy": pol,
        **(body.get("pipeline") or {}),
    }
    body["product_contact"] = "form_agent"
    body["brief_chars"] = len(brief.strip())
    body["out_dir"] = run
    body["max_rooms"] = int(rooms_cap)
    body["render_width"] = int(width_use)
    body["render_policy"] = pol
    # Gallery for immediate UI paint (absolute paths; delivery /api/artifacts serves them)
    body["gallery"] = _gallery_from_run(run, built)
    body["preview"] = _preview_from_run(run, built)
    body["fresh"] = True
    body["world_id"] = f"{token}/{os.path.basename(run)}"
    return body


def _gallery_from_run(run: str, built: dict[str, Any]) -> list[dict[str, str]]:
    """Collect plan/3d stills from a just-built construct pack."""
    gallery: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(entry: dict[str, str]) -> None:
        key = entry.get("view3d") or entry.get("plan") or entry.get("id") or ""
        if not key or key in seen:
            return
        seen.add(key)
        gallery.append(entry)

    for z in built.get("zooms") or []:
        if not isinstance(z, dict):
            continue
        entry: dict[str, str] = {
            "id": str(z.get("id") or ""),
            "label": str(z.get("label") or z.get("id") or "zoom"),
            "scale": str(z.get("scale") or ""),
        }
        for k in ("plan", "view3d"):
            p = z.get(k)
            if p and os.path.isfile(str(p)):
                entry[k] = str(p)
        if entry.get("plan") or entry.get("view3d"):
            add(entry)

    # Mechanical camera pack stills (interior orbits + exterior angles)
    for c in built.get("cameras") or []:
        if not isinstance(c, dict):
            continue
        p = c.get("path") or c.get("view3d")
        if p and os.path.isfile(str(p)):
            add({
                "id": str(c.get("id") or p),
                "label": str(c.get("label") or c.get("id") or "camera"),
                "scale": str(c.get("scope") or "camera"),
                "view3d": str(p),
            })

    # Hero / block / camera stills
    for label, key in (
        ("block 3d", "construct_block_3d"),
        ("block plan", "construct_block_plan"),
        ("camera", "worldform_camera"),
        ("world 3d", "zoom_world_3d"),
        ("room 3d", "zoom_room_3d"),
    ):
        p = built.get(key)
        if p and os.path.isfile(str(p)):
            add({
                "id": key,
                "label": label,
                "scale": "preview",
                "view3d": str(p) if "plan" not in key else "",
                "plan": str(p) if "plan" in key else "",
            })

    # Fallback: cam_* and zoom png under views/
    views_dir = os.path.join(run, "views")
    if os.path.isdir(views_dir):
        for name in sorted(os.listdir(views_dir)):
            if not name.lower().endswith(".png"):
                continue
            if not (name.startswith("cam_") or name.startswith("zoom_")):
                continue
            path = os.path.join(views_dir, name)
            add({
                "id": name,
                "label": name.replace(".png", "").replace("cam_", "").replace("_", " "),
                "scale": "camera" if name.startswith("cam_") else "zoom",
                "view3d": path,
            })
    return gallery


def _preview_from_run(run: str, built: dict[str, Any]) -> Optional[str]:
    for key in (
        "construct_block_3d",
        "zoom_world_3d",
        "zoom_room_3d",
        "worldform_camera",
        "construct_block_plan",
    ):
        p = built.get(key)
        if p and os.path.isfile(str(p)):
            return str(p)
    gal = _gallery_from_run(run, built)
    if gal:
        return gal[0].get("view3d") or gal[0].get("plan")
    return None
