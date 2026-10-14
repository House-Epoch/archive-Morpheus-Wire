"""Read-only Story Atom graph-shape monitor.

Morpheus does not author, infer, or mutate Story Atom nodes here. This
module answers one question per stage: did the vendored graph emit the
CID prefixes that stage promised?

File existence, queue rows, and approvals are not answers. Those stay in
production state and progression. This monitor only reads what Story Atom
already wrote and reports which fields image generation and video
generation may consume.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable, Mapping
from core.windows_path import path_read_text

LOGGER = logging.getLogger(__name__)

SCOPE_ALIASES = {
    "film": "feature-length",
    "short_story": "short-film",
    "comic": "comic",
    "trailer": "trailer",
    "music_video": "short-film",
    "full-feature": "feature-length",
}

OUTLINE_PREFIXES = ("chr_", "cast_", "loc_")

SCRIPT_PREFIXES: dict[str, tuple[str, ...]] = {
    "comic": ("page_", "panel_"),
    "trailer": ("cut_",),
    "feature-length": ("beat_",),
    "short-film": ("beat_",),
    "full-feature": ("beat_",),
}

OUTLINE_ISSUE_NODES = (
    "Story Atom produced no graph after atom_outline "
    "(no story_atom/<id>/graph/project_graph.json, or it is unreadable)"
)
OUTLINE_ISSUE_CHRONOLOGY = (
    "Story Atom finished with no chronology after atom_outline "
    "(no chr_ nodes: the source was never indexed)"
)
OUTLINE_ISSUE_CAST = "atom_outline missing cast after Story Atom enrich"
OUTLINE_ISSUE_LOCATIONS = "atom_outline missing locations after Story Atom world/enrich"

_IMAGE_NODE_FIELDS = (
    "packaged_prompt",
    "shot_description",
    "composition",
    "description",
    "prompt",
)
_VIDEO_NODE_FIELDS = (
    "video_prompt",
    "packaged_motion_prompt",
    "motion_prompt",
    "prompt",
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def normalize_scope(scope: str) -> str:
    token = _text(scope).lower()
    return SCOPE_ALIASES.get(token, token or "feature-length")


def _cid_of(node: Any) -> str:
    if not isinstance(node, dict):
        return ""
    return _text(node.get("cid") or node.get("id"))


def prefix_count(cids: Iterable[str], prefix: str) -> int:
    return sum(1 for cid in cids if str(cid or "").startswith(prefix))


def count_prefixes(cids: Iterable[str], prefixes: Iterable[str]) -> dict[str, int]:
    tokens = [str(cid or "").strip() for cid in cids if str(cid or "").strip()]
    return {prefix: prefix_count(tokens, prefix) for prefix in prefixes}


def _node_field_present(node: Mapping[str, Any], *keys: str) -> bool:
    fields = node.get("fields") if isinstance(node.get("fields"), Mapping) else {}
    for key in keys:
        if _text(node.get(key)) or _text(fields.get(key)):
            return True
    return False


@dataclass(frozen=True)
class StageShape:
    """One authored-stage contract measured against observed CID prefixes."""

    stage: str
    complete: bool
    fact: str
    required_prefixes: tuple[str, ...]
    observed: dict[str, int] = field(default_factory=dict)
    missing: tuple[str, ...] = ()
    issues: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "complete": self.complete,
            "fact": self.fact,
            "requiredPrefixes": list(self.required_prefixes),
            "observed": dict(self.observed),
            "missing": list(self.missing),
            "issues": list(self.issues),
        }


@dataclass(frozen=True)
class FieldRoute:
    """One authored field routed to an image or video consumer.

    ``present`` is an inventory flag. A missing field stays missing; this
    report never invents a value.
    """

    use: str
    cid: str
    field: str
    present: bool
    source: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "use": self.use,
            "cid": self.cid,
            "field": self.field,
            "present": self.present,
            "source": self.source,
        }


@dataclass(frozen=True)
class GraphReadiness:
    """Census of what Story Atom authored. Production and approvals are elsewhere."""

    available: bool
    scope: str
    counts: dict[str, int]
    outline: StageShape
    script: StageShape
    pictures: StageShape
    routes: tuple[FieldRoute, ...] = ()

    @property
    def outline_authored(self) -> bool:
        return self.outline.complete

    @property
    def script_authored(self) -> bool:
        return self.script.complete

    @property
    def pictures_packaged(self) -> bool:
        return self.pictures.complete

    def as_facts(self) -> dict[str, Any]:
        """Overlay consumed by ``gate_facts`` and progression."""
        return {
            "has_story": bool(self.counts.get("nodes")),
            "has_moments": bool(self.counts.get("moments")),
            "has_cast": bool(self.counts.get("cast")),
            "has_locations": bool(self.counts.get("locations")),
            "outline_authored": self.outline.complete,
            "script_authored": self.script.complete,
            "pictures_packaged": self.pictures.complete,
            "stage3_authored": self.script.complete,
            "stage4_packaged": self.pictures.complete,
            "beats_authored": self.script.complete,
            "beats_compiled": self.script.complete,
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "scope": self.scope,
            "counts": dict(self.counts),
            "outline": self.outline.as_dict(),
            "script": self.script.as_dict(),
            "pictures": self.pictures.as_dict(),
            "routes": [route.as_dict() for route in self.routes],
            "facts": self.as_facts(),
        }


def _empty_shape(stage: str, fact: str, required: tuple[str, ...], issue: str) -> StageShape:
    return StageShape(
        stage=stage,
        complete=False,
        fact=fact,
        required_prefixes=required,
        observed={prefix: 0 for prefix in required},
        missing=required,
        issues=(issue,) if issue else required,
    )


def _unavailable(scope: str = "") -> GraphReadiness:
    return GraphReadiness(
        available=False,
        scope=normalize_scope(scope),
        counts={
            "nodes": 0,
            "moments": 0,
            "cast": 0,
            "locations": 0,
            "scenes": 0,
            "beats": 0,
            "frames": 0,
            "events": 0,
            "pages": 0,
            "panels": 0,
            "cuts": 0,
            "images": 0,
        },
        outline=_empty_shape("outline", "outline_authored", OUTLINE_PREFIXES, OUTLINE_ISSUE_NODES),
        script=_empty_shape("script", "script_authored", SCRIPT_PREFIXES["feature-length"], ""),
        pictures=_empty_shape("pictures", "pictures_packaged", ("image_",), ""),
    )


def outline_shape(cids: Iterable[str], *, node_count: int | None = None) -> StageShape:
    tokens = [str(cid or "").strip() for cid in cids if str(cid or "").strip()]
    observed = {
        "nodes": int(node_count) if node_count is not None else len(tokens),
        "moments": prefix_count(tokens, "chr_"),
        "cast": prefix_count(tokens, "cast_"),
        "locations": prefix_count(tokens, "loc_"),
    }
    missing: list[str] = []
    issues: list[str] = []
    if observed["nodes"] < 1:
        missing.append("nodes")
        issues.append(OUTLINE_ISSUE_NODES)
    if observed["moments"] < 1:
        missing.append("chr_")
        issues.append(OUTLINE_ISSUE_CHRONOLOGY)
    if observed["cast"] < 1:
        missing.append("cast_")
        issues.append(OUTLINE_ISSUE_CAST)
    if observed["locations"] < 1:
        missing.append("loc_")
        issues.append(OUTLINE_ISSUE_LOCATIONS)
    return StageShape(
        stage="outline",
        complete=not missing,
        fact="outline_authored",
        required_prefixes=OUTLINE_PREFIXES,
        observed=observed,
        missing=tuple(missing),
        issues=tuple(issues),
    )


def script_shape(cids: Iterable[str], scope: str) -> StageShape:
    normalized = normalize_scope(scope)
    required = SCRIPT_PREFIXES.get(normalized, SCRIPT_PREFIXES["feature-length"])
    tokens = [str(cid or "").strip() for cid in cids if str(cid or "").strip()]
    observed = count_prefixes(tokens, required)
    missing = tuple(prefix for prefix in required if observed.get(prefix, 0) < 1)
    return StageShape(
        stage="script",
        complete=not missing,
        fact="script_authored",
        required_prefixes=required,
        observed=observed,
        missing=missing,
        issues=tuple(
            f"Story Atom script stage has no {prefix} nodes for scope {normalized}"
            for prefix in missing
        ),
    )


def picture_cids(cids: Iterable[str], scope: str) -> set[str]:
    tokens = {str(cid or "").strip() for cid in cids if str(cid or "").strip()}
    if normalize_scope(scope) == "comic":
        return {cid for cid in tokens if cid.startswith("panel_")}
    pictures = {cid for cid in tokens if cid.startswith("frame_")}
    if pictures:
        return pictures
    return {cid for cid in tokens if cid.startswith("evt_")}


def pictures_shape(cids: Iterable[str], scope: str) -> StageShape:
    tokens = {str(cid or "").strip() for cid in cids if str(cid or "").strip()}
    pictures = picture_cids(tokens, scope)
    missing = tuple(
        sorted(cid for cid in pictures if f"image_{cid}" not in tokens)
    )
    observed = {
        "pictures": len(pictures),
        "image_leaves": len(pictures) - len(missing),
    }
    return StageShape(
        stage="pictures",
        complete=bool(pictures) and not missing,
        fact="pictures_packaged",
        required_prefixes=("image_",),
        observed=observed,
        missing=missing,
        issues=tuple(f"missing image leaf for {cid}" for cid in missing[:8]),
    )


def _census(cids: Iterable[str], *, node_count: int | None = None) -> dict[str, int]:
    tokens = [str(cid or "").strip() for cid in cids if str(cid or "").strip()]
    return {
        "nodes": int(node_count) if node_count is not None else len(tokens),
        "moments": prefix_count(tokens, "chr_"),
        "cast": prefix_count(tokens, "cast_"),
        "locations": prefix_count(tokens, "loc_"),
        "scenes": prefix_count(tokens, "scene_"),
        "beats": prefix_count(tokens, "beat_"),
        "frames": prefix_count(tokens, "frame_"),
        "events": prefix_count(tokens, "evt_"),
        "pages": prefix_count(tokens, "page_"),
        "panels": prefix_count(tokens, "panel_"),
        "cuts": prefix_count(tokens, "cut_"),
        "images": prefix_count(tokens, "image_"),
    }


def field_routes_from_nodes(
    nodes: Iterable[Mapping[str, Any]],
    scope: str,
) -> tuple[FieldRoute, ...]:
    """Inventory image/video fields without assembling replacement prompts."""
    rows = [node for node in nodes if isinstance(node, Mapping)]
    by_cid = {_cid_of(node): node for node in rows if _cid_of(node)}
    pictures = picture_cids(by_cid, scope)
    routes: list[FieldRoute] = []
    for cid in sorted(pictures):
        node = by_cid.get(cid) or {}
        image_leaf = by_cid.get(f"image_{cid}")
        video_leaf = by_cid.get(f"video_{cid}")
        image_present = bool(image_leaf) and _node_field_present(image_leaf, "prompt")
        if not image_present:
            image_present = _node_field_present(node, *_IMAGE_NODE_FIELDS)
        video_present = bool(video_leaf) and _node_field_present(
            video_leaf, *_VIDEO_NODE_FIELDS
        )
        if not video_present:
            video_present = _node_field_present(node, *_VIDEO_NODE_FIELDS)
        plan_present = bool(video_leaf) and isinstance(
            (video_leaf.get("fields") or {}).get("video_prompt_plan")
            if isinstance(video_leaf.get("fields"), Mapping)
            else video_leaf.get("video_prompt_plan"),
            dict,
        )
        routes.append(
            FieldRoute(
                use="image",
                cid=cid,
                field="image_prompt",
                present=image_present,
                source="image_leaf" if image_leaf else "node",
            )
        )
        routes.append(
            FieldRoute(
                use="video",
                cid=cid,
                field="video_prompt",
                present=video_present,
                source="video_leaf" if video_leaf else "node",
            )
        )
        routes.append(
            FieldRoute(
                use="video",
                cid=cid,
                field="video_prompt_plan",
                present=plan_present,
                source="video_leaf" if video_leaf else "node",
            )
        )
    return tuple(routes)


def inspect_graph(
    graph: Mapping[str, Any] | None,
    *,
    scope: str = "",
    store_cids: Iterable[str] = (),
) -> GraphReadiness:
    nodes = list((graph or {}).get("nodes") or []) if isinstance(graph, Mapping) else []
    packaged = {_cid_of(node) for node in nodes if _cid_of(node)}
    store = {str(cid or "").strip() for cid in store_cids if str(cid or "").strip()}
    cids = packaged | store
    if not cids:
        return _unavailable(scope)
    normalized = normalize_scope(scope)
    node_count = max(len(nodes), len(cids))
    return GraphReadiness(
        available=True,
        scope=normalized,
        counts=_census(cids, node_count=node_count),
        outline=outline_shape(cids, node_count=node_count),
        script=script_shape(cids, normalized),
        pictures=pictures_shape(cids, normalized),
        routes=field_routes_from_nodes(nodes, normalized),
    )


def _json_has_nonempty_rows(path: Path, *keys: str) -> bool:
    try:
        payload = json.loads(path_read_text(path))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    if isinstance(payload, list):
        return bool(payload)
    if not isinstance(payload, dict):
        return False
    if any(isinstance(payload.get(key), list) and bool(payload[key]) for key in keys):
        return True
    by_scene = payload.get("by_scene")
    return isinstance(by_scene, dict) and any(
        isinstance(group, dict)
        and any(isinstance(group.get(key), list) and bool(group[key]) for key in keys)
        for group in by_scene.values()
    )


def _offline_script_cids(sandbox_dir: Path, scope: str) -> set[str]:
    """Legacy per-file artifacts when ``project_graph.json`` is absent."""
    normalized = normalize_scope(scope)
    root = Path(sandbox_dir)
    found: set[str] = set()
    if normalized == "comic":
        if _json_has_nonempty_rows(root / "graph" / "pages.json", "pages", "nodes"):
            found.add("page_offline")
        if _json_has_nonempty_rows(root / "graph" / "panels.json", "panels", "nodes"):
            found.add("panel_offline")
        return found
    if normalized == "trailer":
        if _json_has_nonempty_rows(
            root / "graph" / "scenes.json", "cuts", "scenes", "nodes"
        ) or _json_has_nonempty_rows(
            root / "agents" / "phase_04_cut" / "output.json", "cuts", "scenes", "nodes"
        ):
            found.add("cut_offline")
        return found
    if _json_has_nonempty_rows(
        root / "graph" / "beats.json", "beats", "nodes"
    ) or _json_has_nonempty_rows(
        root / "agents" / "phase_05_beats" / "output.json", "beats", "nodes"
    ):
        found.add("beat_offline")
    return found


def _authored_empty_cast(sandbox_dir: Path) -> bool:
    """True only when Story Atom's cast agent ran and declared no cast."""
    try:
        report = json.loads(path_read_text(sandbox_dir / "run_report.json"))
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError):
        return False
    for wave in report.get("waves") or []:
        for agent in wave.get("agents") or []:
            if _text(agent.get("agent")) != "cast_agent":
                continue
            return int(agent.get("calls") or 0) > 0 and not (agent.get("problems") or [])
    return False


