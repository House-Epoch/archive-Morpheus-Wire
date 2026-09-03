"""Reframe skill: input contract, path selection, camera delta, fallbacks."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import ValidationError

from pipeline.agent.skills.media_tools import reframe_media
from pipeline.agent.skills.media_tools._schema import MediaRef
from pipeline.agent.skills.media_tools.reframe_media import (
    ReframeMediaInput,
    run_reframe_media,
)


def _ref(rel_path: str = "frames/composed/frame_1_gen.png") -> MediaRef:
    return MediaRef(
        project_id="project_1",
        media_id="frame:frame_1",
        kind="image",
        rel_path=rel_path,
    )


# ── input contract ────────────────────────────────────────────────────────


def test_input_requires_a_delta_or_aspect() -> None:
    with pytest.raises(ValidationError, match="camera delta"):
        ReframeMediaInput(media_ref=_ref())


def test_input_rejects_malformed_aspect_and_out_of_range_deltas() -> None:
    with pytest.raises(ValidationError, match="W:H"):
        ReframeMediaInput(media_ref=_ref(), target_aspect="wide")
    with pytest.raises(ValidationError):
        ReframeMediaInput(media_ref=_ref(), pan_degrees=200.0)
    with pytest.raises(ValidationError):
        ReframeMediaInput(media_ref=_ref(), zoom_factor=0.0)
    with pytest.raises(ValidationError):
        ReframeMediaInput(media_ref=_ref(), tilt_degrees=95.0)
    # frozen + extra=forbid
    with pytest.raises(ValidationError):
        ReframeMediaInput(media_ref=_ref(), zoom_factor=2.0, crop="yes")  # type: ignore[call-arg]


# ── path A: camera re-solve ───────────────────────────────────────────────


# ── path B: mechanical crop / outpaint fallback ───────────────────────────


