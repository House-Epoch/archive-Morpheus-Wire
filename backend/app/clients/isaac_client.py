"""Isaac 0.1 client (Gemini) for visual analysis and attribute extraction."""
import google.generativeai as genai
import json
import base64
from pathlib import Path
from typing import Optional
from ..core.config import get_settings


class IsaacClient:
    """Client wrapper for Isaac 0.1 (Gemini) visual analysis."""
    
    MODEL = "gemini-2.0-flash-exp"  # Using Gemini for visual analysis
    
    def __init__(self):
        self.settings = get_settings()
        genai.configure(api_key=self.settings.gemini_api_key)
        self.model = genai.GenerativeModel(self.MODEL)
    
    async def extract_character_attributes(self, image_path: str, entity_id: str) -> dict:
        """Extract canonical character attributes from reference sheet."""
        image_data = self._load_image(image_path)
        
        prompt = f"""Analyze this character reference sheet for {entity_id}.

Extract detailed canonical attributes:
1. hair_color: exact color description
2. hair_style: style, length, any accessories
3. eye_color: color and shape
4. skin_tone: description
5. costume_description: detailed clothing description
6. accessories: list of jewelry, items worn
7. distinguishing_features: unique marks, scars, etc.
8. age_appearance: apparent age range
9. build: body type description

Return ONLY valid JSON with these fields."""

        response = await self._generate_with_image(prompt, image_data)
        return self._parse_json_response(response)
    
    async def extract_location_attributes(self, image_path: str, entity_id: str) -> dict:
        """Extract canonical location attributes from reference sheet."""
        image_data = self._load_image(image_path)
        
        prompt = f"""Analyze this location reference sheet for {entity_id}.

Extract detailed canonical attributes:
1. lighting: type and quality of light
2. color_palette: dominant colors as array
3. key_elements: important visual elements as array
4. atmosphere: mood and feeling
5. time_of_day: if apparent

Return ONLY valid JSON with these fields."""

        response = await self._generate_with_image(prompt, image_data)
        return self._parse_json_response(response)
    
    async def compare_frame_to_reference(
        self,
        frame_path: str,
        reference_path: str,
        entity_id: str,
        canonical_attributes: dict
    ) -> dict:
        """Compare a frame against reference sheet for discrepancies."""
        frame_data = self._load_image(frame_path)
        ref_data = self._load_image(reference_path)
        
        prompt = f"""Compare these two images for character consistency.

Entity: {entity_id}
Canonical Attributes: {json.dumps(canonical_attributes)}

Image 1: Production frame
Image 2: Reference sheet (ground truth)

Identify any visual discrepancies in:
- Costume/clothing
- Hair color/style
- Accessories
- Face features
- Body position

Return JSON with:
- "matches": attributes that match correctly
- "discrepancies": array of {{attribute, expected, actual, severity, confidence}}
- "overall_consistency_score": 0.0 to 1.0

Return ONLY valid JSON."""

        response = await self._generate_with_images(prompt, [frame_data, ref_data])
        return self._parse_json_response(response)
    
    async def compare_adjacent_frames(
        self,
        target_path: str,
        neighbor_paths: list[str],
        entities: list[str]
    ) -> dict:
        """Compare target frame against neighboring frames for temporal consistency."""
        images = [self._load_image(target_path)]
        images.extend([self._load_image(p) for p in neighbor_paths])
        
        prompt = f"""Analyze these frames for temporal consistency.

Image 1: Target frame to analyze
Images 2+: Adjacent frames in sequence

Entities to check: {', '.join(entities)}

Identify any inconsistencies between the target and neighbors:
- Character appearance changes
- Prop position/appearance changes
- Lighting inconsistencies
- Background changes

Return JSON with:
- "consistent_elements": what stays consistent
- "discrepancies": array of {{entity_id, attribute, issue, severity}}
- "temporal_consistency_score": 0.0 to 1.0

Return ONLY valid JSON."""

        response = await self._generate_with_images(prompt, images)
        return self._parse_json_response(response)
    
    async def extract_attributes_from_url(self, image_url: str) -> dict:
        """Extract attributes from an image URL."""
        import httpx

        async with httpx.AsyncClient() as client:
            response = await client.get(image_url)
            response.raise_for_status()
            data = response.content

        # Determine mime type from URL or default to png
        mime_type = "image/png"
        if ".jpg" in image_url.lower() or ".jpeg" in image_url.lower():
            mime_type = "image/jpeg"
        elif ".webp" in image_url.lower():
            mime_type = "image/webp"

        image_data = {"mime_type": mime_type, "data": data}

        prompt = """Analyze this reference sheet image and extract all visual attributes.

Return JSON with:
- hair_color, hair_style (if character)
- eye_color, skin_tone (if character)
- costume_description, accessories (if character)
- distinguishing_features (array)
- color_palette (array of dominant colors)
- key_elements (array of important visual elements)

Return ONLY valid JSON."""

        response = await self._generate_with_image(prompt, image_data)
        return self._parse_json_response(response)

    def _load_image(self, image_path: str) -> dict:
        """Load image and prepare for Gemini API."""
        path = Path(image_path)
        with open(path, "rb") as f:
            data = f.read()

        mime_type = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        return {"mime_type": mime_type, "data": data}
    
    async def _generate_with_image(self, prompt: str, image_data: dict) -> str:
        """Generate response with single image."""
        image_part = {"mime_type": image_data["mime_type"], "data": image_data["data"]}
        response = self.model.generate_content([prompt, image_part])
        return response.text
    
    async def _generate_with_images(self, prompt: str, images: list[dict]) -> str:
        """Generate response with multiple images."""
        parts = [prompt]
        for img in images:
            parts.append({"mime_type": img["mime_type"], "data": img["data"]})
        response = self.model.generate_content(parts)
        return response.text
    
    def _parse_json_response(self, response: str) -> dict:
        """Parse JSON from response, handling markdown code blocks."""
        try:
            content = response.strip()
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            return json.loads(content.strip())
        except json.JSONDecodeError:
            return {"raw_response": response}

