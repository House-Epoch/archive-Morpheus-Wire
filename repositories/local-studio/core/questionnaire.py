"""Interactive Questionnaire & Intake Engine for Morpheus Wire.

Guides users and autonomous agents through creative discovery:
1. Story premise & narrative intent
2. Media format (feature film, short story, comic, trailer)
3. Aesthetic style & visual treatment
4. Reference intake (character sketches, location photos, mood boards)
5. Proof generation (cast turnarounds, location proofs, ingredients)
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class QuestionnaireState:
    project_id: str
    premise: str = ""
    media_scope: str = "agnostic"  # agnostic, film, short_story, comic, trailer, music_video
    visual_style: str = "live_clear"
    aspect_ratio: str = "16:9"
    creative_freedom: str = "balanced"  # strict, balanced, creative
    user_references: List[str] = field(default_factory=list)
    character_notes: Dict[str, str] = field(default_factory=dict)
    location_notes: Dict[str, str] = field(default_factory=dict)
    proofs_generated: bool = False
    approved_by_user: bool = False
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class QuestionnaireManager:
    """Manages the interactive interview questionnaire for a project."""

    def __init__(self, project_root: Path | str):
        self.root = Path(project_root).resolve()
        self.file_path = self.root / "questionnaire.json"

    def load(self) -> QuestionnaireState:
        """Load current questionnaire state."""
        if not self.file_path.is_file():
            # Derive project_id from project.json if available
            proj_id = "unknown"
            proj_manifest = self.root / "project.json"
            if proj_manifest.is_file():
                try:
                    data = json.loads(proj_manifest.read_text(encoding="utf-8"))
                    proj_id = data.get("id", proj_id)
                except Exception:
                    pass
            state = QuestionnaireState(project_id=proj_id)
            self.save(state)
            return state

        data = json.loads(self.file_path.read_text(encoding="utf-8"))
        return QuestionnaireState(
            project_id=data.get("project_id", "unknown"),
            premise=data.get("premise", ""),
            media_scope=data.get("media_scope", "agnostic"),
            visual_style=data.get("visual_style", "live_clear"),
            aspect_ratio=data.get("aspect_ratio", "16:9"),
            creative_freedom=data.get("creative_freedom", "balanced"),
            user_references=data.get("user_references", []),
            character_notes=data.get("character_notes", {}),
            location_notes=data.get("location_notes", {}),
            proofs_generated=data.get("proofs_generated", False),
            approved_by_user=data.get("approved_by_user", False),
            updated_at=data.get("updated_at", ""),
        )

    def save(self, state: QuestionnaireState) -> None:
        """Save questionnaire state to disk."""
        state.updated_at = datetime.now(timezone.utc).isoformat()
        temp_file = self.file_path.with_suffix(".tmp")
        temp_file.write_text(json.dumps(asdict(state), indent=2), encoding="utf-8")
        temp_file.replace(self.file_path)

    def update_answers(
        self,
        premise: Optional[str] = None,
        media_scope: Optional[str] = None,
        visual_style: Optional[str] = None,
        aspect_ratio: Optional[str] = None,
        creative_freedom: Optional[str] = None,
        references: Optional[List[str]] = None,
        character_notes: Optional[Dict[str, str]] = None,
        location_notes: Optional[Dict[str, str]] = None,
        approved: Optional[bool] = None,
    ) -> QuestionnaireState:
        """Update any subset of questionnaire answers."""
        state = self.load()
        if premise is not None:
            state.premise = premise
        if media_scope is not None:
            state.media_scope = media_scope
        if visual_style is not None:
            state.visual_style = visual_style
        if aspect_ratio is not None:
            state.aspect_ratio = aspect_ratio
        if creative_freedom is not None:
            state.creative_freedom = creative_freedom
        if references is not None:
            state.user_references = references
        if character_notes is not None:
            state.character_notes.update(character_notes)
        if location_notes is not None:
            state.location_notes.update(location_notes)
        if approved is not None:
            state.approved_by_user = approved

        self.save(state)

        # Synchronize answers back to project.json and onboarding_config.json
        from core.local_project import LocalProject
        proj = LocalProject(self.root)
        if proj.exists():
            if media_scope:
                proj.update_scope(media_scope)
            manifest = proj.get_manifest()
            if visual_style:
                manifest.media_style = visual_style
            if aspect_ratio:
                manifest.aspect_ratio = aspect_ratio
            if creative_freedom:
                manifest.creative_freedom = creative_freedom
            proj.save_manifest(manifest)

        return state
