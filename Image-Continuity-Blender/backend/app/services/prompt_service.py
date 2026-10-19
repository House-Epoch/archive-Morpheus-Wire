"""Prompt generation service for Nano Banana Pro edit prompts."""
from typing import Optional
from datetime import datetime
from ..models.analysis import Discrepancy, DiscrepancyType, SeverityLevel, FrameAnalysis
from ..models.prompts import EditInstruction, EditPrompt
from .reference_service import ReferenceService


class PromptService:
    """Service for generating structured JSON edit prompts."""
    
    # Priority mapping based on edit hierarchy
    PRIORITY_MAP = {
        DiscrepancyType.CHARACTER: 1,  # Highest
        DiscrepancyType.POSITION: 2,
        DiscrepancyType.ENVIRONMENT: 3,
        DiscrepancyType.PROPS: 4  # Lowest
    }
    
    def __init__(self, reference_service: ReferenceService):
        self.reference_service = reference_service
    
    def generate_edit_prompt(self, analysis: FrameAnalysis) -> EditPrompt:
        """Generate structured edit prompt from frame analysis."""
        instructions = []
        
        for discrepancy in analysis.discrepancies:
            # Skip low-confidence discrepancies
            if discrepancy.confidence < 0.5:
                continue
            
            # Get reference for target value
            reference = self.reference_service.get_reference(discrepancy.entity_id)
            target_value = self._get_target_value(discrepancy, reference)
            
            if not target_value:
                continue
            
            # Create arrow notation
            current = discrepancy.actual_value or "current"
            arrow_notation = f"{current} → {target_value}"
            
            instruction = EditInstruction(
                category=discrepancy.discrepancy_type.value,
                entity_id=discrepancy.entity_id,
                attribute=self._extract_attribute(discrepancy.description),
                current_value=current,
                target_value=target_value,
                arrow_notation=arrow_notation,
                priority=self.PRIORITY_MAP.get(discrepancy.discrepancy_type, 4)
            )
            instructions.append(instruction)
        
        # Sort by priority
        instructions.sort(key=lambda x: x.priority)
        
        # Generate full prompt text
        full_prompt = self._build_prompt_text(instructions)
        
        # Generate JSON payload
        json_payload = self._build_json_payload(instructions)
        
        return EditPrompt(
            frame_id=analysis.frame_id,
            analysis_id=analysis.id or "",
            instructions=instructions,
            full_prompt=full_prompt,
            json_payload=json_payload,
            status="pending"
        )
    
    def _get_target_value(self, discrepancy: Discrepancy, reference) -> Optional[str]:
        """Get target value from reference or discrepancy."""
        if discrepancy.expected_value:
            return discrepancy.expected_value
        
        if reference and hasattr(reference, 'attributes'):
            attrs = reference.attributes
            # Try to find matching attribute
            attr_name = self._extract_attribute(discrepancy.description).lower().replace(" ", "_")
            if hasattr(attrs, attr_name):
                return str(getattr(attrs, attr_name))
        
        return None
    
    def _extract_attribute(self, description: str) -> str:
        """Extract attribute name from discrepancy description."""
        if ":" in description:
            return description.split(":")[0].strip()
        return description[:30]
    
    def _build_prompt_text(self, instructions: list[EditInstruction]) -> str:
        """Build human-readable prompt text."""
        lines = ["Apply the following edits to this image:\n"]
        
        current_category = None
        for inst in instructions:
            if inst.category != current_category:
                current_category = inst.category
                lines.append(f"\n## {current_category.upper()} EDITS:")
            
            lines.append(f"  - [{inst.entity_id}] {inst.attribute}: {inst.arrow_notation}")
        
        lines.append("\n\nPreserve all unchanged elements. Apply in single pass.")
        return "\n".join(lines)
    
    def _build_json_payload(self, instructions: list[EditInstruction]) -> dict:
        """Build structured JSON payload for API."""
        return {
            "edits": [
                {
                    "category": inst.category,
                    "entity": inst.entity_id,
                    "attribute": inst.attribute,
                    "change": inst.arrow_notation,
                    "priority": inst.priority
                }
                for inst in instructions
            ],
            "settings": {
                "preserve_face": True,
                "single_pass": True,
                "hierarchy_order": ["character", "position", "environment", "props"]
            }
        }
    
    def batch_generate_prompts(self, analyses: list[FrameAnalysis]) -> list[EditPrompt]:
        """Generate edit prompts for multiple frame analyses."""
        prompts = []
        for analysis in analyses:
            if analysis.discrepancies:
                prompt = self.generate_edit_prompt(analysis)
                if prompt.instructions:
                    prompts.append(prompt)
        return prompts

