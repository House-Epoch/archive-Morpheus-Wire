from __future__ import annotations

import json

from core.telemetry import (
    LEGACY_PHASE_ENV,
    LEGACY_RUN_ID_ENV,
    PHASE_ENV,
    RUN_ID_ENV,
    activate_run_context,
    build_request_headers,
    current_phase,
    current_run_id,
    emit_event,
    with_run_context,
)


def test_run_context_drives_headers_and_env(monkeypatch) -> None:
    monkeypatch.delenv(RUN_ID_ENV, raising=False)
    monkeypatch.delenv(PHASE_ENV, raising=False)
    monkeypatch.delenv(LEGACY_RUN_ID_ENV, raising=False)
    monkeypatch.delenv(LEGACY_PHASE_ENV, raising=False)

    with activate_run_context(run_id="run-a", phase="phase-1"):
        assert current_run_id() == "run-a"
        assert current_phase() == "phase-1"
        assert build_request_headers(frame_id="f_001", asset_id="asset-a") == {
            "X-MorpheusWire-Run-Id": "run-a",
            "X-MorpheusWire-Phase": "phase-1",
            "X-MorpheusWire-Frame-Id": "f_001",
            "X-MorpheusWire-Asset-Id": "asset-a",
        }
        assert with_run_context({"EXISTING": "1"}) == {
            "EXISTING": "1",
            RUN_ID_ENV: "run-a",
            PHASE_ENV: "phase-1",
            LEGACY_RUN_ID_ENV: "run-a",
            LEGACY_PHASE_ENV: "phase-1",
        }

    assert current_run_id() == ""
    assert current_phase() == ""


def test_run_context_prefers_canonical_env_and_falls_back_to_legacy(monkeypatch) -> None:
    monkeypatch.delenv(RUN_ID_ENV, raising=False)
    monkeypatch.delenv(PHASE_ENV, raising=False)
    monkeypatch.setenv(LEGACY_RUN_ID_ENV, "legacy-run")
    monkeypatch.setenv(LEGACY_PHASE_ENV, "legacy-phase")

    assert current_run_id() == "legacy-run"
    assert current_phase() == "legacy-phase"

    monkeypatch.setenv(RUN_ID_ENV, "canonical-run")
    monkeypatch.setenv(PHASE_ENV, "canonical-phase")

    assert current_run_id() == "canonical-run"
    assert current_phase() == "canonical-phase"


def test_emit_event_writes_project_telemetry_jsonl(tmp_path) -> None:
    entry = emit_event(
        tmp_path,
        event="phase_started",
        level="INFO",
        run_id="run-a",
        phase="phase-1",
        frame_id="f_001",
        details={"phase_number": 1},
    )

    assert entry["event"] == "phase_started"
    assert entry["phase_number"] == 1

    events_path = tmp_path / "logs" / "telemetry" / "events.jsonl"
    rows = [json.loads(line) for line in events_path.read_text().splitlines()]
    assert rows == [entry]
