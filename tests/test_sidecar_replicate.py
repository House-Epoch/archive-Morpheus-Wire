from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from web.sidecar_replicate import (
    CompositionLedgerDependencies,
    GenerateFallbackDependencies,
    PredictionErrorDependencies,
    adapt_input_for_model,
    build_prediction_error,
    build_pro_capacity_rescue_input,
    can_use_pro_capacity_rescue,
    classify_replicate_error,
    extract_replicate_error_code,
    generate_with_fallback,
    log_composition,
)


def test_replicate_error_classification_handles_safety_and_capacity() -> None:
    safety = classify_replicate_error("Content Blocked (E005)", "")
    capacity = classify_replicate_error("service at capacity", "")

    assert extract_replicate_error_code("Prediction interrupted (code: PA)") == "PA"
    assert safety["failure_type"] == "SAFETY_FILTER"
    assert safety["is_retryable"] is True
    assert capacity["failure_type"] == "UPSTREAM_TRANSIENT"
    assert capacity["is_retryable"] is True


def test_model_input_adapter_strips_unsupported_fields() -> None:
    base = {
        "prompt": "p",
        "image_input": ["data"],
        "aspect_ratio": "16:9",
        "resolution": "1K",
        "google_search": True,
        "image_search": True,
        "safety_filter_level": "block_only_high",
        "allow_fallback_model": True,
        "output_format": "png",
    }

    nano2 = adapt_input_for_model("google/nano-banana-2-lite", base)
    pro = adapt_input_for_model("google/nano-banana-pro", base)
    base_model = adapt_input_for_model("google/nano-banana", base)

    assert "allow_fallback_model" not in nano2
    assert "safety_filter_level" not in nano2
    assert "google_search" not in pro
    assert pro["safety_filter_level"] == "block_only_high"
    assert set(base_model) == {"prompt", "image_input", "aspect_ratio", "output_format"}


def test_capacity_rescue_downshifts_transient_4k_pro_request() -> None:
    pred_input = {"resolution": "4K", "prompt": "p"}
    detail = {"failure_type": "UPSTREAM_TRANSIENT"}

    assert can_use_pro_capacity_rescue("google/nano-banana-pro", pred_input, detail) is True
    assert build_pro_capacity_rescue_input(pred_input) == {
        "resolution": "1K",
        "prompt": "p",
        "allow_fallback_model": True,
        "safety_filter_level": "block_only_high",
    }


def test_log_composition_writes_prompt_and_ledger(tmp_path: Path) -> None:
    output = tmp_path / "frames/composed/f_001_gen.png"
    deps = CompositionLedgerDependencies(
        project_dir=lambda: tmp_path,
        current_run_id=lambda: "run-1",
        current_phase=lambda: "phase_5",
        log=lambda *_args, **_kwargs: None,
    )

    log_composition(
        output_path=str(output),
        prompt="A rooftop frame",
        model="google/nano-banana-2",
        prediction_id="pred-1",
        reference_images=["/tmp/ref.png"],
        success=True,
        deps=deps,
        aspect_ratio="16:9",
        seed=42,
        duration_ms=9,
    )

    prompt_path = output.parent / "prompts/f_001_gen_prompt.txt"
    ledger_path = tmp_path / "logs/production_coordinator/composition_ledger.jsonl"
    entry = json.loads(ledger_path.read_text(encoding="utf-8").splitlines()[0])
    assert prompt_path.read_text(encoding="utf-8") == "A rooftop frame"
    assert entry["run_id"] == "run-1"
    assert entry["frame_id"] == "f_001"
    assert entry["reference_images"] == ["ref.png"]


def test_build_prediction_error_writes_failure_report_and_event(tmp_path: Path) -> None:
    events: list[dict[str, Any]] = []

    def emit_event(_project_dir: Path, **payload: Any) -> None:
        events.append(payload)

    deps = PredictionErrorDependencies(
        project_dir=lambda: tmp_path,
        current_run_id=lambda: "run-1",
        current_phase=lambda: "phase_5",
        emit_event=emit_event,
        log=lambda *_args, **_kwargs: None,
    )

    report = build_prediction_error(
        {"id": "pred-1", "model": "m", "error": "timeout (E004)", "logs": ""},
        "original",
        deps=deps,
    )

    failure_path = tmp_path / "logs/prediction_failures/pred-1.json"
    assert report["failure_type"] == "TIMEOUT"
    assert json.loads(failure_path.read_text(encoding="utf-8"))["original_prompt"] == "original"
    assert events[0]["event"] == "prediction_failure"


