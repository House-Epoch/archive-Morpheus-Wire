import json

import pytest

from pipeline.cast_identity_quality import is_allowed_numbered_cast_name, suspicious_cast_name_reasons
from pipeline.graph.parser import parse_cc_output
from pipeline.graph.materializer import materialize_location_profiles, materialize_prop_profiles
from pipeline.graph.prompt_assembler import assemble_composite_prompt, assemble_location_prompt, assemble_prop_prompt
from pipeline.graph.reference_collector import ReferenceImageCollector
from pipeline.graph.schema import ProjectNode
from pipeline.graph.store import GraphStore
from pipeline import manifest_language
from pipeline.quality_gates import quality_gate_phase_3
import web.workspace_api as workspace_api


def test_manifest_beat_extractor_splits_single_beats_section_with_multiple_ids():
    skeleton = "\n".join(
        [
            "///Project",
            "/:project_id=test",
            "///Beats",
            "/:id=scene_01",
            "/:title=Opening",
            "/:source_anchor=opening source",
            "/:frame_count_hint=5",
            "/:cast_present::cast_a",
            "/:id=scene_02",
            "/:title=Second",
            "/:source_anchor=second source",
            "/:cast_present::cast_b",
            "//:Frames",
            "/:id=frame_001",
        ]
    )

    beats = manifest_language._manifest_extract_beat_blocks(skeleton)

    assert [beat["id"] for beat in beats] == ["scene_01", "scene_02"]
    assert beats[0]["source_anchor"] == "opening source"
    assert beats[0]["frame_count_hint"] == 5
    assert beats[1]["source_anchor"] == "second source"
    assert beats[1]["frame_count_hint"] == 0


def test_manifest_auto_frame_allocation_honors_beat_frame_count_hints():
    beats = [
        {"id": "scene_01", "frame_count_hint": 2},
        {"id": "scene_02", "frame_count_hint": 20},
        {"id": "scene_03", "frame_count_hint": 0},
    ]
    slices = {
        "scene_01": "short",
        "scene_02": "dense",
        "scene_03": "x" * 1600,
    }

    targets = manifest_language._manifest_allocate_frame_targets(beats, slices, None)

    assert targets == {
        "scene_01": 2,
        "scene_02": 12,
        "scene_03": 4,
    }


def test_low_frame_budget_groups_cover_every_beat_without_overlapping_source():
    beats = [
        {"id": f"beat_{index}", "source_anchor": f"ANCHOR_{index}"}
        for index in range(1, 6)
    ]
    source = "\n".join(
        f"ANCHOR_{index} unique_event_{index}" for index in range(1, 6)
    )

    slices = manifest_language._manifest_source_slices_for_beats(source, beats)
    targets = manifest_language._manifest_allocate_frame_targets(beats, slices, 2)
    groups = manifest_language._manifest_budget_groups(beats, targets)

    assert sum(targets.values()) == 2
    assert [beat_id for beat_id, target in targets.items() if target] == [
        "beat_1",
        "beat_4",
    ]
    covered_ids = [str(beat["id"]) for group in groups.values() for beat in group]
    assert covered_ids == [f"beat_{index}" for index in range(1, 6)]

    dispatched = "\n".join(
        manifest_language._manifest_group_source_slice(group, slices)
        for group in groups.values()
    )
    for index in range(1, 6):
        assert dispatched.count(f"unique_event_{index}") == 1


def test_single_frame_budget_uses_middle_beat_as_full_story_representative():
    beats = [{"id": f"beat_{index}"} for index in range(1, 6)]
    slices = {str(beat["id"]): str(beat["id"]) for beat in beats}

    targets = manifest_language._manifest_allocate_frame_targets(beats, slices, 1)
    groups = manifest_language._manifest_budget_groups(beats, targets)

    assert targets == {
        "beat_1": 0,
        "beat_2": 0,
        "beat_3": 1,
        "beat_4": 0,
        "beat_5": 0,
    }
    assert [beat["id"] for beat in groups["beat_3"]] == [
        "beat_1",
        "beat_2",
        "beat_3",
        "beat_4",
        "beat_5",
    ]


