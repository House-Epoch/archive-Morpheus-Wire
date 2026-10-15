"""Local-first Project Architecture for Morpheus Wire.

Manages self-contained project folders on the local file system.
Every project directory contains:
- project.json: Project metadata, status, phase progression, user choices.
- source_files/onboarding_config.json: Configuration for Story Atom.
- source/source_script.txt: Ingested script, novel excerpt, or prompt text.
- references/: User-supplied or agent-uploaded visual references.
- ingredients/: Generated character proofs, location designs, and style plates.
- story_atom/<project-id>/: Story Atom source store.db (SQLite) and projections.
- media/: Local generated frames, audio, and video clips.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.local_settings import load_settings
from core.ulid import new_ulid


def slugify(text: str) -> str:
    """Convert text to a safe filename/directory slug with underscores."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s-]+", "_", text)
    return text.strip("_") or "morpheus_project"


@dataclass
class ProjectManifest:
    id: str
    name: str
    slug: str
    created_at: str
    updated_at: str
    scope: str = "agnostic"  # agnostic, film, short_story, comic, trailer, music_video
    media_style: str = "live_clear"
    aspect_ratio: str = "16:9"
    creative_freedom: str = "balanced"
    current_phase: str = "init"
    phases: Dict[str, Any] = field(default_factory=lambda: {
        "intake": {"status": "pending", "updated_at": None},
        "world": {"status": "pending", "updated_at": None},
        "scenes": {"status": "pending", "updated_at": None},
        "shots": {"status": "pending", "updated_at": None},
        "media": {"status": "pending", "updated_at": None},
    })
    meta: Dict[str, Any] = field(default_factory=dict)


def _story_atom_store_type():
    """Load the repository-pinned Story Atom store without installing it."""
    vendor = Path(__file__).resolve().parents[1] / "skills" / "story_atom" / "engine"
    if not (vendor / "storyatom" / "store" / "db.py").is_file():
        raise RuntimeError("The pinned Story Atom SQLite store is unavailable.")
    vendor_path = str(vendor)
    if vendor_path not in sys.path:
        sys.path.insert(0, vendor_path)
    from storyatom.store.db import Store
    return Store


