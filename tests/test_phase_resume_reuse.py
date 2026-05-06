import os
import sys
import types
from pathlib import Path

import run_pipeline


def _write_resume_project(base: Path, *, downstream_current: bool) -> None:
    creative = base / "creative_output"
    scenes = creative / "scenes"
    scenes.mkdir(parents=True)
    (creative / "outline_skeleton.md").write_text(
        "///SCENE: id=scene_01 | title=Test | location=loc_test | cast=cast_test\n",
        encoding="utf-8",
    )
    scene_draft = scenes / "scene_01_draft.md"
    scene_draft.write_text(("/// cast:cast_test | cam:medium\n" + "draft line\n" * 40), encoding="utf-8")
    creative_output = creative / "creative_output.md"
    creative_output.write_text("creative output\n" * 120, encoding="utf-8")

    graph = base / "graph" / "narrative_graph.json"
    image_prompt = base / "frames" / "prompts" / "f_001_image.json"
    video_prompt = base / "video" / "prompts" / "f_001_video.json"
    dialogue_report = base / "logs" / "pipeline" / "dialogue_confirmation_report.json"
    for path in (graph, image_prompt, video_prompt, dialogue_report):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")

    now = 1_700_000_000
    os.utime(creative_output, (now, now))
    os.utime(scene_draft, (now + 20, now + 20))
    output_mtime = now + 40 if downstream_current else now + 10
    for path in (graph, image_prompt, video_prompt, dialogue_report):
        os.utime(path, (output_mtime, output_mtime))


def _mute_phase2_gates(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SINGLE_STAGE_MANIFEST", "0")
    monkeypatch.setattr(run_pipeline, "quality_gate_phase_2", lambda _project_dir: [])
    fake_counterwave = types.SimpleNamespace(
        collect_phase2_schema_counter_signals=lambda _project_dir: [],
        counter_signals_to_issues=lambda _signals: [],
    )
    monkeypatch.setitem(sys.modules, "graph.prose_schema_counterwave", fake_counterwave)


def test_phase2_reuse_allows_stale_creative_output_when_phase3_outputs_are_current(tmp_path, monkeypatch):
    _write_resume_project(tmp_path, downstream_current=True)
    _mute_phase2_gates(monkeypatch)

    issues = run_pipeline._phase_2_reuse_issues(tmp_path)

    assert "creative_output.md is stale relative to scene drafts" not in issues


def test_phase2_reuse_flags_stale_creative_output_when_downstream_outputs_are_old(tmp_path, monkeypatch):
    _write_resume_project(tmp_path, downstream_current=False)
    _mute_phase2_gates(monkeypatch)

    issues = run_pipeline._phase_2_reuse_issues(tmp_path)

    assert "creative_output.md is stale relative to scene drafts" in issues
