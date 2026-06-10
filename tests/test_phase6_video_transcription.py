from __future__ import annotations

import subprocess
from types import SimpleNamespace

from pipeline.phase6_video_transcription import (
    VideoTranscriptionContext,
    poll_replicate_prediction_sync,
    replicate_latest_model_version,
    transcribe_audio_with_openai,
    transcribe_audio_with_replicate,
    transcribe_video_audio,
)


class FakeResponse:
    def __init__(self, payload, *, status_code: int = 200, raises: Exception | None = None) -> None:
        self._payload = payload
        self.status_code = status_code
        self._raises = raises

    def json(self):
        return self._payload

    def raise_for_status(self) -> None:
        if self._raises is not None:
            raise self._raises


class FakeHttpClient:
    def __init__(self, *, get_responses=None, post_responses=None) -> None:
        self.get_responses = list(get_responses or [])
        self.post_responses = list(post_responses or [])
        self.get_calls: list[dict] = []
        self.post_calls: list[dict] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        return None

    def get(self, url, *, headers):
        self.get_calls.append({"url": url, "headers": headers})
        return self.get_responses.pop(0)

    def post(self, url, *, json, headers):
        self.post_calls.append({"url": url, "json": json, "headers": headers})
        return self.post_responses.pop(0)


def _context(**overrides) -> VideoTranscriptionContext:
    values = {
        "log_warn": lambda message: None,
        "extract_video_audio": lambda source, audio, *, dry_run: subprocess.CompletedProcess([], 0),
        "file_to_data_uri": lambda path: "data:audio/wav;base64,abc",
    }
    values.update(overrides)
    return VideoTranscriptionContext(**values)


def test_poll_replicate_prediction_sync_polls_until_terminal_status() -> None:
    sleeps: list[float] = []
    client = FakeHttpClient(
        get_responses=[
            FakeResponse({"status": "processing"}),
            FakeResponse({"status": "succeeded", "output": "done"}),
        ]
    )

    result = poll_replicate_prediction_sync(
        "pred_123",
        {"Authorization": "Bearer token"},
        context=_context(http_client_factory=lambda *, timeout: client, sleep=sleeps.append),
    )

    assert result == {"status": "succeeded", "output": "done"}
    assert sleeps == [2, 2]
    assert [call["url"] for call in client.get_calls] == [
        "https://api.replicate.com/v1/predictions/pred_123",
        "https://api.replicate.com/v1/predictions/pred_123",
    ]


def test_replicate_latest_model_version_returns_explicit_or_latest_id() -> None:
    headers = {"Authorization": "Bearer token"}
    client = FakeHttpClient(get_responses=[FakeResponse({"latest_version": {"id": "latest_456"}})])

    assert replicate_latest_model_version(client, "owner/model:version_123", headers) == "version_123"
    assert client.get_calls == []

    assert replicate_latest_model_version(client, "owner/model", headers) == "latest_456"
    assert client.get_calls[0]["url"] == "https://api.replicate.com/v1/models/owner/model"


def test_transcribe_audio_with_replicate_posts_prediction_input(tmp_path) -> None:
    audio = tmp_path / "clip.wav"
    audio.write_bytes(b"audio")
    client = FakeHttpClient(
        post_responses=[
            FakeResponse(
                {
                    "status": "succeeded",
                    "output": {"chunks": [{"text": "hello"}, {"text": "world"}]},
                }
            )
        ]
    )
    env = {
        "REPLICATE_API_TOKEN": "token",
        "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_BATCH_SIZE": "7",
        "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_LANGUAGE": "en",
        "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_TIMESTAMP": "word",
    }

    transcript = transcribe_audio_with_replicate(
        "f_001",
        audio,
        context=_context(
            env_get=env.get,
            http_client_factory=lambda *, timeout: client,
            file_to_data_uri=lambda path: "data:audio/wav;base64,xyz",
        ),
        model="owner/model:version_123",
    )

    assert transcript == "hello world"
    assert client.post_calls == [
        {
            "url": "https://api.replicate.com/v1/predictions",
            "json": {
                "version": "version_123",
                "input": {
                    "audio": "data:audio/wav;base64,xyz",
                    "task": "transcribe",
                    "batch_size": 7,
                    "language": "en",
                    "timestamp": "word",
                },
            },
            "headers": {
                "Authorization": "Bearer token",
                "Content-Type": "application/json",
                "Prefer": "wait",
            },
        }
    ]


def test_transcribe_audio_with_replicate_uses_canonical_env(tmp_path) -> None:
    audio = tmp_path / "clip.wav"
    audio.write_bytes(b"audio")
    client = FakeHttpClient(post_responses=[FakeResponse({"status": "succeeded", "output": "ok"})])
    env = {
        "REPLICATE_API_TOKEN": "token",
        "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_BATCH_SIZE": "9",
        "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_LANGUAGE": "es",
        "MORPHEUSWIRE_VIDEO_DIALOGUE_TRANSCRIPTION_TIMESTAMP": "word",
    }

    transcribe_audio_with_replicate(
        "f_001",
        audio,
        context=_context(
            env_get=env.get,
            http_client_factory=lambda *, timeout: client,
            file_to_data_uri=lambda path: "data:audio/wav;base64,xyz",
        ),
        model="owner/model:version_123",
    )

    pred_input = client.post_calls[0]["json"]["input"]
    assert pred_input["batch_size"] == 9
    assert pred_input["language"] == "es"
    assert pred_input["timestamp"] == "word"


