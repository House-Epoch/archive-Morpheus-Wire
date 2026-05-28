from __future__ import annotations

import json

from scripts.generate_full_pipeline_outputs_log_report import build_report


def test_full_pipeline_outputs_log_report_generates_text_only_pdf(tmp_path) -> None:
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    (project_dir / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectId": "project-a",
                "frames": [
                    {
                        "frameId": "f_001",
                        "generatedImagePath": "frames/f_001.png",
                        "videoPath": "video/f_001.mp4",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    logs_dir = project_dir / "logs"
    logs_dir.mkdir()
    (logs_dir / "pipeline_events.jsonl").write_text(
        json.dumps({"timestamp": "2026-05-27T00:00:00Z", "event": "phase_started", "level": "info"})
        + "\n",
        encoding="utf-8",
    )
    events_json = tmp_path / "events.json"
    events_json.write_text(
        json.dumps([{"created_at": "2026-05-27T00:01:00Z", "event": "api_done", "details": {"frame_id": "f_001"}}]),
        encoding="utf-8",
    )
    api_json = tmp_path / "api.json"
    api_json.write_text(
        json.dumps([{"created_at": "2026-05-27T00:02:00Z", "provider": "xai", "api_name": "chat", "success": True}]),
        encoding="utf-8",
    )
    output = tmp_path / "report.pdf"

    summary = build_report(
        project_dir=project_dir,
        output=output,
        project_id="project-a",
        job_key="phase_2",
        events_json=events_json,
        api_logs_json=api_json,
    )

    assert output.exists()
    assert output.read_bytes().startswith(b"%PDF")
    assert summary["event_count"] == 1
    assert summary["api_call_count"] == 1
    assert summary["media_reference_count"] >= 2