class LocalProject:
    """Represents a self-contained local Morpheus project directory."""

    def __init__(self, root_dir: Path | str):
        self.root = Path(root_dir).resolve()
        self.manifest_path = self.root / "project.json"
        self.cloud_manifest_path = self.root / "project_manifest.json"
        self.config_path = self.root / "source_files" / "onboarding_config.json"
        self.source_dir = self.root / "source"
        self.references_dir = self.root / "references"
        self.ingredients_dir = self.root / "ingredients"
        self.storyatom_dir = self.root / "story_atom"
        self.media_dir = self.root / "media"
        self.casts_dir = self.media_dir / "casts"
        self.prompts_dir = self.media_dir / "prompts"
        self.locations_dir = self.media_dir / "locations"
        self.frames_dir = self.media_dir / "frames"
        self.three_d_dir = self.media_dir / "3D"
        self.video_dir = self.media_dir / "video"
        self.audio_dir = self.media_dir / "audio"
        self.story_dir = self.root / "story"
        self.graph_dir = self.root / "graph"
        self.story_context_path = self.root / "story_context.json"
        self.db_path = self.root / "project.sqlite3"

    @classmethod
    def initialize(
        cls,
        target_dir: Path | str | None = None,
        name: str = "Untitled Project",
        scope: str = "agnostic",
        media_style: str = "live_clear",
        aspect_ratio: str = "16:9",
        creative_freedom: str = "balanced",
        source_text: str = "",
        raw_prompt: str = "",
        meta: Optional[Dict[str, Any]] = None,
    ) -> LocalProject:
        """Create and scaffold a brand new project directory."""
        store_type = _story_atom_store_type()

        if target_dir is None or not str(target_dir).strip() or str(target_dir).lower() == "auto":
            configured_root = load_settings().get("workspace", {}).get("defaultProjectsDir", "")
            if isinstance(configured_root, str) and configured_root.strip():
                projects_root = Path(configured_root).expanduser().resolve()
            elif os.environ.get("MORPHEUS_PROJECTS_DIR", "").strip():
                # The installed studio points this at a writable folder (Documents).
                projects_root = Path(os.environ["MORPHEUS_PROJECTS_DIR"]).expanduser().resolve()
            else:
                projects_root = Path(__file__).resolve().parents[1] / "projects"
            projects_root.mkdir(parents=True, exist_ok=True)
            # The ULID prefix is time-only and collides for rapid creations.
            # Use its random suffix while preserving the readable folder shape.
            target = (projects_root / f"{slugify(name)}_{new_ulid()[-8:].lower()}").resolve()
        else:
            target = Path(target_dir).resolve()

        if target.exists():
            if not target.is_dir():
                raise ValueError("The project destination is not a directory.")
            if (target / "project.json").is_file():
                # Already an existing Morpheus project at this deterministic path
                return cls(target)
            if any(target.iterdir()):
                # Suffix collision
                base = target
                idx = 2
                while target.exists() and any(target.iterdir()):
                    target = Path(f"{base}_{idx}").resolve()
                    idx += 1

        target.mkdir(parents=True, exist_ok=True)
        project = cls(target)

        # Create standard directory tree: root media sorted into casts, prompts, locations, frames, 3D, video
        for folder in [
            project.source_dir,
            project.references_dir / "characters",
            project.references_dir / "locations",
            project.references_dir / "style",
            project.ingredients_dir,
            project.storyatom_dir,
            project.media_dir,
            project.casts_dir,
            project.prompts_dir,
            project.locations_dir,
            project.frames_dir,
            project.three_d_dir,
            project.video_dir,
            project.audio_dir,
            project.root / "source_files",
            project.root / "graph",
            project.story_dir,
        ]:
            folder.mkdir(parents=True, exist_ok=True)

        now = datetime.now(timezone.utc).isoformat()
        proj_id = f"proj_{uuid.uuid4().hex[:12]}"
        proj_slug = slugify(name)

        manifest = ProjectManifest(
            id=proj_id,
            name=name,
            slug=proj_slug,
            created_at=now,
            updated_at=now,
            scope=scope,
            media_style=media_style,
            aspect_ratio=aspect_ratio,
            creative_freedom=creative_freedom,
            current_phase="init",
            meta=meta or {},
        )
        project.save_manifest(manifest)

        # Write source files if provided
        source_rel_files: list[str] = []
        if source_text:
            (project.source_dir / "source_script.txt").write_text(source_text, encoding="utf-8")
            (project.root / "source_files" / "source_script.txt").write_text(source_text, encoding="utf-8")
            source_rel_files.append("source_files/source_script.txt")
        elif raw_prompt:
            (project.source_dir / "raw_prompt.txt").write_text(raw_prompt, encoding="utf-8")
            (project.root / "source_files" / "pitch.md").write_text(raw_prompt, encoding="utf-8")
            source_rel_files.append("source_files/pitch.md")

        # Write Story Atom compatible onboarding_config.json
        onboarding = {
            "projectName": name,
            "projectId": proj_id,
            "projectScope": scope,
            "mediaStyle": media_style,
            "aspectRatio": aspect_ratio,
            "creativeFreedom": creative_freedom,
            "storyEngine": "storyatom",
            "pipeline": "story_upload",
            "beatBudget": "auto",
            "frameBudget": "auto",
            "framesPerBeat": 6,
            "dialoguePolicy": "Minor re-phrasing for natural delivery only.",
            "sourceFiles": source_rel_files,
        }
        project.config_path.write_text(json.dumps(onboarding, indent=2), encoding="utf-8")

        # Write cloud-parity project_manifest.json
        cloud_manifest = {
            "projectId": proj_id,
            "projectName": name,
            "scope": scope,
            "mediaStyle": media_style,
            "createdAt": now,
            "updatedAt": now,
        }
        project.cloud_manifest_path.write_text(json.dumps(cloud_manifest, indent=2), encoding="utf-8")

        # Under the file-first contract, project files (project.json, onboarding_config.json,
        # graph/project_graph.json, story/, story_context.json) are the canonical source of truth.
        # SQLite databases (project.sqlite3, store.db) are derived indexes that can be rebuilt at any time.
        project.rebuild_all_indexes()

        return project

    def exists(self) -> bool:
        """Check if this project directory is initialized."""
        return self.manifest_path.is_file()

    def get_manifest(self) -> ProjectManifest:
        """Load the project manifest."""
        if not self.manifest_path.is_file():
            raise FileNotFoundError(f"No project manifest found at {self.manifest_path}")
        data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        return ProjectManifest(
            id=data.get("id", "unknown"),
            name=data.get("name", "Untitled"),
            slug=data.get("slug", "untitled"),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            scope=data.get("scope", "agnostic"),
            media_style=data.get("media_style", "live_clear"),
            aspect_ratio=data.get("aspect_ratio", "16:9"),
            creative_freedom=data.get("creative_freedom", "balanced"),
            current_phase=data.get("current_phase", "init"),
            phases=data.get("phases", {}),
            meta=data.get("meta", {}),
        )

    @property
    def manifest(self) -> ProjectManifest:
        """Convenience property for get_manifest()."""
        return self.get_manifest()

    def save_manifest(self, manifest: ProjectManifest) -> None:
        """Persist the project manifest to disk."""
        manifest.updated_at = datetime.now(timezone.utc).isoformat()
        data = asdict(manifest)
        temp_path = self.manifest_path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temp_path.replace(self.manifest_path)

    def update_scope(self, new_scope: str) -> None:
        """Dynamically update scope across project files and store."""
        clean = str(new_scope or "").strip().lower()
        if not clean:
            return
        manifest = self.get_manifest()
        manifest.scope = clean
        self.save_manifest(manifest)

        # Update onboarding config
        if self.config_path.is_file():
            try:
                cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
                cfg["projectScope"] = clean
                cfg["scope"] = clean
                self.config_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
            except Exception:
                pass

        # Update cloud manifest
        if self.cloud_manifest_path.is_file():
            try:
                cm = json.loads(self.cloud_manifest_path.read_text(encoding="utf-8"))
                cm["scope"] = clean
                self.cloud_manifest_path.write_text(json.dumps(cm, indent=2), encoding="utf-8")
            except Exception:
                pass

        # Update store.db project_info
        try:
            with sqlite3.connect(self.store_db_path) as conn:
                conn.execute("INSERT OR REPLACE INTO project_info (key, value) VALUES ('scope', ?)", (clean,))
                conn.commit()
        except Exception:
            pass

        # Update production_state.json
        try:
            from pipeline.storyatom.production_state import load_production_state, save_production_state

            st = load_production_state(self.root)
            st["scope"] = clean
            save_production_state(self.root, st)
        except Exception:
            pass

    def update_phase(self, phase_name: str, status: str, error: Optional[str] = None, details: Optional[Dict[str, Any]] = None) -> None:
        """Update phase status in manifest."""
        manifest = self.get_manifest()
        manifest.phases[phase_name] = {
            "status": status,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "error": error,
            "details": details or {},
        }
        manifest.current_phase = phase_name
        self.save_manifest(manifest)

    def get_source_text(self) -> str:
        """Read source script or prompt text."""
        script_file = self.source_dir / "source_script.txt"
        if script_file.is_file():
            return script_file.read_text(encoding="utf-8")
        prompt_file = self.source_dir / "raw_prompt.txt"
        if prompt_file.is_file():
            return prompt_file.read_text(encoding="utf-8")
        return ""

    def get_project_context(self) -> Dict[str, Any]:
        """Return optional conversational context without altering Story Atom entities."""
        manifest = self.get_manifest()
        context = manifest.meta.get("conversation_context", {}) if isinstance(manifest.meta, dict) else {}
        return dict(context) if isinstance(context, dict) else {}

    def update_project_context(self, **values: Any) -> Dict[str, Any]:
        """Persist optional chat-derived values with unknown fields preserved.

        These values are project context only. Story Atom remains the authority for
        graph entities, including CHR, dialogue, and DLGX records.
        """
        manifest = self.get_manifest()
        meta = dict(manifest.meta) if isinstance(manifest.meta, dict) else {}
        context = dict(meta.get("conversation_context", {})) if isinstance(meta.get("conversation_context", {}), dict) else {}
        for key, value in values.items():
            if value is None:
                continue
            if isinstance(value, str):
                value = value.strip()
                if not value:
                    continue
            context[key] = value
        meta["conversation_context"] = context
        manifest.meta = meta
        self.save_manifest(manifest)

        if self.config_path.is_file():
            try:
                config = json.loads(self.config_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                config = {}
        else:
            config = {}
        config["conversationContext"] = context
        self.config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
        return dict(context)

    def list_references(self) -> Dict[str, List[str]]:
        """List user visual references categorized by type."""
        res: Dict[str, List[str]] = {"characters": [], "locations": [], "style": []}
        for category in res:
            cat_dir = self.references_dir / category
            if cat_dir.is_dir():
                res[category] = [f.name for f in cat_dir.glob("*") if f.is_file()]
        return res

    def get_story_graph(self) -> Optional[Dict[str, Any]]:
        """Retrieve the canonical story graph authored by Story Atom."""
        # A project may retain a generic outline graph alongside scope-specific
        # Story Atom exports. Readers must honor the active project scope so a
        # stale generic snapshot cannot hide the authored trailer/film graph.
        try:
            from core.storyatom_paths import resolve_story_atom_graph_path

            scoped = resolve_story_atom_graph_path(self.root)
            if scoped is not None:
                return json.loads(scoped.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

        candidates = [
            *sorted((self.root / "story_atom").glob("**/project_graph*.json")),
            *sorted((self.root / "storyatom").glob("**/project_graph*.json")),
            *sorted((self.root / "graph").glob("project_graph*.json")),
        ]
        if not candidates:
            return None
        graph_file = candidates[-1]
        try:
            return json.loads(graph_file.read_text(encoding="utf-8"))
        except Exception:
            return None

    def export_canonical_files(self) -> Dict[str, Any]:
        """Export all authored narrative context and nodes into canonical project files.
        
        Writes:
        - graph/project_graph.json (and sandbox/graph/project_graph.json)
        - story/synopsis.md, story/cast.json, story/locations.json, story/props.json, story/world.json, story/scenes.json
        - story_context.json
        """
        import json
        import sqlite3

        nodes: List[Dict[str, Any]] = []
        edges: List[Dict[str, Any]] = []

        # 1. Primary Authority: Canonical project_graph.json on disk
        graph_data = self.get_story_graph()
        if graph_data:
            nodes_raw = graph_data.get("nodes") or []
            if isinstance(nodes_raw, dict):
                nodes = [dict(v, cid=k) if isinstance(v, dict) and "cid" not in v else v for k, v in nodes_raw.items()]
            else:
                nodes = list(nodes_raw)
            edges_raw = graph_data.get("edges") or []
            if isinstance(edges_raw, dict):
                edges = list(edges_raw.values())
            else:
                edges = list(edges_raw)

        # 2. Secondary fallback: Check store.db only if no canonical graph nodes exist on disk
        if not nodes:
            store_candidates = list(self.storyatom_dir.glob("*/store.db"))
            if store_candidates and store_candidates[0].is_file():
                try:
                    con = sqlite3.connect(store_candidates[0])
                    con.row_factory = sqlite3.Row
                    nodes = [dict(r) for r in con.execute("SELECT * FROM nodes WHERE is_current=1").fetchall()]
                    try:
                        edges = [dict(r) for r in con.execute("SELECT * FROM edges").fetchall()]
                    except Exception:
                        edges = []
                    con.close()
                except Exception:
                    pass

        # 3. Tertiary fallback: main.output.json
        if not nodes:
            for out_file in self.storyatom_dir.glob("**/main.output.json"):
                try:
                    data = json.loads(out_file.read_text(encoding="utf-8"))
                    for n in data.get("nodes") or []:
                        if isinstance(n, dict) and "cid" in n:
                            nodes.append(n)
                except Exception:
                    pass

        formatted_nodes: List[Dict[str, Any]] = []
        for n in nodes:
            node = dict(n)
            for k in ("fields", "locked", "cid_history"):
                if isinstance(node.get(k), str):
                    try:
                        node[k] = json.loads(node[k])
                    except Exception:
                        pass
            formatted_nodes.append(node)

        graph_payload = {
            "format": "storyatom.graph/v1.5",
            "counts": {"nodes": len(formatted_nodes)},
            "nodes": formatted_nodes,
            "edges": edges,
        }

        self.graph_dir.mkdir(parents=True, exist_ok=True)
        (self.graph_dir / "project_graph.json").write_text(
            json.dumps(graph_payload, indent=2), encoding="utf-8"
        )
        try:
            from core.storyatom_paths import resolve_story_atom_graph_path
            active_story_graph = resolve_story_atom_graph_path(self.root)
        except Exception:
            active_story_graph = None
        sandbox_dirs = list(self.storyatom_dir.glob("proj_*"))
        if not sandbox_dirs:
            try:
                manifest = self.get_manifest()
                sandbox_dirs = [self.storyatom_dir / manifest.id]
            except Exception:
                sandbox_dirs = []
        for s_dir in sandbox_dirs:
            try:
                scoped_source = (
                    active_story_graph is not None
                    and active_story_graph.parent == s_dir / "graph"
                    and active_story_graph.name != "project_graph.json"
                )
                if scoped_source:
                    # A scope export is authoritative for its medium. Keep the
                    # generic sibling intact; it may be a separate outline.
                    continue
                (s_dir / "graph").mkdir(parents=True, exist_ok=True)
                (s_dir / "graph" / "project_graph.json").write_text(
                    json.dumps(graph_payload, indent=2), encoding="utf-8"
                )
            except Exception:
                pass

        self.story_dir.mkdir(parents=True, exist_ok=True)

        cast_nodes = {n["cid"]: (n.get("fields") or n.get("body") or {}) for n in formatted_nodes if n.get("type") in ("cast", "age", "xtr", "crd", "character")}
        (self.story_dir / "cast.json").write_text(json.dumps(cast_nodes, indent=2), encoding="utf-8")

        loc_nodes = {n["cid"]: (n.get("fields") or n.get("body") or {}) for n in formatted_nodes if n.get("type") in ("loc", "subloc", "location")}
        (self.story_dir / "locations.json").write_text(json.dumps(loc_nodes, indent=2), encoding="utf-8")

        prop_nodes = {n["cid"]: (n.get("fields") or n.get("body") or {}) for n in formatted_nodes if n.get("type") in ("prop", "mode")}
        (self.story_dir / "props.json").write_text(json.dumps(prop_nodes, indent=2), encoding="utf-8")

        world_nodes = {n["cid"]: (n.get("fields") or n.get("body") or {}) for n in formatted_nodes if n.get("type") in ("syn", "vis", "cul", "spc", "aes", "world")}
        (self.story_dir / "world.json").write_text(json.dumps(world_nodes, indent=2), encoding="utf-8")

        scene_nodes = {n["cid"]: (n.get("fields") or n.get("body") or {}) for n in formatted_nodes if n.get("type") in ("scn", "scene", "beat", "cut", "page", "panel")}
        (self.story_dir / "scenes.json").write_text(json.dumps(scene_nodes, indent=2), encoding="utf-8")

        dlg_nodes = {n["cid"]: (n.get("fields") or n.get("body") or {}) for n in formatted_nodes if n.get("type") in ("dlg", "speech_tag", "dialogue")}
        (self.story_dir / "dialogue.json").write_text(json.dumps(dlg_nodes, indent=2), encoding="utf-8")

        syn_lines = []
        for n in formatted_nodes:
            if n.get("type") == "syn":
                f = n.get("fields") or {}
                syn_lines.append(f"# Synopsis\n\n**Logline**: {f.get('logline', '')}\n\n**Premise**: {f.get('premise', '')}\n\n## Core Narrative\n{f.get('synopsis', '')}\n")
        if not syn_lines and self.story_context_path.is_file():
            try:
                sc = json.loads(self.story_context_path.read_text(encoding="utf-8"))
                if sc.get("premise") or sc.get("logline") or sc.get("synopsis"):
                    syn_lines.append(f"# Synopsis\n\n**Logline**: {sc.get('logline', '')}\n\n**Premise**: {sc.get('premise', '')}\n\n## Core Narrative\n{sc.get('synopsis', '')}\n")
            except Exception:
                pass
        if syn_lines:
            (self.story_dir / "synopsis.md").write_text("\n".join(syn_lines), encoding="utf-8")

        try:
            from pipeline.directing.story_context import extract_story_context
            extract_story_context(self.root)
        except Exception:
            pass

        return {
            "ok": True,
            "nodes_exported": len(formatted_nodes),
            "cast": len(cast_nodes),
            "locations": len(loc_nodes),
            "props": len(prop_nodes),
            "world": len(world_nodes),
            "scenes": len(scene_nodes),
            "graph_file": str(self.graph_dir / "project_graph.json"),
        }

    def rebuild_store_from_files(self, sandbox_dir: Path | str | None = None) -> Path:
        """Reconstruct Story Atom's store.db from the canonical project_graph.json."""
        import json
        import sqlite3

        schema_path = Path(__file__).resolve().parents[1] / "pipeline" / "storyatom" / "store_schema.sql"
        if not schema_path.is_file():
            raise RuntimeError(f"Cannot locate Morpheus story graph schema at {schema_path}")
        schema_sql = schema_path.read_text(encoding="utf-8")

        if sandbox_dir is None:
            manifest = self.get_manifest()
            sandbox = self.storyatom_dir / manifest.id
        else:
            sandbox = Path(sandbox_dir).resolve()

        sandbox.mkdir(parents=True, exist_ok=True)
        (sandbox / "graph").mkdir(parents=True, exist_ok=True)
        store_db = sandbox / "store.db"

        graph_data = None
        for candidate in [
            self.graph_dir / "project_graph.json",
            sandbox / "graph" / "project_graph.json",
            *sorted(self.root.glob("**/project_graph*.json")),
        ]:
            if candidate.is_file():
                try:
                    graph_data = json.loads(candidate.read_text(encoding="utf-8"))
                    break
                except Exception:
                    pass

        if graph_data:
            try:
                (sandbox / "graph" / "project_graph.json").write_text(
                    json.dumps(graph_data, indent=2), encoding="utf-8"
                )
            except Exception:
                pass

        if not graph_data or not graph_data.get("nodes"):
            store_type = _story_atom_store_type()
            manifest = self.get_manifest()
            with store_type.open(sandbox, manifest.id):
                pass
            return store_db

        if store_db.is_file():
            try:
                store_db.unlink(missing_ok=True)
            except Exception:
                pass
        for extra in [sandbox / "store.db-wal", sandbox / "store.db-shm"]:
            try:
                extra.unlink(missing_ok=True)
            except Exception:
                pass

        manifest = self.get_manifest()
        proj_id = manifest.id
        run_id = f"run_{proj_id}"
        now = datetime.now(timezone.utc).isoformat()

        con = sqlite3.connect(str(store_db))
        try:
            try:
                con.executescript("""
                    DROP TABLE IF EXISTS tags;
                    DROP TABLE IF EXISTS patches;
                    DROP TABLE IF EXISTS edges;
                    DROP TABLE IF EXISTS nodes;
                """)
                con.executescript(schema_sql)
            except Exception:
                con.executescript(schema_sql.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS"))
                con.execute("DELETE FROM nodes")
                con.execute("DELETE FROM edges")
                con.execute("DELETE FROM patches")
                con.execute("DELETE FROM tags")
            for n in graph_data.get("nodes") or []:
                guid = n.get("guid") or str(uuid.uuid4())
                cid = n.get("cid") or ""
                n_proj = n.get("project") or proj_id
                run = n.get("run") or run_id
                ntype = n.get("type") or (cid.split("_", 1)[0] if "_" in cid else "node")
                wave = str(n.get("wave") or "1")
                scope = n.get("scope")
                authored_by = n.get("authored_by") or "rebuild"
                version = int(n.get("version") or 1)
                fields = n.get("fields") or {}
                body_val = n.get("body")
                if isinstance(body_val, (dict, list)):
                    body = json.dumps(body_val, ensure_ascii=False)
                elif body_val is None:
                    body = ""
                else:
                    body = str(body_val)
                locked = n.get("locked") or []
                stale = 1 if n.get("stale") else 0
                stale_reason = n.get("stale_reason") or ""
                history = n.get("cid_history") or []
                created_at = n.get("created_at") or now

                con.execute(
                    "INSERT INTO nodes (guid, cid, project, run, type, wave, scope, authored_by, version, is_current, fields, body, locked, stale, stale_reason, cid_history, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        guid, cid, n_proj, run, ntype, wave, scope, authored_by, version,
                        json.dumps(fields, ensure_ascii=False), body,
                        json.dumps(locked, ensure_ascii=False), stale, stale_reason,
                        json.dumps(history, ensure_ascii=False), created_at
                    )
                )

            for e in graph_data.get("edges") or []:
                con.execute(
                    "INSERT INTO edges (project, from_cid, to_cid, type, evidence, span_from, span_to, authored_by, run) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        e.get("project") or proj_id, e.get("from_cid", ""), e.get("to_cid", ""),
                        e.get("type", ""), e.get("evidence", ""), e.get("span_from"), e.get("span_to"),
                        e.get("authored_by", "rebuild"), e.get("run", run_id)
                    )
                )

            con.commit()
        finally:
            con.close()

        return store_db

    def rebuild_sqlite_from_files(self) -> Path:
        """Reconstruct project.sqlite3 from the canonical project files and media directory tree."""
        import sqlite3

        if self.db_path.is_file():
            try:
                self.db_path.unlink(missing_ok=True)
            except Exception:
                pass

        manifest = self.get_manifest()
        now = datetime.now(timezone.utc).isoformat()

        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS project_info (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute("CREATE TABLE IF NOT EXISTS story_nodes (id TEXT PRIMARY KEY, node_type TEXT, name TEXT, data TEXT, updated_at TEXT)")
            conn.execute("CREATE TABLE IF NOT EXISTS media_assets (id TEXT PRIMARY KEY, category TEXT, file_path TEXT, prompt TEXT, metadata TEXT, created_at TEXT)")
            conn.execute("CREATE TABLE IF NOT EXISTS prompt_history (id TEXT PRIMARY KEY, stage TEXT, prompt TEXT, response TEXT, model TEXT, created_at TEXT)")

            conn.execute("INSERT OR REPLACE INTO project_info (key, value) VALUES ('name', ?)", (manifest.name,))
            conn.execute("INSERT OR REPLACE INTO project_info (key, value) VALUES ('id', ?)", (manifest.id,))
            conn.execute("INSERT OR REPLACE INTO project_info (key, value) VALUES ('slug', ?)", (manifest.slug,))
            conn.execute("INSERT OR REPLACE INTO project_info (key, value) VALUES ('scope', ?)", (manifest.scope,))
            conn.execute("INSERT OR REPLACE INTO project_info (key, value) VALUES ('media_style', ?)", (manifest.media_style,))
            conn.execute("INSERT OR REPLACE INTO project_info (key, value) VALUES ('created_at', ?)", (manifest.created_at,))

            ctx_file = self.root / "story_context.json"
            if ctx_file.is_file():
                try:
                    ctx = json.loads(ctx_file.read_text(encoding="utf-8"))
                    for cid, cdata in ctx.get("cast", {}).items():
                        conn.execute("INSERT OR REPLACE INTO story_nodes VALUES (?, ?, ?, ?, ?)", (cid, "cast", cdata.get("name", cid), json.dumps(cdata), now))
                    for lid, ldata in ctx.get("locations", {}).items():
                        conn.execute("INSERT OR REPLACE INTO story_nodes VALUES (?, ?, ?, ?, ?)", (lid, "location", ldata.get("name", lid), json.dumps(ldata), now))
                    for pid, pdata in ctx.get("props", {}).items():
                        conn.execute("INSERT OR REPLACE INTO story_nodes VALUES (?, ?, ?, ?, ?)", (pid, "prop", pdata.get("name", pid), json.dumps(pdata), now))
                    for evt in ctx.get("events", []):
                        eid = evt.get("cid", "")
                        if eid:
                            conn.execute("INSERT OR REPLACE INTO story_nodes VALUES (?, ?, ?, ?, ?)", (eid, "event", evt.get("line", eid), json.dumps(evt), now))
                except Exception:
                    pass

            graph = self.get_story_graph()
            if graph:
                raw_nodes = graph.get("nodes") or []
                nodes_list = [dict(v, cid=k) if isinstance(v, dict) and "cid" not in v else v for k, v in raw_nodes.items()] if isinstance(raw_nodes, dict) else list(raw_nodes)
                for node in nodes_list:
                    if isinstance(node, dict):
                        cid = node.get("cid", "")
                        ntype = node.get("type", "")
                        raw_fields = node.get("fields") or node.get("body") or {}
                        if isinstance(raw_fields, str):
                            try:
                                fields = json.loads(raw_fields)
                            except Exception:
                                fields = {"text": raw_fields}
                        elif isinstance(raw_fields, dict):
                            fields = raw_fields
                        else:
                            fields = {}
                        name = fields.get("name") or fields.get("title") or node.get("name") or cid
                        if cid:
                            conn.execute("INSERT OR REPLACE INTO story_nodes VALUES (?, ?, ?, ?, ?)", (cid, ntype, name, json.dumps(fields), now))

            categories = {
                "casts": self.casts_dir,
                "locations": self.locations_dir,
                "prompts": self.prompts_dir,
                "frames": self.frames_dir,
                "3D": self.three_d_dir,
                "video": self.video_dir,
                "audio": self.audio_dir,
            }
            for cat_name, cat_dir in categories.items():
                if cat_dir.is_dir():
                    for f in cat_dir.iterdir():
                        if f.is_file():
                            rel_path = f.relative_to(self.root).as_posix()
                            conn.execute("INSERT OR REPLACE INTO media_assets VALUES (?, ?, ?, ?, ?, ?)", (f.name, cat_name, rel_path, "", "", now))

            conn.commit()
        finally:
            conn.close()

        return self.db_path

    def rebuild_all_indexes(self) -> Dict[str, Any]:
        """Rebuild both store.db and project.sqlite3 from the canonical files."""
        self.export_canonical_files()
        store_path = self.rebuild_store_from_files()
        sqlite_path = self.rebuild_sqlite_from_files()
        return {
            "ok": True,
            "store_db": str(store_path),
            "project_sqlite3": str(sqlite_path),
            "summary": self.get_summary(),
        }

    def author_synopsis(
        self,
        *,
        logline: str = "",
        premise: str = "",
        synopsis: str = "",
    ) -> Dict[str, Any]:
        """Validate and write synopsis to canonical files first, then rebuild SQLite indexes."""
        now = datetime.now(timezone.utc).isoformat()
        self.story_dir.mkdir(parents=True, exist_ok=True)

        # 1. Write story/synopsis.md
        syn_md = f"# Synopsis\n\n**Logline**: {logline.strip()}\n\n**Premise**: {premise.strip()}\n\n## Core Narrative\n{synopsis.strip()}\n"
        (self.story_dir / "synopsis.md").write_text(syn_md, encoding="utf-8")

        # 2. Write story_context.json
        ctx_data: Dict[str, Any] = {}
        if self.story_context_path.is_file():
            try:
                ctx_data = json.loads(self.story_context_path.read_text(encoding="utf-8"))
            except Exception:
                ctx_data = {}
        ctx_data["logline"] = logline.strip()
        ctx_data["premise"] = premise.strip()
        ctx_data["synopsis"] = synopsis.strip()
        self.story_context_path.write_text(json.dumps(ctx_data, indent=2), encoding="utf-8")

        # 3. Update canonical graph/project_graph.json
        graph = self.get_story_graph() or {"format": "storyatom.graph/v1.5", "counts": {"nodes": 0}, "nodes": [], "edges": []}
        nodes = graph.get("nodes") or []
        nodes_list = [dict(v, cid=k) if isinstance(v, dict) and "cid" not in v else v for k, v in nodes.items()] if isinstance(nodes, dict) else list(nodes)
        
        found = False
        for n in nodes_list:
            if isinstance(n, dict) and n.get("type") == "syn":
                fields = n.get("fields") if isinstance(n.get("fields"), dict) else {}
                fields["logline"] = logline.strip()
                fields["premise"] = premise.strip()
                fields["synopsis"] = synopsis.strip()
                n["fields"] = fields
                found = True
                break
        if not found:
            syn_node = {
                "guid": str(uuid.uuid4()),
                "cid": "syn_main",
                "type": "syn",
                "fields": {
                    "logline": logline.strip(),
                    "premise": premise.strip(),
                    "synopsis": synopsis.strip(),
                },
                "authored_by": "author_synopsis",
                "created_at": now,
            }
            nodes_list.append(syn_node)

        graph["nodes"] = nodes_list
        graph["counts"] = {"nodes": len(nodes_list)}
        self.graph_dir.mkdir(parents=True, exist_ok=True)
        (self.graph_dir / "project_graph.json").write_text(json.dumps(graph, indent=2), encoding="utf-8")

        # 4. Rebuild derived SQLite indexes from canonical files
        return self.rebuild_all_indexes()

    def author_node(
        self,
        *,
        cid: str,
        ntype: str,
        name: str = "",
        fields: Optional[Dict[str, Any]] = None,
        body: Any = None,
        edges: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Validate and write a story node to canonical files first, then rebuild SQLite indexes."""
        if not cid or not str(cid).strip():
            raise ValueError("Node cid is required.")
        cid = str(cid).strip()
        ntype = str(ntype).strip().lower()
        now = datetime.now(timezone.utc).isoformat()
        node_fields = dict(fields or {})
        if name and "name" not in node_fields:
            node_fields["name"] = name

        # 1. Update canonical graph/project_graph.json
        graph = self.get_story_graph() or {"format": "storyatom.graph/v1.5", "counts": {"nodes": 0}, "nodes": [], "edges": []}
        nodes = graph.get("nodes") or []
        nodes_list = [dict(v, cid=k) if isinstance(v, dict) and "cid" not in v else v for k, v in nodes.items()] if isinstance(nodes, dict) else list(nodes)
        existing_edges = list(graph.get("edges") or [])

        target_node = None
        for n in nodes_list:
            if isinstance(n, dict) and n.get("cid") == cid:
                target_node = n
                break

        if target_node is not None:
            cur_fields = target_node.get("fields") if isinstance(target_node.get("fields"), dict) else {}
            cur_fields.update(node_fields)
            target_node["fields"] = cur_fields
            if body is not None:
                target_node["body"] = body
            target_node["updated_at"] = now
        else:
            new_node = {
                "guid": str(uuid.uuid4()),
                "cid": cid,
                "type": ntype,
                "name": name or cid,
                "fields": node_fields,
                "body": body or "",
                "authored_by": "local_authoring",
                "created_at": now,
            }
            nodes_list.append(new_node)

        if edges:
            for edge in edges:
                if isinstance(edge, dict):
                    existing_edges.append(edge)

        graph["nodes"] = nodes_list
        graph["edges"] = existing_edges
        graph["counts"] = {"nodes": len(nodes_list)}
        self.graph_dir.mkdir(parents=True, exist_ok=True)
        (self.graph_dir / "project_graph.json").write_text(json.dumps(graph, indent=2), encoding="utf-8")

        # 2. Write to corresponding story/<type>.json file
        self.story_dir.mkdir(parents=True, exist_ok=True)
        type_file_map = {
            "cast": "cast.json", "age": "cast.json", "character": "cast.json", "xtr": "cast.json", "crd": "cast.json",
            "loc": "locations.json", "location": "locations.json", "subloc": "locations.json",
            "prop": "props.json", "mode": "props.json",
            "world": "world.json", "vis": "world.json", "cul": "world.json", "spc": "world.json", "aes": "world.json",
            "scene": "scenes.json", "scn": "scenes.json", "beat": "scenes.json",
            "dlg": "dialogue.json", "dialogue": "dialogue.json",
        }
        target_file_name = type_file_map.get(ntype, f"{ntype}.json")
        target_path = self.story_dir / target_file_name
        story_data: Dict[str, Any] = {}
        if target_path.is_file():
            try:
                story_data = json.loads(target_path.read_text(encoding="utf-8"))
            except Exception:
                story_data = {}
        story_data[cid] = node_fields
        target_path.write_text(json.dumps(story_data, indent=2), encoding="utf-8")

        # 3. Update story_context.json if cast/location/prop
        if ntype in ("cast", "character", "loc", "location", "prop"):
            ctx_data: Dict[str, Any] = {}
            if self.story_context_path.is_file():
                try:
                    ctx_data = json.loads(self.story_context_path.read_text(encoding="utf-8"))
                except Exception:
                    ctx_data = {}
            ctx_bucket = "cast" if ntype in ("cast", "character") else ("locations" if ntype in ("loc", "location") else "props")
            bucket = ctx_data.setdefault(ctx_bucket, {})
            bucket[cid] = node_fields
            self.story_context_path.write_text(json.dumps(ctx_data, indent=2), encoding="utf-8")

        # 4. Rebuild derived SQLite indexes from canonical files
        return self.rebuild_all_indexes()

    def remove_node(self, cid: str) -> Dict[str, Any]:
        """Delete a node from canonical files first, then rebuild SQLite indexes."""
        cid = str(cid).strip()
        graph = self.get_story_graph()
        if graph and graph.get("nodes"):
            nodes_list = [dict(v, cid=k) if isinstance(v, dict) and "cid" not in v else v for k, v in graph.get("nodes", {}).items()] if isinstance(graph.get("nodes"), dict) else list(graph.get("nodes") or [])
            filtered_nodes = [n for n in nodes_list if isinstance(n, dict) and n.get("cid") != cid]
            filtered_edges = [e for e in (graph.get("edges") or []) if isinstance(e, dict) and e.get("from_cid") != cid and e.get("to_cid") != cid]
            graph["nodes"] = filtered_nodes
            graph["edges"] = filtered_edges
            graph["counts"] = {"nodes": len(filtered_nodes)}
            (self.graph_dir / "project_graph.json").write_text(json.dumps(graph, indent=2), encoding="utf-8")

        # Clean from story/*.json
        if self.story_dir.is_dir():
            for f in self.story_dir.glob("*.json"):
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                    if isinstance(data, dict) and cid in data:
                        del data[cid]
                        f.write_text(json.dumps(data, indent=2), encoding="utf-8")
                except Exception:
                    pass

        # Clean from story_context.json
        if self.story_context_path.is_file():
            try:
                ctx_data = json.loads(self.story_context_path.read_text(encoding="utf-8"))
                for bucket in ("cast", "locations", "props"):
                    if isinstance(ctx_data.get(bucket), dict) and cid in ctx_data[bucket]:
                        del ctx_data[bucket][cid]
                self.story_context_path.write_text(json.dumps(ctx_data, indent=2), encoding="utf-8")
            except Exception:
                pass

        # Rebuild derived SQLite indexes
        return self.rebuild_all_indexes()

    def sync_to_sqlite(self) -> None:
        """Mirror discovered assets, references, and narrative context to project.sqlite3."""
        self.export_canonical_files()
        if not self.db_path.is_file():
            self.rebuild_sqlite_from_files()
            return

        import shutil
        import sqlite3

        for src in (self.references_dir / "characters").glob("*.*"):
            if src.is_file():
                dest = self.casts_dir / src.name
                if not dest.exists():
                    try:
                        shutil.copy2(src, dest)
                    except Exception:
                        pass

        for src in (self.references_dir / "locations").glob("*.*"):
            if src.is_file():
                dest = self.locations_dir / src.name
                if not dest.exists():
                    try:
                        shutil.copy2(src, dest)
                    except Exception:
                        pass

        legacy_frames = self.root / "frames" / "composed"
        if legacy_frames.is_dir():
            for src in legacy_frames.glob("*.*"):
                if src.is_file():
                    dest = self.frames_dir / src.name
                    if not dest.exists():
                        try:
                            shutil.copy2(src, dest)
                        except Exception:
                            pass

        legacy_video = self.root / "video" / "clips"
        if legacy_video.is_dir():
            for src in legacy_video.glob("*.mp4"):
                if src.is_file():
                    dest = self.video_dir / src.name
                    if not dest.exists():
                        try:
                            shutil.copy2(src, dest)
                        except Exception:
                            pass

        now = datetime.now(timezone.utc).isoformat()
        try:
            conn = sqlite3.connect(str(self.db_path))
            try:
                ctx_file = self.root / "story_context.json"
                if ctx_file.is_file():
                    try:
                        ctx = json.loads(ctx_file.read_text(encoding="utf-8"))
                        for cid, cdata in ctx.get("cast", {}).items():
                            conn.execute(
                                "INSERT OR REPLACE INTO story_nodes (id, node_type, name, data, updated_at) VALUES (?, ?, ?, ?, ?)",
                                (cid, "cast", cdata.get("name", cid), json.dumps(cdata), now),
                            )
                        for lid, ldata in ctx.get("locations", {}).items():
                            conn.execute(
                                "INSERT OR REPLACE INTO story_nodes (id, node_type, name, data, updated_at) VALUES (?, ?, ?, ?, ?)",
                                (lid, "location", ldata.get("name", lid), json.dumps(ldata), now),
                            )
                        for eid, edata in ctx.get("events", {}).items():
                            conn.execute(
                                "INSERT OR REPLACE INTO story_nodes (id, node_type, name, data, updated_at) VALUES (?, ?, ?, ?, ?)",
                                (eid, "event", edata.get("title", eid), json.dumps(edata), now),
                            )
                    except Exception:
                        pass

                categories = {
                    "casts": self.casts_dir,
                    "locations": self.locations_dir,
                    "prompts": self.prompts_dir,
                    "frames": self.frames_dir,
                    "3D": self.three_d_dir,
                    "video": self.video_dir,
                    "audio": self.audio_dir,
                }
                for cat_name, cat_dir in categories.items():
                    if cat_dir.is_dir():
                        for f in cat_dir.iterdir():
                            if f.is_file():
                                rel_path = f.relative_to(self.root).as_posix()
                                conn.execute(
                                    "INSERT OR REPLACE INTO media_assets (id, category, file_path, prompt, metadata, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                                    (f.name, cat_name, rel_path, "", "", now),
                                )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass

    def get_summary(self) -> Dict[str, Any]:
        """Return a complete diagnostic and state summary of this project. Read-only."""
        manifest = self.get_manifest()
        graph = self.get_story_graph() or {}
        nodes = graph.get("nodes", [])

        characters_count = len([n for n in nodes if n.get("cid", "").startswith("cast_") or n.get("branch") == "person"])
        locations_count = len([n for n in nodes if n.get("cid", "").startswith("loc_")])
        props_count = len([n for n in nodes if n.get("cid", "").startswith("prop_") or n.get("cid", "").startswith("pro_")])
        scenes_count = len([n for n in nodes if n.get("cid", "").startswith("scn_") or n.get("cid", "").startswith("scene_")])
        beats_count = len([n for n in nodes if n.get("cid", "").startswith("beat_")])
        dialogue_count = len([n for n in nodes if n.get("cid", "").startswith("dlg_")])
        events_count = len([n for n in nodes if n.get("cid", "").startswith("chr_")])

        # If story_context.json is present, prefer its authoritative Wave 3.5 counts
        ctx_file = self.root / "story_context.json"
        if ctx_file.is_file():
            try:
                ctx_data = json.loads(ctx_file.read_text(encoding="utf-8"))
                if ctx_data.get("cast"):
                    characters_count = max(characters_count, len(ctx_data["cast"]))
                if ctx_data.get("locations"):
                    locations_count = max(locations_count, len(ctx_data["locations"]))
                if ctx_data.get("props"):
                    props_count = max(props_count, len(ctx_data["props"]))
                if ctx_data.get("events"):
                    events_count = max(events_count, len(ctx_data["events"]))
            except Exception:
                pass

        frames_found = set(self.frames_dir.rglob("*.png")) | set((self.root / "frames").rglob("*.png")) | set(self.frames_dir.rglob("*.jpg")) | set((self.root / "frames").rglob("*.jpg"))
        videos_found = set(self.video_dir.rglob("*.mp4")) | set((self.root / "video").rglob("*.mp4")) | set((self.root / "clips").rglob("*.mp4"))
        frames_count = len(frames_found)
        videos_count = len(videos_found)

        return {
            "id": manifest.id,
            "name": manifest.name,
            "slug": manifest.slug,
            "root": str(self.root),
            "targetDir": str(self.root),
            "scope": manifest.scope,
            "media_style": manifest.media_style,
            "current_phase": manifest.current_phase,
            "phases": manifest.phases,
            "story": {
                "has_graph": bool(nodes) or ctx_file.is_file(),
                "total_nodes": len(nodes) or (events_count + characters_count + locations_count + props_count),
                "characters": characters_count,
                "locations": locations_count,
                "props": props_count,
                "scenes": scenes_count,
                "beats": beats_count,
                "events": events_count,
                "dialogues": dialogue_count,
            },
            "media": {
                "frames": frames_count,
                "videos": videos_count,
            },
            "references": self.list_references(),
            "updated_at": manifest.updated_at,
        }
