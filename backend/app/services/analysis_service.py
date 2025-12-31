"""Analysis service for rolling window comparison and discrepancy detection."""
from typing import Optional
from datetime import datetime
from ..clients.grok_client import GrokClient
from ..clients.isaac_client import IsaacClient
from ..models.entities import Frame, Scene
from ..models.analysis import (
    Discrepancy, DiscrepancyType, SeverityLevel, 
    FrameAnalysis, AnalysisProgress
)
from .reference_service import ReferenceService
from .script_service import ScriptService


class AnalysisService:
    """Service for analyzing frames using rolling window comparison."""
    
    def __init__(
        self,
        reference_service: ReferenceService,
        script_service: ScriptService,
        window_size: int = 5
    ):
        self.reference_service = reference_service
        self.script_service = script_service
        self.window_size = window_size
        self.grok_client = GrokClient()
        self.isaac_client = IsaacClient()
    
    async def analyze_frame(
        self,
        frame: Frame,
        all_frames: list[Frame],
        scenes: list[dict],
        progress_callback: Optional[callable] = None
    ) -> FrameAnalysis:
        """Analyze a single frame using dual-model comparison."""
        # Get rolling window
        window_frames = self._get_window_frames(frame, all_frames)
        
        # Get scene context
        scene = self.script_service.get_scene_for_frame(scenes, frame.frame_number)
        expected_entities = scene.get("characters", []) if scene else []
        
        discrepancies = []
        grok_analysis = None
        isaac_analysis = None
        
        # 1. Reference Check - Compare to canonical reference sheets
        for entity_id in expected_entities:
            reference = self.reference_service.get_reference(entity_id)
            if reference:
                comparison = await self.isaac_client.compare_frame_to_reference(
                    frame.file_path,
                    reference.file_path,
                    entity_id,
                    reference.attributes.model_dump() if hasattr(reference.attributes, 'model_dump') else {}
                )
                
                isaac_analysis = comparison
                
                # Convert comparison results to discrepancies
                for disc in comparison.get("discrepancies", []):
                    discrepancies.append(Discrepancy(
                        frame_id=frame.id or "",
                        entity_id=entity_id,
                        discrepancy_type=self._map_discrepancy_type(disc.get("attribute", "")),
                        severity=self._map_severity(disc.get("severity", "medium")),
                        description=f"{disc.get('attribute')}: expected {disc.get('expected')}, found {disc.get('actual')}",
                        expected_value=disc.get("expected"),
                        actual_value=disc.get("actual"),
                        source="reference",
                        confidence=disc.get("confidence", 0.8)
                    ))
        
        # 2. Neighbor Check - Compare to adjacent frames
        if len(window_frames) > 1:
            neighbor_paths = [f.file_path for f in window_frames if f.id != frame.id]
            if neighbor_paths:
                temporal_comparison = await self.isaac_client.compare_adjacent_frames(
                    frame.file_path,
                    neighbor_paths[:4],  # Limit to 4 neighbors
                    expected_entities
                )
                
                for disc in temporal_comparison.get("discrepancies", []):
                    discrepancies.append(Discrepancy(
                        frame_id=frame.id or "",
                        entity_id=disc.get("entity_id", ""),
                        discrepancy_type=self._map_discrepancy_type(disc.get("attribute", "")),
                        severity=self._map_severity(disc.get("severity", "medium")),
                        description=disc.get("issue", "Temporal inconsistency detected"),
                        source="neighbor",
                        confidence=0.7
                    ))
        
        # 3. Script Alignment - Use Grok for context analysis
        if scene:
            # Get frame description from Isaac
            frame_desc = await self._get_frame_description(frame.file_path)
            
            grok_analysis = await self.grok_client.analyze_frame_context(
                scene.get("description", ""),
                expected_entities,
                frame_desc
            )
            
            for disc in grok_analysis.get("discrepancies", []):
                discrepancies.append(Discrepancy(
                    frame_id=frame.id or "",
                    entity_id=disc.get("entity_id", ""),
                    discrepancy_type=self._map_discrepancy_type(disc.get("issue", "")),
                    severity=self._map_severity(disc.get("severity", "low")),
                    description=disc.get("description", "Script alignment issue"),
                    source="script",
                    confidence=0.6
                ))
        
        # Deduplicate and prioritize discrepancies
        discrepancies = self._deduplicate_discrepancies(discrepancies)
        
        return FrameAnalysis(
            frame_id=frame.id or "",
            production_id=frame.production_id,
            window_frames=[f.id for f in window_frames if f.id],
            discrepancies=discrepancies,
            grok_analysis=grok_analysis,
            isaac_analysis=isaac_analysis,
            status="completed",
            completed_at=datetime.utcnow()
        )
    
    def _get_window_frames(self, target: Frame, all_frames: list[Frame]) -> list[Frame]:
        """Get frames in rolling window around target."""
        sorted_frames = sorted(all_frames, key=lambda f: f.frame_number)
        target_idx = next((i for i, f in enumerate(sorted_frames) if f.id == target.id), 0)
        
        half_window = self.window_size // 2
        start = max(0, target_idx - half_window)
        end = min(len(sorted_frames), target_idx + half_window + 1)
        
        return sorted_frames[start:end]
    
    async def _get_frame_description(self, frame_path: str) -> str:
        """Get textual description of frame contents."""
        # Use Isaac to describe the frame
        return f"Frame at {frame_path}"  # Placeholder
    
    def _map_discrepancy_type(self, attribute: str) -> DiscrepancyType:
        """Map attribute name to discrepancy type."""
        attr_lower = attribute.lower()
        if any(x in attr_lower for x in ["costume", "hair", "face", "eye", "skin", "accessory"]):
            return DiscrepancyType.CHARACTER
        elif any(x in attr_lower for x in ["position", "pose", "gesture", "orientation"]):
            return DiscrepancyType.POSITION
        elif any(x in attr_lower for x in ["background", "lighting", "atmosphere"]):
            return DiscrepancyType.ENVIRONMENT
        return DiscrepancyType.PROPS
    
    def _map_severity(self, severity: str) -> SeverityLevel:
        """Map severity string to enum."""
        mapping = {"critical": SeverityLevel.CRITICAL, "high": SeverityLevel.HIGH,
                   "medium": SeverityLevel.MEDIUM, "low": SeverityLevel.LOW}
        return mapping.get(severity.lower(), SeverityLevel.MEDIUM)
    
    def _deduplicate_discrepancies(self, discrepancies: list[Discrepancy]) -> list[Discrepancy]:
        """Remove duplicate discrepancies, keeping highest confidence."""
        seen = {}
        for d in discrepancies:
            key = (d.entity_id, d.discrepancy_type, d.description[:50])
            if key not in seen or d.confidence > seen[key].confidence:
                seen[key] = d
        return list(seen.values())

