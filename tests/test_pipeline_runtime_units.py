"""Unit tests for pipeline.runtime helpers (timer, agent invoker, server)."""

import json
import subprocess
from types import SimpleNamespace

import pytest

from pipeline.runtime import agent_invoker, server
from pipeline.runtime.agent_invoker import (
    AgentRunFailure,
    _phase_timeout_from_env,
    check_agent_result,
    run_agent,
    setup_agent_invoker,
)
from pipeline.runtime.timer import Timer


# ── Timer ───────────────────────────────────────────────────────────────────


def test_timer_elapsed_str_never_renders_sixty_seconds(monkeypatch):
    timer = Timer()
    monkeypatch.setattr(timer, "start", 0.0)
    monkeypatch.setattr("pipeline.runtime.timer.time.time", lambda: 119.7)
    assert timer.elapsed_str() == "2m 0s"


def test_timer_elapsed_str_minute_split(monkeypatch):
    timer = Timer()
    monkeypatch.setattr(timer, "start", 0.0)
    monkeypatch.setattr("pipeline.runtime.timer.time.time", lambda: 95.4)
    assert timer.elapsed_str() == "1m 35s"


# ── Agent invoker ───────────────────────────────────────────────────────────


def test_phase_timeout_env_default_is_none(monkeypatch):
    monkeypatch.delenv("MORPHEUSWIRE_AGENT_TIMEOUT_SECONDS", raising=False)
    assert _phase_timeout_from_env() is None


