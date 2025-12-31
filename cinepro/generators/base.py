"""
CineProAgent - Base Generator
Abstract base class for all prompt generators.
"""

import json
import re
import time
from abc import ABC, abstractmethod
from typing import Optional
import aiohttp

from ..config import settings
from ..cost_tracker import CostTracker


class BaseGenerator(ABC):
    """Base class for all generators using Grok 4.1 Fast."""
    
    def __init__(self):
        self.model_id = settings.GENERATOR_MODEL_ID
        self.base_url = settings.GENERATOR_BASE_URL
        self.input_cost_per_m = settings.GENERATOR_INPUT_COST_PER_M
        self.output_cost_per_m = settings.GENERATOR_OUTPUT_COST_PER_M
        self.max_tokens = settings.GENERATOR_MAX_TOKENS
        self.temperature = settings.GENERATOR_TEMPERATURE
        self.top_p = settings.GENERATOR_TOP_P
    
    @property
    @abstractmethod
    def generator_type(self) -> str:
        """Return generator type: 'image', 'video', 'dialogue', 'sound'"""
        pass
    
    @property
    @abstractmethod
    def system_prompt(self) -> str:
        """Return the system prompt for this generator."""
        pass
    
    async def generate(
        self,
        scene_graph: dict,
        session_id: str,
        cost_tracker: CostTracker
    ) -> dict:
        """Generate prompts from scene graph."""
        start_time = time.time()
        
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.XAI_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": self.model_id,
                    "max_tokens": self.max_tokens,
                    "temperature": self.temperature,
                    "top_p": self.top_p,
                    "messages": [
                        {"role": "system", "content": self.system_prompt},
                        {"role": "user", "content": json.dumps(scene_graph, indent=2)}
                    ]
                }
            ) as response:
                result = await response.json()
        
        latency_ms = int((time.time() - start_time) * 1000)
        
        # Extract content
        content = result["choices"][0]["message"]["content"]
        usage = result.get("usage", {})
        
        # Log costs
        await cost_tracker.log_call(
            session_id=session_id,
            call_type=self.generator_type,
            model_provider="xai",
            model_id=self.model_id,
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            input_cost_per_m=self.input_cost_per_m,
            output_cost_per_m=self.output_cost_per_m,
            latency_ms=latency_ms
        )
        
        # Parse and format output
        parsed = self._parse_response(content)
        markdown = self._format_markdown(parsed)
        
        return {
            "json": parsed,
            "markdown": markdown
        }
    
    def _parse_response(self, text: str) -> dict:
        """Extract JSON from response with multiple fallback strategies."""
        # Try code block
        json_match = re.search(r'```json?\s*([\s\S]*?)\s*```', text)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except json.JSONDecodeError:
                pass
        
        # Try direct JSON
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
        
        raise ValueError(f"Could not parse {self.generator_type} response as JSON")
    
    @abstractmethod
    def _format_markdown(self, parsed: dict) -> str:
        """Format parsed output as Markdown."""
        pass
    
    def estimate_cost(self, scene_graph: dict) -> dict:
        """Estimate generation cost based on scene graph size."""
        input_str = json.dumps(scene_graph)
        estimated_input_tokens = len(input_str) // 4 + len(self.system_prompt) // 4
        estimated_output_tokens = estimated_input_tokens * 1.5
        
        input_cost = (estimated_input_tokens / 1_000_000) * self.input_cost_per_m
        output_cost = (estimated_output_tokens / 1_000_000) * self.output_cost_per_m
        
        return {
            "estimated_input_tokens": int(estimated_input_tokens),
            "estimated_output_tokens": int(estimated_output_tokens),
            "estimated_cost": input_cost + output_cost
        }

