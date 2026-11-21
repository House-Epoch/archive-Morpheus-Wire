"""Nano Banana Pro client (Gemini 3 Image) for single-pass image editing."""
import google.generativeai as genai
import json
import base64
from pathlib import Path
from typing import Optional
from datetime import datetime
from ..core.config import get_settings


class NanoBananaClient:
    """Client wrapper for Nano Banana Pro (Gemini) image editing."""
    
    MODEL = "gemini-2.0-flash-exp"  # Using Gemini for image generation/editing
    
    def __init__(self):
        self.settings = get_settings()
        genai.configure(api_key=self.settings.gemini_api_key)
        self.model = genai.GenerativeModel(self.MODEL)
    
    async def execute_edit(
        self,
        image_path: str,
        edit_instructions: list[dict],
        output_dir: str
    ) -> dict:
        """Execute single-pass edit on image using arrow notation."""
        image_data = self._load_image(image_path)
        
        # Build hierarchical prompt with arrow notation
        prompt = self._build_edit_prompt(edit_instructions)
        
        start_time = datetime.utcnow()
        
        try:
            # Generate edited image
            response = await self._generate_edit(prompt, image_data)
            
            # Save result
            output_path = self._save_result(response, image_path, output_dir)
            
            execution_time = int((datetime.utcnow() - start_time).total_seconds() * 1000)
            
            return {
                "status": "success",
                "output_path": output_path,
                "execution_time_ms": execution_time
            }
        except Exception as e:
            return {
                "status": "failed",
                "error": str(e),
                "execution_time_ms": int((datetime.utcnow() - start_time).total_seconds() * 1000)
            }
    
    def _build_edit_prompt(self, instructions: list[dict]) -> str:
        """Build edit prompt using hierarchy and arrow notation."""
        # Sort by priority (1=highest)
        sorted_instructions = sorted(instructions, key=lambda x: x.get("priority", 4))
        
        # Group by category
        categories = {"character": [], "position": [], "environment": [], "props": []}
        for inst in sorted_instructions:
            cat = inst.get("category", "props")
            if cat in categories:
                categories[cat].append(inst)
        
        # Build prompt sections
        prompt_parts = ["Edit this image with the following changes:\n"]
        
        category_labels = {
            "character": "CHARACTER EDITS (Highest Priority - Preserve face)",
            "position": "POSITION EDITS",
            "environment": "ENVIRONMENT EDITS",
            "props": "PROP EDITS (Lowest Priority)"
        }
        
        for cat, label in category_labels.items():
            if categories[cat]:
                prompt_parts.append(f"\n{label}:")
                for inst in categories[cat]:
                    arrow = inst.get("arrow_notation", f"{inst.get('current_value', '')} → {inst.get('target_value', '')}")
                    entity = inst.get("entity_id", "")
                    attr = inst.get("attribute", "")
                    prompt_parts.append(f"  - [{entity}] {attr}: {arrow}")
        
        prompt_parts.append("\n\nIMPORTANT: Preserve all unchanged elements exactly. Apply edits in single pass.")
        
        return "\n".join(prompt_parts)
    
    def _load_image(self, image_path: str) -> dict:
        """Load image for API."""
        path = Path(image_path)
        with open(path, "rb") as f:
            data = f.read()
        
        mime_type = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        return {"mime_type": mime_type, "data": data}
    
    async def _generate_edit(self, prompt: str, image_data: dict) -> str:
        """Generate edited image."""
        image_part = {"mime_type": image_data["mime_type"], "data": image_data["data"]}
        
        # Note: This is a placeholder - actual image editing would use
        # Gemini's image generation capabilities or a dedicated editing API
        response = self.model.generate_content([
            prompt,
            image_part
        ])
        
        return response.text
    
    def _save_result(self, response: str, original_path: str, output_dir: str) -> str:
        """Save edited image result."""
        # For now, return placeholder - actual implementation would save generated image
        original = Path(original_path)
        output = Path(output_dir) / f"{original.stem}_edited{original.suffix}"
        
        # Placeholder: In production, decode and save the generated image
        return str(output)
    
    async def verify_edit(
        self,
        original_path: str,
        edited_path: str,
        expected_changes: list[dict]
    ) -> dict:
        """Verify that edits were applied correctly."""
        original_data = self._load_image(original_path)
        edited_data = self._load_image(edited_path)
        
        changes_desc = "\n".join([
            f"- {c.get('entity_id')}: {c.get('arrow_notation')}"
            for c in expected_changes
        ])
        
        prompt = f"""Compare these two images and verify the edits were applied.

Expected changes:
{changes_desc}

Image 1: Original
Image 2: Edited

Return JSON with:
- "verified_changes": array of changes that were successfully applied
- "failed_changes": array of changes that were not applied or applied incorrectly
- "unintended_changes": any changes that weren't requested
- "verification_passed": true/false
- "confidence": 0.0 to 1.0

Return ONLY valid JSON."""

        image_parts = [
            {"mime_type": original_data["mime_type"], "data": original_data["data"]},
            {"mime_type": edited_data["mime_type"], "data": edited_data["data"]}
        ]
        
        response = self.model.generate_content([prompt] + image_parts)
        
        try:
            content = response.text.strip()
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            return json.loads(content.strip())
        except json.JSONDecodeError:
            return {"raw_response": response.text, "verification_passed": False}

