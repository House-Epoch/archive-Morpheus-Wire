import json

from pipeline import phase1_blueprints


def test_phase1_frame_blueprint_normalization_fixes_legacy_values(tmp_path):
    (tmp_path / "source_files").mkdir()
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"frameBudget": "auto"}),
        encoding="utf-8",
    )
    skeleton = "\n".join(
        [
            "## B. Character Roster",
            "///CAST: id=cast_mei | name=Mei | role=lead | age=adult | build=slim | hair=dark | eye=brown | clothing=white robe | description=courtesan seeking freedom",
            "///CAST: id=cast_lin | name=Lin | role=lead | age=adult | build=average | hair=dark | eye=brown | clothing=shop clothes | description=florist",
            "## C. Location Roster",
            "///LOCATION: id=loc_shop | name=Florist Shop | type=interior | description=flower-lined shop",
            "## D. Prop Roster",
            "///PROP: id=prop_note | name=Love Note | appearance=folded paper | operation=read",
            "## E. Per-Scene Construction Specs",
            "///SCENE: id=scene_01 | title=Doorway | location=loc_shop | cast=cast_mei,cast_lin | props=prop_note",
            "**Beats",
            "///FRAME: scene=scene_01 | local_frame=1 | camera=north | shot_type_tag=wide | location=loc_shop | cast=cast_mei:barefoot,cast_lin:base | props=prop_note | screen_position=cast_mei=frame_right,cast_lin=frame_left | looking_at=cast_mei=cast_lin,cast_lin=cast_mei | facing_towards=cast_mei=toward_camera,cast_lin=three_quarter_right | eye_direction=cast_mei=upward,cast_lin=downward | frame_role=cast_mei=primary,cast_lin=secondary | posture=cast_mei=standing barefoot,cast_lin=sitting stunned | emotion=cast_mei=hopeful,cast_lin=awed | emotion_intensity=cast_mei=0.9,cast_lin=0.85 | action=cast_mei=smiles,cast_lin=opens door | movement=cast_mei=hair blows,cast_lin=door swing | acting_cue=cast_mei=let hope show,cast_lin=see her clearly | voice_quality=cast_mei=silent,cast_lin=silent | has_dialogue=false | dialogue=none | description=Lin opens the door and sees Mei.",
        ]
    )
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text(skeleton + "\n", encoding="utf-8")

    result = phase1_blueprints._phase1_normalize_frame_blueprints(tmp_path)

    assert result["applied"] is True
    assert phase1_blueprints._phase_1_skeleton_issues(tmp_path) == []

    text = (tmp_path / "creative_output" / "outline_skeleton.md").read_text(encoding="utf-8")
    assert "screen_position=cast_mei=frame_right_third,cast_lin=frame_left_third" in text
    assert "facing_towards=cast_mei=forward,cast_lin=three_quarter_right" in text
    assert "eye_direction=cast_mei=glancing_up,cast_lin=glancing_down" in text
    assert "frame_role=cast_mei=subject,cast_lin=object" in text
    assert "posture=cast_mei=standing,cast_lin=sitting" in text
    assert "background_sound=steady location room tone" in text


