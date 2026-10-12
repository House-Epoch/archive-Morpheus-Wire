import json
import sqlite3
from pathlib import Path

import pytest

from pipeline.directing import director_boards as db
from pipeline.directing.story_context import StoryContext
from tests.support.director_runtime import director



def _png(path: Path) -> None:
    import os
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.frombytes("RGB", (80, 80), os.urandom(80 * 80 * 3)).save(path)


def _project(root: Path, *, seconds: float, events: list[dict], nodes: dict[str, dict]) -> StoryContext:
    (root / "project.json").write_text(json.dumps({"meta": {"conversation_context": {"agreed_duration_seconds": seconds}}}))
    store = root / "story_atom" / "proj_x" / "store.db"
    store.parent.mkdir(parents=True)
    con = sqlite3.connect(store)
    con.execute("create table nodes (cid text, fields text, is_current int)")
    con.executemany("insert into nodes values (?, ?, 1)", [(cid, json.dumps(f)) for cid, f in nodes.items()])
    con.commit()
    con.close()
    return StoryContext(
        project_id="p", name="Test", scope="trailer", media_style="live_clear", aspect_ratio="16:9",
        cast={"cast_runner": {"name": "The Runner", "description": "lean courier"}},
        locations={"loc_market": {"name": "the market"}, "loc_alley": {"name": "the alley"}},
        events=events)


def _event(n: int, place: str, **extra) -> dict:
    return {"cid": f"chr_{n:04d}", "line": f"cast_runner moves through {place}", "location_id": place,
            "participants": ["cast_runner", place], "cast_ids": ["cast_runner"], **extra}


def _plates(root: Path, *rels: str) -> None:
    for rel in rels:
        _png(root / "references" / rel)


def test_clips_end_at_natural_seams_and_never_pass_thirty_seconds(tmp_path: Path) -> None:
    events = [_event(i, "loc_market") for i in range(1, 5)] + [_event(5, "loc_alley"), _event(6, "loc_alley")]
    nodes = {e["cid"]: {"lane": "lane_1"} for e in events}
    nodes["arc_runner"] = {"cast_id": "cast_runner", "turns": [{"chr_id": "chr_0006"}]}
    ctx = _project(tmp_path, seconds=60, events=events, nodes=nodes)   # 10 s per moment

    boards = db.plan_boards(tmp_path, ctx)
    # Three market moments fill 30 s; the fourth starts a new clip; the alley is a new place; chr_0006 is an arc turn.
    assert [b.moments for b in boards] == [["chr_0001", "chr_0002", "chr_0003"], ["chr_0004"], ["chr_0005"], ["chr_0006"]]
    assert all(b.duration <= db.CLIP_MAX_SECONDS for b in boards)
    assert all(len(b.shots) == db.SHOTS_PER_BOARD for b in boards)


def test_a_short_contained_moment_is_not_padded(tmp_path: Path) -> None:
    events = [_event(1, "loc_market"), _event(2, "loc_alley")]
    ctx = _project(tmp_path, seconds=8, events=events, nodes={e["cid"]: {"lane": "lane_1"} for e in events})
    boards = db.plan_boards(tmp_path, ctx)
    assert [b.duration for b in boards] == [4.0, 4.0]
    assert db.clip_seconds(boards[0]) == 4


def test_boards_carry_the_state_the_moment_calls_for_and_lead_the_clip(tmp_path: Path) -> None:
    events = [_event(1, "loc_market", dialogue=[{"cid": "dlg_0001"}])]
    nodes = {"chr_0001": {"lane": "lane_1"},
             "state_runner_wet": {"cast_id": "cast_runner", "name": "rain-soaked", "applies": ["chr_0001"]},
             "dlg_0001": {"speaker": "cast_runner", "line": "Run.", "delivery": "breathless whisper", "mode": "spoken"}}
    ctx = _project(tmp_path, seconds=6, events=events, nodes=nodes)
    _plates(tmp_path, "cast/cast_runner.png", "cast/state_runner_wet.png", "locations/loc_market.png",
            "locations/loc_market_tour.png", "style/moodboard.png")

    board = db.plan_boards(tmp_path, ctx)[0]
    assert board.cast[0]["state"] == "rain-soaked"
    assert board.references == ["references/cast/state_runner_wet.png", "references/locations/loc_market.png",
                                "references/locations/loc_market_tour.png", "references/style/moodboard.png"]

    prompt = db.clip_prompt(tmp_path, ctx, board)
    assert prompt.index("board_01.png") < prompt.index("state_runner_wet.png")
    assert 'The Runner (on screen, lips synced; breathless whisper) says: "Run."' in prompt

    calls = []

    class Adapter:
        def model_capabilities(self, model):
            return {"model": model, "max_image_references": 14}

        def render_image(self, **kwargs):
            calls.append(kwargs)
            _png(kwargs["destination"])

        def render_video(self, **kwargs):
            calls.append(kwargs)
            kwargs["destination"].parent.mkdir(parents=True, exist_ok=True)
            kwargs["destination"].write_bytes(b"0" * 20_000)

    assert db.render_clips(tmp_path, ctx, Adapter())["failed"] == [{"board": "board_01", "error": "its Director Board is not rendered yet"}]
    assert db.render_boards(tmp_path, ctx, Adapter(), director=director(tmp_path))["made"] == ["board_01"]
    calls.clear()
    result = db.render_clips(tmp_path, ctx, Adapter(), director=director(tmp_path))
    assert result["made"] == ["board_01"]
    assert calls[0]["references"][0] == board.image(tmp_path)
    assert calls[0]["duration"] == 6
    assert db.render_clips(tmp_path, ctx, Adapter())["kept"] == ["board_01"]   # deterministic: never twice