def test_manifest_language_parses_without_legacy_outputs(tmp_path):
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "manifest.md").write_text(
        "\n".join(
            [
                "///Project",
                "/:project_id=project_manifest_test",
                "/:title=Manifest Project Test",
                "",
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
                "///VisualDirection",
                "/:media_style=live_clear",
                "/:style_prefix=clean live-action mall cinematography",
                "",
                "///Cast",
                "/:id=cast_sarah",
                "/:name=Sarah",
                "/:age=early 20s",
                "/:gender=woman",
                "/:ethnicity=Black American",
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
                "/:sfx_description=register beeps, shoe-store music, fountain spray, and overlapping mall footsteps",
                "/:atmospheric_sound_description=warm public mall ambience with shoppers passing close to the fountain court",
                "/:shot_description=distant wide angle shot of Sarah walking away from the escalator as Marshall lounges by the fountain",
                "/:lighting::iridescent window light::curious recognition=Iridescent mall lighting mixed with large-window sunlight.",
                "/:emotion=hurried recognition",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    graph = parse_cc_output(tmp_path, ProjectNode(project_id="manifest-test", title="Manifest Test"))

    assert "cast_sarah" in graph.cast
    assert "cast_marshall" in graph.cast
    assert graph.visual.media_style == "live_clear"
    assert graph.visual.style_prefix == "clean live-action mall cinematography"
    assert "footlocker_uniform" in graph.cast["cast_sarah"].age_variants["default"].states
    assert graph.cast["cast_sarah"].identity.eyes == "brown eyes"
    assert graph.cast["cast_sarah"].identity.ethnicity == "Black American"
    assert graph.cast["cast_sarah"].identity.hair == "black shoulder-length hair"
    assert graph.cast["cast_sarah"].identity.face == "focused, tired face"
    assert graph.cast["cast_sarah"].identity.stature == "average height"
    assert graph.cast["cast_sarah"].identity.upperbody == "slim upper body"
    assert graph.cast["cast_sarah"].identity.lowerbody == "active stance"
    assert graph.cast["cast_sarah"].age_variants["default"].states["footlocker_uniform"].top == "red Footlocker polo"
    assert graph.cast["cast_sarah"].age_variants["default"].states["footlocker_uniform"].bottom == "black pants"
    assert "loc_mall_lower_floor" in graph.sublocations
    assert "loc_mall_lower_floor" not in graph.locations
    assert graph.sublocations["loc_mall_lower_floor"].parent_location_id == "loc_mall"
    refs = ReferenceImageCollector(graph, tmp_path).get_frame_references("f_001")
    assert refs.location_primary == tmp_path / "locations" / "primary" / "loc_mall_lower_floor.png"
    bible = ReferenceImageCollector(graph, tmp_path).build_cast_bible()
    sublocation_bible = bible["locations"]["loc_mall_lower_floor"]
    assert sublocation_bible["name"] == "Lower Floor"
    assert sublocation_bible["description"] == "busy tiled floor with benches and mall kiosks"
    assert "atmosphere" in sublocation_bible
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
    assert "A busy mall" in frame.background_visual_description
    assert frame.sfx_description == "register beeps, shoe-store music, fountain spray, and overlapping mall footsteps"
    assert frame.atmospheric_sound_description == "warm public mall ambience with shoppers passing close to the fountain court"
    assert "distant wide angle" in frame.shot_description
    assert "iridescent window light" in frame.lighting
    assert frame.emotion == "hurried recognition"
    assert "cast_sarah" in frame.shot_description
    assert "dry cleaning" in frame.shot_description
    assert frame.dialogue_ids

    sarah_state = next(item for item in frame.cast_visible if item.cast_id == "cast_sarah")
    assert sarah_state.active_state_tag == "footlocker_uniform"
    assert sarah_state.screen_position == "frame_left"
    assert sarah_state.eye_direction == "head_facing_right"
    assert sarah_state.voice_quality == "hurried, annoyed, and trying to stay polite"
    assert sarah_state.emotion == "hurried, annoyed, and trying to stay polite"

    dialogue = frame.dialogue[0]
    assert dialogue.cast_id == "cast_sarah"
    assert "dry cleaning" in dialogue.text
    assert dialogue.text_coordinate == "dlg_f_001_01"
    assert frame.dialogue_ids == ["dlg_f_001_01"]
    assert graph.dialogue == {}
    assert "cast_sarah" in graph.cast_prompt_nodes
    assert "loc_mall" in graph.location_prompt_nodes
    assert "prop_sarah_phone" in graph.prop_prompt_nodes
    assert "scene_01" in graph.beat_prompt_nodes
    assert "f_001" in graph.frame_prompt_nodes


def test_manifest_language_applies_hermetic_tolerance_layers(tmp_path):
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    manifest_text = "\n".join(
        [
            "///Project",
            "/:project_id=project_tolerance",
            "/:title=Tolerance Test",
            "",
            "///World",
            "/:era=present day",
            "/:description=grounded test world",
            "",
            "///Cast",
            "/:id=cast_sarah",
            "/:name=Sarah",
            "/:summary=Sarah is separated from the old Mode-B block by tolerance.",
            "|:age=adult",
            "#:gender=woman",
            "//:description=Sarah is separated from the old Mode-B block by tolerance.",
            "//:State",
            "/:id=base",
            "/:name=Base",
            "/:summary=Sarah's base state grounds continuity.",
            "/:description=plain outfit",
            "/:clothing::top=red jacket ::bottom=black pants ::condition=clean",
            "//:State",
            "/:id=mall_call",
            "/:name=Mall Call",
            "/:summary=Sarah's mall-call state carries the phone action.",
            "/:description=red jacket while holding the phone",
            "/:clothing::top=red jacket ::bottom=black pants ::condition=holding phone",
            "/:id=cast_marshall",
            "/:name=Marshall",
            "/:summary=Marshall is the second cast node in the tolerance test.",
            "/:age=adult",
            "/:gender=man",
            "/:description=Marshall should become a second cast node.",
            "//:State",
            "/:id=base",
            "/:name=Base",
            "/:summary=Marshall's base state grounds continuity.",
            "/:description=plain outfit",
            "/:clothing::top=white shirt ::bottom=blue jeans ::condition=clean",
            "//:State",
            "/:id=watching_sarah",
            "/:name=Watching Sarah",
            "/:summary=Marshall's watching state carries the reaction.",
            "/:description=white shirt while watching Sarah",
            "/:clothing::top=white shirt ::bottom=blue jeans ::condition=attentive",
            "",
            "///Locations",
            "/:id=loc_mall",
            "/:name=Mall",
            "/:summary=The mall contains the tolerance test action.",
            "/:description=bright mall",
            "//:Sub_Locations",
            "/:parent_location_id=loc_mall",
            "/:id=loc_mall_court",
            "/:name=Mall Court",
            "/:summary=The mall court is the concrete tolerance test stage.",
            "/:description=bright open court inside the mall",
            "",
            "///Props",
            "/:id=prop_phone",
            "/:name=Phone",
            "/:description=black phone",
            "/:appearance=black phone",
            "/:use=call",
            "",
            "///Beats",
            "/:id=beat_001",
            "/:time_of_day=evening",
            "/:cast_present::cast_sarah::cast_marshall",
            "/:primary_location::loc_mall_court",
            "/:props_present::prop_phone",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:cast_visible::cast_sarah::left of frame::foreground::head facing right::body facing camera::mall_call=holding the phone",
            "/:cast_visible::cast_marshall::right of frame::midground::head facing left::body facing camera::watching_sarah=watching Sarah",
            "/:location::loc_mall_court",
            "/:props::prop_phone::cast_sarah::held",
            "/:background_visual_description::mall tone::public air=Shoppers move through the background.",
            "/:shot_description=wide shot across the mall court",
            "/:lighting::soft mall light::curious=Soft indoor light.",
        ]
    ) + "\n"
    (creative_dir / "manifest.md").write_text(manifest_text, encoding="utf-8")

    normalized = manifest_language._canonicalize_manifest_language(manifest_text)
    assert normalized.count("///Cast") == 2
    assert manifest_language._manifest_contract_issues(normalized) == []

    graph = parse_cc_output(tmp_path, ProjectNode(project_id="fallback", title="Fallback"))

    assert graph.project.project_id == "fallback"
    assert graph.cast["cast_sarah"].story_summary.startswith("Sarah is separated")
    assert graph.cast["cast_sarah"].identity.age_descriptor == "adult"
    assert graph.cast["cast_sarah"].identity.gender == "woman"
    assert "cast_marshall" in graph.cast
    assert graph.frames["f_001"].cast_visible[1].cast_id == "cast_marshall"


def _minimal_manifest_skeleton_json():
    return {
        "project": {"id": "project_unit", "title": "Unit"},
        "world": {"era": "present", "description": "grounded world"},
        "visual": {"media_style": "live_clear"},
        "cast": [
            {
                "id": "cast_sarah",
                "name": "Sarah",
                "age": "adult",
                "gender": "woman",
                "summary": "Sarah anchors the unit test story.",
                "description": "Sarah anchors the unit test.",
                "ages": [
                    {
                        "id": "default",
                        "summary": "Sarah's adult identity tier for the unit test.",
                        "states": [
                            {
                                "id": "plain_outfit",
                                "summary": "Sarah's everyday look for the opening beat.",
                                "description": "plain outfit",
                            }
                        ],
                    }
                ],
            }
        ],
        "locations": [
            {
                "id": "loc_mall",
                "name": "Mall",
                "summary": "The mall gives Sarah a public story space.",
                "description": "bright mall",
                "sub_locations": [
                    {
                        "parent_location_id": "loc_mall",
                        "id": "loc_mall_floor",
                        "name": "Mall Floor",
                        "summary": "The mall floor is where the opening action is staged.",
                        "description": "busy lower floor",
                    }
                ],
            }
        ],
        "props": [
            {
                "id": "prop_phone",
                "name": "Phone",
                "summary": "The phone motivates Sarah's opening action.",
                "description": "black phone",
                "states": [
                    {
                        "id": "in_hand",
                        "summary": "The phone is active in Sarah's hand for the opening beat.",
                        "description": "phone held during the call",
                    }
                ],
            }
        ],
        "beats": [
            {
                "id": "scene_01",
                "title": "Opening",
                "time_of_day": "evening",
                "cast_present": ["cast_sarah"],
                "primary_location": "loc_mall_floor",
                "props_present": ["prop_phone"],
                "source_anchor": "Sarah enters the mall with her phone already ringing by the fountain",
            }
        ],
    }


def test_manifest_skeleton_runtime_fields_come_from_onboarding(tmp_path):
    source_dir = tmp_path / "source_files"
    source_dir.mkdir()
    (source_dir / "onboarding_config.json").write_text(
        json.dumps(
            {
                "projectId": "project_onboarding",
                "projectName": "Onboarding Title",
                "pipeline": "story_upload",
                "creativeFreedom": "strict",
                "dialoguePolicy": "No invented dialogue.",
                "frameBudget": 12,
                "mediaStyle": "new_digital_anime",
                "mediaStylePrefix": "anime prefix from onboarding",
                "aspectRatio": "9:16",
            }
        ),
        encoding="utf-8",
    )
    data = _minimal_manifest_skeleton_json()
    data["project"] = {
        "id": "llm_id",
        "title": "LLM Title",
        "pipeline": "llm_pipeline",
        "creative_freedom": "unbounded",
        "dialogue_policy": "LLM dialogue policy",
        "frame_budget": "999",
        "output_size": "llm_output",
        "media_style": "llm_style",
        "aspect_ratio": "1:1",
    }
    data["visual"] = {
        "media_style": "llm_visual_style",
        "style_prefix": "llm style prefix",
    }
    data["beats"][0]["frame_count_hint"] = 4

    text = manifest_language.manifest_skeleton_json_to_marker(data, project_dir=tmp_path)

    assert "/:id=project_onboarding" in text
    assert "/:title=Onboarding Title" in text
    assert "/:creative_freedom=strict" in text
    assert "/:dialogue_policy=No invented dialogue." in text
    assert "/:frame_budget=12" in text
    assert "/:output_size=short" in text
    assert "/:media_style=new_digital_anime" in text
    assert "/:aspect_ratio=9:16" in text
    assert "/:style_prefix=anime prefix from onboarding" in text
    assert "/:frame_count_hint=4" in text
    assert "llm_" not in text


def test_manifest_json_owns_age_state_and_frame_active_age(tmp_path):
    data = _minimal_manifest_skeleton_json()
    data["cast"][0]["ages"][0]["states"] = [
        {
            "parent_cast_id": "cast_sarah",
            "parent_age_id": "default",
            "id": "adult_baseline_outfit",
            "summary": "Sarah's adult baseline outfit grounds the default age tier.",
            "description": "adult baseline outfit",
            "clothing": {"top": "gray jacket", "bottom": "black pants", "condition": "clean"},
        }
    ]
    data["cast"][0]["ages"].append(
        {
            "parent_cast_id": "cast_sarah",
            "id": "child_8",
            "summary": "Sarah as an eight year old in a school memory.",
            "height": "short child height",
            "build": "small child build",
            "hair_length": "chin length",
            "hair_color": "black",
            "states": [
                {
                    "parent_cast_id": "cast_sarah",
                    "parent_age_id": "child_8",
                    "id": "school_uniform",
                    "summary": "Sarah's school uniform marks the childhood memory.",
                    "description": "childhood school uniform",
                    "clothing": {
                        "top": "white blouse",
                        "bottom": "blue jumper",
                        "footwear": "black school shoes",
                        "condition": "neat",
                    },
                }
            ],
        }
    )
    data["locations"] = [
        {
            "id": "loc_mall",
            "name": "Mall",
            "summary": "The mall contains the memory staging area.",
            "description": "bright mall",
            "sub_locations": [
                {
                    "parent_location_id": "loc_mall",
                    "id": "loc_mall_floor",
                    "name": "Mall Floor",
                    "summary": "The mall floor is the specific memory stage.",
                    "description": "busy lower floor",
                    "landmarks": [
                        {
                            "parent_location_id": "loc_mall",
                            "parent_sublocation_id": "loc_mall_floor",
                            "id": "fountain",
                            "visual_description": "round brass fountain",
                            "summary": "The fountain anchors Sarah's memory position.",
                            "wall_or_floor": "floor",
                            "fixed_or_movable": "fixed",
                        }
                    ],
                }
            ],
        }
    ]
    data["props"] = [
        {
            "id": "prop_phone",
            "name": "Phone",
            "summary": "The phone motivates Sarah's call behavior.",
            "description": "black phone",
            "states": [
                {
                    "id": "in_hand",
                    "summary": "The phone is actively held during Sarah's call.",
                    "description": "phone pressed to Sarah's ear",
                    "appearance": "screen lit against Sarah's cheek",
                }
            ],
        }
    ]
    data["beats"][0]["primary_location"] = "loc_mall_floor"
    skeleton = manifest_language.manifest_skeleton_json_to_marker(data)
    frame_text = manifest_language.manifest_frame_batch_json_to_marker(
        {
            "frames": [
                {
                    "id": "frame_001",
                    "location": "loc_mall_floor",
                    "cast_visible": [
                        {
                            "cast_id": "cast_sarah",
                            "active_age": "child_8",
                            "screen_position": "frame_center",
                            "depth": "foreground",
                            "head_facing": "head_facing_forward",
                            "body_facing": "body_facing_toward_camera",
                            "state": "school_uniform",
                            "interaction": "standing beside the fountain in memory",
                            "frame_role": "subject",
                            "posture": "standing",
                            "eye_direction": "at_target",
                            "looking_at": "prop_phone",
                            "emotion": "softly startled",
                            "emotion_intensity": 0.72,
                            "action": "touches the phone as memory catches up",
                            "movement": "holds still beside the fountain",
                            "acting_cue": "let recognition arrive through the eyes",
                        }
                    ],
                    "props": [
                        {
                            "prop_id": "prop_phone",
                            "holder_cast_id": "cast_sarah",
                            "state": "in_hand",
                            "condition_or_action": "held against Sarah's ear",
                        }
                    ],
                    "background_visual_description": "The lower floor fountain glints behind Sarah.",
                    "shot_description": "medium memory shot",
                }
            ]
        }
    )
    manifest_text = manifest_language._manifest_stitch_frame_outputs(
        skeleton,
        manifest_language._manifest_extract_beat_blocks(skeleton),
        {"scene_01": frame_text},
    )
    assert "/:cast_active_age::cast_sarah::child_8" in manifest_text
    assert "/:cast_frame_state::cast_sarah::eye_direction=at_target" in manifest_text
    assert "/:cast_frame_state::cast_sarah::looking_at=prop_phone" in manifest_text
    assert "/:lighting" not in manifest_text
    assert "/:emotion" not in manifest_text

    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir()
    (creative_dir / "manifest.md").write_text(manifest_text, encoding="utf-8")

    graph = parse_cc_output(tmp_path, ProjectNode(project_id="age-state-test", title="Age State Test"))

    sarah = graph.cast["cast_sarah"]
    assert "school_uniform" not in sarah.state_variants
    assert "adult_baseline_outfit" not in sarah.state_variants
    assert sarah.age_variants["default"].states["adult_baseline_outfit"].top == "gray jacket"
    assert sarah.age_variants["child_8"].states["school_uniform"].top == "white blouse"
    assert sarah.age_variants["child_8"].states["school_uniform"].bottom == "blue jumper"
    assert graph.sublocations["loc_mall_floor"].parent_location_id == "loc_mall"
    assert graph.sublocations["loc_mall_floor"].landmarks[0].tag == "fountain"
    assert graph.props["prop_phone"].state_variants["in_hand"].appearance == "screen lit against Sarah's cheek"

    visible = graph.frames["f_001"].cast_visible[0]
    assert visible.cast_id == "cast_sarah"
    assert visible.active_age == "child_8"
    assert visible.active_state_tag == "school_uniform"
    assert visible.frame_role.value == "subject"
    assert visible.posture.value == "standing"
    assert visible.eye_direction == "at_target"
    assert visible.looking_at == "prop_phone"
    assert visible.emotion == "softly startled"
    assert visible.emotion_intensity == 0.72
    assert visible.action == "touches the phone as memory catches up"
    assert visible.movement == "holds still beside the fountain"
    assert visible.acting_cue == "let recognition arrive through the eyes"
    prop_visible = graph.frames["f_001"].prop_visible[0]
    assert prop_visible.prop_id == "prop_phone"
    assert prop_visible.active_state_tag == "in_hand"
    assert prop_visible.state == "in_hand"
    assert prop_visible.condition_or_action == "held against Sarah's ear"


def test_manifest_agent_generate_uses_schema_json_for_grok_fast(monkeypatch):
    calls = []

    class FakeClient:
        def generate_json(self, **kwargs):
            calls.append(("json", kwargs))
            return _minimal_manifest_skeleton_json()

        def generate_text(self, **kwargs):
            calls.append(("text", kwargs))
            raise AssertionError("generate_text fallback should not be used")

    monkeypatch.setattr(manifest_language, "SyncXAIClient", FakeClient)
    monkeypatch.setattr(manifest_language, "PHASE_1_MANIFEST_MODEL", "grok-4-1-fast")

    text, response_id = manifest_language._manifest_agent_generate(
        prompt="prompt",
        system_prompt="system",
        cache_key="cache",
        max_output_tokens=24000,
    )

    assert "///Project" in text
    assert "/:id=scene_01" in text
    assert response_id is None
    assert calls == [
        (
            "json",
            {
                "prompt": "prompt",
                "system_prompt": "system",
                "schema": manifest_language.MANIFEST_SKELETON_SCHEMA,
                    "model": "grok-4-1-fast",
                "cache_key": "cache",
                "max_tokens": 24000,
                "temperature": manifest_language.PHASE_1_MANIFEST_TEMPERATURE,
                "schema_name": "manifest_skeleton",
            },
        )
    ]


def test_manifest_agent_generate_routes_legacy_model_name_through_schema_json(monkeypatch):
    """Legacy model names still resolve, but the grok-latest surface only
    exposes chat completions / structured outputs.
    """
    calls = []

    class FakeClient:
        def generate_json(self, **kwargs):
            calls.append(("json", kwargs))
            return _minimal_manifest_skeleton_json()

        def generate_text(self, **kwargs):
            calls.append(("text", kwargs))
            raise AssertionError("generate_text fallback should not be used")

    monkeypatch.setattr(manifest_language, "SyncXAIClient", FakeClient)
    monkeypatch.setattr(manifest_language, "PHASE_1_MANIFEST_MODEL", "grok-4.3")

    text, response_id = manifest_language._manifest_agent_generate(
        prompt="prompt",
        system_prompt="system",
        cache_key="cache",
        max_output_tokens=8000,
    )

    assert "///Project" in text
    assert "/:id=scene_01" in text
    assert response_id is None
    assert calls == [
        (
            "json",
            {
                "prompt": "prompt",
                "system_prompt": "system",
                "schema": manifest_language.MANIFEST_SKELETON_SCHEMA,
                    "model": "grok-4.3",
                "cache_key": "cache",
                "max_tokens": 8000,
                "temperature": manifest_language.PHASE_1_MANIFEST_TEMPERATURE,
                "schema_name": "manifest_skeleton",
            },
        )
    ]


def test_manifest_agent_generate_attaches_visual_reference_images(monkeypatch, tmp_path):
    image_path = tmp_path / "mood.png"
    image_path.write_bytes(b"\x89PNG\r\n\x1a\n")
    calls = []

    class FakeClient:
        def generate_json(self, **kwargs):
            calls.append(("json", kwargs))
            return _minimal_manifest_skeleton_json()

        def generate_text(self, **kwargs):
            calls.append(("text", kwargs))
            raise AssertionError("generate_text fallback should not be used")

    monkeypatch.setattr(manifest_language, "SyncXAIClient", FakeClient)

    text, response_id = manifest_language._manifest_agent_generate(
        prompt="prompt",
        system_prompt="system",
        cache_key="cache",
        max_output_tokens=8000,
        visual_references=[
            {
                "id": "visual_ref_001",
                "path": "source_files/mood.png",
                "label": "rain mood",
                "type": "aesthetic",
                "abs_path": str(image_path),
            }
        ],
    )

    assert "///Project" in text
    assert response_id is None
    request = calls[0][1]
    assert "prompt" not in request
    assert request["messages"][0] == {"role": "system", "content": "system"}
    content = request["messages"][1]["content"]
    assert sum(1 for item in content if item.get("type") == "image_url") == 1
    assert any("namebox=rain mood" in item.get("text", "") for item in content if item.get("type") == "text")


def test_manifest_agent_generate_uses_frame_batch_schema_json(monkeypatch):
    calls = []

    class FakeClient:
        def generate_json(self, **kwargs):
            calls.append(("json", kwargs))
            return {
                "frames": [
                    {
                        "id": "frame_001",
                        "location": "loc_mall",
                        "cast_visible": [
                            {
                                "cast_id": "cast_sarah",
                                "active_age": "default",
                                "screen_position": "frame_left",
                                "depth": "foreground",
                                "head_facing": "head_facing_right",
                                "body_facing": "body_facing_forward",
                                "state": "base",
                                "interaction": "Sarah answers the phone.",
                                "frame_role": "subject",
                                "posture": "standing",
                                "eye_direction": "at_target",
                                "looking_at": "prop_phone",
                                "emotion": "alert",
                                "emotion_intensity": 0.6,
                                "action": "answers the phone",
                                "movement": "keeps the phone at her ear",
                                "acting_cue": "stay alert but restrained",
                            }
                        ],
                        "props": [
                            {
                                "prop_id": "prop_phone",
                                "holder_cast_id": "cast_sarah",
                                "condition_or_action": "held to her ear",
                            }
                        ],
                        "dialogue": [
                            {
                                "cast_id": "cast_sarah",
                                "delivery": "hurried",
                                "text": "I just got off work.",
                            }
                        ],
                        "background_visual_description": "Mall shoppers pass behind her.",
                        "sfx_description": "fountain water and footsteps",
                        "atmospheric_sound_description": "warm mall ambience",
                        "shot_description": "wide shot across the mall court",
                    }
                ]
            }

        def generate_text(self, **kwargs):
            calls.append(("text", kwargs))
            raise AssertionError("generate_text fallback should not be used")

    monkeypatch.setattr(manifest_language, "SyncXAIClient", FakeClient)

    text, room_intents = manifest_language._manifest_agent_generate(
        prompt="prompt",
        system_prompt="system",
        cache_key="cache",
        max_output_tokens=6000,
        kind="frame_layer",
    )

    assert "//:Frames" in text
    assert "/:cast_visible::cast_sarah" in text
    assert "/:cast_active_age::cast_sarah::default" in text
    assert "/:cast_frame_state::cast_sarah::looking_at=prop_phone" in text
    assert "/:lighting" not in text
    assert "/:emotion" not in text
    # G1: the second element now carries per-frame room intents (one entry
    # per batch frame; {} when a frame authored none).
    assert isinstance(room_intents, list)
    assert len(room_intents) == 1
    assert calls[0][0] == "json"
    assert calls[0][1]["schema"] == manifest_language.MANIFEST_FRAME_BATCH_SCHEMA
    assert calls[0][1]["schema_name"] == "manifest_frame_batch"


def test_manifest_agent_generate_fails_closed_without_schema_json(monkeypatch):
    calls = []

    class FakeClient:
        def generate_json(self, **kwargs):
            calls.append(("json", kwargs))
            return {"text": "legacy marker payload should not be accepted"}

        def generate_text(self, **kwargs):
            calls.append(("text", kwargs))
            raise AssertionError("generate_text fallback should not be used")

    monkeypatch.setattr(manifest_language, "SyncXAIClient", FakeClient)

    with pytest.raises(RuntimeError, match="manifest_skeleton JSON construction block"):
        manifest_language._manifest_agent_generate(
            prompt="prompt",
            system_prompt="system",
            cache_key="cache",
            max_output_tokens=8000,
        )

    assert [kind for kind, _kwargs in calls] == ["json"]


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
            "//:State",
            "/:id=watching_state",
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

    issues = manifest_language._manifest_contract_issues(text)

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

    issues = manifest_language._manifest_contract_issues(text)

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

    issues = manifest_language._manifest_contract_issues(text)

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
            "/:summary=Sarah carries the phone-call action.",
            "//:State",
            "/:id=base",
            "/:summary=Sarah's base continuity state.",
            "//:State",
            "/:id=uniform",
            "/:summary=Sarah's uniform state supports the mall beat.",
            "",
            "///Cast",
            "/:id=cast_marshall",
            "/:name=Marshall",
            "/:summary=Marshall watches Sarah from the mall floor.",
            "//:State",
            "/:id=base",
            "/:summary=Marshall's base continuity state.",
            "//:State",
            "/:id=watching_state",
            "/:summary=Marshall's watching state supports the reaction beat.",
            "",
            "///Locations",
            "/:id=loc_mall",
            "/:name=Mall",
            "/:summary=The mall contains the public encounter.",
            "//:Sub_Locations",
            "/:id=loc_mall_floor",
            "/:name=Mall Floor",
            "/:summary=The mall floor is the concrete staging area.",
            "",
            "///Props",
            "/:id=prop_phone",
            "/:name=Phone",
            "//:State",
            "/:id=held",
            "/:summary=The phone is held during Sarah's call.",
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
            "/:cast_visible::cast_marshall::frame_right::midground::head_facing_left::body_facing_toward_camera::watching_state=watching",
            "/:location::loc_mall_floor",
            "/:props::prop_phone::cast_sarah::held",
            "/:dialogue::cast_sarah::hurried=I just got off work.",
            "/:background_visual_description::mall_noise::crowd=The mall is busy.",
            "/:shot_description=medium shot",
            "/:lighting::soft::day=soft daylight",
        ]
    )

    assert manifest_language._manifest_contract_issues(text) == []


def test_manifest_contract_gate_requires_non_base_cast_state():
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
            "/:primary_location::loc_mall",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:cast_visible::cast_sarah::frame_left::foreground::head_facing_right::body_facing_toward_camera::base=waiting",
            "/:location::loc_mall",
            "/:background_visual_description=mall noise",
            "/:shot_description=medium shot",
        ]
    )

    issues = manifest_language._manifest_contract_issues(text)

    assert any("declares no non-base cast state" in issue for issue in issues)


