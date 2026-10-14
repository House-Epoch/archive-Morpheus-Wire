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
    # Three market moments fill 30 s; the fourth starts a new clip; the alley is a new place. Its two moments fit one
    # clip, so the arc turn at chr_0006 is a beat inside that board, not a cut.
    assert [b.moments for b in boards] == [["chr_0001", "chr_0002", "chr_0003"], ["chr_0004"], ["chr_0005", "chr_0006"]]
    assert all(b.duration <= db.CLIP_MAX_SECONDS for b in boards)
    assert all(len(b.shots) == db.SHOTS_PER_BOARD for b in boards)


def test_a_short_film_in_one_place_is_one_clip_whatever_its_arc_turns(tmp_path: Path) -> None:
    # A 10-second film written as eight moments with arc turns at 2.5 s, 5 s and 8.75 s.
    events = [_event(i, "loc_market") for i in range(1, 9)]
    nodes = {e["cid"]: {"lane": "lane_1"} for e in events}
    nodes["arc_runner"] = {"cast_id": "cast_runner",
                           "turns": [{"chr_id": "chr_0003"}, {"chr_id": "chr_0005"}, {"chr_id": "chr_0008"}]}
    ctx = _project(tmp_path, seconds=10, events=events, nodes=nodes)
    boards = db.plan_boards(tmp_path, ctx)
    assert [b.moments for b in boards] == [[f"chr_000{i}" for i in range(1, 9)]]
    assert [b.duration for b in boards] == [10.0]


def test_a_run_past_the_ceiling_is_cut_at_an_arc_turn_that_leaves_two_whole_clips(tmp_path: Path) -> None:
    events = [_event(i, "loc_market") for i in range(1, 9)]   # 48 s: 6 s per moment
    nodes = {e["cid"]: {"lane": "lane_1"} for e in events}
    nodes["arc_runner"] = {"cast_id": "cast_runner", "turns": [{"chr_id": "chr_0004"}]}
    ctx = _project(tmp_path, seconds=48, events=events, nodes=nodes)
    assert [b.moments for b in db.plan_boards(tmp_path, ctx)] == [
        [f"chr_000{i}" for i in range(1, 4)], [f"chr_000{i}" for i in range(4, 9)]]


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
    assert db.ingredient_plates(board) == ["references/cast/state_runner_wet.png", "references/locations/loc_market.png",
                                           "references/locations/loc_market_tour.png", "references/style/moodboard.png"]
    # One stitched sheet per type, then the moodboard.
    assert [Path(r).name.split("_")[0] for r in board.references] == ["cast", "locations", "moodboard.png"]

    prompt = db.clip_prompt(tmp_path, ctx, board)
    assert prompt.index("board_01.png") < prompt.index(Path(board.references[0]).name) < prompt.index("CAST SHEET")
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
    ctx.variants = {"state_runner_wet": {**nodes["state_runner_wet"], "owner": "cast_runner"}}
    photo = tmp_path / "references" / "dropbox" / "actor.jpg"
    _png(photo)
    result = swap_plate(tmp_path, ctx, "cast_runner", photo)
    assert result == {"plate": "references/cast/cast_runner.png", "redo": ["state_runner_wet"]}
    assert (tmp_path / result["plate"]).is_file()
    with pytest.raises(ValueError):
        swap_plate(tmp_path, ctx, "cast_nobody", photo)


