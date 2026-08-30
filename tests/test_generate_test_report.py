from __future__ import annotations

import json
from pathlib import Path

import pytest

from observability.pipeline_intake import collect_observability
from scripts import generate_test_report as gtr


def _make_project(root: Path) -> Path:
    """A minimal-but-complete pipeline project tree the report can walk."""
    project = root / "test-proj"
    (project / "graph").mkdir(parents=True)
    (project / "frames" / "composed").mkdir(parents=True)
    (project / "frames" / "prompts").mkdir(parents=True)
    (project / "source_files").mkdir(parents=True)
    (project / "logs").mkdir(parents=True)

    (project / "project_manifest.json").write_text(
        json.dumps({"projectId": "test-proj", "frames": [{"frameId": "f_001"}]}), encoding="utf-8"
    )
    (project / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectName": "Test Proj", "frameBudget": "2", "mediaStyle": "live_clear"}),
        encoding="utf-8",
    )
    graph = {
        "scenes": {"scene_01": {"scene_id": "scene_01", "title": "Open", "frame_ids": ["f_001", "f_002"]}},
        "cast": {"cast_a": {"display_name": "A"}},
        "locations": {"loc_a": {"name": "Rooftop"}},
        "props": {},
        "edges": [],
        "frame_order": ["f_001", "f_002"],
        "frames": {
            "f_001": {"frame_id": "f_001", "scene_id": "scene_01", "sequence_index": 1,
                      "location_id": "loc_a", "time_of_day": "night", "camera_facing": "north",
                      "shot_description": "wide establishing", "cast_ids": ["cast_a"],
                      "composed_image_path": "frames/composed/f_001_gen.png", "status": "image_composed"},
            "f_002": {"frame_id": "f_002", "scene_id": "scene_01", "sequence_index": 2,
                      "location_id": "loc_a", "time_of_day": "day", "camera_facing": "south",
                      "shot_description": "close up", "cast_ids": ["cast_a"], "status": "planned"},
        },
    }
    (project / "graph" / "narrative_graph.json").write_text(json.dumps(graph), encoding="utf-8")
    (project / "frames" / "prompts" / "f_001_image.json").write_text(
        json.dumps({"frame_id": "f_001", "prompt": "A cinematic rooftop at night, single subject.",
                    "model": "test-model", "references": ["cast/composites/cast_a_ref.png"]}),
        encoding="utf-8",
    )
    # A real (tiny) PNG so the thumbnail path is exercised.
    from PIL import Image
    Image.new("RGB", (48, 27), (12, 22, 36)).save(project / "frames" / "composed" / "f_001_gen.png")

    (project / "logs" / "prompts.jsonl").write_text(
        json.dumps({"ts": "2026-05-31T00:00:00Z", "kind": "llm", "caller": "phase_3_graph",
                    "model": "x", "prompt": "outline the scene", "response_text": "ok"}) + "\n",
        encoding="utf-8",
    )
    (project / "logs" / "continuity_contacts.jsonl").write_text(
        json.dumps({"ts": "2026-05-31T00:00:01Z", "contact_point": "camera_facing",
                    "frame_id": "f_001", "source": "engine", "camera_facing": "north"}) + "\n",
        encoding="utf-8",
    )
    return project


def test_intake_covers_all_phases_and_frames(tmp_path) -> None:
    project = _make_project(tmp_path)
    obs = collect_observability(project_dir=project, project_id="test-proj")
    counts = obs.summary_counts()
    assert counts["frame_count"] == 2
    assert counts["phase_count"] == 8  # all phases present -> no gaps
    assert counts["image_count"] == 1
    assert obs.tod_drift_scenes == ["scene_01"]  # night vs day in one scene
    # The frame's input prompt + model are surfaced from frames/prompts/*.json.
    assert obs.frames[0].input_prompt.startswith("A cinematic rooftop")
    assert obs.frames[0].model == "test-model"
    assert obs.frames[0].composed_image_rel == "frames/composed/f_001_gen.png"


def test_html_has_strawman_frames_and_phases(tmp_path) -> None:
    project = _make_project(tmp_path)
    obs = collect_observability(project_dir=project, project_id="test-proj")
    html = gtr._build_html(obs, title="Morpheus Wire - Test Report", tests=None)
    assert "@page" in html and "size: Letter" in html      # standard page
    assert "<svg" in html and "strawman" in html           # strawman graph
    assert "Pipeline Phases" in html and "Phase 7 - Export" in html
    assert "A cinematic rooftop at night" in html          # frame input text
    assert "data:image/jpeg;base64," in html               # embedded thumbnail


def test_console_safe_exception_handles_legacy_windows_encoding(monkeypatch) -> None:
    class LegacyStdout:
        encoding = "cp1252"

    monkeypatch.setattr(gtr.sys, "stdout", LegacyStdout())
    rendered = gtr._console_safe_exception(RuntimeError("bad → value"))
    rendered.encode("cp1252")
    assert "bad" in rendered
    assert "\\u2192" in rendered


def test_generate_test_report_fpdf_fallback(tmp_path, monkeypatch) -> None:
    project = _make_project(tmp_path)
    # Force the fpdf2 path so the test is fast and needs no Chromium.
    monkeypatch.setattr(gtr, "_render_html_to_pdf", lambda html_doc, output: False)
    out = tmp_path / "Test_report.pdf"
    summary = gtr.generate_test_report(output=out, project_dir=project, project_id="test-proj",
                                       tests=[{"nodeid": "t::a", "outcome": "passed", "duration": 0.1}])
    assert out.exists()
    assert out.read_bytes().startswith(b"%PDF")
    assert summary["render_engine"] == "fpdf2"
    assert summary["frame_count"] == 2
    assert summary["test_count"] == 1


def test_generate_test_report_no_project_is_tests_only(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(gtr, "_render_html_to_pdf", lambda html_doc, output: False)
    out = tmp_path / "Test_report_session.pdf"
    summary = gtr.generate_test_report(output=out, project_dir=None,
                                       tests=[{"nodeid": "t::b", "outcome": "failed", "duration": 0.2,
                                               "detail": "boom"}])
    assert out.exists()
    assert out.read_bytes().startswith(b"%PDF")
    assert summary["frame_count"] == 0
    assert summary["test_count"] == 1