def test_manifest_contract_gate_requires_sublocation_per_root_location():
    text = "\n".join(
        [
            "///World",
            "/:era=present",
            "/:description=test",
            "",
            "///Locations",
            "/:id=loc_mall",
            "/:name=Mall",
            "",
            "///Beats",
            "/:id=scene_01",
            "/:cast_present",
            "/:primary_location::loc_mall",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:location::loc_mall",
            "/:background_visual_description=mall noise",
            "/:shot_description=wide shot",
        ]
    )

    issues = manifest_language._manifest_contract_issues(text)

    assert any("declares no sublocations" in issue for issue in issues)


def test_manifest_contract_gate_requires_sublocation_frame_placement_when_declared():
    text = "\n".join(
        [
            "///World",
            "/:era=present",
            "/:description=test",
            "",
            "///Locations",
            "/:id=loc_mall",
            "/:name=Mall",
            "//:Sub_Locations",
            "/:parent_location_id=loc_mall",
            "/:id=loc_mall_food_court",
            "/:name=Food Court",
            "",
            "///Beats",
            "/:id=scene_01",
            "/:cast_present",
            "/:primary_location::loc_mall",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:location::loc_mall",
            "/:background_visual_description=mall noise",
            "/:shot_description=wide shot",
        ]
    )

    issues = manifest_language._manifest_contract_issues(text)

    assert any("references root location 'loc_mall'" in issue for issue in issues)