def test_phase1_frame_blueprint_normalization_drops_unknown_cast_map_keys(tmp_path):
    (tmp_path / "source_files").mkdir()
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"frameBudget": "auto"}),
        encoding="utf-8",
    )
    skeleton = "\n".join(
        [
            "## B. Character Roster",
            "///CAST: id=cast_gregory | name=Gregory | role=lead | age=adult | build=lean | hair=dark | eye=brown | clothing=red ranger suit | description=red ranger",
            "///CAST: id=cast_rita_repulsa | name=Rita Repulsa | role=antagonist | age=adult | build=imposing | hair=dark | eye=green | clothing=witch armor | description=cosmic villain",
            "## C. Location Roster",
            "///LOCATION: id=loc_moon_ruins | name=Moon Ruins | type=exterior | description=lunar battle site",
            "## D. Prop Roster",
            "///PROP: id=prop_power_coins | name=Power Coins | appearance=glowing coins | operation=morph",
            "## E. Per-Scene Construction Specs",
            "///SCENE: id=scene_01 | title=Final Battle | location=loc_moon_ruins | cast=cast_gregory,cast_rita_repulsa | props=prop_power_coins",
            "**Beats",
            "///FRAME: scene=scene_01 | local_frame=1 | camera=wide | shot_type_tag=wide | location=loc_moon_ruins | cast=cast_gregory,cast_rita_repulsa | props=prop_power_coins | screen_position=cast_gregory=frame_left,cast_rita_repulsa=frame_right | looking_at=cast_gregory=cast_rita_repulsa,cast_rita_repulsa=cast_gregory | facing_towards=cast_gregory=profile_right,cast_rita_repulsa=profile_left | eye_direction=cast_gregory=at_target,cast_rita_repulsa=at_target | frame_role=cast_gregory=subject,cast_rita_repulsa=object | posture=cast_gregory=standing,cast_rita_repulsa=standing | emotion=cast_gregory=redeeming,cast_rita_repulsa=angry | emotion_intensity=cast_gregory=0.9,cast_rita_repulsa=0.85 | action=cast_gregory=returns coins,cast_others=fighting | movement=cast_gregory=steps forward,cast_rita_repulsa=looms | acting_cue=cast_gregory=redemption,cast_rita= rage | voice_quality=cast_gregory=declaring,cast_rita=shouting | background_sound=epic blasts | background_action=army clash | ambient_motion=energy waves | has_dialogue=true | dialogue=I am and always will be the Red Ranger. | description=Battle climax.",
        ]
    )
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text(skeleton + "\n", encoding="utf-8")

    result = phase1_blueprints._phase1_normalize_frame_blueprints(tmp_path)

    assert result["applied"] is True
    text = (tmp_path / "creative_output" / "outline_skeleton.md").read_text(encoding="utf-8")
    assert "cast_others" not in text
    assert "cast_rita=" not in text
    assert "action=cast_gregory=returns coins,cast_rita_repulsa=reacts within the frame" in text
    assert "acting_cue=cast_gregory=redemption,cast_rita_repulsa=listen and react" in text
    assert phase1_blueprints._phase_1_skeleton_issues(tmp_path) == []


def test_phase1_skeleton_quality_ignores_free_text_cast_tokens(tmp_path):
    (tmp_path / "source_files").mkdir()
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"frameBudget": "auto"}),
        encoding="utf-8",
    )
    skeleton = "\n".join(
        [
            "## B. Character Roster",
            "///CAST: id=cast_gregory | name=Gregory | role=lead | age=adult | build=athletic | hair=dark | eye=brown | clothing=red suit | description=red ranger",
            "///CAST: id=cast_tommy_oliver | name=Tommy Oliver | role=mentor | age=adult | build=athletic | hair=dark | eye=brown | clothing=white suit | description=mentor ranger",
            "## C. Location Roster",
            "///LOCATION: id=loc_pyramid | name=Pyramid | type=exterior | description=cosmic pyramid",
            "## D. Prop Roster",
            "///PROP: id=prop_power_coins | name=Power Coins | appearance=glowing coins | operation=morph",
            "## E. Per-Scene Construction Specs",
            "///SCENE: id=scene_01 | title=Assault | location=loc_pyramid | cast=cast_gregory,cast_tommy_oliver | cast_states=cast_gregory:base,cast_tommy_oliver:base | props=prop_power_coins",
            "**Beats",
            "///FRAME: scene=scene_01 | local_frame=1 | camera=north | shot_type_tag=wide | location=loc_pyramid | cast=cast_gregory,cast_tommy_oliver | props=prop_power_coins | screen_position=cast_gregory=frame_center,cast_tommy_oliver=frame_right_third | looking_at=cast_gregory=cast_tommy_oliver,cast_tommy_oliver=cast_gregory | facing_towards=cast_gregory=forward,cast_tommy_oliver=three_quarter_left | eye_direction=cast_gregory=forward,cast_tommy_oliver=at_target | frame_role=cast_gregory=subject,cast_tommy_oliver=object | posture=cast_gregory=standing,cast_tommy_oliver=standing | emotion=cast_gregory=focused,cast_tommy_oliver=concerned | emotion_intensity=cast_gregory=0.6,cast_tommy_oliver=0.5 | action=cast_gregory=Establish positions of cast_gregory cast_to,cast_tommy_oliver=reacts within the frame | movement=cast_gregory=steps forward,cast_tommy_oliver=holds position | acting_cue=cast_gregory=lead clearly,cast_tommy_oliver=listen and react | voice_quality=cast_gregory=silent,cast_tommy_oliver=silent | background_sound=energy hum | background_action=coins glow | ambient_motion=light sweeps | has_dialogue=false | dialogue=none | description=Free text mentions cast_to after truncation, but it is not a structured cast reference.",
        ]
    )
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text(skeleton + "\n", encoding="utf-8")

    assert phase1_blueprints._phase_1_skeleton_issues(tmp_path) == []


