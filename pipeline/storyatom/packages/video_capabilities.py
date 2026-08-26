"""Provider capability facts used to transport Story Atom logical video clips.

Story Atom authors provider-neutral logical intent. Morpheus is allowed to
choose transport shape only from explicit provider capability facts. Keeping
those facts in one typed record prevents duration/reference limits from leaking
into semantic planning or being copied as unexplained magic numbers across the
executor.

Primary generation and continuation are different xAI models. Do not collapse
them into a single ``model`` field — a later refactor will otherwise route
extensions into grok-imagine-video-1.5.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class VideoProviderCapabilities:
    provider: str
    primary_model: str
    continuation_model: str
    max_primary_duration_s: int
    max_continuation_duration_s: int
    max_reference_images: int
    opening_image_is_first_moment: bool
    supports_chronological_reference_anchors: bool
    supports_start_end_transition: bool
    supports_reference_to_video: bool
    supports_continuation: bool
    supports_dialogue: bool


XAI_GROK_IMAGINE_VIDEO_15 = VideoProviderCapabilities(
    provider="xai",
    primary_model="grok-imagine-video-1.5",
    continuation_model="grok-imagine-video",
    max_primary_duration_s=10,
    max_continuation_duration_s=10,
    max_reference_images=7,
    opening_image_is_first_moment=True,
    supports_chronological_reference_anchors=True,
    supports_start_end_transition=False,
    supports_reference_to_video=True,
    supports_continuation=True,
    supports_dialogue=True,
)


def default_video_capabilities() -> VideoProviderCapabilities:
    """Capabilities of the package-native native-xAI clip route today."""
    return XAI_GROK_IMAGINE_VIDEO_15


__all__ = [
    "VideoProviderCapabilities",
    "XAI_GROK_IMAGINE_VIDEO_15",
    "default_video_capabilities",
]
