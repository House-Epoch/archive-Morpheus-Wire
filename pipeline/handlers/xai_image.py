"""
Direct xAI image handler.

Provides a standalone path for Grok Imagine image generation/editing so
Replicate nano-banana failures can exhaust into a separate provider instead
of embedding xAI request logic inside the Banana fallback chain.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import os
import time
from pathlib import Path
from typing import Any

import httpx

from pipeline.llm.xai_client import XAI_BASE_URL

from .base import BaseHandler, _tail_text, _trace_fields
from .models import XAIImageInput, XAIImageOutput
from .reference_pack import build_xai_rescue_sheet

try:
    from observability.api_call_logger import generation_ledger
except Exception:  # noqa: BLE001 - ledger capture is optional observability
    from contextlib import contextmanager

    @contextmanager
    def generation_ledger(**_kwargs):  # type: ignore[misc]
        yield

logger = logging.getLogger("pipeline.handlers.xai_image")

DEFAULT_XAI_IMAGE_MODEL = "grok-imagine-image-pro"

try:  # pragma: no cover - optional in local dev
    from core.usage_tracking import get_current_context, get_usage_tracker
except Exception:  # noqa: BLE001
    get_current_context = None  # type: ignore[assignment]
    get_usage_tracker = None  # type: ignore[assignment]


def _default_xai_image_model() -> str:
    return (
        os.getenv("MORPHEUSWIRE_XAI_IMAGE_MODEL")
        or os.getenv("MORPHEUSWIRE_XAI_IMAGE_RESCUE_MODEL")
        or DEFAULT_XAI_IMAGE_MODEL
    ).strip()


def _normalize_xai_resolution(resolution: str | None) -> str:
    value = str(resolution or "").strip().lower()
    return "2k" if value in {"2k", "4k", "2048", "4096"} else "1k"


def _normalize_xai_aspect_ratio(aspect_ratio: str | None) -> str:
    value = str(aspect_ratio or "").strip().lower()
    mapped = {
        "landscape_16_9": "16:9",
        "landscape_4_3": "4:3",
        "landscape_3_2": "3:2",
        "portrait_9_16": "9:16",
        "portrait_3_4": "3:4",
        "portrait_2_3": "2:3",
        "square": "1:1",
        "square_hd": "1:1",
    }.get(value)
    if mapped:
        return mapped
    return value if ":" in value and value != "auto" else "16:9"


def _extract_response_image(response: dict[str, Any]) -> tuple[str | None, str | None]:
    data = response.get("data") or []
    if not isinstance(data, list) or not data:
        return None, None
    item = data[0]
    if not isinstance(item, dict):
        return None, None
    return item.get("b64_json"), item.get("url")


class XAIImageHandler(BaseHandler):
    """Generate or edit a still image through xAI's native image API."""

    handler_name = "xai_image"

    async def generate(self, inp: XAIImageInput) -> XAIImageOutput:
        t0 = time.monotonic()
        model = (inp.model or _default_xai_image_model()).strip()
        if not self.xai_key:
            return XAIImageOutput(
                success=False,
                model_used=model,
                error="XAI_API_KEY environment variable is required for xAI image generation",
                elapsed_s=time.monotonic() - t0,
            )

        output_path = inp.output_path
        output_path.parent.mkdir(parents=True, exist_ok=True)
        existing_refs = [path for path in inp.reference_images if path.exists()]
        request_headers = self._build_request_headers(
            run_id=inp.run_id or "",
            phase=inp.phase,
            frame_id=inp.frame_id,
            asset_id=inp.asset_id,
        )

        try:
            if existing_refs:
                response, endpoint, billed_ref_count = await self._edit_with_reference_sheet(
                    inp=inp,
                    model=model,
                    existing_refs=existing_refs,
                    extra_headers=request_headers,
                    output_path=output_path,
                )
            else:
                response, endpoint, billed_ref_count = await self._generate_from_text(
                    inp=inp,
                    model=model,
                    extra_headers=request_headers,
                )

            wrote = await self._write_response_image(response, output_path)
            if not wrote:
                return XAIImageOutput(
                    success=False,
                    model_used=model,
                    error="xAI image response did not include b64_json or url data",
                    elapsed_s=time.monotonic() - t0,
                    endpoint=endpoint,
                )

            self._track_xai_image_cost(
                model=model,
                response=response,
                endpoint=endpoint,
                prompt=inp.prompt,
                output_path=output_path,
                reference_count=billed_ref_count,
                aspect_ratio=_normalize_xai_aspect_ratio(inp.aspect_ratio),
                resolution=_normalize_xai_resolution(inp.resolution),
                extra_headers=request_headers,
                rescue_reason=inp.rescue_reason,
            )
            return XAIImageOutput(
                success=True,
                model_used=model,
                image_path=output_path,
                elapsed_s=time.monotonic() - t0,
                reference_count=len(existing_refs),
                response_id=str(response.get("id") or "") or None,
                endpoint=endpoint,
            )
        except Exception as exc:
            response = exc.response if isinstance(exc, httpx.HTTPStatusError) else None
            logger.warning(
                "xai_image_generation_failed model=%s status=%s response_bytes=%s response_sha256=%s",
                model,
                response.status_code if response is not None else None,
                len(response.content) if response is not None else 0,
                hashlib.sha256(response.content).hexdigest()
                if response is not None and response.content
                else None,
                exc_info=True,
            )
            return XAIImageOutput(
                success=False,
                model_used=model,
                error=f"{type(exc).__name__}: upstream image generation failed",
                elapsed_s=time.monotonic() - t0,
                error_detail={
                    "error": "Upstream image generation failed.",
                    "failure_type": "XAI_IMAGE_ERROR",
                    "upstream_status": response.status_code if response is not None else None,
                    "response_bytes": len(response.content) if response is not None else 0,
                    "response_sha256": hashlib.sha256(response.content).hexdigest()
                    if response is not None and response.content
                    else None,
                },
            )

    async def _generate_from_text(
        self,
        *,
        inp: XAIImageInput,
        model: str,
        extra_headers: dict[str, str],
    ) -> tuple[dict[str, Any], str, int]:
        payload: dict[str, Any] = {
            "model": model,
            "prompt": inp.prompt,
            "response_format": "b64_json",
            "n": 1,
            "aspect_ratio": _normalize_xai_aspect_ratio(inp.aspect_ratio),
            "resolution": _normalize_xai_resolution(inp.resolution),
        }
        return await self._xai_image_request("/images/generations", payload, extra_headers), "generations", 0

    async def _edit_with_reference_sheet(
        self,
        *,
        inp: XAIImageInput,
        model: str,
        existing_refs: list[Path],
        extra_headers: dict[str, str],
        output_path: Path,
    ) -> tuple[dict[str, Any], str, int]:
        rescue_sheet = build_xai_rescue_sheet(
            pack_dir=output_path.parent / f"{output_path.stem}_xai_rescue_pack",
            reference_images=existing_refs,
        )
        if rescue_sheet is None or not rescue_sheet.exists():
            return await self._generate_from_text(inp=inp, model=model, extra_headers=extra_headers)

        image_uri = await self.upload_to_replicate(rescue_sheet)
        payload: dict[str, Any] = {
            "model": model,
            "prompt": inp.prompt,
            "image": {
                "url": image_uri,
                "type": "image_url",
            },
            "response_format": "b64_json",
            "n": 1,
            "resolution": _normalize_xai_resolution(inp.resolution),
        }
        # xAI documents that single-image edits preserve input aspect ratio;
        # only send aspect_ratio when the caller asked for auto/multi-style
        # behavior. The rescue sheet is already composed at a useful shape.
        if str(inp.aspect_ratio or "").strip().lower() == "auto":
            payload["aspect_ratio"] = "auto"
        # Ledger: the single rescue sheet ships as the only input image; it
        # collapses the original refs, so record which sources it tiled.
        with generation_ledger(
            input_assets=[{
                "position": 1,
                "label": rescue_sheet.stem,
                "kind": "reference_sheet",
                "source": str(rescue_sheet),
                "collapsed_from": [p.stem for p in existing_refs],
            }],
            prompt_text=inp.prompt,
        ):
            return await self._xai_image_request("/images/edits", payload, extra_headers), "edits", 1

    async def _xai_image_request(
        self,
        endpoint: str,
        payload: dict[str, Any],
        extra_headers: dict[str, str],
    ) -> dict[str, Any]:
        try:
            from observability.api_call_logger import record_api_call_async
        except Exception:
            response = await self.client.post(
                f"{XAI_BASE_URL}{endpoint}",
                json=payload,
                headers=self._xai_headers(extra_headers),
            )
        else:
            async with record_api_call_async(
                provider="xai",
                api_name=f"images.{endpoint.rsplit('/', 1)[-1]}",
                method="POST",
                endpoint=endpoint,
                request_payload=payload,
                metadata={
                    "model": payload.get("model"),
                    "handler": self.handler_name,
                    "prompt_text": payload.get("prompt"),
                    **_trace_fields(extra_headers),
                },
            ) as api_call:
                response = await self.client.post(
                    f"{XAI_BASE_URL}{endpoint}",
                    json=payload,
                    headers=self._xai_headers(extra_headers),
                )
                try:
                    response_payload: Any = response.json()
                except Exception:
                    response_payload = {"text": _tail_text(response.text)}
                api_call.set_response(response_payload, status_code=response.status_code)
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else {}

    async def _write_response_image(self, response: dict[str, Any], output_path: Path) -> bool:
        b64_json, url = _extract_response_image(response)
        if b64_json:
            # Temp-file + os.replace so an interrupted write never leaves a
            # truncated image behind the final name (matches the atomic
            # pattern in BaseHandler.download_output).
            output_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = output_path.with_name(f".{output_path.name}.{os.getpid()}.tmp")
            try:
                tmp_path.write_bytes(base64.b64decode(b64_json))
                os.replace(tmp_path, output_path)
            finally:
                if tmp_path.exists():
                    tmp_path.unlink()
            return True
        if isinstance(url, str) and url:
            await self.download_output(url, output_path)
            return True
        return False

    def _track_xai_image_cost(
        self,
        *,
        model: str,
        response: dict[str, Any],
        endpoint: str,
        prompt: str,
        output_path: Path,
        reference_count: int,
        aspect_ratio: str,
        resolution: str,
        extra_headers: dict[str, str],
        rescue_reason: str,
    ) -> None:
        if get_usage_tracker is None:
            return
        tracker = get_usage_tracker()
        if tracker is None:
            return
        context = get_current_context() if get_current_context is not None else None
        project_id = getattr(context, "project_id", None) if context else None
        team_id = getattr(context, "team_id", None) if context else None
        user_id = getattr(context, "user_id", None) if context else None
        if not project_id:
            project_id = os.getenv("MORPHEUSWIRE_CURRENT_PROJECT_ID") or None
        if not user_id:
            user_id = (
                os.getenv("MORPHEUSWIRE_CURRENT_USER_ID")
                or os.getenv("MORPHEUSWIRE_OWNER_USER_ID")
                or None
            )
        if not team_id:
            team_id = os.getenv("MORPHEUSWIRE_CURRENT_TEAM_ID") or None
        trace = _trace_fields(extra_headers)
        metadata: dict[str, Any] = {
            "handler": self.handler_name,
            "media_generation": True,
            "generation_kind": "image",
            "asset_kind": "xai_image",
            "endpoint": endpoint,
            "response_id": str(response.get("id") or "") or None,
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "reference_count": reference_count,
            "reference_image_count": reference_count,
            "request_input_chars": len(prompt or ""),
            "request_prompt_chars": len(prompt or ""),
            "output_asset_path": "/".join(output_path.parts[-3:]),
            "rescue_reason": rescue_reason or None,
        }
        metadata.update({key: value for key, value in trace.items() if value})
        usage = response.get("usage") if isinstance(response, dict) else None
        raw_ticks = usage.get("cost_in_usd_ticks") if isinstance(usage, dict) else None
        try:
            provider_ticks = max(0, int(raw_ticks)) if raw_ticks is not None else None
        except (TypeError, ValueError):
            provider_ticks = None
        provider_cost = (
            provider_ticks / 10_000_000_000.0 if provider_ticks is not None else None
        )
        metadata["provider_reported_cost_usd"] = provider_cost
        metadata["provider_cost_ticks"] = provider_ticks
        metadata["cost_source"] = (
            "provider_reported" if provider_cost is not None else "rate_card_estimate"
        )
        try:
            coro = tracker.record_flat_rate_call(
                provider="xai",
                model=model,
                project_id=project_id,
                team_id=team_id,
                user_id=user_id,
                request_kind="image",
                per_call_multiplier=1.0,
                metadata=metadata,
                provider_reported_cost_usd=provider_cost,
                provider_cost_ticks=provider_ticks,
            )
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(coro)
            except RuntimeError:
                from core.usage_tracking import _submit_coroutine  # noqa: WPS433

                _submit_coroutine(coro)
        except Exception:
            pass

    def _make_error_output(self, inp: XAIImageInput, exc: Exception) -> XAIImageOutput:
        return XAIImageOutput(
            success=False,
            image_path=getattr(inp, "output_path", None),
            error=f"{type(exc).__name__}: {exc}",
        )
