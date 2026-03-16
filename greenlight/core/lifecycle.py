"""
Application lifecycle management for Project Greenlight.

Handles graceful shutdown, startup validation, and connection retries.
"""

import asyncio
import logging
import signal
import sys
from contextlib import asynccontextmanager
from typing import Callable, Awaitable

from fastapi import FastAPI

from .config import settings
from .constants import DB_CONNECTION_TIMEOUT, DB_RETRY_ATTEMPTS, DB_RETRY_DELAY_BASE

logger = logging.getLogger(__name__)

# Track active background tasks for graceful shutdown
_active_tasks: set[asyncio.Task] = set()
_shutdown_event = asyncio.Event()


def register_background_task(task: asyncio.Task) -> None:
    """Register a background task for graceful shutdown tracking."""
    _active_tasks.add(task)
    task.add_done_callback(_active_tasks.discard)


async def wait_for_shutdown(timeout: float = 30.0) -> None:
    """Wait for shutdown signal."""
    try:
        await asyncio.wait_for(_shutdown_event.wait(), timeout=timeout)
    except asyncio.TimeoutError:
        pass


def signal_shutdown() -> None:
    """Signal that shutdown should occur."""
    _shutdown_event.set()


async def shutdown_handler():
    """Handle graceful shutdown of background tasks."""
    logger.info("Shutdown signal received, waiting for background tasks to complete...")
    
    # Cancel all active background tasks
    if _active_tasks:
        logger.info(f"Cancelling {_active_tasks} background tasks...")
        for task in _active_tasks:
            if not task.done():
                task.cancel()
        
        # Wait for tasks to complete (with timeout)
        try:
            await asyncio.wait_for(
                asyncio.gather(*_active_tasks, return_exceptions=True),
                timeout=30.0
            )
        except asyncio.TimeoutError:
            logger.warning("Some background tasks did not complete in time")
    
    logger.info("Shutdown complete")


def setup_signal_handlers():
    """Set up signal handlers for graceful shutdown."""
    
    def handle_signal(signum, frame):
        sig_name = signal.Signals(signum).name
        logger.info(f"Received signal {sig_name}, initiating graceful shutdown...")
        signal_shutdown()
        
        # Schedule shutdown handler in the event loop
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.create_task(shutdown_handler())
        except RuntimeError:
            pass
    
    # Register handlers for common termination signals
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    
    if hasattr(signal, 'SIGUSR1'):
        signal.signal(signal.SIGUSR1, handle_signal)


async def validate_supabase_connection() -> bool:
    """
    Validate Supabase connection with retries.
    
    Returns:
        True if connection successful, False otherwise
    """
    from .supabase_client import get_admin_client
    
    for attempt in range(DB_RETRY_ATTEMPTS):
        try:
            client = get_admin_client()
            # Simple health check query
            response = client.table("projects").select("count", count="exact").limit(1).execute()
            logger.info("Supabase connection validated successfully")
            return True
        except Exception as e:
            logger.warning(f"Supabase connection attempt {attempt + 1}/{DB_RETRY_ATTEMPTS} failed: {e}")
            if attempt < DB_RETRY_ATTEMPTS - 1:
                delay = DB_RETRY_DELAY_BASE * (2 ** attempt)  # Exponential backoff
                logger.info(f"Retrying in {delay:.1f} seconds...")
                await asyncio.sleep(delay)
    
    logger.error("Failed to connect to Supabase after all retry attempts")
    return False


def validate_required_settings() -> list[str]:
    """
    Validate that all required environment variables are set.
    
    Returns:
        List of missing required settings
    """
    missing = []
    
    # Required for basic operation
    if not settings.supabase_url:
        missing.append("SUPABASE_URL")
    if not settings.supabase_anon_key:
        missing.append("SUPABASE_ANON_KEY")
    if not settings.supabase_service_key:
        missing.append("SUPABASE_SERVICE_KEY")
    
    # At least one LLM provider should be configured
    if not any([
        settings.xai_api_key,
        settings.anthropic_api_key,
        settings.gemini_api_key,
    ]):
        missing.append("At least one LLM API key (XAI_API_KEY, ANTHROPIC_API_KEY, or GEMINI_API_KEY)")
    
    return missing


def validate_optional_settings() -> dict[str, str]:
    """
    Check optional settings and provide warnings for missing recommended configs.
    
    Returns:
        Dict of setting name -> warning message
    """
    warnings = {}
    
    if not settings.replicate_api_token:
        warnings["REPLICATE_API_TOKEN"] = "Image generation will not be available"
    
    if not settings.redis_url:
        warnings["REDIS_URL"] = "Background tasks will not persist across deploys"
    
    return warnings


async def perform_startup_checks() -> bool:
    """
    Perform all startup validation checks.
    
    Returns:
        True if startup should proceed, False if critical checks failed
    """
    logger.info("Performing startup validation checks...")
    
    # Check required settings
    missing = validate_required_settings()
    if missing:
        logger.error("Missing required environment variables:")
        for item in missing:
            logger.error(f"  - {item}")
        return False
    
    # Check optional settings
    warnings = validate_optional_settings()
    if warnings:
        logger.warning("Optional configuration missing:")
        for key, msg in warnings.items():
            logger.warning(f"  - {key}: {msg}")
    
    # Validate Supabase connection
    if not await validate_supabase_connection():
        logger.error("Cannot connect to Supabase - check your connection settings")
        return False
    
    logger.info("All startup checks passed!")
    return True


@asynccontextmanager
async def managed_lifespan(app: FastAPI):
    """
    Managed lifespan context manager with proper startup and shutdown handling.
    
    Usage:
        @asynccontextmanager
        async def lifespan(app: FastAPI):
            async with managed_lifespan(app):
                yield
    """
    # Setup
    setup_signal_handlers()
    
    # Validate startup
    if not await perform_startup_checks():
        logger.error("Startup validation failed - shutting down")
        sys.exit(1)
    
    try:
        yield
    finally:
        # Cleanup
        await shutdown_handler()


async def with_retry(
    operation: Callable[[], Awaitable],
    max_attempts: int = DB_RETRY_ATTEMPTS,
    base_delay: float = DB_RETRY_DELAY_BASE,
    exceptions: tuple = (Exception,),
) -> any:
    """
    Execute an async operation with retry logic.
    
    Args:
        operation: Async callable to execute
        max_attempts: Maximum number of retry attempts
        base_delay: Base delay for exponential backoff
        exceptions: Tuple of exceptions to catch and retry
    
    Returns:
        Result of the operation
    
    Raises:
        Exception: If all retries are exhausted
    """
    for attempt in range(max_attempts):
        try:
            return await operation()
        except exceptions as e:
            if attempt == max_attempts - 1:
                raise
            
            delay = base_delay * (2 ** attempt)
            logger.warning(f"Operation failed (attempt {attempt + 1}/{max_attempts}): {e}")
            logger.info(f"Retrying in {delay:.1f} seconds...")
            await asyncio.sleep(delay)
    
    raise RuntimeError("Unexpected exit from retry loop")
