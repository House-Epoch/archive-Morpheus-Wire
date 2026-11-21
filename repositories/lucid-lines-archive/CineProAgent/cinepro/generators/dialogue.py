"""
CineProAgent - Dialogue Generator
Generates voice performance scores for dialogue.
"""

from .base import BaseGenerator
from ..prompts.dialogue import DIALOGUE_SYSTEM_PROMPT


class DialogueGenerator(BaseGenerator):
    """Generates voice performance scores for dialogue."""
    
    @property
    def generator_type(self) -> str:
        return "dialogue"
    
    @property
    def system_prompt(self) -> str:
        return DIALOGUE_SYSTEM_PROMPT
    
    def _format_markdown(self, parsed: dict) -> str:
        """Format dialogue prompts as Markdown."""
        lines = ["# Dialogue Prompts\n"]
        
        dialogue_prompts = parsed.get("dialogue_prompts", {})
        scenes = dialogue_prompts.get("scenes", [])
        
        for scene in scenes:
            scene_id = scene.get("scene_id", "Unknown")
            lines.append(f"## Scene {scene_id}\n")
            
            for line_data in scene.get("lines", []):
                speaker = line_data.get("speaker", "Unknown")
                frame_ref = line_data.get("frame_ref", "")
                
                lines.append(f"\n### {speaker} ({frame_ref})\n")
                lines.append(f"\n**Tagged Script:**\n```\n{line_data.get('script_tagged', '')}\n```\n")
                lines.append(f"\n**Plain Script:** {line_data.get('script_plain', '')}\n")
                
                if notes := line_data.get("performance_notes"):
                    lines.append(f"\n**Performance Notes:** {notes}\n")
                
                if voice := line_data.get("voice_settings"):
                    lines.append(f"\n**Voice Settings:**")
                    lines.append(f"- Stability: {voice.get('stability', 0.5)}")
                    lines.append(f"- Similarity: {voice.get('similarity_boost', 0.75)}")
                    lines.append(f"- Style: {voice.get('style', 0.4)}")
            
            lines.append("\n---\n")
        
        # Screenplay format
        if screenplay := dialogue_prompts.get("screenplay_format"):
            lines.append("\n## Screenplay Format\n")
            lines.append(f"```\n{screenplay}\n```\n")
        
        return "\n".join(lines)

