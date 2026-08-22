"""The Morpheus agent changing the story, in the user's own words.

A user reads a page and says *"make the crow a cat"*. That sentence has to
become three separate things, and this module is where the last two live:

1. finding which node they meant — :func:`find_nodes`, because "the crow" is
   not a cid and the agent should not have to guess ``cast_crow``;
2. writing the change into the Story Atom graph — :func:`edit_node`, keeping
   the copy it replaced;
3. saying what that change costs — :func:`edit_impact`, because an edit to a
   cast member is also an instruction to redraw their reference sheet and every
   shot they appear in, and an edit that quietly skipped that would leave a cat
   in the script and a crow in the pictures.

Point 3 is the part worth being careful about. Morpheus already invalidates
correctly: :meth:`StoryAtomGraph.unit_input_hash` folds each subject's own
reference fingerprint into the shot's, so once a cast reference re-renders, the
shots showing that cast member stop matching their artifacts and are redrawn —
and nothing else is. This module does not re-implement that. It *predicts* it,
so the answer the user gets before approving is the same one the renderer will
reach after.

The prediction is structural rather than a hash comparison. Editing a cast node
changes the authored content its reference sheet was drawn from, so that sheet
is stale by construction — no stamp needs to be consulted to know it, and a
reference drawn before fingerprints existed (which
:meth:`~StoryAtomGraph.unit_is_current` deliberately treats as current, so that
"I cannot tell" never silently spends money) would otherwise be reported as
fine when it is not.

Nothing here prices the work. The spend plan prices the work. This says what
changed and what has to be drawn again; :func:`~pipeline.ensemble.spend
.finalize_spend_plan` remains the one place a dollar figure comes from.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pipeline.storyatom.graph_edit import (
    GraphEdit,
    GraphEditError,
    resolve_project_graph_path,
    set_node_fields,
)
from pipeline.storyatom.graph_handle import StoryAtomGraph, open_story_atom_graph

LOGGER = logging.getLogger(__name__)

#: Editing one of these re-draws the thing itself and everything showing it.
_REFERENCE_PREFIXES = ("cast_", "age_", "state_", "prop_", "mode_", "loc_", "subloc_")

#: Fields a user edit is allowed to reach. Everything here is authored prose or
#: authored structure -- the words Story Atom wrote, which is exactly what a
#: user is entitled to disagree with. Ids, wave/run provenance and the tag block
#: are excluded: renaming a cid does not rename the edges pointing at it, so an
#: edit that touched ``cid`` would detach a node from its own story.
_PROTECTED_FIELDS = frozenset(
    {"cid", "guid", "tags", "wave", "run", "version", "authored_by", "cid_history"}
)


@dataclass(frozen=True, slots=True)
class NodeMatch:
    """One node a user's phrase could have meant."""

    cid: str
    type: str
    name: str
    matched_on: str

    def to_dict(self) -> dict[str, Any]:
        return {"cid": self.cid, "type": self.type, "name": self.name, "matchedOn": self.matched_on}


@dataclass
class EditImpact:
    """What has to be drawn again because the story changed."""

    references: list[str] = field(default_factory=list)
    frames: list[str] = field(default_factory=list)
    panels: list[str] = field(default_factory=list)
    clips: list[str] = field(default_factory=list)
    #: Shots that talk about this node in prose without binding it as cast or
    #: prop. Editing the node does not reach them -- see :func:`edit_impact`.
    mentions: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.references) + len(self.frames) + len(self.panels) + len(self.clips)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "references": list(self.references),
            "frames": list(self.frames),
            "panels": list(self.panels),
            "clips": list(self.clips),
            "total": self.total,
            "note": (
                "These re-render on the next paid run for their stage. "
                "Cost comes from the spend plan, not from this report."
            ),
        }
        if self.mentions:
            payload["mentions"] = list(self.mentions)
            payload["mentionsNote"] = (
                f"{len(self.mentions)} shot(s) describe this in prose but do not bind it as "
                "cast or prop, so editing this node alone will not change what they draw. "
                "Their description text has to be edited too."
            )
        return payload


def is_story_atom_project(project_dir: Path | str) -> bool:
    """Does this project keep its truth in a Story Atom graph?"""
    return resolve_project_graph_path(project_dir) is not None