def test_plates_follow_the_sep_1_program_style_then_lead_then_graph(tmp_path: Path) -> None:
    """Each plate: the style's plate sentence, the role's lead instruction, then the authored fields."""
    from pipeline.media.reference_plates import plan_plates
    from pipeline.media.reference_prompts import CAST_BASE_GUARD, CAST_BASE_LEAD, LOCATION_LEAD, PROP_LEAD
    from pipeline.media_style import MEDIA_STYLE_PREFIX

    nodes = {
        "spc_human": {"name": "human", "general": "an ordinary adult human", "female": "a female human body"},
        "state_runner_wet": {"cast_id": "cast_runner", "name": "rain-soaked",
                             "wardrobe": {"top": "oilskin coat", "footwear": "rubber boots"}, "condition": "soaked"},
    }
    ctx = _project(tmp_path, seconds=6, events=[_event(1, "loc_market")], nodes=nodes)
    ctx.variants = {"state_runner_wet": {**nodes["state_runner_wet"], "owner": "cast_runner"}}
    ctx.cast = {"cast_runner": {"cid": "cast_runner", "name": "The Runner", "gender": "female", "genotype": "spc_human",
                                "description": "harbor engineer", "hair": "dark ash brown",
                                "color": {"skin": "freckled beige", "eyes": "grey-green"}}}
    ctx.props = {"prop_core": {"cid": "prop_core", "name": "the voice core", "description": "a brass sphere",
                               "function": "speaks"}}
    ctx.locations = {"loc_dock": {"cid": "loc_dock", "name": "the dry dock", "description": "a recessed concrete chamber",
                                  "orbital": {"000": "the mouth"}}}
    plates = {p.cid: p for p in plan_plates(tmp_path, ctx)}
    style = MEDIA_STYLE_PREFIX["live_clear"].strip()

    cast = plates["cast_runner"].prompt.split("\n")
    assert cast[0] == style and cast[1] == CAST_BASE_LEAD
    # The August program: Story Atom's cast-base fields, one line each, species included.
    assert cast[2:] == ["name: The Runner", "description: harbor engineer",
                        "color: skin: freckled beige; eyes: grey-green", "hair: dark ash brown",
                        "genotype: spc_human", "gender: female", "spc_name: human",
                        "spc_general: an ordinary adult human", CAST_BASE_GUARD]

    state = plates["state_runner_wet"].prompt
    assert "wardrobe: top: oilskin coat; footwear: rubber boots" in state and "condition: soaked" in state

    prop = plates["prop_core"].prompt.split("\n")
    assert prop[1] == PROP_LEAD and prop[2] == "name: the voice core. description: a brass sphere. function: speaks"

    place = plates["loc_dock"].prompt.split("\n")
    assert place[1] == LOCATION_LEAD and place[2] == "name: the dry dock. description: a recessed concrete chamber"


def test_cast_plates_take_story_atoms_packaged_fields_and_the_august_presets(tmp_path: Path) -> None:
    """A cat stays a cat; sourcing notes are dropped; a condition lies on the outfit it cites."""
    from pipeline.media.reference_plates import plan_plates
    from pipeline.media.reference_prompts import CAST_CONDITION_LEAD, CAST_STATE_LOCK

    nodes = {
        "spc_cat": {"name": "domestic cat", "general": "A small quadruped feline with retractable claws and a long tail."},
        "age_tabby_adult": {"build": "Lean adult cat. This build is an authored choice.", "face": "Broad cheeks."},
        "state_tabby_dry": {"kind": "wardrobe", "wardrobe": {"accessory": "a red collar", "register": "pet"}},
        "state_tabby_wet": {"kind": "condition", "condition": "fur slicked by rain",
                            "edges": [{"to": "state_tabby_dry", "type": "cites"}]},
    }
    ctx = _project(tmp_path, seconds=6, events=[_event(1, "loc_market")], nodes=nodes)
    ctx.cast = {"cast_tabby": {"cid": "cast_tabby", "name": "Miso", "genotype": "spc_cat", "gender": "female",
                               "primary_age_id": "age_tabby_adult", "color": {"coat": "orange tabby"}}}
    ctx.variants = {"state_tabby_wet": {"name": "rained on", "owner": "cast_tabby"},
                    "state_tabby_dry": {"name": "at home", "owner": "cast_tabby"}}
    plates = [p for p in plan_plates(tmp_path, ctx) if p.kind == "cast"]
    base = plates[0].prompt
    assert "spc_name: domestic cat" in base and "retractable claws" in base
    assert "build: Lean adult cat." in base and "authored" not in base and "face: Broad cheeks." in base

    dry, wet = plates[-2], plates[-1]
    assert [dry.cid, wet.cid] == ["state_tabby_dry", "state_tabby_wet"]
    assert CAST_STATE_LOCK in dry.prompt and "wardrobe: accessory: a red collar" in dry.prompt
    assert "register" not in dry.prompt
    assert wet.base == tmp_path / "references" / "cast" / "state_tabby_dry.png"
    assert CAST_CONDITION_LEAD in wet.prompt and "condition: fur slicked by rain" in wet.prompt


