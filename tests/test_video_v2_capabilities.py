"""Provider limits used for video transport are named capability facts."""
from __future__ import annotations

from pipeline.storyatom.packages.video_capabilities import (
    XAI_GROK_IMAGINE_VIDEO_15,
    default_video_capabilities,
)


def test_native_xai_video_capabilities_are_explicit() -> None:
    caps = default_video_capabilities()
    assert caps is XAI_GROK_IMAGINE_VIDEO_15
    assert caps.provider == "xai"
    assert caps.model == "grok-imagine-video-1.5"
    assert caps.max_primary_duration_s == 10
    assert caps.max_continuation_duration_s == 10
    assert caps.max_reference_images == 7
    assert caps.opening_image_is_first_moment is True
    assert caps.supports_chronological_reference_anchors is True
    assert caps.supports_reference_to_video is True
    assert caps.supports_continuation is True
    assert caps.supports_dialogue is True
