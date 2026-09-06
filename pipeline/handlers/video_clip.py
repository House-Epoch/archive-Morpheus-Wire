"""
Video Clip Handler — Generate video clips from composed frames.

Model: grok-imagine-video-1.5 on xAI's own API, reference-to-video mode.
Resolution: 480p | Duration: suggested_duration clamped to 1-10 seconds.
Prompt: dialogue text prefixed before the motion/action prompt.
Audio: Grok natively generates synchronised dialogue + ambient audio.
Output: video/clips/{frame_id}.mp4

@AI_STATUS:COMPLETE
@AI_DEPENDS: handlers/base.py:BaseHandler
@AI_DEPENDS: handlers/models.py:VideoClipInput,VideoClipOutput
@AI_WARN: Grok R2V supports 1-10s. Stage 2 authors suggested_duration
    as the direct video duration for the frame's rise/resolve action.
    The prompt MUST start with dialogue text for lip-sync.
@AI_WARN: Every provider prompt starts with the Morpheus mechanical clip
    instruction; dialogue follows it for lip-sync.
@AI_WARN: There is no Replicate fallback here, deliberately. All video goes
    through xAI's API so clips cannot silently render on a second SKU at a
    second price. If you add one back, the cost path must move with it —
    see video_model_provider and pipeline/ensemble/spend._model_provider.
"""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import suppress
from pathlib import Path
from typing import Any

from PIL import Image

from media.paths import frame_video_path, video_input_frame_path
from pipeline.llm.xai_client import XAI_BASE_URL
from pipeline.video_api_audit import file_metadata, write_video_api_input_audit
from pipeline.video_clip_preset import lead_with_video_clip_prefix
from pipeline.whisper_check import quote_dialogue_for_video_request

from .base import (
    POLL_BACKOFF_FACTOR,
    POLL_INITIAL_INTERVAL_S,
    POLL_MAX_ATTEMPTS,
    POLL_MAX_INTERVAL_S,
    POLL_TRANSIENT_ERROR_RETRIES,
    BaseHandler,
    _replicate_cost_shape,
    _tail_text,
    _trace_fields,
    video_input_image_usd,
)
from .models import (
    VideoClipInput,
    VideoClipOutput,
    video_model_for_media_style,
)
from .reference_pack import prompt_overflow_image, prompt_sheet_image

try:
    from observability.api_call_logger import generation_ledger
except Exception:  # noqa: BLE001 - ledger capture is optional observability
    from contextlib import contextmanager

    @contextmanager
    def generation_ledger(**_kwargs):  # type: ignore[misc]
        yield

logger = logging.getLogger("pipeline.handlers.video_clip")

# Duration constraints for Grok R2V.
MIN_DURATION_S = 1
MAX_DURATION_S = 10
VIDEO_INPUT_MAX_WIDTH = 1280
VIDEO_INPUT_MAX_HEIGHT = 720
VIDEO_INPUT_QUALITY = 82
# docs.x.ai, reference-to-video: "A maximum of 7 reference images can be
# provided per request." The same 7 Replicate's proxy of the model accepts —
# this limit is the model's, not either API's, so one pack serves both.
R2V_REFERENCE_IMAGE_LIMIT = 7

# xAI's async video contract (docs.x.ai → Model Capabilities → Video →
# Generation + Reference-to-Video, read 2026-08-05):
#   POST /v1/videos/generations -> {"request_id": ...}
#   GET  /v1/videos/{request_id} -> {"status": ..., "video": {"url": ...}}
XAI_VIDEO_GENERATIONS_PATH = "/videos/generations"
# Documented tiers are 1080p / 720p / 480p, and reference-to-video is capped
# at 720p. 480p is the API's own default and xAI's stated "faster processing"
# tier. It is NOT a saving: the model bills one flat $0.080/sec at every
# resolution, so this trades pixels for turnaround, nothing else.
XAI_VIDEO_RESOLUTION = "480p"
# xAI rejects video prompts longer than 4,096 characters. Enforce the
# provider contract at the final request boundary so every caller (including
# resumed Story Atom checkpoints) gets the same deterministic protection.
XAI_VIDEO_PROMPT_MAX_CHARS = 4096
# Heads the dialogue block, which is the first authored content after the
# mechanical prefix. Kept to one line so it costs nothing against the
# provider prompt limits and never outranks the words themselves.
VIDEO_DIALOGUE_LEAD = (
    "DIALOGUE (spoken aloud on camera, exact words, in this order, lip-synced):"
)
SEEDANCE_VIDEO_RESOLUTION = "480p"
SEEDANCE_VIDEO_PROMPT_MAX_CHARS = 2000
SEEDANCE_MIN_DURATION_S = 4
SEEDANCE_MAX_DURATION_S = 30
SEEDANCE_TRANSIENT_RETRIES = 3
SEEDANCE_TRANSIENT_RETRY_BASE_S = 5.0
XAI_VIDEO_OVERFLOW_NOTICE = (
    "\n\nAdditional instructions continue in the final reference image prompt.png."
)
# Documented statuses: pending / done / expired / failed. Only `done` yields a
# video; `expired` and `failed` are terminal misses. Anything else — including
# a status xAI adds later — means keep polling, because treating an unknown
# status as terminal would abandon clips that are still rendering and still
# billing. `cancelled` is not in the docs and is listed defensively.
XAI_VIDEO_TERMINAL_FAILURE_STATUSES = frozenset({"expired", "failed", "cancelled", "canceled"})


def _xai_video_prompt(prompt: str) -> str:
    """Return a provider-safe prompt without changing valid prompts."""
    encoded = prompt.encode("utf-8")
    if len(encoded) <= XAI_VIDEO_PROMPT_MAX_CHARS:
        return prompt
    logger.warning(
        "xai_video_prompt_truncated original_chars=%s max_chars=%s",
        len(encoded),
        XAI_VIDEO_PROMPT_MAX_CHARS,
    )
    prefix = encoded[: XAI_VIDEO_PROMPT_MAX_CHARS - 3].decode("utf-8", errors="ignore")
    return prefix.rstrip() + "..."


def _split_xai_video_prompt(prompt: str) -> tuple[str, str]:
    """Keep provider text within contract and return lossless image overflow."""
    encoded = prompt.encode("utf-8")
    if len(encoded) <= XAI_VIDEO_PROMPT_MAX_CHARS:
        return prompt, ""
    head_limit = XAI_VIDEO_PROMPT_MAX_CHARS - len(
        XAI_VIDEO_OVERFLOW_NOTICE.encode("utf-8")
    )
    head = encoded[:head_limit].decode("utf-8", errors="ignore")
    return (
        head.rstrip() + XAI_VIDEO_OVERFLOW_NOTICE,
        prompt[len(head):].lstrip(),
    )


