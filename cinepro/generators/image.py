"""
CineProAgent - Image Generator
Generates visual poetry prompts for image generation.
"""

from .base import BaseGenerator
from ..prompts.image import IMAGE_SYSTEM_PROMPT


class ImageGenerator(BaseGenerator):
    """Generates visual poetry prompts for image generation."""
    
    @property
    def generator_type(self) -> str:
        return "image"
    
    @property
    def system_prompt(self) -> str:
        return IMAGE_SYSTEM_PROMPT
    
    def _format_markdown(self, parsed: dict) -> str:
        """Format image prompts as Markdown."""
        lines = ["# Image Prompts\n"]
        
        if "style_tag" in parsed:
            lines.append(f"**Style Tag:** {parsed['style_tag']}\n")
        
        for prompt in parsed.get("image_prompts", []):
            frame_id = prompt.get("frame_id", "Unknown")
            lines.append(f"## {frame_id}\n")
            lines.append(f"**Scene:** {prompt.get('scene_number', '?')}\n")
            
            subjects = prompt.get("subjects", [])
            if subjects:
                lines.append(f"**Subjects:** {', '.join(subjects)}\n")
            
            if comp := prompt.get("composition"):
                lines.append(f"**Shot:** {comp.get('shot_type', '?')} @ {comp.get('camera_angle', '?')}\n")
                lines.append(f"**Camera Position:** {comp.get('camera_position', '?')}\n")
            
            lines.append(f"\n### Prompt\n\n{prompt.get('prompt', '')}\n")
            lines.append(f"\n**Character Count:** {prompt.get('char_count', len(prompt.get('prompt', '')))}\n")
            lines.append("\n---\n")
        
        return "\n".join(lines)

