"""Media-style restyle of an image that already exists.

Model: prunaai/p-image-edit, no fallback (MODEL_ROUTES["restyle_image"]).

This lane exists for one product flow: the operator changes the project's media
style after media has already rendered. Everything the project has drawn is
converted rather than re-generated, which is a tenth of the cost of re-rendering
the frame lane and — more importantly — keeps the composition, blocking and
identity the operator already approved.

What it is NOT: a generation lane. It never invents an image, never takes
conditioning references, and never runs when the source is missing. A restyle
whose source is absent is a failure, not a prompt-only render, because a
prompt-only render would silently replace an approved picture with a new one.

@AI_STATUS:COMPLETE
"""

from __future__ import annotations

import logging
import time
from contextlib import suppress
from pathlib import Path

from PIL import Image

from pipeline.media_style import restyle_prompt

from .base import BaseHandler, classify_replicate_error
from .models import RestyleImageInput, RestyleImageOutput

try:
    from observability.api_call_logger import generation_ledger
except Exception:  # noqa: BLE001 - ledger capture is optional observability
    from contextlib import contextmanager

    @contextmanager
    def generation_ledger(**_kwargs):  # type: ignore[misc]
        yield


logger = logging.getLogger("pipeline.handlers.restyle_image")


def _normalize_png_output(path: Path) -> None:
    """Ensure the saved bytes match the .png contract (p-image family emits JPG)."""
    temp_path = path.with_name(f"{path.stem}.restyle.tmp")
    with Image.open(path) as image:
        image.save(temp_path, format="PNG")
    temp_path.replace(path)


class RestyleImageHandler(BaseHandler):
    """Convert one rendered image to a different media style."""

    handler_name = "restyle_image"

    async def generate(self, inp: RestyleImageInput) -> RestyleImageOutput:
        t0 = time.monotonic()
        source = Path(inp.source_path)
        if not source.is_file():
            # Hard failure by design — see the module docstring. The caller
            # (the restyle job) counts this asset as unconverted and leaves the
            # branch copy in place, so nothing is lost and nothing is billed.
            return RestyleImageOutput(
                success=False,
                asset_id=inp.asset_id,
                source_path=source,
                error=f"restyle source missing: {source}",
                error_detail={
                    "error": "source_missing",
                    "failure_type": "INPUT_ERROR",
                },
                elapsed_s=time.monotonic() - t0,
            )

        style = str(inp.media_style_prefix or "").strip()
        if not style:
            # Without a target style the edit instruction reduces to "convert
            # this to nothing", which p-image-edit answers by redrawing freely.
            return RestyleImageOutput(
                success=False,
                asset_id=inp.asset_id,
                source_path=source,
                error="restyle requires a resolved media style prefix",
                error_detail={
                    "error": "missing_style_prefix",
                    "failure_type": "INPUT_ERROR",
                },
                elapsed_s=time.monotonic() - t0,
            )

        output_path = Path(inp.output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            source_uri = await self.upload_to_replicate(source)
        except Exception as exc:  # noqa: BLE001 - upload failure is the whole call
            return RestyleImageOutput(
                success=False,
                asset_id=inp.asset_id,
                source_path=source,
                error=f"restyle source upload failed: {exc}",
                elapsed_s=time.monotonic() - t0,
            )

        prompt = restyle_prompt(style)
        # aspect_ratio is deliberately absent: p-image-edit defaults to
        # "match_input_image", and the source's proportions are part of what a
        # restyle must not change.
        pred_input: dict = {"prompt": prompt, "image_input": [source_uri]}
        if inp.seed is not None:
            pred_input["seed"] = inp.seed

        request_headers = self._build_request_headers(
            run_id=inp.run_id or "",
            phase=inp.phase,
            asset_id=inp.asset_id,
        )

        try:
            with generation_ledger(
                input_assets=[
                    {
                        "position": 1,
                        "label": source.stem,
                        "kind": f"restyle_source:{inp.asset_kind or 'image'}",
                        "source": str(source),
                    }
                ],
                prompt_text=prompt,
                output_asset_path=str(output_path),
            ):
                prediction, model_used = await self._run_model_chain(
                    self.handler_name,
                    pred_input,
                    extra_headers=request_headers,
                    generation_metadata={
                        "asset_kind": inp.asset_kind or "restyle",
                        "generation_stage": "restyle",
                        "asset_id": inp.asset_id,
                        "output_asset_path": str(output_path),
                        "media_style": inp.media_style,
                    },
                )
        except Exception as exc:  # noqa: BLE001 - surfaced to the job, per asset
            return RestyleImageOutput(
                success=False,
                asset_id=inp.asset_id,
                source_path=source,
                error=str(exc),
                elapsed_s=time.monotonic() - t0,
            )

        if prediction.get("status") != "succeeded":
            error_msg = prediction.get("error", "Restyle failed")
            return RestyleImageOutput(
                success=False,
                asset_id=inp.asset_id,
                source_path=source,
                model_used=model_used,
                error=error_msg,
                error_detail=classify_replicate_error(error_msg),
                elapsed_s=time.monotonic() - t0,
            )

        output_url = self.extract_output_url(prediction)
        if not output_url:
            return RestyleImageOutput(
                success=False,
                asset_id=inp.asset_id,
                source_path=source,
                model_used=model_used,
                error="No output URL in prediction response",
                elapsed_s=time.monotonic() - t0,
            )

        await self.download_output(output_url, output_path)
        # The p-image family always emits JPG bytes, and every consumer of these
        # paths (checkpoint exists() skips, the asset registry, the studio) was
        # written against the .png contract the original render satisfied.
        if output_path.suffix.lower() == ".png":
            try:
                _normalize_png_output(output_path)
            except Exception as exc:  # noqa: BLE001
                with suppress(OSError):
                    output_path.unlink()
                return RestyleImageOutput(
                    success=False,
                    asset_id=inp.asset_id,
                    source_path=source,
                    model_used=model_used,
                    error=f"PNG normalization failed: {exc}",
                    elapsed_s=time.monotonic() - t0,
                )

        logger.info(
            "restyled %s (%s) via %s",
            inp.asset_id or output_path.name,
            inp.asset_kind or "image",
            model_used,
        )
        return RestyleImageOutput(
            success=True,
            asset_id=inp.asset_id,
            image_path=output_path,
            source_path=source,
            model_used=model_used,
            elapsed_s=time.monotonic() - t0,
        )