def _accept_authored_empty_cast(report: GraphReadiness, sandbox_dir: Path) -> GraphReadiness:
    if set(report.outline.missing) != {"cast_"} or not _authored_empty_cast(sandbox_dir):
        return report
    outline = StageShape(
        stage=report.outline.stage,
        complete=True,
        fact=report.outline.fact,
        required_prefixes=report.outline.required_prefixes,
        observed=report.outline.observed,
        missing=(),
        issues=(),
    )
    return GraphReadiness(
        available=report.available,
        scope=report.scope,
        counts=report.counts,
        outline=outline,
        script=report.script,
        pictures=report.pictures,
        routes=report.routes,
    )


def _has_only_conversational_seed_outline(
    sandbox_dir: Path,
    graph: Mapping[str, Any] | None,
) -> bool:
    """True when outline chr_ nodes are only conversational seed nodes or Story Atom failed at call 0."""
    try:
        report_path = sandbox_dir / "run_report.json"
        status_path = sandbox_dir / "status.json"
        if report_path.is_file() and status_path.is_file():
            run_report = json.loads(path_read_text(report_path))
            status_doc = json.loads(path_read_text(status_path))
            if (
                isinstance(run_report, dict)
                and isinstance(status_doc, dict)
                and int(run_report.get("call_count") or 0) == 0
                and _text(status_doc.get("status")).lower() == "failed"
            ):
                return True
    except Exception:  # noqa: BLE001
        pass

    nodes = list((graph or {}).get("nodes") or []) if isinstance(graph, Mapping) else []
    chr_nodes = [n for n in nodes if isinstance(n, Mapping) and _cid_of(n).startswith("chr_")]
    if not chr_nodes:
        return False
    seed_authors = {"morpheus", "agent:morpheus"}
    if not all(_text(n.get("authored_by")) in seed_authors for n in chr_nodes):
        return False
    # Check store.db as well in case chrono_agent wrote to store.db before packaging
    db_path = sandbox_dir / "store.db"
    if db_path.is_file() and db_path.stat().st_size > 0:
        import sqlite3

        try:
            uri = db_path.resolve().as_posix()
            con = sqlite3.connect(f"file:{uri}?mode=ro", uri=True)
            try:
                row = con.execute(
                    "SELECT 1 FROM nodes WHERE is_current=1 AND cid LIKE 'chr_%' "
                    "AND COALESCE(authored_by, '') NOT IN ('morpheus', 'agent:morpheus') LIMIT 1"
                ).fetchone()
                if row is not None:
                    return False
            finally:
                con.close()
        except Exception:  # noqa: BLE001
            pass
    return True


