from pipeline.graph.parser import parse_cc_output
from pipeline.graph.schema import ProjectNode


def test_slash_outline_patterns_reach_graph(tmp_path):
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "outline_skeleton.md").write_text(
        "\n".join(
            [
                "///CAST:",
                "/:id=cast_zane",
                "/:name=Zane",
                "/:role=supporting",
                "/:age=teen",
                "/:build=lean",
                "/:hair=short,straight,black",
                "/:eye=brown",
                "/:description=guarded ranger recruit",
                "[//:variants",
                "/:name=transformed",
                "/:appearance=armored ranger suit with red chest plate",
                "/:age=teen",
                "/:hair=short,straight,black",
                "/:eye=brown",
                "/:build=lean athletic",
                "]",
                "///LOCATION:",
                "/:id=loc_command_center",
                "/:name=Command Center",
                "/:type=interior",
                "/:description=underground command chamber",
                "/:directional_views=north: display wall; south: main floor; east: equipment racks; west: entry stairs",
                "[//:sublocations",
                "/:name=Viewing Alcove",
                "/:description=raised console nook with glowing wall display",
                "/:directional_views=north: close display wall; south: main floor below",
                "]",
                "///PROP:",
                "/:id=prop_morpher",
                "/:name=Morpher",
                "/:description=compact wrist device",
                "/:operation=activates transformation",
                "[//:variants",
                "/:name=active",
                "/:description=powered morpher state",
                "/:appearance=lit faceplate with red energy",
                "/:operation=ready to transform",
                "]",
                "///SETTING:",
                "/:world_description=teen action sci-fi command center world",
                "/:year=1990s",
                "/:culture=American small-town superhero team",
                "/:technology_level=retro-futurist alien computers",
                "/:architecture_style=underground crystalline command chamber",
                "/:color_palette=red energy, gray stone, blue console light",
                "/:lighting_style=glowing practical console light",
                "[//:principles",
                "/:description=transformation power exists through wrist devices",
                "/:visuals=red energy flash around armor",
                "/:capabilities=activates suits but does not teleport characters",
                "]",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (creative_dir / "creative_output.md").write_text(
        "\n".join(
            [
                "///BEAT: id=scene_01 | title=Signal | location=loc_command_center | cast=cast_zane | mood=tense | pacing=quick",
                "/// cast:Zane | cam:north | loc:loc_command_center_viewing_alcove | cast_states:Zane=transformed | screen_position:Zane=frame_center | looking_at:Zane=prop_morpher | facing_towards:Zane=forward | eye_direction:Zane=glancing_down | frame_role:Zane=subject | posture:Zane=standing | emotion:Zane=focused | emotion_intensity:Zane=0.7 | action:Zane=raises the morpher | movement:Zane=steps into the alcove | acting_cue:Zane=commit to the choice | voice_quality:Zane=silent | background_sound:command room hum | background_action:displays pulse | ambient_motion:red light sweeps",
                "Zane raises the morpher beneath the viewing alcove display.",
                "///FRAME_CONTRACT: beat_id=scene_01 | local_frame=1",
                "| composition.angle: low",
                "| cast.cast_zane.facing_direction: profile_left",
                "| prop.prop_morpher.frame_role: active_focal",
                "| prop.prop_morpher.screen_position: frame_center",
                "| prop.prop_morpher.condition: lit",
                "| background.background_sound: command room hum",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    graph = parse_cc_output(tmp_path, ProjectNode(project_id="slash-test", title="Slash Test"))

    zane = graph.cast["cast_zane"]
    assert "transformed" in zane.state_variants
    assert "armored ranger suit" in zane.state_variants["transformed"].description

    location = graph.locations["loc_command_center"]
    assert location.northfacing == "display wall"
    sublocation = graph.sublocations["loc_command_center_viewing_alcove"]
    assert sublocation.parent_location_id == "loc_command_center"
    assert sublocation.southfacing == "main floor below"

    prop = graph.props["prop_morpher"]
    assert prop.state_variants["active"].appearance == "lit faceplate with red energy"

    assert graph.world.world_description == "teen action sci-fi command center world"
    assert graph.world.current_period == "1990s"
    assert graph.world.technology_level == "retro-futurist alien computers"
    assert "transformation power exists" in graph.world.principles

    frame = graph.frames["f_001"]
    assert frame.location_id == "loc_command_center_viewing_alcove"
    assert "red light sweeps" in frame.atmospheric_sound_description

    cast_state = next(item for item in frame.cast_visible if item.cast_id == "cast_zane")
    assert cast_state.active_state_tag == "transformed"
    assert cast_state.screen_position == "frame_center"
    assert cast_state.facing_direction == "profile_left"

    prop_state = next(item for item in frame.prop_visible if item.prop_id == "prop_morpher")
    assert prop_state.screen_position == "frame_center"
    assert prop_state.condition == "lit"
