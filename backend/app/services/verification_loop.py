"""
Verification Loop

Verifies edited images against original discrepancies.
Uses Isaac 0.1 for verification analysis.
"""

from typing import Optional
from pathlib import Path
from uuid import uuid4
from datetime import datetime

from ..models.prompts import EditPrompt, EditResult
from ..models.analysis import Discrepancy, FrameAnalysis
from ..models.entities import ReferenceSheet
from ..clients.isaac_client import IsaacClient


class VerificationLoop:
    """
    Verifies that edits successfully resolved discrepancies.
    
    Verification process:
    1. Re-analyze edited image with Isaac
    2. Compare against original discrepancies
    3. Mark as passed/failed based on resolution
    """
    
    VERIFICATION_PROMPT = """Verify that the following edits were successfully applied to this image:

{instructions}

For each edit, confirm:
1. Was the change applied correctly?
2. Are there any remaining discrepancies?
3. Were any unintended changes introduced?

Return a JSON object:
{{
    "verified": true/false,
    "results": [
        {{
            "entity_id": "char_alice",
            "attribute": "hair_color",
            "expected": "blonde",
            "found": "blonde",
            "passed": true
        }}
    ],
    "unintended_changes": [],
    "notes": "Any observations"
}}"""

    def __init__(self, isaac_client: Optional[IsaacClient] = None):
        self.isaac_client = isaac_client or IsaacClient()
    
    async def verify_edit(
        self,
        result: EditResult,
        prompt: EditPrompt,
        references: list[ReferenceSheet]
    ) -> EditResult:
        """
        Verify a single edit result.
        
        Args:
            result: EditResult to verify
            prompt: Original EditPrompt
            references: Reference sheets for comparison
        
        Returns:
            Updated EditResult with verification status
        """
        if result.status != 'success' or not result.edited_file_path:
            result.verification_status = 'failed'
            result.verification_notes = 'Edit was not successful'
            return result
        
        try:
            # Build verification prompt
            instructions = "\n".join(
                f"- [{inst.entity_id}] {inst.attribute}: {inst.arrow_notation}"
                for inst in prompt.instructions
            )
            verification_prompt = self.VERIFICATION_PROMPT.format(
                instructions=instructions
            )
            
            # Analyze edited image
            verification_result = await self.isaac_client.analyze_image(
                image_path=Path(result.edited_file_path),
                prompt=verification_prompt
            )
            
            # Parse verification result
            passed, notes = self._parse_verification(verification_result)
            
            result.verification_status = 'passed' if passed else 'failed'
            result.verification_notes = notes
            result.completed_at = datetime.utcnow()
            
        except Exception as e:
            result.verification_status = 'failed'
            result.verification_notes = f'Verification error: {str(e)}'
        
        return result
    
    async def verify_batch(
        self,
        results: list[EditResult],
        prompts: dict[str, EditPrompt],
        references: list[ReferenceSheet],
        progress_callback: Optional[callable] = None
    ) -> list[EditResult]:
        """Verify multiple edit results."""
        verified_results = []
        
        for i, result in enumerate(results):
            prompt = prompts.get(result.prompt_id)
            if prompt:
                verified = await self.verify_edit(result, prompt, references)
                verified_results.append(verified)
            else:
                result.verification_status = 'failed'
                result.verification_notes = 'Prompt not found'
                verified_results.append(result)
            
            if progress_callback:
                await progress_callback(i + 1, len(results), result.frame_id)
        
        return verified_results
    
    def _parse_verification(self, response: str) -> tuple[bool, str]:
        """Parse verification response from Isaac."""
        import json
        
        try:
            # Try to parse JSON response
            data = json.loads(response)
            passed = data.get('verified', False)
            
            # Build notes from results
            notes_parts = []
            for r in data.get('results', []):
                status = '✓' if r.get('passed') else '✗'
                notes_parts.append(
                    f"{status} [{r.get('entity_id')}] {r.get('attribute')}"
                )
            
            if data.get('unintended_changes'):
                notes_parts.append(
                    f"Unintended: {', '.join(data['unintended_changes'])}"
                )
            
            if data.get('notes'):
                notes_parts.append(data['notes'])
            
            return passed, '; '.join(notes_parts)
            
        except json.JSONDecodeError:
            # Fallback: check for keywords
            response_lower = response.lower()
            passed = 'verified' in response_lower or 'passed' in response_lower
            return passed, response[:200]
    
    def calculate_success_rate(self, results: list[EditResult]) -> dict:
        """Calculate verification success statistics."""
        total = len(results)
        passed = sum(1 for r in results if r.verification_status == 'passed')
        failed = sum(1 for r in results if r.verification_status == 'failed')
        pending = sum(1 for r in results if r.verification_status == 'pending')
        
        return {
            'total': total,
            'passed': passed,
            'failed': failed,
            'pending': pending,
            'success_rate': passed / total if total > 0 else 0
        }

