"""Wall-clock deadline scoping for BaseHandler._poll_prediction.

The 540s poll wall clock exists so a wedged Replicate prediction fails
before the Phase-4 per-item watchdog (600s) has to cancel the whole render
task. It must NOT apply to video, whose predictions legitimately stay in
"processing" far longer (callers budget 1800s per request).
"""

from __future__ import annotations

import pytest

from pipeline.handlers.base import POLL_MAX_WALL_S, BaseHandler
from pipeline.handlers.cast_image import CastImageHandler
from pipeline.handlers.frame import FrameHandler
from pipeline.handlers.location_grid import LocationGridHandler
from pipeline.handlers.video_clip import VideoClipHandler


def test_image_class_handlers_keep_default_wall_clock() -> None:
    assert BaseHandler.poll_max_wall_s == POLL_MAX_WALL_S
    for handler_cls in (CastImageHandler, FrameHandler, LocationGridHandler):
        assert handler_cls.poll_max_wall_s == POLL_MAX_WALL_S


def test_video_clip_handler_disables_wall_clock() -> None:
    # Video polling is bounded only by POLL_MAX_ATTEMPTS (~29 min), matching
    # the pre-watchdog behaviour callers' 1800s budgets rely on.
    assert VideoClipHandler.poll_max_wall_s is None


@pytest.mark.asyncio
async def test_poll_prediction_returns_timeout_at_wall_deadline() -> None:
    handler = CastImageHandler(replicate_token="rep-token")
    handler.poll_max_wall_s = 0  # expire immediately: no GET may be issued

    class ExplodingClient:
        async def get(self, *args, **kwargs):  # pragma: no cover - must not run
            raise AssertionError("poll GET issued after wall-clock deadline")

    handler._client = ExplodingClient()  # type: ignore[assignment]

    result = await handler._poll_prediction("pred_wedged")

    assert result["status"] == "timeout"
    assert "wall-clock" in result["error"]
