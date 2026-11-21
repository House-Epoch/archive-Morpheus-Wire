"""
Rolling Window Analyzer

Implements dual-model analysis with rolling window comparison.
Uses Grok 4.1 Fast for quick analysis and Isaac 0.1 for detailed verification.
"""

import asyncio
from typing import Optional
from pathlib import Path
from uuid import uuid4
from datetime import datetime

from ..models.entities import Frame, ReferenceSheet
from ..models.analysis import FrameAnalysis, Discrepancy, DiscrepancyType, SeverityLevel
from ..clients.grok_client import GrokClient
from ..clients.isaac_client import IsaacClient


class RollingWindowAnalyzer:
    """
    Analyzes frames using a rolling window approach with dual-model verification.
    
    Window size: 3 frames (previous, current, next)
    Models: Grok 4.1 Fast (primary), Isaac 0.1 (verification)
    """
    
    WINDOW_SIZE = 3  # Previous, current, next
    
    ANALYSIS_PROMPT = """Analyze this frame for visual continuity. Compare against the reference sheets and identify any discrepancies.

For each entity visible in the frame, check:
1. CHARACTER: Hair color, costume, accessories, distinguishing features
2. PROPS: Color, position, condition, presence/absence
3. ENVIRONMENT: Lighting, background elements, time of day consistency
4. POSITION: Character positions relative to each other and props

Return a JSON object with this structure:
{
    "entities_detected": ["entity_id_1", "entity_id_2"],
    "discrepancies": [
        {
            "entity_id": "char_alice",
            "type": "character",
            "attribute": "hair_color",
            "expected": "blonde",
            "actual": "brown",
            "severity": "high",
            "confidence": 0.9,
            "description": "Hair color changed from blonde to brown"
        }
    ],
    "notes": "Any additional observations"
}

Severity levels: critical, high, medium, low
Types: character, position, environment, props"""

    def __init__(
        self,
        grok_client: Optional[GrokClient] = None,
        isaac_client: Optional[IsaacClient] = None
    ):
        self.grok_client = grok_client or GrokClient()
        self.isaac_client = isaac_client or IsaacClient()
    
    async def analyze_frame(
        self,
        frame: Frame,
        references: list[ReferenceSheet],
        window_frames: list[Frame],
        production_id: str
    ) -> FrameAnalysis:
        """
        Analyze a single frame with dual-model verification.
        
        Args:
            frame: The frame to analyze
            references: Reference sheets for comparison
            window_frames: Neighboring frames in the rolling window
            production_id: Production ID
        
        Returns:
            FrameAnalysis with detected discrepancies
        """
        analysis_id = str(uuid4())
        
        # Build context from references
        reference_context = self._build_reference_context(references)
        
        # Primary analysis with Grok
        grok_result = await self._analyze_with_grok(
            frame, reference_context, window_frames
        )
        
        # Verification with Isaac for high-confidence discrepancies
        isaac_result = None
        if grok_result.get('discrepancies'):
            isaac_result = await self._verify_with_isaac(
                frame, reference_context, grok_result
            )
        
        # Merge and reconcile results
        discrepancies = self._reconcile_results(
            frame.id, grok_result, isaac_result
        )
        
        return FrameAnalysis(
            id=analysis_id,
            frame_id=frame.id,
            production_id=production_id,
            window_frames=[f.id for f in window_frames],
            discrepancies=discrepancies,
            grok_analysis=grok_result,
            isaac_analysis=isaac_result,
            status='completed',
            created_at=datetime.utcnow(),
            completed_at=datetime.utcnow()
        )
    
    async def analyze_batch(
        self,
        frames: list[Frame],
        references: list[ReferenceSheet],
        production_id: str,
        progress_callback: Optional[callable] = None
    ) -> list[FrameAnalysis]:
        """Analyze multiple frames with rolling window."""
        results = []
        
        for i, frame in enumerate(frames):
            # Build rolling window
            window = self._get_window(frames, i)
            
            # Analyze frame
            analysis = await self.analyze_frame(
                frame, references, window, production_id
            )
            results.append(analysis)
            
            # Report progress
            if progress_callback:
                await progress_callback(i + 1, len(frames), frame.id)
        
        return results
    
    def _get_window(self, frames: list[Frame], index: int) -> list[Frame]:
        """Get rolling window frames around the current index."""
        window = []
        
        # Previous frame
        if index > 0:
            window.append(frames[index - 1])
        
        # Next frame
        if index < len(frames) - 1:
            window.append(frames[index + 1])
        
        return window
    
    def _build_reference_context(self, references: list[ReferenceSheet]) -> str:
        """Build context string from reference sheets."""
        context_parts = []
        
        for ref in references:
            attrs = ref.attributes or {}
            if isinstance(attrs, dict):
                attr_str = ", ".join(f"{k}: {v}" for k, v in attrs.items() if v)
            else:
                attr_str = str(attrs)
            
            context_parts.append(
                f"[{ref.entity_id}] {ref.display_name} ({ref.entity_type}): {attr_str}"
            )
        
        return "\n".join(context_parts)
    
    async def _analyze_with_grok(
        self,
        frame: Frame,
        reference_context: str,
        window_frames: list[Frame]
    ) -> dict:
        """Primary analysis using Grok 4.1 Fast."""
        # This will be implemented with actual Grok API call
        # For now, return empty result
        return {"entities_detected": [], "discrepancies": [], "notes": ""}
    
    async def _verify_with_isaac(
        self,
        frame: Frame,
        reference_context: str,
        grok_result: dict
    ) -> dict:
        """Verification using Isaac 0.1."""
        # This will be implemented with actual Isaac API call
        return {"verified": True, "adjustments": []}
    
    def _reconcile_results(
        self,
        frame_id: str,
        grok_result: dict,
        isaac_result: Optional[dict]
    ) -> list[Discrepancy]:
        """Reconcile results from both models."""
        discrepancies = []
        
        for disc in grok_result.get('discrepancies', []):
            discrepancies.append(Discrepancy(
                id=str(uuid4()),
                frame_id=frame_id,
                entity_id=disc.get('entity_id', 'unknown'),
                discrepancy_type=DiscrepancyType(disc.get('type', 'character')),
                severity=SeverityLevel(disc.get('severity', 'medium')),
                description=disc.get('description', ''),
                expected_value=disc.get('expected'),
                actual_value=disc.get('actual'),
                source='reference',
                confidence=disc.get('confidence', 0.8)
            ))
        
        return discrepancies

