from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from pypdf import PdfReader

from pipeline.testbed.cli import doctor, parse_args, run_testbed
from pipeline.testbed.evidence import flatten_json, flatten_json_delta
from pipeline.testbed.envelope import EnvelopeBusyError, LocalEnvelope, local_only_environment


def test_cli_is_live_by_default_and_smoke_is_explicit() -> None:
    live = parse_args(["--project-dir", ".", "--through-phase", "0"])
    assert live.smoke is False

    assert parse_args(["--smoke"]).smoke is True
    assert parse_args(["-smoke"]).smoke is True


def test_live_requires_project_and_smoke_rejects_live_project() -> None:
    with pytest.raises(ValueError, match="requires --project-dir"):
        run_testbed(parse_args(["--through-phase", "0"]))
    with pytest.raises(ValueError, match="isolated project"):
        run_testbed(parse_args(["--smoke", "--project-dir", "."]))


def test_live_field_inventory_is_content_free_without_consent() -> None:
    rows = flatten_json(
        {"prompt": "private story text", "tokens": 12, "ok": True},
        include_content=False,
    )
    by_path = {row["field"]: row for row in rows}

    assert "private story text" not in by_path["$/prompt"]["value"]
    assert "sha256=" in by_path["$/prompt"]["value"]
    assert by_path["$/tokens"]["value"] == "12"
    assert by_path["$/ok"]["value"] == "true"


def test_json_delta_lists_changed_new_and_deleted_fields() -> None:
    rows = flatten_json_delta(
        {"same": 1, "changed": "old", "gone": True},
        {"same": 1, "changed": "new", "added": [2]},
        include_content=True,
    )
    by_path = {row["field"]: row for row in rows}

    assert "$/same" not in by_path
    assert by_path["$/changed"]["value"] == "new"
    assert by_path["$/gone"]["type"] == "deleted"
    assert by_path["$/added/0"]["value"] == "2"


def test_local_environment_strips_remote_stores_but_keeps_provider_keys(monkeypatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "must-not-leak")
    monkeypatch.setenv("DATABASE_URL", "must-not-leak")
    monkeypatch.setenv("XAI_API_KEY", "provider-remains-opt-in")

    with local_only_environment():
        assert "SUPABASE_URL" not in os.environ
        assert "DATABASE_URL" not in os.environ
        assert os.environ["MORPHEUSWIRE_GRAPH_SOURCE"] == "local"
        assert os.environ["XAI_API_KEY"] == "provider-remains-opt-in"

    assert os.environ["SUPABASE_URL"] == "must-not-leak"
    assert os.environ["DATABASE_URL"] == "must-not-leak"


def test_local_envelope_fences_writers_and_records_jobs(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    first = LocalEnvelope(project)
    second = LocalEnvelope(project)
    lease = first.acquire_writer(owner="first")

    with pytest.raises(EnvelopeBusyError, match="project writer is busy"):
        second.acquire_writer(owner="second")

    job_id = first.create_job(run_id="run-1", mode="local", actor="first", requested={})
    first.record_event(job_id, {"event": "stage_started", "phase": 0})
    first.finish_job(job_id, status="passed", result={"status": "passed"})
    assert first.release_writer(lease)
    replacement = second.acquire_writer(owner="second")
    assert replacement.fence_version == lease.fence_version + 1
    second.release_writer(replacement)

    status = first.status()
    assert status["remotePersistence"] == "disabled"
    assert status["jobs"][0]["status"] == "passed"


def test_doctor_reports_vendor_status_without_failures() -> None:
    payload = doctor(parse_args(["--doctor"]))

    assert "vendors" in payload
    assert payload["vendors"]["spatialLang"]["artifacts"]
    check_names = {check["name"] for check in payload["checks"]}
    assert {"vendor_spatial_pin", "vendor_spatial_artifacts", "vendor_story_atom"} <= check_names
    vendor_checks = [check for check in payload["checks"] if check["name"].startswith("vendor_")]
    assert all(check["status"] != "failed" for check in vendor_checks), vendor_checks


def test_full_smoke_writes_stage_evidence_terminal_logs_and_pdf(tmp_path: Path) -> None:
    args = parse_args(
        [
            "--smoke",
            "--run-id",
            "pytest-smoke",
            "--artifact-root",
            str(tmp_path / "run"),
            "--central-docs-dir",
            str(tmp_path / "central"),
        ]
    )

    code, result = run_testbed(args)

    assert code == 0
    assert result["status"] == "passed"
    assert result["completedPhases"] == [0, 1, 2, 3, 4, 5]
    assert result["agentCallCount"] == 8
    assert result["remotePersistence"] == "disabled"
    artifact_dir = Path(result["artifactDir"])
    pdf_path = Path(result["pdfReport"])
    assert pdf_path.read_bytes().startswith(b"%PDF")
    run = json.loads((artifact_dir / "run.json").read_text(encoding="utf-8"))
    assert run["contentPolicy"] == "isolated_smoke_fixture_exact"
    assert [stage["status"] for stage in run["stages"]] == ["passed"] * 6
    assert all(
        all(check["status"] == "passed" for check in stage["checks"])
        for stage in run["stages"]
    )
    events = (artifact_dir / "terminal_events.jsonl").read_text(encoding="utf-8")
    assert events.count('"event":"stage_started"') == 6
    assert events.count('"event":"stage_finished"') == 6
    assert "Mara enters the observatory" not in events
    command = json.loads((artifact_dir / "command.json").read_text(encoding="utf-8"))
    assert command["secretValuesRecorded"] is False
    assert all(isinstance(value, bool) for value in command["environmentPresence"].values())
    first_page = PdfReader(str(pdf_path)).pages[0].extract_text()
    assert "Terminal Pipeline Testbed Report" in first_page
    assert "0 Source freeze passed" in " ".join(first_page.split())
    central_log = Path(run["centralLog"])
    assert central_log.is_file()
    assert "Mara enters the observatory" not in central_log.read_text(encoding="utf-8")
    envelope = LocalEnvelope(result["projectDir"])
    status = envelope.status()
    assert status["jobs"][0]["run_id"] == "pytest-smoke"
    assert status["jobs"][0]["status"] == "passed"
    assert status["writerLease"]["activeNow"] is False
