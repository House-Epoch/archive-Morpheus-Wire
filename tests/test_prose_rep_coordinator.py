from __future__ import annotations

import subprocess
from pathlib import Path

from graph.prose_rep_coordinator import (
    ProseDecision,
    build_story_coordination_state,
    compute_continuity_drift,
    extract_prose_decision,
    extract_prose_sensitivity,
    rep_prose_loop,
)


def _draft_text(scene_number: int, *, entry: str, exit: str) -> str:
    return f"""\
/// Scene {scene_number}
/// frame marker one
///DLG: speaker=cast_mei | line=We need to move.
/// frame marker two

///CONTRACT: scene_number={scene_number:02d}
| entry_state: cast_mei={entry}
| exit_state: cast_mei={exit}
| dialogue_count: 1
| frame_count: 2
| props_introduced: prop_letter
| props_resolved:
| plot_threads_opened: thread_{scene_number}
| plot_threads_closed:
| emotional_arc_endpoint: tense_{scene_number}

///SENSITIVITY: scene_number={scene_number:02d}
| entry_sensitivity: adjust entry {scene_number}
| exit_sensitivity: adjust exit {scene_number}
| frame_budget_sensitivity: add or remove beats
| dialogue_density_sensitivity: rebalance speaking
| tone_sensitivity: darker
| pacing_sensitivity: tighter
| parser_contract_sensitivity: add missing cast posture field with canonical enum
| enum_vocabulary_sensitivity: map lounging to lying
| id_consistency_sensitivity: replace aliases with canonical cast_mei
| frame_contract_completeness_sensitivity: add missing composition and directing keys
| continuity_confidence: 0.8
| budget_confidence: 0.9
"""


def test_extract_prose_decision_and_sensitivity(tmp_path: Path) -> None:
    draft = tmp_path / "scene_01_draft.md"
    text = _draft_text(1, entry="calm", exit="angry")
    draft.write_text(text, encoding="utf-8")

    decision = extract_prose_decision(draft)
    sensitivity = extract_prose_sensitivity(text, scene_number=1)

    assert decision.scene_id == "scene_01"
    assert decision.entry_state == {"cast_mei": "calm"}
    assert decision.exit_state == {"cast_mei": "angry"}
    assert decision.dialogue_count == 1
    assert decision.frame_count == 2
    assert sensitivity.exit_sensitivity == "adjust exit 1"
    assert sensitivity.enum_vocabulary_sensitivity == "map lounging to lying"
    assert sensitivity.frame_contract_completeness_sensitivity == "add missing composition and directing keys"
    assert sensitivity.continuity_confidence == 0.8


def test_story_state_and_continuity_drift() -> None:
    decisions = {
        1: ProseDecision(scene_id="scene_01", scene_number=1, exit_state={"cast_mei": "calm"}, frame_count=3),
        2: ProseDecision(scene_id="scene_02", scene_number=2, entry_state={"cast_mei": "injured"}, frame_count=4),
    }

    state = build_story_coordination_state(decisions, frame_budget=10, round_number=1)
    drift = compute_continuity_drift({}, decisions)

    assert state.total_frames_used == 7
    assert state.budget_remaining == 3
    assert drift == 1


