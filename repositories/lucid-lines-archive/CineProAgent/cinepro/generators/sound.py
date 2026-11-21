"""
CineProAgent - Sound Generator
Generates sonic landscape prompts for audio design.
"""

from .base import BaseGenerator
from ..prompts.sound import SOUND_SYSTEM_PROMPT


class SoundGenerator(BaseGenerator):
    """Generates sonic landscape prompts for audio design."""
    
    @property
    def generator_type(self) -> str:
        return "sound"
    
    @property
    def system_prompt(self) -> str:
        return SOUND_SYSTEM_PROMPT
    
    def _format_markdown(self, parsed: dict) -> str:
        """Format sound prompts as Markdown."""
        lines = ["# Sound Prompts\n"]
        
        sound_prompts = parsed.get("sound_prompts", {})
        scenes = sound_prompts.get("scenes", [])
        
        for scene in scenes:
            scene_id = scene.get("scene_id", "Unknown")
            title = scene.get("title", "Untitled")
            duration = scene.get("duration", "?")
            
            lines.append(f"## {scene_id}: {title}\n")
            lines.append(f"**Duration:** {duration}\n")
            
            # Ambient bed
            if ambient := scene.get("ambient_bed"):
                lines.append("\n### Ambient Bed\n")
                lines.append(f"{ambient.get('description', '')}\n")
                
                if layers := ambient.get("layers"):
                    lines.append("\n**Layers:**")
                    lines.append(f"- Intimate: {layers.get('intimate', '')}")
                    lines.append(f"- Room: {layers.get('room', '')}")
                    lines.append(f"- Beyond: {layers.get('beyond', '')}")
                
                lines.append(f"\n**Level:** {ambient.get('level_db', -12)}dB")
            
            # SFX Timeline
            if sfx := scene.get("sfx_timeline"):
                lines.append("\n### SFX Timeline\n")
                for effect in sfx:
                    time_code = effect.get("time_code", "?")
                    trigger = effect.get("action_trigger", "")
                    lines.append(f"\n**{time_code}** - {trigger}")
                    for e in effect.get("effects", []):
                        lines.append(f"- {e.get('sound', '')}")
                        lines.append(f"  - Sync: {e.get('sync_point', '')}")
                        lines.append(f"  - Level: {e.get('level_db', -6)}dB")
            
            # Music
            if music := scene.get("music"):
                lines.append("\n### Music\n")
                lines.append(f"**Suno Prompt:** {music.get('suno_prompt', '')}\n")
                lines.append(f"**Entry:** {music.get('entry_point', '')}")
                lines.append(f"**Exit:** {music.get('exit_behavior', '')}")
                lines.append(f"**Function:** {music.get('emotional_function', '')}")
                lines.append(f"**Level:** {music.get('level_db', -15)}dB")
            
            lines.append("\n---\n")
        
        return "\n".join(lines)

