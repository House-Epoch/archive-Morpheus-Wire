from pathlib import Path

from pipeline.phase2_contract_healer import apply_graph_healer_payload, drop_removed_pose_issues
from pipeline.graph.prose_schema_counterwave import collect_phase2_schema_counter_signals


def _write_phase2_project(tmp_path: Path, scene_text: str) -> None:
    (tmp_path / "creative_output" / "scenes").mkdir(parents=True)
    skeleton = "\n".join(
        [
            "///CAST: id=cast_mei | name=Mei | role=lead | age=adult | description=courtesan",
            "///CAST: id=cast_lin | name=Lin | role=lead | age=adult | description=florist",
            "///LOCATION: id=loc_shop | name=Flower Shop | description=lantern-lit shop",
            "///SCENE: id=scene_01 | title=Doorway Reveal | location=loc_shop | cast=cast_mei,cast_lin | mood=tense,revealing | pacing=slow",
        ]
    )
    (tmp_path / "creative_output" / "outline_skeleton.md").write_text(skeleton + "\n", encoding="utf-8")
    (tmp_path / "creative_output" / "scenes" / "scene_01_draft.md").write_text(scene_text, encoding="utf-8")
    (tmp_path / "creative_output" / "creative_output.md").write_text(scene_text, encoding="utf-8")


def test_phase2_pose_repetition_requires_actual_repeated_signature(tmp_path):
    scene_text = "\n".join(
        [
            "///SCENE: id=scene_01 | title=Doorway Reveal | mood=tense,revealing | pacing=slow",
            "/// cast:Mei | cam:medium",
            "Mei waits at the doorway.",
            "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1",
            "| cast.cast_mei.frame_role: subject",
            "| cast.cast_mei.posture: standing",
            "| cast.cast_mei.facing_direction: forward",
            "/// cast:Lin | cam:medium",
            "Lin sees her.",
            "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=2",
            "| cast.cast_lin.frame_role: subject",
            "| cast.cast_lin.posture: standing",
            "| cast.cast_lin.facing_direction: forward",
        ]
    )
    _write_phase2_project(tmp_path, scene_text + "\n")

    issues = [
        signal.issue_type
        for signal in collect_phase2_schema_counter_signals(tmp_path)
    ]

    assert "high_tension_pose_repetition" not in issues


def test_phase2_pose_repetition_gate_disabled_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("MORPHEUSWIRE_PHASE2_ENFORCE_POSE_VARIATION", raising=False)
    scene_text = "\n".join(
        [
            "///SCENE: id=scene_01 | title=Doorway Reveal | mood=tense,revealing | pacing=slow",
            "/// cast:Mei | cam:medium",
            "Mei waits at the doorway.",
            "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1",
            "| cast.cast_mei.frame_role: subject",
            "| cast.cast_mei.posture: standing",
            "| cast.cast_mei.facing_direction: forward",
            "/// cast:Mei | cam:medium",
            "Mei holds her ground.",
            "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=2",
            "| cast.cast_mei.frame_role: subject",
            "| cast.cast_mei.posture: standing",
            "| cast.cast_mei.facing_direction: forward",
        ]
    )
    _write_phase2_project(tmp_path, scene_text + "\n")

    issues = [
        signal.issue_type
        for signal in collect_phase2_schema_counter_signals(tmp_path)
    ]

    assert "high_tension_pose_repetition" not in issues


def test_phase2_pose_repetition_gate_stays_disabled_when_env_requests_legacy_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_ENFORCE_POSE_VARIATION", "1")
    scene_text = "\n".join(
        [
            "///SCENE: id=scene_01 | title=Doorway Reveal | mood=tense,revealing | pacing=slow",
            "/// cast:Mei | cam:medium",
            "Mei waits at the doorway.",
            "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1",
            "| cast.cast_mei.frame_role: subject",
            "| cast.cast_mei.posture: standing",
            "| cast.cast_mei.facing_direction: forward",
            "/// cast:Mei | cam:medium",
            "Mei holds her ground.",
            "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=2",
            "| cast.cast_mei.frame_role: subject",
            "| cast.cast_mei.posture: standing",
            "| cast.cast_mei.facing_direction: forward",
        ]
    )
    _write_phase2_project(tmp_path, scene_text + "\n")

    issues = [
        signal.issue_type
        for signal in collect_phase2_schema_counter_signals(tmp_path)
    ]

    assert "high_tension_pose_repetition" not in issues