def test_a_creators_photo_becomes_the_plate_and_lists_what_to_redo(tmp_path: Path) -> None:
    from pipeline.media.reference_plates import swap_plate

    nodes = {"state_runner_wet": {"cast_id": "cast_runner", "name": "rain-soaked"}}
    ctx = _project(tmp_path, seconds=6, events=[_event(1, "loc_market")], nodes=nodes)
    photo = tmp_path / "references" / "dropbox" / "actor.jpg"
    _png(photo)
    result = swap_plate(tmp_path, ctx, "cast_runner", photo)
    assert result == {"plate": "references/cast/cast_runner.png", "redo": ["state_runner_wet"]}
    assert (tmp_path / result["plate"]).is_file()
    with pytest.raises(ValueError):
        swap_plate(tmp_path, ctx, "cast_nobody", photo)


def test_a_person_plate_carries_the_authored_age_body(tmp_path: Path) -> None:
    from pipeline.media.reference_plates import plan_plates

    nodes = {"age_runner_adult": {
        "band": "adult",
        "build": "lean through the waist",
        "height": "171 cm",
        "face": "long oval face",
        "hair": "cut just below the jaw. Colour belongs to cast_runner.",
        "marks": "freckle cluster beneath the left eye",
        "edges": [{"type": "belongs_to", "to": "cast_runner"}],
    }}
    ctx = _project(tmp_path, seconds=6, events=[_event(1, "loc_market")], nodes=nodes)
    ctx.cast = {"cast_runner": {
        "cid": "cast_runner", "name": "The Runner", "gender": "female",
        "description": "harbor engineer", "eyes": "grey-green", "hair": "dark ash brown", "skin": "freckled beige",
    }}
    prompt = {p.cid: p for p in plan_plates(tmp_path, ctx)}["cast_runner"].prompt
    assert prompt.lower().startswith("live action")
    assert "minimal neutral clothing" in prompt
    assert prompt.index("Full-body shot") < prompt.index("Subject:")
    assert prompt.index("Subject:") < prompt.index("build=lean through the waist")
    assert "build=lean through the waist" in prompt
    assert "height=171 cm" in prompt
    assert "face=long oval face" in prompt
    assert "marks=freckle cluster beneath the left eye" in prompt
    assert "eyes=grey-green" in prompt
    assert "belongs to cast_runner" not in prompt


def test_a_place_plate_carries_the_authored_orbital(tmp_path: Path) -> None:
    from pipeline.media.reference_plates import plan_plates

    ctx = _project(tmp_path, seconds=6, events=[_event(1, "loc_market")], nodes={})
    ctx.locations = {"loc_dock": {
        "cid": "loc_dock", "name": "the dry dock",
        "description": "a recessed concrete chamber",
        "facing": "toward the sea gate",
        "orbital": {"000": "the mouth between concrete abutments", "180": "the landward apron"},
    }}
    prompt = {p.cid: p for p in plan_plates(tmp_path, ctx)}["loc_dock"].prompt
    assert prompt.lower().startswith("live action")
    assert "One empty wide establishing identity reference" in prompt
    assert "Location reference grid" not in prompt
    assert prompt.index("One empty wide establishing") < prompt.index("Subject:")
    assert prompt.index("Subject:") < prompt.index("bearing_000=")
    assert "bearing_000=the mouth between concrete abutments" in prompt
    assert "bearing_180=the landward apron" in prompt
    assert "facing=toward the sea gate" in prompt
    assert "a recessed concrete chamber" in prompt


def test_people_are_clothed_and_a_named_landmark_is_shared(tmp_path: Path) -> None:
    from pipeline.media.reference_plates import plan_plates

    ctx = _project(tmp_path, seconds=6, events=[_event(1, "loc_market")], nodes={})
    ctx.locations = {"loc_tower": {"name": "the lighthouse"}, "loc_rocks": {"name": "the rocks below the lighthouse"}}
    (tmp_path / "references").mkdir(exist_ok=True)
    (tmp_path / "references" / "notes.json").write_text('{"cast_runner": "a yellow oilskin coat"}', encoding="utf-8")
    plates = {p.cid: p for p in plan_plates(tmp_path, ctx)}
    runner = plates["cast_runner"].prompt
    assert "minimal neutral clothing" in runner and "a yellow oilskin coat" in runner
    assert "never a caricature" in runner  # live-action style
    order = [p.cid for p in plan_plates(tmp_path, ctx)]
    assert order.index("loc_tower") < order.index("loc_rocks")
    assert plates["loc_rocks"].base == tmp_path / "references" / "locations" / "loc_tower.png"
    assert plates["loc_tower"].base is None
