import json

from graph.cc_parser import parse_cc_output
from graph.materializer import materialize_location_profiles, materialize_prop_profiles
from graph.prompt_assembler import assemble_composite_prompt, assemble_location_prompt, assemble_prop_prompt
from graph.schema import ProjectNode
from graph.store import GraphStore
import run_pipeline
import workspace_api


def test_manifest_language_parses_without_legacy_outputs(tmp_path):
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "manifest.md").write_text(
        "\n".join(
            [
                "///World",
                "/:era=present day",
                "/:description=realistic city mall romance with casual public movement",
                "/:visuals=bright storefronts, reflective tile, fountain spray, afternoon skylight",
                "/:culture=American suburban mall culture",
                "//:Principles",
                "/:id=principle_realism",
                "/:description=Everything follows realistic human behavior and public mall physics.",
                "/:visuals=No supernatural effects.",
                "/:rules=No impossible movement or time jumps.",
                "",
                "///Cast",
                "/:id=cast_sarah",
                "/:name=Sarah",
                "/:age=early 20s",
                "/:gender=woman",
                "/:description=Sarah is leaving work and trying to get home while staying polite on the phone.",
                "/:head::eyes=brown eyes ::hair=black shoulder-length hair ::face=focused, tired face",
                "/:build::stature=average height ::upperbody=slim upper body ::lowerbody=active stance",
                "//:State",
                "/:id=footlocker_uniform",
                "/:name=Footlocker Uniform",
                "/:description=Sarah's red work shirt state after a retail shift.",
                "/:clothing::top=red Footlocker polo ::bottom=black pants ::accessory=name tag ::condition=clean after work",
                "",
                "///Cast",
                "/:id=cast_marshall",
                "/:name=Marshall",
                "/:age=early 20s",
                "/:gender=man",
                "/:description=Marshall is lounging near the fountain and people watching until Sarah catches his eye.",
                "/:head::eyes=brown eyes ::hair=short dark curls ::face=open curious face",
                "/:build::stature=tall ::upperbody=lean upper body ::lowerbody=relaxed seated stance",
                "//:State",
                "/:id=casual_day_1",
                "/:name=Casual Day 1",
                "/:description=Marshall's casual mall outfit.",
                "/:clothing::top=white tee under denim overshirt ::bottom=dark jeans ::accessory=watch ::condition=neat",
                "",
                "///Locations",
                "/:id=loc_mall",
                "/:name=Mall",
                "/:size=large two-story indoor mall",
                "/:structures=fountain, escalators, kiosks, glass railings, open quad seating",
                "/:appearance=polished bright commercial interior with moving crowds",
                "/:views::north_facing=escalators and upper-level railings ::south_facing=fountain and seating ::east_facing=storefront corridor ::west_facing=kiosk lane",
                "//:Sub_Locations",
                "/:id=loc_mall_lower_floor",
                "/:name=Lower Floor",
                "/:size=open central lower floor",
                "/:structure=fountain court below the escalators",
                "/:appearance=busy tiled floor with benches and mall kiosks",
                "/:views::north_facing=escalator landing ::south_facing=fountain seating ::east_facing=shoe stores ::west_facing=food court signs",
                "",
                "///Props",
                "/:id=prop_sarah_phone",
                "/:name=Sarah's Phone",
                "/:appearance=black smartphone in a clear case",
                "/:use=Sarah uses it for a rushed phone call.",
                "//:State",
                "/:id=in_hand",
                "/:appearance=phone held against Sarah's ear",
                "/:use=active call state",
                "",
                "///Beats",
                "/:id=scene_01",
                "/:title=Mall Eye Contact",
                "/:time_of_day=Evening",
                "/:cast_present::cast_sarah::cast_marshall",
                "/:primary_location::loc_mall_lower_floor",
                "/:props_present::prop_sarah_phone",
                "",
                "//:Frames",
                "/:id=frame_001",
                "/:cast_visible::cast_sarah::left of frame::distant::head facing right::body facing toward camera::footlocker_uniform=holding her phone while walking through the mall and noticing Marshall",
                "/:cast_visible::cast_marshall::center frame::midground::head facing left::back to camera::casual_day_1=people watching by the fountain until he notices Sarah",
                "/:location::loc_mall::loc_mall_lower_floor",
                "/:props::prop_sarah_phone::cast_sarah::holding",
                "/:dialogue::cast_sarah::hurried, annoyed, and trying to stay polite=Yeah ma, I just got off work, I'll pick up the dry cleaning on the way home.",
                "/:background_visual_description::busy chatter and shoe-store music::crowd atmosphere near the fountain=A busy mall with an escalator in the midground, open quad seating, kiosks, and drifting shoppers.",
                "/:shot_description=distant wide angle shot of Sarah walking away from the escalator as Marshall lounges by the fountain",
                "/:lighting::iridescent window light::curious recognition=Iridescent mall lighting mixed with large-window sunlight.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    graph = parse_cc_output(tmp_path, ProjectNode(project_id="manifest-test", title="Manifest Test"))

    assert "cast_sarah" in graph.cast
    assert "cast_marshall" in graph.cast
    assert "footlocker_uniform" in graph.cast["cast_sarah"].state_variants
    assert graph.cast["cast_sarah"].identity.eyes == "brown eyes"
    assert graph.cast["cast_sarah"].identity.hair == "black shoulder-length hair"
    assert graph.cast["cast_sarah"].identity.face == "focused, tired face"
    assert graph.cast["cast_sarah"].identity.stature == "average height"
    assert graph.cast["cast_sarah"].identity.upperbody == "slim upper body"
    assert graph.cast["cast_sarah"].identity.lowerbody == "active stance"
    assert graph.cast["cast_sarah"].state_variants["footlocker_uniform"].top == "red Footlocker polo"
    assert graph.cast["cast_sarah"].state_variants["footlocker_uniform"].bottom == "black pants"
    assert graph.locations["loc_mall_lower_floor"].parent_location_id == "loc_mall"
    assert "loc_mall_lower_floor" in graph.sublocations
    assert graph.locations["loc_mall"].northfacing == "escalators and upper-level railings"
    assert graph.locations["loc_mall"].southfacing == "fountain and seating"
    assert graph.locations["loc_mall"].eastfacing == "storefront corridor"
    assert graph.locations["loc_mall"].westfacing == "kiosk lane"
    assert graph.props["prop_sarah_phone"].state_variants["in_hand"].appearance == "phone held against Sarah's ear"
    assert graph.props["prop_sarah_phone"].appearance == "black smartphone in a clear case"
    assert graph.props["prop_sarah_phone"].use == "Sarah uses it for a rushed phone call."
    assert graph.beats["scene_01"].primary_location == "loc_mall_lower_floor"
    assert graph.beats["scene_01"].time_of_day == "evening"
    assert graph.beats["scene_01"].cast_present == ["cast_marshall", "cast_sarah"]
    assert graph.cast["cast_sarah"].field_provenance["cast_id"].source_path.startswith("creative_output/manifest.md")

    frame = graph.frames["f_001"]
    assert frame.parent_beat_id == "scene_01"
    assert frame.location_id == "loc_mall_lower_floor"
    assert [item.cast_id for item in frame.cast_visible] == ["cast_sarah", "cast_marshall"]
    assert frame.cast_visible[0].position == "frame_left"
    assert frame.cast_visible[0].head_facing == "head_facing_right"
    assert frame.prop_visible[0].prop_id == "prop_sarah_phone"
    assert frame.dialogue[0].cast_id == "cast_sarah"
    assert "dry cleaning" in frame.dialogue[0].text
    assert frame.background_visual_description.startswith("A busy mall")
    assert frame.sfx_description == "busy chatter and shoe-store music"
    assert frame.atmospheric_sound_description == "crowd atmosphere near the fountain"
    assert "distant wide angle" in frame.shot_description
    assert "iridescent window light" in frame.lighting
    assert frame.background.background_sound == "busy chatter and shoe-store music"
    assert frame.environment.atmosphere.ambient_motion == "crowd atmosphere near the fountain"
    assert frame.environment.lighting.direction == "side_raking"
    assert frame.environment.lighting.quality == "diffused"
    assert frame.environment.lighting.motivated_source == "iridescent window light"
    assert frame.composition.shot.startswith("distant wide angle")
    assert frame.composition.movement == "tracking"
    assert frame.directing.pov_owner == "cast_sarah"
    assert "dry cleaning" in frame.directing.viewer_knowledge_delta
    assert frame.dialogue_ids

    sarah_state = graph.cast_frame_states["cast_sarah@f_001"]
    assert sarah_state.active_state_tag == "footlocker_uniform"
    assert sarah_state.screen_position == "frame_left"
    assert sarah_state.eye_direction == "head_facing_right"
    assert sarah_state.voice_quality == "hurried, annoyed, and trying to stay polite"
    assert sarah_state.emotion == "hurried, annoyed, and trying to stay polite"

    dialogue = graph.dialogue[frame.dialogue_ids[0]]
    assert dialogue.cast_id == "cast_sarah"
    assert "dry cleaning" in dialogue.raw_line
    assert "cast_sarah" in graph.cast_prompt_nodes
    assert "loc_mall" in graph.location_prompt_nodes
    assert "prop_sarah_phone" in graph.prop_prompt_nodes
    assert "scene_01" in graph.beat_prompt_nodes
    assert "f_001" in graph.frame_prompt_nodes


def test_manifest_contract_gate_rejects_grouped_cast_and_missing_state():
    text = "\n".join(
        [
            "///World",
            "/:era=present",
            "/:description=test",
            "",
            "///Cast",
            "/:id=cast_sarah",
            "/:name=Sarah",
            "//:State",
            "/:id=base",
            "",
            "///Cast",
            "/:id=cast_marshall",
            "/:name=Marshall",
            "//:State",
            "/:id=base",
            "",
            "///Locations",
            "/:id=loc_mall",
            "/:name=Mall",
            "",
            "///Props",
            "/:id=prop_phone",
            "/:name=Phone",
            "",
            "///Beats",
            "/:id=scene_01",
            "/:cast_present::cast_sarah::cast_missing",
            "/:primary_location::loc_mall",
            "/:props_present::prop_phone",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:cast_visible::cast_sarah::cast_marshall::midground::head_facing_right::body_facing_toward_camera::hero_state=bad grouped cast",
            "/:location::loc_mall::mall_floor",
            "/:props_present::prop_phone",
            "/:dialogue::cast_reporters::urgent=What happened?",
            "/:background_visual_description::room_tone::crowd=People gather.",
            "/:shot_description=medium shot",
            "/:lighting::soft::day=soft daylight",
        ]
    )

    issues = run_pipeline._manifest_contract_issues(text)

    assert any("references undeclared cast 'cast_missing'" in issue for issue in issues)
    assert any("groups multiple cast ids" in issue for issue in issues)
    assert any("undeclared state 'hero_state'" in issue for issue in issues)
    assert any("/:location must use exactly one declared location id" in issue for issue in issues)
    assert any("/:props_present is beat-level only" in issue for issue in issues)
    assert any("references undeclared cast 'cast_reporters'" in issue for issue in issues)


def test_manifest_contract_gate_rejects_undeclared_location_references():
    text = "\n".join(
        [
            "///World",
            "/:era=present",
            "/:description=test",
            "",
            "///Cast",
            "/:id=cast_sarah",
            "/:name=Sarah",
            "//:State",
            "/:id=base",
            "",
            "///Locations",
            "/:id=loc_mall",
            "/:name=Mall",
            "",
            "///Beats",
            "/:id=scene_01",
            "/:cast_present::cast_sarah",
            "/:primary_location::loc_warehouse",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:cast_visible::cast_sarah::frame_left::foreground::head_facing_right::body_facing_toward_camera::base=waiting",
            "/:location::loc_warehouse",
            "/:background_visual_description::room_tone::empty_space=The warehouse is quiet.",
            "/:shot_description=wide shot",
            "/:lighting::dim::tense=low light",
        ]
    )

    issues = run_pipeline._manifest_contract_issues(text)

    assert any("references undeclared location 'loc_warehouse'" in issue for issue in issues)


def test_manifest_contract_gate_rejects_removed_manifest_fields():
    text = "\n".join(
        [
            "///World",
            "/:era=present",
            "/:description=test",
            "",
            "///Cast",
            "/:id=cast_sarah",
            "/:name=Sarah",
            "/:era=present",
            "//:State",
            "/:id=base",
            "",
            "///Locations",
            "/:id=loc_mall",
            "/:name=Mall",
            "/:cultural_grounding=suburban",
            "",
            "///Props",
            "/:id=prop_phone",
            "/:name=Phone",
            "",
            "///Beats",
            "/:id=scene_01",
            "/:entry=Sarah enters.",
            "/:cast_present::cast_sarah",
            "/:primary_location::loc_mall",
            "/:props_present::prop_phone",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:cast_visible::cast_sarah::frame_left::foreground::head_facing_right::body_facing_toward_camera::base=waiting",
            "/:location::loc_mall",
            "/:background_visual_description::room_tone::empty_space=The mall is quiet.",
            "/:shot_description=wide shot",
            "/:lighting::dim::tense=low light",
            "/:directing.pov_owner=cast_sarah",
        ]
    )

    issues = run_pipeline._manifest_contract_issues(text)

    assert any("per-entity /:era is not part" in issue for issue in issues)
    assert any("/:entry is not part of the simplified manifest contract" in issue for issue in issues)
    assert any("/:cultural_grounding is not part" in issue for issue in issues)
    assert any("/:directing_pov_owner is not part" in issue for issue in issues)


def test_manifest_contract_gate_accepts_closed_language():
    text = "\n".join(
        [
            "///World",
            "/:era=present",
            "/:description=test",
            "//:Principles",
            "/:id=principle_realism",
            "/:description=grounded",
            "",
            "///Cast",
            "/:id=cast_sarah",
            "/:name=Sarah",
            "//:State",
            "/:id=base",
            "//:State",
            "/:id=uniform",
            "",
            "///Cast",
            "/:id=cast_marshall",
            "/:name=Marshall",
            "//:State",
            "/:id=base",
            "",
            "///Locations",
            "/:id=loc_mall",
            "/:name=Mall",
            "//:Sub_Locations",
            "/:id=loc_mall_floor",
            "/:name=Mall Floor",
            "",
            "///Props",
            "/:id=prop_phone",
            "/:name=Phone",
            "//:State",
            "/:id=held",
            "",
            "///Beats",
            "/:id=scene_01",
            "/:cast_present::cast_sarah::cast_marshall",
            "/:primary_location::loc_mall_floor",
            "/:props_present::prop_phone",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:cast_visible::cast_sarah::frame_left::foreground::head_facing_right::body_facing_toward_camera::uniform=holding phone",
            "/:cast_visible::cast_marshall::frame_right::midground::head_facing_left::body_facing_toward_camera::base=watching",
            "/:location::loc_mall_floor",
            "/:props::prop_phone::cast_sarah::held",
            "/:dialogue::cast_sarah::hurried=I just got off work.",
            "/:background_visual_description::mall_noise::crowd=The mall is busy.",
            "/:shot_description=medium shot",
            "/:lighting::soft::day=soft daylight",
        ]
    )

    assert run_pipeline._manifest_contract_issues(text) == []


def test_manifest_language_canonicalizes_case_without_breaking_aliases():
    text = "\n".join(
        [
            "///world",
            "/:Era=present",
            "/:Visuals=bright storefronts",
            "//:principles",
            "/:Rules=grounded",
            "///CAST",
            "/:ID=cast_sarah",
            "/:Name=Sarah",
            "/:Age=24",
            "/:Description=lead",
            "//:states",
            "/:ID=base",
            "///BEAT",
            "/:Time_of_Day=Evening",
            "/:Cast_Present::cast_sarah",
            "//:frame",
            "/:Cast_Visible::cast_sarah::frame_left::foreground::head_facing_forward::body_facing_toward_camera::base=watching",
            "/:Background=The mall hums.",
            "/:Shot=medium shot",
        ]
    )

    canonical = run_pipeline._canonicalize_manifest_language(text)

    assert "///World" in canonical
    assert "//:Principles" in canonical
    assert "//:State" in canonical
    assert "///Beats" in canonical
    assert "//:Frames" in canonical
    assert "/:era=present" in canonical
    assert "/:visuals=bright storefronts" in canonical
    assert "/:age=24" in canonical
    assert "/:time_of_day=Evening" in canonical
    assert "/:cast_visible::cast_sarah" in canonical
    assert "/:background_visual_description=The mall hums." in canonical
    assert "/:shot_description=medium shot" in canonical


def test_cast_name_gate_allows_numbered_individual_personas():
    assert run_pipeline._suspicious_cast_name_reasons("Reporter 1") == []
    assert run_pipeline._suspicious_cast_name_reasons("Reporter 2") == []
    assert run_pipeline._suspicious_cast_name_reasons("Alpha 5") == []
    assert run_pipeline._is_allowed_numbered_cast_name("Reporter 1")


def test_manifest_parser_strips_state_token_from_action_value(tmp_path):
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "manifest.md").write_text(
        "\n".join(
            [
                "///World",
                "/:era=present",
                "/:description=test",
                "",
                "///Cast",
                "/:id=cast_gregory",
                "/:name=Gregory",
                "//:State",
                "/:id=base",
                "//:State",
                "/:id=solstice_ranger",
                "/:description=Gregory's cosmic ranger state.",
                "",
                "///Locations",
                "/:id=loc_command_center",
                "/:name=Command Center",
                "",
                "///Beats",
                "/:id=scene_01",
                "/:cast_present::cast_gregory",
                "/:primary_location::loc_command_center",
                "",
                "//:Frames",
                "/:id=frame_001",
                "/:cast_visible::cast_gregory::frame_center::foreground::head_facing_down::body_facing_toward_camera::solstice_ranger=solstice_ranger=standing_over_fallen_marvin",
                "/:location::loc_command_center",
                "/:background_visual_description::sparking_console::alarm_hum=The Command Center flashes red behind Gregory.",
                "/:shot_description=low angle slow push on Gregory over the fallen Ranger",
                "/:lighting::sparking_console::grief=Red alarm light flickers across Gregory's armor.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    graph = parse_cc_output(tmp_path, ProjectNode(project_id="manifest-test", title="Manifest Test"))

    state = graph.cast_frame_states["cast_gregory@f_001"]
    assert state.active_state_tag == "solstice_ranger"
    assert state.action == "standing over fallen marvin"
    assert "=" not in state.action
    assert state.emotion == "grief"
    frame = graph.frames["f_001"]
    assert frame.composition.angle == "low"
    assert frame.composition.movement == "slow_push"
    assert frame.environment.lighting.quality == "flickering"


def test_prompt_nodes_drive_reference_prompts_without_removed_fields(tmp_path):
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "manifest.md").write_text(
        "\n".join(
            [
                "///World",
                "/:era=Tang Dynasty China",
                "/:description=period courtesan drama inside a lantern-lit flower house",
                "/:culture=classical Chinese courtly etiquette",
                "/:technology_level=preindustrial handcraft",
                "/:architecture_style=carved timber screens and silk drapery",
                "",
                "///Cast",
                "/:id=cast_mei",
                "/:name=Mei",
                "/:age=young adult",
                "/:gender=woman",
                "/:description=Mei is a disciplined courtesan protecting her composure.",
                "/:head::eyes=dark almond eyes ::hair=long black hair pinned with jade ::face=oval face with restrained expression",
                "/:build::stature=graceful average height ::upperbody=slender shoulders ::lowerbody=poised dancer stance",
                "//:State",
                "/:id=base",
                "/:description=Mei in period courtesan attire.",
                "/:clothing::top=layered silk hanfu robe ::bottom=flowing embroidered skirt ::headwear=jade hairpin ::footwear=cloth slippers ::accessory=silk sash ::condition=immaculate",
                "",
                "///Locations",
                "/:id=loc_flower_house",
                "/:name=Flower House",
                "/:size=intimate multi-room entertainment house",
                "/:structures=timber columns, carved screens, lantern alcoves",
                "/:appearance=warm silk interiors with lacquered wood and hanging flower curtains",
                "/:views::north_facing=screened performance dais ::south_facing=tea tables ::east_facing=paper window wall ::west_facing=curtained corridor",
                "",
                "///Props",
                "/:id=prop_white_flower",
                "/:name=White Flower",
                "/:appearance=single delicate white blossom with a thin green stem",
                "/:use=Mei handles it as a quiet signal.",
                "",
                "///Beats",
                "/:id=scene_01",
                "/:time_of_day=Night",
                "/:cast_present::cast_mei",
                "/:primary_location::loc_flower_house",
                "/:props_present::prop_white_flower",
                "",
                "//:Frames",
                "/:id=frame_001",
                "/:cast_visible::cast_mei::frame_center::foreground::head_facing_down::body_facing_toward_camera::base=lowering her gaze toward the white flower",
                "/:location::loc_flower_house",
                "/:props::prop_white_flower::cast_mei::held",
                "/:background_visual_description::quiet strings::incense smoke=Lanterns glow through carved screens behind Mei.",
                "/:shot_description=medium close portrait of Mei holding the flower near her sash",
                "/:lighting::lantern glow::contained sorrow=Warm lantern light cuts through incense haze.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    graph = parse_cc_output(tmp_path, ProjectNode(project_id="manifest-test", title="Manifest Test"))

    assert graph.locations["loc_flower_house"].era == "Tang Dynasty China"
    assert graph.locations["loc_flower_house"].culture == "classical Chinese courtly etiquette"
    assert graph.locations["loc_flower_house"].technology_level == "preindustrial handcraft"
    assert graph.locations["loc_flower_house"].world_description == "period courtesan drama inside a lantern-lit flower house"
    assert graph.props["prop_white_flower"].era == "Tang Dynasty China"
    assert graph.props["prop_white_flower"].architecture_style == "carved timber screens and silk drapery"
    assert graph.location_prompt_nodes["loc_flower_house"].world_fields["culture"] == "classical Chinese courtly etiquette"
    assert graph.prop_prompt_nodes["prop_white_flower"].world_fields["principles"] == ""

    materialize_location_profiles(graph, tmp_path)
    materialize_prop_profiles(graph, tmp_path)
    loc_profile = json.loads((tmp_path / "locations" / "loc_flower_house.json").read_text(encoding="utf-8"))
    prop_profile = json.loads((tmp_path / "props" / "prop_white_flower.json").read_text(encoding="utf-8"))
    assert loc_profile["worldFields"]["era"] == "Tang Dynasty China"
    assert prop_profile["worldFields"]["technology_level"] == "preindustrial handcraft"

    GraphStore(tmp_path).save(graph)
    project_summary = workspace_api._build_project_summary(
        "manifest-test",
        tmp_path,
        {},
        {"extraDetails": "Uploaded source text should not be the project-card summary."},
    )
    assert project_summary["description"].startswith("period courtesan drama")
    assert "Uploaded source text" not in project_summary["description"]

    graph.cast["cast_mei"].identity.physical_description = "modern black cocktail dress"
    graph.cast["cast_mei"].identity.wardrobe_description = "modern stilettos and nightclub makeup"
    graph.locations["loc_flower_house"].atmosphere = "modern neon nightclub atmosphere"
    graph.locations["loc_flower_house"].material_palette = ["chrome", "plastic"]
    graph.props["prop_white_flower"].narrative_significance = "modern dating symbol"
    graph.props["prop_white_flower"].material_context = ["plastic"]

    cast_prompt = assemble_composite_prompt(graph, "cast_mei")["prompt"]
    location_prompt = assemble_location_prompt(graph, "loc_flower_house")["prompt"]
    prop_prompt = assemble_prop_prompt(graph, "prop_white_flower")["prompt"]

    combined = "\n".join([cast_prompt, location_prompt, prop_prompt]).lower()
    assert "tang dynasty china" in combined
    assert "layered silk hanfu robe" in combined
    assert "carved timber screens" in combined
    assert "modern black cocktail dress" not in combined
    assert "modern stilettos" not in combined
    assert "modern neon nightclub" not in combined
    assert "chrome" not in combined
    assert "plastic" not in combined


def test_manifest_closure_repair_uses_neighboring_context(tmp_path):
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    manifest_path = creative_dir / "manifest.md"
    manifest_path.write_text(
        "\n".join(
            [
                "///World",
                "/:era=present",
                "/:description=test",
                "",
                "///Beats",
                "/:id=scene_01",
                "/:cast_present::cast_interviewer",
                "/:primary_location::loc_research_station_lab",
                "",
                "//:Frames",
                "/:id=frame_001",
                "/:cast_visible::cast_interviewer::frame_left::foreground::head_facing_right::body_facing_toward_camera::base=asks about the broken console",
                "/:location::loc_research_station_lab",
                "/:props::prop_console_key::cast_interviewer::held",
                "/:dialogue::cast_interviewer::calm_probe=What did the console show before it failed?",
                "/:background_visual_description::electrical_hum::warning_lights=The research station lab pulses with warning lights around the cracked console.",
                "/:shot_description=medium tracking shot across lab benches and warning panels",
                "/:lighting::warning_panels::suspicion=Red panels flicker across the lab glass.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    run_pipeline._manifest_repair_closure(
        tmp_path,
        [
            "line 8: /:cast_present references undeclared cast 'cast_interviewer'",
            "line 9: /:primary_location references undeclared location 'loc_research_station_lab'",
            "line 15: /:props references undeclared prop 'prop_console_key'",
        ],
    )

    repaired = manifest_path.read_text(encoding="utf-8")
    assert "asks about the broken console" in repaired
    assert "warning lights around the cracked console" in repaired
    assert "not_specified" not in repaired
    assert "story_context_attire" not in repaired
    assert "story_scale_area" not in repaired
