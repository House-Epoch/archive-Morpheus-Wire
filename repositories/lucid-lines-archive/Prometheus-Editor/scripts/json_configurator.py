#!/usr/bin/env python3
"""JSON Configurator - Robust JSON parsing and repair for Prometheus Director.

Handles malformed JSON from LLM responses with multiple recovery strategies:
- Trailing comma removal
- Incomplete JSON completion
- Quote normalization
- Nested structure repair
- Fallback extraction patterns

Usage:
    from json_configurator import JSONConfigurator
    
    configurator = JSONConfigurator(verbose=True)
    result = configurator.repair_and_parse(malformed_json_string)
"""

import json
import re
from typing import Any, Dict, Optional, Tuple, List
from dataclasses import dataclass


@dataclass
class JSONRepairResult:
    """Result of JSON repair attempt."""
    success: bool
    data: Optional[Dict[str, Any]] = None
    original_error: Optional[str] = None
    repair_strategy: Optional[str] = None
    repairs_applied: List[str] = None
    
    def __post_init__(self):
        if self.repairs_applied is None:
            self.repairs_applied = []


class JSONConfigurator:
    """Robust JSON parser and repair engine for LLM responses.

    This class is the single entry point for **all** LLM JSON parsing in
    Prometheus Director. Any time an LLM returns structured JSON (possibly
    wrapped in markdown fences or with minor formatting issues), the
    response should be passed through :meth:`repair_and_parse` either
    directly or via :func:`parse_llm_json` below.
    """
    
    def __init__(self, verbose: bool = False):
        """Initialize configurator.
        
        Args:
            verbose: Enable detailed logging
        """
        self.verbose = verbose
    
    def repair_and_parse(self, content: str, expected_keys: Optional[List[str]] = None) -> JSONRepairResult:
        """Attempt to repair and parse malformed JSON.
        
        Args:
            content: Potentially malformed JSON string
            expected_keys: Optional list of expected top-level keys
            
        Returns:
            JSONRepairResult with parsed data or error details
        """
        if not content or not isinstance(content, str):
            return JSONRepairResult(success=False, original_error="Empty or non-string input")
        
        # Strategy 1: Direct parse
        result = self._try_direct_parse(content)
        if result.success:
            return result
        
        # Strategy 2: Extract from markdown code blocks
        result = self._extract_from_code_blocks(content)
        if result.success:
            return result
        
        # Strategy 3: Fix common JSON issues
        result = self._fix_common_issues(content)
        if result.success:
            return result
        
        # Strategy 4: Aggressive repair (trailing commas, quotes, etc.)
        result = self._aggressive_repair(content)
        if result.success:
            return result
        
        # Strategy 5: Extract valid JSON substring
        result = self._extract_valid_substring(content)
        if result.success:
            return result
        
        # Strategy 6: Reconstruct from partial JSON
        result = self._reconstruct_partial(content, expected_keys)
        if result.success:
            return result
        
        return JSONRepairResult(
            success=False,
            original_error="All repair strategies failed"
        )
    
    def _try_direct_parse(self, content: str) -> JSONRepairResult:
        """Try direct JSON parsing."""
        try:
            data = json.loads(content.strip())
            return JSONRepairResult(
                success=True,
                data=data,
                repair_strategy="direct_parse"
            )
        except json.JSONDecodeError as e:
            return JSONRepairResult(
                success=False,
                original_error=str(e)
            )
    
    def _extract_from_code_blocks(self, content: str) -> JSONRepairResult:
        """Extract JSON from markdown code blocks."""
        patterns = [
            r'```json\s*([\s\S]*?)\s*```',
            r'```\s*([\s\S]*?)\s*```',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, content)
            if match:
                json_str = match.group(1).strip()
                try:
                    data = json.loads(json_str)
                    return JSONRepairResult(
                        success=True,
                        data=data,
                        repair_strategy="code_block_extraction"
                    )
                except json.JSONDecodeError:
                    continue
        
        return JSONRepairResult(success=False)
    
    def _fix_common_issues(self, content: str) -> JSONRepairResult:
        """Fix common JSON issues."""
        fixed = content.strip()
        repairs = []

        # Remove trailing commas before closing braces/brackets
        fixed = re.sub(r',(\s*[}\]])', r'\1', fixed)
        repairs.append("removed_trailing_commas")

        # Fix single quotes to double quotes (both keys and values)
        # Replace 'key': with "key":
        fixed = re.sub(r"'([^']*)'(\s*:)", r'"\1"\2', fixed)
        repairs.append("normalized_quotes")

        # Replace : 'value' with : "value"
        fixed = re.sub(r":\s*'([^']*)'", r': "\1"', fixed)
        repairs.append("normalized_values")

        try:
            data = json.loads(fixed)
            return JSONRepairResult(
                success=True,
                data=data,
                repair_strategy="common_fixes",
                repairs_applied=repairs
            )
        except json.JSONDecodeError:
            return JSONRepairResult(success=False)
    
    def _fix_unterminated_strings(self, content: str) -> Tuple[str, List[str]]:
        """Fix unterminated strings in JSON.

        Handles strings that don't have closing quotes by:
        1. Tracking quote state
        2. Closing strings when structural characters are encountered
        3. Normalizing quote types

        Returns: (fixed_content, repairs_list)
        """
        repairs = []
        in_string = False
        quote_char = None
        result_chars = []
        i = 0

        while i < len(content):
            char = content[i]

            # Handle escape sequences
            if in_string and char == '\\' and i + 1 < len(content):
                result_chars.append(char)
                result_chars.append(content[i + 1])
                i += 2
                continue

            # Handle quote characters
            if char in ('"', "'"):
                if not in_string:
                    in_string = True
                    quote_char = char
                    result_chars.append('"')  # Normalize to double quotes
                elif char == quote_char:
                    in_string = False
                    quote_char = None
                    result_chars.append('"')
                else:
                    # Quote of different type inside string - keep it
                    result_chars.append(char)
            # If we're in a string and hit a structural character, close the string first
            elif in_string and char in ('{', '}', '[', ']', ',', ':') and quote_char in ('"', "'"):
                result_chars.append('"')
                in_string = False
                quote_char = None
                repairs.append("closed_unterminated_string")
                result_chars.append(char)
            else:
                result_chars.append(char)

            i += 1

        # Close any unclosed string at the end
        if in_string:
            result_chars.append('"')
            repairs.append("closed_final_unterminated_string")

        return ''.join(result_chars), repairs

    def _aggressive_repair(self, content: str) -> JSONRepairResult:
        """Aggressive repair for severely malformed JSON."""
        fixed = content.strip()
        repairs = []

        # Remove comments
        fixed = re.sub(r'//.*?$', '', fixed, flags=re.MULTILINE)
        repairs.append("removed_comments")

        # Fix unterminated strings
        fixed, string_repairs = self._fix_unterminated_strings(fixed)
        repairs.extend(string_repairs)

        # Fix single quotes to double quotes (keys and values)
        fixed = re.sub(r"'([^']*)'(\s*:)", r'"\1"\2', fixed)
        fixed = re.sub(r":\s*'([^']*)'", r': "\1"', fixed)
        repairs.append("normalized_quotes")

        # Fix unquoted keys
        fixed = re.sub(r'([{,]\s*)([a-zA-Z_][a-zA-Z0-9_]*)\s*:', r'\1"\2":', fixed)
        repairs.append("quoted_keys")

        # Remove trailing commas
        fixed = re.sub(r',(\s*[}\]])', r'\1', fixed)
        repairs.append("removed_trailing_commas")

        # Ensure proper closing
        open_braces = fixed.count('{') - fixed.count('}')
        open_brackets = fixed.count('[') - fixed.count(']')
        if open_braces > 0:
            fixed += '}' * open_braces
            repairs.append(f"added_{open_braces}_closing_braces")
        if open_brackets > 0:
            fixed += ']' * open_brackets
            repairs.append(f"added_{open_brackets}_closing_brackets")

        try:
            data = json.loads(fixed)
            return JSONRepairResult(
                success=True,
                data=data,
                repair_strategy="aggressive_repair",
                repairs_applied=repairs
            )
        except json.JSONDecodeError:
            return JSONRepairResult(success=False)
    
    def _extract_valid_substring(self, content: str) -> JSONRepairResult:
        """Extract valid JSON substring."""
        start = content.find('{')
        if start < 0:
            return JSONRepairResult(success=False)
        
        # Try progressively shorter substrings from the end
        for end in range(len(content), start, -1):
            try:
                substring = content[start:end]
                data = json.loads(substring)
                return JSONRepairResult(
                    success=True,
                    data=data,
                    repair_strategy="substring_extraction"
                )
            except json.JSONDecodeError:
                continue
        
        return JSONRepairResult(success=False)
    
    def _reconstruct_partial(self, content: str, expected_keys: Optional[List[str]]) -> JSONRepairResult:
        """Reconstruct from partial JSON."""
        if not expected_keys:
            return JSONRepairResult(success=False)
        
        # Extract key-value pairs
        result = {}
        for key in expected_keys:
            pattern = rf'["\']?{key}["\']?\s*:\s*([^,}}]*)'
            match = re.search(pattern, content)
            if match:
                value = match.group(1).strip().strip('"\'')
                result[key] = value
        
        if result:
            return JSONRepairResult(
                success=True,
                data=result,
                repair_strategy="partial_reconstruction"
            )
        
        return JSONRepairResult(success=False)