def uses_story_atom_authority(project_dir: Path | str) -> bool:
    """True when Morpheus must not fall back to graph-v5 / legacy GraphStore.

    Active projects are a simple gated runner of the Story Atom vendor: package
    fields map to media APIs and charging. Evidence of Story Atom authority:

    * a readable authored Story Atom graph, or
    * a Story Atom sandbox on disk (even before nodes are ready), or
    * onboarding that selects ``storyatom`` (the product default).

    Graph-v5 remains only for explicit ``ensemble`` projects with no Story Atom
    sandbox. A directory with no onboarding and no sandbox is not assumed to be
    Story Atom — that keeps legacy GraphStore fixtures and pre-intake paths
    from being rewritten into a vendor runner they never opted into.
    """
    root = Path(project_dir)
    if is_story_atom_project(root):
        return True
    try:
        from pipeline.storyatom.v15_graph import find_sandbox_dir

        if find_sandbox_dir(root) is not None:
            return True
    except Exception:  # noqa: BLE001 - authority probe must stay fail-closed
        pass
    config_path = root / "source_files" / "onboarding_config.json"
    if not config_path.is_file():
        return False
    try:
        from pipeline.project_runtime_config import (
            STORY_ENGINE_ENSEMBLE,
            read_story_engine,
        )

        return read_story_engine(root) != STORY_ENGINE_ENSEMBLE
    except Exception:  # noqa: BLE001
        return False


def _node_name(node: dict[str, Any]) -> str:
    for key in ("name", "title", "label"):
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _aliases(node: dict[str, Any]) -> list[str]:
    """Story Atom records every phrase the source used for a node."""
    out: list[str] = []
    for entry in node.get("aliases") or []:
        if isinstance(entry, dict):
            text = entry.get("expression")
        else:
            text = entry
        if isinstance(text, str) and text.strip():
            out.append(text.strip())
    return out


def find_nodes(
    sa: StoryAtomGraph, query: str, *, prefix: str = "", limit: int = 10
) -> list[NodeMatch]:
    """Which nodes a phrase could mean, best match first.

    Aliases carry the weight here. A user says "the crow" and Story Atom's node
    is named "the crow", but they may equally say "the bird following her" --
    which is not the name and *is* an alias, because the source said it and the
    cast agent recorded it.
    """
    needle = str(query or "").strip().lower()
    if not needle:
        return []

    matches: list[tuple[int, NodeMatch]] = []
    for node in sa.nodes(prefix or ""):
        cid = str(node.get("cid") or "")
        if not cid:
            continue
        name = _node_name(node)
        rank, matched_on = _rank(needle, cid, name, _aliases(node))
        if rank is None:
            continue
        matches.append(
            (rank, NodeMatch(cid=cid, type=str(node.get("type") or ""), name=name, matched_on=matched_on))
        )

    matches.sort(key=lambda pair: (pair[0], pair[1].cid))
    return [match for _, match in matches[:limit]]


def _rank(needle: str, cid: str, name: str, aliases: list[str]) -> tuple[int | None, str]:
    """Lower is better. ``None`` means no match at all."""
    if cid.lower() == needle:
        return 0, "cid"
    if name.lower() == needle:
        return 1, "name"
    for alias in aliases:
        if alias.lower() == needle:
            return 2, f"alias:{alias}"
    if needle in cid.lower():
        return 3, "cid"
    if name and needle in name.lower():
        return 4, "name"
    for alias in aliases:
        if needle in alias.lower():
            return 5, f"alias:{alias}"
    return None, ""


def edit_impact(sa: StoryAtomGraph, cid: str) -> EditImpact:
    """What editing ``cid`` forces to be drawn again.

    Structural, not a hash comparison -- see the module docstring. A cast edit
    invalidates that cast's reference sheet by construction, and the shots that
    show them follow from their subject lists.
    """
    target = str(cid).strip()
    impact = EditImpact()
    if not target:
        return impact

    if target.startswith(_REFERENCE_PREFIXES):
        impact.references.append(target)

    # Which shots show this thing, read through the same parser the renderer
    # and the fingerprint use. A subject is written as the phrase "cast_keeper
    # at age_keeper_adult", so matching the raw subject strings against a cid
    # finds nothing -- and would report a cast edit as costing no redraws at
    # all, which is the most expensive kind of wrong answer to give someone
    # before they approve a change.
    owner = _owning_cast(sa, target) or target
    for picture in sa.pictures():
        references = sa.frame_reference_ids(picture)
        shown: set[str] = set()
        for entry in references.get("cast") or []:
            shown.update(
                str(entry.get(key) or "").strip()
                for key in ("cast_id", "age_id", "state_id")
            )
        shown.update(str(prop or "").strip() for prop in references.get("props") or [])
        shown.update(str(mode or "").strip() for mode in references.get("prop_modes") or [])
        shown.add(str(references.get("location") or "").strip())
        shown.add(picture.location_id or "")
        shown.discard("")

        if not ({target, owner} & shown or picture.cid == target):
            # Described but not bound. Story Atom can write a panel whose prose
            # says "a crow watches from the ledge" without listing the crow in
            # `cast_age_state`, and that shot draws the crow from the sentence
            # alone. Reporting it as unaffected would be true of the graph and
            # false of the picture: the user would rename the node, approve a
            # redraw of one reference sheet, and still be looking at a crow.
            if _mentions(sa, picture.cid, target):
                impact.mentions.append(picture.cid)
            continue
        bucket = impact.panels if str(picture.kind or "") == "panel" else impact.frames
        bucket.append(picture.cid)

    # Every redrawn frame is a frame its clip animates.
    clip_sources = {*impact.frames}
    for picture in sa.pictures():
        if picture.cid in clip_sources and picture.video_prompt:
            impact.clips.append(picture.cid)

    return impact


