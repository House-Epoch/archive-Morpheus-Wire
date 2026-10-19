"""
Lucid Lines AI - JSON Wrapper
Ensures all LLM outputs are valid JSON with retry logic.
"""

import json
import re
import logging
from typing import Any, Dict, Optional, Callable, Awaitable

logger = logging.getLogger(__name__)


class JSONWrapper:
    """
    Wraps LLM calls to ensure valid JSON output.
    Implements extraction, validation, and retry logic.
    """
    
    MAX_RETRIES = 3
    
    @staticmethod
    def extract_json(text: str) -> Optional[str]:
        """
        Extract JSON from LLM response text.
        Handles markdown code blocks and raw JSON.
        """
        # Try to find JSON in code blocks first
        code_block_patterns = [
            r'```json\s*([\s\S]*?)\s*```',
            r'```\s*([\s\S]*?)\s*```',
        ]
        
        for pattern in code_block_patterns:
            match = re.search(pattern, text)
            if match:
                return match.group(1).strip()
        
        # Try to find raw JSON (object or array)
        json_patterns = [
            r'(\{[\s\S]*\})',  # Object
            r'(\[[\s\S]*\])',  # Array
        ]
        
        for pattern in json_patterns:
            match = re.search(pattern, text)
            if match:
                return match.group(1).strip()
        
        return None
    
    @staticmethod
    def validate_json(json_str: str) -> tuple[bool, Optional[Any], Optional[str]]:
        """
        Validate JSON string.
        Returns (is_valid, parsed_data, error_message).
        """
        try:
            data = json.loads(json_str)
            return True, data, None
        except json.JSONDecodeError as e:
            return False, None, str(e)
    
    @staticmethod
    def fix_common_issues(json_str: str) -> str:
        """Attempt to fix common JSON issues from LLM output."""
        fixed = json_str
        
        # Remove trailing commas before closing brackets
        fixed = re.sub(r',\s*([}\]])', r'\1', fixed)
        
        # Fix unquoted keys (simple cases)
        fixed = re.sub(r'(\{|\,)\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*:', r'\1"\2":', fixed)
        
        # Fix single quotes to double quotes
        # This is tricky - only do it for obvious cases
        if "'" in fixed and '"' not in fixed:
            fixed = fixed.replace("'", '"')
        
        return fixed
    
    @classmethod
    async def wrap_llm_call(
        cls,
        llm_func: Callable[..., Awaitable[str]],
        *args,
        schema: Optional[Dict] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Wrap an LLM call to ensure valid JSON output.
        
        Args:
            llm_func: Async function that returns LLM response
            schema: Optional JSON schema for validation
            *args, **kwargs: Arguments to pass to llm_func
        
        Returns:
            Parsed JSON as dictionary
        
        Raises:
            ValueError: If JSON cannot be extracted after retries
        """
        last_error = None
        
        for attempt in range(cls.MAX_RETRIES):
            try:
                # Call the LLM
                response = await llm_func(*args, **kwargs)
                
                # Extract JSON
                json_str = cls.extract_json(response)
                if not json_str:
                    raise ValueError("No JSON found in response")
                
                # Validate
                is_valid, data, error = cls.validate_json(json_str)
                
                if not is_valid:
                    # Try to fix common issues
                    fixed_str = cls.fix_common_issues(json_str)
                    is_valid, data, error = cls.validate_json(fixed_str)
                
                if is_valid:
                    return data
                
                last_error = error
                logger.warning(f"JSON validation failed (attempt {attempt + 1}): {error}")
                
            except Exception as e:
                last_error = str(e)
                logger.warning(f"LLM call failed (attempt {attempt + 1}): {e}")
        
        raise ValueError(f"Failed to get valid JSON after {cls.MAX_RETRIES} attempts: {last_error}")
    
    @staticmethod
    def to_json_string(data: Any, pretty: bool = True) -> str:
        """Convert data to JSON string."""
        if pretty:
            return json.dumps(data, indent=2, ensure_ascii=False)
        return json.dumps(data, ensure_ascii=False)

