"""
Reference Sheet Processor

Processes reference images and extracts visual attributes using AI.
Uses Isaac 0.1 (Gemini) for detailed attribute extraction.
"""

import re
import json
from pathlib import Path
from typing import Optional
from uuid import uuid4

from ..models.entities import ReferenceSheet, CharacterAttributes, PropAttributes
from ..clients.isaac_client import IsaacClient


class ReferenceProcessor:
    """
    Processes reference sheet images to extract visual attributes.
    
    Filename format: entity_id.png (e.g., char_alice.png, prop_sword.png)
    """
    
    ENTITY_ID_PATTERN = re.compile(r'^(char|prop)_([a-z0-9_]+)\.(?:png|jpg|jpeg)$', re.IGNORECASE)
    
    CHARACTER_EXTRACTION_PROMPT = """Analyze this character reference sheet and extract the following attributes in JSON format:

{
    "hair_color": "exact color description",
    "hair_style": "style description (length, texture, etc.)",
    "eye_color": "exact color",
    "skin_tone": "description",
    "costume_description": "detailed outfit description",
    "costume_colors": ["list", "of", "colors"],
    "accessories": ["list", "of", "accessories"],
    "distinguishing_features": ["list", "of", "notable", "features"],
    "body_type": "description",
    "approximate_age": "age range or description"
}

Be precise and detailed. Only include attributes that are clearly visible."""

    PROP_EXTRACTION_PROMPT = """Analyze this prop reference sheet and extract the following attributes in JSON format:

{
    "material": "primary material",
    "color": "main color(s)",
    "size_description": "relative size description",
    "condition": "new, worn, damaged, etc.",
    "distinguishing_marks": ["list", "of", "notable", "features"],
    "style_period": "era or style if applicable"
}

Be precise and detailed. Only include attributes that are clearly visible."""

    def __init__(self, isaac_client: Optional[IsaacClient] = None):
        self.isaac_client = isaac_client or IsaacClient()
    
    async def process_reference(
        self,
        image_path: Path,
        entity_id: Optional[str] = None,
        extract_attributes: bool = True
    ) -> ReferenceSheet:
        """
        Process a reference sheet image.
        
        Args:
            image_path: Path to the reference image
            entity_id: Optional entity ID (extracted from filename if not provided)
            extract_attributes: Whether to use AI to extract attributes
        
        Returns:
            ReferenceSheet with extracted attributes
        """
        # Parse entity ID from filename if not provided
        if not entity_id:
            entity_id = self._parse_entity_id(image_path.name)
        
        # Determine entity type
        entity_type = self._get_entity_type(entity_id)
        display_name = self._to_display_name(entity_id)
        
        # Extract attributes using AI if requested
        attributes = None
        if extract_attributes:
            attributes = await self._extract_attributes(image_path, entity_type)
        
        return ReferenceSheet(
            id=str(uuid4()),
            entity_id=entity_id,
            entity_type=entity_type,
            display_name=display_name,
            image_path=str(image_path),
            attributes=attributes
        )
    
    def _parse_entity_id(self, filename: str) -> str:
        """Extract entity ID from filename."""
        match = self.ENTITY_ID_PATTERN.match(filename)
        if match:
            prefix = match.group(1).lower()
            name = match.group(2).lower()
            return f"{prefix}_{name}"
        
        # Fallback: use filename without extension
        stem = Path(filename).stem.lower()
        return f"entity_{stem}"
    
    def _get_entity_type(self, entity_id: str) -> str:
        """Determine entity type from entity ID."""
        if entity_id.startswith('char_'):
            return 'character'
        elif entity_id.startswith('prop_'):
            return 'prop'
        return 'unknown'
    
    def _to_display_name(self, entity_id: str) -> str:
        """Convert entity ID to display name."""
        # Remove prefix and convert underscores to spaces
        parts = entity_id.split('_', 1)
        if len(parts) > 1:
            name = parts[1]
        else:
            name = entity_id
        return name.replace('_', ' ').title()
    
    async def _extract_attributes(
        self,
        image_path: Path,
        entity_type: str
    ) -> Optional[dict]:
        """Use AI to extract visual attributes from reference image."""
        try:
            # Select appropriate prompt
            prompt = (
                self.CHARACTER_EXTRACTION_PROMPT 
                if entity_type == 'character' 
                else self.PROP_EXTRACTION_PROMPT
            )
            
            # Call Isaac for analysis
            response = await self.isaac_client.analyze_image(
                image_path=image_path,
                prompt=prompt
            )
            
            # Parse JSON from response
            attributes = self._parse_json_response(response)
            
            # Validate and convert to appropriate schema
            if entity_type == 'character' and attributes:
                return CharacterAttributes(**attributes).model_dump()
            elif entity_type == 'prop' and attributes:
                return PropAttributes(**attributes).model_dump()
            
            return attributes
            
        except Exception as e:
            # Log error but don't fail - attributes are optional
            print(f"Warning: Failed to extract attributes: {e}")
            return None
    
    def _parse_json_response(self, response: str) -> Optional[dict]:
        """Extract JSON from AI response."""
        try:
            # Try direct parse first
            return json.loads(response)
        except json.JSONDecodeError:
            pass
        
        # Try to find JSON block in response
        json_match = re.search(r'\{[^{}]*\}', response, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass
        
        return None

