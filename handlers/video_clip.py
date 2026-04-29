"""
Video Clip Handler — Generate video clips from composed frames.

Model: xai/grok-imagine-r2v (via Replicate API).
Resolution: 720p | Duration: suggested_duration clamped to 2-10 seconds.
Prompt: dialogue text prefixed before the motion/action prompt.
Audio: Grok natively generates synchronised dialogue + ambient audio.
Output: video/clips/{frame_id}.mp4

@AI_STATUS:COMPLETE
@AI_DEPENDS: handlers/base.py:BaseHandler
@AI_DEPENDS: handlers/models.py:VideoClipInput,VideoClipOutput
@AI_WARN: Grok R2V supports 1-10s but pipeline clamps to 2-10s
    (matching server.py behaviour). Duration < 2s produces unreliable
    results. The prompt MUST start with dialogue text for lip-sync.
"""

from __future__ import annotations

import logging
import time
from contextlib import suppress
from pathlib import Path

from PIL import Image

from media_paths import frame_video_path, video_input_frame_path

from .base import BaseHandler, classify_replicate_error
from .models import (
    MODEL_ROUTES,
    VideoClipInput,
    VideoClipOutput,
)
from .reference_pack import prompt_sheet_image

logger = logging.getLogger("handlers.video_clip")

# Duration constraints (matching server.py's clamping)
MIN_DURATION_S = 2
MAX_DURATION_S = 10
VIDEO_INPUT_MAX_WIDTH = 1280
VIDEO_INPUT_MAX_HEIGHT = 720
VIDEO_INPUT_QUALITY = 82
R2V_REFERENCE_IMAGE_LIMIT = 7


class VideoClipHandler(BaseHandler):
    """
    Generate video clips from composed frame images via Grok R2V.

    Pipeline:
    1. Upload composed frame as reference slot 0
    2. Upload cast references into middle slots
    3. Render/upload prompt_sheet_video.png as the reserved final slot
    4. Build prompt: dialogue text prefix + motion/action description
    5. Generate video at 720p with clamped duration
    6. Download the output MP4
    """

    handler_name = "video_clip"

    def _prepare_video_input_frame(self, frame_path: Path, output_dir: Path, frame_id: str) -> Path:
        """
        Downscale/compress the composed frame before sending it to xAI video.

        Full-resolution PNG frame outputs can exceed the gRPC message size limit.
        The video model only needs a 720p-class conditioning image, so normalize
        to a lightweight JPEG first.
        """
        prepared = output_dir / video_input_frame_path(frame_id)
        prepared.parent.mkdir(parents=True, exist_ok=True)

        with Image.open(frame_path) as im:
            im = im.convert("RGB")
            im.thumbnail((VIDEO_INPUT_MAX_WIDTH, VIDEO_INPUT_MAX_HEIGHT), Image.Resampling.LANCZOS)
            im.save(
                prepared,
                format="JPEG",
                quality=VIDEO_INPUT_QUALITY,
                optimize=True,
                progressive=True,
            )

        return prepared

    async def generate(self, inp: VideoClipInput) -> VideoClipOutput:
        t0 = time.monotonic()
        route = MODEL_ROUTES[self.handler_name]
        model = route.primary  # Replicate fallback

        # Build output path
        output_path = inp.output_dir / frame_video_path(inp.frame_id)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Clamp duration to safe range
        duration = max(MIN_DURATION_S, min(MAX_DURATION_S, inp.suggested_duration))

        # Validate frame image exists
        if not inp.frame_image_path.exists():
            return VideoClipOutput(
                success=False,
                frame_id=inp.frame_id,
                error=f"Frame image not found: {inp.frame_image_path}",
                elapsed_s=time.monotonic() - t0,
            )

        prepared_frame = self._prepare_video_input_frame(
            inp.frame_image_path,
            inp.output_dir,
            inp.frame_id,
        )

        # Build prompt: dialogue prefix + motion prompt
        # Dialogue comes first so Grok can attempt lip-sync
        prompt_parts: list[str] = []
        if inp.dialogue_text and inp.dialogue_text.strip():
            prompt_parts.append(inp.dialogue_text.strip())
        if inp.motion_prompt and inp.motion_prompt.strip():
            prompt_parts.append(inp.motion_prompt.strip())
        full_prompt = "\n\n".join(prompt_parts) or inp.motion_prompt

        prompt_sheet_path: Path | None = None
        if inp.prompt_sheet_video_text.strip():
            prompt_sheet_path = prompt_sheet_image(
                inp.prompt_sheet_video_text,
                inp.output_dir / "video" / "ref_packs" / inp.frame_id / "prompt_sheet_video.png",
            )

        reference_paths: list[Path] = [prepared_frame]
        middle_limit = R2V_REFERENCE_IMAGE_LIMIT - 1 - (1 if prompt_sheet_path else 0)
        reference_paths.extend([p for p in inp.reference_images if p.exists()][:max(0, middle_limit)])
        if prompt_sheet_path:
            reference_paths.append(prompt_sheet_path)

        try:
            reference_uris = await self.upload_many(reference_paths)
        except Exception as exc:
            return VideoClipOutput(
                success=False,
                frame_id=inp.frame_id,
                error=f"Failed to upload video reference images: {exc}",
                elapsed_s=time.monotonic() - t0,
            )
        finally:
            with suppress(OSError):
                prepared_frame.unlink()
            if prompt_sheet_path:
                with suppress(OSError):
                    prompt_sheet_path.unlink()

        pred_input: dict = {
            "prompt": full_prompt,
            "reference_images": reference_uris,
            "duration": duration,
            "resolution": "720p",
            "aspect_ratio": "16:9",
        }
        request_headers = self._build_request_headers(
            run_id=inp.run_id or "",
            phase=inp.phase,
            frame_id=inp.frame_id,
        )

        try:
            prediction = await self._replicate_predict(
                model,
                pred_input,
                extra_headers=request_headers,
            )
            prediction = await self._resolve_prediction(
                prediction,
                extra_headers=request_headers,
            )
        except Exception as exc:
            return VideoClipOutput(
                success=False,
                frame_id=inp.frame_id,
                model_used=model,
                error=str(exc),
                duration=duration,
                elapsed_s=time.monotonic() - t0,
            )

        if prediction.get("status") != "succeeded":
            error_msg = prediction.get("error", "Video generation failed")
            return VideoClipOutput(
                success=False,
                frame_id=inp.frame_id,
                model_used=model,
                error=error_msg,
                error_detail=classify_replicate_error(error_msg),
                duration=duration,
                elapsed_s=time.monotonic() - t0,
            )

        output_url = self.extract_output_url(prediction)
        if not output_url:
            return VideoClipOutput(
                success=False,
                frame_id=inp.frame_id,
                model_used=model,
                error="No output URL in prediction response",
                duration=duration,
                elapsed_s=time.monotonic() - t0,
            )

        await self.download_output(output_url, output_path)
        logger.info(
            "Video clip generated for frame %s — %ds at 720p via %s",
            inp.frame_id,
            duration,
            model,
        )

        return VideoClipOutput(
            success=True,
            frame_id=inp.frame_id,
            video_path=output_path,
            model_used=model,
            duration=duration,
            resolution="720p",
            elapsed_s=time.monotonic() - t0,
        )

    def _make_error_output(self, inp: VideoClipInput, exc: Exception) -> VideoClipOutput:
        """Return a typed error output for batch failure isolation."""
        return VideoClipOutput(
            success=False,
            frame_id=getattr(inp, "frame_id", ""),
            error=f"{type(exc).__name__}: {exc}",
        )
