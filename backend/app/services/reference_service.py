"""Reference sheet service using Isaac 0.1 for attribute extraction."""
import re
from pathlib import Path
from typing import Optional
from ..clients.isaac_client import IsaacClient
from ..models.entities import (
    ReferenceSheet, EntityType, 
    CharacterAttributes, LocationAttributes, PropAttributes
)


class ReferenceService:
    """Service for managing reference sheets and extracting canonical attributes."""
    
    # Filename pattern: ENTITY_ID_type_timestamp_labeled.png
    FILENAME_PATTERN = re.compile(
        r'^(CHAR|LOC|PROP)_([A-Z_]+?)(?:_sheet|_upload)?_(\d+)_labeled\.png$',
        re.IGNORECASE
    )
    
    def __init__(self):
        self.isaac_client = IsaacClient()
        self._reference_cache: dict[str, ReferenceSheet] = {}
    
    def parse_filename(self, filename: str) -> Optional[dict]:
        """Parse reference sheet filename to extract entity info."""
        match = self.FILENAME_PATTERN.match(filename)
        if not match:
            # Try simpler pattern
            if filename.startswith("CHAR_"):
                entity_id = filename.split("_sheet")[0].split("_upload")[0]
                return {"entity_type": "character", "entity_id": entity_id}
            elif filename.startswith("LOC_"):
                entity_id = filename.split("_sheet")[0].split("_upload")[0]
                return {"entity_type": "location", "entity_id": entity_id}
            elif filename.startswith("PROP_"):
                entity_id = filename.split("_sheet")[0].split("_upload")[0]
                return {"entity_type": "prop", "entity_id": entity_id}
            return None
        
        prefix, name, timestamp = match.groups()
        entity_type = {
            "CHAR": "character",
            "LOC": "location",
            "PROP": "prop"
        }.get(prefix.upper(), "character")
        
        return {
            "entity_type": entity_type,
            "entity_id": f"{prefix.upper()}_{name}",
            "timestamp": timestamp
        }
    
    async def extract_attributes(self, image_path: str) -> ReferenceSheet:
        """Extract canonical attributes from a reference sheet image."""
        path = Path(image_path)
        parsed = self.parse_filename(path.name)
        
        if not parsed:
            raise ValueError(f"Cannot parse reference filename: {path.name}")
        
        entity_id = parsed["entity_id"]
        entity_type = EntityType(parsed["entity_type"])
        
        # Extract attributes based on entity type
        if entity_type == EntityType.CHARACTER:
            raw_attrs = await self.isaac_client.extract_character_attributes(
                str(path), entity_id
            )
            attributes = CharacterAttributes(**{
                k: v for k, v in raw_attrs.items() 
                if k in CharacterAttributes.model_fields
            })
        elif entity_type == EntityType.LOCATION:
            raw_attrs = await self.isaac_client.extract_location_attributes(
                str(path), entity_id
            )
            attributes = LocationAttributes(**{
                k: v for k, v in raw_attrs.items()
                if k in LocationAttributes.model_fields
            })
        else:
            # Props - use character extraction as fallback
            raw_attrs = await self.isaac_client.extract_character_attributes(
                str(path), entity_id
            )
            attributes = PropAttributes(
                material=raw_attrs.get("material"),
                color=raw_attrs.get("color"),
                distinctive_features=raw_attrs.get("distinguishing_features", [])
            )
        
        # Create display name from entity_id
        display_name = entity_id.replace("CHAR_", "").replace("LOC_", "").replace("PROP_", "")
        display_name = display_name.replace("_", " ").title()
        
        reference = ReferenceSheet(
            entity_id=entity_id,
            entity_type=entity_type,
            display_name=display_name,
            file_path=str(path),
            attributes=attributes
        )
        
        # Cache it
        self._reference_cache[entity_id] = reference
        
        return reference
    
    async def extract_attributes_from_url(self, image_url: str) -> dict:
        """Extract attributes from a reference sheet image URL."""
        # Use Isaac client to extract attributes from URL
        raw_attrs = await self.isaac_client.extract_attributes_from_url(image_url)
        return raw_attrs

    def get_reference(self, entity_id: str) -> Optional[ReferenceSheet]:
        """Get cached reference sheet."""
        return self._reference_cache.get(entity_id)

    def get_all_references(self) -> list[ReferenceSheet]:
        """Get all cached reference sheets."""
        return list(self._reference_cache.values())

