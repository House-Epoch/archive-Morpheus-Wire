from __future__ import annotations

import asyncio
import importlib
import json
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path


def _load_worker(monkeypatch):
    sys.modules.pop("workers.supabase_pipeline_worker", None)
    import workers.supabase_pipeline_worker as worker

    return importlib.reload(worker)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(sock.getsockname()[1])


def test_worker_health_server_serves_json(monkeypatch) -> None:
    port = _free_port()
    monkeypatch.setenv("SCREENWIRE_WORKER_HEALTH_ENABLED", "1")
    monkeypatch.setenv("SCREENWIRE_WORKER_HEALTH_HOST", "127.0.0.1")
    monkeypatch.setenv("SCREENWIRE_WORKER_HEALTH_PORT", str(port))
    worker = _load_worker(monkeypatch)

    async def _exercise() -> str:
        server = await worker._start_worker_health_server()
        assert server is not None
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.write(b"GET /health HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
            await writer.drain()
            response = await reader.read()
            writer.close()
            await writer.wait_closed()
        finally:
            server.close()
            await server.wait_closed()
        return response.decode("utf-8", errors="ignore")

    response = asyncio.run(_exercise())

    assert "200 OK" in response
    assert '"mode":"worker"' in response
    assert '"status":"ok"' in response


def test_project_manifest_progress_treats_missing_clips_as_incomplete_phase_six(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Worker Progress",
                    "phases": {f"phase_{idx}": {"status": "complete"} for idx in range(7)},
                "frames": [{"frameId": "f_001", "generatedImagePath": "frames/composed/f_001_gen.png"}],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    image_path = tmp_path / "frames" / "composed" / "f_001_gen.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(b"png")

    worker = _load_worker(monkeypatch)

    active_phase, progress, message = worker._project_manifest_progress(tmp_path, 6)

    assert active_phase == 6
    assert progress == 75
    assert message == "Generating approved video clips (0/1 complete)..."


def test_railway_start_defaults_to_queue_execution_mode() -> None:
    script = Path("bin/start-service.sh").read_text(encoding="utf-8")

    assert 'export SCREENWIRE_EXECUTION_MODE="${SCREENWIRE_EXECUTION_MODE:-queue}"' in script


def test_python_entrypoints_default_to_queue_execution_mode() -> None:
    assert 'SCREENWIRE_EXECUTION_MODE") or "queue"' in Path("server.py").read_text(encoding="utf-8")
    assert 'SCREENWIRE_EXECUTION_MODE") or "queue"' in Path("web_gateway.py").read_text(encoding="utf-8")


def test_local_dev_checks_backend_supabase_env_names() -> None:
    script = Path("bin/local-dev.sh").read_text(encoding="utf-8")

    assert "SUPABASE_URL SUPABASE_SERVICE_ROLE_KEY" in script
    assert "SCREENWIRE_SUPABASE_URL SCREENWIRE_SUPABASE_ANON_KEY" not in script
    assert 'export SCREENWIRE_EXECUTION_MODE="${SCREENWIRE_EXECUTION_MODE:-queue}"' in script
    assert "MORPHEUSWIRE_DOTENV_LOADED=1" in script
    # Default flipped to 0 in commit 4ad4756 ("safer queue defaults") so a
    # developer's local worker does not race the production worker pool for
    # live customer jobs. Opt-in is explicit via SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1.
    assert 'SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS="${SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS:-0}"' in script
    assert 'SCREENWIRE_WORKER_ORIGIN="${SCREENWIRE_WORKER_ORIGIN:-local-dev}"' in script
    assert 'SCREENWIRE_WORKER_NAME="${SCREENWIRE_WORKER_NAME:-local-' in script


def test_runtime_dotenv_loaders_respect_shared_guard() -> None:
    guarded_sources = [
        Path("server.py"),
        Path("web_gateway.py"),
        Path("run_pipeline.py"),
        Path("create_project.py"),
        Path("workers/supabase_pipeline_worker.py"),
        Path("llm/xai_client.py"),
        Path("scripts/sync_projects_to_supabase.py"),
    ]

    for path in guarded_sources:
        source = path.read_text(encoding="utf-8")
        assert 'os.getenv("MORPHEUSWIRE_DOTENV_LOADED")' in source, path
        assert 'os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"' in source, path


def test_local_dev_worker_claim_guard_honors_explicit_env(monkeypatch) -> None:
    worker = _load_worker(monkeypatch)

    monkeypatch.setenv("SCREENWIRE_LOCAL_DEV", "1")
    monkeypatch.delenv("SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS", raising=False)
    assert worker._local_queue_claims_blocked() is True

    monkeypatch.setenv("SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS", "1")
    assert worker._local_queue_claims_blocked() is False

    monkeypatch.delenv("SCREENWIRE_LOCAL_DEV", raising=False)
    monkeypatch.delenv("SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS", raising=False)
    assert worker._local_queue_claims_blocked() is False


def test_worker_progress_payload_stamps_worker_identity(monkeypatch) -> None:
    monkeypatch.setenv("SCREENWIRE_WORKER_NAME", "local-test-worker")
    monkeypatch.setenv("SCREENWIRE_WORKER_ORIGIN", "local-dev")
    worker = _load_worker(monkeypatch)

    payload = worker.JobProgressState(target_phase=3).snapshot_payload(target_phase=3)

    assert payload["workerName"] == "local-test-worker"
    assert payload["workerOrigin"] == "local-dev"


def test_worker_pipeline_command_supports_skeleton_only(monkeypatch) -> None:
    worker = _load_worker(monkeypatch)

    command = worker._build_pipeline_command("demo_project", 1, skeleton_only=True)

    assert command[0] == sys.executable
    assert command[1].endswith("run_pipeline.py")
    assert command[2:] == [
        "--project",
        "demo_project",
        "--resume",
        "--through-phase",
        "1",
        "--skeleton-only",
        "--live",
    ]


def test_worker_progress_checkpoint_tolerates_concatenated_marker_values(monkeypatch) -> None:
    worker = _load_worker(monkeypatch)
    state = worker.JobProgressState(target_phase=3)

    state.apply_checkpoint({
        "kind": "cast",
        "id": "cast_nova",
        "status": "succeeded",
        "attempts": "2[graph_generate_assets]",
        "duration_ms": "3255[graph_generate_assets]",
    })

    assert state.completed_items[0]["attempts"] == 2
    assert state.completed_items[0]["durationMs"] == 3255


def test_successful_worker_completion_clears_only_stale_invalidations(monkeypatch, tmp_path: Path) -> None:
    worker = _load_worker(monkeypatch)
    workspace_state = tmp_path / "logs" / "ui_workspace_state.json"
    workspace_state.parent.mkdir(parents=True, exist_ok=True)
    workspace_state.write_text(
        json.dumps(
            {
                "pipelineInvalidations": {
                    "phase_1": {"phase": 1, "dirtyAt": "2026-04-24T19:20:00+00:00"},
                    "phase_2": {"phase": 2, "dirtyAt": "2026-04-24T19:20:00+00:00"},
                    "phase_3": {"phase": 3, "dirtyAt": "2026-04-24T19:22:00+00:00"},
                    "phase_4": {"phase": 4, "dirtyAt": "2026-04-24T19:20:00+00:00"},
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    worker._clear_successful_job_invalidations(
        tmp_path,
        3,
        datetime(2026, 4, 24, 19, 21, tzinfo=timezone.utc),
    )

    state = json.loads(workspace_state.read_text(encoding="utf-8"))
    assert set(state["pipelineInvalidations"]) == {"phase_3", "phase_4"}
