"""Editing the Story Atom graph in place, with the previous copy kept.

The graph is truth. When the Morpheus agent changes something — because a user
read a line they did not like and asked for it to be different — the change is
written into the graph itself, and the copy it replaced is kept so it can be
restored later.

This replaces the inject overlay. graph-v5 stored agent edits as a separate
``injects`` list resolved over the graph on every read, with an identity
projection fanning one cast edit out onto derived rows. That existed because v5
was a translated copy that Story Atom would overwrite on its next run, so an
edit written into it could not survive. Editing Story Atom's own graph removes
the reason: Story Atom is designed to work from what is in the graph, so an edit
made before a stage runs is simply picked up by that stage, and one made after
is read by whatever reads the graph next. There is no overlay to resolve, no
projection to fan out, and no second copy to disagree with the first.

Invalidation follows for free. Every artifact is stamped with a hash of the
inputs that produced it (:meth:`StoryAtomGraph.unit_input_hash`), so a picture
whose prompt this module just changed no longer matches its artifact and is
re-rendered — while every untouched picture still matches and is not re-billed.

> The backup is deliberately **not** written next to the graph. Story Atom
> packages scope-suffixed siblings (``project_graph.short-film.json``) and
> :func:`~pipeline.storyatom.v15_graph.load_project_graph` globs
> ``project_graph.*.json`` to find them — so a backup named that way in that
> directory could be selected *as the graph*. Backups live in a subdirectory,
> which the glob does not reach.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from core.storyatom_paths import resolve_story_atom_graph_path

LOGGER = logging.getLogger(__name__)

#: Where replaced copies are kept. Outside the ``project_graph.*.json`` glob.
BACKUP_DIR_NAME = "backups"


class GraphEditError(RuntimeError):
    """The Story Atom graph could not be edited."""


@dataclass(frozen=True, slots=True)
class GraphEdit:
    """What one edit did, and what it replaced."""

    path: Path
    backup: Path
    reason: str
    actor: str
    changed_cids: tuple[str, ...]

    @property
    def graph_path(self) -> Path:
        return self.path

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path.as_posix(),
            "backup": self.backup.as_posix(),
            "reason": self.reason,
            "actor": self.actor,
            "changedCids": list(self.changed_cids),
        }


resolve_project_graph_path = resolve_story_atom_graph_path


def backup_dir(project_dir: Path | str) -> Path | None:
    path = resolve_project_graph_path(project_dir)
    return None if path is None else path.parent / BACKUP_DIR_NAME


def list_graph_backups(project_dir: Path | str) -> list[Path]:
    """Every replaced copy, newest first."""
    root = backup_dir(project_dir)
    if root is None or not root.is_dir():
        return []
    return sorted(root.glob("*.json"), reverse=True)


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _write_graph_json(path: Path, payload: dict[str, Any]) -> None:
    """Write ``payload`` to ``path`` atomically, tolerating transient Windows/OneDrive locks."""
    serialized = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False)
    tmp = path.with_name(f"{path.stem}_tmp_{os.getpid()}_{_timestamp()}.tmp")
    try:
        tmp.write_text(serialized, encoding="utf-8")
        last_exc: OSError | None = None
        for attempt in range(8):
            try:
                if path.exists():
                    try:
                        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
                    except OSError:
                        pass
                os.replace(tmp, path)
                return
            except PermissionError as exc:
                last_exc = exc
                time.sleep(0.04 * (attempt + 1))
        # Fallback for cloud-synced folders (e.g., OneDrive) that block atomic rename
        # while allowing direct in-place file writes.
        try:
            path.write_text(serialized, encoding="utf-8")
            tmp.unlink(missing_ok=True)
            return
        except OSError:
            if last_exc is not None:
                raise last_exc
            raise
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise GraphEditError(f"could not write {path}: {exc}") from exc


def apply_graph_edit(
    project_dir: Path | str,
    mutate: Callable[[dict[str, Any]], Any],
    *,
    reason: str = "",
    actor: str = "morpheus",
) -> GraphEdit:
    """Apply ``mutate`` to the Story Atom graph, keeping the copy it replaces.

    ``mutate`` receives the parsed graph and may change it in place or return a
    replacement. It should return the set of changed cids when it can, so the
    edit record says what moved; anything falsy is recorded as an unnamed edit.

    The replaced file is copied aside *before* the new one takes the operational
    name, and the write itself is a temp-file rename, so an interrupted edit
    leaves either the old graph or the new one — never a half-written graph that
    would parse as a story with pieces missing.
    """
    path = resolve_project_graph_path(project_dir)
    if path is None:
        raise GraphEditError(f"no Story Atom graph to edit under {project_dir}")

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise GraphEditError(f"{path} is not readable as a graph: {exc}") from exc
    if not isinstance(payload, dict) or not payload.get("nodes"):
        raise GraphEditError(f"{path} carries no nodes")

    result = mutate(payload)
    edited = result if isinstance(result, dict) and result.get("nodes") else payload
    changed: tuple[str, ...] = ()
    if isinstance(result, (list, tuple, set)):
        changed = tuple(str(item) for item in result if str(item).strip())

    backups = path.parent / BACKUP_DIR_NAME
    backups.mkdir(parents=True, exist_ok=True)
    # Underscore, never a dot. Story Atom packages scoped siblings as
    # `project_graph.short-film.json` and the loader globs `project_graph.*.json`
    # to find them, so a dotted backup name is a graph candidate — it would be
    # selected AS the graph and silently revert the story to an older copy. The
    # subdirectory already prevents that; naming it so the name alone is safe
    # means moving these files can never reintroduce it.
    backup = backups / f"{path.stem}_prev_{_timestamp()}.json"
    shutil.copy2(path, backup)

    _write_graph_json(path, edited)

    try:
        from core.local_project import LocalProject, _story_atom_store_type
        from core.storyatom_paths import find_story_atom_sandbox

        lp = LocalProject(project_dir)
        sandbox = find_story_atom_sandbox(project_dir)
        if sandbox is not None:
            Store = _story_atom_store_type()
            manifest = lp.get_manifest()
            run = f"morpheus_edit_{_timestamp()}"
            changed_nodes = {
                str(node.get("cid")): node
                for node in edited.get("nodes") or []
                if isinstance(node, dict) and str(node.get("cid") or "") in changed
            }
            old_edges = {
                (str(edge.get("from_cid") or ""), str(edge.get("to_cid") or ""), str(edge.get("type") or ""),
                 edge.get("span_from"), edge.get("span_to"))
                for edge in payload.get("edges") or [] if isinstance(edge, dict)
            }
            new_edges = [
                edge for edge in edited.get("edges") or []
                if isinstance(edge, dict) and
                (str(edge.get("from_cid") or ""), str(edge.get("to_cid") or ""), str(edge.get("type") or ""),
                 edge.get("span_from"), edge.get("span_to")) not in old_edges
            ]
            with Store.open(sandbox, manifest.id) as store:
                for cid, node in changed_nodes.items():
                    fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
                    raw_tags = node.get("tags") if isinstance(node.get("tags"), dict) else fields.get("tags")
                    tags = raw_tags if isinstance(raw_tags, dict) else {}
                    node["guid"] = store.write_node(
                        cid=cid,
                        type=str(node.get("type") or cid.split("_", 1)[0]),
                        wave=str(node.get("wave") or tags.get("wave") or "1"),
                        authored_by=f"agent:{actor}",
                        run=run,
                        fields=fields,
                        body=str(node.get("body") or ""),
                        scope=str(node.get("scope") or tags.get("scope") or "") or None,
                        tags={str(k): str(v) for k, v in tags.items() if isinstance(v, (str, int, float, bool))},
                    )
                for edge in new_edges:
                    span = None
                    if edge.get("span_from") is not None and edge.get("span_to") is not None:
                        span = (int(edge["span_from"]), int(edge["span_to"]))
                    store.write_edge(
                        from_cid=str(edge.get("from_cid") or ""),
                        to_cid=str(edge.get("to_cid") or ""),
                        type=str(edge.get("type") or "related_to"),
                        authored_by=f"agent:{actor}",
                        run=run,
                        evidence=str(edge.get("evidence") or ""),
                        span=span,
                    )

            # The graph file is written first and remains the inspectable source.
            # Versioned Store writes above retain the prior node fields and patch
            # receipts without rebuilding away completed authoring history.
            _write_graph_json(path, edited)
        lp.export_canonical_files()
        try:
            from pipeline.directing.story_context import extract_story_context
            extract_story_context(project_dir)
            # This updates the derived project.sqlite3 in place; it does not
            # recreate either database or discard authoring and patch history.
            if lp.db_path.is_file():
                lp.sync_to_sqlite()
        except Exception:
            LOGGER.warning("Could not refresh derived project context after graph edit", exc_info=True)
    except Exception:
        LOGGER.warning("Could not sync canonical files and versioned Story Atom indexes after graph edit", exc_info=True)

    LOGGER.info(
        "story_graph_edited path=%s backup=%s actor=%s reason=%s cids=%s",
        path,
        backup.name,
        actor,
        reason or "(unstated)",
        ",".join(changed) or "(unnamed)",
    )
    return GraphEdit(path=path, backup=backup, reason=reason, actor=actor, changed_cids=changed)


def restore_graph_backup(project_dir: Path | str, backup: Path | str) -> GraphEdit:
    """Put a kept copy back, keeping the copy it replaces in turn.

    Restoring is itself an edit: the graph being replaced is backed up first, so
    a restore can be undone the same way it was done.
    """
    source = Path(backup)
    if not source.is_file():
        raise GraphEditError(f"no such graph backup: {source}")
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise GraphEditError(f"{source} is not readable as a graph: {exc}") from exc

    return apply_graph_edit(
        project_dir,
        lambda _current: payload,
        reason=f"restore {source.name}",
        actor="morpheus",
    )


def set_node_fields(
    project_dir: Path | str,
    cid: str,
    fields: dict[str, Any],
    *,
    reason: str = "",
    actor: str = "morpheus",
) -> GraphEdit:
    """Change one node's authored fields. The common case, named.

    Fields are merged, not replaced wholesale, so an edit to a line does not
    drop the rest of the node.
    """
    target = str(cid).strip()
    if not target:
        raise GraphEditError("a node edit needs a cid")

    def _mutate(graph: dict[str, Any]) -> tuple[str, ...]:
        for node in graph.get("nodes") or []:
            if not isinstance(node, dict) or str(node.get("cid") or "") != target:
                continue
            current = node.get("fields")
            node["fields"] = {**(current if isinstance(current, dict) else {}), **fields}
            # The rehydrated companion is Story Atom's human-readable mirror of
            # the same node. Left stale it would keep showing the old words on
            # every surface that prefers the display copy.
            rehydrated = node.get("rehydrated")
            if isinstance(rehydrated, dict) and isinstance(rehydrated.get("fields"), dict):
                rehydrated["fields"] = {**rehydrated["fields"], **fields}
            return (target,)
        raise GraphEditError(f"no node {target} in the graph")

    return apply_graph_edit(project_dir, _mutate, reason=reason, actor=actor)


NODE_PREFIXES: dict[str, str] = {
    "cast": "cast_",
    "character": "cast_",
    "location": "loc_",
    "loc": "loc_",
    "prop": "prop_",
    "world": "world_",
    "synopsis": "syn_",
    "syn": "syn_",
    "aesthetic": "aes_",
    "aes": "aes_",
    "state": "state_",
    "age": "age_",
    "mode": "mode_",
    "sublocation": "subloc_",
    "subloc": "subloc_",
    "chr": "chr_",
    "event": "chr_",
    "moment": "chr_",
    "dialogue": "dlg_",
    "dlg": "dlg_",
    "relationship": "rel_",
    "rel": "rel_",
}

PREFIX_WAVES: dict[str, str] = {
    "syn_": "1",
    "aes_": "1",
    "world_": "1",
    "cast_": "1",
    "loc_": "1",
    "prop_": "1",
    "state_": "2",
    "age_": "2",
    "mode_": "2",
    "subloc_": "2",
    "rel_": "2",
    "chr_": "3",
    "dlg_": "3.5",
}


def _wave_for_cid(cid: str, default: str = "1") -> str:
    for prefix, wave in PREFIX_WAVES.items():
        if cid.startswith(prefix):
            return wave
    return default


def ensure_project_graph(project_dir: Path | str) -> Path:
    """Return the active Story Atom graph path, initializing a fresh graph if none exists yet."""
    existing = resolve_project_graph_path(project_dir)
    if existing is not None:
        return existing
    root = Path(project_dir).resolve()
    manifest_path = root / "project.json"
    manifest: dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
    project_id = str(manifest.get("id") or "sw_local").strip() or "sw_local"
    from core.storyatom_paths import find_story_atom_sandbox

    sandbox = find_story_atom_sandbox(root) or (root / "story_atom" / project_id)
    graph_dir = sandbox / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    target = graph_dir / "project_graph.json"
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    ctx = meta.get("conversation_context") if isinstance(meta.get("conversation_context"), dict) else {}
    title = str(manifest.get("name") or "Untitled Project")
    synopsis = str(ctx.get("synopsis") or ctx.get("premise") or "")
    seed_node = {
        "cid": "syn_01",
        "type": "syn",
        "wave": "1",
        "authored_by": "morpheus",
        "fields": {
            "cid": "syn_01",
            "name": title,
            "title": title,
            "synopsis": synopsis,
            "premise": str(ctx.get("premise") or synopsis),
            "scope": str(manifest.get("scope") or "film"),
            "media_style": str(manifest.get("media_style") or "live_clear"),
        },
        "rehydrated": {
            "fields": {
                "cid": "syn_01",
                "name": title,
                "title": title,
                "synopsis": synopsis,
            }
        },
    }
    payload = {
        "schema": "storyatom.graph/v1.5",
        "project": title,
        "nodes": [seed_node],
        "edges": [],
    }
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def create_node(
    project_dir: Path | str,
    cid: str,
    node_type: str,
    fields: dict[str, Any],
    *,
    reason: str = "",
    actor: str = "morpheus",
) -> GraphEdit:
    """Append one authored entity node to the active Story Atom graph."""
    target = str(cid or "").strip()
    kind = str(node_type or "").strip().lower().rstrip("s")
    expected = NODE_PREFIXES.get(kind)
    if expected is None:
        raise GraphEditError(f"unsupported Story Atom node type: {node_type}")
    if not target.startswith(expected):
        raise GraphEditError(f"{kind} cid must start with {expected}")
    authored = dict(fields or {})
    authored.pop("cid", None)
    authored.pop("id", None)

    def _mutate(graph: dict[str, Any]) -> tuple[str, ...]:
        nodes = graph.get("nodes")
        if not isinstance(nodes, list):
            raise GraphEditError("Story Atom graph carries no node registry")
        if any(isinstance(node, dict) and str(node.get("cid") or "") == target for node in nodes):
            raise GraphEditError(f"node {target} already exists")
        node_fields = {"cid": target, **authored}
        nodes.append(
            {
                "cid": target,
                "type": kind,
                "wave": "morpheus",
                "authored_by": actor,
                "fields": node_fields,
                "rehydrated": {"fields": dict(node_fields)},
            }
        )
        return (target,)

    return apply_graph_edit(project_dir, _mutate, reason=reason, actor=actor)


def upsert_node(
    project_dir: Path | str,
    cid: str,
    node_type: str | None = None,
    fields: dict[str, Any] | None = None,
    *,
    body: str = "",
    edges: list[dict[str, Any]] | None = None,
    reason: str = "Conversational graph update",
    actor: str = "morpheus",
) -> GraphEdit:
    """Create or update a Story Atom node (and optional edges), initializing the graph if needed.

    Used by the conversational agent to progressively build and expand the story graph
    in real time as character names, traits, wardrobe, locations, props, and beats emerge.
    """
    raw_cid = str(cid or "").strip()
    if not raw_cid:
        raise GraphEditError("upsert_node requires a non-empty cid")
    raw_kind = str(node_type or "").strip().lower().rstrip("s")
    if not raw_kind:
        raw_kind = raw_cid.split("_", 1)[0].lower() if "_" in raw_cid else "cast"
    prefix = NODE_PREFIXES.get(raw_kind, f"{raw_kind}_")
    if not raw_cid.startswith(prefix) and "_" not in raw_cid:
        raw_cid = f"{prefix}{raw_cid}"
    canonical_type = prefix.rstrip("_")
    if canonical_type == "loc":
        canonical_type = "location"

    ensure_project_graph(project_dir)
    authored = {str(k): v for k, v in (fields or {}).items() if str(k) not in ("cid", "id") and v is not None}
    raw_ref_image = str(authored.pop("image", None) or authored.get("reference_image") or "").strip()

    def _mutate(graph: dict[str, Any]) -> tuple[str, ...]:
        nodes = graph.setdefault("nodes", [])
        if not isinstance(nodes, list):
            raise GraphEditError("Story Atom graph carries no node registry")
        found = False
        for node in nodes:
            if not isinstance(node, dict) or str(node.get("cid") or "") != raw_cid:
                continue
            current = node.get("fields") if isinstance(node.get("fields"), dict) else {}
            merged = {"cid": raw_cid, **current, **authored}
            node["fields"] = merged
            if body:
                node["body"] = str(body)
            rehydrated = node.get("rehydrated")
            if isinstance(rehydrated, dict) and isinstance(rehydrated.get("fields"), dict):
                rehydrated["fields"] = {**rehydrated["fields"], **authored}
            else:
                node["rehydrated"] = {"fields": dict(merged)}
            found = True
            break

        if not found:
            node_fields = {"cid": raw_cid, **authored}
            new_node: dict[str, Any] = {
                "cid": raw_cid,
                "type": canonical_type,
                "wave": _wave_for_cid(raw_cid, "1"),
                "authored_by": actor,
                "fields": node_fields,
                "rehydrated": {"fields": dict(node_fields)},
            }
            if body:
                new_node["body"] = str(body)
            nodes.append(new_node)

        if edges:
            graph_edges = graph.setdefault("edges", [])
            if isinstance(graph_edges, list):
                existing_keys = {
                    (str(e.get("from_cid") or ""), str(e.get("to_cid") or ""), str(e.get("type") or ""))
                    for e in graph_edges
                    if isinstance(e, dict)
                }
                for edge in edges:
                    if not isinstance(edge, dict):
                        continue
                    from_cid = str(edge.get("from_cid") or raw_cid).strip()
                    to_cid = str(edge.get("to_cid") or edge.get("target") or "").strip()
                    rel_type = str(edge.get("type") or edge.get("relation") or "related_to").strip()
                    if from_cid and to_cid and (from_cid, to_cid, rel_type) not in existing_keys:
                        graph_edges.append(
                            {
                                "from_cid": from_cid,
                                "to_cid": to_cid,
                                "type": rel_type,
                                "authored_by": f"agent:{actor}",
                                "evidence": str(edge.get("evidence") or ""),
                            }
                        )
                        existing_keys.add((from_cid, to_cid, rel_type))
        return (raw_cid,)

    edit = apply_graph_edit(project_dir, _mutate, reason=reason, actor=actor)
    if raw_ref_image:
        try:
            root = Path(project_dir).resolve()
            img_path = (root / raw_ref_image).resolve()
            if img_path.is_file() and img_path.is_relative_to(root):
                from pipeline.directing.story_context import load_story_context
                from pipeline.media.reference_plates import swap_plate

                swap_plate(root, load_story_context(root), raw_cid, img_path, allow_unplanned=True)
        except Exception:
            LOGGER.warning("Could not install reference plate for %s from %s", raw_cid, raw_ref_image, exc_info=True)
    return edit


def _contains_reference(value: Any, target: str) -> bool:
    if isinstance(value, dict):
        return any(_contains_reference(item, target) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_contains_reference(item, target) for item in value)
    return isinstance(value, str) and value.strip() == target


def delete_node(
    project_dir: Path | str,
    cid: str,
    *,
    reason: str = "",
    actor: str = "morpheus",
) -> GraphEdit:
    """Delete an unreferenced authored node without cascading story loss."""
    target = str(cid or "").strip()
    if not target:
        raise GraphEditError("a node delete needs a cid")

    def _mutate(graph: dict[str, Any]) -> tuple[str, ...]:
        nodes = graph.get("nodes")
        if not isinstance(nodes, list):
            raise GraphEditError("Story Atom graph carries no node registry")
        if not any(isinstance(node, dict) and str(node.get("cid") or "") == target for node in nodes):
            raise GraphEditError(f"no node {target} in the graph")
        for node in nodes:
            if not isinstance(node, dict) or str(node.get("cid") or "") == target:
                continue
            if _contains_reference(node.get("fields") or {}, target):
                raise GraphEditError(f"cannot delete {target} while another Story Atom node references it")
        graph["nodes"] = [
            node
            for node in nodes
            if not (isinstance(node, dict) and str(node.get("cid") or "") == target)
        ]
        return (target,)

    return apply_graph_edit(project_dir, _mutate, reason=reason, actor=actor)


__all__ = [
    "BACKUP_DIR_NAME",
    "GraphEdit",
    "GraphEditError",
    "NODE_PREFIXES",
    "apply_graph_edit",
    "backup_dir",
    "create_node",
    "delete_node",
    "ensure_project_graph",
    "list_graph_backups",
    "resolve_project_graph_path",
    "restore_graph_backup",
    "set_node_fields",
    "upsert_node",
]
