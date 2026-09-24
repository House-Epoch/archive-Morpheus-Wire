"""
Frame Handler — Generate composed frame images at 4K.

Model chain: google/nano-banana-2-lite -> fallback google/nano-banana-pro.
Aspect: 16:9 | Resolution: 4K.
Reference images: ALL cast/prop/location reference images relevant to the
frame.
Capacity rescue: On transient 4K failure, downshift to 2K + allow_fallback.
Output: frames/composed/{frame_id}_gen.png

@AI_STATUS:COMPLETE
@AI_DEPENDS: handlers/base.py:BaseHandler
@AI_DEPENDS: handlers/models.py:FrameInput,FrameOutput
@AI_WARN: 4K generation on nano-banana-pro costs $0.30/image (2x the 2K
    price). Capacity rescue downgrades to 2K — the downshifted flag in
    FrameOutput signals this happened so callers can decide to retry later.
"""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from media.paths import frame_image_path

from ._placeholders import (
    ensure_local_placeholder_asset,
    log_missing_reference,
)
from .base import BaseHandler, classify_replicate_error
from .replicate_recovery import ProviderOutcomeUncertain
from .models import (
    COMIC_PAGE_MODEL,
    COMIC_PAGE_REFERENCE_MODE,
    COMIC_PAGE_ROUTE,
    RESOLUTION_SPECS,
    FrameInput,
    FrameOutput,
)
from .reference_pack import (
    LOCATION_MAX_SLOTS,
    build_reference_pack,
    input_asset_manifest,
    prompt_image_retry_threshold,
)

try:
    from observability.api_call_logger import generation_ledger
except Exception:  # noqa: BLE001 - ledger capture is optional observability
    from contextlib import contextmanager

    @contextmanager
    def generation_ledger(**_kwargs):  # type: ignore[misc]
        yield

logger = logging.getLogger("pipeline.handlers.frame")


LOCAL_FRAME_RENDER_SIZES = {
    ("16:9", "4K"): (3840, 2160),
    ("16:9", "2K"): (2048, 1152),
    # Comic pages render portrait; without an entry the local sentinel path
    # would silently fall back to a landscape frame size. 2:3 is the page shape
    # (RESOLUTION_SPECS "comic_page" — the portrait GPT Image 2 offers); 3:4
    # stays for pages drawn before that route changed, and 9:16 for any caller
    # still asking for the taller portrait.
    ("2:3", "4K"): (2560, 3840),
    ("2:3", "2K"): (1536, 2304),
    ("3:4", "4K"): (2880, 3840),
    ("3:4", "2K"): (1536, 2048),
    ("9:16", "4K"): (2160, 3840),
    ("9:16", "2K"): (1152, 2048),
}


# Sentinel directives that route a frame to local (non-model) rendering.
# Matching is ANCHORED to the start of the stripped prompt: a substring match
# anywhere in the prompt meant any authored prompt merely *quoting* one of
# these phrases (e.g. shot notes mentioning "a white loading spinner centered
# on pure black") silently shipped a locally drawn frame instead of a
# generated one. Callers that want local rendering must lead the prompt with
# the sentinel phrase.
_LOCAL_FRAME_SENTINELS: tuple[tuple[str, str], ...] = (
    ("output clean pure black only", "pure_black"),
    ("white loading spinner centered on pure black", "loading_wheel"),
    ("authored title-card insert", "title_card"),
)


def _local_frame_mode(prompt: str) -> str | None:
    lowered = (prompt or "").strip().lower()
    for sentinel, mode in _LOCAL_FRAME_SENTINELS:
        if lowered.startswith(sentinel):
            return mode
    return None


def _frame_dimensions(aspect_ratio: str | None, resolution: str | None) -> tuple[int, int]:
    return LOCAL_FRAME_RENDER_SIZES.get((aspect_ratio or "16:9", resolution or "4K"), (3840, 2160))


def _load_title_font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size=size)
    except Exception:
        return ImageFont.load_default()


