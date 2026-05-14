from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from web import sidecar_replicate_runtime as runtime


def _deps(tmp_path: Path, events: list[dict[str, Any]] | None = None) -> runtime.SidecarReplicateRuntimeDependencies:
    return runtime.SidecarReplicateRuntimeDependencies(
        get_http_client=lambda: None,
        log=lambda *_args, **_kwargs: None,
        log_event=lambda *_args, **_kwargs: None,
        log_exception=lambda *_args, **_kwargs: None,
        log_exception_with_context=lambda *_args, **_kwargs: None,
        replicate_trace_fields=lambda payload: {"trace": True, **payload},
        tail_text=lambda text: text[-4:],
        project_dir=lambda: tmp_path,
        current_run_id=lambda: "run_1",
        current_phase=lambda: "phase_5",
        emit_event=lambda _project_dir, **payload: events.append(payload) if events is not None else None,
    )


def test_runtime_ledger_and_prediction_error_use_project_context(tmp_path: Path) -> None:
    events: list[dict[str, Any]] = []
    deps = _deps(tmp_path, events)

    runtime.log_composition(
        output_path=str(tmp_path / "frames/composed/f_001_gen.png"),
        prompt="frame prompt",
        model="google/nano-banana-2",
        prediction_id="pred_1",
        reference_images=[],
        success=True,
        deps=deps,
        aspect_ratio="16:9",
    )
    failure = runtime.build_prediction_error(
        {"id": "pred_2", "model": "m", "error": "timeout (E004)", "logs": ""},
        "original prompt",
        deps=deps,
    )

    ledger_path = tmp_path / "logs/production_coordinator/composition_ledger.jsonl"
    failure_path = tmp_path / "logs/prediction_failures/pred_2.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8").splitlines()[0])
    report = json.loads(failure_path.read_text(encoding="utf-8"))

    assert ledger["run_id"] == "run_1"
    assert ledger["phase"] == "phase_5"
    assert failure["failure_type"] == "TIMEOUT"
    assert report["original_prompt"] == "original prompt"
    assert events[0]["event"] == "prediction_failure"


def test_runtime_upload_wrapper_passes_api_dependencies(tmp_path: Path, monkeypatch) -> None:
    captured: dict[str, Any] = {}

    async def fake_upload(file_path: Path, *, deps: Any) -> str:
        captured["file_path"] = file_path
        captured["deps"] = deps
        return "replicate://asset"

    monkeypatch.setattr(runtime._replicate, "upload_to_replicate", fake_upload)

    result = asyncio.run(runtime.upload_to_replicate(tmp_path / "asset.png", deps=_deps(tmp_path)))

    assert result == "replicate://asset"
    assert captured["file_path"] == tmp_path / "asset.png"
    assert captured["deps"].get_http_client() is None
    assert captured["deps"].tail_text("abcdef") == "cdef"
