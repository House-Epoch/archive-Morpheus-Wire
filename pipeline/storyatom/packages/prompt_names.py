"""Entity ids in provider prompts read as names; view tokens are dropped.

Story Atom writes picture prose by id (``cast_riko glances at cast_mina``,
``Faces orb_000``) because the graph is the contract and ids never drift.
The image model has no graph: it read ``cast_riko`` as a token and ``orb_000``
as a caption, and on 2026-09-02 one frame came back with "orb 300" printed
in its corner. This module is the last hop before the provider: every id the
graph can name becomes its name plus a short identity tag, and view tokens
that only the reference pack understands are removed. Ids the graph cannot
name are left alone, so nothing is invented.
"""

from __future__ import annotations

import re
from typing import Any, Callable

_ENTITY_ID = re.compile(r"\b(cast|prop|loc|subloc|xtr|crd)_[a-z0-9]+(?:_[a-z0-9]+)*\b")
_VIEW_TOKEN = re.compile(r"\b(?:rad|orb)_\d{3}\b")
_FACES_VIEW = re.compile(r"\bFaces\s+(?:rad|orb)_\d{3}\b[ .,:;-]*", re.IGNORECASE)
_POSSESSIVE = re.compile(r"(\w)'s\b")


def _text(value: Any) -> str:
    return str(value or "").strip()


def entity_names(graph: Any) -> dict[str, str]:
    """``cid -> display name (identity tag)`` for every named entity in the graph."""
    names: dict[str, str] = {}
    for prefix in ("cast_", "prop_", "loc_", "subloc_", "xtr_", "crd_"):
        for row in graph.nodes(prefix):
            cid = _text(row.get("cid"))
            name = _text(row.get("name"))
            if not cid or not name:
                continue
            tag = ""
            if prefix == "cast_":
                bits = [b for b in (_text(row.get("age")), _text(row.get("hair")), _text(row.get("build"))) if b]
                tag = ", ".join(bits[:3])
            names[cid] = f"{name} ({tag})" if tag else name
    return names


def humanize_prompt_ids(prompt: str, names: dict[str, str]) -> str:
    """Replace known ids with names and drop view tokens; unknown ids stay."""
    text = str(prompt or "")
    if not text:
        return text
    text = _FACES_VIEW.sub("", text)
    text = _VIEW_TOKEN.sub("", text)

    seen_tag: set[str] = set()

    def swap(match: re.Match[str]) -> str:
        cid = match.group(0)
        full = names.get(cid)
        if not full:
            return cid
        # the identity tag reads once per prompt; after that the bare name
        if cid in seen_tag:
            return full.split(" (", 1)[0]
        seen_tag.add(cid)
        return full

    text = _ENTITY_ID.sub(swap, text)
    return re.sub(r"[ \t]{2,}", " ", text)


def graph_name_resolver(graph: Any) -> Callable[[str], str]:
    names = entity_names(graph)
    return lambda prompt: humanize_prompt_ids(prompt, names)


__all__ = ["entity_names", "graph_name_resolver", "humanize_prompt_ids"]
