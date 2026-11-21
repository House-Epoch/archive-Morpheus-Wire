"""
Video Generation for Project Greenlight.

Uses Replicate API with xai/grok-imagine-video (default) or runwayml/gen-4.5.
Follows the same patterns as image_gen.py.
"""

import asyncio
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional

import httpx

from greenlight.core.config import settings

logger = logging.getLogger(__name__)


class VideoModel(str, Enum):
    RUNWAY_GEN_45 = "runway_gen_45"
    GROK_IMAGINE_VIDEO = "grok_imagine_video"


# Replicate model IDs
REPLICATE_VIDEO_MODELS = {
    VideoModel.RUNWAY_GEN_45: "runwayml/gen-4.5",
    VideoModel.GROK_IMAGINE_VIDEO: "xai/grok-imagine-video",
}


@dataclass
class VideoRequest:
    """Video generation request."""
    prompt: str
    model: VideoModel = VideoModel.GROK_IMAGINE_VIDEO
    source_image_url: str = ""
    duration_seconds: float = 15.0
    image_context: str = ""
    motion_direction: str = ""
    audio_direction: str = ""
    dialogue_direction: str = ""
    aspect_ratio: str = "9:16"
    resolution: str = "720p"
    reference_images: list = field(default_factory=list)


@dataclass
class VideoResult:
    """Video generation result."""
    success: bool
    video_data: Optional[bytes] = None
    video_url: Optional[str] = None
    error: Optional[str] = None
    model_used: str = ""
    generation_time_ms: int = 0


class VideoGenerator:
    """
    Video generator using Replicate API (xai/grok-imagine-video by default).

    Combines image context, motion direction, and audio direction into
    a single prompt following Higgsfield's three-layer architecture.
    """

    def _build_prompt(self, request: VideoRequest) -> str:
        """Combine the three prompt layers into a single video generation prompt."""
        parts = []

        if request.motion_direction:
            parts.append(request.motion_direction)

        if request.image_context:
            # Trim image context to key visual info (first 500 chars)
            context = request.image_context[:500]
            parts.append(f"Scene context: {context}")

        if request.audio_direction:
            parts.append(f"Audio atmosphere: {request.audio_direction[:200]}")

        if not parts:
            parts.append(request.prompt)

        return ". ".join(parts)

    async def generate(self, request: VideoRequest) -> VideoResult:
        """Generate a video from a source image and prompts."""
        start_time = datetime.now()

        try:
            result = await self._generate_replicate(request)

            elapsed = (datetime.now() - start_time).total_seconds() * 1000
            result.generation_time_ms = int(elapsed)
            result.model_used = request.model.value
            return result

        except Exception as e:
            logger.exception(f"Video generation failed: {e}")
            elapsed = (datetime.now() - start_time).total_seconds() * 1000
            return VideoResult(
                success=False,
                error=str(e),
                model_used=request.model.value,
                generation_time_ms=int(elapsed),
            )

    def _build_replicate_input(self, model: VideoModel, prompt: str, request: VideoRequest) -> dict:
        """Build the input_data dict for Replicate based on the model."""
        if model == VideoModel.RUNWAY_GEN_45:
            ratio_map = {
                "16:9": "1280:720",
                "9:16": "720:1280",
                "1:1": "960:960",
                "4:3": "1104:832",
                "3:4": "832:1104",
            }
            input_data = {
                "prompt_text": prompt,
                "duration": min(10, max(2, int(request.duration_seconds))),  # Gen-4.5 supports 2-10s
                "ratio": ratio_map.get(request.aspect_ratio, "1280:720"),
            }
            if request.source_image_url:
                input_data["prompt_image"] = request.source_image_url
        else:
            # GROK_IMAGINE_VIDEO
            input_data = {
                "prompt": prompt,
                "duration": int(request.duration_seconds),
                "aspect_ratio": request.aspect_ratio,
                "resolution": request.resolution,
            }
            if request.source_image_url:
                input_data["image"] = request.source_image_url

        return input_data

    async def _generate_replicate(self, request: VideoRequest) -> VideoResult:
        """Generate video using Replicate API."""
        if not settings.replicate_api_token:
            return VideoResult(
                success=False,
                error="Replicate API token not configured. Set REPLICATE_API_TOKEN to enable video generation.",
            )

        os.environ["REPLICATE_API_TOKEN"] = settings.replicate_api_token

        import replicate

        model_id = REPLICATE_VIDEO_MODELS.get(request.model)
        if not model_id:
            return VideoResult(success=False, error=f"Unknown video model: {request.model}")

        prompt = self._build_prompt(request)
        input_data = self._build_replicate_input(request.model, prompt, request)

        logger.info(
            f"Generating video: model={model_id}, duration={request.duration_seconds}s, "
            f"has_source_image={bool(request.source_image_url)}, "
            f"aspect_ratio={request.aspect_ratio}, input_keys={list(input_data.keys())}"
        )

        try:
            output = await asyncio.to_thread(
                replicate.run,
                model_id,
                input=input_data,
            )

            # Handle Replicate output — may be FileOutput, URL string, or list
            video_url = None
            video_data = None

            if isinstance(output, list) and len(output) > 0:
                item = output[0]
                if hasattr(item, 'read'):
                    video_data = await asyncio.to_thread(item.read)
                elif hasattr(item, 'url'):
                    video_url = item.url
                elif isinstance(item, str):
                    video_url = item
                else:
                    video_url = str(item)
            elif hasattr(output, 'read'):
                video_data = await asyncio.to_thread(output.read)
            elif hasattr(output, 'url'):
                video_url = output.url
            elif isinstance(output, str):
                video_url = output
            else:
                video_url = str(output)

            # If we got a URL but no data, download the video
            if video_url and not video_data:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    resp = await client.get(video_url)
                    resp.raise_for_status()
                    video_data = resp.content

            if not video_data:
                return VideoResult(
                    success=False,
                    error="No video data returned from Replicate",
                )

            logger.info(f"Video generated: {len(video_data)} bytes")

            return VideoResult(
                success=True,
                video_data=video_data,
                video_url=video_url,
            )

        except Exception as e:
            error_msg = str(e)
            logger.error(f"Replicate video generation failed: {error_msg}")
            return VideoResult(
                success=False,
                error=f"Video generation failed: {error_msg}",
            )