def _seedance_video_prompt(prompt: str) -> str:
    """Seedance accepts 2,000 prompt characters; retain a valid UTF-8 lead."""
    encoded = str(prompt or "").encode("utf-8")
    if len(encoded) <= SEEDANCE_VIDEO_PROMPT_MAX_CHARS:
        return str(prompt or "")
    return encoded[: SEEDANCE_VIDEO_PROMPT_MAX_CHARS - 3].decode(
        "utf-8", errors="ignore"
    ).rstrip() + "..."


def _seedance_retryable_failure(body: dict[str, Any]) -> bool:
    """Return whether a terminal prediction miss is safe to resubmit."""
    error = str(body.get("error") or "").lower()
    return any(
        marker in error
        for marker in (
            "service is currently unavailable",
            "service unavailable",
            "high demand",
            "please try again later",
            "(e003)",
        )
    )


def _seedance_audio_copyright_failure(body: dict[str, Any]) -> bool:
    """Whether Seedance rejected only its generated audio track.

    The approved frame and motion direction can be entirely valid while the
    model's stochastic native soundtrack resembles copyrighted audio.  A
    single visual-only retry preserves the authored video request and lets the
    ordinary Morpheus sound/dialogue lanes supply audio later.
    """
    error = str(body.get("error") or "").lower()
    return (
        "output audio" in error
        and "copyright" in error
        and bool(body.get("id"))
    )


def _xai_error_text(body: dict[str, Any]) -> str:
    """Flatten xAI's documented failure object into one line.

    A failed poll returns ``{"error": {"code": ..., "message": ...}}``, not a
    string — `code` is the part worth reading (`invalid_argument` means fix
    the request, `service_unavailable` means retry), so it must not be lost to
    a bare str() of the dict.
    """
    error = body.get("error")
    if isinstance(error, dict):
        code = str(error.get("code") or "").strip()
        message = str(error.get("message") or "").strip()
        return " ".join(part for part in (f"[{code}]" if code else "", message) if part)
    return _tail_text(error or body.get("message") or "")


class XAIVideoError(RuntimeError):
    """A native xAI video request that cannot produce a clip.

    Raised rather than returned so the fallback path catches one exception
    type regardless of whether the submit POST, the polling loop, or the
    terminal status is what went wrong.
    """

# Sections of the assembled motion prompt that are already rendered into
# prompt_sheet_video.png and uploaded as a reference image — sending them
# again as text doubles the payload and pushes Grok r2v into "prediction
# aborted (PA)" territory. The text prompt should carry intent (motion,
# mood, end-of-clip cut) and let the prompt-sheet PNG carry the static
# structured state (positions, facing, props, location detail, camera
# specs, negative constraints).
_SECTIONS_ON_PROMPT_SHEET: set[str] = {
    "POSITION BLOCKS",
    "ACTING",
    "CAMERA",
    "NEGATIVE CONSTRAINTS",
    "CAST",
    "PROPS",
    "LOCATION_BACKGROUND",
    "LOCATION BACKGROUND",
}

import re as _re

_SECTION_RE = _re.compile(r"(?m)^([A-Z][A-Z /_-]+):\n")


def _is_video_conditioning_reference(path: Path) -> bool:
    text = path.as_posix().replace("\\", "/").lstrip("/")
    if "frames/composed/" in text:
        return False
    return any(
        marker in text
        for marker in (
            "cast/composites/",
            "cast/variants/",
            "cast/states/",
            "props/variants/",
            "props/generated/",
            "locations/primary/",
            "locations/variants/",
        )
    )


def _authoritative_reference_input_error(inp: VideoClipInput) -> str:
    """Validate exact package paths without weakening filesystem confinement."""
    if not inp.authoritative_reference_plan:
        return ""
    root = inp.output_dir.resolve()
    candidates = [
        inp.frame_image_path,
        *inp.reference_images,
        *inp.owned_frame_images,
    ]
    for path in dict.fromkeys(path for path in candidates if path is not None):
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(root)
        except (OSError, ValueError):
            return f"authoritative reference escapes project or is not a file: {path}"
        try:
            valid = resolved.is_file() and resolved.stat().st_size > 0
        except OSError:
            valid = False
        if not valid:
            return f"authoritative reference is not a non-empty file: {path}"
    return ""


def _slim_motion_prompt(prompt: str, *, drop_dialogue: bool = False) -> str:
    """Drop sections already rendered onto prompt_sheet_video.png.

    Keeps the lead paragraph (mood/intent) and any sections NOT in
    `_SECTIONS_ON_PROMPT_SHEET`. This typically leaves DIALOGUE (kept
    so r2v can attempt lip-sync) and MOTION (the temporal intent) plus
    the lead. Roughly halves the text-prompt size on a typical frame.
    """
    if not prompt or not prompt.strip():
        return ""
    matches = list(_SECTION_RE.finditer(prompt))
    if not matches:
        return prompt.strip()

    rebuilt: list[str] = []
    lead = prompt[:matches[0].start()].strip()
    if lead:
        rebuilt.append(lead)

    for index, match in enumerate(matches):
        title = match.group(1).strip().upper()
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(prompt)
        body = prompt[start:end].strip()
        if not body:
            continue
        if title in _SECTIONS_ON_PROMPT_SHEET or (drop_dialogue and title == "DIALOGUE"):
            continue
        rebuilt.append(f"{title}:\n{body}")

    return "\n\n".join(chunk for chunk in rebuilt if chunk.strip())


def video_prompt_sheet_overflow(prompt: str) -> str:
    """Return the sections of an assembled video prompt that overflow to the sheet.

    The exact complement of `_slim_motion_prompt`: every section named in
    `_SECTIONS_ON_PROMPT_SHEET` is dropped from the outbound text prompt on
    the assumption it already ships as prompt_sheet_video.png. Callers whose
    prompt assembly produces no separately authored sheet text (the ensemble
    render path) derive `prompt_sheet_video_text` from the assembled prompt
    with this helper so the structured detail survives in the reserved final
    r2v reference slot instead of being silently discarded. Returns "" when
    no section overflows, which omits the sheet slot entirely — matching the
    legacy CLI path when the assembler ships no sheet text.
    """
    if not prompt or not prompt.strip():
        return ""
    matches = list(_SECTION_RE.finditer(prompt))
    rebuilt: list[str] = []
    for index, match in enumerate(matches):
        title = match.group(1).strip().upper()
        if title not in _SECTIONS_ON_PROMPT_SHEET:
            continue
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(prompt)
        body = prompt[start:end].strip()
        if body:
            rebuilt.append(f"{title}:\n{body}")
    return "\n\n".join(rebuilt)