def test_phase2_removed_pose_issue_filter_drops_legacy_counterwave_failures():
    issues = drop_removed_pose_issues(
        [
            "HARD scene_02 high_tension_pose_repetition at cast.*.posture/cast.*.facing_direction",
            "FRAME_CONTRACT #1 missing required key(s): sfx_description",
        ]
    )

    assert issues == [
        "FRAME_CONTRACT #1 missing required key(s): sfx_description",
    ]


def test_phase2_graph_healer_payload_patches_only_allowed_contract_fields(tmp_path):
    scene_text = "\n".join(
        [
            "///SCENE: id=scene_01 | title=Doorway Reveal | mood=tense,revealing | pacing=slow",
            "/// cast:Mei | cam:medium",
            "Mei waits at the doorway.",
            "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1",
            "| shot_description: eye-level frame on Mei",
            "| cast.cast_mei.frame_role: subject",
            "| cast.cast_mei.posture: standing",
            "| cast.cast_mei.facing_direction: forward",
        ]
    )
    _write_phase2_project(tmp_path, scene_text + "\n")

    result = apply_graph_healer_payload(
        tmp_path,
        {
            "patches": [
                {
                    "scene": "scene_01",
                    "local_frame": 1,
                    "fields": {
                        "cast.cast_mei.facing_direction": "profile_left",
                        "shot_description": "low-angle frame on Mei",
                        "description": "do not rewrite prose",
                    },
                },
                {
                    "scene": "scene_02",
                    "local_frame": 1,
                    "fields": {"shot_description": "dutch angle"},
                },
            ]
        },
        ["HARD scene_01 high_tension_pose_repetition at cast.*.posture/cast.*.facing_direction"],
    )

    assert result["applied"] is True
    text = (tmp_path / "creative_output" / "scenes" / "scene_01_draft.md").read_text(encoding="utf-8")
    assert "| cast.cast_mei.facing_direction: profile_left" in text
    assert "| shot_description: low-angle frame on Mei" in text
    assert "do not rewrite prose" not in text
    assert "dutch" not in text


def test_phase2_graph_healer_payload_uses_reassemble_callbacks(tmp_path):
    scene_text = "\n".join(
        [
            "///SCENE: id=scene_01 | title=Doorway Reveal | mood=tense,revealing | pacing=slow",
            "/// cast:Mei | cam:medium",
            "Mei waits at the doorway.",
            "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1",
            "| cast.cast_mei.frame_role: subject",
            "| cast.cast_mei.posture: standing",
            "| cast.cast_mei.facing_direction: forward",
        ]
    )
    _write_phase2_project(tmp_path, scene_text + "\n")

    def scan_phase_1_state(_project_dir: Path) -> dict:
        return {"expected_scene_numbers": [1], "missing_scene_numbers": []}

    def assemble_creative_output_from_drafts(project_dir: Path, _scene_numbers: list[int]) -> Path:
        output_path = project_dir / "creative_output" / "creative_output.md"
        draft_path = project_dir / "creative_output" / "scenes" / "scene_01_draft.md"
        output_path.write_text(draft_path.read_text(encoding="utf-8"), encoding="utf-8")
        return output_path

    result = apply_graph_healer_payload(
        tmp_path,
        {
            "patches": [
                {
                    "scene": "scene_01",
                    "local_frame": 1,
                    "fields": {"cast.cast_mei.facing_direction": "profile_left"},
                },
            ]
        },
        ["HARD scene_01 high_tension_pose_repetition at cast.*.posture/cast.*.facing_direction"],
        scan_phase_1_state=scan_phase_1_state,
        assemble_creative_output_from_drafts=assemble_creative_output_from_drafts,
    )

    assert result["applied"] is True
    assert "creative_output/creative_output.md" in result["files_changed"]
    creative_output = (tmp_path / "creative_output" / "creative_output.md").read_text(encoding="utf-8")
    assert "| cast.cast_mei.facing_direction: profile_left" in creative_output
