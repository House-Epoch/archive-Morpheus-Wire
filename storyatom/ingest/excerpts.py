"""Coordinate excerpt grid + short ASCII tokens (dg/lr/sn/ds) with mechanical expand."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

from storyatom.ingest.grid import SourceGrid

# Category short codes (plan: dialogue / lore / scene / description)
CATEGORIES = {
    "dg": "dialogue",
    "lr": "lore",
    "sn": "scene",
    "ds": "description",
}
CATEGORY_ALIASES = {
    "dialogue": "dg",
    "dialog": "dg",
    "lore": "lr",
    "scene": "sn",
    "description": "ds",
    "desc": "ds",
}

# dg:L12-L14  |  dg:L12  |  dg:[12,0]-[14,5]  |  dg:01  |  dg:1
_TOKEN_RE = re.compile(
    r"(?P<cat>dg|lr|sn|ds)\s*:\s*"
    r"(?:"
    r"L(?P<a>\d+)(?:\s*-\s*L(?P<b>\d+))?"  # L12 or L12-L14
    r"|\[(?P<a2>\d+)\s*,\s*(?P<ai>\d+)\]\s*-\s*\[(?P<b2>\d+)\s*,\s*(?P<bi>\d+)\]"  # [l,i]-[l,i]
    r"|(?P<id>\d{1,4})"  # short registry id
    r")",
    re.IGNORECASE,
)


@dataclass
class ExcerptRef:
    cat: str  # dg|lr|sn|ds
    in_coord: list[int]  # [line, indent]
    out_coord: list[int]
    token: str = ""  # e.g. dg:01
    text: str = ""
    field: str | None = None  # optional graph field path when not source coords

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "cat": self.cat,
            "token": self.token,
            "in": list(self.in_coord),
            "out": list(self.out_coord),
            "text": self.text,
        }
        if self.field:
            d["field"] = self.field
        return d


@dataclass
class ExcerptRegistry:
    """Maps short tokens (dg:01) ↔ coordinate ranges + resolved text."""

    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=lambda: {c: 0 for c in CATEGORIES})

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": "storyatom.excerpts/v1",
            "entries": dict(self.entries),
            "counters": dict(self.counters),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "ExcerptRegistry":
        reg = cls()
        if not data:
            return reg
        reg.entries = dict(data.get("entries") or {})
        counters = data.get("counters") or {}
        for cat in CATEGORIES:
            reg.counters[cat] = int(counters.get(cat) or 0)
        # rebuild counters from entries if missing
        if not counters and reg.entries:
            for token in reg.entries:
                cat = token.split(":", 1)[0].lower()
                if cat in reg.counters:
                    try:
                        n = int(token.split(":", 1)[1])
                        reg.counters[cat] = max(reg.counters[cat], n)
                    except ValueError:
                        pass
        return reg

    def _next_token(self, cat: str) -> str:
        cat = normalize_category(cat)
        self.counters[cat] = int(self.counters.get(cat) or 0) + 1
        return f"{cat}:{self.counters[cat]:02d}"

    def register(
        self,
        cat: str,
        in_coord: list[int] | tuple[int, ...],
        out_coord: list[int] | tuple[int, ...],
        *,
        text: str = "",
        field: str | None = None,
        token: str | None = None,
    ) -> ExcerptRef:
        cat = normalize_category(cat)
        inn = _coord(in_coord)
        out = _coord(out_coord)
        # Reuse existing entry with same cat+range
        for existing in self.entries.values():
            if (
                existing.get("cat") == cat
                and existing.get("in") == inn
                and existing.get("out") == out
                and (existing.get("field") or None) == (field or None)
            ):
                if text and not existing.get("text"):
                    existing["text"] = text
                return ExcerptRef(
                    cat=cat,
                    in_coord=list(existing["in"]),
                    out_coord=list(existing["out"]),
                    token=str(existing.get("token") or ""),
                    text=str(existing.get("text") or text or ""),
                    field=existing.get("field"),
                )
        tok = token or ""
        if tok and not tok.lower().startswith(cat + ":"):
            tok = ""
        # Never overwrite an existing token that points at a different excerpt
        while True:
            if not tok:
                tok = self._next_token(cat)
            existing_tok = self.entries.get(tok) or self.entries.get(tok.lower())
            if existing_tok is None:
                break
            same = (
                existing_tok.get("cat") == cat
                and existing_tok.get("in") == inn
                and existing_tok.get("out") == out
                and (existing_tok.get("field") or None) == (field or None)
            )
            # Unresolved placeholders [0,0] must not collide-merge unrelated excerpts
            unresolved = inn == [0, 0] and out == [0, 0]
            if same and not unresolved:
                if text and not existing_tok.get("text"):
                    existing_tok["text"] = text
                return ExcerptRef(
                    cat=cat,
                    in_coord=list(existing_tok["in"]),
                    out_coord=list(existing_tok["out"]),
                    token=str(existing_tok.get("token") or tok),
                    text=str(existing_tok.get("text") or text or ""),
                    field=existing_tok.get("field"),
                )
            # Collision with a different excerpt — allocate a fresh unique token
            tok = ""
        # Keep counters ahead of explicit tokens like dg:99
        try:
            n = int(str(tok).split(":", 1)[1])
            self.counters[cat] = max(int(self.counters.get(cat) or 0), n)
        except (IndexError, ValueError):
            pass
        ref = ExcerptRef(
            cat=cat,
            in_coord=inn,
            out_coord=out,
            token=tok,
            text=text or "",
            field=field,
        )
        self.entries[tok] = ref.to_dict()
        return ref

    def get(self, token: str) -> ExcerptRef | None:
        key = (token or "").strip().lower()
        # allow dg:1 == dg:01
        entry = self.entries.get(token) or self.entries.get(key)
        if not entry:
            m = re.match(r"^(dg|lr|sn|ds):(\d+)$", key)
            if m:
                alt = f"{m.group(1)}:{int(m.group(2)):02d}"
                entry = self.entries.get(alt)
        if not entry:
            return None
        return ExcerptRef(
            cat=str(entry.get("cat") or "ds"),
            in_coord=list(entry.get("in") or [0, 0]),
            out_coord=list(entry.get("out") or [0, 0]),
            token=str(entry.get("token") or token),
            text=str(entry.get("text") or ""),
            field=entry.get("field"),
        )

    def resolve_text(self, grid: SourceGrid, ref: ExcerptRef | dict[str, Any] | str) -> str:
        if isinstance(ref, str):
            parsed = parse_excerpt_token(ref, self)
            if not parsed:
                return ""
            ref = parsed
        if isinstance(ref, dict):
            text = str(ref.get("text") or "")
            if text:
                return text
            bounds = SourceGrid.excerpt_line_bounds(ref)
            if bounds:
                return grid.resolve_range(bounds[0], bounds[1])
            tok = ref.get("token")
            if tok:
                got = self.get(str(tok))
                if got and got.text:
                    return got.text
                if got:
                    return grid.resolve_range(got.in_coord[0], got.out_coord[0])
            return ""
        if ref.text:
            return ref.text
        return grid.resolve_range(ref.in_coord[0], ref.out_coord[0])

    def fill_texts(self, grid: SourceGrid) -> None:
        for token, entry in self.entries.items():
            if entry.get("text"):
                continue
            bounds = SourceGrid.excerpt_line_bounds(entry)
            if bounds:
                entry["text"] = grid.resolve_range(bounds[0], bounds[1])

    def harvest(self, obj: Any, *, default_cat: str = "ds") -> list[ExcerptRef]:
        """Find coordinate excerpts / tokens in a graph blob and register them (in-place stamp)."""
        found: list[ExcerptRef] = []

        def walk(value: Any, hint_cat: str | None = None) -> None:
            if isinstance(value, dict):
                ref = coerce_excerpt_dict(value, default_cat=hint_cat or default_cat, registry=self)
                if ref and (value.get("in") is not None or value.get("out") is not None or value.get("token")):
                    # Skip unresolved registry-only placeholders with no coords
                    if ref.in_coord == [0, 0] and ref.out_coord == [0, 0] and not value.get("in"):
                        return
                    registered = self.register(
                        ref.cat,
                        ref.in_coord,
                        ref.out_coord,
                        text=ref.text,
                        field=ref.field,
                        token=ref.token or None,
                    )
                    found.append(registered)
                    value.setdefault("token", registered.token)
                    value.setdefault("cat", registered.cat)
                    if registered.in_coord != [0, 0] or registered.out_coord != [0, 0]:
                        value.setdefault("in", list(registered.in_coord))
                        value.setdefault("out", list(registered.out_coord))
                    return
                for k, v in value.items():
                    lk = str(k).lower()
                    next_hint = hint_cat
                    if lk in CATEGORIES or lk in CATEGORY_ALIASES:
                        next_hint = normalize_category(lk)
                    elif lk in ("dialogue", "dialogue_block", "dialogue_edges"):
                        next_hint = "dg"
                    elif lk in ("lore",):
                        next_hint = "lr"
                    elif lk in ("scene", "source_excerpt"):
                        next_hint = "sn" if isinstance(v, (dict, str)) else next_hint
                    elif lk in ("description", "description_edges"):
                        next_hint = "ds"
                    # Convert bare token string fields → coordinate objects (keep machine-readable)
                    if isinstance(v, str) and _TOKEN_RE.fullmatch(v.strip()):
                        parsed = parse_excerpt_token(v.strip(), self)
                        if parsed and not (parsed.in_coord == [0, 0] and parsed.out_coord == [0, 0] and not parsed.token):
                            registered = self.register(
                                parsed.cat or (next_hint or default_cat),
                                parsed.in_coord,
                                parsed.out_coord,
                                text="",
                                field=parsed.field,
                                token=parsed.token or None,
                            )
                            found.append(registered)
                            value[k] = {
                                "cat": registered.cat,
                                "token": registered.token,
                                "in": list(registered.in_coord),
                                "out": list(registered.out_coord),
                            }
                            continue
                    walk(v, next_hint)
            elif isinstance(value, list):
                for i, item in enumerate(value):
                    if isinstance(item, str) and _TOKEN_RE.fullmatch(item.strip()):
                        parsed = parse_excerpt_token(item.strip(), self)
                        if parsed and not (parsed.in_coord == [0, 0] and parsed.out_coord == [0, 0] and not parsed.token):
                            registered = self.register(
                                parsed.cat or (hint_cat or default_cat),
                                parsed.in_coord,
                                parsed.out_coord,
                                text="",
                                field=parsed.field,
                                token=parsed.token or None,
                            )
                            found.append(registered)
                            value[i] = {
                                "cat": registered.cat,
                                "token": registered.token,
                                "in": list(registered.in_coord),
                                "out": list(registered.out_coord),
                            }
                            continue
                    walk(item, hint_cat)

        walk(obj)
        return found


def normalize_category(raw: str | None) -> str:
    s = (raw or "ds").strip().lower()
    if s in CATEGORIES:
        return s
    if s in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[s]
    return "ds"


def _coord(raw: Any) -> list[int]:
    if isinstance(raw, (list, tuple)) and raw:
        line = int(raw[0])
        indent = int(raw[1]) if len(raw) > 1 else 0
        return [line, indent]
    if isinstance(raw, (int, float)):
        return [int(raw), 0]
    return [0, 0]


def coerce_excerpt_dict(
    value: dict[str, Any],
    *,
    default_cat: str = "ds",
    registry: ExcerptRegistry | None = None,
) -> ExcerptRef | None:
    """If dict looks like an excerpt coordinate object, return ExcerptRef."""
    if not isinstance(value, dict):
        return None
    # Short token only
    if "token" in value and value.get("token") and not value.get("in") and not value.get("out"):
        if registry:
            got = registry.get(str(value["token"]))
            if got:
                return got
        parsed = parse_excerpt_token(str(value["token"]), registry)
        return parsed
    bounds = SourceGrid.excerpt_line_bounds(value)
    if not bounds:
        return None
    cat = normalize_category(value.get("cat") or value.get("category") or value.get("type") or default_cat)
    text = str(value.get("text") or value.get("resolved") or "")
    field_path = value.get("field")
    token = str(value.get("token") or "")
    return ExcerptRef(
        cat=cat,
        in_coord=_coord(value.get("in") or [bounds[0], 0]),
        out_coord=_coord(value.get("out") or [bounds[1], 0]),
        token=token,
        text=text,
        field=str(field_path) if field_path else None,
    )


def parse_excerpt_token(token: str, registry: ExcerptRegistry | None = None) -> ExcerptRef | None:
    """Parse dg:L12-L14 | dg:[1,0]-[2,5] | dg:01 into ExcerptRef."""
    s = (token or "").strip()
    if not s:
        return None
    m = _TOKEN_RE.fullmatch(s) or _TOKEN_RE.search(s)
    if not m:
        return None
    cat = normalize_category(m.group("cat"))
    if m.group("id") is not None:
        tok = f"{cat}:{int(m.group('id')):02d}"
        if registry:
            got = registry.get(tok) or registry.get(f"{cat}:{m.group('id')}")
            if got:
                return got
        # unknown registry id — empty coords until registered
        return ExcerptRef(cat=cat, in_coord=[0, 0], out_coord=[0, 0], token=tok)
    if m.group("a") is not None:
        a = int(m.group("a"))
        b = int(m.group("b") or a)
        return ExcerptRef(cat=cat, in_coord=[min(a, b), 0], out_coord=[max(a, b), 0], token="")
    if m.group("a2") is not None:
        a = int(m.group("a2"))
        ai = int(m.group("ai") or 0)
        b = int(m.group("b2"))
        bi = int(m.group("bi") or 0)
        return ExcerptRef(cat=cat, in_coord=[a, ai], out_coord=[b, bi], token="")
    return None


def expand_tokens_in_string(text: str, grid: SourceGrid, registry: ExcerptRegistry) -> str:
    """Replace ASCII excerpt tokens in prose with resolved source text."""

    def repl(m: re.Match[str]) -> str:
        raw = m.group(0)
        ref = parse_excerpt_token(raw, registry)
        if not ref:
            return raw
        resolved = registry.resolve_text(grid, ref)
        return resolved if resolved else raw

    return _TOKEN_RE.sub(repl, text)


def expand_excerpts_in_obj(
    obj: Any,
    grid: SourceGrid,
    registry: ExcerptRegistry,
    *,
    replace_tokens_in_strings: bool = True,
) -> Any:
    """Walk graph JSON: stamp text onto excerpt objects; expand tokens in strings."""
    if isinstance(obj, dict):
        ref = coerce_excerpt_dict(obj, registry=registry)
        if ref and (obj.get("in") is not None or obj.get("out") is not None or obj.get("token")):
            text = registry.resolve_text(grid, ref)
            if not ref.token or ref.token not in registry.entries:
                registered = registry.register(
                    ref.cat,
                    ref.in_coord,
                    ref.out_coord,
                    text=text,
                    field=ref.field,
                    token=ref.token or None,
                )
            else:
                registered = registry.get(ref.token) or ref
                if text and not registered.text:
                    registered.text = text
                    registry.entries[registered.token]["text"] = text
            out = dict(obj)
            out["cat"] = registered.cat
            out["token"] = registered.token
            out["in"] = list(registered.in_coord)
            out["out"] = list(registered.out_coord)
            out["text"] = text or registered.text
            # still expand nested non-excerpt keys
            for k, v in list(out.items()):
                if k in ("in", "out", "cat", "token", "text", "field"):
                    continue
                out[k] = expand_excerpts_in_obj(v, grid, registry, replace_tokens_in_strings=replace_tokens_in_strings)
            return out
        return {
            k: expand_excerpts_in_obj(v, grid, registry, replace_tokens_in_strings=replace_tokens_in_strings)
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [
            expand_excerpts_in_obj(v, grid, registry, replace_tokens_in_strings=replace_tokens_in_strings)
            for v in obj
        ]
    if isinstance(obj, str) and replace_tokens_in_strings:
        return expand_tokens_in_string(obj, grid, registry)
    return obj


def _looks_like_a_spoken_line(obj: dict[str, Any]) -> bool:
    """A dialogue line, as opposed to any other object carrying an excerpt.

    Deliberately narrow. Excerpt coordinates hang off descriptions, scene ranges
    and lore too, and resolving prose into a `line` field on one of those would
    invent dialogue nobody wrote.
    """
    # A `dlg_id` is a complete pointer on its own — that is the whole point of
    # it — so an entry carrying one is a spoken line before any excerpt exists.
    # Requiring coordinates here made the id unusable: the resolver skipped
    # every entry that had done exactly what it was asked to do.
    if obj.get("dlg_id") or obj.get("dialogue_id"):
        return True
    if not obj.get("excerpt") and not obj.get("source_excerpt"):
        return False
    # `cast_age_state` is how the scene phase attributes a line, and it is the
    # only marker those records carry — no `speaker_id`, no `line`, just the
    # pointer and the speaker. Omitting it from this list meant every quoted
    # line a scene edged was skipped by the resolver and reached the page phase
    # with no text at all. Measured on a live comic run: 46 supplied lines, none
    # of them resolved.
    return any(
        key in obj
        for key in ("speaker_id", "speaker_name", "style", "order", "cast_age_state")
    )


_SPEAKER_TAG = re.compile(r"^[A-ZÀ-Þ][A-ZÀ-Þ0-9 .'\-]{0,38}:\s*", re.MULTILINE)
_QUOTED_SPAN = re.compile(r"[“\"]([^“”\"]{1,600})[”\"]")


def spoken_text(resolved: str) -> tuple[str, int]:
    """The words actually said inside a resolved source block, and how many voices it holds.

    Why this is not just the resolved text
    -------------------------------------
    Excerpt coordinates are line-granular: `excerpt_line_bounds` reads `in[0]`
    and `out[0]` only — the second element is the line's *indent*, not a column —
    so a range always delivers whole source lines. A screenplay line carries its
    speaker tag, and a range covering several lines carries the narration and the
    other speakers between them. Measured on a live comic, one entry attributed
    to a single character resolved to:

        LYRA:  "This place is great!"
        Lyra cried.
        Kirya laughed.
        KIRYA:  "You say that about anywhere with food and drums."

    Written into `line` unchanged, that is a balloon containing a character name,
    two stage directions and somebody else's dialogue.

    So the spoken words are extracted rather than assumed. Quoted spans are the
    reliable signal in this format; where there are none, the tag is stripped and
    the remainder stands. The count of speaker tags is returned alongside,
    because a block holding more than one is a range too coarse to attribute and
    the caller should say so rather than silently keep the first voice.
    """
    if not resolved.strip():
        return "", 0
    voices = len(_SPEAKER_TAG.findall(resolved))
    quoted = _QUOTED_SPAN.findall(resolved)
    if quoted:
        # The range starts on the line the agent pointed at, so the first span is
        # the one it meant. Later spans belong to lines it swept up.
        return quoted[0].strip(), voices
    stripped = _SPEAKER_TAG.sub("", resolved).strip()
    return " ".join(stripped.split()), voices


def dialogue_candidates(grid: SourceGrid) -> list[dict[str, Any]]:
    """Every source line that carries speech, with the coordinates to point at it.

    Why compute this instead of asking
    ----------------------------------
    The scene phase is handed the whole grid and asked to record the dialogue in
    it. On a 1,128-line teleplay holding 468 spoken lines, a comic run recorded
    15 of them and another recorded 39 — three and eight percent. The phase is
    segmenting a long source into sequences and summarising each; finding and
    transcribing several hundred individual lines while doing that is a different
    job, and it loses.

    But finding them is not a judgement call. A speaker tag and a quoted span are
    both mechanical, and the same regexes that repair a resolved line will locate
    one. So the list is computed once and handed over, and the agent's job
    becomes assignment — which scene each line belongs to — rather than
    discovery. That is the same move `units` made: stop asking a model to
    re-derive something already determinate.

    Detection is deliberately generous. A screenplay marks speech with a tag, a
    novel marks it with quotes, and a line missing from this list cannot be
    routed by anyone downstream — so a false positive the agent declines to use
    costs a row, and a false negative costs a line of the story.
    """
    found: list[dict[str, Any]] = []
    for gl in grid.lines:
        text = (gl.text or "").strip()
        if not text:
            continue
        tag = _SPEAKER_TAG.match(text)
        quoted = _QUOTED_SPAN.findall(text)
        if not tag and not quoted:
            continue
        said, _ = spoken_text(text)
        if not said:
            continue
        found.append(
            {
                # The one identity a spoken line has. Derived from its grid
                # position, so it is the same id on every re-run and a resumed
                # phase resolves what a previous one placed.
                #
                # Before this there were three ways to name one line and they
                # disagreed: this index (coordinates, 468 rows on a live
                # manuscript), the excerpt registry (`dg:NN` tokens, 612 spans
                # over the same source), and `line_key` (speaker + normalised
                # text). Nothing was authoritative, so a reworded line read as
                # lost *and* invented, two identical lines from one speaker
                # collapsed into one, and a re-ask could not cite what was
                # missing without quoting it back.
                "id": f"dlg_{gl.line:05d}",
                "line": gl.line,
                "speaker": tag.group(0).rstrip(": ").strip() if tag else None,
                "said": said,
                "excerpt": {"in": [gl.line, gl.indent], "out": [gl.line, gl.indent]},
            }
        )
    return found


def format_dialogue_index(candidates: list[dict[str, Any]], *, max_chars: int = 90_000) -> str:
    """The index as a prompt block: one row per spoken line, with its coordinates.

    Rows carry the words so the agent can tell who is speaking to whom and route
    on sense rather than on line numbers alone. Truncation is stated rather than
    silent — a list that quietly stops halfway reads as a source that runs out of
    dialogue halfway.
    """
    if not candidates:
        return ""
    rows = [
        "%s | L%s | %s | %s"
        % (c.get("id") or f"dlg_{c['line']:05d}", c["line"], c["speaker"] or "-", c["said"][:160])
        for c in candidates
    ]
    body = "\n".join(rows)
    note = ""
    if len(body) > max_chars:
        kept = body[:max_chars].rsplit("\n", 1)[0]
        shown = kept.count("\n") + 1
        note = (
            f"\n[... {len(candidates) - shown} further lines omitted from this listing; "
            f"they are still in the grid above and still have to be routed ...]"
        )
        body = kept
    return (
        f"\n## DIALOGUE INDEX ({len(candidates)} spoken lines in the source)\n"
        "Where the speech is, so you do not have to hunt for it. Each row is "
        "`dlg_id | L<grid line> | speaker cue | the words`.\n"
        "**`dlg_id` is the line's identity — return it and nothing else.** Put it on the entry as "
        "`\"dlg_id\": \"dlg_00025\"` and the pipeline fills in the words, the coordinates and the "
        "speaker cue before anything reads them. Do not retype the text: a quoted line costs you "
        "nothing to place and cannot drift from the source while you copy it. `L<n>` and the "
        "coordinate form still work and mean the same line.\n"
        "**Record these in each scene's `dialogue`, edged to the speaker's `cast_age_state`.** The "
        "pointer is what you add and nothing else can: this listing knows which line was spoken and "
        "not which character id says it, nor what age or state they are in when they do. A line you "
        "leave out is still attached to a scene by its coordinates, but it arrives with no speaker "
        "pointer and the phase placing it has to guess.\n"
        f"{body}{note}\n"
    )


def _grid_line_of_dlg_id(dlg_id: Any) -> int | None:
    """`dlg_00025` -> 25. The id is the grid position, so this needs no lookup.

    Deriving the id from position rather than from a counter is what makes it
    stable across re-runs and resumes: the same line of the same source is
    always the same id, so a phase resumed halfway can resolve what an earlier
    one placed without carrying a table between them.
    """
    m = re.fullmatch(r"dlg_(\d+)", str(dlg_id or "").strip().lower())
    return int(m.group(1)) if m else None


def dlg_id_for_line(line: int) -> str:
    """The identity of the spoken line at this grid position."""
    return f"dlg_{int(line):05d}"


def fill_dialogue_lines(obj: Any, grid: SourceGrid) -> int:
    """Resolve `line` from the excerpt wherever the agent gave coords and no text.

    Why this exists
    ---------------
    A quoted line was being paid for twice: once as coordinates into the source
    grid, and again as the full text retyped into the completion. On a feature
    that is the single largest repeated payload in the run, and the copy is the
    less trustworthy of the two — a model retyping a paragraph of speech can
    drop a clause or normalise a contraction, and the pipeline forbids exactly
    that ("the full spoken text, never a paraphrase") precisely because it kept
    happening.

    Coordinates cannot drift. Where the source supplies the line, the agent
    points at it and this fills the text in mechanically, so the output is
    verbatim by construction rather than by instruction. Dialogue authored under
    creative freedom has no coordinates to point at and is written out in full
    as before.

    Returns the number of lines filled. Mutates in place, because it runs over
    whole phase documents and copying them to change one field per line is
    wasteful at feature scale.
    """
    filled = 0
    if isinstance(obj, dict):
        if _looks_like_a_spoken_line(obj):
            # A `dlg_id` is the whole pointer. Expand it into the coordinates
            # this function already knows how to resolve, so the id costs the
            # agent one short token and arrives here as the same excerpt it
            # would have had to spell out.
            dlg_id = obj.get("dlg_id") or obj.get("dialogue_id")
            if isinstance(dlg_id, str) and dlg_id.strip() and not obj.get("excerpt"):
                at = _grid_line_of_dlg_id(dlg_id)
                if at is not None:
                    obj["excerpt"] = {"in": [at, 0], "out": [at, 0], "cat": "dg"}
            text = obj.get("line")
            if not isinstance(text, str) or not text.strip():
                excerpt = obj.get("excerpt") or obj.get("source_excerpt")
                resolved = ""
                try:
                    resolved = (grid.resolve_excerpt(excerpt) or "").strip()
                except Exception:
                    # A coordinate that does not land is a broken pointer, not a
                    # reason to fail the phase. It stays empty and the coverage
                    # pass reports it as a line that never arrived.
                    resolved = ""
                if resolved:
                    said, voices = spoken_text(resolved)
                    if said:
                        obj["line"] = said
                        filled += 1
                    if voices > 1:
                        # Kept on the node rather than raised here, because this
                        # function walks whole phase documents and has no remark
                        # channel. The coverage pass reads it and reports.
                        obj["excerpt_voices"] = voices
        for value in obj.values():
            filled += fill_dialogue_lines(value, grid)
    elif isinstance(obj, list):
        for item in obj:
            filled += fill_dialogue_lines(item, grid)
    return filled


def harvest_and_stamp(
    obj: Any,
    registry: ExcerptRegistry | None = None,
) -> tuple[Any, ExcerptRegistry]:
    """Register tokens and stamp machine-readable coords — do NOT expand to prose.

    Used mid-pipeline so later phases still get coordinate edges for `_source_excerpt_grid`.
    """
    reg = registry or ExcerptRegistry()
    reg.harvest(obj)
    return obj, reg


def harvest_and_expand(
    obj: Any,
    grid: SourceGrid,
    registry: ExcerptRegistry | None = None,
) -> tuple[Any, ExcerptRegistry]:
    """Harvest + expand tokens to resolved source text (package/coalesce only)."""
    reg = registry or ExcerptRegistry()
    reg.harvest(obj)
    reg.fill_texts(grid)
    expanded = expand_excerpts_in_obj(obj, grid, reg, replace_tokens_in_strings=True)
    reg.fill_texts(grid)
    return expanded, reg


def format_excerpt_system_help() -> str:
    return (
        "EXCERPT TOKEN SYSTEM (token-saving):\n"
        "- Categories: dg=dialogue, lr=lore, sn=scene range, ds=description/action.\n"
        "- Prefer coordinate objects: {\"in\":[line,indent],\"out\":[line,indent],\"cat\":\"dg\"}.\n"
        "- Short ASCII forms also accepted: dg:L12-L14, ds:L3, lr:[10,0]-[12,5], or registry tokens dg:01.\n"
        "- Mid-pipeline keeps tokens/coords machine-readable; package expands them to source text.\n"
        "- Use tokens to point at source without pasting long quotes; still write required staging prose fields."
    )
