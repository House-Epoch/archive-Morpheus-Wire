from __future__ import annotations

import json

from scripts.generate_full_pipeline_outputs_log_report import build_report


def test_full_pipeline_outputs_log_report_generates_pdf(tmp_path) -> None:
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
    # No frames/composed or frames/prompts → contact sheet renders nothing, but
    # the keys are always present so downstream summaries are stable.
    assert summary["frame_contact_sheet_count"] == 0


def test_full_pipeline_outputs_log_report_embeds_frame_contact_sheet(tmp_path) -> None:
    from PIL import Image

    project_dir = tmp_path / "project"
    (project_dir / "frames" / "prompts").mkdir(parents=True)
    (project_dir / "frames" / "composed").mkdir(parents=True)
    (project_dir / "cast").mkdir(parents=True)
    (project_dir / "graph").mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text(
        json.dumps({"projectId": "project-b"}), encoding="utf-8"
    )
    (project_dir / "graph" / "narrative_graph.json").write_text(
        json.dumps(
            {
                "frame_order": ["f_001", "f_002"],
                "frames": {"f_001": {"scene_id": "s1"}, "f_002": {"scene_id": "s1"}},
            }
        ),
        encoding="utf-8",
    )
    # One real input/reference image; a second referenced path is missing and
    # must be skipped without aborting the strip.
    Image.new("RGB", (64, 48), (10, 20, 30)).save(project_dir / "cast" / "hero.png")
    for fid in ("f_001", "f_002"):
        Image.new("RGB", (128, 72), (40, 80, 160)).save(
            project_dir / "frames" / "composed" / f"{fid}_gen.png"
        )
        (project_dir / "frames" / "prompts" / f"{fid}_image.json").write_text(
            json.dumps(
                {
                    "prompt": f"exact image prompt for {fid}",
                    "reference_images": ["cast/hero.png", "cast/missing.png"],
                    "out_path": f"frames/composed/{fid}_gen.png",
                }
            ),
            encoding="utf-8",
        )

    output = tmp_path / "report.pdf"
    summary = build_report(
        project_dir=project_dir, output=output, project_id="project-b", job_key="phase_5"
    )

    assert output.exists()
    assert output.read_bytes().startswith(b"%PDF")
    assert summary["frame_contact_sheet_count"] == 2
    assert summary["frame_contact_sheet_with_output"] == 2
    # hero.png resolves; cast/missing.png is silently skipped.
    assert summary["frame_contact_sheet_with_inputs"] == 2
