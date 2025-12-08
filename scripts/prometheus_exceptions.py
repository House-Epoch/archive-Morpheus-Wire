"""Unified Exception Hierarchy for Prometheus Director.

Provides consistent error handling across all components with:
- Custom exception classes for different error types
- Error context tracking
- Automatic error recovery patterns
- Consistent error messages

Replaces scattered try/except patterns and inconsistent error handling.
"""

import time
from typing import Any, Callable, Dict, Optional


class PrometheusError(Exception):
    """Base exception for all Prometheus Director errors."""
    
    def __init__(self, message: str, context: Optional[Dict[str, Any]] = None):
        """Initialize exception with message and context.
        
        Args:
            message: Human-readable error message
            context: Optional dict with error context (component, file, line, etc.)
        """
        self.message = message
        self.context = context or {}
        super().__init__(message)
    
    def __str__(self) -> str:
        """Return formatted error message."""
        if self.context:
            context_str = " | ".join(f"{k}={v}" for k, v in self.context.items())
            return f"{self.message} [{context_str}]"
        return self.message


class APIError(PrometheusError):
    """API call failed (network, timeout, rate limit, etc.)."""
    pass


class ConfigError(PrometheusError):
    """Configuration error (missing keys, invalid values, etc.)."""
    pass


class ComponentError(PrometheusError):
    """Component initialization or operation failed."""
    pass


class ValidationError(PrometheusError):
    """Data validation failed."""
    pass


class FileError(PrometheusError):
    """File operation failed (read, write, not found, etc.)."""
    pass


class LLMError(PrometheusError):
    """LLM-specific error (invalid response, parsing failed, etc.)."""
    pass


class ContextEngineError(PrometheusError):
    """Context engine error (indexing, search, retrieval failed)."""
    pass


class AgenticError(PrometheusError):
    """Agentic component error (planning, execution, reasoning failed)."""
    pass


# ============================================================================
# ERROR RECOVERY PATTERNS
# ============================================================================


class ErrorRecovery:
    """Automatic error recovery with exponential backoff."""
    
    @staticmethod
    def retry_with_backoff(
        func: Callable,
        max_retries: int = 3,
        backoff_factor: float = 2.0,
        initial_delay: float = 1.0,
        on_retry: Optional[Callable[[int, Exception], None]] = None
    ) -> Any:
        """Retry a function with exponential backoff.
        
        Args:
            func: Function to retry
            max_retries: Maximum number of retry attempts
            backoff_factor: Multiplier for delay between retries
            initial_delay: Initial delay in seconds
            on_retry: Optional callback called on each retry
            
        Returns:
            Result from successful function call
            
        Raises:
            PrometheusError: If all retries fail
        """
        last_exception = None
        delay = initial_delay
        
        for attempt in range(max_retries):
            try:
                return func()
            except PrometheusError as e:
                last_exception = e
                
                if attempt < max_retries - 1:
                    if on_retry:
                        on_retry(attempt + 1, e)
                    time.sleep(delay)
                    delay *= backoff_factor
                else:
                    raise
        
        # Should not reach here, but just in case
        if last_exception:
            raise last_exception
        raise PrometheusError("Unknown error in retry_with_backoff")
    
    @staticmethod
    def retry_on_exception(
        func: Callable,
        exception_types: tuple = (APIError, LLMError),
        max_retries: int = 3,
        delay: float = 1.0
    ) -> Any:
        """Retry a function only on specific exception types.
        
        Args:
            func: Function to retry
            exception_types: Tuple of exception types to retry on
            max_retries: Maximum number of retry attempts
            delay: Delay between retries in seconds
            
        Returns:
            Result from successful function call
            
        Raises:
            Exception: If all retries fail or non-retryable exception occurs
        """
        for attempt in range(max_retries):
            try:
                return func()
            except exception_types as e:
                if attempt < max_retries - 1:
                    time.sleep(delay)
                else:
                    raise
            except Exception:
                # Non-retryable exception, raise immediately
                raise
        
        raise PrometheusError("Unknown error in retry_on_exception")