def _extract_title_text(prompt: str) -> str:
    matches = [m.strip() for m in re.findall(r"[\"']([^\"']{3,160})[\"']", prompt)]
    if matches:
        return max(matches, key=len)
    for line in prompt.splitlines():
        cleaned = line.strip().strip("-").strip()
        if not cleaned:
            continue
        if cleaned.upper() == cleaned and any(ch.isalpha() for ch in cleaned):
            return cleaned
    return "TITLE CARD"


def _render_local_special_frame(prompt: str, output_path: Path, aspect_ratio: str, resolution: str) -> str | None:
    mode = _local_frame_mode(prompt)
    if mode is None:
        return None

    width, height = _frame_dimensions(aspect_ratio, resolution)
    image = Image.new("RGB", (width, height), "black")
    draw = ImageDraw.Draw(image)
    cx, cy = width // 2, height // 2

    if mode == "loading_wheel":
        radius = min(width, height) // 10
        ring_width = max(16, width // 120)
        bbox = (cx - radius, cy - radius, cx + radius, cy + radius)
        draw.arc(bbox, start=20, end=320, fill="white", width=ring_width)
        image.save(output_path)
        return "local/loading_wheel"

    if mode == "title_card":
        title = _extract_title_text(prompt)
        font = _load_title_font(max(64, width // 18))
        glow_font = _load_title_font(max(72, width // 17))
        text_bbox = draw.multiline_textbbox((0, 0), title, font=font, spacing=12, align="center")
        text_w = text_bbox[2] - text_bbox[0]
        text_h = text_bbox[3] - text_bbox[1]
        x = (width - text_w) / 2
        y = (height - text_h) / 2
        glow_color = (255, 110, 32)
        for dx, dy in ((-6, 0), (6, 0), (0, -6), (0, 6)):
            draw.multiline_text((x + dx, y + dy), title, font=glow_font, fill=glow_color, align="center", spacing=12)
        draw.multiline_text((x, y), title, font=font, fill="white", align="center", spacing=12)
        image.save(output_path)
        return "local/title_card"

    image.save(output_path)
    return "local/pure_black"


def _should_retry_with_prompt_image(prompt: str, detail: dict[str, object]) -> bool:
    if len(prompt) < prompt_image_retry_threshold():
        return False
    return str(detail.get("failure_type", "")) in {"UPSTREAM_TRANSIENT", "MODEL_ERROR", "TIMEOUT"}


def _record_ref_provenance(inp: FrameInput, pack, *, stage: str) -> None:
    """API-boundary interceptor: record exactly which reference images shipped
    with this frame request (sha256 + source paths, in send order) so a harness
    can assert the attached location image IS the solved cardinal variant.
    Fail-safe: never raises into generation."""
    try:
        from observability.continuity_report import CP_FRAME_IMAGE_REFS, record_contact

        prov = list(getattr(pack, "provenance", None) or [])
        shipped = [e for e in prov if e.get("packed")]
        location_entries = [e for e in shipped if e.get("bucket") == "location"]
        record_contact(
            CP_FRAME_IMAGE_REFS,
            frame_id=inp.frame_id,
            source="mechanical",
            report_dir=Path(inp.output_dir) / "logs",
            stage=stage,
            count=len(shipped),
            location_ref_count=len(location_entries),
            refs=prov,
        )
    except Exception:  # noqa: BLE001 - observability never breaks the run
        pass


def _assert_location_ref_strict(inp: FrameInput, pack) -> None:
    """Harness assertion at the API boundary (MORPHEUSWIRE_DIRECTIONAL_STRICT):
    at least one and at most LOCATION_MAX_SLOTS location references must ship
    (the pack already caps at the upper bound; checking it is defensive), and
    NONE may be the raw grid composite/primary from ``locations/primary/``.
    Mirrors the resolver-side strict raise — this is the second net at the
    point of send. Page-composition packs are exempt: a composed comic page
    has no location plate contract (panel frames carry the sets)."""
    import os

    if getattr(inp, "reference_mode", "frame") == "page_panels":
        return
    if os.getenv("MORPHEUSWIRE_DIRECTIONAL_STRICT", "").strip().lower() not in {
        "1", "true", "yes", "on",
    }:
        return
    prov = list(getattr(pack, "provenance", None) or [])
    location_entries = [
        e for e in prov if e.get("bucket") == "location" and e.get("packed")
    ]
    if not 1 <= len(location_entries) <= LOCATION_MAX_SLOTS:
        raise RuntimeError(
            f"frame {inp.frame_id}: strict directional check — expected 1 to "
            f"{LOCATION_MAX_SLOTS} location references in the request, got "
            f"{len(location_entries)}"
        )
    for entry in location_entries:
        src = str((entry.get("sources") or [""])[0]).replace("\\", "/")
        if "/locations/primary/" in src:
            raise RuntimeError(
                f"frame {inp.frame_id}: strict directional check — location reference "
                f"resolves to the raw primary/grid composite ({src}), not a cardinal "
                "variant cell"
            )


def _assert_cast_ref_strict(inp: FrameInput, pack) -> None:
    """Harness assertion at the API boundary (MORPHEUSWIRE_DIRECTIONAL_STRICT):
    every cast reference the resolver handed us must actually ship.

    The pack refuses cast references that are not state images (identity
    composites are Phase 4 source assets). A resolver that falls back to one
    therefore produces a frame with NO cast identity reference, which the model
    answers by inventing a face — the failure this guard exists to make loud.
    Page-composition packs are exempt: panel artwork carries cast continuity
    and composites ship there by design."""
    import os

    if getattr(inp, "reference_mode", "frame") == "page_panels":
        return
    if os.getenv("MORPHEUSWIRE_DIRECTIONAL_STRICT", "").strip().lower() not in {
        "1", "true", "yes", "on",
    }:
        return
    dropped = [
        e
        for e in (getattr(pack, "provenance", None) or [])
        if e.get("bucket") == "cast" and not e.get("packed")
    ]
    sources = [str(s) for entry in dropped for s in (entry.get("sources") or [])]
    if sources:
        raise RuntimeError(
            f"frame {inp.frame_id}: strict cast check — {len(sources)} cast "
            f"reference(s) refused by the state-image contract and shipped no "
            f"identity image ({', '.join(sources)}); expected a cast/variants/ "
            "or cast/states/ plate"
        )


class FrameHandler(BaseHandler):
    """
    Generate composed frame images with reference-guided generation.

    Pipeline:
    1. Upload all reference images (cast + prop + location)
    2. Generate at 16:9 1K via nano-banana-2-lite (fallback: pro)
    3. On transient 4K failure: capacity rescue — 2K + allow_fallback_model

    A comic page renders through this handler too (``reference_mode`` is
    ``page_panels``) but on the ``comic_page`` route: 2:3 at GPT Image 2's top
    quality tier, not 16:9 1K on the lite tier.

    The page lane is provider-locked. Its route carries no fallback, and the
    two rescue paths that reach around the model chain -- capacity rescue
    (nano-banana-pro) and the Grok Imagine rescue -- are refused for it. A page
    GPT Image 2 will not draw is a failed page, reported as one; it is never
    quietly drawn by something else.
    """

    handler_name = "frame"

    async def generate(self, inp: FrameInput) -> FrameOutput:
        t0 = time.monotonic()
        # A comic page is not a frame: it is the deliverable itself, drawn at
        # print proportions and the highest tier, and nothing downstream
        # conditions on it (which is what caps frames at 1K).
        #
        # ONE route name for both lookups. The resolution spec branched here
        # and the model chain did not, so a page was drawn at page
        # proportions and 4K -- and on
        # nano-banana-2-lite, the cheap tier the frame lane uses because frames
        # are conditioning images. A page is the only output a reader looks at
        # directly; it is the last thing that should ride the economy model.
        page_lane = inp.reference_mode == COMIC_PAGE_REFERENCE_MODE
        route_name = COMIC_PAGE_ROUTE if page_lane else self.handler_name
        spec = RESOLUTION_SPECS[route_name]

        # Build output path
        output_path = inp.output_dir / frame_image_path(inp.frame_id, f".{inp.output_format}")
        output_path.parent.mkdir(parents=True, exist_ok=True)

        local_model_used = _render_local_special_frame(
            inp.prompt,
            output_path,
            spec.aspect_ratio or "16:9",
            spec.resolution or "4K",
        )
        if local_model_used:
            return FrameOutput(
                success=True,
                frame_id=inp.frame_id,
                image_path=output_path,
                model_used=local_model_used,
                resolution=spec.resolution or "4K",
                downshifted=False,
                elapsed_s=time.monotonic() - t0,
                refs_used=[str(p) for p in inp.reference_images if p.exists()],
            )

        # Collect reference images (cast, location, props, previous frame).
        # Pillar 1.2 B — missing references are routed through the universal
        # placeholder helper: we log the drop structurally (with the frame_id
        # and expected path) instead of silently swallowing the absence. We
        # still drop them from the pack because injecting a placeholder image
        # into a reference bundle would confuse the generator.
        ref_paths: list[Path] = []
        for p in inp.reference_images:
            if p.exists():
                ref_paths.append(p)
            else:
                log_missing_reference(
                    "reference",
                    p,
                    reason="reference_image_absent",
                    extra_meta={"frame_id": inp.frame_id, "run_id": inp.run_id or ""},
                )

        packed_refs = build_reference_pack(
            pack_dir=inp.output_dir / "frames" / "ref_packs" / inp.frame_id,
            prompt_text=inp.prompt,
            reference_images=[p for p in inp.reference_images if p.exists()],
            prompt_sheet_nodes_text=inp.prompt_sheet_nodes_text,
            reference_mode=inp.reference_mode,
            sequential_refs=[p for p in inp.sequential_reference_images if p.exists()],
        )
        upload_paths: list[Path] = list(packed_refs.reference_images)
        _assert_location_ref_strict(inp, packed_refs)
        _assert_cast_ref_strict(inp, packed_refs)
        _record_ref_provenance(inp, packed_refs, stage="initial")

        # Upload references as data URIs
        image_uris: list[str] = []
        if upload_paths:
            image_uris = await self.upload_many(upload_paths)
            logger.info(
                "Uploaded %d reference images for frame %s",
                len(image_uris),
                inp.frame_id,
            )

        # Build prediction input
        full_prompt_input: dict = {
            "prompt": packed_refs.prompt_text,
            "aspect_ratio": spec.aspect_ratio,  # "16:9"
            "resolution": spec.resolution,  # "4K"
            "output_format": inp.output_format,
        }
        # GPT Image 2 has no `resolution`; it has a quality tier, and the comic
        # page lane asks for the top one. Sent only when the route declares it,
        # and dropped again for any model that does not take it — a stray input
        # key is a rejected prediction, not an ignored one.
        if spec.quality:
            full_prompt_input["quality"] = spec.quality
        pred_input: dict = dict(full_prompt_input)
        if image_uris:
            pred_input["image_input"] = image_uris
        if inp.seed is not None:
            full_prompt_input["seed"] = inp.seed
            pred_input["seed"] = inp.seed
        request_headers = self._build_request_headers(
            run_id=inp.run_id or "",
            phase=inp.phase,
            frame_id=inp.frame_id,
        )

        # Run model chain: nano-banana-2-lite -> nano-banana-pro
        downshifted = False
        rescue_resolution: str | None = None
        model_used = ""

        # Generation ledger for the admin Debug View: ordered input images
        # exactly as packed/sent + the assembled prompt + the output path.
        # Updated whenever a retry re-packs the references.
        rel_output_path = str(output_path.relative_to(inp.output_dir))
        ledger_assets = input_asset_manifest(packed_refs.provenance)
        ledger_prompt = packed_refs.prompt_text

        try:
            with generation_ledger(
                input_assets=ledger_assets,
                prompt_text=ledger_prompt,
                output_asset_path=rel_output_path,
            ):
                prediction, model_used = await self._run_model_chain(
                    route_name,
                    pred_input,
                    extra_headers=request_headers,
                    generation_metadata={
                        "asset_kind": "composed_frame",
                        "output_asset_path": rel_output_path,
                        "raw_reference_image_count": len(ref_paths),
                        "packed_reference_image_count": len(upload_paths),
                        "prompt_sheet_nodes_chars": len(inp.prompt_sheet_nodes_text or ""),
                    },
                )
        except ProviderOutcomeUncertain:
            raise
        except Exception as exc:
            return FrameOutput(
                success=False,
                frame_id=inp.frame_id,
                error=str(exc),
                elapsed_s=time.monotonic() - t0,
            )

        # ── 4K capacity rescue ─────────────────────────────────
        if prediction.get("status") != "succeeded":
            error_msg = prediction.get("error", "")
            logs = prediction.get("logs", "")
            detail = classify_replicate_error(error_msg, logs)

            if _should_retry_with_prompt_image(inp.prompt, detail):
                logger.info(
                    "Retrying frame %s with prompt-sheet overflow image (%d chars -> split)",
                    inp.frame_id,
                    len(inp.prompt),
                )
                retry_pack = build_reference_pack(
                    pack_dir=inp.output_dir / "frames" / "ref_packs" / f"{inp.frame_id}_prompt_image",
                    prompt_text=inp.prompt,
                    reference_images=[p for p in inp.reference_images if p.exists()],
                    prompt_sheet_nodes_text=inp.prompt_sheet_nodes_text,
                    include_prompt_image=True,
                    reference_mode=inp.reference_mode,
                    sequential_refs=[p for p in inp.sequential_reference_images if p.exists()],
                )
                retry_upload_paths: list[Path] = list(retry_pack.reference_images)
                _record_ref_provenance(inp, retry_pack, stage="prompt_sheet_overflow_retry")
                retry_image_uris = await self.upload_many(retry_upload_paths) if retry_upload_paths else []
                retry_input = dict(full_prompt_input)
                retry_input["prompt"] = retry_pack.prompt_text
                if retry_image_uris:
                    retry_input["image_input"] = retry_image_uris
                ledger_assets = input_asset_manifest(retry_pack.provenance)
                ledger_prompt = retry_pack.prompt_text
                with generation_ledger(
                    input_assets=ledger_assets,
                    prompt_text=ledger_prompt,
                    output_asset_path=rel_output_path,
                ):
                    prediction, model_used = await self._run_model_chain(
                        route_name,
                        retry_input,
                        extra_headers=request_headers,
                        generation_metadata={
                            "asset_kind": "composed_frame",
                            "generation_stage": "prompt_sheet_overflow_retry",
                            "output_asset_path": rel_output_path,
                            "raw_reference_image_count": len(ref_paths),
                            "packed_reference_image_count": len(retry_upload_paths),
                            "prompt_sheet_nodes_chars": len(inp.prompt_sheet_nodes_text or ""),
                        },
                    )
                pred_input = retry_input
                upload_paths = retry_upload_paths
                error_msg = prediction.get("error", "")
                logs = prediction.get("logs", "")
                detail = classify_replicate_error(error_msg, logs)

            # Both rescues below render on a DIFFERENT model than the route
            # asked for -- that is the point of them, and it is exactly what
            # the page lock forbids. The chain itself is already empty for
            # pages; leaving the rescues in would have reached around it.
            if page_lane:
                logger.warning(
                    "Page %s failed on %s (%s); the provider lock refuses the "
                    "capacity and Grok rescues, so this page fails",
                    inp.frame_id,
                    COMIC_PAGE_MODEL,
                    detail["failure_type"],
                )
            elif detail["failure_type"] == "UPSTREAM_TRANSIENT":
                has_downshift = (
                    (spec.resolution or "").upper() in BaseHandler._CAPACITY_RESCUE_DOWNSHIFTS
                )
                logger.info(
                    "Chain failed at %s for %s — attempting capacity rescue (allow_fallback%s)",
                    spec.resolution or "default",
                    inp.frame_id,
                    " + downshift" if has_downshift else "",
                )
                with generation_ledger(
                    input_assets=ledger_assets,
                    prompt_text=ledger_prompt,
                    output_asset_path=rel_output_path,
                ):
                    rescue = await self._try_capacity_rescue(
                        pred_input,
                        extra_headers=request_headers,
                        generation_metadata={
                            "asset_kind": "composed_frame",
                            "generation_stage": "capacity_rescue",
                            "output_asset_path": rel_output_path,
                            "raw_reference_image_count": len(ref_paths),
                            "packed_reference_image_count": len(upload_paths),
                            "prompt_sheet_nodes_chars": len(inp.prompt_sheet_nodes_text or ""),
                        },
                    )
                if rescue:
                    prediction, model_used, rescue_resolution = rescue
                    downshifted = bool(rescue_resolution) and (
                        rescue_resolution != (spec.resolution or "").upper()
                    )
                    logger.info(
                        "Capacity rescue succeeded for %s at %s via %s",
                        inp.frame_id,
                        rescue_resolution or spec.resolution or "default",
                        model_used,
                    )

            if not page_lane and prediction.get("status") != "succeeded":
                xai_rescue = await self._try_xai_image_rescue(
                    full_prompt_input,
                    reference_paths=ref_paths,
                    output_path=output_path,
                    error_detail=detail,
                    sensitive_context=inp.sensitive_context,
                    extra_headers=request_headers,
                )
                if xai_rescue:
                    prediction, model_used = xai_rescue
                    downshifted = (spec.resolution or "").upper() == "4K"
                    logger.info(
                        "Grok Imagine rescue succeeded for %s via %s",
                        inp.frame_id,
                        model_used,
                    )

        # ── Handle final failure ───────────────────────────────
        if prediction.get("status") != "succeeded":
            error_msg = prediction.get("error", "Generation failed")
            logs = prediction.get("logs", "")
            # Pillar 1.2 B — if every upstream branch failed, the caller may
            # still need a local file to proceed (e.g. the composer expects a
            # frame on disk). We emit a distinct placeholder here so the
            # downstream pipeline gets a visibly-wrong-but-structurally-valid
            # PNG instead of dereferencing a non-existent path.
            if getattr(inp, "emit_placeholder_on_failure", False):
                ensure_local_placeholder_asset(
                    "frame",
                    output_path,
                    reason=str(error_msg)[:120] or "generation_failed",
                    extra_meta={
                        "frame_id": inp.frame_id,
                        "run_id": inp.run_id or "",
                        "model_used": model_used,
                    },
                )
            return FrameOutput(
                success=False,
                frame_id=inp.frame_id,
                model_used=model_used,
                error=error_msg,
                error_detail=classify_replicate_error(error_msg, logs),
                elapsed_s=time.monotonic() - t0,
            )

        # Download output
        local_output_path = prediction.get("local_output_path")
        if local_output_path:
            output_path = Path(local_output_path)
        else:
            output_url = self.extract_output_url(prediction)
            if not output_url:
                return FrameOutput(
                    success=False,
                    frame_id=inp.frame_id,
                    model_used=model_used,
                    error="No output URL in prediction response",
                    elapsed_s=time.monotonic() - t0,
                )
            await self.download_output(output_url, output_path)

        if downshifted and rescue_resolution:
            actual_res = rescue_resolution
        elif downshifted:
            # xAI rescue path — resolution tier is the xAI handler's, not a
            # known nano-banana tier; report the next tier down from spec.
            actual_res = "2K"
        else:
            actual_res = spec.resolution or "4K"
        logger.info(
            "Frame %s generated at %s %s via %s%s",
            inp.frame_id,
            spec.aspect_ratio,
            actual_res,
            model_used,
            " (downshifted)" if downshifted else "",
        )

        refs_used = [str(p) for p in upload_paths]

        return FrameOutput(
            success=True,
            frame_id=inp.frame_id,
            image_path=output_path,
            model_used=model_used,
            resolution=actual_res,
            downshifted=downshifted,
            elapsed_s=time.monotonic() - t0,
            refs_used=refs_used,
        )

    def _make_error_output(self, inp: FrameInput, exc: Exception) -> FrameOutput:
        """Return a typed error output for batch failure isolation."""
        return FrameOutput(
            success=False,
            frame_id=getattr(inp, "frame_id", ""),
            error=f"{type(exc).__name__}: {exc}",
        )