def test_transcribe_audio_with_replicate_resolves_community_model_version(tmp_path) -> None:
    audio = tmp_path / "clip.wav"
    audio.write_bytes(b"audio")
    client = FakeHttpClient(
        get_responses=[FakeResponse({"latest_version": {"id": "latest_version"}})],
        post_responses=[
            FakeResponse({}, status_code=404),
            FakeResponse({"status": "succeeded", "output": "transcribed"}),
        ],
    )

    transcript = transcribe_audio_with_replicate(
        "f_002",
        audio,
        context=_context(
            env_get={"REPLICATE_API_TOKEN": "token"}.get,
            http_client_factory=lambda *, timeout: client,
        ),
        model="owner/model",
    )

    assert transcript == "transcribed"
    assert client.post_calls[0]["url"] == "https://api.replicate.com/v1/models/owner/model/predictions"
    assert client.get_calls[0]["url"] == "https://api.replicate.com/v1/models/owner/model"
    assert client.post_calls[1]["json"]["version"] == "latest_version"


def test_transcribe_audio_with_openai_uses_configured_model_and_key(tmp_path) -> None:
    audio = tmp_path / "clip.wav"
    audio.write_bytes(b"audio")
    calls: list[dict] = []

    def openai_client_factory(*, api_key):
        def create(*, model, file, response_format):
            calls.append(
                {
                    "api_key": api_key,
                    "model": model,
                    "file_closed": file.closed,
                    "response_format": response_format,
                }
            )
            return "  openai transcript  "

        return SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create)))

    transcript = transcribe_audio_with_openai(
        "f_003",
        audio,
        context=_context(
            env_get={"OPENAI_API_KEY": "openai-token"}.get,
            openai_client_factory=openai_client_factory,
        ),
        model="whisper-custom",
    )

    assert transcript == "openai transcript"
    assert calls == [
        {
            "api_key": "openai-token",
            "model": "whisper-custom",
            "file_closed": False,
            "response_format": "text",
        }
    ]


def test_transcribe_video_audio_extracts_audio_and_falls_back_to_openai(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    calls: list[tuple] = []

    def extract_video_audio(source_path, audio_path, *, dry_run):
        calls.append(("extract", source_path, audio_path, dry_run))
        audio_path.parent.mkdir(parents=True, exist_ok=True)
        audio_path.write_bytes(b"audio")
        return subprocess.CompletedProcess([], 0)

    def replicate_transcriber(frame_id, audio_path, *, model):
        calls.append(("replicate", frame_id, audio_path, model))
        return None  # transcription FAILED -> fall back to OpenAI

    def openai_transcriber(frame_id, audio_path, *, model):
        calls.append(("openai", frame_id, audio_path, model))
        return "fallback transcript"

    transcript = transcribe_video_audio(
        "f_004",
        source,
        context=_context(
            env_get={"OPENAI_API_KEY": "openai-token"}.get,
            extract_video_audio=extract_video_audio,
            replicate_transcriber=replicate_transcriber,
            openai_transcriber=openai_transcriber,
        ),
        enabled=True,
        provider="replicate",
        model="model-name",
    )

    audio = tmp_path / "transcripts" / "source_audio.wav"
    assert transcript == "fallback transcript"
    assert calls == [
        ("extract", source, audio, False),
        ("replicate", "f_004", audio, "model-name"),
        ("openai", "f_004", audio, "model-name"),
    ]


def test_transcribe_video_audio_treats_genuinely_empty_transcript_as_empty(tmp_path) -> None:
    """O17: '' is a real (silent) transcript -- no fallback, no failure."""
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    openai_calls: list[tuple] = []

    def extract_video_audio(source_path, audio_path, *, dry_run):
        audio_path.parent.mkdir(parents=True, exist_ok=True)
        audio_path.write_bytes(b"audio")
        return subprocess.CompletedProcess([], 0)

    transcript = transcribe_video_audio(
        "f_006",
        source,
        context=_context(
            env_get={"OPENAI_API_KEY": "openai-token"}.get,
            extract_video_audio=extract_video_audio,
            replicate_transcriber=lambda frame_id, audio_path, *, model: "",
            openai_transcriber=lambda frame_id, audio_path, *, model: openai_calls.append((frame_id,)) or "x",
        ),
        enabled=True,
        provider="replicate",
        model="model-name",
    )

    assert transcript == ""
    assert openai_calls == []


def test_transcribe_video_audio_returns_none_when_extract_fails(tmp_path) -> None:
    """O17: a transcription failure must be None, never an empty transcript."""
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    warnings: list[str] = []

    transcript = transcribe_video_audio(
        "f_005",
        source,
        context=_context(
            log_warn=warnings.append,
            extract_video_audio=lambda source_path, audio_path, *, dry_run: subprocess.CompletedProcess([], 1),
        ),
        enabled=True,
        provider="openai",
        model="whisper-1",
    )

    assert transcript is None
    assert warnings == ["  f_005: audio extraction failed \u2014 transcription unavailable"]


def test_transcribe_audio_failures_return_none_not_empty(tmp_path) -> None:
    audio = tmp_path / "clip.wav"
    audio.write_bytes(b"audio")
    failed_client = FakeHttpClient(post_responses=[FakeResponse({"status": "failed", "error": "boom"})])

    assert (
        transcribe_audio_with_replicate(
            "f_007",
            audio,
            context=_context(
                env_get={"REPLICATE_API_TOKEN": "token"}.get,
                http_client_factory=lambda *, timeout: failed_client,
            ),
            model="owner/model:version_123",
        )
        is None
    )
    # No token -> transcription unavailable -> None (failure), not "".
    assert (
        transcribe_audio_with_replicate(
            "f_008",
            audio,
            context=_context(env_get={}.get),
            model="owner/model:version_123",
        )
        is None
    )
    # No OpenAI key -> None.
    assert (
        transcribe_audio_with_openai(
            "f_009",
            audio,
            context=_context(env_get={}.get),
            model="whisper-1",
        )
        is None
    )
