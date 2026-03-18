"""
ARQ worker configuration for Project Greenlight.

Provides durable background task execution backed by Redis.
Falls back to in-process asyncio tasks when Redis is unavailable.

Run the worker:
    python -m arq greenlight.core.worker.WorkerSettings
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)

# Module-level pool — set by init_arq_pool() during app startup
_pool = None


# =============================================================================
# REDIS / ARQ SETTINGS
# =============================================================================

def get_redis_settings():
    """Build ARQ RedisSettings from config. Import is lazy to allow optional dep."""
    from arq.connections import RedisSettings
    from greenlight.core.config import settings
    return RedisSettings.from_dsn(settings.redis_url)


# =============================================================================
# POOL LIFECYCLE
# =============================================================================

async def init_arq_pool() -> bool:
    """
    Create the ARQ connection pool.
    Called from app lifespan. Returns True if Redis is reachable.
    """
    global _pool
    try:
        from arq import create_pool
        _pool = await create_pool(get_redis_settings())
        logger.info("ARQ pool connected — pipeline tasks will survive redeploys")
        return True
    except Exception as e:
        logger.warning(
            "Redis unavailable (%s). Pipeline tasks will run in-process (lost on redeploy).", e
        )
        _pool = None
        return False


async def close_arq_pool():
    """Close the ARQ pool on app shutdown."""
    global _pool
    if _pool is not None:
        try:
            await _pool.close()
        except Exception:
            pass
        _pool = None


# =============================================================================
# ENQUEUE HELPER
# =============================================================================

async def enqueue(function_name: str, *args: Any, **kwargs: Any) -> bool:
    """
    Enqueue a background job via ARQ.
    Returns True if enqueued successfully, False if Redis is unavailable.
    """
    if _pool is None:
        return False
    try:
        await _pool.enqueue_job(function_name, *args, **kwargs)
        return True
    except Exception as e:
        logger.warning("Failed to enqueue ARQ job '%s': %s", function_name, e)
        return False


# =============================================================================
# TASK FUNCTIONS  (called by the ARQ worker process)
# =============================================================================

async def run_world_builder_task(
    ctx: dict,
    run_id: str,
    project_id: str,
    visual_style: str,
    style_notes: str = "",
    entity_filter: list | None = None,
):
    """ARQ task: execute the World Builder pipeline."""
    # Lazy import avoids circular dependency at module load time
    from greenlight.api.pipelines import _execute_world_builder_pipeline, PipelineRequest

    request = PipelineRequest(
        project_id=project_id,
        visual_style=visual_style,
        style_notes=style_notes,
        entity_filter=entity_filter,
    )
    await _execute_world_builder_pipeline(run_id, request)


async def run_references_task(
    ctx: dict,
    run_id: str,
    project_id: str,
    visual_style: str,
    style_notes: str = "",
    entity_filter: list | None = None,
):
    """ARQ task: execute the References pipeline."""
    from greenlight.api.pipelines import _execute_references_pipeline, PipelineRequest

    request = PipelineRequest(
        project_id=project_id,
        visual_style=visual_style,
        style_notes=style_notes,
        entity_filter=entity_filter,
    )
    await _execute_references_pipeline(run_id, request)


async def run_auto_references_task(
    ctx: dict,
    project_id: str,
    visual_style: str,
    image_model: str,
    parent_run_id: str | None = None,
):
    """ARQ task: auto-generate reference images after world builder completes."""
    from greenlight.api.pipelines import _auto_generate_references

    await _auto_generate_references(project_id, visual_style, image_model, parent_run_id)


# =============================================================================
# WORKER SETTINGS  (entry-point for `python -m arq greenlight.core.worker.WorkerSettings`)
# =============================================================================

class WorkerSettings:
    """ARQ worker configuration."""

    functions = [
        run_world_builder_task,
        run_references_task,
        run_auto_references_task,
    ]

    @classmethod
    def create(cls):
        """Factory used by arq CLI. Evaluates redis_settings lazily."""
        cls.redis_settings = get_redis_settings()
        return cls

    # Allow up to 4 concurrent pipeline jobs; pipelines are already CPU/network-heavy
    max_jobs = 4

    # Pipeline jobs can run for up to 2 hours
    job_timeout = 7200

    # Retry failed jobs once after 60 s
    max_tries = 2
    retry_delay = 60
