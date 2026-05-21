from __future__ import annotations

import json
from pathlib import Path

from scripts import local_ui_pipeline_harness as harness


def test_parse_env_file_handles_exports_and_quotes(tmp_path: Path) -> None:
    env_path = tmp_path / "central.env"
    env_path.write_text(
        "\n".join(
            [
                "# comment",
                "export SUPABASE_URL='https://example.supabase.co'",
                'MORPHEUSWIRE_DEV_USER_EMAIL="test@example.com"',
                "XAI_API_KEY=xai-value",
            ]
        ),
        encoding="utf-8",
    )

    parsed = harness.parse_env_file(env_path)

    assert parsed["SUPABASE_URL"] == "https://example.supabase.co"
    assert parsed["MORPHEUSWIRE_DEV_USER_EMAIL"] == "test@example.com"
    assert parsed["XAI_API_KEY"] == "xai-value"


def test_redaction_covers_urls_and_nested_payloads() -> None:
    redacted_url = harness.redact_url("http://localhost:3000/path?access_token=abc&ok=1")
    assert "access_token=%3Credacted%3E" in redacted_url
    assert "ok=1" in redacted_url

    payload = harness.sanitize(
        {
            "Authorization": "Bearer secret",
            "nested": {"service_role_key": "secret"},
            "script": "window.localStorage.setItem('token', 'secret')",
        }
    )

    assert payload["Authorization"] == "<redacted>"
    assert payload["nested"]["service_role_key"] == "<redacted>"
    assert str(payload["script"]).startswith("<script redacted")


def test_local_project_dir_prefers_host_artifact_root_for_container_paths(tmp_path: Path) -> None:
    session = {"user": {"id": "user-1"}}
    project_id = "project-1"
    expected = tmp_path / "runtime" / "projects" / "user-1" / project_id

    resolved = harness.local_project_dir(
        {"SCREENWIRE_PROJECTS_ROOT": "/data/projects"},
        session,
        project_id,
        tmp_path,
    )

    assert resolved == expected


def test_html_report_is_letter_framed_and_tabled(tmp_path: Path) -> None:
    state = harness.HarnessState(run_id="run-test", artifact_dir=tmp_path)
    recorder = harness.Recorder(state)
    recorder.append(
        harness.ApiCall(
            sequence=1,
            started_at="2026-05-21T00:00:00+00:00",
            surface="gateway",
            label="health",
            method="GET",
            url="http://localhost:3000/health",
            status_code=200,
            ok=True,
            duration_ms=12,
            request_bytes=0,
            response_bytes=32,
        )
    )
    artifacts = {
        "files": {
            "graph": {"path": "graph/narrative_graph.json", "exists": True, "bytes": 123}
        },
        "unexpected_audit_artifacts": [],
        "token_usage": {
            "record_count": 1,
            "path": "logs/token_usage.jsonl",
            "totals": {
                "calls": 1,
                "input_tokens": 100,
                "output_tokens": 25,
                "cached_input_tokens": 20,
                "reasoning_tokens": 0,
                "total_tokens": 125,
                "input_cost_usd": 0.0002,
                "cached_input_cost_usd": 0.000004,
                "output_cost_usd": 0.00015,
                "reasoning_cost_usd": 0.0,
                "estimated_cost_usd": 0.00035,
            },
            "by_phase": [
                {
                    "phase": "1",
                    "calls": 1,
                    "input_tokens": 100,
                    "cached_input_tokens": 20,
                    "output_tokens": 25,
                    "reasoning_tokens": 0,
                    "total_tokens": 125,
                    "input_cost_usd": 0.0002,
                    "cached_input_cost_usd": 0.000004,
                    "output_cost_usd": 0.00015,
                    "reasoning_cost_usd": 0.0,
                    "estimated_cost_usd": 0.00035,
                }
            ],
            "by_phase_round_frame": [],
        },
    }

    report_path = harness.write_html_report(
        state,
        {"frontend_url": "http://localhost:5173", "local_only": True},
        artifacts,
    )
    report_json = harness.write_json_report(
        state,
        {"frontend_url": "http://localhost:5173", "local_only": True},
        artifacts,
    )

    html_text = report_path.read_text(encoding="utf-8")
    assert "@page { size: Letter; margin: 0; }" in html_text
    assert "API Call Table" in html_text
    assert "Token Cost Diagnostics" in html_text
    assert "Input $" in html_text
    assert "Cached $" in html_text
    assert "Output $" in html_text
    assert "<table class=\"api\">" in html_text
    payload = json.loads(report_json.read_text(encoding="utf-8"))
    assert payload["status"] == "running"
    assert payload["token_usage"]["totals"]["input_cost_usd"] == 0.0002
    assert payload["token_usage"]["totals"]["cached_input_cost_usd"] == 0.000004


