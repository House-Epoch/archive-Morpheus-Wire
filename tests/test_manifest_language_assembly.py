import subprocess
from pathlib import Path

from pipeline.manifest_language_assembly import (
    assemble_creative_output_from_drafts,
    extract_scene_draft_from_worker_output,
    recover_scene_draft_from_worker_output,
    repair_creative_output_parity,
)


def test_assemble_creative_output_from_drafts_prepends_scene_tag_and_repairs_contract(tmp_path: Path) -> None:
    creative_dir = tmp_path / "creative_output"
    scenes_dir = creative_dir / "scenes"
    scenes_dir.mkdir(parents=True)
    (creative_dir / "outline_skeleton.md").write_text(
        "///BEAT: id=scene_01 | title=Signal | location=rooftop | pacing=measured | mood=tense\n",
        encoding="utf-8",
    )
    (scenes_dir / "scene_01_draft.md").write_text(
        "\n".join(
            [
                "```md",
                "/// cast: cast_lyra | cam: east | dlg | facing_towards: cast_lyra=profile_left",
                "///CONTRACT: grounded continuity",
                "///SENSITIVITY: safe",
                "```",
            ]
        ),
        encoding="utf-8",
    )

    output_path = assemble_creative_output_from_drafts(tmp_path, [1])

    text = output_path.read_text(encoding="utf-8")
    assert text.startswith("///BEAT: id=scene_01 | title=Signal")
    assert "///FRAME_CONTRACT: beat_id=scene_01 | local_frame=1" in text
    assert "| dialogue.coverage: primary" in text
    assert "| cast.cast_lyra.facing_direction: profile_left" in text
    assert "| _stub: true" in text


def test_repair_creative_output_parity_drops_orphan_and_backfills_required_keys() -> None:
    logs: list[str] = []
    text = "\n".join(
        [
            "///BEAT: id=scene_01 | location=rooftop | pacing=measured",
            "///FRAME_CONTRACT: beat_id=scene_01 | local_frame=99",
            "| action_summary: orphan contract",
            "/// cast: cast_lyra | cam: west",
            "///FRAME_CONTRACT: beat_id=scene_01 | local_frame=1",
            "| action_summary: kept contract",
            "| suggested_duration: 5",
        ]
    )

    repaired = repair_creative_output_parity(text, log_fn=logs.append)

    assert "orphan contract" not in repaired
    assert "kept contract" in repaired
    assert "| video_optimized_prompt_block: subject in scene; ambient lighting; neutral mood" in repaired
    assert "| dialogue.coverage: none" in repaired
    assert "| _backfilled:" in repaired
    assert any("dropped 1 orphan" in item for item in logs)
    assert any("backfilled" in item for item in logs)


def test_extract_scene_draft_from_worker_output_strips_stream_prefixes_and_ansi() -> None:
    result = subprocess.CompletedProcess(
        args=["worker"],
        returncode=0,
        stdout="\n".join(
            [
                "noise before draft",
                "[prose_worker_scene_1] \x1b[32m///BEAT: id=scene_01 | title=Signal\x1b[0m",
                "[prose_worker_scene_1] /// cast: cast_lyra | cam: east",
                "[prose_worker_scene_1] ///FRAME_CONTRACT: beat_id=scene_01 | local_frame=1",
                "[prose_worker_scene_1] | action_summary: Lyra waits",
                "[prose_worker_scene_1] ///CONTRACT: grounded continuity",
                "[prose_worker_scene_1] ///SENSITIVITY: safe",
                "[prose_worker_scene_1] Scene 01 complete.",
            ]
        ),
        stderr="",
    )

    recovered = extract_scene_draft_from_worker_output(1, result)

    assert recovered.startswith("///BEAT: id=scene_01 | title=Signal")
    assert "[prose_worker_scene_1]" not in recovered
    assert "\x1b" not in recovered
    assert "Scene 01 complete" not in recovered
    assert recovered.endswith("\n")


def test_recover_scene_draft_from_worker_output_writes_stdout_draft(tmp_path: Path) -> None:
    logs: list[str] = []
    result = subprocess.CompletedProcess(
        args=["worker"],
        returncode=0,
        stdout="\n".join(
            [
                "[creative_coordinator] ///BEAT: id=scene_01 | title=Signal",
                "[creative_coordinator] /// cast: cast_lyra | cam: east",
                "[creative_coordinator] ///FRAME_CONTRACT: beat_id=scene_01 | local_frame=1",
                "[creative_coordinator] | action_summary: Lyra waits",
                "[creative_coordinator] ///CONTRACT: grounded continuity",
                "[creative_coordinator] ///SENSITIVITY: safe",
            ]
        ),
        stderr="",
    )

    draft_path = recover_scene_draft_from_worker_output(tmp_path, 1, result, log_ok=logs.append)

    assert draft_path == tmp_path / "creative_output" / "scenes" / "scene_01_draft.md"
    assert draft_path is not None and draft_path.exists()
    assert draft_path.read_text(encoding="utf-8").startswith("///BEAT: id=scene_01")
    assert logs and "Recovered scene 01 draft" in logs[0]
