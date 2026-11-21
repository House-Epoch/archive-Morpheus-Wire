"""The frame and video director loops: inspect each render, tune once when needed, carry the ending forward."""
from __future__ import annotations

import json

from pipeline.directing import director_boards as db
from tests.support import director_runtime as double
from tests.test_director_boards import _event
from tests.test_director_revision_contract import Media, project


def _two_boards(root):
    # Two places, so two boards in story order.
    events = [_event(1, "loc_market"), _event(2, "loc_alley")]
    ctx = project(root, events=events)
    from tests.test_director_boards import _plates
    _plates(root, "locations/loc_alley.png", "locations/loc_alley_tour.png")
    return ctx


def test_each_board_is_inspected_and_its_ending_opens_the_next(tmp_path):
    double.INSPECTIONS.clear()
    double.TASKS.clear()
    ctx, media = _two_boards(tmp_path), Media()
    result = db.render_boards(tmp_path, ctx, media, director=double.director(tmp_path))
    assert result["made"] == ["board_01", "board_02"] and not result["failed"]

    # Every board was looked at, in order, and its inspection was saved beside it.
    assert [i["subject"] for i in double.INSPECTIONS] == ["board_01", "board_02"]
    saved = json.loads((tmp_path / "frames/director_boards/board_01.inspection.json").read_text())
    assert saved["end_state"] == "board_01 ends at the doorway."

    # Board 2's cells were directed knowing how board 1 ended; board 1's knew nothing before it.
    first = [t for t in double.TASKS if t["locked"].get("frame_id", "").startswith("board_01")]
    second = [t for t in double.TASKS if t["locked"].get("frame_id", "").startswith("board_02")]
    assert first and all("PREVIOUS_OBSERVATION" not in t for t in first)
    assert second and all(t["PREVIOUS_OBSERVATION"]["end_state"] == "board_01 ends at the doorway." for t in second)


def test_a_board_that_fails_a_check_is_tuned_once_then_reinspected(tmp_path):
    double.INSPECTIONS.clear()
    double.TUNE_ONCE.add("board_01")
    ctx, media = project(tmp_path), Media()
    result = db.render_boards(tmp_path, ctx, media, director=double.director(tmp_path))
    assert result["tuned"] == ["board_01"] and result["made"] == ["board_01"]
    tune = [call for call in media.images if call["job_key"] == "board_tune:board_01"]
    assert len(tune) == 1 and "Fix the map labels." in tune[0]["prompt"]
    assert tune[0]["references"][0].name.startswith("board_01")  # the edit starts from the rendered board
    assert [i["subject"] for i in double.INSPECTIONS] == ["board_01", "board_01"]


def test_each_clip_opens_from_how_the_previous_clip_ended(tmp_path):
    double.INSPECTIONS.clear()
    ctx, media = _two_boards(tmp_path), Media()
    db.render_boards(tmp_path, ctx, media, director=double.director(tmp_path))
    result = db.render_clips(tmp_path, ctx, media, director=double.director(tmp_path))
    assert result["made"] == ["board_01", "board_02"]
    assert (tmp_path / "video/clips/clip_01.inspection.json").is_file()
    clip_tasks = [json.loads(p.read_text())["result"] for p in (tmp_path / "work/director_calls").glob("*.decision.json")
                  if "clip_id" in json.loads(p.read_text())["result"]]
    second = next(t for t in clip_tasks if t["clip_id"] == "clip_board_02")
    first = next(t for t in clip_tasks if t["clip_id"] == "clip_board_01")
    assert first["previous_clip_artifact_id"] is None
    assert second["previous_clip_artifact_id"] == "clip_01" and second["previous_observation_id"] == "observation_clip_01"


def test_the_studio_shows_a_board_with_its_inspection_beside_it(tmp_path):
    from pipeline.studio_view import _boards

    ctx, media = _two_boards(tmp_path), Media()
    db.render_boards(tmp_path, ctx, media, director=double.director(tmp_path))
    assert (tmp_path / "frames/director_boards/board_01.inspection.json").is_file()
    assert [b["id"] for b in _boards(tmp_path)] == ["board_01", "board_02"]


def test_a_clip_that_skips_its_board_is_retaken_once(tmp_path):
    double.INSPECTIONS.clear()
    ctx, media = _two_boards(tmp_path), Media()
    db.render_boards(tmp_path, ctx, media, director=double.director(tmp_path))
    double.OFF_BOARD_ONCE.add("clip_01")
    result = db.render_clips(tmp_path, ctx, media, director=double.director(tmp_path))
    assert result["retaken"] == ["board_01"] and result["made"] == ["board_01", "board_02"]
    retake = [v for v in media.clips if v["job_key"] == "video_retake:board_01"]
    assert len(retake) == 1 and "RETAKE: the previous take did not follow the board" in retake[0]["prompt"]
    assert "clip_01 stops before the turn" in retake[0]["prompt"]
    assert [i["subject"] for i in double.INSPECTIONS if i["subject"].startswith("clip")] == ["clip_01", "clip_01", "clip_02"]


def test_the_next_clip_is_told_a_gap_at_the_join_is_a_cut(tmp_path):
    ctx, media = _two_boards(tmp_path), Media()
    db.render_boards(tmp_path, ctx, media, director=double.director(tmp_path))
    board = db.plan_boards(tmp_path, ctx)[1]
    task = db.clip_task(tmp_path, board, "r" * 64, {"clip": "clip_01", "observation": "o", "end_state": "outside"})
    assert task["JOIN_RULE"] == db.JOIN_RULE and "not missing context" in task["JOIN_RULE"]
    assert "JOIN_RULE" not in db.clip_task(tmp_path, db.plan_boards(tmp_path, ctx)[0], "r" * 64, None)
