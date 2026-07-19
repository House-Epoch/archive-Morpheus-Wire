"""
Cast Image Handler — Generate cast member reference composites.

Model: prunaai/p-image (sub-1s, always outputs JPG)
Img2img: when ``base_image`` is supplied (state variants conditioned on the
    approved base composite) the render runs the ``cast_state_img2img`` route
    (google/nano-banana-2 -> google/nano-banana-pro) with the base as
    ``image_input``. Base absent/missing -> text-to-image chain unchanged.
Post-process: IF live-action style -> prunaai/p-image-upscale
    with enhance_realism=true, enhance_details=true, target 2 MP, output PNG.
Aspect: 1:1 | No reference images (root asset)
Output: cast/composites/{cast_id}_ref.png (or ``output_path`` when set)

@AI_STATUS:COMPLETE
@AI_DEPENDS: handlers/base.py:BaseHandler
@AI_DEPENDS: handlers/models.py:CastImageInput,CastImageOutput,is_live_action
@AI_WARN: p-image ALWAYS outputs JPG regardless of any output_format param.
    The downloaded bytes are normalized to real PNG via PIL
    (_normalize_png_output). If normalization fails after a retry, the
    handler FAILS the step (and removes the mislabeled file) instead of
    shipping JPG bytes behind a .png name.
"""

from __future__ import annotations

import logging
import time
from contextlib import suppress
from pathlib import Path

from PIL import Image

from media.paths import cast_composite_path

from .base import BaseHandler, _replicate_cost_shape, classify_replicate_error
from .models import (
    MODEL_ROUTES,
    RESOLUTION_SPECS,
    CastImageInput,
    CastImageOutput,
    is_live_action,
)

try:
    from observability.api_call_logger import generation_ledger
except Exception:  # noqa: BLE001 - ledger capture is optional observability
    from contextlib import contextmanager

    @contextmanager
    def generation_ledger(**_kwargs):  # type: ignore[misc]
        yield

logger = logging.getLogger("pipeline.handlers.cast_image")


def _normalize_png_output(path: Path) -> None:
    """Ensure the saved composite bytes match the .png contract."""
    temp_path = path.with_name(f"{path.stem}.tmp")
    with Image.open(path) as image:
        image.save(temp_path, format="PNG")
    temp_path.replace(path)


