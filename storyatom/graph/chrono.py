"""Canonical Chrono order and temporal grounding against the chr_ spine.

`registry(..., "chr_")` is an inventory listing. Anything that walks story time
must use `ordered_chrono_events`, which reads Chrono-authored sequence and fails
closed when that sequence cannot be read. This module does not mint events,
does not invent order, and does not rewrite agent fields.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from storyatom import canon
from storyatom.store.db import Node, Store
from storyatom.store.query import chr_ids_in_applies, registry

__all__ = [
    "LENS_COVERAGE",
    "TEMPORAL_NAMESPACES",
    "AmbiguousChronoOrder",
    "TemporalFault",
    "compress_chr_ids",
    "coverage_matrix",
    "lens_coverage",
    "ordered_chrono_events",
    "story_seq",
    "temporal_grounding_problems",
]


class AmbiguousChronoOrder(ValueError):
    """Chrono order cannot be recovered from authored fields and identity."""


@dataclass(frozen=True)
class TemporalFault:
    cid: str
    reason: str


# Namespaces whose facts are only true at story-time. Persistent identities
# (cast_, loc_, prop_, lore_, rel_ objects, …) are allowed to exist without a
# chr_ coordinate; their manifestations are not.
TEMPORAL_NAMESPACES: tuple[str, ...] = (
    "vw_",
    "dlgx_",
    "mov_",
    "state_",
    "state_trigger_",
    "scene_",
    "page_",
    "cut_",
    "beat_",
)

# Derived coverage rows. Keys are diagnostic labels, not agent names.
LENS_COVERAGE: tuple[tuple[str, str, str], ...] = (
    ("chrono", "chr_", "self"),
    ("viewer", "vw_", "chr_id"),
    ("dialogue", "dlgx_", "chr_id"),
    ("motion", "mov_", "chr_events"),
    ("state", "state_", "applies"),
    ("scene", "scene_", "events"),
    ("beat", "beat_", "source_events"),
)


def story_seq(node: Node) -> int:
    """Global story order for one chr_ bullet: the mint ordinal in the cid.

    `chr_0042` is happening 42. `lane_seq` is the only other clock, and it is
    within-lane, not a second global chronology. An optional `story_seq` field
    is accepted only as redundant validation: it must equal that ordinal.
    """
    parsed = canon.parse(node.cid)
    if parsed is None or parsed.ordinal is None:
        raise AmbiguousChronoOrder(f"{node.cid} has no readable Chrono ordinal")
    explicit = (node.fields or {}).get("story_seq")
    if explicit is None:
        return parsed.ordinal
    if not isinstance(explicit, int) or isinstance(explicit, bool) or explicit != parsed.ordinal:
        raise AmbiguousChronoOrder(
            f"{node.cid} story_seq {explicit!r} disagrees with cid ordinal {parsed.ordinal}"
        )
    return parsed.ordinal


def ordered_chrono_events(store: Store, *, scope: str | None = None) -> list[Node]:
    """chr_ bullets in Chrono-authored story order for this scope.

    Fail closed on unreadable identity or a `story_seq` that disagrees with the
    cid. Parallel lanes still occupy one global mint sequence; `lane_seq` is
    within-lane and is not a second chronology.
    """
    nodes = [node for node in registry(store, "chr_", scope=scope) if node.cid.startswith("chr_")]
    keyed: list[tuple[int, Node]] = []
    seen: dict[int, str] = {}
    for node in nodes:
        seq = story_seq(node)
        previous = seen.get(seq)
        if previous is not None:
            raise AmbiguousChronoOrder(
                f"story_seq {seq} is claimed by both {previous} and {node.cid}"
            )
        seen[seq] = node.cid
        keyed.append((seq, node))
    keyed.sort(key=lambda item: item[0])
    return [node for _seq, node in keyed]


def compress_chr_ids(cids: Sequence[str], *, ordered: Sequence[str] | None = None) -> list[tuple[str, str]]:
    """Collapse an explicit membership list into contiguous ranges.

    Canonical truth stays the id set. Ranges are a derived presentation.
    """
    if not cids:
        return []
    unique: list[str] = []
    seen: set[str] = set()
    for cid in cids:
        if cid not in seen:
            seen.add(cid)
            unique.append(cid)
    if ordered is None:
        ordered = unique
    index = {cid: i for i, cid in enumerate(ordered)}
    ranked = sorted((index[cid], cid) for cid in unique if cid in index)
    if not ranked:
        return []
    ranges: list[tuple[str, str]] = []
    start_i, start_cid = ranked[0]
    prev_i, end_cid = ranked[0]
    for pos, cid in ranked[1:]:
        if pos == prev_i + 1:
            prev_i, end_cid = pos, cid
            continue
        ranges.append((start_cid, end_cid))
        start_i, start_cid = pos, cid
        prev_i, end_cid = pos, cid
    ranges.append((start_cid, end_cid))
    return ranges


def _chr_refs(fields: dict, key: str) -> list[str]:
    if key == "applies":
        return chr_ids_in_applies(fields)
    if key == "self":
        return []
    value = fields.get(key)
    if isinstance(value, str) and value.startswith("chr_"):
        return [value]
    if isinstance(value, (list, tuple)):
        out: list[str] = []
        for item in value:
            if isinstance(item, str) and item.startswith("chr_"):
                out.append(item)
            elif isinstance(item, dict):
                cid = item.get("chr_id") or item.get("cid") or item.get("id")
                if isinstance(cid, str) and cid.startswith("chr_"):
                    out.append(cid)
                for bound in ("from_chr", "to_chr"):
                    end = item.get(bound)
                    if isinstance(end, str) and end.startswith("chr_"):
                        out.append(end)
        return out
    return []


def lens_coverage(store: Store, prefix: str, field: str, *, scope: str | None = None) -> set[str]:
    """chr_ ids a lens has accepted, derived from stored fields."""
    covered: set[str] = set()
    if field == "self":
        return {node.cid for node in ordered_chrono_events(store, scope=scope)}
    for node in registry(store, prefix, scope=scope):
        if prefix == "chr_":
            covered.add(node.cid)
            continue
        covered.update(_chr_refs(node.fields or {}, field))
    return covered


def coverage_matrix(store: Store, *, scope: str | None = None) -> dict[str, set[str]]:
    """Derived completeness view: lens label → accepted chr_ ids."""
    return {
        label: lens_coverage(store, prefix, field, scope=scope)
        for label, prefix, field in LENS_COVERAGE
    }


def temporal_grounding_problems(store: Store, *, scope: str | None = None) -> list[TemporalFault]:
    """Every time-dependent node must resolve onto declared chr_ ids.

    Persistent entities are not in this list. The runtime judges structure, not
    whether the interpretation is good.
    """
    try:
        known = {node.cid for node in ordered_chrono_events(store, scope=scope)}
    except AmbiguousChronoOrder as exc:
        return [TemporalFault("chr_", str(exc))]
    if not known:
        return []
    faults: list[TemporalFault] = []
    field_by_prefix = {
        "vw_": "chr_id",
        "dlgx_": "chr_id",
        "mov_": "chr_events",
        "state_": "applies",
        "state_trigger_": "on",
        "scene_": "events",
        "page_": "events",
        "cut_": "events",
        "beat_": "source_events",
    }
    for prefix in TEMPORAL_NAMESPACES:
        field = field_by_prefix[prefix]
        for node in registry(store, prefix, scope=scope):
            refs = _chr_refs(node.fields or {}, field)
            if not refs:
                faults.append(TemporalFault(node.cid, f"no {field} chr_ coordinate"))
                continue
            for cid in refs:
                if cid not in known:
                    faults.append(TemporalFault(node.cid, f"{field} names unknown {cid}"))
    return faults