def test_generate_with_fallback_returns_first_success(tmp_path: Path) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    compositions: list[dict[str, Any]] = []
    downloads: list[tuple[str, Path]] = []

    async def predict(model: str, pred_input: dict[str, Any], _headers: dict[str, Any]) -> dict[str, Any]:
        calls.append((model, pred_input))
        return {
            "id": "pred-1",
            "status": "succeeded",
            "output": ["https://example.test/out.png"],
            "metrics": {"seed": 7},
        }

    async def poll(_prediction_id: str, _headers: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError("poll should not be needed for an immediate success")

    async def download(url: str, output: Path) -> None:
        downloads.append((url, output))

    deps = GenerateFallbackDependencies(
        log=lambda *_args, **_kwargs: None,
        replicate_predict=predict,
        poll_replicate_prediction=poll,
        build_prediction_error=lambda _pred, _prompt: {},
        log_composition=lambda **payload: compositions.append(payload),
        download_file=download,
    )

    result = asyncio.run(
        generate_with_fallback(
            {"prompt": "p", "resolution": "1K", "allow_fallback_model": True},
            {"Authorization": "Bearer token"},
            tmp_path / "out.png",
            "p",
            [],
            "16:9",
            time.monotonic(),
            deps=deps,
        model_chain=[" google/nano-banana-2-lite ", " "],
        )
    )

    assert result["success"] is True
    assert result["seed"] == 7
    assert calls == [("google/nano-banana-2-lite", {"prompt": "p", "resolution": "1K"})]
    assert downloads == [("https://example.test/out.png", tmp_path / "out.png")]
    assert compositions[0]["success"] is True


def test_generate_with_fallback_retries_safety_flagged_success(tmp_path: Path, monkeypatch) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    sleeps: list[int] = []
    compositions: list[dict[str, Any]] = []
    downloads: list[tuple[str, Path]] = []
    responses = [
        {
            "id": "pred-1",
            "status": "succeeded",
            "output": ["https://example.test/nsfw-1.png"],
            "nsfw_content_detected": True,
        },
        {
            "id": "pred-2",
            "status": "succeeded",
            "output": ["https://example.test/nsfw-2.png"],
            "moderation": {"blocked": True, "reason": "IMAGE_SAFETY"},
        },
        {
            "id": "pred-3",
            "status": "succeeded",
            "output": ["https://example.test/out.png"],
            "metrics": {"seed": 11},
        },
    ]

    async def no_sleep(seconds: int) -> None:
        sleeps.append(seconds)

    async def predict(model: str, pred_input: dict[str, Any], _headers: dict[str, Any]) -> dict[str, Any]:
        calls.append((model, pred_input))
        return dict(responses[len(calls) - 1])

    async def poll(_prediction_id: str, _headers: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError("poll should not be needed for immediate terminal payloads")

    async def download(url: str, output: Path) -> None:
        downloads.append((url, output))

    monkeypatch.setattr("web.sidecar_replicate.asyncio.sleep", no_sleep)
    deps = GenerateFallbackDependencies(
        log=lambda *_args, **_kwargs: None,
        replicate_predict=predict,
        poll_replicate_prediction=poll,
        build_prediction_error=lambda _pred, _prompt: {},
        log_composition=lambda **payload: compositions.append(payload),
        download_file=download,
    )

    result = asyncio.run(
        generate_with_fallback(
            {"prompt": "p", "resolution": "1K"},
            {"Authorization": "Bearer token"},
            tmp_path / "out.png",
            "p",
            [],
            "16:9",
            time.monotonic(),
            deps=deps,
            model_chain=["google/nano-banana-2-lite"],
        )
    )

    assert result["success"] is True
    assert result["prediction_id"] == "pred-3"
    assert len(calls) == 3
    assert sleeps == [5, 10]
    assert downloads == [("https://example.test/out.png", tmp_path / "out.png")]
    assert [entry["success"] for entry in compositions] == [False, False, True]
    assert [entry.get("error") for entry in compositions[:2]] == ["SAFETY_FILTER", "SAFETY_FILTER"]
