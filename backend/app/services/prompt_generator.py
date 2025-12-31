"""
Prompt Generator

Generates structured JSON prompts for Nano Banana Pro image editing.
Uses arrow notation for clear edit instructions.
"""

from typing import Optional
from uuid import uuid4
from datetime import datetime

from ..models.analysis import FrameAnalysis, Discrepancy, DiscrepancyType, SeverityLevel
from ..models.prompts import EditPrompt, EditInstruction


class PromptGenerator:
    """
    Generates edit prompts from frame analysis results.
    
    Uses arrow notation: "current_value → target_value"
    Priority order: character (1) > position (2) > environment (3) > props (4)
    """
    
    # Priority mapping for discrepancy types
    PRIORITY_MAP = {
        DiscrepancyType.CHARACTER: 1,
        DiscrepancyType.POSITION: 2,
        DiscrepancyType.ENVIRONMENT: 3,
        DiscrepancyType.PROPS: 4,
    }
    
    # Category names for prompt generation
    CATEGORY_MAP = {
        DiscrepancyType.CHARACTER: 'character',
        DiscrepancyType.POSITION: 'position',
        DiscrepancyType.ENVIRONMENT: 'environment',
        DiscrepancyType.PROPS: 'props',
    }
    
    def generate_prompt(self, analysis: FrameAnalysis) -> Optional[EditPrompt]:
        """
        Generate an edit prompt from frame analysis.
        
        Args:
            analysis: FrameAnalysis with detected discrepancies
        
        Returns:
            EditPrompt if there are discrepancies to fix, None otherwise
        """
        if not analysis.discrepancies:
            return None
        
        # Sort discrepancies by priority (severity and type)
        sorted_discs = self._sort_discrepancies(analysis.discrepancies)
        
        # Generate instructions
        instructions = []
        for disc in sorted_discs:
            instruction = self._create_instruction(disc)
            if instruction:
                instructions.append(instruction)
        
        if not instructions:
            return None
        
        # Build full prompt text
        full_prompt = self._build_prompt_text(instructions)
        
        # Build JSON payload for API
        json_payload = self._build_json_payload(analysis.frame_id, instructions)
        
        return EditPrompt(
            id=str(uuid4()),
            frame_id=analysis.frame_id,
            analysis_id=analysis.id,
            instructions=instructions,
            full_prompt=full_prompt,
            json_payload=json_payload,
            status='pending',
            created_at=datetime.utcnow()
        )
    
    def generate_batch(self, analyses: list[FrameAnalysis]) -> list[EditPrompt]:
        """Generate prompts for multiple analyses."""
        prompts = []
        for analysis in analyses:
            prompt = self.generate_prompt(analysis)
            if prompt:
                prompts.append(prompt)
        return prompts
    
    def _sort_discrepancies(self, discrepancies: list[Discrepancy]) -> list[Discrepancy]:
        """Sort discrepancies by priority (type and severity)."""
        severity_order = {
            SeverityLevel.CRITICAL: 0,
            SeverityLevel.HIGH: 1,
            SeverityLevel.MEDIUM: 2,
            SeverityLevel.LOW: 3,
        }
        
        return sorted(
            discrepancies,
            key=lambda d: (
                self.PRIORITY_MAP.get(d.discrepancy_type, 4),
                severity_order.get(d.severity, 3)
            )
        )
    
    def _create_instruction(self, disc: Discrepancy) -> Optional[EditInstruction]:
        """Create an edit instruction from a discrepancy."""
        if not disc.expected_value or not disc.actual_value:
            return None
        
        # Build arrow notation
        arrow_notation = f"{disc.actual_value} → {disc.expected_value}"
        
        # Extract attribute from description
        attribute = disc.description.split(':')[0] if ':' in disc.description else 'attribute'
        
        return EditInstruction(
            category=self.CATEGORY_MAP.get(disc.discrepancy_type, 'character'),
            entity_id=disc.entity_id,
            attribute=attribute,
            current_value=disc.actual_value,
            target_value=disc.expected_value,
            arrow_notation=arrow_notation,
            priority=self.PRIORITY_MAP.get(disc.discrepancy_type, 4)
        )
    
    def _build_prompt_text(self, instructions: list[EditInstruction]) -> str:
        """Build human-readable prompt text."""
        lines = ["Edit the following elements in this image:"]
        
        for inst in instructions:
            lines.append(
                f"- [{inst.entity_id}] {inst.attribute}: {inst.arrow_notation}"
            )
        
        lines.append("\nMaintain all other visual elements unchanged.")
        return "\n".join(lines)
    
    def _build_json_payload(
        self,
        frame_id: str,
        instructions: list[EditInstruction]
    ) -> dict:
        """Build structured JSON payload for Nano Banana Pro API."""
        return {
            "frame_id": frame_id,
            "edit_mode": "single_pass",
            "instructions": [
                {
                    "category": inst.category,
                    "entity": inst.entity_id,
                    "attribute": inst.attribute,
                    "from": inst.current_value,
                    "to": inst.target_value,
                    "priority": inst.priority
                }
                for inst in instructions
            ],
            "preserve_unmentioned": True,
            "quality": "high"
        }

