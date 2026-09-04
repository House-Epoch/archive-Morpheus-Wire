"""Editing a picture that already exists, from images addressed by position.

Two things a user asks for once they are looking at a frame:

* **"get new image"** — draw this shot again. That is not an edit, and it does
  not come here: it re-renders through the frame lane, with the frame's own
  prompt and a properly built reference pack.
* **"edit image"** — change *this* picture and leave the rest of it alone. The
  staging, the light, the location and everyone else in the shot are already
  what was asked for; only one thing is wrong. That comes here.

The distinction is the whole reason this lane exists. Re-rendering a shot to fix
one detail throws away everything that was already right and draws a new picture
that merely satisfies the same description again — the character sits at a
different angle, the lamp falls differently, the prop moves across the desk.

**The order of the images is the contract.** These prompts refer to their inputs
by number ("maintain the structure of image 1", "swap out the entity of image
2 ... with the new entity image3"), so the images are sent exactly as given, and
never through `build_reference_pack` — which re-buckets by path, caps each
bucket and drops non-state cast plates. All correct for composing a frame from
nothing; all fatal for an instruction that addresses its inputs by index.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from .base import BaseHandler, classify_replicate_error
from .models import RESOLUTION_SPECS, ImageEditInput, ImageEditOutput

logger = logging.getLogger(__name__)

#: Where an edited picture is written before the caller adopts it.
EDIT_REL_DIR = Path("frames") / "edits"

#: The aspect ratios the image lane's models accept, as width/height.
SUPPORTED_ASPECTS: dict[str, float] = {
    "21:9": 21 / 9,
    "16:9": 16 / 9,
    "3:2": 3 / 2,
    "4:3": 4 / 3,
    "5:4": 5 / 4,
    "1:1": 1.0,
    "4:5": 4 / 5,
    "3:4": 3 / 4,
    "2:3": 2 / 3,
    "9:16": 9 / 16,
}


def aspect_ratio_of(path: Path, *, fallback: str = "16:9") -> str:
    """The supported ratio nearest to the picture's own proportions."""
    try:
        from PIL import Image

        with Image.open(path) as image:
            width, height = image.size
    except Exception:  # noqa: BLE001 - an unreadable input fails later, loudly
        return fallback
    if width <= 0 or height <= 0:
        return fallback
    ratio = width / height
    return min(SUPPORTED_ASPECTS, key=lambda name: abs(SUPPORTED_ASPECTS[name] - ratio))


class ImageEditHandler(BaseHandler):
    """Edit an existing picture, changing only what the instruction names."""

    handler_name = "image_edit"

    async def generate(self, inp: ImageEditInput) -> ImageEditOutput:
        t0 = time.monotonic()
        spec = RESOLUTION_SPECS[self.handler_name]

        ordered = list(inp.images)
        if not ordered:
            return ImageEditOutput(
                success=False,
                frame_id=inp.frame_id,
                error="an edit needs at least the picture being edited",
                elapsed_s=time.monotonic() - t0,
            )

        # Order carries meaning, so an absent image is not something to skip
        # past: with image 2 missing, "the entity of image 2" addresses whatever
        # landed in that slot instead, and the edit silently changes the wrong
        # thing while reporting success.
        missing = [str(path) for path in ordered if not path.exists()]
        if missing:
            return ImageEditOutput(
                success=False,
                frame_id=inp.frame_id,
                error=(
                    "the prompt addresses images by position, so the edit cannot be "
                    f"sent short; missing: {', '.join(missing)}"
                ),
                elapsed_s=time.monotonic() - t0,
            )

        output_path = inp.output_dir / EDIT_REL_DIR / f"{inp.frame_id}.png"
        output_path.parent.mkdir(parents=True, exist_ok=True)

        image_uris = await self.upload_many(ordered)
        if len(image_uris) != len(ordered):
            return ImageEditOutput(
                success=False,
                frame_id=inp.frame_id,
                error=(
                    f"upload returned {len(image_uris)} images for {len(ordered)} inputs; "
                    "an instruction addressed by position cannot be sent short"
                ),
                elapsed_s=time.monotonic() - t0,
            )

        pred_input: dict = {
            "prompt": inp.prompt,
            "image_input": image_uris,
            "output_format": inp.output_format,
            # The edited picture keeps the FRAME's proportions, stated
            # explicitly. "match_input_image" is not enough here: with a
            # portrait plate among the inputs the model matched the plate and
            # returned 768x1376 for a 1376x768 frame (live, 2026-09-03).
            "aspect_ratio": inp.aspect_ratio or aspect_ratio_of(ordered[0]),
        }
        if spec.resolution:
            pred_input["resolution"] = spec.resolution
        if inp.seed is not None:
            pred_input["seed"] = inp.seed

        prediction, model_used = await self._run_model_chain(
            self.handler_name,
            pred_input,
            extra_headers=self._build_request_headers(run_id=inp.run_id or ""),
            generation_metadata={"frame_id": inp.frame_id, "kind": "image_edit"},
        )

        if prediction.get("status") != "succeeded":
            error_msg = prediction.get("error", "") or ""
            logs = prediction.get("logs", "") or ""
            return ImageEditOutput(
                success=False,
                frame_id=inp.frame_id,
                model_used=model_used,
                error=error_msg or "edit prediction did not succeed",
                error_detail=classify_replicate_error(error_msg, logs),
                elapsed_s=time.monotonic() - t0,
            )

        local_output_path = prediction.get("local_output_path")
        if local_output_path:
            output_path = Path(local_output_path)
        else:
            output_url = self.extract_output_url(prediction)
            if not output_url:
                return ImageEditOutput(
                    success=False,
                    frame_id=inp.frame_id,
                    model_used=model_used,
                    error="No output URL in edit prediction response",
                    elapsed_s=time.monotonic() - t0,
                )
            await self.download_output(output_url, output_path)

        logger.info(
            "image_edit_rendered frame=%s model=%s images=%d out=%s",
            inp.frame_id,
            model_used,
            len(ordered),
            output_path.name,
        )
        return ImageEditOutput(
            success=True,
            frame_id=inp.frame_id,
            image_path=output_path,
            model_used=model_used,
            refs_used=[str(path) for path in ordered],
            elapsed_s=time.monotonic() - t0,
        )


__all__ = ["EDIT_REL_DIR", "ImageEditHandler"]