def _strip_markdown_fences(text: str) -> str:
    """Strip common ```json / ``` fences from LLM responses.

    This is intentionally conservative – it only removes the **outermost**
    fenced block if present, and otherwise returns the text unchanged.
    """
    if not text:
        return text

    cleaned = text.strip()

    # ```json ... ```
    code_block_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if code_block_match:
        return code_block_match.group(1).strip()

    return cleaned


def repair_json_response(response: str, verbose: bool = False) -> Optional[Dict[str, Any]]:
    """Legacy convenience wrapper for quick JSON repair.

    Prefer :func:`parse_llm_json` for new call sites so that markdown fences
    are handled consistently.
    """
    configurator = JSONConfigurator(verbose=verbose)
    cleaned = _strip_markdown_fences(response)
    result = configurator.repair_and_parse(cleaned)

    if verbose and result.success:
        print(f"✓ JSON repaired using: {result.repair_strategy}")
        if result.repairs_applied:
            print(f"  Repairs: {', '.join(result.repairs_applied)}")
    elif verbose:
        print(f"✗ JSON repair failed: {result.original_error}")

    return result.data if result.success else None


def parse_llm_json(
    response_text: str,
    expected_keys: Optional[List[str]] = None,
    verbose: bool = False,
) -> Optional[Dict[str, Any]]:
    """Parse JSON from an LLM text response using JSONConfigurator.

    This helper is the **standard entry point** for all LLM JSON parsing.

    It will:
    1. Strip common markdown code fences like ```json ... ```.
    2. Pass the cleaned text to :class:`JSONConfigurator` with optional
       ``expected_keys`` to guide partial reconstruction.

    Returns a dict on success, or ``None`` if parsing/repair fails.
    """
    if not isinstance(response_text, str) or not response_text.strip():
        return None

    cleaned = _strip_markdown_fences(response_text)
    configurator = JSONConfigurator(verbose=verbose)
    result = configurator.repair_and_parse(cleaned, expected_keys=expected_keys)

    if verbose:
        if result.success:
            print(f"✓ LLM JSON parsed using: {result.repair_strategy}")
            if result.repairs_applied:
                print(f"  Repairs: {', '.join(result.repairs_applied)}")
        else:
            print(f"✗ LLM JSON parse failed: {result.original_error}")

    return result.data if result.success else None


if __name__ == "__main__":
    # Test examples
    test_cases = [
        '{"key": "value",}',  # Trailing comma
        "{'key': 'value'}",   # Single quotes
        '{"key": "value"',    # Missing closing brace
        '```json\n{"key": "value"}\n```',  # Code block
    ]
    
    configurator = JSONConfigurator(verbose=True)
    for test in test_cases:
        print(f"\nTesting: {test[:50]}...")
        result = configurator.repair_and_parse(test)
        print(f"Success: {result.success}, Strategy: {result.repair_strategy}")