class CastImageHandler(BaseHandler):
    """
    Generate full-body cast member reference composites.

    Two-step pipeline:
    1. Generate base image with prunaai/p-image at 1:1 — or, when
       ``base_image`` is supplied, img2img on the nano-banana chain
       conditioned on that composite (``cast_state_img2img`` route)
    2. If media_style is live-action, upscale with prunaai/p-image-upscale
       to 2 megapixels with enhance_realism + enhance_details
    """

    handler_name = "cast_image"

    async def generate(self, inp: CastImageInput) -> CastImageOutput:
        t0 = time.monotonic()
        route_key = self.handler_name

        # Build output path. State variants pass an explicit target so they
        # never overwrite the base composite they are conditioned on.
        output_path = (
            Path(inp.output_path)
            if inp.output_path is not None
            else inp.output_dir / cast_composite_path(inp.cast_id)
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            rel_output = str(output_path.relative_to(inp.output_dir))
        except ValueError:
            rel_output = str(output_path)

        # ── Step 1: Generate (text-to-image, or img2img from the base) ──

        pred_input: dict = {
            "prompt": inp.prompt,
            "aspect_ratio": RESOLUTION_SPECS[self.handler_name].aspect_ratio,
        }
        if inp.seed is not None:
            pred_input["seed"] = inp.seed

        # Img2img: condition on the approved base composite via the
        # nano-banana chain. The base is read/uploaded BEFORE any output is
        # written, and a missing file or failed upload degrades gracefully to
        # the text-to-image route (never blocks the render).
        ledger_assets: list[dict] = []
        base_image = Path(inp.base_image) if inp.base_image is not None else None
        if base_image is not None and base_image.is_file():
            try:
                base_uri = await self.upload_to_replicate(base_image)
            except Exception:  # noqa: BLE001 - conditioning is additive
                logger.warning(
                    "base image upload failed for %s — falling back to text-to-image",
                    inp.cast_id,
                    exc_info=True,
                )
            else:
                route_key = "cast_state_img2img"
                img2img_spec = RESOLUTION_SPECS[route_key]
                pred_input["aspect_ratio"] = img2img_spec.aspect_ratio
                pred_input["resolution"] = img2img_spec.resolution
                pred_input["output_format"] = inp.output_format
                pred_input["image_input"] = [base_uri]
                ledger_assets = [
                    {
                        "position": 1,
                        "label": base_image.stem,
                        "kind": "cast_base_composite",
                        "source": str(base_image),
                    }
                ]
        route = MODEL_ROUTES[route_key]
        spec = RESOLUTION_SPECS[route_key]
        request_headers = self._build_request_headers(
            run_id=inp.run_id or "",
            phase=inp.phase,
            asset_id=inp.cast_id,
        )

        try:
            with generation_ledger(
                input_assets=ledger_assets,
                prompt_text=inp.prompt,
                output_asset_path=rel_output,
            ):
                prediction, model_used = await self._run_model_chain(
                    route_key,
                    pred_input,
                    extra_headers=request_headers,
                    generation_metadata={
                        "asset_kind": "cast_reference",
                        "generation_stage": (
                            "state_img2img" if route_key == "cast_state_img2img" else "base"
                        ),
                        "cast_id": inp.cast_id,
                        "output_asset_path": rel_output,
                        "media_style": inp.media_style,
                    },
                )
        except Exception as exc:
            return CastImageOutput(
                success=False,
                cast_id=inp.cast_id,
                error=str(exc),
                elapsed_s=time.monotonic() - t0,
            )

        if prediction.get("status") != "succeeded":
            error_msg = prediction.get("error", "Generation failed")
            return CastImageOutput(
                success=False,
                cast_id=inp.cast_id,
                model_used=model_used,
                error=error_msg,
                error_detail=classify_replicate_error(error_msg),
                elapsed_s=time.monotonic() - t0,
            )

        # Download the base image (JPG from p-image)
        output_url = self.extract_output_url(prediction)
        if not output_url:
            return CastImageOutput(
                success=False,
                cast_id=inp.cast_id,
                model_used=model_used,
                error="No output URL in prediction response",
                elapsed_s=time.monotonic() - t0,
            )

        await self.download_output(output_url, output_path)
        # PNG normalization is part of the output contract: p-image always
        # emits JPG bytes, and silently keeping them behind a .png name made
        # downstream consumers (and checkpoint exists() skips) trust a
        # mislabeled artifact forever. Retry once, then FAIL the step —
        # callers already handle a failed CastImageOutput (retry/surface)
        # without crashing the run.
        normalize_error: Exception | None = None
        for normalize_attempt in (1, 2):
            try:
                _normalize_png_output(output_path)
                normalize_error = None
                break
            except Exception as exc:
                normalize_error = exc
                logger.warning(
                    "PNG normalization attempt %d failed for cast image %s",
                    normalize_attempt,
                    output_path,
                    exc_info=True,
                )
        if normalize_error is not None:
            with suppress(OSError):
                output_path.unlink()
            return CastImageOutput(
                success=False,
                cast_id=inp.cast_id,
                model_used=model_used,
                error=f"PNG normalization failed: {normalize_error}",
                elapsed_s=time.monotonic() - t0,
            )
        logger.info("Base image generated for cast %s via %s", inp.cast_id, model_used)

        # ── Step 2: Upscale if live-action ─────────────────────

        upscaled = False
        upscale_model: str | None = None

        if is_live_action(inp.media_style) and route.upscale:
            upscale_model = route.upscale
            logger.info(
                "Live-action style '%s' detected — upscaling %s to 2 MP",
                inp.media_style,
                inp.cast_id,
            )

            try:
                image_uri = await self.upload_to_replicate(output_path)
                upscale_input: dict = {
                    "image": image_uri,
                    "mode": "target",
                    "target_megapixels": spec.target_megapixels or 2,
                    "enhance_realism": True,
                    "enhance_details": True,
                    "output_format": "png",
                }

                up_pred = await self._replicate_predict(
                    upscale_model,
                    upscale_input,
                    extra_headers=request_headers,
                )
                up_pred = await self._resolve_prediction(
                    up_pred,
                    extra_headers=request_headers,
                )

                if up_pred.get("status") == "succeeded":
                    up_url = self.extract_output_url(up_pred)
                    if up_url:
                        await self.download_output(up_url, output_path)
                        upscaled = True
                        multiplier, kind = _replicate_cost_shape(upscale_model, upscale_input)
                        self._track_replicate_cost(
                            model=upscale_model,
                            prediction=up_pred,
                            extra_headers=request_headers,
                            per_call_multiplier=multiplier,
                            request_kind=kind,
                            billing_input=upscale_input,
                            generation_metadata={
                                "asset_kind": "cast_reference",
                                "generation_stage": "upscale",
                                "cast_id": inp.cast_id,
                                "output_asset_path": rel_output,
                                "media_style": inp.media_style,
                            },
                        )
                        logger.info("Upscale complete for %s", inp.cast_id)
                else:
                    logger.warning(
                        "Upscale failed for %s — keeping base image: %s",
                        inp.cast_id,
                        up_pred.get("error", "unknown"),
                    )
            except Exception:
                logger.exception(
                    "Upscale error for %s — keeping base image", inp.cast_id
                )

        return CastImageOutput(
            success=True,
            cast_id=inp.cast_id,
            image_path=output_path,
            upscaled=upscaled,
            model_used=model_used,
            upscale_model_used=upscale_model if upscaled else None,
            elapsed_s=time.monotonic() - t0,
        )

    def _make_error_output(self, inp: CastImageInput, exc: Exception) -> CastImageOutput:
        """Return a typed error output for batch failure isolation."""
        return CastImageOutput(
            success=False,
            cast_id=getattr(inp, "cast_id", ""),
            error=f"{type(exc).__name__}: {exc}",
        )