def test_manifest_contract_gate_allows_castless_beats():
    text = "\n".join(
        [
            "///World",
            "/:era=present",
            "/:description=test",
            "",
            "///Locations",
            "/:id=loc_drive_in",
            "/:name=Drive-In",
            "/:summary=The drive-in provides the empty exterior story space.",
            "//:Sub_Locations",
            "/:parent_location_id=loc_drive_in",
            "/:id=loc_drive_in_frontage",
            "/:name=Drive-In Frontage",
            "/:summary=The frontage is the specific empty exterior stage.",
            "",
            "///Props",
            "/:id=prop_charger",
            "/:name=Charger",
            "",
            "///Beats",
            "/:id=scene_01",
            "/:title=Empty Exterior",
            "/:time_of_day=night",
            "/:cast_present",
            "/:primary_location::loc_drive_in_frontage",
            "/:props_present::prop_charger",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:location::loc_drive_in_frontage",
            "/:props::prop_charger::none::parked_under_neon",
            "/:background_visual_description::neon_hum::empty_lot=The drive-in exterior sits empty under a red and white sign.",
            "/:shot_description=wide establishing shot of the empty restaurant frontage",
            "/:lighting::neon::quiet=neon light washes the empty asphalt",
        ]
    )

    assert manifest_language._manifest_contract_issues(text) == []


