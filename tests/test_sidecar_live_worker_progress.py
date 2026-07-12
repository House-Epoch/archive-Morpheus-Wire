from __future__ import annotations

import web.sidecar_app as server


def test_live_worker_count_overlays_eventually_consistent_disk_progress(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(server, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(server, "load_json", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        server,
        "pipeline_runtime_progress",
        lambda *_args, **_kwargs: {
            "subProgress": {"kind": "frames", "done": 0, "expected": 24},
        },
    )

    assert server._job_sub_progress(
        5,
        pipeline_job_status={
            "status": "running",
            "payload": {"completedCount": 2},
        },
    ) == {"kind": "frames", "done": 2, "expected": 24}


def test_live_worker_count_falls_back_to_durable_message_when_payload_lags(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(server, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(server, "load_json", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        server,
        "pipeline_runtime_progress",
        lambda *_args, **_kwargs: {
            "subProgress": {"kind": "frames", "done": 0, "expected": 24},
        },
    )

    assert server._job_sub_progress(
        5,
        pipeline_job_status={
            "status": "running",
            "message": "Composing frames (4 of 24)...",
            "payload": {"completedCount": 0},
        },
    ) == {"kind": "frames", "done": 4, "expected": 24}
