"""
Media generation handler registry.

Drop-in replacement for inline generation logic in server.py.
Each handler encapsulates model selection, API calls, fallback chains,
and output handling behind a single ``handler.generate(input)`` call.

Usage::

    from pipeline.handlers import get_handler, CastImageInput

    async with get_handler("cast_image", replicate_token="r8_...") as h:
        result = await h.generate(CastImageInput(
            cast_id="cast-001",
            prompt="Full-body portrait...",
            media_style="live_clear",
            output_dir=Path("projects/my-project"),
        ))
        if result.success:
            logger.info("cast_image_generated path=%s", result.image_path)

@AI_STATUS:COMPLETE
"""

from .base import BaseHandler
from .cast_image import CastImageHandler
from .frame import FrameHandler
from .directed_frame import DirectedFrameHandler
from .image_edit import ImageEditHandler
from .location_grid import LocationGridHandler
from .models import (
    MODEL_ROUTES,
    PROP_REFERENCE_ASPECT_RATIO,
    RESOLUTION_SPECS,
    BatchResult,
    CastImageInput,
    CastImageOutput,
    FrameInput,
    FrameOutput,
    HandlerInput,
    HandlerOutput,
    LocationGridInput,
    LocationGridOutput,
    ModelRoute,
    ResolutionSpec,
    RestyleImageInput,
    RestyleImageOutput,
    VideoClipInput,
    VideoClipOutput,
    XAIImageInput,
    XAIImageOutput,
    is_live_action,
)
from .restyle_image import RestyleImageHandler
from .video_clip import VideoClipHandler
from .xai_image import XAIImageHandler

# ── Handler Registry ───────────────────────────────────────────────

HANDLER_REGISTRY: dict[str, type[BaseHandler]] = {
    "cast_image": CastImageHandler,
    "location_grid": LocationGridHandler,
    "frame": DirectedFrameHandler,
    "image_edit": ImageEditHandler,
    "video_clip": VideoClipHandler,
    "xai_image": XAIImageHandler,
    "restyle_image": RestyleImageHandler,
}


def get_handler(
    name: str,
    *,
    replicate_token: str,
    xai_key: str = "",
    http_client: object | None = None,
) -> BaseHandler:
    """
    Factory: instantiate a handler by name.

    Args:
        name: One of ``"cast_image"``, ``"location_grid"``, ``"frame"``,
              ``"video_clip"``, ``"xai_image"``.
        replicate_token: Replicate API bearer token.
        xai_key: xAI API key (needed for video refinement and xAI image flows).
        http_client: Optional shared ``httpx.AsyncClient``. If ``None``,
                     the handler creates and owns its own client.

    Returns:
        Configured handler instance. Supports ``async with`` for
        automatic client cleanup.

    Raises:
        ValueError: If *name* is not a registered handler.
    """
    cls = HANDLER_REGISTRY.get(name)
    if cls is None:
        available = ", ".join(sorted(HANDLER_REGISTRY))
        raise ValueError(f"Unknown handler '{name}'. Available: {available}")
    return cls(
        replicate_token=replicate_token,
        xai_key=xai_key,
        http_client=http_client,
    )


__all__ = [
    # Base
    "BaseHandler",
    "get_handler",
    "HANDLER_REGISTRY",
    # Handlers
    "CastImageHandler",
    "LocationGridHandler",
    "FrameHandler",
    "DirectedFrameHandler",
    "VideoClipHandler",
    "XAIImageHandler",
    "RestyleImageHandler",
    # I/O Models
    "BatchResult",
    "HandlerInput",
    "HandlerOutput",
    "CastImageInput",
    "CastImageOutput",
    "LocationGridInput",
    "LocationGridOutput",
    "FrameInput",
    "FrameOutput",
    "VideoClipInput",
    "VideoClipOutput",
    "XAIImageInput",
    "XAIImageOutput",
    "RestyleImageInput",
    "RestyleImageOutput",
    # Config
    "ModelRoute",
    "ResolutionSpec",
    "MODEL_ROUTES",
    "RESOLUTION_SPECS",
    "PROP_REFERENCE_ASPECT_RATIO",
    "is_live_action",
]