def _strip_prompt_sheet_dialogue_audit(prompt_sheet_text: str) -> str:
    """Remove full authored dialogue from prompt-sheet references.

    The text prompt carries the active dialogue chunk. Leaving the full
    DIALOGUE AUDIT block in the prompt-sheet image gives the video model a
    second, contradictory dialogue target.
    """
    text = str(prompt_sheet_text or "").strip()
    if not text:
        return ""
    matches = list(_SECTION_RE.finditer(text))
    if not matches:
        return text
    rebuilt: list[str] = []
    lead = text[:matches[0].start()].strip()
    if lead:
        rebuilt.append(lead)
    for index, match in enumerate(matches):
        title = match.group(1).strip().upper()
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if not body or title == "DIALOGUE AUDIT":
            continue
        rebuilt.append(f"{title}:\n{body}")
    return "\n\n".join(part for part in rebuilt if part.strip())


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

    # Video predictions legitimately stay in "processing" well past the
    # image-class 540s wall clock (callers such as sw_generate_video and
    # project_tools budget 1800s per request). Disable the wall-clock
    # deadline so only the attempt bound (~29 min) caps polling, matching
    # the pre-watchdog behaviour for video.
    poll_max_wall_s = None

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

    def _normalize_reference_to_16x9(self, source: Path, output_dir: Path, frame_id: str, slot: str) -> Path:
        """Normalize a reference image to 1280×720 16:9 JPEG.

        Replicate r2v returns "Director: unexpected error handling
        prediction (E9243)" when reference images don't match the
        target output canvas. Cast composites are 1:1 square PNGs;
        the prompt sheet is rendered at whatever the renderer chose;
        the composed frame is already 16:9 — but the squares were
        coming through unmodified and tripping E9243.

        Center the source on a black 1280×720 canvas (letterbox /
        pillarbox), preserve aspect, save as JPEG so dimensions and
        format match the prepared composed frame exactly.
        """
        prepared = output_dir / "video" / "ref_packs" / frame_id / f"{slot}.jpg"
        prepared.parent.mkdir(parents=True, exist_ok=True)

        with Image.open(source) as im:
            im = im.convert("RGB")
            # Fit inside 1280×720 preserving aspect, then center on black canvas.
            im.thumbnail((VIDEO_INPUT_MAX_WIDTH, VIDEO_INPUT_MAX_HEIGHT), Image.Resampling.LANCZOS)
            canvas = Image.new("RGB", (VIDEO_INPUT_MAX_WIDTH, VIDEO_INPUT_MAX_HEIGHT), (0, 0, 0))
            offset = (
                (VIDEO_INPUT_MAX_WIDTH - im.width) // 2,
                (VIDEO_INPUT_MAX_HEIGHT - im.height) // 2,
            )
            canvas.paste(im, offset)
            canvas.save(
                prepared,
                format="JPEG",
                quality=VIDEO_INPUT_QUALITY,
                optimize=True,
                progressive=True,
            )

        return prepared

    # ── Native xAI video (reference-to-video) ──────────────────

    @staticmethod
    def xai_video_payload(
        *,
        model: str,
        prompt: str,
        reference_uris: list[str],
        duration: int,
    ) -> dict[str, Any]:
        """The native request body for one reference-to-video clip.

        Deliberately the *reference* mode and not image-to-video: docs.x.ai
        states only one mode may be active per request and that it is chosen
        by which parameters are present, so sending `image_url` alongside
        these would silently select the other mode. Reference mode is what
        this lane wants — it lets the composed frame steer the clip "without
        locking the first frame", which is how a beat can open on movement
        already in progress rather than on a held still.

        `reference_images` takes objects, not bare strings: the SDK's
        `reference_image_urls=[...]` is a convenience that maps onto this.
        Each entry may be an https URL, a base64 data URI, or a Files API id
        — `upload_to_replicate` yields the data-URI form, which is why this
        lane needs no file host of its own.
        """
        payload = {
            "model": model,
            "prompt": _xai_video_prompt(prompt),
            "duration": duration,
            "aspect_ratio": "16:9",
            "resolution": XAI_VIDEO_RESOLUTION,
        }
        if reference_uris:
            payload["reference_images"] = [{"url": uri} for uri in reference_uris]
        return payload

    @staticmethod
    def seedance_video_payload(
        *, prompt: str, image_uri: str, duration: int
    ) -> dict[str, Any]:
        """Replicate Seedance 2.5 image-to-video request for animation styles."""
        return {
            "prompt": _seedance_video_prompt(prompt),
            "image": image_uri,
            "duration": duration,
            "resolution": SEEDANCE_VIDEO_RESOLUTION,
            "aspect_ratio": "adaptive",
            "generate_audio": True,
            "watermark": False,
            "output_format": "mp4",
        }

    async def _xai_video_submit(
        self,
        payload: dict[str, Any],
        extra_headers: dict[str, str],
        *,
        endpoint: str = XAI_VIDEO_GENERATIONS_PATH,
    ) -> dict[str, Any]:
        url = f"{XAI_BASE_URL}{endpoint}"
        headers = self._xai_headers(extra_headers)
        try:
            from observability.api_call_logger import record_api_call_async
        except Exception:  # noqa: BLE001 - observability is optional
            response = await self.client.post(url, json=payload, headers=headers)
        else:
            async with record_api_call_async(
                provider="xai",
                api_name=endpoint.strip('/').replace('/', '.'),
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
                response = await self.client.post(url, json=payload, headers=headers)
                try:
                    body: Any = response.json()
                except Exception:  # noqa: BLE001 - non-JSON error bodies
                    body = {"text": _tail_text(response.text)}
                api_call.set_response(body, status_code=response.status_code)
        if response.status_code >= 400:
            raise XAIVideoError(
                f"xAI video submit failed with HTTP {response.status_code}: "
                f"{_tail_text(response.text)}"
            )
        try:
            submitted = response.json()
        except Exception as exc:
            raise XAIVideoError(
                f"xAI video submit returned non-JSON: {_tail_text(response.text)}"
            ) from exc
        return submitted if isinstance(submitted, dict) else {}

    async def _xai_video_poll(
        self,
        request_id: str,
        *,
        extra_headers: dict[str, str],
    ) -> dict[str, Any]:
        """Poll one native video job to `done`, or raise.

        Bounded the same way the Replicate path is (`POLL_MAX_ATTEMPTS` with
        the shared backoff), and tolerant of the same transient GET failures:
        abandoning a job on one 5xx is what previously let upstream retries
        start a second render while the first kept going — and billing.
        """
        url = f"{XAI_BASE_URL}/videos/{request_id}"
        headers = {"Authorization": f"Bearer {self.xai_key}"}
        interval = float(POLL_INITIAL_INTERVAL_S)
        consecutive_failures = 0
        last_status = ""

        for attempt in range(1, POLL_MAX_ATTEMPTS + 1):
            await asyncio.sleep(interval)
            try:
                response = await self.client.get(url, headers=headers)
                response.raise_for_status()
                body = response.json()
            except Exception as exc:
                consecutive_failures += 1
                if consecutive_failures > POLL_TRANSIENT_ERROR_RETRIES:
                    raise XAIVideoError(
                        f"xAI video poll failed {consecutive_failures} consecutive "
                        f"times for request {request_id}: {type(exc).__name__}: {exc}"
                    ) from exc
                interval = min(interval * POLL_BACKOFF_FACTOR, POLL_MAX_INTERVAL_S)
                continue

            consecutive_failures = 0
            if not isinstance(body, dict):
                body = {}
            last_status = str(body.get("status") or "").strip().lower()
            if last_status == "done":
                body.setdefault("request_id", request_id)
                return body
            if last_status in XAI_VIDEO_TERMINAL_FAILURE_STATUSES:
                raise XAIVideoError(
                    f"xAI video request {request_id} ended as '{last_status}': "
                    f"{_xai_error_text(body)}"
                )
            logger.debug(
                "xai_video_poll request=%s attempt=%s status=%s",
                request_id,
                attempt,
                last_status or "unknown",
            )
            interval = min(interval * POLL_BACKOFF_FACTOR, POLL_MAX_INTERVAL_S)

        raise XAIVideoError(
            f"xAI video request {request_id} still '{last_status or 'unknown'}' after "
            f"{POLL_MAX_ATTEMPTS} polls"
        )

    async def _xai_video_generate(
        self,
        *,
        model: str,
        prompt: str,
        reference_uris: list[str],
        duration: int,
        extra_headers: dict[str, str],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Run one native clip end to end. Returns (payload, completed body)."""
        if not self.xai_key:
            raise XAIVideoError(
                "XAI_API_KEY is required for native xAI video generation"
            )
        payload = self.xai_video_payload(
            model=model,
            prompt=prompt,
            reference_uris=reference_uris,
            duration=duration,
        )
        submitted = await self._xai_video_submit(payload, extra_headers)
        request_id = str(
            submitted.get("request_id") or submitted.get("id") or ""
        ).strip()
        if not request_id:
            raise XAIVideoError(
                f"xAI video submit returned no request_id: {_tail_text(submitted)}"
            )
        completed = await self._xai_video_poll(request_id, extra_headers=extra_headers)
        return payload, completed

    @staticmethod
    def xai_video_url(completed: dict[str, Any]) -> str:
        """The clip URL from a completed native response, or ""."""
        video = completed.get("video") if isinstance(completed, dict) else None
        if isinstance(video, dict):
            url = video.get("url")
            if isinstance(url, str) and url.strip():
                return url.strip()
        url = completed.get("url") if isinstance(completed, dict) else None
        return url.strip() if isinstance(url, str) and url.strip() else ""

    async def generate(self, inp: VideoClipInput) -> VideoClipOutput:
        if inp.selected_profile_request is not None:
            return await self._generate_selected_profile(inp)
        t0 = time.monotonic()
        model = video_model_for_media_style(inp.media_style)
        is_seedance = model == "bytedance/seedance-2.5"

        confinement_error = _authoritative_reference_input_error(inp)
        if confinement_error:
            return VideoClipOutput(
                success=False,
                frame_id=inp.frame_id,
                error=confinement_error,
                elapsed_s=time.monotonic() - t0,
            )

        # Build output path
        output_path = inp.output_dir / frame_video_path(inp.frame_id)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Request duration: caller plans clip length (VideoClipNode /
        # continuous pack). Clamp to Grok Imagine 1.5 legal range only —
        # do not substitute a different default when a positive plan is set.
        try:
            planned = int(inp.suggested_duration)
        except (TypeError, ValueError):
            planned = 5
        if planned <= 0:
            planned = 5
        duration = max(MIN_DURATION_S, min(MAX_DURATION_S, planned))
        provider_duration = (
            max(SEEDANCE_MIN_DURATION_S, min(SEEDANCE_MAX_DURATION_S, duration))
            if is_seedance
            else duration
        )

        # A Story Atom opening frame is always semantic context. Its rendered
        # image is optional and appears here only when the package selected it.
        if inp.frame_image_path is not None and not inp.frame_image_path.exists():
            return VideoClipOutput(
                success=False,
                frame_id=inp.frame_id,
                error=f"Frame image not found: {inp.frame_image_path}",
                elapsed_s=time.monotonic() - t0,
            )

        prepared_frame = (
            self._prepare_video_input_frame(
                inp.frame_image_path,
                inp.output_dir,
                inp.frame_id,
            )
            if inp.frame_image_path is not None
            else None
        )

        # Build prompt: mechanical clip prefix + dialogue + motion prompt.
        # Dialogue leads the authored payload so Grok can attempt lip-sync. The structured
        # detail (POSITION BLOCKS, ACTING, CAMERA, NEGATIVE CONSTRAINTS) is
        # already rendered into prompt_sheet_video.png and uploaded as a
        # reference image — sending it AGAIN as text doubles the payload
        # and pushes the model into prediction-aborted (PA) territory.
        # Slim the text prompt to dialogue + motion intent so the
        # prompt-sheet PNG can do its job.
        prompt_parts: list[str] = []
        if inp.dialogue_text and inp.dialogue_text.strip():
            # The words come first and are named as speech. A bare quoted line
            # under the still-image prefix reads as caption text to a video
            # model; the lead tells it these are lines to be spoken aloud, in
            # this order, by these characters, before any motion is read.
            prompt_parts.append(
                VIDEO_DIALOGUE_LEAD + "\n" + quote_dialogue_for_video_request(inp.dialogue_text)
            )
        if inp.motion_prompt and inp.motion_prompt.strip():
            slim = _slim_motion_prompt(
                inp.motion_prompt.strip(),
                drop_dialogue=bool(inp.dialogue_text and inp.dialogue_text.strip()),
            )
            if slim:
                prompt_parts.append(slim)
        # Last-resort safety net — never POST an empty prompt to Replicate.
        # Empty/whitespace prompts trip the content-policy filter and
        # surface as "prediction interrupted (PA)" with no actionable
        # signal. We've seen this fire in 5 distinct paths:
        #   1. refiner overwrites prompt_state["prompt"] with "" on a
        #      Grok safety-refusal or token-limit-cutoff
        #   2. _strip_audio_dialogue_lines strips everything if the
        #      prompt has only AUDIO/DIALOGUE sections
        #   3. assemble_video_prompt returns sparse stub for special
        #      prompt_modes (pure_black, loading_wheel, title_card)
        #   4. extension-segment plans inheriting empty extension_prompt
        #   5. dialogue-only frames where motion is not authored
        # The fallback wording is deliberately bland so the prompt-sheet
        # PNG + reference images carry all signal.
        full_prompt = lead_with_video_clip_prefix(
            "\n\n".join(prompt_parts).strip()
            or (inp.motion_prompt or "").strip()
            or "Cinematic motion clip with native audio."
        )
        provider_prompt, overflow_prompt = _split_xai_video_prompt(full_prompt)
        if is_seedance:
            provider_prompt = _seedance_video_prompt(full_prompt)
            # Seedance's first-frame mode cannot combine the image with a
            # prompt-sheet/reference pack. The approved frame remains its
            # exact first-frame input; all motion direction stays in prompt.
            overflow_prompt = ""

        prompt_sheet_path: Path | None = None
        prompt_sheet_video_text = inp.prompt_sheet_video_text
        if inp.dialogue_text and inp.dialogue_text.strip():
            prompt_sheet_video_text = _strip_prompt_sheet_dialogue_audit(prompt_sheet_video_text)
        if prompt_sheet_video_text.strip():
            prompt_sheet_path = prompt_sheet_image(
                prompt_sheet_video_text,
                inp.output_dir / "video" / "ref_packs" / inp.frame_id / "prompt_sheet_video.png",
            )
        overflow_prompt_path: Path | None = None
        if overflow_prompt:
            overflow_prompt_path = prompt_overflow_image(
                overflow_prompt,
                inp.output_dir / "video" / "ref_packs" / inp.frame_id / "prompt.png",
            )

        # R2V only needs these reference image classes:
        #   1. the composed frame (slot 0) — already shows the
        #      location, props, and cast in their final blocking
        #   2. exact cast identity/state, prop, and place plates from
        #      ``reference_images``
        #   3. extra stills this clip owns, via ``owned_frame_images`` —
        #      never guessed from frames/composed/, so a prior shot on
        #      the legacy phase-6 path cannot leak in
        #   4. the prompt-sheet PNG (final slot)
        # Story Atom declares which cast/location bindings belong to the clip;
        # Morpheus resolves and transports those concrete images rather than
        # assuming the composed frame alone is sufficient identity evidence.
        reference_paths: list[Path] = [prepared_frame] if prepared_frame is not None else []
        # Normalized scratch files we'll clean up at end of the request.
        scratch_normalized: list[Path] = []
        seen_refs: set[Path] = set()
        conditioning_refs: list[Path] = []
        for path in list(inp.reference_images) + list(inp.owned_frame_images):
            if not path.exists() or path in seen_refs:
                continue
            if (
                inp.authoritative_reference_plan
                or path in inp.owned_frame_images
                or _is_video_conditioning_reference(path)
            ):
                seen_refs.add(path)
                conditioning_refs.append(path)
        if (
            inp.authoritative_reference_plan
            and prompt_sheet_path is not None
            and len(conditioning_refs) >= (
                R2V_REFERENCE_IMAGE_LIMIT
                - len(reference_paths)
                - (1 if overflow_prompt_path else 0)
            )
        ):
            # The selected image references fill every
            # provider slot. A Morpheus-rendered prompt sheet is packaging
            # metadata, never authority to displace an agent-required image.
            with suppress(OSError):
                prompt_sheet_path.unlink()
            prompt_sheet_path = None
        middle_limit = (
            R2V_REFERENCE_IMAGE_LIMIT
            - len(reference_paths)
            - (1 if prompt_sheet_path else 0)
            - (1 if overflow_prompt_path else 0)
        )
        for idx, ref_path in enumerate(conditioning_refs[:max(0, middle_limit)]):
            normalized = self._normalize_reference_to_16x9(
                ref_path, inp.output_dir, inp.frame_id, slot=f"ref_{idx:02d}",
            )
            scratch_normalized.append(normalized)
            reference_paths.append(normalized)
        if prompt_sheet_path:
            normalized_sheet = self._normalize_reference_to_16x9(
                prompt_sheet_path, inp.output_dir, inp.frame_id, slot="prompt_sheet",
            )
            scratch_normalized.append(normalized_sheet)
            reference_paths.append(normalized_sheet)
        if overflow_prompt_path:
            # Keep the requested 2048x2048 PNG intact: normalizing this text
            # sheet to the 16:9 photo-reference shape would reduce legibility.
            reference_paths.append(overflow_prompt_path)

        try:
            reference_path_metadata = [file_metadata(path) for path in reference_paths]
            prepared_frame_metadata = (
                file_metadata(prepared_frame) if prepared_frame is not None else None
            )
            reference_uris = (
                await self.upload_many(reference_paths) if reference_paths else []
            )
        except Exception as exc:  # noqa: BLE001 -- bare-except-ok: report a pre-submission input transport failure
            return VideoClipOutput(
                success=False,
                frame_id=inp.frame_id,
                error=f"Failed to upload video reference images: {exc}",
                elapsed_s=time.monotonic() - t0,
            )
        finally:
            if prepared_frame is not None:
                with suppress(OSError):
                    prepared_frame.unlink()
            if prompt_sheet_path:
                with suppress(OSError):
                    prompt_sheet_path.unlink()
            if overflow_prompt_path:
                with suppress(OSError):
                    overflow_prompt_path.unlink()
            for scratch in scratch_normalized:
                with suppress(OSError):
                    scratch.unlink()

        if is_seedance:
            if not reference_uris:
                return VideoClipOutput(
                    success=False,
                    frame_id=inp.frame_id,
                    model_used=model,
                    error="Seedance image-to-video requires the approved frame image",
                    duration=duration,
                    elapsed_s=time.monotonic() - t0,
                )
            pred_input = self.seedance_video_payload(
                prompt=provider_prompt,
                image_uri=reference_uris[0],
                duration=provider_duration,
            )
        else:
            pred_input = self.xai_video_payload(
                model=model,
                prompt=provider_prompt,
                reference_uris=reference_uris,
                duration=duration,
            )
        request_headers = self._build_request_headers(
            run_id=inp.run_id or "",
            phase=inp.phase,
            frame_id=inp.frame_id,
        )

        _request_components = {
            "dialogue_text": inp.dialogue_text or "",
            "motion_prompt": inp.motion_prompt or "",
            "slim_motion_prompt": _slim_motion_prompt(
                inp.motion_prompt or "",
                drop_dialogue=bool(inp.dialogue_text and inp.dialogue_text.strip()),
            ),
            "prompt_sheet_video_text": prompt_sheet_video_text or "",
            "original_prompt_sheet_video_text": inp.prompt_sheet_video_text or "",
            "prompt_parts": prompt_parts,
            "full_prompt": full_prompt,
            "provider_prompt": provider_prompt,
            "overflow_prompt": overflow_prompt,
            "duration_requested": inp.suggested_duration,
            "duration_normalized": duration,
        }
        _audit_files = {
            "frame_image_path": (
                file_metadata(inp.frame_image_path)
                if inp.frame_image_path is not None
                else None
            ),
            "prepared_frame_path": prepared_frame_metadata,
            "reference_source_paths": [file_metadata(path) for path in inp.reference_images],
            "reference_payload_paths": reference_path_metadata,
        }
        _reference_counts = {
            "requested": len(inp.reference_images),
            "conditioning": len(conditioning_refs),
            "sent_to_provider": len(reference_uris),
            "prompt_sheet_included": bool(prompt_sheet_path),
            "prompt_overflow_included": bool(overflow_prompt_path),
        }

        def _write_audit() -> None:
            """Record the request exactly as the selected provider receives it."""
            written = write_video_api_input_audit(
                inp.output_dir,
                event="seedance_i2v_request_input" if is_seedance else "xai_r2v_request_input",
                run_id=inp.run_id or "",
                phase=inp.phase,
                frame_id=inp.frame_id,
                model=model,
                payload={
                    "handler": "video_clip",
                    "api": "replicate.predictions.create" if is_seedance else "xai.videos.generations",
                    "endpoint": (
                        f"https://api.replicate.com/v1/models/{model}/predictions"
                        if is_seedance else f"{XAI_BASE_URL}{XAI_VIDEO_GENERATIONS_PATH}"
                    ),
                    "model": model,
                    "provider": "replicate" if is_seedance else "xai",
                    "headers": (
                        self._replicate_headers(request_headers)
                        if is_seedance else self._xai_headers(request_headers)
                    ),
                    "json_body": pred_input,
                    "input": pred_input,
                    "request_components": _request_components,
                    "files": _audit_files,
                    "reference_counts": _reference_counts,
                },
            )
            if written:
                logger.info("Video API input audit wrote %s", written)

        # Generation ledger for the admin Debug View — the ordered reference
        # slots exactly as sent: composed frame first, conditioning refs in
        # the middle, prompt sheet in the reserved final slot.
        ledger_assets: list[dict] = []
        if inp.frame_image_path is not None:
            ledger_assets.append({
                "position": 1,
                "label": inp.frame_image_path.stem,
                "kind": "frame",
                "source": str(inp.frame_image_path),
            })
        for ref_path in conditioning_refs[:max(0, middle_limit)]:
            ledger_assets.append({
                "position": len(ledger_assets) + 1,
                "label": ref_path.stem,
                "kind": "conditioning",
                "source": str(ref_path),
            })
        if prompt_sheet_path:
            ledger_assets.append({
                "position": len(ledger_assets) + 1,
                "label": "prompt_sheet_video",
                "kind": "prompt_sheet",
                "source": "video/ref_packs/" + inp.frame_id + "/prompt_sheet_video.png",
            })
        if overflow_prompt_path:
            ledger_assets.append({
                "position": len(ledger_assets) + 1,
                "label": "prompt",
                "kind": "prompt_overflow",
                "source": "video/ref_packs/" + inp.frame_id + "/prompt.png",
            })

        _write_audit()

        try:
            with generation_ledger(
                input_assets=ledger_assets,
                prompt_text=provider_prompt,
                output_asset_path=str(output_path.relative_to(inp.output_dir)),
            ):
                if is_seedance:
                    transient_retries = 0
                    audio_copyright_retry = False
                    while True:
                        completed = await self._replicate_predict(
                            model, pred_input, extra_headers=request_headers
                        )
                        if str(completed.get("status") or "").lower() != "succeeded":
                            prediction_id = str(completed.get("id") or "").strip()
                            if not prediction_id:
                                raise RuntimeError("Seedance prediction returned no id")
                            completed = await self._poll_prediction(
                                prediction_id, extra_headers=request_headers
                            )
                        if str(completed.get("status") or "").lower() == "succeeded":
                            break

                        if (
                            not audio_copyright_retry
                            and bool(pred_input.get("generate_audio"))
                            and _seedance_audio_copyright_failure(completed)
                        ):
                            audio_copyright_retry = True
                            pred_input = {**pred_input, "generate_audio": False}
                            logger.warning(
                                "seedance_audio_copyright_retry frame=%s "
                                "generate_audio=false",
                                inp.frame_id,
                            )
                            # Preserve request observability for the corrected
                            # provider payload as well as the initial attempt.
                            _write_audit()
                            continue

                        if not _seedance_retryable_failure(completed):
                            raise RuntimeError(
                                f"Seedance prediction failed: {_tail_text(completed)}"
                            )
                        if transient_retries >= SEEDANCE_TRANSIENT_RETRIES:
                            raise RuntimeError(
                                f"Seedance prediction failed: {_tail_text(completed)}"
                            )
                        transient_retries += 1
                        delay = SEEDANCE_TRANSIENT_RETRY_BASE_S * transient_retries
                        logger.warning(
                            "seedance_transient_prediction_retry frame=%s attempt=%s "
                            "max_retries=%s delay_s=%.1f",
                            inp.frame_id,
                            transient_retries,
                            SEEDANCE_TRANSIENT_RETRIES,
                            delay,
                        )
                        await asyncio.sleep(delay)
                    output_url = self.extract_output_url(completed) or ""
                else:
                    pred_input, completed = await self._xai_video_generate(
                        model=model,
                        prompt=provider_prompt,
                        reference_uris=reference_uris,
                        duration=duration,
                        extra_headers=request_headers,
                    )
                    output_url = self.xai_video_url(completed)
        except Exception as exc:  # noqa: BLE001 - reported, not raised
            logger.warning(
                "video_clip_failed frame=%s model=%s: %s", inp.frame_id, model, exc
            )
            return VideoClipOutput(
                success=False,
                frame_id=inp.frame_id,
                model_used=model,
                error=f"{type(exc).__name__}: {exc}",
                duration=duration,
                elapsed_s=time.monotonic() - t0,
            )

        if not output_url:
            return VideoClipOutput(
                success=False,
                frame_id=inp.frame_id,
                model_used=model,
                error=f"Video completed with no video URL: {_tail_text(completed)}",
                duration=duration,
                elapsed_s=time.monotonic() - t0,
            )

        # Price the clip the provider actually returned, not the one requested:
        # the completed response is the nearest thing to a per-job invoice this
        # SKU offers, and a truncated clip bills short (xAI's own docs show a
        # 10s request answered with "duration": 8).
        multiplier, kind = _replicate_cost_shape(model, pred_input, completed)
        self._track_replicate_cost(
            model=model,
            prediction=completed,
            extra_headers=request_headers,
            per_call_multiplier=multiplier,
            request_kind=kind,
            billing_input=pred_input,
            provider="replicate" if is_seedance else "xai",
            generation_metadata={
                "asset_kind": "video_clip",
                "generation_stage": "base",
                "frame_id": inp.frame_id,
                "output_asset_path": str(output_path.relative_to(inp.output_dir)),
                "duration_seconds": duration,
                "resolution": (SEEDANCE_VIDEO_RESOLUTION if is_seedance else XAI_VIDEO_RESOLUTION).upper(),
                "dialogue_chars": len(inp.dialogue_text or ""),
                "motion_prompt_chars": len(inp.motion_prompt or ""),
                "prompt_sheet_video_chars": len(inp.prompt_sheet_video_text or ""),
                "reference_source_count": len(inp.reference_images),
                "reference_payload_count": len(reference_uris),
                "conditioning_reference_count": len(conditioning_refs),
                "prompt_sheet_included": bool(prompt_sheet_path),
            },
        )

        # Media INPUT is billed on top of the seconds: docs.x.ai lists
        # $0.01 per image handed to grok-imagine-video-1.5, so a seven-slot
        # reference pack is ~$0.07 on a $0.40 clip. The rate was defined in
        # handlers/base.py and never recorded until 2026-09-04 (audit M-5).
        input_image_usd = video_input_image_usd(model)
        if not is_seedance and input_image_usd > 0 and reference_uris:
            self._track_replicate_cost(
                model=f"{model}:image-input",
                prediction=completed,
                extra_headers=request_headers,
                per_call_multiplier=float(len(reference_uris)),
                request_kind="video_input",
                billing_input=pred_input,
                provider="xai",
                generation_metadata={
                    "asset_kind": "video_clip",
                    "generation_stage": "input_images",
                    "frame_id": inp.frame_id,
                    "output_asset_path": str(output_path.relative_to(inp.output_dir)),
                    "input_image_count": len(reference_uris),
                    "input_image_usd_each": input_image_usd,
                },
            )

        await self.download_output(output_url, output_path)
        logger.info(
            "Video clip generated for frame %s — %ds at %s via %s (%s)",
            inp.frame_id,
            duration,
            SEEDANCE_VIDEO_RESOLUTION if is_seedance else XAI_VIDEO_RESOLUTION,
            model,
            "replicate" if is_seedance else "xai",
        )

        return VideoClipOutput(
            success=True,
            frame_id=inp.frame_id,
            video_path=output_path,
            model_used=model,
            duration=duration,
            resolution=SEEDANCE_VIDEO_RESOLUTION if is_seedance else XAI_VIDEO_RESOLUTION,
            elapsed_s=time.monotonic() - t0,
        )

    async def _generate_selected_profile(self, inp: VideoClipInput) -> VideoClipOutput:
        """One authorized renderer submission, or GET-only receipt recovery.

        The cloud execution service binds ``authorized_request_digest`` after
        its durable begin_submission transaction. The response callback must
        persist to cloud before any poll, billing annotation or download. No
        legacy packing, shortening, retries, audio fallback or style routing.
        """
        from pipeline.directing.video_routes import (
            get_video_profile,
            validate_compiled_video_request,
        )

        t0 = time.monotonic()
        request = validate_compiled_video_request(inp.selected_profile_request or {}, for_submission=not inp.recover_request_id)
        profile = get_video_profile(request['request_profile_id'])
        if inp.authorized_request_digest != request['request_digest']:
            raise ValueError('Selected video request lacks its exact durable spend authorization')
        if inp.on_provider_receipt is None:
            raise ValueError('Selected video request requires a durable provider receipt callback')
        if profile.provider == 'replicate':
            return await self._generate_selected_replicate_profile(inp, request, profile)
        if profile.provider != 'xai' or not self.xai_key:
            raise ValueError('Selected renderer provider is unavailable')
        request_id = inp.recover_request_id
        if request_id and (len(request_id) > 200 or not all(c.isalnum() or c in '-_' for c in request_id)):
            raise ValueError('Malformed recovered provider request ID')
        payload = request['payload']
        headers = self._build_request_headers(run_id=inp.run_id or '', phase=inp.phase,
            frame_id=inp.frame_id, asset_id=inp.frame_id)
        output_path = inp.output_dir / frame_video_path(inp.frame_id)
        output_url = ''
        completed: dict[str, Any] = {}
        receipt: dict[str, Any] = {}
        warnings: list[str] = []
        try:
            if not request_id:
                submitted = await self._xai_video_submit(payload, headers, endpoint=profile.endpoint)
                request_id = str(submitted.get('request_id') or submitted.get('id') or '').strip()
                if not request_id:
                    raise XAIVideoError('Provider accepted submission without a recoverable request ID')
                receipt = {'phase': 'submitted', 'request_digest': request['request_digest'],
                    'route_id': profile.route_id, 'request_profile_id': profile.request_profile_id,
                    'request_id': request_id, 'response': submitted}
                await inp.on_provider_receipt(request_id, receipt)
            completed = await self._xai_video_poll(request_id, extra_headers=headers)
            output_url = self.xai_video_url(completed)
            receipt = {'phase': 'completed', 'request_digest': request['request_digest'],
                'route_id': profile.route_id, 'request_profile_id': profile.request_profile_id,
                'request_id': request_id, 'provider_url': output_url, 'response': completed}
            await inp.on_provider_receipt(request_id, receipt)
            if not output_url:
                raise XAIVideoError('Completed renderer receipt has no video URL')
        except Exception as exc:  # noqa: BLE001 -- bare-except-ok: preserve a known paid receipt across transport/storage boundaries
            if not output_url:
                return VideoClipOutput(success=False, frame_id=inp.frame_id, model_used=profile.model,
                    error=f'{type(exc).__name__}: {exc}', prediction_id=request_id,
                    delivery_status='provider_pending' if request_id else 'submission_uncertain',
                    request_digest=request['request_digest'], request_profile_id=profile.request_profile_id,
                    provider_receipt=receipt, elapsed_s=time.monotonic() - t0,
                    error_detail={'next_action': 'recover_recorded_request' if request_id else 'operator_reconcile_submission',
                        'automatic_resubmit_allowed': False})
            # Keep the purchased URL and raw receipt available, but do not
            # continue past the durable-response boundary until its write wins.
            return VideoClipOutput(success=True, frame_id=inp.frame_id, model_used=profile.model,
                provider_url=output_url, prediction_id=request_id, provider_receipt=receipt,
                request_digest=request['request_digest'], request_profile_id=profile.request_profile_id,
                delivery_status='receipt_pending', elapsed_s=time.monotonic() - t0,
                error_detail={'next_action': 'persist_completed_receipt', 'automatic_resubmit_allowed': False,
                    'warnings': [f'completed_receipt_persistence:{type(exc).__name__}']})

        try:
            multiplier, kind = _replicate_cost_shape(profile.model, payload, completed)
            self._track_replicate_cost(model=profile.model, prediction=completed,
                extra_headers=headers, per_call_multiplier=multiplier, request_kind=kind,
                billing_input=payload, provider=profile.provider,
                generation_metadata={'asset_kind': 'video_clip', 'frame_id': inp.frame_id,
                    'request_profile_id': profile.request_profile_id, 'request_digest': request['request_digest']})
            if video_input_image_usd(profile.model) > 0:
                self._track_replicate_cost(model=f'{profile.model}:image-input', prediction=completed,
                    extra_headers=headers, per_call_multiplier=float(len(request['references'])),
                    request_kind='video_input', billing_input=payload, provider=profile.provider)
        except Exception as exc:  # noqa: BLE001 -- bare-except-ok: usage annotation failure cannot discard purchased video
            warnings.append(f'usage_annotation:{type(exc).__name__}')
        video_path = None
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            await self.download_output(output_url, output_path)
            video_path = output_path
        except Exception as exc:  # noqa: BLE001 -- bare-except-ok: preserve the purchased URL for same-artifact recovery
            warnings.append(f'download:{type(exc).__name__}')
        return VideoClipOutput(success=True, frame_id=inp.frame_id, video_path=video_path,
            model_used=profile.model, duration=payload['duration'], resolution=profile.resolution,
            provider_url=output_url, prediction_id=request_id, provider_receipt=receipt,
            request_digest=request['request_digest'], request_profile_id=profile.request_profile_id,
            delivery_status='delivered_with_warnings' if warnings else 'delivered',
            error_detail={'warnings': warnings} if warnings else None, elapsed_s=time.monotonic() - t0)

    async def _generate_selected_replicate_profile(self, inp, request, profile):
        """Bounded asynchronous selected-profile path; continuation GETs one ID."""
        from pipeline.directing.video_transport import ReplicateVideoTransport

        if not self.replicate_token:
            raise ValueError('Selected renderer provider is unavailable')
        t0, identity, receipt, url = time.monotonic(), inp.recover_request_id, {}, None
        transport = ReplicateVideoTransport(api_key=self.replicate_token)
        try:
            async def received(value):
                nonlocal identity, receipt
                identity = value
                receipt = {'phase': 'submitted', 'request_digest': request['request_digest'],
                    'route_id': profile.route_id, 'request_profile_id': profile.request_profile_id, 'request_id': identity}
                await inp.on_provider_receipt(identity, receipt)
            try:
                response = await transport.recover(identity) if identity else await transport.submit(request, on_identity=received)
                if response.get('status') == 'succeeded':
                    output = response.get('output')
                    url = output if isinstance(output, str) else output[0] if isinstance(output, list) and len(output) == 1 else None
                receipt = {'phase': 'completed' if response.get('status') == 'succeeded' else 'pending',
                    'request_digest': request['request_digest'], 'route_id': profile.route_id,
                    'request_profile_id': profile.request_profile_id, 'request_id': identity, 'response': response}
                await inp.on_provider_receipt(identity, receipt)
            except Exception as exc:  # noqa: BLE001 -- bare-except-ok: preserve a known identity across receipt or transport failure
                return VideoClipOutput(success=bool(url), frame_id=inp.frame_id, model_used=profile.model,
                    provider_url=url,
                    prediction_id=identity, provider_receipt=receipt, request_digest=request['request_digest'],
                    request_profile_id=profile.request_profile_id, elapsed_s=time.monotonic() - t0,
                    delivery_status='receipt_pending' if url else 'provider_pending' if identity else 'submission_uncertain',
                    error_detail={'reason': type(exc).__name__, 'automatic_resubmit_allowed': False})
            if response.get('status') != 'succeeded':
                return VideoClipOutput(success=False, frame_id=inp.frame_id, model_used=profile.model,
                    prediction_id=identity, provider_receipt=receipt, request_digest=request['request_digest'],
                    request_profile_id=profile.request_profile_id, delivery_status='provider_pending',
                    elapsed_s=time.monotonic() - t0, error_detail={'automatic_resubmit_allowed': False})
            path, warnings = None, []
            try:
                if not isinstance(url, str):
                    raise TypeError('Completed prediction has no single video output')
                raw = await transport.fetch(url)
                path = inp.output_dir / frame_video_path(inp.frame_id)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
            except Exception as exc:  # noqa: BLE001 -- bare-except-ok: a purchased output stays recoverable without a second POST
                path = None
                warnings.append(type(exc).__name__)
            return VideoClipOutput(success=True, frame_id=inp.frame_id, model_used=profile.model,
                video_path=path, provider_url=url, prediction_id=identity, provider_receipt=receipt,
                duration=request['timing']['target_duration_ms']/1000, resolution=profile.resolution,
                request_digest=request['request_digest'], request_profile_id=profile.request_profile_id,
                delivery_status='delivered_with_warnings' if warnings else 'delivered',
                elapsed_s=time.monotonic() - t0, error_detail={'warnings': warnings} if warnings else None)
        finally:
            await transport.aclose()

    def _make_error_output(self, inp: VideoClipInput, exc: Exception) -> VideoClipOutput:
        """Return a typed error output for batch failure isolation."""
        return VideoClipOutput(
            success=False,
            frame_id=getattr(inp, "frame_id", ""),
            error=f"{type(exc).__name__}: {exc}",
        )
