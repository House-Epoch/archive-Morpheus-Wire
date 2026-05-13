from pathlib import Path

from pipeline.phase2_schema_auto_coerce import (
    auto_coerce_phase_2_schema_misses,
    flip_dialogue_coverage_for_frame,
)


def test_flip_dialogue_coverage_targets_frame_number_not_scene_number():
    text = "\n".join(
        [
            "///FRAME_CONTRACT: scene_id=scene_03 | local_frame=1",
            "| dialogue.coverage: primary",
            "///FRAME_CONTRACT: scene_id=scene_03 | local_frame=3",
            "| dialogue.coverage: primary",
        ]
    )

    updated = flip_dialogue_coverage_for_frame(text, "3", "reaction")

    assert "local_frame=1\n| dialogue.coverage: primary" in updated
    assert "local_frame=3\n| dialogue.coverage: reaction" in updated


def test_auto_coerce_phase2_schema_misses_reassembles_after_draft_patch(tmp_path):
    scenes_dir = tmp_path / "creative_output" / "scenes"
    scenes_dir.mkdir(parents=True)
    draft_path = scenes_dir / "scene_03_draft.md"
    draft_path.write_text(
        "\n".join(
            [
                "///FRAME_CONTRACT: scene_id=scene_03 | local_frame=3",
                "| dialogue.coverage: primary",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    reassembled: list[Path] = []

    def reassemble(project_dir: Path) -> None:
        reassembled.append(project_dir)
        output_path = project_dir / "creative_output" / "creative_output.md"
        output_path.write_text(draft_path.read_text(encoding="utf-8"), encoding="utf-8")

    notes = auto_coerce_phase_2_schema_misses(
        tmp_path,
        ["HARD scene_03 frame 3 primary_dialogue_missing_marker"],
        reassemble_creative_output_for_path=reassemble,
    )

    assert notes
    assert reassembled == [tmp_path]
    assert "| dialogue.coverage: reaction" in draft_path.read_text(encoding="utf-8")
    creative_output = (tmp_path / "creative_output" / "creative_output.md").read_text(encoding="utf-8")
    assert "| dialogue.coverage: reaction" in creative_output