def test_phase_timeout_env_parses_positive_seconds(monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_AGENT_TIMEOUT_SECONDS", "900")
    assert _phase_timeout_from_env() == 900
    monkeypatch.setenv("MORPHEUSWIRE_AGENT_TIMEOUT_SECONDS", "not-a-number")
    assert _phase_timeout_from_env() is None
    monkeypatch.setenv("MORPHEUSWIRE_AGENT_TIMEOUT_SECONDS", "0")
    assert _phase_timeout_from_env() is None


def test_run_agent_retries_once_on_failure(tmp_path, monkeypatch):
    prompt_file = tmp_path / "prompt.md"
    prompt_file.write_text("Do the work.", encoding="utf-8")
    calls: list[list[str]] = []

    def fake_stream(cmd, **kwargs):
        calls.append(list(cmd))
        returncode = 1 if len(calls) == 1 else 0
        return subprocess.CompletedProcess(cmd, returncode=returncode, stdout="", stderr="")

    monkeypatch.setattr(agent_invoker, "_stream_subprocess", fake_stream)
    result = run_agent("unit_agent", str(prompt_file), project_dir=tmp_path)

    assert len(calls) == 2
    assert result.returncode == 0


def test_run_agent_returns_failure_after_second_failure(tmp_path, monkeypatch):
    prompt_file = tmp_path / "prompt.md"
    prompt_file.write_text("Do the work.", encoding="utf-8")
    calls: list[int] = []

    def fake_stream(cmd, **kwargs):
        calls.append(1)
        return subprocess.CompletedProcess(cmd, returncode=3, stdout="", stderr="boom")

    monkeypatch.setattr(agent_invoker, "_stream_subprocess", fake_stream)
    result = run_agent("unit_agent", str(prompt_file), project_dir=tmp_path)

    assert len(calls) == 2
    assert result.returncode == 3


def test_check_agent_result_raises_on_failure_to_halt_phase(tmp_path):
    setup_agent_invoker(project_dir=tmp_path)
    failing = subprocess.CompletedProcess(["agent"], returncode=2, stdout="", stderr="crash")

    with pytest.raises(AgentRunFailure):
        check_agent_result("unit_agent", failing, Timer())


def test_check_agent_result_passes_on_success(tmp_path):
    setup_agent_invoker(project_dir=tmp_path)
    ok = subprocess.CompletedProcess(["agent"], returncode=0, stdout="", stderr="")

    check_agent_result("unit_agent", ok, Timer())


# ── Server lifecycle ────────────────────────────────────────────────────────


def _write_manifest(tmp_path, project_id="proj-123", project_name="Demo"):
    (tmp_path / "project_manifest.json").write_text(
        json.dumps({"projectId": project_id, "projectName": project_name}),
        encoding="utf-8",
    )


def test_server_already_running_rejects_other_projects_sidecar(tmp_path, monkeypatch):
    """O16 regression: an orphaned sidecar for a DIFFERENT project is not reused."""
    _write_manifest(tmp_path, project_id="proj-123")
    monkeypatch.setattr(server, "_server_health_responds", lambda: True)
    monkeypatch.setattr(
        server,
        "_running_server_project_identity",
        lambda: ("proj-OTHER", "Other Project"),
    )

    assert server._server_already_running(tmp_path) is False


def test_server_already_running_accepts_matching_project(tmp_path, monkeypatch):
    _write_manifest(tmp_path, project_id="proj-123")
    monkeypatch.setattr(server, "_server_health_responds", lambda: True)
    monkeypatch.setattr(
        server,
        "_running_server_project_identity",
        lambda: ("proj-123", "Demo"),
    )

    assert server._server_already_running(tmp_path) is True


def test_server_already_running_without_local_identity_keeps_legacy_probe(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "_server_health_responds", lambda: True)
    assert server._server_already_running(tmp_path) is True
    assert server._server_already_running(None) is True


def test_server_already_running_false_when_health_down(tmp_path, monkeypatch):
    _write_manifest(tmp_path)
    monkeypatch.setattr(server, "_server_health_responds", lambda: False)
    assert server._server_already_running(tmp_path) is False


def test_claim_default_project_slot_bumps_dir_mtime(tmp_path):
    import os

    os.utime(tmp_path, (0, 0))
    assert tmp_path.stat().st_mtime == 0
    server._claim_default_project_slot(tmp_path)
    assert tmp_path.stat().st_mtime > 0


def test_claim_default_project_slot_tolerates_missing_dir(tmp_path):
    server._claim_default_project_slot(tmp_path / "nope")
    server._claim_default_project_slot(None)


def test_start_server_adopts_sidecar_after_default_project_flip(tmp_path, monkeypatch):
    """A stale default project (orphaned newest-mtime dir) must not kill the
    run: after the mtime claim the shared sidecar flips to this project and
    gets reused."""
    _write_manifest(tmp_path, project_id="proj-123")
    monkeypatch.setattr(server, "_server_health_responds", lambda: True)
    monkeypatch.setattr(server, "SIDECAR_IDENTITY_RETRY_INTERVAL", 0)
    identities = iter([("proj-OTHER", "Other"), ("proj-OTHER", "Other"), ("proj-123", "Demo")])
    monkeypatch.setattr(server, "_running_server_project_identity", lambda: next(identities))

    def _fail(msg):
        raise AssertionError(f"start_server failed: {msg}")

    monkeypatch.setattr(server, "fail", _fail)
    server.start_server(False, project_dir=tmp_path, logs_dir=tmp_path, run_id="run-1")
    assert server._server_proc is None  # reused, never spawned


def test_start_server_still_fails_on_persistent_foreign_sidecar(tmp_path, monkeypatch):
    _write_manifest(tmp_path, project_id="proj-123")
    monkeypatch.setattr(server, "_server_health_responds", lambda: True)
    monkeypatch.setattr(server, "SIDECAR_IDENTITY_RETRY_INTERVAL", 0)
    monkeypatch.setattr(
        server, "_running_server_project_identity", lambda: ("proj-OTHER", "Other")
    )

    class _Failed(Exception):
        pass

    def _fail(msg):
        raise _Failed(msg)

    monkeypatch.setattr(server, "fail", _fail)
    with pytest.raises(_Failed, match="different"):
        server.start_server(False, project_dir=tmp_path, logs_dir=tmp_path, run_id="run-1")


def test_stop_server_resets_server_proc(monkeypatch):
    fake_proc = SimpleNamespace(
        terminate=lambda: None,
        wait=lambda timeout=None: 0,
        kill=lambda: None,
        pid=4242,
    )
    monkeypatch.setattr(server, "_server_proc", fake_proc)
    monkeypatch.setattr(server, "_server_log_fh", None)

    server.stop_server()

    assert server._server_proc is None
