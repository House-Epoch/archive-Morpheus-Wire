"""Context builder for LLM prompts."""

from typing import Optional, List, Dict, Any
from uuid import UUID

from app.db.repositories import EntityRepository, FieldRepository, ProjectRepository
from app.db.supabase import get_supabase_admin


class ContextBuilder:
    """Builds context for LLM prompts from world data."""

    def __init__(self):
        client = get_supabase_admin()
        self.project_repo = ProjectRepository(client)
        self.entity_repo = EntityRepository(client)
        self.field_repo = FieldRepository(client)
    
    async def build_world_context(self, project_id: UUID, include_source: bool = True) -> str:
        """Build world-level context from project config and original input."""
        project = await self.project_repo.get(project_id)
        if not project:
            return ""

        config = project.get("world_config", {})
        parts = []

        if config.get("era"):
            parts.append(f"Era: {config['era']}")
        if config.get("tech_level"):
            parts.append(f"Technology Level: {config['tech_level']}")
        if config.get("visual_style"):
            parts.append(f"Visual Style: {config['visual_style']}")
        if config.get("tone"):
            parts.append(f"Tone: {config['tone']}")
        if config.get("setting"):
            parts.append(f"Setting: {config['setting']}")
        if config.get("themes"):
            parts.append(f"Themes: {', '.join(config['themes'])}")

        # Include original source material for richer context
        if include_source and project.get("original_input"):
            original = project["original_input"]
            # Truncate if too long but keep substantial context
            if len(original) > 2000:
                original = original[:2000] + "..."
            parts.append(f"\n=== SOURCE MATERIAL ===\n{original}")

        return "\n".join(parts) if parts else "No world configuration set."
    
    async def build_entity_context(self, entity_id: UUID, include_fields: bool = True) -> str:
        """Build context for a specific entity."""
        entity = await self.entity_repo.get(entity_id)
        if not entity:
            return ""
        
        parts = [
            f"Entity: {entity['name']} ({entity['tag']})",
            f"Category: {entity['category_prefix']}"
        ]
        
        if entity.get("foundation_data"):
            parts.append(f"Foundation: {entity['foundation_data']}")
        
        if include_fields:
            fields = await self.field_repo.get_all_for_entity(entity_id)
            if fields:
                parts.append("Fields:")
                for tab, tab_fields in fields.items():
                    for path, field in tab_fields.items():
                        value = field.get("field_value") or field.get("field_value_json")
                        if value:
                            parts.append(f"  {path}: {value}")
        
        return "\n".join(parts)
    
    async def build_related_context(self, entity_id: UUID, project_id: UUID) -> str:
        """Build context from all entities in the project for coherent world-building."""
        entity = await self.entity_repo.get(entity_id)
        if not entity:
            return ""

        # Get all entities in project
        all_entities = await self.entity_repo.list_by_project(project_id)

        # Group entities by category for organized context
        by_category = {}
        for e in all_entities:
            if e["id"] == str(entity_id):
                continue
            cat = e["category_prefix"]
            if cat not in by_category:
                by_category[cat] = []
            by_category[cat].append(e)

        if not by_category:
            return "No other entities in this world yet."

        parts = ["=== OTHER ENTITIES IN THIS WORLD ==="]

        # Canonical category labels from morpheus-notation-bible.md
        cat_labels = {
            "CHAR_": "Characters",
            "LOC_": "Locations",
            "PROP_": "Props",
            "POLITICAL_": "Political",
            "SPECIES_": "Species",
            "BIOME_": "Biomes",
            "CELESTIAL_": "Celestial",
            "TECH_": "Tech/Magic",
            "STYLE_": "Styles",
            "CULTURE_": "Cultures"
        }

        for cat, entities in by_category.items():
            label = cat_labels.get(cat, cat)
            parts.append(f"\n{label}:")
            for e in entities[:10]:  # Limit per category
                desc = f"  - {e['name']}"
                if e.get("extraction_source"):
                    # Include brief context from extraction
                    source = e["extraction_source"][:100]
                    if len(e["extraction_source"]) > 100:
                        source += "..."
                    desc += f": {source}"
                parts.append(desc)

        return "\n".join(parts)
    
    async def build_full_context(
        self, 
        entity_id: UUID, 
        project_id: UUID,
        include_world: bool = True,
        include_related: bool = True
    ) -> str:
        """Build complete context for inference."""
        parts = []
        
        if include_world:
            world_ctx = await self.build_world_context(project_id)
            if world_ctx:
                parts.append(f"=== World Context ===\n{world_ctx}")
        
        entity_ctx = await self.build_entity_context(entity_id)
        if entity_ctx:
            parts.append(f"=== Current Entity ===\n{entity_ctx}")
        
        if include_related:
            related_ctx = await self.build_related_context(entity_id, project_id)
            if related_ctx:
                parts.append(f"=== Related Entities ===\n{related_ctx}")
        
        return "\n\n".join(parts)