def inspect_sandbox(sandbox_dir: Path | str, scope: str = "") -> GraphReadiness:
    """Measure a Story Atom sandbox without opening a Morpheus project."""
    from pipeline.storyatom.v15_graph import (
        _load_packaged_graph_files,
        _node_cids,
        load_project_graph,
        store_node_cids,
    )

    root = Path(sandbox_dir)
    graph = None
    try:
        graph = load_project_graph(root) or _load_packaged_graph_files(root)
    except Exception:  # noqa: BLE001 - monitor never crashes a job
        LOGGER.debug("readiness_sandbox_graph_unreadable dir=%s", root, exc_info=True)
        graph = None
    try:
        store = store_node_cids(root)
    except Exception:  # noqa: BLE001
        store = set()
    packaged = _node_cids(graph) if isinstance(graph, dict) else set()
    if not packaged and not store:
        offline = _offline_script_cids(root, scope)
        if offline:
            return inspect_graph(
                {"nodes": [{"cid": cid} for cid in offline]},
                scope=scope,
            )
        return _unavailable(scope)
    report = _accept_authored_empty_cast(
        inspect_graph(graph, scope=scope, store_cids=store),
        root,
    )
    if report.outline.complete and _has_only_conversational_seed_outline(root, graph):
        seed_issue = (
            "authoring_incomplete@chrono_agent:main; Story Atom has not authored the outline chronology yet "
            "(only conversational seed nodes exist)"
        )
        report = replace(
            report,
            outline=replace(
                report.outline,
                complete=False,
                issues=report.outline.issues + (seed_issue,),
            ),
        )
    from pipeline.storyatom.authoring_checkpoint import OUTLINE_WAVES, unfinished_authorship

    unfinished = unfinished_authorship(
        root,
        normalize_scope(scope) if scope else None,
        OUTLINE_WAVES,
        exclude_agents=frozenset({"viewer_agent"}),
    )
    if unfinished:
        issues = tuple(
            f"authoring_incomplete@{call}; Story Atom must finish this outline operation before approval"
            for call in unfinished
        )
        report = replace(
            report,
            outline=replace(
                report.outline,
                complete=False,
                issues=report.outline.issues + issues,
            ),
        )
    return report


