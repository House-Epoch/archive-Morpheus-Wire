"""Execution service for running edits via Nano Banana Pro."""
import asyncio
from typing import Optional, Callable
from datetime import datetime
from pathlib import Path
from ..clients.nano_banana_client import NanoBananaClient
from ..models.prompts import EditPrompt, EditResult, EditQueueItem


class ExecutionService:
    """Service for executing image edits and managing the edit queue."""
    
    MAX_RETRIES = 3
    RETRY_DELAY_SECONDS = 2
    
    def __init__(self, output_dir: str = "outputs"):
        self.nano_client = NanoBananaClient()
        self.output_dir = output_dir
        self.queue: list[EditQueueItem] = []
        self._processing = False
        
        # Ensure output directory exists
        Path(output_dir).mkdir(parents=True, exist_ok=True)
    
    async def execute_edit(
        self,
        prompt: EditPrompt,
        original_path: str,
        progress_callback: Optional[Callable] = None
    ) -> EditResult:
        """Execute a single edit prompt."""
        result = EditResult(
            prompt_id=prompt.id or "",
            frame_id=prompt.frame_id,
            original_file_path=original_path,
            status="pending"
        )
        
        try:
            # Convert instructions to dict format
            instructions = [
                {
                    "category": inst.category,
                    "entity_id": inst.entity_id,
                    "attribute": inst.attribute,
                    "current_value": inst.current_value,
                    "target_value": inst.target_value,
                    "arrow_notation": inst.arrow_notation,
                    "priority": inst.priority
                }
                for inst in prompt.instructions
            ]
            
            # Execute edit
            edit_result = await self.nano_client.execute_edit(
                original_path,
                instructions,
                self.output_dir
            )
            
            if edit_result["status"] == "success":
                result.status = "success"
                result.edited_file_path = edit_result["output_path"]
                result.execution_time_ms = edit_result.get("execution_time_ms")
                result.completed_at = datetime.utcnow()
            else:
                result.status = "failed"
                result.error_message = edit_result.get("error", "Unknown error")
                
        except Exception as e:
            result.status = "failed"
            result.error_message = str(e)
        
        return result
    
    async def execute_with_retry(
        self,
        prompt: EditPrompt,
        original_path: str,
        progress_callback: Optional[Callable] = None
    ) -> EditResult:
        """Execute edit with automatic retry on failure."""
        result = None
        
        for attempt in range(self.MAX_RETRIES):
            result = await self.execute_edit(prompt, original_path, progress_callback)
            
            if result.status == "success":
                return result
            
            result.retry_count = attempt + 1
            
            if attempt < self.MAX_RETRIES - 1:
                await asyncio.sleep(self.RETRY_DELAY_SECONDS * (attempt + 1))
        
        result.status = "needs_retry"
        return result
    
    async def verify_edit(self, result: EditResult, expected_changes: list[dict]) -> EditResult:
        """Verify that edit was applied correctly."""
        if not result.edited_file_path or result.status != "success":
            result.verification_status = "failed"
            result.verification_notes = "No edited file to verify"
            return result
        
        verification = await self.nano_client.verify_edit(
            result.original_file_path,
            result.edited_file_path,
            expected_changes
        )
        
        if verification.get("verification_passed", False):
            result.verification_status = "passed"
        else:
            result.verification_status = "failed"
            failed = verification.get("failed_changes", [])
            result.verification_notes = f"Failed changes: {failed}"
        
        return result
    
    def add_to_queue(self, prompt: EditPrompt) -> EditQueueItem:
        """Add edit prompt to execution queue."""
        # Calculate priority from highest priority instruction
        priority = min((inst.priority for inst in prompt.instructions), default=4)
        
        item = EditQueueItem(
            prompt_id=prompt.id or "",
            frame_id=prompt.frame_id,
            priority=priority,
            status="queued"
        )
        
        self.queue.append(item)
        # Sort by priority
        self.queue.sort(key=lambda x: x.priority)
        
        return item
    
    async def process_queue(
        self,
        prompts: dict[str, EditPrompt],
        frames: dict[str, str],  # frame_id -> file_path
        progress_callback: Optional[Callable] = None
    ) -> list[EditResult]:
        """Process all items in the queue."""
        if self._processing:
            raise RuntimeError("Queue is already being processed")
        
        self._processing = True
        results = []
        
        try:
            while self.queue:
                item = self.queue.pop(0)
                item.status = "processing"
                
                prompt = prompts.get(item.prompt_id)
                frame_path = frames.get(item.frame_id)
                
                if not prompt or not frame_path:
                    item.status = "failed"
                    continue
                
                result = await self.execute_with_retry(prompt, frame_path, progress_callback)
                results.append(result)
                
                item.status = "completed" if result.status == "success" else "failed"
                
                if progress_callback:
                    await progress_callback(item, result)
        finally:
            self._processing = False
        
        return results
    
    def get_queue_status(self) -> dict:
        """Get current queue status."""
        return {
            "total": len(self.queue),
            "processing": self._processing,
            "items": [
                {"prompt_id": item.prompt_id, "priority": item.priority, "status": item.status}
                for item in self.queue
            ]
        }

