import json

import pytest

from pipeline.local_runner import LocalPipelineRunner, LocalRunnerError


def _project(root):
    (root / "source_files").mkdir(parents=True)
    (root / "story_atom").mkdir()
    (root / "project.json").write_text(json.dumps({
        "id": "proj_local_handoff",
        "name": "Local Handoff",
        "slug": "local_handoff",
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
        "current_phase": "world",
        "phases": {
            "intake": {"status": "pending"},
            "world": {"status": "completed"},
            "scenes": {"status": "pending"},
            "shots": {"status": "pending"},
            "media": {"status": "pending"},
        },
    }), encoding="utf-8")
    (root / "story_context.json").write_text(json.dumps({
        "project_id": "proj_local_handoff",
        "name": "Local Handoff",
        "scope": "film",
        "media_style": "live_clear",
        "aspect_ratio": "16:9",
        "events": [
            {"cid": "chr_0002", "seq": 2, "line": "second"},
            {"cid": "chr_0001", "seq": 1, "line": "first"},
        ],
    }), encoding="utf-8")


def test_local_runner_persists_ordered_chr_handoff_without_story_atom_waves(tmp_path):
    _project(tmp_path)
    runner = LocalPipelineRunner(tmp_path)

    scenes = runner.run_stage_scenes()
    assert scenes["bypassed"] is True
    assert scenes["handoff"]["source"] == "story_atom.wave_3_5_chr"
    assert scenes["handoff"]["chronology_ids"] == ["chr_0002", "chr_0001"]

    shots = runner.run_stage_shots()
    assert shots["bypassed"] is True
    receipt = json.loads((tmp_path / "morpheus_director_handoff.json").read_text(encoding="utf-8"))
    assert receipt["authority"] == "morpheus.directors_only"
    assert receipt["chronology_sequences"] == [2, 1]


@pytest.mark.asyncio
async def test_paid_stages_refuse_without_the_creators_go_ahead(tmp_path):
    _project(tmp_path)
    runner = LocalPipelineRunner(tmp_path)
    runner.run_stage_scenes()
    runner.run_stage_shots()
    for stage in (runner.run_moodboard, runner.run_render_references, runner.run_render_frames, runner.run_render_video):
        with pytest.raises(LocalRunnerError, match="No provider job was submitted"):
            await stage()


@pytest.mark.asyncio
async def test_boards_then_clips_run_in_order_and_persist_receipts(tmp_path, monkeypatch):
    from pipeline.directing import director_boards
    from pipeline.media import higgsfield_cli_adapter

    _project(tmp_path)
    calls = []

    def fake(name):
        def run(root, context, adapter, *, redo=(), progress=None):
            calls.append((name, tuple(redo)))
            return {"made": [f"{name}_01"], "kept": [], "failed": []}
        return run

    monkeypatch.setattr(director_boards, "render_boards", fake("boards"))
    monkeypatch.setattr(director_boards, "render_clips", fake("clips"))
    monkeypatch.setattr(higgsfield_cli_adapter, "HiggsfieldCLIAdapter", lambda: object())
    runner = LocalPipelineRunner(tmp_path, media_authorized=True)
    runner.run_stage_scenes()
    runner.run_stage_shots()
    frames = await runner.run_render_frames()
    video = await runner.run_render_video(redo={"board_01"})

    assert calls == [("boards", ()), ("clips", ("board_01",))]
    assert frames["made"] == ["boards_01"] and video["made"] == ["clips_01"]
    execution = json.loads((tmp_path / "morpheus_director_execution.json").read_text(encoding="utf-8"))
    assert list(execution["stages"]) == ["frame_director", "video_director"]
    assert execution["stages"]["video_director"]["status"] == "completed"


def test_reference_renders_keep_the_handoff_current_but_story_edits_do_not(tmp_path):
    _project(tmp_path)
    path = tmp_path / "story_context.json"
    context = {**json.loads(path.read_text(encoding="utf-8")), "locations": {}, "props": {},
               "cast": {"cast_a": {"cid": "cast_a", "name": "A"}}}
    path.write_text(json.dumps(context), encoding="utf-8")
    LocalPipelineRunner(tmp_path).run_stage_scenes()

    # A references render attaches images to the story's entities.
    context["cast"]["cast_a"]["reference_image"] = "cast/composites/cast_a_ref.png"
    context["cast"]["cast_a"]["direction_variants"] = ["locations/variants/x.png"]
    # Project settings are not story either.
    context.update(scope="trailer", media_style="chiaroscuro_live", name="Renamed")
    path.write_text(json.dumps(context), encoding="utf-8")
    LocalPipelineRunner(tmp_path)._verify_handoff_current()

    context["events"][0]["line"] = "rewritten"
    path.write_text(json.dumps(context), encoding="utf-8")
    with pytest.raises(LocalRunnerError, match="story changed"):
        LocalPipelineRunner(tmp_path)._verify_handoff_current()


def test_only_an_approved_stage_opens_the_media_gate(tmp_path, monkeypatch):
    import os

    _project(tmp_path)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED", raising=False)
    LocalPipelineRunner(tmp_path)._prepare_local_execution()
    assert os.environ.get("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED") is None
    LocalPipelineRunner(tmp_path, media_authorized=True)._prepare_local_execution()
    assert os.environ.get("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED") == "1"
