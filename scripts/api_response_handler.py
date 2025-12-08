#!/usr/bin/env python3
"""Unified API Response Handler - Consolidates API response parsing patterns.

Provides consistent handling for API responses across all components.
Supports Claude, Gemini, and other LLM APIs with unified error handling.
"""

import json
import time
from typing import Any, Dict, Optional
from urllib import request, error

from prometheus_exceptions import APIError, ErrorRecovery
from verbose_logger import VerboseLogger


class APIResponseHandler:
    """Unified handler for API responses across all LLM providers."""

    def __init__(self, verbose: bool = False):
        self.logger = VerboseLogger("APIResponseHandler", verbose=verbose)

    def parse_claude_response(self, response_data: Dict[str, Any]) -> str:
        """Parse Claude API response and extract text content.
        
        Args:
            response_data: Raw response from Claude API
            
        Returns:
            Extracted text content
            
        Raises:
            APIError: If response format is invalid
        """
        try:
            content = response_data.get("content", [])
            if content:
                return content[0].get("text", "")
            return ""
        except (KeyError, IndexError, TypeError) as e:
            raise APIError(f"Invalid Claude response format: {e}")

    def parse_gemini_response(self, response_data: Dict[str, Any]) -> str:
        """Parse Gemini API response and extract text content.
        
        Args:
            response_data: Raw response from Gemini API
            
        Returns:
            Extracted text content
            
        Raises:
            APIError: If response format is invalid
        """
        try:
            candidates = response_data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts:
                    return parts[0].get("text", "")
            return ""
        except (KeyError, IndexError, TypeError) as e:
            raise APIError(f"Invalid Gemini response format: {e}")

    def handle_http_error(self, http_error: error.HTTPError, api_name: str) -> None:
        """Handle HTTP errors from API calls.
        
        Args:
            http_error: The HTTPError exception
            api_name: Name of the API (e.g., "Claude", "Gemini")
            
        Raises:
            APIError: With formatted error message
        """
        try:
            msg = http_error.read().decode("utf-8", errors="ignore")
        except Exception:
            msg = str(http_error)
        
        error_msg = f"{api_name} API error {http_error.code}: {msg}"
        self.logger.error(error_msg)
        raise APIError(error_msg)

    def measure_response_time(self, start_time: float) -> float:
        """Calculate elapsed time since start.
        
        Args:
            start_time: Time when request started
            
        Returns:
            Elapsed time in seconds
        """
        elapsed = time.time() - start_time
        return elapsed

    def log_response_received(self, elapsed: float, api_name: str = "") -> None:
        """Log that response was received.
        
        Args:
            elapsed: Time taken in seconds
            api_name: Optional API name for logging
        """
        msg = f"Response received in {elapsed:.1f}s"
        if api_name:
            msg = f"{api_name}: {msg}"
        self.logger.success(msg)

    def validate_response(self, response_data: Any) -> bool:
        """Validate that response is valid JSON.
        
        Args:
            response_data: Data to validate
            
        Returns:
            True if valid, False otherwise
        """
        return isinstance(response_data, dict) and len(response_data) > 0

    def parse_json_response(self, response_bytes: bytes) -> Dict[str, Any]:
        """Parse JSON response from API.
        
        Args:
            response_bytes: Raw response bytes
            
        Returns:
            Parsed JSON as dictionary
            
        Raises:
            APIError: If JSON parsing fails
        """
        try:
            return json.loads(response_bytes.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise APIError(f"Failed to parse API response: {e}")

