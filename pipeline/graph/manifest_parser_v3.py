"""Manifest v3 (MWIO-aligned) parser — line-oriented, deterministic, no dependencies.

Schema differences vs v2 (parse.py):
  - Main nodes are REPEATED type-markers, not unique-named:
      ///World ///Cast ///Cast ///Locations ///Props ///Beats ...
    Each ///<Type> opens a new entity of that kind; the canonical id lives in /:id=value.
  - Embedded nodes use canonical Pascal_Snake names:
      //:State (under ///Cast or ///Props)
      //:Sub_Locations (under ///Locations)
      //:Frames (under ///Beats)
      //:Principles (under ///World)
  - Field syntax:
      /:field=value                              # single value
      /:field::slot=value                         # one slot + value
      /:field::slot1::slot2::slot3=value          # ordered slots + value
      /:field::ref1::ref2::ref3                   # ref-chain, no =value
  - Casing rules:
      Main nodes: Pascal_Snake (///Cast, ///Locations, ///Beats)
      Embedded:   Pascal_Snake (//:State, //:Frames)
      Fields:     lower_snake_case (/:id, /:cast_visible)
      IDs/tags:   lower_snake_case (cast_sarah, loc_mall, frame_left)

Public API:
    parse_manifest_v3(text) -> DocumentV3
    DocumentV3.find(id) -> EntityV3 | None
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Any

# Line markers (column-0 or first non-whitespace)
RE_TOP   = re.compile(r"^///([A-Za-z][A-Za-z0-9_]*)\s*$")     # ///Cast (no fields on declaration line)
RE_EMBED = re.compile(r"^//:([A-Za-z][A-Za-z0-9_]*)\s*$")     # //:State
RE_FIELD = re.compile(r"^/:([a-z][a-z0-9_]*)(.*)$")           # /:field<rest>
RE_COMMENT_BLANK = re.compile(r"^\s*(#.*)?$")

# Recognised top-level kinds
TOP_KINDS = {
    "World":    "world",
    "Cast":     "cast",
    "Locations": "location",
    "Props":    "prop",
    "Beats":    "beat",
    "Project":  "project",
    "VisualDirection": "visual_direction",
}

# Recognised embedded kinds and where they attach
EMBED_KINDS = {
    "State":         {"under": ("cast", "prop"),    "kind": "state"},
    "Sub_Locations": {"under": ("location",),        "kind": "sub_location"},
    "Frames":        {"under": ("beat",),            "kind": "frame"},
    "Principles":    {"under": ("world",),           "kind": "principle"},
}

# Slot names that legally open a new `::slot=value` sub-field inside a
# multi-pair field rest (/:head::eyes=... ::hair=...). The tokenizer only
# splits at these — a prose value that happens to contain " ::word=" must
# stay one value (audit G13). Grammar source: agent_prompts/manifest_agent_prompt.md.
KNOWN_SUB_SLOTS = frozenset({
    # /:head
    "eyes", "hair", "face", "skin",
    # /:build
    "stature", "upperbody", "lowerbody",
    # /:clothing
    "top", "bottom", "headwear", "footwear", "accessory", "condition",
    # /:views
    "north_facing", "south_facing", "east_facing", "west_facing",
})
_SUB_SLOT_ALT = "|".join(sorted(KNOWN_SUB_SLOTS))
# Split point: whitespace followed by ::<known_slot>=
_SUB_SPLIT_RE = re.compile(rf"\s+(?=::(?:{_SUB_SLOT_ALT})=)")
# Detection: a genuine second sub-field after the first `=`
_SUB_BOUNDARY_RE = re.compile(rf"\s+::(?:{_SUB_SLOT_ALT})=")


@dataclass
class FieldV3:
    name: str                  # /:field
    slots: list[str] = field(default_factory=list)   # ordered ::slot tokens (between :: and =, no value)
    value: str = ""            # text after =  (empty if pure ref-chain)
    has_value: bool = False    # True iff there was an = on the line
    # When the field is a ref-chain like /:cast_present::cast_sarah::cast_marshall the slots ARE the refs.
    # When the field is /:head::eyes=brown ::hair=black, it's parsed as 2 sub-fields below.
    sub: list["FieldV3"] = field(default_factory=list)
    line: int = 0

    def is_ref_chain(self) -> bool:
        return not self.has_value and not self.sub and bool(self.slots)


@dataclass
class EntityV3:
    kind: str                  # world / cast / location / prop / beat / project / visual_direction
    id: str = ""               # from /:id=  (empty until set)
    name: str = ""             # from /:name=  (optional)
    fields: list[FieldV3] = field(default_factory=list)
    embeds: list["EntityV3"] = field(default_factory=list)
    parent: "EntityV3 | None" = None
    line: int = 0

    def field(self, name: str) -> FieldV3 | None:
        for f in self.fields:
            if f.name == name:
                return f
        return None

    def fields_named(self, name: str) -> list[FieldV3]:
        return [f for f in self.fields if f.name == name]


@dataclass
class EdgeV3:
    src: str
    dst: str
    kind: str
    via_field: str = ""
    line: int = 0


@dataclass
class DocumentV3:
    entities: list[EntityV3] = field(default_factory=list)            # all top-level
    by_kind: dict[str, list[EntityV3]] = field(default_factory=dict)  # kind -> [EntityV3]
    by_id: dict[str, EntityV3] = field(default_factory=dict)          # id -> EntityV3 (top-level OR embed for state/sub)
    edges: list[EdgeV3] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def find(self, eid: str) -> EntityV3 | None:
        return self.by_id.get(eid)


# -------------------- field-rest tokenizer --------------------
def _split_pairs(rest: str) -> list[FieldV3]:
    """Parse a `/:head` rest like `::eyes=brown ::hair=black ::face=tired` → list of pseudo sub-fields,
    one per `::slot=value`. If the WHOLE thing is one slot chain ending in `=value`, returns a single
    FieldV3 with all slots and value. Heuristic: if multiple `=` signs appear at the top level of the
    rest, split into sub-fields by leading `::slot=`. Otherwise treat as one slot-chain.
    """
    rest = rest.lstrip()
    # No content at all
    if not rest:
        return []
    # If no `=` anywhere → pure ref chain like ::cast_a::cast_b
    if "=" not in rest:
        slots = [tok for tok in rest.split("::") if tok]
        return [FieldV3(name="<ref_chain>", slots=slots, value="", has_value=False)]
    # Count `::slot=value` patterns at the top level.
    # A sub-field starts with `::name=` AFTER a space following the previous
    # value — but only for KNOWN slot names (audit G13): prose values may
    # legitimately contain " ::word=" and must not be fragmented.
    pieces = _SUB_SPLIT_RE.split(rest)
    sub: list[FieldV3] = []
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        if piece.startswith("::"):
            piece = piece[2:]
        if "=" in piece:
            slot_chain, value = piece.split("=", 1)
            slots = [s for s in slot_chain.split("::") if s]
            sub.append(FieldV3(name="<sub>", slots=slots, value=value.strip(), has_value=True))
        else:
            slots = [s for s in piece.split("::") if s]
            sub.append(FieldV3(name="<sub>", slots=slots, value="", has_value=False))
    return sub


def _parse_field_rest(rest: str) -> tuple[list[str], str, bool, list[FieldV3]]:
    """Parse the bit after `/:fieldname`.
    Returns (slots, value, has_value, sub).

    Cases:
      ""                                    → (), "", False, []
      "=blah"                                → (), "blah", True, []
      "::a::b=hello"                          → ([a, b], "hello", True, [])
      "::a::b::c"                              → ([a, b, c], "", False, [])
      "::eyes=brown ::hair=black"             → ([], "", False, [eyes:brown, hair:black])
    """
    rest = rest.lstrip()
    # Leading `=` → no slots, value follows
    if rest.startswith("="):
        return [], rest[1:].strip(), True, []
    # Leading `::` → slot chain (possibly multiple sub-pairs)
    if rest.startswith("::"):
        # Detect multi-pair by whether there's a `\s+::name=` pattern AFTER an `=`
        # Simpler: find first `=`. If between first `=` and end there's another `::slot=`, treat as sub-pairs.
        first_eq = rest.find("=")
        if first_eq == -1:
            # Pure ref-chain
            slots = [s for s in rest.split("::") if s]
            return slots, "", False, []
        # Look for ` ::<known_slot>=` after first `=` (this signals a second
        # genuine sub-field; arbitrary ` ::word=` inside a prose value does
        # not — audit G13).
        tail = rest[first_eq:]
        if _SUB_BOUNDARY_RE.search(tail):
            return [], "", False, _split_pairs(rest)
        # Single slot chain ending in =value
        body = rest[2:]   # strip leading ::
        slot_chain, value = body.split("=", 1)
        slots = [s for s in slot_chain.split("::") if s]
        return slots, value.strip(), True, []
    # Anything else: treat the whole rest as the value (uncommon — but tolerate /:foo bar)
    return [], rest.strip(), True, []


def _expand_mode_b_sections(text: str) -> str:
    """Pre-processor: convert MWIO-relaxed Mode B to strict Mode A for ///Cast / ///Locations / ///Props.

    Mode B: ONE ///Cast section header followed by N /:id=cast_X blocks (the model occasionally
    emits this when the prompt isn't strict enough about repeating ///Cast per entity).
    Mode A: ///Cast repeated before every /:id=cast_X.

    Detection: while inside a section (after ///Cast / ///Locations / ///Props), each new /:id=
    line that occurs OUTSIDE any //: embed opens a new entity → inject the section header line.
    The first /:id= after the section header is left alone (it already has its header).
    """
    out: list[str] = []
    section_kind: str | None = None
    in_embed = False

    for raw in text.splitlines():
        s = raw.strip()
        s_norm = s
        if s_norm.startswith("|:") or s_norm.startswith("#:"):
            s_norm = "/:" + s_norm[2:]

        # /// line — closes any open embed; possibly opens a new section
        m_top = re.match(r"^///([A-Za-z][A-Za-z0-9_]*)\s*$", s_norm)
        if m_top:
            name = m_top.group(1)
            in_embed = False
            section_kind = name if name in ("Cast", "Locations", "Props") else None
            out.append(raw)
            continue

        # //: line — opens an embed UNLESS it's a `//:<lowercase_name>=<value>` model-typo for a field
        m_emb = re.match(r"^//:([A-Za-z][A-Za-z0-9_]*)\b", s_norm)
        if m_emb:
            name = m_emb.group(1)
            # If this is `//:foo=bar` with a lowercase name AND name not a known embed → field, not embed
            if "=" in s_norm and name and name[0].islower() and name not in EMBED_KINDS:
                # Do NOT set in_embed; let the main parser rewrite it as a field
                out.append(raw)
                continue
            in_embed = True
            out.append(raw)
            continue

        # /:id= line. New-entity detection runs in two cases:
        #   (a) outside any embed (the simple case), OR
        #   (b) inside an embed but the id_value starts with the section's expected entity prefix
        #       (cast_*, loc_*, prop_*). State ids like `base`, `traumatized` stay inside the embed.
        if section_kind and s_norm.startswith("/:id="):
            id_value = s_norm[len("/:id="):].strip()
            entity_prefix = {"Cast": "cast_", "Locations": "loc_", "Props": "prop_"}.get(section_kind, "")
            looks_like_new_entity = (not in_embed) or (entity_prefix and id_value.startswith(entity_prefix))
            if looks_like_new_entity:
                prev = ""
                for back in reversed(out):
                    if back.strip():
                        prev = back.lstrip(); break
                if not prev.startswith(f"///{section_kind}"):
                    out.append(f"///{section_kind}")
                in_embed = False  # leaving any open embed for this new entity
                out.append(raw); continue

        out.append(raw)
    return "\n".join(out)


# -------------------- main parser --------------------
def parse_manifest_v3(text: str) -> DocumentV3:
    text = _expand_mode_b_sections(text)
    doc = DocumentV3()
    cur_top: EntityV3 | None = None
    cur_embed: EntityV3 | None = None

    def active() -> EntityV3 | None:
        return cur_embed if cur_embed is not None else cur_top

    def register_id(entity: EntityV3, value: str, lineno: int) -> None:
        """Index an entity by id with a duplicate diagnostic (audit G12).

        First occurrence wins; later duplicates are kept as entities (their
        fields still parse) but do not shadow the earlier id in `by_id`.
        """
        if value in doc.by_id:
            doc.warnings.append(
                f"line {lineno}: duplicate id {value!r} (already at line {doc.by_id[value].line})"
            )
        else:
            doc.by_id[value] = entity

    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        # Tolerance 1: model occasionally writes `|:field=value` (pipe-colon) instead of `/:field=value`.
        # `|` and `/` are visually adjacent on QWERTY and the model has been observed to swap them.
        # Same for `#:field=value` (some models substitute # for the leading slash mid-block).
        if line.startswith("|:") or line.startswith("#:"):
            line = "/:" + line[2:]
        # Tolerance 2: model occasionally writes `//:<name>=<value>` for what should be a field.
        # The legal `//:` markers are EMBED_KINDS (Pascal_Snake names like //:State, //:Frames). Any
        # `//:<name>=<value>` where name is lower_snake AND not a known embed → rewrite to /:<name>=<value>.
        if line.startswith("//:") and "=" in line:
            head_end = line.find("=")
            head = line[3:head_end]  # name between //: and =
            # if the name is lower_snake (no underscored Pascal_Snake) and not a recognised embed kind
            if head and head[:1].islower() and head not in EMBED_KINDS:
                line = "/:" + line[3:]
        if RE_COMMENT_BLANK.match(line):
            continue

        m = RE_TOP.match(line)
        if m:
            tname = m.group(1)
            if tname not in TOP_KINDS:
                doc.warnings.append(f"line {lineno}: unknown top-level node ///{tname}")
            kind = TOP_KINDS.get(tname, "unknown")
            e = EntityV3(kind=kind, line=lineno)
            doc.entities.append(e)
            cur_top = e
            cur_embed = None
            # World/Project/VisualDirection are singletons — they index themselves immediately by kind
            # (id may or may not be set later)
            doc.by_kind.setdefault(kind, []).append(e)
            continue

        m = RE_EMBED.match(line)
        if m:
            ename = m.group(1)
            spec = EMBED_KINDS.get(ename)
            if spec is None:
                doc.errors.append(f"line {lineno}: unknown embed //:{ename}")
                continue
            if cur_top is None:
                doc.errors.append(f"line {lineno}: //:{ename} with no preceding ///")
                continue
            allowed = spec["under"]
            if cur_top.kind not in allowed:
                doc.errors.append(
                    f"line {lineno}: //:{ename} attached to ///{cur_top.kind} (allowed: {allowed})"
                )
                # still continue parsing, but flag
            e = EntityV3(kind=spec["kind"], parent=cur_top, line=lineno)
            cur_top.embeds.append(e)
            cur_embed = e
            continue

        m = RE_FIELD.match(line)
        if m:
            fname, rest = m.group(1), m.group(2)
            slots, value, has_value, sub = _parse_field_rest(rest)
            target = active()
            if target is None:
                doc.errors.append(f"line {lineno}: /:{fname} with no active node")
                continue
            f = FieldV3(name=fname, slots=slots, value=value, has_value=has_value, sub=sub, line=lineno)
            target.fields.append(f)
            # Hoist /:id and /:name onto the entity. Top-level and embed ids
            # both go through register_id so duplicate `/:id`s always produce
            # a diagnostic instead of silently shadowing (audit G12).
            if fname == "id" and has_value and not target.id:
                target.id = value
                register_id(target, value, lineno)
            if fname == "name" and has_value and not target.name:
                target.name = value
            # Edges from ref-bearing fields
            edges = _emit_edges_for_field(target, f, lineno)
            doc.edges.extend(edges)
            continue

        # Unmatched non-blank, non-comment
        doc.warnings.append(f"line {lineno}: unrecognized: {line[:80]!r}")

    return doc


# -------------------- edge generation --------------------
REF_FIELDS = {
    # field-name : (edge_kind, slot index of the cast/loc/prop ref token, OR "all" if every slot is a ref)
    "cast_present":     ("cast_in_beat",         "all"),
    "props_present":    ("prop_in_beat",         "all"),
    "primary_location": ("beat_at_location",     "all"),
    "location":         ("framed_at_location",   "all"),
    "cast_visible":     ("visible_in_frame",     0),
    "props":            ("prop_in_frame",        0),
    "dialogue":         ("spoken_by",            0),
    "relationships":    ("cast_relates_to",      "all"),
    "scenes_used":      ("entity_used_in_beat",  "all"),
    "trigger_frame":    ("state_triggered_at_frame", "all"),
    "derived_from":     ("derived_from",         "all"),
}


def _emit_edges_for_field(owner: EntityV3, f: FieldV3, lineno: int) -> list[EdgeV3]:
    spec = REF_FIELDS.get(f.name)
    if not spec:
        return []
    kind, where = spec
    src = owner.id or owner.kind
    edges: list[EdgeV3] = []
    if where == "all":
        # All slots are refs (no value, or value not used as a ref)
        for s in f.slots:
            edges.append(EdgeV3(src=src, dst=s, kind=kind, via_field=f.name, line=lineno))
    elif isinstance(where, int):
        if len(f.slots) > where:
            edges.append(EdgeV3(src=src, dst=f.slots[where], kind=kind, via_field=f.name, line=lineno))
        # cast_visible and props also carry a state ref in slot 5 (cast_visible) / slot 1 (props) etc.
        if f.name == "cast_visible" and len(f.slots) >= 6:
            edges.append(EdgeV3(src=src, dst=f.slots[5], kind="in_state", via_field=f.name, line=lineno))
        if f.name == "props" and len(f.slots) >= 2 and f.slots[1] != "none":
            edges.append(EdgeV3(src=src, dst=f.slots[1], kind="prop_held_by", via_field=f.name, line=lineno))
    return edges