def test_token_usage_summary_groups_phase_round_and_frame(tmp_path: Path) -> None:
    project_dir = tmp_path / "project"
    log_dir = project_dir / "logs"
    log_dir.mkdir(parents=True)
    (log_dir / "token_usage.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "provider": "xai",
                        "model": "grok-4.20-multi-agent-0309",
                        "request_kind": "responses",
                        "input_tokens": 100,
                        "output_tokens": 50,
                        "reasoning_tokens": 10,
                        "estimated_cost_usd": 0.00056,
                        "metadata": {
                            "phase": "3",
                            "round": "2",
                            "frame_id": "f_001",
                            "agent_name": "blocking_agent",
                        },
                    }
                ),
                json.dumps(
                    {
                        "provider": "xai",
                        "model": "grok-4.20-multi-agent-0309",
                        "request_kind": "responses",
                        "input_tokens": 40,
                        "output_tokens": 20,
                        "estimated_cost_usd": 0.0002,
                        "metadata": {
                            "phase": "3",
                            "round": "2",
                            "item_id": "f_001",
                            "agent_name": "shot_description",
                        },
                    }
                ),
            ]
        ),
        encoding="utf-8",
    )

    summary = harness.token_usage_summary(project_dir)

    assert summary["record_count"] == 2
    assert summary["totals"]["input_tokens"] == 140
    assert summary["totals"]["output_tokens"] == 70
    assert summary["totals"]["total_tokens"] == 220
    assert summary["totals"]["input_cost_usd"] == 0.000175
    assert summary["totals"]["output_cost_usd"] == 0.000175
    assert summary["by_phase"][0]["phase"] == "3"
    assert summary["by_round"][0]["round"] == "2"
    assert summary["by_frame"][0]["frame_id"] == "f_001"


def test_token_usage_summary_splits_cached_input_cost(tmp_path: Path) -> None:
    project_dir = tmp_path / "project"
    log_dir = project_dir / "logs"
    log_dir.mkdir(parents=True)
    (log_dir / "token_usage.jsonl").write_text(
        json.dumps(
            {
                "provider": "xai",
                "model": "grok-4.3-latest",
                "request_kind": "chat",
                "input_tokens": 100,
                "cached_input_tokens": 20,
                "output_tokens": 50,
                "reasoning_tokens": 10,
                "metadata": {
                    "phase": "3",
                    "round": "1",
                    "frame_id": "f_001",
                    "agent_name": "shot_description",
                },
            }
        ),
        encoding="utf-8",
    )

    summary = harness.token_usage_summary(project_dir)

    totals = summary["totals"]
    assert totals["input_tokens"] == 100
    assert totals["cached_input_tokens"] == 20
    assert totals["input_cost_usd"] == 0.0001
    assert totals["cached_input_cost_usd"] == 0.000004
    assert totals["output_cost_usd"] == 0.000125
    assert totals["reasoning_cost_usd"] == 0.000025
    assert totals["estimated_cost_usd"] == 0.000254
