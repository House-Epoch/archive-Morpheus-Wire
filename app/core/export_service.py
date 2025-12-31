"""Export service for world bible export/import."""

from typing import List, Dict, Any
from uuid import UUID
import json

from app.db.supabase import get_supabase_admin
from app.db.repositories import ProjectRepository, EntityRepository, FieldRepository
from app.models.export import ExportFormat, ExportSubset, ExportRequest, ExportPreview, ImportValidation


class ExportService:
    """Service for exporting and importing world bibles."""
    
    def __init__(self):
        client = get_supabase_admin()
        self.project_repo = ProjectRepository(client)
        self.entity_repo = EntityRepository(client)
        self.field_repo = FieldRepository(client)
    
    async def preview(self, request: ExportRequest) -> ExportPreview:
        """Generate export preview."""
        entities = await self._get_entities_for_export(request)
        
        incomplete = sum(1 for e in entities if e.get("status") != "complete")
        
        # Generate preview content
        if request.format == ExportFormat.JSON:
            preview = json.dumps(entities[:2], indent=2)[:500]
        elif request.format == ExportFormat.MARKDOWN:
            preview = await self._generate_markdown_preview(entities[:2])
        else:
            preview = f"Export will contain {len(entities)} entities"
        
        # Estimate size
        if request.format == ExportFormat.JSON:
            estimated = f"~{len(json.dumps(entities)) // 1024} KB"
        else:
            estimated = f"~{len(entities) * 2} KB"
        
        return ExportPreview(
            project_id=request.project_id,
            format=request.format,
            entity_count=len(entities),
            incomplete_count=incomplete,
            preview_content=preview,
            estimated_size=estimated
        )
    
    async def export_json(self, request: ExportRequest) -> Dict[str, Any]:
        """Export world bible as JSON."""
        project = await self.project_repo.get(request.project_id)
        entities = await self._get_entities_for_export(request)
        
        # Enrich entities with fields
        enriched = []
        for entity in entities:
            fields = await self.field_repo.get_all_for_entity(entity["id"])
            entity["fields"] = fields
            enriched.append(entity)
        
        return {
            "version": "1.0",
            "project": {
                "name": project.get("name"),
                "description": project.get("description"),
                "world_config": project.get("world_config", {})
            },
            "entities": enriched
        }
    
    async def export_markdown(self, request: ExportRequest) -> str:
        """Export world bible as Markdown."""
        project = await self.project_repo.get(request.project_id)
        entities = await self._get_entities_for_export(request)
        
        lines = [
            f"# {project.get('name', 'World Bible')}",
            "",
            project.get("description", ""),
            "",
            "---",
            ""
        ]
        
        # Group by category
        by_category: Dict[str, List] = {}
        for entity in entities:
            cat = entity.get("category_prefix", "OTHER")
            if cat not in by_category:
                by_category[cat] = []
            by_category[cat].append(entity)
        
        # Canonical category names from morpheus-notation-bible.md
        category_names = {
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
        
        for cat, cat_entities in by_category.items():
            lines.append(f"## {category_names.get(cat, cat)}")
            lines.append("")
            
            for entity in cat_entities:
                lines.append(f"### {entity.get('name')} ({entity.get('tag')})")
                lines.append("")
                
                # Add foundation data
                foundation = entity.get("foundation_data", {})
                for key, value in foundation.items():
                    lines.append(f"**{key.title()}:** {value}")
                
                # Add fields
                fields = await self.field_repo.get_all_for_entity(entity["id"])
                for tab, tab_fields in fields.items():
                    for path, field in tab_fields.items():
                        value = field.get("field_value") or field.get("field_value_json")
                        if value:
                            lines.append(f"**{path}:** {value}")
                
                lines.append("")
        
        return "\n".join(lines)
    
    async def export_csv(self, request: ExportRequest) -> str:
        """Export world bible as CSV."""
        import csv
        import io

        entities = await self._get_entities_for_export(request)

        output = io.StringIO()
        writer = csv.writer(output)

        # Header
        writer.writerow(["Tag", "Name", "Category", "Status", "Completion", "Role", "Concept"])

        for entity in entities:
            foundation = entity.get("foundation_data", {})
            writer.writerow([
                entity.get("tag", ""),
                entity.get("name", ""),
                entity.get("category_prefix", ""),
                entity.get("status", ""),
                entity.get("completion_percent", 0),
                foundation.get("role", ""),
                foundation.get("concept", "")
            ])

        return output.getvalue()

    async def validate_import(self, data: Dict[str, Any]) -> ImportValidation:
        """Validate import data."""
        errors = []
        warnings = []

        if "version" not in data:
            errors.append("Missing version field")

        if "entities" not in data:
            errors.append("Missing entities field")
            return ImportValidation(valid=False, errors=errors)

        entities = data.get("entities", [])
        categories = set()

        for i, entity in enumerate(entities):
            if "tag" not in entity:
                errors.append(f"Entity {i}: missing tag")
            if "category_prefix" not in entity:
                errors.append(f"Entity {i}: missing category_prefix")
            else:
                categories.add(entity["category_prefix"])
            if "name" not in entity:
                warnings.append(f"Entity {i}: missing name")

        return ImportValidation(
            valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            entity_count=len(entities),
            categories_found=list(categories)
        )
    
    async def _get_entities_for_export(self, request: ExportRequest) -> List[Dict[str, Any]]:
        """Get entities based on export subset."""
        if request.subset == ExportSubset.ALL:
            return await self.entity_repo.list_by_project(request.project_id)
        elif request.subset == ExportSubset.CATEGORY and request.category_prefix:
            return await self.entity_repo.list_by_project(
                request.project_id,
                category_prefix=request.category_prefix
            )
        elif request.subset == ExportSubset.SELECTED and request.entity_ids:
            entities = []
            for eid in request.entity_ids:
                entity = await self.entity_repo.get(eid)
                if entity:
                    entities.append(entity)
            return entities
        return []
    
    async def _generate_markdown_preview(self, entities: List[Dict]) -> str:
        """Generate markdown preview for first few entities."""
        lines = []
        for entity in entities:
            lines.append(f"### {entity.get('name')} ({entity.get('tag')})")
            foundation = entity.get("foundation_data", {})
            for key, value in list(foundation.items())[:3]:
                lines.append(f"**{key}:** {value}")
            lines.append("...")
        return "\n".join(lines)

