"""Grok 4.1 Fast client for script parsing and context analysis."""
import httpx
import json
from typing import Optional
from ..core.config import get_settings


class GrokClient:
    """Client wrapper for xAI Grok 4.1 Fast API."""
    
    BASE_URL = "https://api.x.ai/v1"
    MODEL = "grok-3-fast"  # Using available fast model
    
    def __init__(self):
        self.settings = get_settings()
        self.headers = {
            "Authorization": f"Bearer {self.settings.xai_api_key}",
            "Content-Type": "application/json"
        }
    
    async def parse_script(self, script_content: str) -> dict:
        """Parse script and extract entities, scenes, and relationships."""
        prompt = f"""Analyze this script and extract structured data.

Script:
{script_content}

Extract and return JSON with:
1. "scenes": Array of scenes with scene_number, title, location_id, description, characters[], props[]
2. "characters": Array of unique character IDs found (e.g., CHAR_MEI)
3. "locations": Array of unique location IDs found (e.g., LOC_LU_XIAN_BROTHEL_DIR_E)
4. "props": Array of unique prop IDs found (e.g., PROP_GO_BOARD)

Return ONLY valid JSON, no markdown."""

        return await self._chat_completion(prompt)
    
    async def analyze_frame_context(
        self, 
        scene_description: str,
        expected_entities: list[str],
        frame_description: str
    ) -> dict:
        """Analyze frame context against script expectations."""
        prompt = f"""Compare this frame against the script scene.

Scene Description:
{scene_description}

Expected Entities: {', '.join(expected_entities)}

Frame Visual Description:
{frame_description}

Identify any discrepancies between what the script expects and what appears in the frame.
Return JSON with:
- "matches": entities that appear correctly
- "missing": entities expected but not visible
- "unexpected": entities visible but not expected
- "discrepancies": array of {{entity_id, issue, severity, description}}

Return ONLY valid JSON."""

        return await self._chat_completion(prompt)
    
    async def _chat_completion(self, prompt: str, system: Optional[str] = None) -> dict:
        """Make a chat completion request to Grok."""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        
        payload = {
            "model": self.MODEL,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": 4096
        }
        
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{self.BASE_URL}/chat/completions",
                headers=self.headers,
                json=payload
            )
            response.raise_for_status()
            data = response.json()
            
            content = data["choices"][0]["message"]["content"]
            # Try to parse as JSON
            try:
                # Remove markdown code blocks if present
                if content.startswith("```"):
                    content = content.split("```")[1]
                    if content.startswith("json"):
                        content = content[4:]
                return json.loads(content.strip())
            except json.JSONDecodeError:
                return {"raw_response": content}

