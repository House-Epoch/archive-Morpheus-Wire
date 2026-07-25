"""Phase 6 video dialogue transcription helpers."""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pipeline import whisper_check


@dataclass(frozen=True)
class VideoTranscriptionContext:
    log_warn: Callable[[str], None]
    extract_video_audio: Callable[..., subprocess.CompletedProcess]
    file_to_data_uri: Callable[[Path], str]
    env_get: Callable[[str], str | None] = os.getenv
    sleep: Callable[[float], None] = time.sleep
    http_client_factory: Callable[..., Any] | None = None
    openai_client_factory: Callable[..., Any] | None = None
    replicate_transcriber: Callable[..., str] | None = None
    openai_transcriber: Callable[..., str] | None = None


def _env(context: VideoTranscriptionContext, name: str, default: str = "") -> str:
    value = context.env_get(name)
    if value is None:
        return default
    return str(value)


def _env_any(context: VideoTranscriptionContext, name: str, legacy_name: str, default: str = "") -> str:
    value = context.env_get(name)
    if value is None:
        value = context.env_get(legacy_name)
    if value is None:
        return default
    return str(value)


def _http_client(context: VideoTranscriptionContext, *, timeout: int) -> Any:
    if context.http_client_factory is not None:
        return context.http_client_factory(timeout=timeout)
    import httpx

    return httpx.Client(timeout=timeout)


def _openai_client(context: VideoTranscriptionContext, *, api_key: str) -> Any:
    if context.openai_client_factory is not None:
        return context.openai_client_factory(api_key=api_key)
    from openai import OpenAI

    return OpenAI(api_key=api_key)


def poll_replicate_prediction_sync(
    prediction_id: str,
    headers: dict[str, str],
    *,
    context: VideoTranscriptionContext,
    max_attempts: int = 120,
) -> dict[str, Any]:
    url = f"https://api.replicate.com/v1/predictions/{prediction_id}"
    with _http_client(context, timeout=60) as client:
        for _attempt in range(1, max_attempts + 1):
            context.sleep(2)
            response = client.get(url, headers=headers)
            response.raise_for_status()
            payload = response.json()
            if payload.get("status") in {"succeeded", "failed", "canceled"}:
                return payload
    raise TimeoutError(f"Replicate transcription prediction timed out: {prediction_id}")


def replicate_model_reference_parts(model: str) -> tuple[str, str]:
    return whisper_check.replicate_model_reference_parts(model)


def replicate_latest_model_version(client: Any, model: str, headers: dict[str, str]) -> str:
    owner_name, explicit_version = replicate_model_reference_parts(model)
    if explicit_version:
        return explicit_version
    if "/" not in owner_name:
        return ""
    owner, name = owner_name.split("/", 1)
    response = client.get(f"https://api.replicate.com/v1/models/{owner}/{name}", headers=headers)
    response.raise_for_status()
    payload = response.json()
    latest = payload.get("latest_version") if isinstance(payload, dict) else None
    if isinstance(latest, dict):
        return str(latest.get("id") or "").strip()
    return ""


def transcribe_audio_with_replicate(
    frame_id: str,
    audio_path: Path,
    *,
    context: VideoTranscriptionContext,
    model: str,
) -> str | None:
    """Transcribe audio via Replicate.

    Returns the transcript text ("" when the clip genuinely contains no
    speech) or ``None`` when transcription FAILED -- callers must treat
    ``None`` as "unknown", never as "nothing was spoken".
    """
    token = _env(context, "REPLICATE_API_TOKEN").strip()
    if not token:
        context.log_warn(
            f"  {frame_id}: REPLICATE_API_TOKEN not set \u2014 transcription unavailable"
        )
        return None
    if not audio_path.exists():
        return None

    resolved_model = model or "vaibhavs10/incredibly-fast-whisper"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Prefer": "wait",
    }
    pred_input: dict[str, Any] = {
        "audio": context.file_to_data_uri(audio_path),
        "task": "transcribe",
    }
    try:
        pred_input["batch_size"] = max(
            1,
            int(
                _env_any(
                    context,
                    "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_BATCH_SIZE",
                    "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_BATCH_SIZE",
                    "24",
                )
                or "24"
            ),
        )
    except (TypeError, ValueError):
        pred_input["batch_size"] = 24
    language = _env_any(
        context,
        "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_LANGUAGE",
        "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_LANGUAGE",
    ).strip()
    if language:
        pred_input["language"] = language
    timestamp = _env_any(
        context,
        "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_TIMESTAMP",
        "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_TIMESTAMP",
        "chunk",
    ).strip()
    if timestamp:
        pred_input["timestamp"] = timestamp

    try:
        with _http_client(context, timeout=120) as client:
            owner_name, explicit_version = replicate_model_reference_parts(resolved_model)
            if explicit_version:
                response = client.post(
                    "https://api.replicate.com/v1/predictions",
                    json={"version": explicit_version, "input": pred_input},
                    headers=headers,
                )
            else:
                response = client.post(
                    f"https://api.replicate.com/v1/models/{owner_name}/predictions",
                    json={"input": pred_input},
                    headers=headers,
                )
                if response.status_code == 404:
                    version = replicate_latest_model_version(client, owner_name, headers)
                    if version:
                        response = client.post(
                            "https://api.replicate.com/v1/predictions",
                            json={"version": version, "input": pred_input},
                            headers=headers,
                        )
            response.raise_for_status()
            prediction = response.json()
        if prediction.get("status") not in {"succeeded", "failed", "canceled"}:
            prediction_id = str(prediction.get("id") or "").strip()
            if not prediction_id:
                context.log_warn(f"  {frame_id}: Replicate transcription returned no prediction id")
                return None
            prediction = poll_replicate_prediction_sync(prediction_id, headers, context=context)
        if prediction.get("status") != "succeeded":
            context.log_warn(
                f"  {frame_id}: Replicate transcription failed "
                f"({prediction.get('error') or prediction.get('status')})"
            )
            return None
        _record_transcription_cost(resolved_model, frame_id, provider="replicate")
        return whisper_check.transcript_text_from_model_output(prediction.get("output"))
    except Exception as exc:
        context.log_warn(f"  {frame_id}: Replicate transcription failed ({type(exc).__name__})")
        return None