def test_the_cast_base_takes_story_atoms_package_when_there_is_one(tmp_path: Path) -> None:
    from pipeline.media.reference_plates import packaged_cast_fields

    graph = tmp_path / "story_atom" / "proj_x" / "graph"
    graph.mkdir(parents=True)
    (graph / "generation_packages.json").write_text(json.dumps({"packages": [{
        "package_kind": "cast_base", "cast_id": "cast_a",
        "reference_contract": {"gen_reference": {"generation": {"fields": {"name": "A", "spc_name": "cat"}}}}}]}))
    import core.storyatom_paths as paths
    original = paths.find_story_atom_sandbox
    paths.find_story_atom_sandbox = lambda root: graph.parent
    try:
        assert packaged_cast_fields(tmp_path) == {"cast_a": {"name": "A", "spc_name": "cat"}}
    finally:
        paths.find_story_atom_sandbox = original


def test_a_note_directs_its_plate_and_a_named_landmark_is_shared(tmp_path: Path) -> None:
    from pipeline.media.reference_plates import plan_plates

    ctx = _project(tmp_path, seconds=6, events=[_event(1, "loc_market")], nodes={})
    ctx.locations = {"loc_tower": {"name": "the lighthouse"}, "loc_rocks": {"name": "the rocks below the lighthouse"}}
    (tmp_path / "references").mkdir(exist_ok=True)
    (tmp_path / "references" / "notes.json").write_text('{"cast_runner": "a yellow oilskin coat"}', encoding="utf-8")
    plates = {p.cid: p for p in plan_plates(tmp_path, ctx)}
    assert plates["cast_runner"].prompt.endswith("Director note: a yellow oilskin coat")
    order = [p.cid for p in plan_plates(tmp_path, ctx)]
    assert order.index("loc_tower") < order.index("loc_rocks")
    assert plates["loc_rocks"].base == tmp_path / "references" / "locations" / "loc_tower.png"
    assert plates["loc_tower"].base is None



def test_a_place_tour_is_its_six_authored_degree_views_on_a_2x3_sheet(tmp_path: Path) -> None:
    from pipeline.media.reference_plates import plan_plates, tour_views

    ctx = _project(tmp_path, seconds=6, events=[_event(1, "loc_market")], nodes={})
    views = {f"{b:03d}": f"view {b}" for b in range(0, 360, 60)}
    ctx.locations = {"loc_dock": {"cid": "loc_dock", "name": "the dry dock", "orbital": views, "has_exterior": True}}
    item = {p.key: p for p in plan_plates(tmp_path, ctx)}["tour:loc_dock"]
    assert "--aspect_ratio" in item.args and item.args[item.args.index("--aspect_ratio") + 1] == "21:9"
    assert "orbital (from outside looking in) degree views on a 21:9 2x3 grid" in item.prompt
    assert "[top left cell: orbital 000° (from outside looking in) — view 0]" in item.prompt
    assert "[bottom right cell: orbital 300° (from outside looking in) — view 300]" in item.prompt

    from PIL import Image
    sheet = tmp_path / "references" / "locations" / "loc_dock_tour.png"
    sheet.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (630, 270)).save(sheet)
    item.after(sheet)
    assert [p.name for p in tour_views(tmp_path, "loc_dock")] == [f"loc_dock_orb_{b:03d}.png" for b in range(0, 360, 60)]
    assert Image.open(tour_views(tmp_path, "loc_dock")[0]).size == (210, 135)


