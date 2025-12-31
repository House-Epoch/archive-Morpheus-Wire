"""
CineProAgent - Staging Processor
Transforms prose input into structured scene graph using Claude Haiku 4.5.
Handles large inputs by chunking scenes sequentially.
"""

import json
import re
import time
from typing import Optional
import anthropic

from .config import settings
from .cost_tracker import CostTracker
from .prompts.staging import STAGING_SYSTEM_PROMPT


class StagingProcessor:
    """
    Transforms prose input into structured scene graph.
    Uses Claude Haiku 4.5 for fast, cheap processing.
    Adaptively chunks inputs based on token estimates to stay within limits.
    """

    # Token budget: leave room for system prompt (~800 tokens) and output (~3x input)
    # Haiku max output is 8192, so we target ~2000 input tokens per chunk
    MAX_INPUT_TOKENS_PER_CHUNK = 2000
    CHARS_PER_TOKEN = 4  # Conservative estimate for English text
    SYSTEM_PROMPT_TOKENS = 800  # Approximate system prompt size

    def __init__(self):
        self.client = anthropic.AsyncAnthropic(
            api_key=settings.ANTHROPIC_API_KEY
        )
        self.model_id = settings.STAGING_MODEL_ID
        self.input_cost_per_m = settings.STAGING_INPUT_COST_PER_M
        self.output_cost_per_m = settings.STAGING_OUTPUT_COST_PER_M

    def _estimate_tokens(self, text: str) -> int:
        """Estimate token count for text."""
        return len(text) // self.CHARS_PER_TOKEN

    def _split_into_scenes(self, content: str) -> list[tuple[int, str]]:
        """Split content into individual scenes with their numbers."""
        # Pattern to match "Scene N:" or "Scene N\n"
        scene_pattern = r'(?:^|\n)(?:Scene\s+(\d+)[:\s])'

        # Find all scene markers
        matches = list(re.finditer(scene_pattern, content, re.IGNORECASE))

        if not matches:
            # No scene markers found, treat as single scene
            return [(1, content)]

        scenes = []
        for i, match in enumerate(matches):
            scene_num = int(match.group(1))
            start = match.start()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
            scene_text = content[start:end].strip()
            scenes.append((scene_num, scene_text))

        return scenes

    def _create_adaptive_batches(self, scenes: list[tuple[int, str]]) -> list[list[tuple[int, str]]]:
        """Create batches of scenes that fit within token limits."""
        batches = []
        current_batch = []
        current_tokens = 0

        for scene_num, scene_text in scenes:
            scene_tokens = self._estimate_tokens(scene_text)

            # If single scene exceeds limit, it gets its own batch
            if scene_tokens >= self.MAX_INPUT_TOKENS_PER_CHUNK:
                # Flush current batch first
                if current_batch:
                    batches.append(current_batch)
                    current_batch = []
                    current_tokens = 0
                # Add oversized scene as its own batch
                batches.append([(scene_num, scene_text)])
                continue

            # Check if adding this scene would exceed limit
            if current_tokens + scene_tokens > self.MAX_INPUT_TOKENS_PER_CHUNK:
                # Flush current batch
                if current_batch:
                    batches.append(current_batch)
                current_batch = [(scene_num, scene_text)]
                current_tokens = scene_tokens
            else:
                # Add to current batch
                current_batch.append((scene_num, scene_text))
                current_tokens += scene_tokens

        # Don't forget the last batch
        if current_batch:
            batches.append(current_batch)

        return batches

    async def process(
        self,
        content: str,
        session_id: str,
        cost_tracker: CostTracker
    ) -> dict:
        """
        Process prose content into scene graph.

        Adaptively batches scenes based on estimated token counts
        to maximize throughput while staying within model limits.
        """
        # Check if total content fits in one request
        total_tokens = self._estimate_tokens(content)

        if total_tokens <= self.MAX_INPUT_TOKENS_PER_CHUNK:
            # Small enough to process in one go
            return await self._process_chunk(content, session_id, cost_tracker)

        # Split into scenes and create adaptive batches
        scenes = self._split_into_scenes(content)

        if len(scenes) == 1:
            # Single scene but too large - process anyway and hope for the best
            return await self._process_chunk(content, session_id, cost_tracker)

        batches = self._create_adaptive_batches(scenes)

        # Process each batch
        all_scenes = []
        for batch in batches:
            batch_content = "\n\n".join(text for _, text in batch)

            result = await self._process_chunk(
                batch_content,
                session_id,
                cost_tracker
            )

            # Collect scenes
            for scene in result.get("scenes", []):
                all_scenes.append(scene)

        return {"scenes": all_scenes}

    async def _process_chunk(
        self,
        content: str,
        session_id: str,
        cost_tracker: CostTracker,
        scene_offset: int = 0
    ) -> dict:
        """Process a single chunk of content."""
        start_time = time.time()

        response = await self.client.messages.create(
            model=self.model_id,
            max_tokens=8192,
            system=STAGING_SYSTEM_PROMPT,
            messages=[
                {"role": "user", "content": content}
            ]
        )

        latency_ms = int((time.time() - start_time) * 1000)

        # Log costs
        await cost_tracker.log_call(
            session_id=session_id,
            call_type="staging",
            model_provider="anthropic",
            model_id=self.model_id,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            input_cost_per_m=self.input_cost_per_m,
            output_cost_per_m=self.output_cost_per_m,
            latency_ms=latency_ms
        )

        # Parse response
        result = self._parse_response(response.content[0].text)

        return result
    
    def _parse_response(self, text: str) -> dict:
        """Extract JSON from response with multiple fallback strategies."""
        # Try to find JSON in code block
        json_match = re.search(r'```json?\s*([\s\S]*?)\s*```', text)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except json.JSONDecodeError:
                pass
        
        # Try to parse entire response as JSON
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
        
        # Find JSON object
        json_match = re.search(r'\{[\s\S]*\}', text)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass
        
        raise ValueError("Could not parse staging response as JSON")
    
    def estimate_cost(self, content: str) -> dict:
        """Estimate staging cost based on input length."""
        # Rough estimate: ~4 chars per token for English
        estimated_input_tokens = len(content) // 4 + len(STAGING_SYSTEM_PROMPT) // 4
        # Output is typically 2-3x input for scene graphs
        estimated_output_tokens = estimated_input_tokens * 2
        
        input_cost = (estimated_input_tokens / 1_000_000) * self.input_cost_per_m
        output_cost = (estimated_output_tokens / 1_000_000) * self.output_cost_per_m
        
        return {
            "estimated_input_tokens": estimated_input_tokens,
            "estimated_output_tokens": estimated_output_tokens,
            "estimated_cost": input_cost + output_cost
        }