def test_phase1_skeleton_quality_still_flags_missing_structured_cast(tmp_path):
    (tmp_path / "source_files").mkdir()
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"frameBudget": "auto"}),
        encoding="utf-8",
    )
    skeleton = "\n".join(
        [
            "## B. Character Roster",
            "///CAST: id=cast_gregory | name=Gregory | role=lead | age=adult | build=athletic | hair=dark | eye=brown | clothing=red suit | description=red ranger",
            "## C. Location Roster",
            "///LOCATION: id=loc_pyramid | name=Pyramid | type=exterior | description=cosmic pyramid",
            "## D. Prop Roster",
            "///PROP: id=prop_power_coins | name=Power Coins | appearance=glowing coins | operation=morph",
            "## E. Per-Scene Construction Specs",
            "///SCENE: id=scene_01 | title=Assault | location=loc_pyramid | cast=cast_gregory,cast_missing | props=prop_power_coins",
            "**Beats",
            "///FRAME: scene=scene_01 | local_frame=1 | camera=north | shot_type_tag=wide | location=loc_pyramid | cast=cast_gregory | props=prop_power_coins | screen_position=cast_gregory=frame_center | looking_at=cast_gregory=scene | facing_towards=cast_gregory=forward | eye_direction=cast_gregory=forward | frame_role=cast_gregory=subject | posture=cast_gregory=standing | emotion=cast_gregory=focused | emotion_intensity=cast_gregory=0.6 | action=cast_gregory=steps forward | movement=cast_gregory=steps | acting_cue=cast_gregory=lead clearly | voice_quality=cast_gregory=silent | background_sound=energy hum | background_action=coins glow | ambient_motion=light sweeps | has_dialogue=false | dialogue=none | description=Valid frame.",
        ]
    )
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text(skeleton + "\n", encoding="utf-8")

    issues = phase1_blueprints._phase_1_skeleton_issues(tmp_path)

    assert any("cast_missing" in issue for issue in issues)


def test_phase1_skeleton_quality_requires_frame_budget_exact_count(tmp_path):
    (tmp_path / "source_files").mkdir()
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"frameBudget": 3}),
        encoding="utf-8",
    )
    skeleton = "\n".join(
        [
            "## B. Character Roster",
            "///CAST: id=cast_zane | name=Zane | role=lead | age=adult | build=athletic | hair=dark | eye=brown | clothing=ranger suit | description=red ranger",
            "## C. Location Roster",
            "///LOCATION: id=loc_command_center | name=Command Center | type=interior | description=control room",
            "## D. Prop Roster",
            "///PROP: id=prop_morpher | name=Morpher | appearance=metal device | operation=morph",
            "## E. Per-Scene Construction Specs",
            "///SCENE: id=scene_01 | title=Alert | location=loc_command_center | cast=cast_zane | props=prop_morpher",
            "**Beats",
            "///FRAME: scene=scene_01 | local_frame=1 | camera=north | shot_type_tag=wide | location=loc_command_center | cast=cast_zane | props=prop_morpher | screen_position=cast_zane=frame_center | looking_at=cast_zane=scene | facing_towards=cast_zane=forward | eye_direction=cast_zane=forward | frame_role=cast_zane=subject | posture=cast_zane=standing | emotion=cast_zane=focused | emotion_intensity=cast_zane=0.8 | action=cast_zane=waits | movement=cast_zane=still | acting_cue=cast_zane=hold focus | voice_quality=cast_zane=silent | background_sound=alarms | background_action=console lights pulse | ambient_motion=light flicker | has_dialogue=false | dialogue=none | description=Zane waits.",
        ]
    )
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text(skeleton + "\n", encoding="utf-8")

    issues = phase1_blueprints._phase_1_skeleton_issues(tmp_path)

    assert any("has 1 ///FRAME tags; expected exactly 3" in issue for issue in issues)