def test_director_board_six_anchoring_moments_and_input_one(tmp_path: Path) -> None:
    assert len(db.ANCHOR_LABELS) == 6
    assert db.ANCHOR_LABELS[0] == "1. ESTABLISHING SHOT (Cam A)"
    assert db.ANCHOR_LABELS[-1] == "6. REACTION / LANDING (Cam F)"

    events = [_event(i, "loc_market", line=f"Anchor moment {i}") for i in range(1, 7)]
    ctx = _project(
        tmp_path,
        seconds=30,
        events=events,
        nodes={e["cid"]: {"lane": "lane_1"} for e in events},
    )
    boards = db.plan_boards(tmp_path, ctx)
    assert len(boards) == 1
    assert boards[0].duration == 30.0
    bp = db.board_prompt(tmp_path, ctx, boards[0])
    for label in db.ANCHOR_LABELS:
        assert label in bp
    cp = db.clip_prompt(tmp_path, ctx, boards[0])
    assert "Image 1 (board_01.png) is the DIRECTOR BOARD (primary visual specification)" in cp
    for label in db.ANCHOR_LABELS:
        assert label in cp


def test_more_than_six_chr_moments_fit_into_one_30s_board_with_six_key_anchors_and_full_timeline(tmp_path: Path) -> None:
    events = [
        _event(
            i,
            "loc_market",
            line=f"The Runner weaves past stall {i}",
            movement_notes=f"Camera tracks lateral stride {i}",
            dialogue=[{"cid": f"dlg_{i:04d}", "speaker_name": "The Runner", "text": f"Beat {i}."}] if i in (1, 5, 10) else [],
        )
        for i in range(1, 11)
    ]
    ctx = _project(
        tmp_path,
        seconds=30,
        events=events,
        nodes={e["cid"]: {"lane": "lane_1"} for e in events},
    )
    boards = db.plan_boards(tmp_path, ctx)
    # All 10 chr_ moments (3s each = 30s) stay in a single 30-second Director Board
    assert len(boards) == 1
    board = boards[0]
    assert board.duration == 30.0
    assert len(board.moments) == 10
    assert len(board.shots) == 6
    # Opening and closing moments are anchored in S01 and S06
    assert board.shots[0].moment == "chr_0001"
    assert board.shots[-1].moment == "chr_0010"
    # Every spoken line across the 10 moments is preserved in order
    assert [d["line"] for s in board.shots for d in s.dialogue] == ["Beat 1.", "Beat 5.", "Beat 10."]

    cp = db.clip_prompt(tmp_path, ctx, board)
    assert "CHRONOLOGICAL STORY BEATS ACROSS THE CLIP:" in cp
    for i in range(1, 11):
        assert f"chr_{i:04d}: The Runner weaves past stall {i}" in cp


def test_fewer_than_six_moments_use_progressive_action_phases_without_filler(tmp_path: Path) -> None:
    events = [
        _event(1, "loc_market", line="The Runner sprints across the wet cobblestones", movement_notes="Camera tracks oblique profile"),
        _event(2, "loc_market", line="The Runner ducks sharply into the narrow alley mouth", movement_notes="Boots plant and pivot on wet stone"),
    ]
    ctx = _project(
        tmp_path,
        seconds=10,
        events=events,
        nodes={e["cid"]: {"lane": "lane_1"} for e in events},
    )
    board = db.plan_boards(tmp_path, ctx)[0]
    actions = [s.action for s in board.shots]
    assert len(actions) == 6
    # Never emit the old hardcoded filler string
    assert all("Reaction and detail coverage of the same beat" not in a for a in actions)
    # Each shot within the same moment has a distinct progressive phase
    assert len(set(actions)) == 6