def test_rep_prose_loop_reruns_with_neighbor_context(tmp_path: Path) -> None:
    creative_dir = tmp_path / "creative_output"
    scenes_dir = creative_dir / "scenes"
    scenes_dir.mkdir(parents=True)
    skeleton = creative_dir / "outline_skeleton.md"
    skeleton.write_text("///SCENE: id=scene_01\n///SCENE: id=scene_02\n", encoding="utf-8")
    calls: list[tuple[int, int, bool]] = []

    def runner(scene_number: int, coordination_context: str, round_number: int) -> subprocess.CompletedProcess[str]:
        calls.append((scene_number, round_number, "REP COORDINATION CONTEXT" in coordination_context))
        if round_number == 1:
            entry = "start" if scene_number == 1 else "mismatch"
            exit_state = "handoff" if scene_number == 1 else "done"
        else:
            entry = "start" if scene_number == 1 else "handoff"
            exit_state = "handoff" if scene_number == 1 else "done"
        (scenes_dir / f"scene_{scene_number:02d}_draft.md").write_text(
            _draft_text(scene_number, entry=entry, exit=exit_state),
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(["worker"], 0, stdout=f"scene {scene_number}", stderr="")

    results = rep_prose_loop([1, 2], skeleton, "unused.md", worker_runner=runner, max_rounds=2, frame_budget=10)

    assert len(results) == 2
    assert sorted(calls) == [(1, 1, False), (1, 2, True), (2, 1, False), (2, 2, True)]
    final_decision = extract_prose_decision(scenes_dir / "scene_02_draft.md")
    assert final_decision.entry_state == {"cast_mei": "handoff"}


def test_rep_prose_loop_recovers_printed_scene_draft(tmp_path: Path) -> None:
    creative_dir = tmp_path / "creative_output"
    scenes_dir = creative_dir / "scenes"
    scenes_dir.mkdir(parents=True)
    skeleton = creative_dir / "outline_skeleton.md"
    skeleton.write_text("///SCENE: id=scene_01\n", encoding="utf-8")

    def runner(scene_number: int, coordination_context: str, round_number: int) -> subprocess.CompletedProcess[str]:
        del coordination_context, round_number
        stdout = (
            "[prose_worker_scene_01] ///SCENE: id=scene_01 | title=One\n"
            "[prose_worker_scene_01] /// cast:cast_mei | cam:north\n"
            "[prose_worker_scene_01] Mei waits.\n"
            "[prose_worker_scene_01] ///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1\n"
            "[prose_worker_scene_01] | action_summary: Mei waits.\n"
            "[prose_worker_scene_01] | video_optimized_prompt_block: Mei waits in the room.\n"
            "[prose_worker_scene_01] | visual_flow_element: establishment\n"
            "[prose_worker_scene_01] | emotional_arc: static\n"
            "[prose_worker_scene_01] | composition.shot: medium\n"
            "[prose_worker_scene_01] | composition.angle: eye_level\n"
            "[prose_worker_scene_01] | composition.movement: static\n"
            "[prose_worker_scene_01] | composition.focus: character\n"
            "[prose_worker_scene_01] | environment.lighting.direction: ambient\n"
            "[prose_worker_scene_01] | environment.lighting.quality: soft\n"
            "[prose_worker_scene_01] | directing.dramatic_purpose: reveal\n"
            "[prose_worker_scene_01] | directing.beat_turn: Mei is established.\n"
            "[prose_worker_scene_01] | directing.pov_owner: audience\n"
            "[prose_worker_scene_01] | cast.cast_mei.posture: standing\n"
            "[prose_worker_scene_01] ///CONTRACT: scene_number=01\n"
            "[prose_worker_scene_01] | entry_state: cast_mei=calm\n"
            "[prose_worker_scene_01] | exit_state: cast_mei=calm\n"
            "[prose_worker_scene_01] | frame_count: 1\n"
            "[prose_worker_scene_01] ///SENSITIVITY: scene_number=01\n"
            "[prose_worker_scene_01] | entry_sensitivity: no prior scene\n"
            "[prose_worker_scene_01] | exit_sensitivity: align next entry\n"
            "[prose_worker_scene_01] | frame_budget_sensitivity: hold one frame\n"
            "[prose_worker_scene_01] | dialogue_density_sensitivity: no dialogue\n"
            "[prose_worker_scene_01] | tone_sensitivity: keep neutral\n"
            "[prose_worker_scene_01] | pacing_sensitivity: keep static\n"
            "[prose_worker_scene_01] | parser_contract_sensitivity: add missing keys\n"
            "[prose_worker_scene_01] | enum_vocabulary_sensitivity: use standing\n"
            "[prose_worker_scene_01] | id_consistency_sensitivity: use cast_mei\n"
            "[prose_worker_scene_01] | frame_contract_completeness_sensitivity: add cast group\n"
            "[prose_worker_scene_01] | continuity_confidence: 1.0\n"
            "[prose_worker_scene_01] | budget_confidence: 1.0\n"
            "[prose_worker_scene_01] Scene 1 complete.\n"
        )
        return subprocess.CompletedProcess(["worker", str(scene_number)], 0, stdout=stdout, stderr="")

    rep_prose_loop([1], skeleton, "unused.md", worker_runner=runner, max_rounds=1, frame_budget=1)

    draft = scenes_dir / "scene_01_draft.md"
    assert draft.exists()
    text = draft.read_text(encoding="utf-8")
    assert text.startswith("///SCENE: id=scene_01")
    assert "[prose_worker" not in text
