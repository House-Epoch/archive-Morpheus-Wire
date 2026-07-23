import json
import os
from pathlib import Path

from pipeline.phase_reuse import phase_2_reuse_issues


def _valid_manifest_text() -> str:
    long_description = (
        "A grounded test world for manifest-only phase reuse. "
        "The description is intentionally long enough to satisfy the document "
        "size gate without relying on retired outline or prose artifacts. "
        * 12
    )
    return "\n".join(
        [
            "///Project",
            "/:project_id=project_manifest_reuse",
            "/:title=Manifest Reuse",
            "",
            "///World",
            "/:era=present day",
            f"/:description={long_description}",
            "/:visuals=clean practical interior lighting",
            "/:culture=ordinary contemporary behavior",
            "//:Principles",
            "/:id=principle_realism",
            "/:description=Actions stay physically plausible.",
            "/:visuals=No impossible visual effects.",
            "/:rules=No time jumps.",
            "",
            "///Cast",
            "/:id=cast_test",
            "/:name=Test",
            "/:age=adult",
            "/:gender=person",
            "/:summary=The test cast member anchors the reuse fixture.",
            "/:description=The test cast member waits in the room.",
            "/:head::eyes=focused eyes ::hair=short hair ::face=neutral face",
            "/:build::stature=average height ::upperbody=average upper body ::lowerbody=steady stance",
            "//:State",
            "/:id=base",
            "/:name=Base",
            "/:summary=Plain clothes ground the base continuity state.",
            "/:description=Plain clothes.",
            "/:clothing::top=plain shirt ::bottom=dark pants ::condition=clean",
            "//:State",
            "/:id=waiting",
            "/:name=Waiting",
            "/:summary=The waiting state carries the room beat.",
            "/:description=Same plain clothes, seated and waiting.",
            "/:clothing::top=plain shirt ::bottom=dark pants ::condition=clean",
            "",
            "///Locations",
            "/:id=loc_test",
            "/:name=Test Room",
            "/:summary=The test room contains the reuse fixture beat.",
            "/:description=A simple room used for parser reuse checks.",
            "/:size=small room",
            "/:structures=door, table, chair",
            "/:appearance=clean neutral room",
            "/:views::north_facing=door wall ::south_facing=table wall ::east_facing=window wall ::west_facing=blank wall",
            "//:Sub_Locations",
            "/:parent_location_id=loc_test",
            "/:id=loc_test_corner",
            "/:name=Test Room Corner",
            "/:summary=The corner is the concrete waiting stage.",
            "",
            "///Props",
            "/:id=prop_test",
            "/:name=Test Prop",
            "/:description=A small handheld object.",
            "/:appearance=plain matte object",
            "/:use=held during the frame",
            "",
            "///Beats",
            "/:id=beat_001",
            "/:time_of_day=day",
            "/:cast_present::cast_test",
            "/:primary_location::loc_test_corner",
            "/:props_present::prop_test",
            "",
            "//:Frames",
            "/:id=frame_001",
            "/:cast_visible::cast_test::center frame::midground::head facing forward::body facing camera::base=waiting with the test prop",
            "/:location::loc_test_corner",
            "/:props::prop_test::cast_test::held",
            "/:background_visual_description::room tone::quiet air=The room remains still behind the cast member.",
            "/:sfx_description=soft room tone",
            "/:atmospheric_sound_description=quiet indoor ambience",
            "/:shot_description=medium shot centered on the waiting cast member",
            "/:lighting::soft overhead light::calm=Neutral practical light.",
            "/:emotion=calm focus",
        ]
    ) + "\n"


def _write_resume_project(base: Path, *, downstream_current: bool, include_manifest: bool = True) -> None:
    creative = base / "creative_output"
    scenes = creative / "scenes"
    scenes.mkdir(parents=True)
    (creative / "outline_skeleton.md").write_text(
        "///SCENE: id=scene_01 | title=Test | location=loc_test | cast=cast_test\n",
        encoding="utf-8",
    )
    scene_draft = scenes / "scene_01_draft.md"
    scene_draft.write_text(("/// cast:cast_test | cam:medium\n" + "draft line\n" * 40), encoding="utf-8")
    creative_output = creative / "creative_output.md"
    creative_output.write_text("creative output\n" * 120, encoding="utf-8")
    if include_manifest:
        (creative / "manifest.md").write_text(_valid_manifest_text(), encoding="utf-8")

    graph = base / "graph" / "narrative_graph.json"
    image_prompt = base / "frames" / "prompts" / "f_001_image.json"
    video_prompt = base / "video" / "prompts" / "f_001_video.json"
    dialogue_report = base / "logs" / "pipeline" / "dialogue_confirmation_report.json"
    for path in (graph, image_prompt, video_prompt, dialogue_report):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")

    now = 1_700_000_000
    os.utime(creative_output, (now, now))
    os.utime(scene_draft, (now + 20, now + 20))
    output_mtime = now + 40 if downstream_current else now + 10
    for path in (graph, image_prompt, video_prompt, dialogue_report):
        os.utime(path, (output_mtime, output_mtime))


def _write_phase2_node_rep_outputs(base: Path) -> None:
    creative = base / "creative_output"
    creative.mkdir(parents=True, exist_ok=True)
    (creative / "phase2_node_rep_summary.json").write_text(
        json.dumps({"writer": "phase2_node_rep", "frames": 1}),
        encoding="utf-8",
    )
    (creative / "phase2_node_rep_frame_contracts.json").write_text(
        json.dumps(
            {
                "frame_contracts": [
                    {
                        "frame_id": "frame_001",
                        "action_summary": "Test waits in the room.",
                        "suggested_duration": 5,
                        "composition": {},
                        "directing": {},
                        "shot_variation": {},
                        "field_sensitivities": [],
                        "shot_type_sensitivities": [],
                        "cast_bundles": [],
                        "prop_bundles": [],
                        "camera_intent": {
                            "mode": "global",
                            "x": 0.5,
                            "z": -0.5,
                            "facing": "north",
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (creative / "room_intent.json").write_text(
        json.dumps(
            {
                "loc_test": {
                    "grid_width": 8.0,
                    "grid_depth": 8.0,
                    "walls": [],
                    "objects": [],
                }
            }
        ),
        encoding="utf-8",
    )
    (creative / "frame_intent.json").write_text(
        json.dumps(
            {
                "frame_001": {
                    "placements": [],
                    "camera": {
                        "mode": "global",
                        "x": 0.5,
                        "z": -0.5,
                        "facing": "north",
                    },
                }
            }
        ),
        encoding="utf-8",
    )


def test_phase2_reuse_blocks_when_node_rep_outputs_missing(tmp_path):
    """A resume must rerun phase 2 when its node-REP artifacts are absent."""
    _write_resume_project(tmp_path, downstream_current=True)

    issues = phase_2_reuse_issues(tmp_path)

    assert issues
    assert any("phase2_node_rep_summary.json missing" in issue for issue in issues)


def test_phase2_reuse_blocks_when_manifest_missing(tmp_path):
    _write_resume_project(tmp_path, downstream_current=False, include_manifest=False)
    _write_phase2_node_rep_outputs(tmp_path)

    issues = phase_2_reuse_issues(tmp_path)

    assert any("manifest.md missing" in issue for issue in issues)


def test_phase2_reuse_passes_with_valid_outputs_so_resume_can_skip(tmp_path):
    """O6 regression: --resume must be able to evaluate (and pass) phase 2."""
    _write_resume_project(tmp_path, downstream_current=True)
    _write_phase2_node_rep_outputs(tmp_path)

    issues = phase_2_reuse_issues(tmp_path)

    assert issues == []
