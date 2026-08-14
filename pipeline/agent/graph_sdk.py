"""The surface Morpheus works the graph through: read it, search it, inject into it.

Morpheus is a graph agent — it reads the graph, changes it on request, and
answers questions about it. Story Atom is a separate vendored process that
authors that graph. This module is the one place Morpheus touches either.

**Writes are injections over the authored output, never into it.** Story Atom
owns the authored nodes and regenerates them; an in-place edit is gone the next
time a phase runs, with no record it existed. An inject states what to use
instead, and readers resolve authored + inject. The vendored process is never
patched and its output is never overwritten.

**Fields are validated when the inject is made, not when it is read.** This
module checks each field against ``model_fields`` explicitly, and it has to:
the v5 models are ``extra="ignore"``, not ``extra="forbid"`` (forbid-mode
aborted video_generation after frames had completed), so an unknown field is
dropped in silence rather than raising. An edit naming a field the schema has
no home for fails at the point of the edit, where the agent can report it and
the user can see it, rather than being accepted and quietly discarded later. That silent discard is precisely
how "no field in this update is writable on the graph-v5 cast model" became an
edit that vanished while the agent reported success.

**Every write returns a receipt containing a read-after-write.** Whether an
edit landed is answered by re-reading the resolved graph, not by the agent
saying so. The agent claimed success three times for writes that never
happened; a receipt is the artifact that makes that claim checkable.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pipeline.graph.v5.dirty import plan_dirty
from pipeline.graph.v5.identity_projection import apply_identity_projection
from pipeline.graph.v5.invalidation import merge_dirty
from pipeline.graph.v5.models import DirtyRecord, InjectRecord, NarrativeGraphV5

# Dirty kind -> the collections carrying nodes of that kind, and the id field.
# "entity" spans four collections, matching how the invalidation planner treats
# cast/prop/location/sublocation as one kind.
_COLLECTIONS_BY_KIND: dict[str, tuple[tuple[str, str], ...]] = {
    "entity": (
        ("cast", "cast_id"),
        ("props", "prop_id"),
        ("locations", "location_id"),
        ("sublocations", "location_id"),
    ),
    "scene": (("scenes", "scene_id"),),
    "beat": (("beats", "beat_id"),),
    "frame": (("frames", "frame_id"),),
    "clip": (("video_clips", "clip_id"),),
    "page": (("pages", "page_id"),),
    "story": (("story", "story_id"),),
    "world": (("world", "world_id"),),
}

# Text worth searching on each kind. Kept explicit rather than "every str
# field" so a search cannot start matching ids and hashes and report a hit the
# user cannot see the reason for.
_SEARCHABLE_FIELDS = (
    "name",
    "title",
    "summary",
    "synopsis",
    "premise",
    "logline",
    "description",
    "appearance",
    "image_prompt",
    "initial_action",
    "resolving_action",
    "text",
)


class GraphSDKError(RuntimeError):
    """A read or edit could not be performed, so nothing was changed."""


@dataclass
class EditReceipt:
    """What actually happened, read back from the resolved graph."""

    committed: bool
    kind: str
    target_id: str
    inject_id: str = ""
    written: dict[str, Any] = field(default_factory=dict)
    rejected: dict[str, str] = field(default_factory=dict)
    readback: dict[str, Any] = field(default_factory=dict)
    # Derived nodes the edit also moved, read back from the resolved graph.
    #
    # "committed, and phenotype matches" was how the agent overclaimed: it
    # proved the inject landed on the node it named, and said nothing about the
    # age rows that feed the render cascade. A receipt that cannot see the
    # derived copies will certify an edit whose pixels come out wrong.
    projected: dict[str, Any] = field(default_factory=dict)
    # Downstream media/work marks planned when the inject landed (entity→frame→clip…).
    dirty: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "committed": self.committed,
            "kind": self.kind,
            "target_id": self.target_id,
            "inject_id": self.inject_id,
            "written": self.written,
            "rejected": self.rejected,
            "readback": self.readback,
            "projected": self.projected,
            "dirty": self.dirty,
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class SearchHit:
    kind: str
    target_id: str
    field: str
    excerpt: str


def _locate(graph: NarrativeGraphV5, kind: str, target_id: str) -> tuple[str, int] | None:
    for collection_name, id_field in _COLLECTIONS_BY_KIND.get(kind, ()):
        container = getattr(graph, collection_name, None)
        if container is None:
            continue
        if not isinstance(container, list):
            if str(getattr(container, id_field, "")) == target_id:
                return collection_name, -1
            continue
        for index, item in enumerate(container):
            if str(getattr(item, id_field, "")) == target_id:
                return collection_name, index
    return None


def _id_tokens(value: Any) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", str(value or "").lower()) if t}


def _all_ids(graph: NarrativeGraphV5, kind: str) -> list[str]:
    found: list[str] = []
    for collection_name, id_field in _COLLECTIONS_BY_KIND.get(kind, ()):
        container = getattr(graph, collection_name, None)
        if container is None:
            continue
        items = container if isinstance(container, list) else [container]
        for item in items:
            value = str(getattr(item, id_field, "") or "")
            if value:
                found.append(value)
    return found


def _locate_forgiving(
    graph: NarrativeGraphV5, kind: str, target_id: str
) -> tuple[tuple[str, int] | None, str]:
    """Locate a node, tolerating an id the agent rebuilt from a name.

    The model reconstructs ids out of display names — "Julie Rivera" becomes
    `cast_julie_rivera` — even on the turn straight after resolve_reference
    handed it `cast_julie` at score 1.0. Observed on every single live run of
    the Phycho Cheer hair edit, on the read AND then again on the write.

    Matching is token containment, not fuzzy scoring: {cast, julie} is a subset
    of {cast, julie, rivera}, which is an exact statement rather than a guess,
    and it only resolves when EXACTLY ONE node qualifies. Returns the location
    plus the canonical id, so callers can report the correction.

    Deliberately NOT used by `_locate` itself, because `resolve_injects` binds
    each inject to its target: a near miss there would silently apply an edit
    to the wrong node on every subsequent graph read.
    """
    exact = _locate(graph, kind, target_id)
    if exact is not None:
        return exact, str(target_id)

    want = _id_tokens(target_id)
    if not want:
        return None, str(target_id)
    near = [
        real
        for real in _all_ids(graph, kind)
        if (tokens := _id_tokens(real)) and (tokens <= want or want <= tokens)
    ]
    if len(near) != 1:
        return None, str(target_id)
    return _locate(graph, kind, near[0]), near[0]


def _node_at(graph: NarrativeGraphV5, collection_name: str, index: int) -> Any:
    container = getattr(graph, collection_name)
    return container if index < 0 else container[index]


def resolve_injects(graph: NarrativeGraphV5) -> NarrativeGraphV5:
    """The graph as it reads with active injects applied — authored + overrides.

    Injects apply in list order, so a later inject on the same field wins.
    Dict-valued fields merge, so setting one phenotype key keeps the others.
    """
    resolved = graph
    for inject in graph.injects:
        if inject.status != "active":
            continue
        located = _locate(resolved, inject.kind, inject.target_id)
        if located is None:
            continue
        collection_name, index = located
        existing = _node_at(resolved, collection_name, index)
        permitted = set(existing.__class__.model_fields)
        merged = existing.model_dump(mode="json")
        changed = False
        for key, value in inject.fields.items():
            if key not in permitted:
                continue
            if isinstance(merged.get(key), dict) and isinstance(value, dict):
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = value
            changed = True
        if not changed:
            continue
        rebuilt = existing.__class__.model_validate(merged)
        if index < 0:
            resolved = resolved.model_copy(update={collection_name: rebuilt})
        else:
            updated = list(getattr(resolved, collection_name))
            updated[index] = rebuilt
            resolved = resolved.model_copy(update={collection_name: updated})

    # An inject names one node; an identity fact lives on several. Projecting
    # here — rather than in the Studio adapter — is what makes the Cast tab,
    # the render prompt and the agent's own read-back agree, because all three
    # already come through this function. Doing it in the projection layer
    # would have fixed the card while the pixels stayed wrong.
    return apply_identity_projection(graph, resolved)


class GraphSDK:
    """Read, search and inject — the whole surface, over one project."""

    def __init__(self, project_root: Path) -> None:
        self.project_root = Path(project_root)

    # ── paths ───────────────────────────────────────────────────────────

    @property
    def graph_path(self) -> Path:
        return self.project_root / "graph" / "narrative_graph.v5.json"

    # ── read ────────────────────────────────────────────────────────────

    def authored(self) -> NarrativeGraphV5:
        """The graph exactly as Story Atom left it, injects not applied."""
        try:
            payload = json.loads(self.graph_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise GraphSDKError(f"cannot read the graph: {exc}") from exc
        return NarrativeGraphV5.model_validate(payload)

    def graph(self) -> NarrativeGraphV5:
        """The effective graph: authored output with active injects resolved.

        This is what every reader should use. Reading the authored graph
        directly is how the Studio and the render prompt end up disagreeing.
        """
        return resolve_injects(self.authored())

    def node(self, kind: str, target_id: str) -> dict[str, Any]:
        """One node as it effectively reads. Raises when it does not exist."""
        graph = self.graph()
        located, canonical = _locate_forgiving(graph, kind, target_id)
        if located is None:
            known = sorted(_all_ids(graph, kind))[:12]
            detail = f"no {kind} node named {target_id!r}"
            if known:
                detail += f"; known ids include: {', '.join(known)}"
            raise GraphSDKError(detail)
        payload = _node_at(graph, *located).model_dump(mode="json")
        if canonical != str(target_id):
            payload["resolved_from"] = {
                "requested_id": str(target_id),
                "canonical_id": canonical,
            }
        return payload

    def search(self, query: str, *, kinds: tuple[str, ...] = (), limit: int = 25) -> list[SearchHit]:
        """Find nodes whose text mentions the query — how prose becomes ids.

        The agent is usually handed a name, not an id ("Captain Ines Varo", "the
        rig"). Without this it guesses, and a guessed id edits the wrong node.
        """
        needle = str(query or "").strip().lower()
        if not needle:
            return []
        graph = self.graph()
        wanted = set(kinds) or set(_COLLECTIONS_BY_KIND)
        hits: list[SearchHit] = []
        for kind in sorted(wanted):
            for collection_name, id_field in _COLLECTIONS_BY_KIND.get(kind, ()):
                container = getattr(graph, collection_name, None)
                if container is None:
                    continue
                items = container if isinstance(container, list) else [container]
                for item in items:
                    payload = item.model_dump(mode="json")
                    node_id = str(payload.get(id_field) or "")
                    for name in _SEARCHABLE_FIELDS:
                        value = payload.get(name)
                        if not isinstance(value, str) or not value.strip():
                            continue
                        if needle in value.lower() or needle in node_id.lower():
                            hits.append(
                                SearchHit(kind, node_id, name, value.strip()[:240])
                            )
                            break
                    if len(hits) >= limit:
                        return hits
        return hits

    # ── write ───────────────────────────────────────────────────────────

    def edit(
        self,
        kind: str,
        target_id: str,
        fields: dict[str, Any],
        *,
        reason: str = "",
        actor: str = "",
        created_at: str = "",
    ) -> EditReceipt:
        """Inject an edit over the authored node, and read it back.

        Never writes the authored values. Returns a receipt whose ``readback``
        comes from re-resolving the graph, so "did it land" is answered by the
        graph rather than by whoever asked for the edit.
        """
        if not str(target_id or "").strip():
            return EditReceipt(False, kind, target_id, error="an edit needs a target id")
        if not fields:
            return EditReceipt(False, kind, target_id, error="an edit needs at least one field")

        graph = self.authored()
        located, canonical = _locate_forgiving(graph, kind, target_id)
        if located is None:
            known = sorted(_all_ids(graph, kind))[:12]
            detail = f"no {kind} node named {target_id!r}"
            if known:
                detail += f"; known ids include: {', '.join(known)}"
            return EditReceipt(False, kind, target_id, error=detail)
        # The inject is written against the canonical id, never the id the
        # caller guessed — `resolve_injects` matches exactly, so an inject
        # targeting `cast_julie_rivera` would resolve against nothing forever.
        target_id = canonical
        existing = _node_at(graph, *located)
        permitted = set(existing.__class__.model_fields)

        written: dict[str, Any] = {}
        rejected: dict[str, str] = {}
        for key, value in fields.items():
            if key in permitted:
                written[key] = value
            else:
                rejected[key] = (
                    f"{existing.__class__.__name__} has no field {key!r}; "
                    f"available: {', '.join(sorted(permitted))[:200]}"
                )
        if not written:
            # Validated at creation: an edit with nothing writable never becomes
            # an inject, so it cannot be reported as applied and later found
            # missing.
            return EditReceipt(
                False, kind, target_id, rejected=rejected,
                error="no field in this edit is writable on the target node",
            )

        # Type-check by building the node the inject would produce. A bad value
        # fails here rather than poisoning every later graph load.
        probe = existing.model_dump(mode="json")
        for key, value in written.items():
            if isinstance(probe.get(key), dict) and isinstance(value, dict):
                probe[key] = {**probe[key], **value}
            else:
                probe[key] = value
        try:
            existing.__class__.model_validate(probe)
        except Exception as exc:  # noqa: BLE001 - surfaced to the caller
            return EditReceipt(
                False, kind, target_id, rejected=rejected,
                error=f"the edited node would be invalid: {exc}"[:400],
            )

        inject = InjectRecord(
            inject_id=f"inj_{uuid.uuid4().hex[:12]}",
            kind=kind,  # type: ignore[arg-type]
            target_id=target_id,
            fields=written,
            reason=reason,
            actor=actor,
            created_at=created_at,
        )
        # One atomic save: inject + dirty cascade. Media workflows read
        # graph.dirty; without this an inject can land while render lanes
        # still believe the project is clean.
        next_graph = graph.model_copy(update={"injects": [*graph.injects, inject]})
        dirty_reason = reason or "morpheus_inject"
        try:
            planned: list[DirtyRecord] = plan_dirty(
                next_graph,
                kind=kind,
                target_id=target_id,
                reason=dirty_reason,
            )
            next_graph = merge_dirty(next_graph, planned)
        except (KeyError, ValueError, TypeError):
            planned = []
        self._save(next_graph)

        readback = self.node(kind, target_id)
        landed = {
            key: readback.get(key)
            for key in written
            if _matches(readback.get(key), written[key])
        }
        dirty_payload = [
            {
                "kind": item.kind,
                "target_id": item.target_id,
                "reason": item.reason,
                "source_id": item.source_id,
            }
            for item in planned
        ]
        return EditReceipt(
            committed=len(landed) == len(written),
            kind=kind,
            target_id=target_id,
            inject_id=inject.inject_id,
            written=landed,
            rejected=rejected,
            readback={key: readback.get(key) for key in written},
            projected=self._projected_identity(kind, target_id),
            dirty=dirty_payload,
            error="" if len(landed) == len(written) else "the read-after-write did not match",
        )

    def _projected_identity(self, kind: str, target_id: str) -> dict[str, Any]:
        """Effective physiology on the age rows the edited cast owns.

        Read from the resolved graph, so it reports what the render cascade
        will actually be handed rather than what the edit intended.
        """
        if kind != "entity":
            return {}
        try:
            ages = [
                age for age in self.graph().ages if age.cast_id == target_id
            ]
        except Exception:  # noqa: BLE001 - a receipt must not fail the edit
            return {}
        return {
            age.age_id: dict(age.physiological or {})
            for age in ages
            if age.physiological
        }

    def withdraw(self, inject_id: str) -> bool:
        """Turn an inject off without erasing that it was made."""
        graph = self.authored()
        updated = [
            item.model_copy(update={"status": "withdrawn"})
            if item.inject_id == inject_id
            else item
            for item in graph.injects
        ]
        if updated == list(graph.injects):
            return False
        self._save(graph.model_copy(update={"injects": updated}))
        return True

    def injects(self, *, include_withdrawn: bool = False) -> list[InjectRecord]:
        return [
            item
            for item in self.authored().injects
            if include_withdrawn or item.status == "active"
        ]

    def _save(self, graph: NarrativeGraphV5) -> None:
        self.graph_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.graph_path.with_suffix(".tmp")
        tmp.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(self.graph_path)


def _matches(actual: Any, requested: Any) -> bool:
    """Did the requested value survive into the read-back?

    Dict fields merge, so the check is containment rather than equality — a
    phenotype edit that kept the other descriptors still landed.
    """
    if isinstance(requested, dict) and isinstance(actual, dict):
        return all(actual.get(key) == value for key, value in requested.items())
    return actual == requested


__all__ = [
    "EditReceipt",
    "GraphSDK",
    "GraphSDKError",
    "SearchHit",
    "resolve_injects",
]