def inspect_project(project_dir: Path | str, *, scope: str = "") -> GraphReadiness:
    """Measure the current Story Atom sandbox inside a Morpheus project."""
    from pipeline.project_runtime_config import read_onboarding_config
    from pipeline.storyatom.adapter import project_scope
    from pipeline.storyatom.v15_graph import find_sandbox_dir

    root = Path(project_dir)
    resolved_scope = scope
    if not resolved_scope:
        try:
            resolved_scope = project_scope(root, read_onboarding_config(root))
        except Exception:  # noqa: BLE001
            resolved_scope = ""
    sandbox = find_sandbox_dir(root)
    if sandbox is None:
        return _unavailable(resolved_scope)
    return inspect_sandbox(sandbox, resolved_scope)


def outline_issues(project_dir: Path | str) -> list[str]:
    """Worker-facing outline contract. Empty list means graphing is done."""
    return list(inspect_project(project_dir).outline.issues)


__all__ = [
    "FieldRoute",
    "GraphReadiness",
    "OUTLINE_ISSUE_CAST",
    "OUTLINE_ISSUE_CHRONOLOGY",
    "OUTLINE_ISSUE_LOCATIONS",
    "OUTLINE_ISSUE_NODES",
    "OUTLINE_PREFIXES",
    "SCRIPT_PREFIXES",
    "StageShape",
    "count_prefixes",
    "field_routes_from_nodes",
    "inspect_graph",
    "inspect_project",
    "inspect_sandbox",
    "normalize_scope",
    "outline_issues",
    "outline_shape",
    "picture_cids",
    "pictures_shape",
    "script_shape",
]