def _record_transcription_cost(model: str, frame_id: str, *, provider: str) -> None:
    """Best-effort per-call cost record for a successful transcription.

    Attribution comes from the MORPHEUSWIRE_CURRENT_* env vars the worker
    plants on the subprocess (core/cost_tracking.resolve_attribution).
    """
    try:
        from core.cost_tracking import get_cost_tracker

        get_cost_tracker().record_replicate(
            model=model,
            request_kind="transcription",
            metadata={"frame_id": frame_id},
            provider=provider,
        )
    except Exception:  # noqa: BLE001 - tracking must never break transcription
        pass


def transcribe_audio_with_openai(
    frame_id: str,
    audio_path: Path,
    *,
    context: VideoTranscriptionContext,
    model: str,
) -> str | None:
    """Transcribe audio via OpenAI; ``None`` means transcription FAILED."""
    api_key = _env(context, "OPENAI_API_KEY") or _env(context, "WHISPER_API_KEY")
    if not api_key:
        context.log_warn(
            f"  {frame_id}: OPENAI_API_KEY/WHISPER_API_KEY not set \u2014 transcription unavailable"
        )
        return None
    try:
        client = _openai_client(context, api_key=api_key)
        with audio_path.open("rb") as handle:
            response = client.audio.transcriptions.create(
                model=model or "whisper-1",
                file=handle,
                response_format="text",
            )
        _record_transcription_cost(model or "whisper-1", frame_id, provider="openai")
        return str(response or "").strip()
    except Exception as exc:
        context.log_warn(f"  {frame_id}: OpenAI dialogue transcription failed ({type(exc).__name__})")
        return None


def _replicate_transcript(
    frame_id: str,
    audio_path: Path,
    *,
    context: VideoTranscriptionContext,
    model: str,
) -> str | None:
    if context.replicate_transcriber is not None:
        return context.replicate_transcriber(frame_id, audio_path, model=model)
    return transcribe_audio_with_replicate(frame_id, audio_path, context=context, model=model)


def _openai_transcript(
    frame_id: str,
    audio_path: Path,
    *,
    context: VideoTranscriptionContext,
    model: str,
) -> str | None:
    if context.openai_transcriber is not None:
        return context.openai_transcriber(frame_id, audio_path, model=model)
    return transcribe_audio_with_openai(frame_id, audio_path, context=context, model=model)


def transcribe_video_audio(
    frame_id: str,
    source_video_path: Path,
    *,
    context: VideoTranscriptionContext,
    enabled: bool,
    provider: str,
    model: str,
    dry_run: bool = False,
) -> str | None:
    """Transcribe the audio of a generated clip.

    Returns "" for a genuinely empty transcript (no speech in the clip) and
    ``None`` when transcription FAILED (O17). Callers must not treat ``None``
    as an empty transcript: re-prompting dialogue that may already be spoken
    duplicates audio in the final cut.
    """
    if dry_run or not enabled:
        return ""
    if not source_video_path.exists():
        return None

    transcript_dir = source_video_path.parent / "transcripts"
    audio_path = transcript_dir / f"{source_video_path.stem}_audio.wav"
    audio_result = context.extract_video_audio(source_video_path, audio_path, dry_run=dry_run)
    if audio_result.returncode != 0 or not audio_path.exists():
        context.log_warn(f"  {frame_id}: audio extraction failed \u2014 transcription unavailable")
        return None

    resolved_provider = (provider or "").strip().lower()
    has_openai_key = bool(_env(context, "OPENAI_API_KEY") or _env(context, "WHISPER_API_KEY"))
    if resolved_provider == "replicate":
        transcript = _replicate_transcript(frame_id, audio_path, context=context, model=model)
        if transcript is not None or not has_openai_key:
            return transcript
        return _openai_transcript(frame_id, audio_path, context=context, model=model)
    if resolved_provider == "openai":
        return _openai_transcript(frame_id, audio_path, context=context, model=model)

    transcript = _replicate_transcript(frame_id, audio_path, context=context, model=model)
    if transcript is not None:
        return transcript
    return _openai_transcript(frame_id, audio_path, context=context, model=model)
