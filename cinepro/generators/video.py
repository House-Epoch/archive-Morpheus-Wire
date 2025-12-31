"""
CineProAgent - Video Generator
Generates motion choreography prompts for video generation.
"""

from .base import BaseGenerator
from ..prompts.video import VIDEO_SYSTEM_PROMPT


class VideoGenerator(BaseGenerator):
    """Generates motion choreography prompts for video generation."""
    
    @property
    def generator_type(self) -> str:
        return "video"
    
    @property
    def system_prompt(self) -> str:
        return VIDEO_SYSTEM_PROMPT
    
    def _format_markdown(self, parsed: dict) -> str:
        """Format video prompts as Markdown."""
        lines = ["# Video Prompts\n"]
        
        video_prompts = parsed.get("video_prompts", {})
        scenes = video_prompts.get("scenes", [])
        
        for scene in scenes:
            scene_id = scene.get("scene_id", "Unknown")
            title = scene.get("title", "Untitled")
            duration = scene.get("duration_estimate", "?")
            
            lines.append(f"## {scene_id}: {title}\n")
            lines.append(f"**Duration:** {duration}\n")
            
            if pacing := scene.get("pacing_notes"):
                lines.append(f"**Pacing:** {pacing}\n")
            
            lines.append(f"\n### Sequence Prompt\n\n{scene.get('sequence_prompt', '')}\n")
            
            if detailed := scene.get("sequence_prompt_detailed"):
                lines.append(f"\n### Detailed Sequence\n\n{detailed}\n")
            
            # Frame timeline
            timeline = scene.get("frame_timeline", [])
            if timeline:
                lines.append("\n### Frame Timeline\n")
                for frame in timeline:
                    ref = frame.get("ref", "?")
                    time_in = frame.get("time_in", 0)
                    time_out = frame.get("time_out", 0)
                    lines.append(f"\n**{ref}** ({time_in}s - {time_out}s)")
                    lines.append(f"- Camera: {frame.get('camera_motion', 'static')}")
                    lines.append(f"- Subject: {frame.get('subject_motion', 'static')}")
                    lines.append(f"- Transition In: {frame.get('transition_in', 'cut')}")
                    lines.append(f"- Transition Out: {frame.get('transition_out', 'cut')}")
            
            lines.append("\n---\n")
        
        return "\n".join(lines)