#: Panel and frame fields holding words a renderer will actually draw from.
_PROSE_FIELDS = ("description", "body", "staging", "composition", "focus", "prompt")


def _mentions(sa: StoryAtomGraph, picture_cid: str, target: str) -> bool:
    """Does this shot describe ``target`` in prose without binding it?

    Matched on the node's own words -- its name and the distinctive part of its
    cid -- rather than on any substring, so ``cast_crow`` is not found inside
    every sentence containing the letters "row".
    """
    node = sa.node(target) or {}
    needles = {str(node.get("name") or "").strip().lower()}
    stem = target.split("_", 1)[-1].replace("_", " ").strip().lower()
    needles.add(stem)
    needles.discard("")
    if not needles:
        return False

    shot = sa.node(picture_cid) or {}
    text = " ".join(
        str(shot.get(key) or "") for key in _PROSE_FIELDS if not str(key).endswith("_display")
    ).lower()
    if not text:
        return False
    # Word-boundary-ish: a needle must sit between non-letters.
    return any(
        f" {needle} " in f" {text} ".replace(",", " ").replace(".", " ").replace("'s", " ")
        for needle in needles
    )


def _owning_cast(sa: StoryAtomGraph, cid: str) -> str:
    """The cast member an ``age_``/``state_`` node belongs to, if any."""
    if not cid.startswith(("age_", "state_")):
        return ""
    node = sa.node(cid) or {}
    for key in ("cast", "cast_id", "owner"):
        value = node.get(key)
        if isinstance(value, str) and value.strip().startswith("cast_"):
            return value.strip()
    for member in sa.cast():
        member_cid = str(member.get("cid") or "")
        if member_cid and cid.startswith(f"{member_cid.replace('cast_', 'age_')}"):
            return member_cid
        if member_cid and member_cid.removeprefix("cast_") in cid:
            return member_cid
    return ""


def edit_node(
    project_dir: Path | str,
    cid: str,
    updates: dict[str, Any],
    *,
    reason: str = "",
    actor: str = "morpheus",
) -> dict[str, Any]:
    """Change one node's authored fields and say what that costs in redraws.

    The impact is measured against the graph *before* the write, so it reports
    the shots that showed the crow rather than the shots that now show a cat --
    which are the same shots, but only because a rename does not move anyone
    between scenes. Reading first also means a rejected edit reports nothing.
    """
    target = str(cid).strip()
    if not target:
        raise GraphEditError("a node edit needs a cid")
    if not isinstance(updates, dict) or not updates:
        raise GraphEditError(f"no fields given to change on {target}")

    blocked = sorted(set(updates) & _PROTECTED_FIELDS)
    if blocked:
        raise GraphEditError(
            f"{', '.join(blocked)} identify the node rather than describe it and cannot be edited; "
            "edges point at the cid and would be left pointing at nothing"
        )

    sa = open_story_atom_graph(project_dir)
    before = sa.node(target)
    if before is None:
        raise GraphEditError(f"no node {target} in the graph")
    impact = edit_impact(sa, target)
    previous = {key: before.get(key) for key in updates}

    edit: GraphEdit = set_node_fields(
        project_dir, target, updates, reason=reason or f"user edit to {target}", actor=actor
    )

    LOGGER.info(
        "story_graph_agent_edit cid=%s fields=%s redraws=%d backup=%s",
        target,
        ",".join(sorted(updates)),
        impact.total,
        edit.backup.name,
    )
    return {
        "cid": target,
        "type": str(before.get("type") or ""),
        "changed": sorted(updates),
        "previous": previous,
        "now": dict(updates),
        "edit": edit.to_dict(),
        "impact": impact.to_dict(),
    }


__all__ = [
    "EditImpact",
    "GraphEditError",
    "NodeMatch",
    "edit_impact",
    "edit_node",
    "find_nodes",
    "is_story_atom_project",
    "uses_story_atom_authority",
]
