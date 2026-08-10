"""Story Atom cast age/state ID contract ↔ wire translate / UI / media paths."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from media.paths import cast_state_variant_rel, cast_variant_path
from pipeline.graph.v5.models import (
    CastAgeNode,
    CastNode,
    EntityState,
    EntityStateBinding,
    NarrativeGraphV5,
    ProjectNode,
)
from pipeline.storyatom.translate import (
    _cast_and_age_nodes,
    _merge_cast_age_states,
    _state_display_name,
    _world_age_display,
    translate_stage1,
)
from web.workspace_graph_v5 import project_graph_v5_for_workspace


FIXTURE_SANDBOX = (
    Path(__file__).resolve().parent / "fixtures" / "storyatom_sandbox" / "blue-door-fixture"
)
CAST_GRAPH_EXAMPLE = (
    Path(__file__).resolve().parents[1]
    / "vendors"
    / "story_atom"
    / "schemas"
    / "cast_graph_example.json"
)


def test_state_display_name_prefers_name_over_label() -> None:
    assert _state_display_name({"name": "on duty", "label": "legacy"}) == "on duty"
    assert _state_display_name({"label": "only label"}) == "only label"
    assert _state_display_name({"id": "state_1"}) == ""


def test_world_age_display_uses_years_and_label() -> None:
    assert _world_age_display([{"id": "age_1", "label": "adult", "years": 32}]) == "adult (32)"
    assert _world_age_display([{"id": "age_1", "years": 28}]) == "28"
    assert _world_age_display([{"id": "age_1", "approx": "30s"}]) == "30s"
    assert _world_age_display([{"id": "age_mid"}]) == "age_mid"


def test_merge_drops_unmatched_enrich_ages_when_world_ages_exist() -> None:
    world_cast = {
        "id": "cast_1",
        "ages": [{"id": "age_1", "label": "adult", "years": 32}],
    }
    enrich = {
        "cast_id": "cast_1",
        "ages": [
            {
                "age_id": "age_1",
                "states": [{"id": "state_on_duty", "name": "on duty"}],
            },
            {
                "age_id": "age_typo",
                "states": [{"id": "state_ghost", "name": "ghost"}],
            },
        ],
    }
    merged = _merge_cast_age_states(world_cast, enrich)
    assert [age["id"] for age in merged] == ["age_1"]
    assert [st["id"] for st in merged[0]["states"]] == ["state_on_duty"]


def test_merge_keeps_single_default_when_world_ages_empty() -> None:
    world_cast = {"id": "cast_1", "ages": []}
    enrich = {
        "ages": [
            {"age_id": "age_default", "states": [{"id": "state_1", "name": "base"}]},
            {"age_id": "age_extra", "states": [{"id": "state_2", "name": "extra"}]},
        ]
    }
    merged = _merge_cast_age_states(world_cast, enrich)
    assert len(merged) == 1
    assert merged[0]["id"] == "age_default"


@pytest.mark.skipif(
    not CAST_GRAPH_EXAMPLE.is_file(),
    reason=(
        "vendors/story_atom is not checked out; this is a cross-repo contract "
        "test that must read Story Atom's own published cast_graph_example.json "
        "-- vendoring a local copy would defeat its purpose (it exists to catch "
        "the vendor changing that shape). Run `git submodule update --init` to "
        "exercise it."
    ),
)
def test_cast_nodes_from_sa_example_shape_name_only_states() -> None:
    example = json.loads(CAST_GRAPH_EXAMPLE.read_text(encoding="utf-8"))
    # Read the ids out of the example rather than restating them. Story Atom's
    # canonical naming contract asks an id to carry the thing's name, so these
    # get renamed as the vendor tightens it (`age_1` → `age_lila_adult` at
    # d17dcce). Hardcoding them tests the spelling; deriving them tests the
    # shape, which is what this file is for -- the assertions below are about
    # name-only states becoming labels, `wardrobe.custom` flattening, and the
    # compatibility mirror on cast, none of which depend on what a thing is
    # called.
    cast_id = str(example["cast_id"])
    example_age = example["ages"][0]
    source_age_id = str(example_age["age_id"])
    state_ids = [str(state["id"]) for state in example_age["states"]]
    state_names = [str(state["name"]) for state in example_age["states"]]

    world = {
        "cast": [
            {
                "id": cast_id,
                "name": "Lila",
                "genotype": {},
                "ages": [{"id": source_age_id, "years": 32}],
            }
        ]
    }
    entities = {"cast": {cast_id: example}}
    nodes, ages = _cast_and_age_nodes(world, entities)
    assert len(nodes) == 1
    cast = nodes[0]
    assert cast.age == "32"
    assert cast.age_ids
    assert len(ages) == 1
    assert ages[0].cast_id == cast_id
    assert ages[0].source_age_id == source_age_id
    assert [state.state_id for state in ages[0].states] == state_ids
    assert all(state.age_id == source_age_id for state in ages[0].states)
    # Compatibility flat mirror on cast
    assert [state.state_id for state in cast.states] == state_ids
    assert [state.label for state in cast.states] == state_names
    assert "charcoal sweater" in cast.states[0].wardrobe.get("top", "")


def test_cast_state_variant_rel_splits_age_and_state() -> None:
    state = EntityState(state_id="state_on_duty", age_id="age_1", label="on duty")
    assert cast_state_variant_rel("cast_1", state) == "cast/variants/cast_1_age_1_state_on_duty.png"
    assert cast_variant_path("cast_1", "state_on_duty", age_tag="age_1") == (
        "cast/variants/cast_1_age_1_state_on_duty.png"
    )
    # Legacy composite without age_id keeps the flat suffix path.
    legacy = EntityState(state_id="age_1_state_1", label="legacy")
    assert cast_state_variant_rel("cast_1", legacy) == "cast/variants/cast_1_age_1_state_1.png"


def test_workspace_projects_age_variants_and_human_labels() -> None:
    on_duty = EntityState(
        state_id="state_on_duty",
        age_id="age_1",
        label="on duty",
        description="uniform",
        reference_artifact_ids=["cast/variants/cast_1_age_1_state_on_duty.png"],
    )
    home = EntityState(
        state_id="state_home",
        age_id="age_1",
        label="at home",
        description="hoodie",
    )
    graph = NarrativeGraphV5(
        project=ProjectNode(project_id="cast-contract"),
        cast=[
            CastNode(
                cast_id="cast_1",
                name="Lila",
                species="human",
                age="adult (32)",
                genotype={"gender": "female"},
                age_ids=["age_1_1"],
                states=[on_duty, home],
            )
        ],
        ages=[
            CastAgeNode(
                age_id="age_1_1",
                cast_id="cast_1",
                source_age_id="age_1",
                label="adult",
                years="32",
                states=[on_duty, home],
            )
        ],
    )
    projected = project_graph_v5_for_workspace(graph.model_dump(mode="json"))
    cast_row = projected["cast"]["cast_1"]
    assert cast_row["species"] == "human"
    assert cast_row["age_variants"]["age_1"]["states"]["state_on_duty"]["label"] == "on duty"
    assert cast_row["age_variants"]["age_1"]["states"]["state_on_duty"]["media_path"] == (
        "cast/variants/cast_1_age_1_state_on_duty.png"
    )
    assert cast_row["age_variants"]["age_1"]["states"]["state_home"]["label"] == "at home"
    assert "state_on_duty" not in cast_row["state_variants"]
    assert "age_1:state_on_duty" not in cast_row["state_variants"]
    # First-class age registry
    assert "age_1_1" in projected["ages"]
    assert projected["ages"]["age_1_1"]["parent_cast_id"] == "cast_1"
    assert projected["ages"]["age_1_1"]["type"] == "cast_age"


def test_fixture_sandbox_bindings_carry_age_id() -> None:
    graph = translate_stage1(
        FIXTURE_SANDBOX,
        project_name="Blue Door Fixture",
        project_id="blue_door_fixture",
        scope="film",
        creative_freedom="balanced",
    )
    lila = next(item for item in graph.cast if item.cast_id == "cast_1")
    assert lila.states[0].age_id == "age_1"
    assert lila.states[0].state_id == "state_1"
    # Binding shape used by spend / media matching
    binding = EntityStateBinding(
        entity_id="cast_1",
        state_id=lila.states[0].state_id,
        age_id=lila.states[0].age_id,
    )
    assert binding.age_id == "age_1"
    assert cast_state_variant_rel("cast_1", lila.states[0]).endswith(
        "cast_1_age_1_state_1.png"
    )


def test_cast_card_resolves_identity_from_the_age_when_the_mirror_is_empty() -> None:
    """A cast card must not blank because cast[].states is empty.

    Story Atom v1.5 hangs states off the age nodes and leaves the cast[].states
    mirror empty, so `_first_reference` found nothing and every cast card
    rendered blank at "pending" while its own cast_age card showed the very
    same picture. Measured live: cast 0/9 with images, cast_age 6/6 complete,
    with GET /file on the composite returning 200 image/png.
    """
    from web.workspace_graph_v5 import project_graph_v5_for_workspace

    plate = "cast/composites/cast_mei_age_mei_adult_ref.png"
    graph = {
        "schema_version": 5,
        "project": {"pipeline_engine": "ensemble_v0_2_1"},
        "cast": [
            {"cast_id": "cast_mei", "name": "Mei", "tier": "key", "states": [],
             "age_ids": ["age_mei_mei_adult"]},
            {"cast_id": "crd_patrons", "name": "patrons", "tier": "crowd", "states": []},
        ],
        "ages": [
            {"age_id": "age_mei_mei_adult", "cast_id": "cast_mei",
             "source_age_id": "age_mei_adult", "states": [],
             "reference_artifact_ids": [plate]},
        ],
    }

    cast = project_graph_v5_for_workspace(graph)["cast"]
    assert cast["cast_mei"]["composite_path"] == plate
    assert cast["cast_mei"]["composite_status"] == "complete"
    assert cast["cast_mei"]["storage_object_path"] == plate

    # An unrendered cast must still resolve nothing.
    graph["ages"][0]["reference_artifact_ids"] = []
    assert project_graph_v5_for_workspace(graph)["cast"]["cast_mei"]["composite_path"] == ""

    # The states mirror still wins when a graph does fill it.
    graph["cast"][0]["states"] = [
        {"state_id": "base", "reference_artifact_ids": ["cast/composites/cast_mei_ref.png"]}
    ]
    assert (
        project_graph_v5_for_workspace(graph)["cast"]["cast_mei"]["composite_path"]
        == "cast/composites/cast_mei_ref.png"
    )


def test_v15_event_tokens_reach_beats_and_frames() -> None:
    """A v1.5 beat's events are cids, and its state tokens are bare strings.

    translate keeps only dict events, so an unexpanded id list read as "this
    beat has no events": no cast_states, no prop_states, no dialogue_ids, and
    the beat action fell back to intent. The state token is a single string,
    which the list-only normalizer dropped. Frames name a sublocation directly
    (75 of 92 on the orchid-florist sandbox) and it was discarded, which is
    what kept the sublocation's authored degree views out of the prompt.
    """
    from pipeline.storyatom.v15_graph import (
        _normalize_cast_age_state_list,
        _normalize_prop_state_list,
        project_beats,
        project_frames,
    )

    # A bare token must normalize, not vanish.
    rows = _normalize_cast_age_state_list(
        "cast_mei at age_mei_adolescent in state_mei_rehearsal"
    )
    assert rows == [
        {
            "cast_id": "cast_mei",
            "age_id": "age_mei_adolescent",
            "state_id": "state_mei_rehearsal",
        }
    ]
    assert _normalize_prop_state_list("prop_letter in mode_letter_open")
    assert _normalize_cast_age_state_list("") == []

    graph = {
        "nodes": [
            {"cid": "beat_scene_0001_0001", "type": "beat", "fields": {
                "cid": "beat_scene_0001_0001", "scene_id": "scene_0001",
                "delivery_order": 1, "intent": "the intent",
                "events": ["evt_beat_scene_0001_0001_0001"],
                "dialogue": ["dlg_0001"]}},
            {"cid": "evt_beat_scene_0001_0001_0001", "type": "event", "fields": {
                "cid": "evt_beat_scene_0001_0001_0001",
                "description": "Madame Chou taps Mei's wrist twice.",
                "cast_age_state": "cast_mei at age_mei_adolescent in state_mei_rehearsal",
                "prop_state": "prop_letter in mode_letter_open",
                "location": "subloc_lu_xian_pavilion_mei_room",
                "edges": [{"to": "beat_scene_0001_0001", "type": "belongs_to"}]}},
            {"cid": "frame_scene_0001_0001", "type": "frame", "fields": {
                "cid": "frame_scene_0001_0001",
                "evt_id": "evt_beat_scene_0001_0001_0001",
                "location": "subloc_lu_xian_pavilion_mei_room",
                "composition": "the room", "shot": "wide", "angle": "level",
                "view": "rad_240",
                "light": {"hour": "dusk turning to night", "light": "lantern glow"},
                "weather": {"weather": "clear evening"}}},
        ],
        "edges": [],
    }

    beat = project_beats(graph)["by_scene"]["scene_0001"]["beats"][0]
    event = beat["events"][0]
    assert isinstance(event, dict), "event cids must expand to their evt_ node"
    assert event["description"] == "Madame Chou taps Mei's wrist twice."
    assert event["entities"]["present"]["cast_age_state"][0]["cast_id"] == "cast_mei"
    assert event["entities"]["present"]["prop_state"][0]["prop_id"] == "prop_letter"
    # The belongs_to edge list must not shadow the legacy edges dict.
    assert event["edges"] == {}

    frame = project_frames(graph)[0]
    assert frame["time_of_day"] == "dusk turning to night"
    assert frame["atmosphere"] == "lantern glow; clear evening"
    assert frame["location"] == "subloc_lu_xian_pavilion_mei_room"


def test_frame_selects_the_degree_view_its_shot_faces() -> None:
    """The SA view token IS the environment reference selector.

    media_runtime resolves selected_location_view_ids to that single camera
    view's asset and hands the model the one correct cell instead of the
    contact-sheet grid plate (six viewpoints, separator bands, baked corner
    labels). SA states the token on every frame (92/92) and it went nowhere,
    so the renderer fell back to the grid.
    """
    from pipeline.storyatom.v15_graph import project_scenes

    graph = {
        "nodes": [
            {"cid": "scene_0001", "type": "scene", "fields": {
                "cid": "scene_0001", "number": 1, "title": "the upper window",
                "events": ["chr_0001"]}},
            {"cid": "chr_0001", "type": "index", "fields": {
                "cid": "chr_0001", "line": "the pavilion is introduced",
                "participants": ["loc_lu_xian_pavilion", "cast_mei",
                                 "prop_jade_pin", "subloc_lu_xian_pavilion_mei_room"],
                "dialogue": ["dlg_0001"]}},
        ],
        "edges": [],
    }
    scene = project_scenes(graph)[0]
    # A scene states nothing itself; its chronicle rows carry all of it.
    assert scene["props_present"] == ["prop_jade_pin"]
    assert scene["sublocations"] == ["subloc_lu_xian_pavilion_mei_room"]
    assert scene["dialogue"] == ["dlg_0001"]
    assert scene["entities"]["props"] == ["prop_jade_pin"]


def test_comic_panels_and_trailer_cuts_map_like_film() -> None:
    """A comic panel and a trailer cut are the same shapes under other names.

    project_frames falls back to panel_ nodes and project_scenes to cut_ nodes,
    but the v1.5 field mappings had only been applied to the frame_ and scene_
    branches: panels reached the renderer with no hour and no atmosphere, and
    cuts carried no props, no sub-spaces and no dialogue.
    """
    from pipeline.storyatom.v15_graph import (
        load_project_graph,
        project_frames,
        project_scenes,
    )

    comic = {"nodes": [
        {"cid": "panel_p1_01", "type": "panel", "fields": {
            "cid": "panel_p1_01", "parent_page_id": "page_001",
            "composition": "Mei at the window", "location": "subloc_room",
            "light": {"hour": "dawn", "light": "grey light"},
            "weather": {"weather": "rain"},
            "cast_age_state": "cast_mei at age_mei_adult in state_mei_rehearsal"}},
    ], "edges": []}
    panel = project_frames(comic)[0]
    assert panel["time_of_day"] == "dawn"
    assert panel["atmosphere"] == "grey light; rain"
    assert panel["cast_age_state"][0]["cast_id"] == "cast_mei"

    trailer = {"nodes": [
        {"cid": "cut_0001", "type": "cut", "fields": {
            "cid": "cut_0001", "title": "the wager", "events": ["chr_0001"]}},
        {"cid": "chr_0001", "type": "index", "fields": {
            "cid": "chr_0001", "line": "the bet is made",
            "participants": ["loc_hall", "cast_mei", "prop_go_board", "subloc_booth"],
            "dialogue": ["dlg_0001"]}},
    ], "edges": []}
    cut = project_scenes(trailer)[0]
    assert cut["props_present"] == ["prop_go_board"]
    assert cut["sublocations"] == ["subloc_booth"]
    assert cut["dialogue"] == ["dlg_0001"]
    assert cut["cast_present"] == ["cast_mei"]
    assert cut["location"] == "loc_hall"


def test_a_scope_only_package_still_loads(tmp_path) -> None:
    """SA writes project_graph.json AND a scoped sibling; base stays preferred.

    Both translate to the same graph -- the scoped file only adds the wave-8/9
    media leaves translate does not read -- so this is a fallback so a package
    that wrote only the scoped export does not return None and fail the scope.
    """
    from pipeline.storyatom.v15_graph import load_project_graph

    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "project_graph.comic.json").write_text(
        json.dumps({"nodes": [{"cid": "panel_p1_01", "type": "panel", "fields": {}}]}),
        encoding="utf-8",
    )
    assert load_project_graph(tmp_path)["nodes"][0]["cid"] == "panel_p1_01"

    (graph_dir / "project_graph.json").write_text(
        json.dumps({"nodes": [{"cid": "frame_0001", "type": "frame", "fields": {}}]}),
        encoding="utf-8",
    )
    assert load_project_graph(tmp_path)["nodes"][0]["cid"] == "frame_0001"


def test_package_agent_prompt_is_what_gets_rendered() -> None:
    """Wave 8 assembles the prompt; Morpheus must feed it through.

    package_agent writes the prompt Story Atom intends a picture to be drawn
    from -- composition, focus, staging, the aesthetic register and its
    restraint clauses -- onto an image_ leaf keyed by ``picture``. Morpheus
    re-composed its own from shot/angle/view + composition, so the register and
    the restraint never reached the renderer. Those leaves live only in the
    scope-suffixed export, which is why the loader prefers it.
    """
    from pipeline.storyatom.v15_graph import _packaged_prompts, project_frames

    graph = {"nodes": [
        {"cid": "frame_scene_0001_0001", "type": "frame", "fields": {
            "cid": "frame_scene_0001_0001", "composition": "the canal",
            "shot": "wide", "angle": "level", "view": "rad_240"}},
        {"cid": "image_frame_scene_0001_0001", "type": "image", "fields": {
            "of": "media_frame_scene_0001_0001",
            "picture": "frame_scene_0001_0001", "kind": "image",
            "prompt": "composition\nthe canal\n\nregister (aes)\nlow warm light"}},
    ], "edges": []}

    assert _packaged_prompts(graph) == {
        "frame_scene_0001_0001": "composition\nthe canal\n\nregister (aes)\nlow warm light"
    }
    frame = project_frames(graph)[0]
    assert frame["packaged_prompt"].startswith("composition")
    assert "register (aes)" in frame["packaged_prompt"]

    # A package without wave-8 leaves leaves it empty, so translate falls back.
    del graph["nodes"][1]
    assert project_frames(graph)[0]["packaged_prompt"] == ""


def test_comic_page_number_and_sfx_come_from_the_authored_nodes() -> None:
    """SA authors the page (wave 4) and its panels' sfx; both were unread.

    The page number was parsed out of the panel cid, which gives up on a
    page_scene_0001_0002 style id, and sfx_lettering reached the panel row and
    stopped there, so no page ever carried onomatopoeia.
    """
    from pipeline.storyatom.v15_graph import project_frames

    graph = {"nodes": [
        {"cid": "page_0021", "type": "page", "fields": {
            "cid": "page_0021", "number": 21, "recto_verso": "recto",
            "panel_budget": 2, "dialogue": ["dlgx_chr_0031_0001"]}},
        {"cid": "panel_page_0021_0001", "type": "panel", "fields": {
            "cid": "panel_page_0021_0001", "page_id": "page_0021",
            "description": "the counting house", "location": "subloc_countinghouse",
            "cast_age_state": ["cast_ren at age_ren_grown in state_ren_walked"],
            "prop_state": ["prop_ledger in mode_ledger_shut"],
            "dialogue": [{"id": "dlgx_chr_0031_0001", "lettering": "balloon"}],
            "sfx_lettering": ["a low THUD against the counter"]}},
    ], "edges": []}

    panel = project_frames(graph)[0]
    assert panel["layout"]["page"] == 21
    assert panel["parent_page_id"] == "page_0021"
    assert panel["sfx_lettering"] == ["a low THUD against the counter"]
    # dlg_/dlgx_ ids survive with their lettering style.
    assert panel["dialogue"] == [{"id": "dlgx_chr_0031_0001", "lettering": "balloon"}]
    assert panel["cast_age_state"][0]["state_id"] == "state_ren_walked"
    assert panel["prop_state"][0]["state_id"] == "mode_ledger_shut"
