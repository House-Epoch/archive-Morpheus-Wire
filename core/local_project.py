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


def slugify(text: str) -> str:
    """Convert text to a safe filename/directory slug."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text)
    return text.strip("-") or "morpheus-project"


@dataclass
class ProjectManifest:
    id: str
    name: str
    slug: str
    created_at: str
    updated_at: str
    scope: str = "film"  # film, short_story, comic, trailer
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
    vendor = Path(__file__).resolve().parents[1] / "vendors" / "story_atom"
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
        self.config_path = self.root / "source_files" / "onboarding_config.json"
        self.source_dir = self.root / "source"
        self.references_dir = self.root / "references"
        self.ingredients_dir = self.root / "ingredients"
        self.storyatom_dir = self.root / "story_atom"
        self.media_dir = self.root / "media"
        self.frames_dir = self.media_dir / "frames"
        self.video_dir = self.media_dir / "video"
        self.audio_dir = self.media_dir / "audio"

    @classmethod
    def initialize(
        cls,
        target_dir: Path | str,
        name: str = "Untitled Project",
        scope: str = "film",
        media_style: str = "live_clear",
        aspect_ratio: str = "16:9",
        creative_freedom: str = "balanced",
        source_text: str = "",
        raw_prompt: str = "",
        meta: Optional[Dict[str, Any]] = None,
    ) -> LocalProject:
        """Create and scaffold a brand new project directory."""
        store_type = _story_atom_store_type()
        target = Path(target_dir).resolve()
        if target.exists():
            if not target.is_dir():
                raise ValueError("The project destination is not a directory.")
            if any(target.iterdir()):
                raise ValueError(
                    "The project destination is not empty. Open the existing "
                    "project or choose an empty destination."
                )
        target.mkdir(parents=True, exist_ok=True)
        project = cls(target)

        # Create standard directory tree
        for folder in [
            project.source_dir,
            project.references_dir / "characters",
            project.references_dir / "locations",
            project.references_dir / "style",
            project.ingredients_dir,
            project.storyatom_dir,
            project.frames_dir,
            project.video_dir,
            project.audio_dir,
            project.root / "source_files",
            project.root / "graph",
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

        # Story Atom owns authored narrative data. Initialize its canonical
        # SQLite store now; never create a second story database or treat the
        # graph projection as writable source.
        with store_type.open(project.storyatom_dir / proj_id, proj_id):
            pass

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
            scope=data.get("scope", "film"),
            media_style=data.get("media_style", "live_clear"),
            aspect_ratio=data.get("aspect_ratio", "16:9"),
            creative_freedom=data.get("creative_freedom", "balanced"),
            current_phase=data.get("current_phase", "init"),
            phases=data.get("phases", {}),
            meta=data.get("meta", {}),
        )

    def save_manifest(self, manifest: ProjectManifest) -> None:
        """Persist the project manifest to disk."""
        manifest.updated_at = datetime.now(timezone.utc).isoformat()
        data = asdict(manifest)
        temp_path = self.manifest_path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temp_path.replace(self.manifest_path)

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

    def get_summary(self) -> Dict[str, Any]:
        """Return a complete diagnostic and state summary of this project."""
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
