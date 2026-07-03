from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from pipeline.phase3_postprocessing import (
    Phase3PostprocessingContext,
    run_phase_3_postprocessing,
)


def _make_context(returncodes_by_label: dict[str, int]) -> tuple[Phase3PostprocessingContext, list[str], list[str]]:
    calls: list[str] = []
    logs: list[str] = []

    def stream_subprocess(cmd, *, cwd=None, label="", **kw):
        calls.append(label)
        return SimpleNamespace(returncode=returncodes_by_label.get(label, 0), stdout="", stderr="")

    ctx = Phase3PostprocessingContext(
        app_dir=Path("/tmp"),
        skills_dir=Path("/tmp/skills"),
        stream_subprocess=stream_subprocess,
        run_project_report=lambda p: None,
        reconcile_scene_cast_presence=lambda p: None,
        read_manifest=lambda: {},
        write_manifest=lambda m: None,
        log=lambda m: logs.append(m),
        log_ok=lambda m: logs.append("OK:" + m),
        log_warn=lambda m: logs.append("WARN:" + m),
    )
    return ctx, calls, logs


def test_dialogue_failure_does_not_hard_stop_and_continues() -> None:
    # Dialogue validation fails AND stays failing after the re-assembly heal:
    # the run must NOT raise — it demotes to a non-blocking advisory and proceeds
    # to materialize/validate-video (which the mock passes).
    ctx, calls, logs = _make_context(
        {
            "graph_validate_dialogue": 1,
            "graph_validate_dialogue(reheal)": 1,
        }
    )
    run_phase_3_postprocessing(Path("/tmp/project"), ctx)  # must not raise

    assert "graph_assemble_prompts(dialogue-reheal)" in calls  # heal attempted
    assert "graph_validate_dialogue(reheal)" in calls
    assert "graph_materialize" in calls  # pipeline continued past the gate
    assert any("non-blocking, continuing" in m for m in logs)


def test_dialogue_failure_self_heals_via_reassembly() -> None:
    # Dialogue validation fails once, then PASSES after re-assembly — logs a heal
    # and continues without any advisory.
    ctx, calls, logs = _make_context(
        {
            "graph_validate_dialogue": 1,
            "graph_validate_dialogue(reheal)": 0,
        }
    )
    run_phase_3_postprocessing(Path("/tmp/project"), ctx)  # must not raise

    assert any("self-healed via prompt re-assembly" in m for m in logs)
    assert not any("non-blocking, continuing" in m for m in logs)
    assert "graph_materialize" in calls


def test_structural_prompt_assembly_failure_still_hard_stops() -> None:
    # A genuine structural failure (prompt assembly itself) MUST still hard-stop.
    ctx, _calls, _logs = _make_context({"graph_assemble_prompts": 1})
    raised = False
    try:
        run_phase_3_postprocessing(Path("/tmp/project"), ctx)
    except RuntimeError as exc:
        raised = "prompt assembly failed" in str(exc)
    assert raised
