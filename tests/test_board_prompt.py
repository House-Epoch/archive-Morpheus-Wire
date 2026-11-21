"""A Director Board prompt: the style, the creator's preset verbatim, this board, then its chr_ moments."""
from __future__ import annotations

from pathlib import Path

from pipeline.directing import director_boards as db
from tests.test_director_boards import _event, _plates, _project


def _board(root: Path):
    events = [_event(1, "loc_market"),
              _event(2, "loc_market", line="cast_runner ducks from loc_market into loc_alley with prop_box held.",
                     participants=["cast_runner", "loc_market", "loc_alley", "prop_box"], prop_ids=["prop_box"])]
    nodes = {
        "state_runner_dry": {"cast_id": "cast_runner", "kind": "wardrobe", "name": "dressed for work",
                             "applies": ["chr_0001", "chr_0002"]},
        "state_runner_wet": {"cast_id": "cast_runner", "kind": "condition", "name": "soaked by rain",
                             "applies": ["chr_0001", "chr_0002"]},
    }
    ctx = _project(root, seconds=8, events=events, nodes=nodes)
    ctx.props = {"prop_box": {"name": "the box"}}
    _plates(root, "cast/cast_runner.png", "cast/state_runner_dry.png", "cast/state_runner_wet.png",
            "props/prop_box.png", "locations/loc_market.png", "locations/loc_market_tour.png",
            "locations/loc_alley.png", "locations/loc_alley_tour.png")
    return ctx, db.plan_boards(root, ctx)[0]


def test_the_prompt_is_style_then_preset_then_board_then_its_moments(tmp_path):
    ctx, board = _board(tmp_path)
    prompt = db.board_prompt(tmp_path, ctx, board)
    preset = db.board_preset()
    assert preset.startswith("Board as:Director") and "6. Quality and Validation Requirements" in preset
    order = [prompt.index(mark) for mark in ("DIRECTOR BOARD PRESET:", preset, "THIS BOARD:", "STORY MOMENTS FROM THE GRAPH")]
    assert order == sorted(order) and prompt.startswith("live action")

    moments = prompt[prompt.index("STORY MOMENTS FROM THE GRAPH"):]
    # Each chr_ line is humanized and timestamped, and its ingredients are tagged to the attached images.
    assert "2. [00:04.0–00:08.0] chr_0002 [anchored by S04, S05, S06]: The Runner ducks from the market into the alley with the box held." in moments
    # Cast, props, places: one sheet each, then the moodboard if there is one.
    assert [Path(r).name.split("_")[0] for r in board.references] == ["cast", "props", "locations"]
    assert ("location: loc_market = the market (Image 3, row 1, panel 1), tour (Image 3, row 1, panel 2)"
            " -> loc_alley = the alley (Image 3, row 2, panel 1), tour (Image 3, row 2, panel 2)") in moments
    assert "props: prop_box = the box (Image 2, row 1, panel 1)" in moments
    assert "   row 2: the alley - panels: 1 loc_alley, 2 loc_alley_tour" in prompt


def test_a_moment_in_the_rain_shows_the_condition_plate_not_the_dry_outfit(tmp_path):
    ctx, board = _board(tmp_path)
    assert "references/cast/state_runner_wet.png" in db.ingredient_plates(board)
    assert "references/cast/state_runner_dry.png" not in db.ingredient_plates(board)
    assert "cast_runner = The Runner, soaked by rain (Image 1, row 1, panel 1)" in db.board_prompt(tmp_path, ctx, board)


def test_the_director_is_told_the_board_references_are_pinned(tmp_path):
    ctx, board = _board(tmp_path)
    task = db.frame_task(tmp_path, ctx, board, board.shots[0], "r" * 64)
    assert task["reference_selection"] == "locked"
    pinned = task["TARGET_FRAME"]["pinned_references"]
    assert [p["binding_id"] for p in pinned] == [r["binding_id"] for r in task["reference_library"]]
    assert set(pinned[0]) == {"binding_id", "artifact_id", "variant_id", "role"}


def test_every_touched_person_and_prop_is_an_input(tmp_path):
    events = [_event(1, "loc_market", participants=["cast_runner", "cast_guard", "loc_market", "mode_box_open"])]
    nodes = {"state_runner_dry": {"cast_id": "cast_runner", "kind": "wardrobe", "name": "working",
                                  "applies": ["chr_0001"], "carried": ["prop_lamp"]},
             "mode_box_open": {"prop_id": "prop_box", "name": "open"}}
    ctx = _project(tmp_path, seconds=6, events=events, nodes=nodes)
    ctx.cast["cast_guard"] = {"name": "The Guard", "description": "night watch"}
    ctx.props = {"prop_box": {"name": "the box"}, "prop_lamp": {"name": "the lamp"}}
    ctx.variants = {"mode_box_open": {"name": "open", "owner": "prop_box"}}
    _plates(tmp_path, "cast/cast_runner.png", "cast/cast_guard.png", "cast/state_runner_dry.png",
            "props/prop_box.png", "props/mode_box_open.png", "props/prop_lamp.png", "locations/loc_market.png")
    assert db.touched(tmp_path, ctx, ctx.events) == (["cast_runner", "cast_guard"], ["prop_box", "prop_lamp"])
    board = db.plan_boards(tmp_path, ctx)[0]
    for ref in ("cast/state_runner_dry.png", "cast/cast_guard.png", "props/prop_box.png", "props/mode_box_open.png",
                "props/prop_lamp.png", "locations/loc_market.png"):
        assert f"references/{ref}" in db.ingredient_plates(board), ref
    assert len(board.references) == 3  # three sheets carry all seven plates


def test_a_board_that_falls_back_stays_4k_at_its_quality():
    from pipeline.media.higgsfield_cli_adapter import recovery_attempts

    board_args = ["--variant", "flare", "--quality", "high", "--resolution", "4k", "--aspect_ratio", "16:9"]
    assert recovery_attempts(["nano_banana_2_1"], board_args, editing=True) == [
        ("gpt_image_2_5", ["--aspect_ratio", "16:9", "--resolution", "4k", "--variant", "flare", "--quality", "high"])]
    assert recovery_attempts(["gpt_image_2_5"], board_args, editing=True) == [
        ("nano_banana_2_1", ["--aspect_ratio", "16:9", "--resolution", "4k"])]


def test_six_long_cell_directions_still_fit_the_renderer(tmp_path):
    ctx, board = _board(tmp_path)
    sentence = "Mara stands at the seaward edge of the quay with the lantern held out over the dark water. "
    for shot in board.shots:
        shot.direction = {"renderer_prompt": sentence * 40, "shot": {}}
    prompt = db.board_prompt(tmp_path, ctx, board)
    assert len(prompt) <= db.BOARD_PROMPT_CHARS
    # Every cell keeps some of its direction, cut at a whole sentence.
    assert prompt.count(sentence.strip()) >= len(board.shots)
