"""
Lucid Lines AI - Narrative Engine
Main engine for narrative tracking and management.
"""

import logging
from typing import Dict, List, Any, Optional
from pathlib import Path
import json

from .plot_tracker import PlotTracker, PlotPoint
from .arc_manager import ArcManager, StoryArc
from .tension_curve import TensionCurve
from ..context_engine import ContextEngine
from ...handlers.llm_handler import LLMHandler
from ...handlers.json_wrapper import JSONWrapper

logger = logging.getLogger(__name__)


class NarrativeEngine:
    """
    Main narrative engine coordinating plot, arcs, and tension.
    Integrates with Context Engine for story element relationships.
    """
    
    def __init__(
        self,
        project_dir: Path,
        context_engine: Optional[ContextEngine] = None,
        llm_handler: Optional[LLMHandler] = None
    ):
        self.project_dir = project_dir
        self.context_engine = context_engine or ContextEngine(project_dir)
        self.llm = llm_handler
        self.json_wrapper = JSONWrapper()
        
        self.plot_tracker = PlotTracker()
        self.arc_manager = ArcManager()
        self.tension_curve = TensionCurve()
        
        self._load_state()
    
    def _load_state(self) -> None:
        """Load narrative state from disk."""
        narrative_file = self.project_dir / "narrative.json"
        if narrative_file.exists():
            try:
                with open(narrative_file, 'r') as f:
                    data = json.load(f)
                self._restore_from_dict(data)
                logger.info("Loaded narrative state")
            except Exception as e:
                logger.error(f"Failed to load narrative state: {e}")
    
    def _save_state(self) -> None:
        """Save narrative state to disk."""
        narrative_file = self.project_dir / "narrative.json"
        try:
            with open(narrative_file, 'w') as f:
                json.dump(self.to_dict(), f, indent=2)
            logger.info("Saved narrative state")
        except Exception as e:
            logger.error(f"Failed to save narrative state: {e}")
    
    def create_plot_point(self, **kwargs) -> PlotPoint:
        """Create a plot point and update context graph."""
        point = self.plot_tracker.create_plot_point(**kwargs)
        
        # Add to context graph
        point_type = "plot_critical" if point.type.value in ["climax", "crisis"] else "plot_major"
        node_id = self.context_engine.create_node(
            element_type=point_type,
            name=point.title,
            display_name=point.title,
            metadata={"description": point.description, "type": point.type.value}
        )
        
        # Link to characters
        for char_id in point.characters_involved:
            self.context_engine.create_edge(
                source_id=node_id,
                target_id=char_id,
                relation="rel_acts",
                label="involves"
            )
        
        self._save_state()
        return point
    
    def create_arc(self, **kwargs) -> StoryArc:
        """Create a story arc and update context graph."""
        arc = self.arc_manager.create_arc(**kwargs)
        
        # Add to context graph
        arc_type = "arc_main" if arc.arc_type.value == "main" else "arc_sub"
        node_id = self.context_engine.create_node(
            element_type=arc_type,
            name=arc.name,
            display_name=arc.name,
            metadata={"description": arc.description, "theme": arc.theme}
        )
        
        # Link to primary character
        if arc.primary_character:
            self.context_engine.create_edge(
                source_id=node_id,
                target_id=arc.primary_character,
                relation="rel_acts",
                label="follows"
            )
        
        self._save_state()
        return arc
    
    async def generate_narrative_structure(
        self,
        world_bible: Dict[str, Any],
        template: str = "three_act"
    ) -> Dict[str, Any]:
        """Generate narrative structure from world bible using AI."""
        if not self.llm:
            raise ValueError("LLM handler required for generation")
        
        # Apply tension template
        self.tension_curve.apply_template(template)
        
        # Build prompt for narrative generation
        characters = world_bible.get("characters", [])
        char_summary = "\n".join([
            f"- {c.get('name')}: {c.get('role', '')} - {c.get('description', '')}"
            for c in characters[:10]
        ])
        
        prompt = f"""Based on these story elements, create a narrative outline.

CHARACTERS:
{char_summary}

THEMES: {', '.join(world_bible.get('themes', []))}

Create a {template.replace('_', ' ')} structure with:
1. Main story arc
2. 2-3 subplot arcs
3. Key plot points for each arc

Return JSON:
{{
  "main_arc": {{
    "name": "...",
    "description": "...",
    "theme": "..."
  }},
  "subplots": [...],
  "plot_points": [
    {{
      "title": "...",
      "description": "...",
      "type": "inciting_incident|rising_action|midpoint|crisis|climax|resolution",
      "tension_level": 0.0-1.0,
      "characters": ["character names"]
    }}
  ]
}}"""
        
        response = await self.llm.generate(prompt=prompt, model="gemini_flash", max_tokens=3000)
        result = self.json_wrapper.extract_json(response)
        
        if result:
            # Create arcs and plot points from result
            if "main_arc" in result:
                self.create_arc(
                    name=result["main_arc"].get("name", "Main Story"),
                    description=result["main_arc"].get("description", ""),
                    arc_type="main",
                    theme=result["main_arc"].get("theme")
                )
            
            for subplot in result.get("subplots", []):
                self.create_arc(
                    name=subplot.get("name", "Subplot"),
                    description=subplot.get("description", ""),
                    arc_type="subplot"
                )
            
            for pp in result.get("plot_points", []):
                self.create_plot_point(
                    title=pp.get("title", ""),
                    description=pp.get("description", ""),
                    point_type=pp.get("type", "beat"),
                    tension_level=pp.get("tension_level", 0.5),
                    characters=pp.get("characters", [])
                )
        
        self._save_state()
        return self.to_dict()
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert engine state to dictionary."""
        return {
            "plot_points": self.plot_tracker.to_dict()["plot_points"],
            "arcs": self.arc_manager.to_dict()["arcs"],
            "tension_curve": self.tension_curve.to_dict(),
        }
    
    def _restore_from_dict(self, data: Dict[str, Any]) -> None:
        """Restore state from dictionary."""
        # Restore would recreate objects from saved data
        # Simplified for now - full implementation would parse and recreate
        pass

