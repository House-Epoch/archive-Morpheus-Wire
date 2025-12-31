"""
Edit Executor

Executes image edits using Nano Banana Pro API.
Implements single-pass editing with priority-ordered instructions.
"""

import asyncio
from typing import Optional
from pathlib import Path
from uuid import uuid4
from datetime import datetime
import time

from ..models.prompts import EditPrompt, EditResult
from ..models.entities import Frame
from ..clients.nano_banana_client import NanoBananaClient
from ..core.config import settings


class EditExecutor:
    """
    Executes image edits using Nano Banana Pro.
    
    Features:
    - Single-pass editing with multiple instructions
    - Priority-based instruction ordering
    - Retry logic for failed edits
    - Progress tracking
    """
    
    MAX_RETRIES = 3
    RETRY_DELAY = 2.0  # seconds
    
    def __init__(
        self,
        nano_client: Optional[NanoBananaClient] = None,
        output_dir: Optional[Path] = None
    ):
        self.nano_client = nano_client or NanoBananaClient()
        self.output_dir = output_dir or Path(settings.UPLOAD_DIR) / 'edited'
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    async def execute_edit(
        self,
        prompt: EditPrompt,
        frame: Frame
    ) -> EditResult:
        """
        Execute a single edit prompt.
        
        Args:
            prompt: EditPrompt with instructions
            frame: Frame to edit
        
        Returns:
            EditResult with status and output path
        """
        result_id = str(uuid4())
        start_time = time.time()
        
        try:
            # Prepare output path
            output_path = self._get_output_path(frame)
            
            # Execute edit via Nano Banana Pro
            edited_image = await self.nano_client.edit_image(
                image_path=Path(frame.file_path),
                prompt=prompt.full_prompt,
                json_payload=prompt.json_payload
            )
            
            # Save edited image
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, 'wb') as f:
                f.write(edited_image)
            
            execution_time = int((time.time() - start_time) * 1000)
            
            return EditResult(
                id=result_id,
                prompt_id=prompt.id,
                frame_id=frame.id,
                original_file_path=frame.file_path,
                edited_file_path=str(output_path),
                execution_time_ms=execution_time,
                status='success',
                created_at=datetime.utcnow(),
                completed_at=datetime.utcnow()
            )
            
        except Exception as e:
            execution_time = int((time.time() - start_time) * 1000)
            
            return EditResult(
                id=result_id,
                prompt_id=prompt.id,
                frame_id=frame.id,
                original_file_path=frame.file_path,
                execution_time_ms=execution_time,
                status='failed',
                error_message=str(e),
                created_at=datetime.utcnow()
            )
    
    async def execute_with_retry(
        self,
        prompt: EditPrompt,
        frame: Frame
    ) -> EditResult:
        """Execute edit with retry logic."""
        last_result = None
        
        for attempt in range(self.MAX_RETRIES):
            result = await self.execute_edit(prompt, frame)
            
            if result.status == 'success':
                return result
            
            last_result = result
            last_result.retry_count = attempt + 1
            
            if attempt < self.MAX_RETRIES - 1:
                await asyncio.sleep(self.RETRY_DELAY * (attempt + 1))
        
        if last_result:
            last_result.status = 'needs_retry'
        return last_result
    
    async def execute_batch(
        self,
        prompts: list[EditPrompt],
        frames: dict[str, Frame],
        progress_callback: Optional[callable] = None,
        concurrent_limit: int = 3
    ) -> list[EditResult]:
        """
        Execute multiple edits with concurrency control.
        
        Args:
            prompts: List of EditPrompts to execute
            frames: Dict mapping frame_id to Frame
            progress_callback: Optional callback for progress updates
            concurrent_limit: Max concurrent edits
        
        Returns:
            List of EditResults
        """
        results = []
        semaphore = asyncio.Semaphore(concurrent_limit)
        
        async def execute_one(prompt: EditPrompt, index: int) -> EditResult:
            async with semaphore:
                frame = frames.get(prompt.frame_id)
                if not frame:
                    return EditResult(
                        id=str(uuid4()),
                        prompt_id=prompt.id,
                        frame_id=prompt.frame_id,
                        original_file_path='',
                        status='failed',
                        error_message='Frame not found'
                    )
                
                result = await self.execute_with_retry(prompt, frame)
                
                if progress_callback:
                    await progress_callback(index + 1, len(prompts), prompt.frame_id)
                
                return result
        
        tasks = [
            execute_one(prompt, i) 
            for i, prompt in enumerate(prompts)
        ]
        
        results = await asyncio.gather(*tasks)
        return list(results)
    
    def _get_output_path(self, frame: Frame) -> Path:
        """Generate output path for edited frame."""
        original = Path(frame.file_path)
        return self.output_dir / frame.production_id / f"{frame.id}_edited{original.suffix}"