def test_phase1_scene_map_repair_allocates_exact_frame_budget(tmp_path):
    (tmp_path / "source_files").mkdir()
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"frameBudget": 5}),
        encoding="utf-8",
    )
    (tmp_path / "source_files" / "scene_map.json").write_text(
        json.dumps(
            {
                "scenes": [
                    {
                        "scene_number": 1,
                        "title": "Arrival",
                        "location_hint": "Command Center",
                        "cast_hint": ["Zane"],
                        "summary": "Zane receives the alert.",
                        "estimated_frames": 2,
                    },
                    {
                        "scene_number": 2,
                        "title": "Moon Ambush",
                        "location_hint": "Moon Ruins",
                        "cast_hint": ["Rita Repulsa"],
                        "summary": "Rita springs the trap.",
                        "estimated_frames": 3,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    skeleton = "\n".join(
        [
            "## B. Character Roster",
            "///CAST: id=cast_zane | name=Zane | role=lead | age=adult | build=athletic | hair=dark | eye=brown | clothing=ranger suit | description=red ranger",
            "///CAST: id=cast_rita_repulsa | name=Rita Repulsa | role=antagonist | age=adult | build=imposing | hair=dark | eye=green | clothing=witch armor | description=cosmic villain",
            "## C. Location Roster",
            "///LOCATION: id=loc_command_center | name=Command Center | type=interior | description=control room",
            "///LOCATION: id=loc_moon_ruins | name=Moon Ruins | type=exterior | description=lunar ruins",
            "## D. Prop Roster",
            "///PROP: id=prop_morpher | name=Morpher | appearance=metal device | operation=morph",
            "## E. Per-Scene Construction Specs",
            "**Scene 1: legacy prose with no parser frames",
            "**Scene 2: legacy prose with no parser frames",
        ]
    )
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text(skeleton + "\n", encoding="utf-8")

    result = phase1_blueprints._phase_1_repair_skeleton_from_scene_map(tmp_path)
    normalize = phase1_blueprints._phase1_normalize_frame_blueprints(tmp_path)

    text = (tmp_path / "creative_output" / "outline_skeleton.md").read_text(encoding="utf-8")
    assert result["applied"] is True
    assert result["frame_count"] == 5
    assert normalize["frame_count"] == 5
    assert text.count("///BEAT:") == 2
    assert text.count("///BEAT_STAGING:") == 2
    assert "///SCENE:" not in text
    assert text.count("///FRAME:") == 5
    assert phase1_blueprints._phase_1_skeleton_issues(tmp_path) == []


def test_phase1_graph_healer_payload_only_updates_flagged_fields(tmp_path):
    (tmp_path / "source_files").mkdir()
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"frameBudget": "auto"}),
        encoding="utf-8",
    )
    line = (
        "///FRAME: scene=scene_01 | local_frame=1 | camera=north | shot_type_tag=wide | "
        "location=loc_shop | cast=cast_mei:base | props= | "
        "screen_position=cast_mei=frame_center | looking_at=cast_mei=scene | "
        "facing_towards=cast_mei=forward | eye_direction=cast_mei=downward | "
        "frame_role=cast_mei=subject | posture=cast_mei=standing | "
        "emotion=cast_mei=hopeful | emotion_intensity=cast_mei=0.8 | "
        "action=cast_mei=waits | movement=cast_mei=still | "
        "acting_cue=cast_mei=soft anticipation | voice_quality=cast_mei=silent | "
        "background_sound=night air | background_action=flowers sway | "
        "ambient_motion=lantern flicker | has_dialogue=false | dialogue=none | "
        "description=Mei waits."
    )
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text(line + "\n", encoding="utf-8")

    result = phase1_blueprints._phase1_apply_healer_payload(
        tmp_path,
        {
            "patches": [
                {
                    "scene": "scene_01",
                    "local_frame": 1,
                    "fields": {
                        "eye_direction": "cast_mei=glancing_down",
                        "description": "This should not be applied.",
                    },
                }
            ]
        },
        ["scene_01 frame 1 invalid eye_direction for cast_mei: 'downward'"],
    )

    assert result["applied"] is True
    text = (tmp_path / "creative_output" / "outline_skeleton.md").read_text(encoding="utf-8")
    assert "eye_direction=cast_mei=glancing_down" in text
    assert "description=Mei waits." in text
    assert "This should not be applied" not in text