def test_phase3_quality_gate_treats_frame_budget_drift_as_warning(tmp_path):
    source_dir = tmp_path / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"frameBudget": 10}),
        encoding="utf-8",
    )
    (tmp_path / "project_manifest.json").write_text(
        json.dumps(
            {
                "frames": [
                    {
                        "frameId": f"f_{idx:03d}",
                        "castIds": ["cast_sarah"],
                        "locationId": "loc_mall",
                    }
                    for idx in range(1, 21)
                ],
                "cast": [{"id": "cast_sarah", "role": "lead"}],
            }
        ),
        encoding="utf-8",
    )

    issues = quality_gate_phase_3(tmp_path)

    assert not any("exceeds requested budget" in issue for issue in issues)


def test_manifest_language_canonicalizes_case_without_breaking_aliases():
    text = "\n".join(
        [
            "///world",
            "/:Era=present",
            "///:Culture=mall regulars and commuters",
            "/:Visuals=bright storefronts",
            "//:principles",
            "/:Rules=grounded",
            "/:Appearance_dimly_lit_with_machines_quarters",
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

    canonical = manifest_language._canonicalize_manifest_language(text)

    assert "///World" in canonical
    assert "//:Principles" in canonical
    assert "//:State" in canonical
    assert "///Beats" in canonical
    assert "//:Frames" in canonical
    assert "/:era=present" in canonical
    assert "/:culture=mall regulars and commuters" in canonical
    assert "/:visuals=bright storefronts" in canonical
    assert "/:appearance=dimly_lit_with_machines_quarters" in canonical
    assert "/:age=24" in canonical
    assert "/:time_of_day=Evening" in canonical
    assert "/:cast_visible::cast_sarah" in canonical
    assert "/:background_visual_description=The mall hums." in canonical
    assert "/:shot_description=medium shot" in canonical


def test_manifest_cleanup_wave_targets_only_flagged_blocks(monkeypatch, tmp_path):
    manifest = "\n".join(
        [
            "///World",
            "/:era=present",
            "/:description=test",
            "",
            "///Cast",
            "/:id=cast_mei",
            "/:name=Mei",
            "//:State",
            "/:id=base",
            "",
            "///Locations",
            "/:id=loc_flower_house",
            "/:name=Flower House",
            "",
            "///Beats",
            "/:id=beat_001",
            "/:cast_present::cast_mei",
            "/:primary_location::loc_flower_house",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:cast_visible::Mei::left_frame::foreground::toward_camera::toward_table::base=Mei lowers the letter.",
            "/:location::loc_flower_house",
            "/:shot_description=medium shot",
        ]
    ) + "\n"
    issues = ["line 22: /:cast_visible must use canonical cast id, got 'Mei'"]
    calls = []

    def fake_cleanup_generate(**kwargs):
        calls.append(kwargs)
        return kwargs["block_text"].replace("::Mei::", "::cast_mei::")

    monkeypatch.setattr(manifest_language, "_manifest_cleanup_agent_generate", fake_cleanup_generate)

    cleaned, stats = manifest_language._manifest_run_canonical_cleanup_wave(
        tmp_path,
        manifest,
        issues,
        attempt="unit",
    )

    assert stats["changed"] == 1
    assert stats["targeted"] == 1
    assert len(calls) == 1
    assert "/:cast_visible::cast_mei::left_frame" in cleaned
    assert cleaned.count("//:Frames") == 1


def test_manifest_cleanup_wave_rejects_frame_count_changes(monkeypatch, tmp_path):
    manifest = "\n".join(
        [
            "///Beats",
            "/:id=beat_001",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:shot_description=medium shot",
        ]
    ) + "\n"
    issues = ["line 6: non-manifest prose is not allowed; write a complete //:Frames block instead"]

    def fake_cleanup_generate(**_kwargs):
        return manifest + "\n//:Frames\n/:id=frame_002\n/:shot_description=extra frame\n"

    monkeypatch.setattr(manifest_language, "_manifest_cleanup_agent_generate", fake_cleanup_generate)

    cleaned, stats = manifest_language._manifest_run_canonical_cleanup_wave(
        tmp_path,
        manifest,
        issues,
        attempt="unit",
    )

    assert stats["changed"] == 0
    assert stats["rejected"] == 1
    assert cleaned == manifest


def test_cast_name_gate_allows_numbered_individual_personas():
    assert suspicious_cast_name_reasons("Reporter 1") == []
    assert suspicious_cast_name_reasons("Reporter 2") == []
    assert suspicious_cast_name_reasons("Alpha 5") == []
    assert is_allowed_numbered_cast_name("Reporter 1")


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

    frame = graph.frames["f_001"]
    state = next(item for item in frame.cast_visible if item.cast_id == "cast_gregory")
    assert state.active_state_tag == "solstice_ranger"
    assert state.action == "standing over fallen marvin"
    assert "=" not in state.action
    assert state.emotion == "grief"
    assert "low" in frame.shot_description
    assert "slow_push" in frame.shot_description
    assert "flickering" in frame.lighting


def test_prompt_nodes_drive_reference_prompts_without_removed_fields(tmp_path, monkeypatch):
    # This assertion exercises the full-density location prompt contract. The
    # product default is skeleton_first, which intentionally omits repeated
    # world prose from the image request.
    monkeypatch.setenv("MORPHEUSWIRE_LOCATION_PROMPT_DENSITY", "full")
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
                "/:visuals=lantern haze and restrained silk palette",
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
    cast_world_fields = graph.cast_prompt_nodes["cast_mei"].world_fields
    location_world_fields = graph.location_prompt_nodes["loc_flower_house"].world_fields
    prop_world_fields = graph.prop_prompt_nodes["prop_white_flower"].world_fields
    frame_world_fields = graph.frame_prompt_nodes["f_001"].world_fields
    # Parser still records world fields on prompt nodes for Studio profiles.
    # Assembly no longer copies them into the generation prompt (see below).
    assert set(cast_world_fields) == {"era", "media_style", "style_prefix"}
    assert cast_world_fields["era"] == "Tang Dynasty China"
    assert set(location_world_fields) == {
        "era",
        "technology_level",
        "architecture_style",
        "media_style",
        "style_prefix",
    }
    assert location_world_fields["technology_level"] == "preindustrial handcraft"
    assert set(prop_world_fields) == {"era", "technology_level", "media_style", "style_prefix"}
    assert "architecture_style" not in prop_world_fields
    assert set(frame_world_fields) == {
        "visuals",
        "technology_level",
        "architecture_style",
        "media_style",
        "style_prefix",
    }
    assert frame_world_fields["visuals"] == "lantern haze and restrained silk palette"
    assert "era" not in frame_world_fields
    assert "culture" not in frame_world_fields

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

    cast_prompt_lower = cast_prompt.lower()
    location_prompt_lower = location_prompt.lower()
    prop_prompt_lower = prop_prompt.lower()
    # The look lives in the entity description, not a world dump.
    assert "tang dynasty china" not in cast_prompt_lower
    assert "preindustrial handcraft" not in cast_prompt_lower
    assert "carved timber screens" not in cast_prompt_lower
    assert "period courtesan drama" not in cast_prompt_lower
    assert "classical chinese courtly etiquette" not in cast_prompt_lower
    assert "layered silk hanfu robe" not in cast_prompt_lower
    assert "identity pass only" in cast_prompt_lower
    assert "layered silk hanfu robe" in graph.cast_prompt_nodes["cast_mei"].base_state_prompt.lower()
    assert "preindustrial handcraft" not in location_prompt_lower
    assert "carved screens" in location_prompt_lower
    assert "lacquered wood" in location_prompt_lower
    assert "preindustrial handcraft" not in prop_prompt_lower
    assert "white blossom" in prop_prompt_lower
    assert "silk drapery" not in prop_prompt_lower

    combined = "\n".join([cast_prompt, location_prompt, prop_prompt]).lower()
    assert "tang dynasty china" not in combined
    assert "carved screens" in combined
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

    manifest_language._manifest_repair_closure(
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


def test_hermetic_manifest_stitch_strips_anchors_and_renumbers_frames():
    skeleton = "\n".join(
        [
            "///Project",
            "/:project_id=project_test",
            "///World",
            "/:era=present",
            "/:description=mall story",
            "///Cast",
            "/:id=cast_sarah",
            "/:name=Sarah",
            "/:age=24",
            "/:gender=woman",
            "/:description=worker",
            "/:head::eyes=brown ::hair=black ::face=focused",
            "/:build::skin=medium ::stature=average ::upperbody=slim ::lowerbody=active",
            "//:State",
            "/:id=base",
            "/:description=normal clothes",
            "///Locations",
            "/:id=loc_mall",
            "/:name=Mall",
            "/:description=bright mall",
            "/:size=large",
            "/:structures=stores",
            "/:appearance=tile and glass",
            "/:views::north_facing=stores ::south_facing=fountain ::east_facing=kiosks ::west_facing=doors",
            "///Props",
            "/:id=prop_phone",
            "/:name=Phone",
            "/:description=smartphone",
            "/:appearance=black phone",
            "/:use=calling",
            "///Beats",
            "/:id=scene_01",
            "/:title=Arrival",
            "/:time_of_day=day",
            "/:cast_present::cast_sarah",
            "/:primary_location::loc_mall",
            "/:props_present::prop_phone",
            "/:source_anchor=Sarah enters the mall with her phone already ringing near the fountain",
            "///Beats",
            "/:id=scene_02",
            "/:title=Reaction",
            "/:time_of_day=day",
            "/:cast_present::cast_sarah",
            "/:primary_location::loc_mall",
            "/:props_present::prop_phone",
            "/:source_anchor=Sarah stops at the fountain and studies the crowd around the escalator",
        ]
    )
    beats = manifest_language._manifest_extract_beat_blocks(skeleton)
    assert [beat["id"] for beat in beats] == ["scene_01", "scene_02"]

    stitched = manifest_language._manifest_stitch_frame_outputs(
        skeleton,
        beats,
        {
            "scene_01": "\n".join(
                [
                    "//:Frames",
                    "/:id=frame_001",
                    "/:cast_visible::cast_sarah::frame_left::foreground::head_facing_right::body_facing_toward_camera::base=answers the phone",
                    "/:location::loc_mall",
                    "/:props::prop_phone::cast_sarah::held",
                    "/:background_visual_description::crowd chatter::mall air=Tile and glass reflect the crowd.",
                    "/:shot_description=wide shot of Sarah entering",
                    "/:lighting::skylight::alert=soft mall daylight",
                ]
            ),
            "scene_02": "\n".join(
                [
                    "//:Frames",
                    "/:id=frame_001",
                    "/:cast_visible::cast_sarah::frame_center::foreground::head_facing_forward::body_facing_toward_camera::base=pauses by the fountain",
                    "/:location::loc_mall",
                    "/:background_visual_description::water noise::still air=The fountain ripples beside Sarah.",
                    "/:shot_description=medium shot near the fountain",
                    "/:lighting::overhead::curious=soft overhead light",
                    "//:Frames",
                    "/:id=frame_002",
                    "/:cast_visible::cast_sarah::frame_right::midground::head_facing_left::body_facing_toward_camera::base=watches the escalator crowd",
                    "/:location::loc_mall",
                    "/:background_visual_description::footsteps::crowd drift=Escalator traffic moves behind her.",
                    "/:shot_description=slow push toward Sarah watching the crowd",
                    "/:lighting::storefront glow::watchful=storefront light crosses her face",
                ]
            ),
        },
    )
    final = manifest_language._manifest_strip_source_anchor_lines(
        manifest_language._manifest_renumber_frames(stitched)
    )

    assert "/:source_anchor" not in final
    assert manifest_language._manifest_frame_block_count(final) == 3
    assert "/:id=frame_001" in final
    assert "/:id=frame_002" in final
    assert "/:id=frame_003" in final
    assert final.count("/:id=frame_001") == 1


def test_manifest_sanitizer_removes_beat_frame_fields_and_repairs_alias_cast_refs():
    text = "\n".join(
        [
            "///Project",
            "/:project_id=alias_test",
            "///World",
            "/:era=present",
            "///Cast",
            "/:id=cast_bruce_wayne",
            "/:name=Bruce Wayne",
            "/:summary=Bruce Wayne is the continuity owner for Batman.",
            "//:State",
            "/:id=base",
            "/:summary=Bruce's base state grounds the identity.",
            "//:State",
            "/:id=batman",
            "/:summary=Batman is Bruce's suited story state.",
            "///Cast",
            "/:id=cast_rachel",
            "/:name=Rachel",
            "/:summary=Rachel is the second cast presence in the scene.",
            "//:State",
            "/:id=base",
            "/:summary=Rachel's base state grounds continuity.",
            "//:State",
            "/:id=defensive",
            "/:summary=Rachel's defensive state carries her reaction.",
            "///Locations",
            "/:id=loc_gotham",
            "/:name=Gotham",
            "/:summary=Gotham contains the apartment confrontation.",
            "//:Sub_Locations",
            "/:parent_location_id=loc_gotham",
            "/:id=loc_gotham_apartment",
            "/:name=Gotham Apartment",
            "/:summary=The apartment is the concrete confrontation stage.",
            "///Props",
            "/:id=prop_batsuit",
            "/:name=Batsuit",
            "///Beats",
            "/:id=scene_01",
            "/:title=Leverage",
            "/:time_of_day=night",
            "/:cast_present::batman::rachel",
            "/:cast_visible::batman::rachel::gordon::symbol::bad::leak",
            "/:primary_location::loc_gotham_apartment",
            "/:props_present::prop_batsuit",
            "//:Frames",
            "/:id=frame_001",
            "/:cast_visible::batman::center::foreground::towards_rachel::cape_draped::batman=steps from shadow",
            "/:cast_visible::rachel::left::midground::towards_batman::defensive=raises a taser",
            "/:dialogue::batman::low=Leverage.",
            "/:location::loc_gotham_apartment",
            "/:props::prop_batsuit::batman::worn",
            "/:background_visual_description::rain::tense=apartment at night",
            "/:sfx_description=rain on glass",
            "/:atmospheric_sound_description=distant traffic",
            "/:shot_description=medium two shot",
            "/:lighting::moonlight::tense=blue light",
            "/:emotion=guarded",
        ]
    )

    sanitized = manifest_language._manifest_sanitize_contextual_fields(text)

    assert "/:cast_visible::batman::rachel::gordon::symbol::bad::leak" not in sanitized
    assert "/:cast_present::cast_bruce_wayne::cast_rachel" in sanitized
    assert "/:cast_visible::cast_bruce_wayne::center::foreground::towards_rachel::cape_draped::batman=steps from shadow" in sanitized
    assert "/:cast_visible::cast_rachel::left::midground::towards_batman::towards_batman::defensive=raises a taser" in sanitized
    assert "/:dialogue::cast_bruce_wayne::low=Leverage." in sanitized
    assert manifest_language._manifest_contract_issues(sanitized) == []


def test_manifest_contract_gate_allows_empty_frame_props():
    text = "\n".join(
        [
            "///World",
            "/:era=present",
            "/:description=test",
            "///Cast",
            "/:id=cast_sarah",
            "/:name=Sarah",
            "/:summary=Sarah waits in the mall walkway.",
            "//:State",
            "/:id=base",
            "/:summary=Sarah's base state grounds continuity.",
            "//:State",
            "/:id=waiting_daywear",
            "/:summary=Sarah's waiting daywear state carries the frame.",
            "///Locations",
            "/:id=loc_mall",
            "/:name=Mall",
            "/:summary=The mall contains Sarah's waiting beat.",
            "//:Sub_Locations",
            "/:parent_location_id=loc_mall",
            "/:id=loc_mall_walkway",
            "/:name=Mall Walkway",
            "/:summary=The walkway is the specific waiting stage.",
            "///Beats",
            "/:id=scene_01",
            "/:cast_present::cast_sarah",
            "/:primary_location::loc_mall_walkway",
            "/:props_present",
            "//:Frames",
            "/:id=frame_001",
            "/:cast_visible::cast_sarah::frame_center::foreground::camera::camera::waiting_daywear=waits",
            "/:location::loc_mall_walkway",
            "/:props::",
            "/:background_visual_description=empty walkway",
            "/:sfx_description=soft crowd",
            "/:atmospheric_sound_description=mall air",
            "/:shot_description=medium shot",
            "/:lighting::soft::calm=soft light",
            "/:emotion=calm",
        ]
    )

    assert manifest_language._manifest_contract_issues(text) == []


def test_manifest_contract_gate_allows_declared_location_chain_to_sublocation():
    text = "\n".join(
        [
            "///World",
            "/:era=present",
            "/:description=test",
            "///Cast",
            "/:id=cast_drew",
            "/:name=Drew",
            "/:summary=Drew carries the driveway beat.",
            "//:State",
            "/:id=base",
            "/:summary=Drew's base state grounds continuity.",
            "//:State",
            "/:id=driveway_daywear",
            "/:summary=Drew's driveway daywear state carries the frame.",
            "///Locations",
            "/:id=loc_drews_house",
            "/:name=Drew's House",
            "/:summary=Drew's house contains the driveway beat.",
            "//:Sub_Locations",
            "/:parent_location_id=loc_drews_house",
            "/:id=loc_drews_house_driveway",
            "/:name=Driveway",
            "/:summary=The driveway is the concrete stage outside the house.",
            "///Props",
            "/:id=prop_charger",
            "/:name=Charger",
            "///Beats",
            "/:id=scene_01",
            "/:cast_present::cast_drew",
            "/:primary_location::loc_drews_house_driveway",
            "/:props_present::prop_charger",
            "//:Frames",
            "/:id=frame_001",
            "/:cast_visible::cast_drew::frame_center::foreground::camera::camera::driveway_daywear=stands near the car",
            "/:location::loc_drews_house::loc_drews_house_driveway",
            "/:props::prop_charger::cast_drew::leaned_against",
            "/:background_visual_description=driveway outside the house",
            "/:sfx_description=birds",
            "/:atmospheric_sound_description=morning suburb",
            "/:shot_description=wide driveway shot",
            "/:lighting::sun::hopeful=bright sun",
            "/:emotion=hopeful",
        ]
    )

    assert manifest_language._manifest_contract_issues(text) == []


def test_manifest_phase_two_progress_uses_manifest_checkpoint(tmp_path):
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "manifest.md").write_text("///Project\n/:title=Manifest Progress Test\n", encoding="utf-8")

    progress = workspace_api.pipeline_runtime_progress(
        tmp_path,
        {"phases": {}},
        3,
        completion_state={0: True, 1: True, 2: False, 3: False},
    )

    assert progress["activePhase"] == 2
    assert progress["message"] == "Running Stage 2 frame contracts..."
    assert progress["subProgress"] is None


def test_manifest_sanitizer_does_not_fabricate_cast_for_ambiguous_state_alias():
    """O5 regression: an alias owned by TWO cast members must not become a phantom id."""
    text = "\n".join(
        [
            "///Cast",
            "/:id=cast_bruce_wayne",
            "/:name=Bruce Wayne",
            "//:State",
            "/:id=armored",
            "/:summary=Bruce's armored state.",
            "///Cast",
            "/:id=cast_harvey_dent",
            "/:name=Harvey Dent",
            "//:State",
            "/:id=armored",
            "/:summary=Harvey's armored state.",
            "///Beats",
            "/:id=scene_01",
            "/:cast_present::armored",
            "//:Frames",
            "/:id=frame_001",
            "/:dialogue::armored::low=Stand down.",
        ]
    )

    sanitized = manifest_language._manifest_sanitize_contextual_fields(text)

    # The ambiguous alias is left verbatim for the gate/healer wave — no
    # fabricated cast_armored id anywhere.
    assert "cast_armored" not in sanitized
    assert "/:cast_present::armored" in sanitized
    assert "/:dialogue::armored::low=Stand down." in sanitized
    issues = manifest_language._manifest_contract_issues(sanitized)
    assert any("undeclared cast" in issue and "armored" in issue for issue in issues)


def test_manifest_sanitizer_keeps_unknown_cast_reference_for_healer():
    text = "\n".join(
        [
            "///Cast",
            "/:id=cast_bruce_wayne",
            "/:name=Bruce Wayne",
            "//:State",
            "/:id=batman",
            "/:summary=Batman is Bruce's suited state.",
            "///Beats",
            "/:id=scene_01",
            "/:cast_present::batman::gordon",
            "//:Frames",
            "/:id=frame_001",
            "/:dialogue::gordon::gravel=He's coming.",
        ]
    )

    sanitized = manifest_language._manifest_sanitize_contextual_fields(text)

    # Unique state alias still resolves to its declared owner...
    assert "/:cast_present::cast_bruce_wayne::gordon" in sanitized
    # ...but the unknown name is kept verbatim instead of becoming cast_gordon.
    assert "cast_gordon" not in sanitized
    assert "/:dialogue::gordon::gravel=He's coming." in sanitized
    issues = manifest_language._manifest_contract_issues(sanitized)
    assert any("undeclared cast 'cast_gordon'" in issue for issue in issues)
