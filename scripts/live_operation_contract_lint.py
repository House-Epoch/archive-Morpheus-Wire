"""Check active operation dispatch and terminal calls against live contracts.

This intentionally ignores the retired stage compiler registry.  It inspects
the actual worker/bridge/CLI call sites so a declarative binding by itself
cannot hide a removed producer or terminal check.
"""
from __future__ import annotations

import ast
from pathlib import Path

from pipeline.storyatom.live_terminal_bind import TerminalBindError, validate_live_operation_bindings


ROOT = Path(__file__).resolve().parents[1]


def _function(path: Path, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    result = next((node for node in tree.body
                   if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and node.name == name), None)
    if result is None:
        raise TerminalBindError(f"active function {name} is missing from {path.name}")
    return result


def _calls(node: ast.AST) -> set[str]:
    return {call.func.id if isinstance(call.func, ast.Name) else call.func.attr
            for call in ast.walk(node) if isinstance(call, ast.Call)
            and isinstance(call.func, (ast.Name, ast.Attribute))}


def _job_eq(test: ast.AST, operation: str) -> bool:
    return any(isinstance(node, ast.Compare) and isinstance(node.left, ast.Name)
               and node.left.id == "job_key" and len(node.ops) == 1
               and isinstance(node.ops[0], ast.Eq) and len(node.comparators) == 1
               and isinstance(node.comparators[0], ast.Constant)
               and node.comparators[0].value == operation for node in ast.walk(test))


def check_live_operation_routes() -> None:
    """Fail if a current operation loses its producer or completion checker."""
    from pipeline.ensemble.worker_bridge import (
        DIRECT_PHASE_BY_OPERATION, DIRECTOR_ONLY_OPERATIONS,
        PARK_ONLY_OPERATIONS, RENDER_BY_OPERATION,
    )
    from workers.supabase_pipeline_worker import _GATE_FACT_BY_OPERATION

    validate_live_operation_bindings()
    expected_bridge = {
        "atom_outline": (1, None),
        "preproduction_build": (None, None),
        "reference_build": (None, "references"),
        "script_generation": (3, None),
        "frame_generation": (None, None),
        "video_generation": (None, None),
        "export": (None, "export"),
    }
    for operation, route in expected_bridge.items():
        if (DIRECT_PHASE_BY_OPERATION.get(operation), RENDER_BY_OPERATION.get(operation)) != route:
            raise TerminalBindError(f"{operation} active bridge producer drifted")
    if not {"frame_generation", "video_generation"} <= DIRECTOR_ONLY_OPERATIONS:
        raise TerminalBindError("Director frame/clip claims lost their direct-only route")
    if "preproduction_build" not in PARK_ONLY_OPERATIONS:
        raise TerminalBindError("entity review park lost its non-producing route")
    if {key: _GATE_FACT_BY_OPERATION.get(key) for key in (
            "reference_build", "script_generation", "frame_generation", "video_generation")} != {
            "reference_build": "references_rendered",
            "script_generation": "beats_compiled",
            "frame_generation": "frames_rendered",
            "video_generation": "deliverable_lanes",
    }:
        raise TerminalBindError("Story Atom terminal gate checker drifted")

    worker = _function(ROOT / "workers" / "supabase_pipeline_worker.py", "_run_claimed_job_body")
    for operation, publisher in {
        "atom_outline": "_publish_atom_outline_review_artifacts",
        "script_generation": "_publish_script_creative_output",
    }.items():
        if not any(_job_eq(node.test, operation) and publisher in _calls(node)
                   for node in ast.walk(worker) if isinstance(node, ast.If)):
            raise TerminalBindError(f"{operation} lost its claimed terminal publication")
    calls = _calls(worker)
    if not {"_gate_fact_success_contract_issues", "_verify_director_outcome",
            "_publish_completed_job_while_owned", "sync_project_tree"} <= calls:
        raise TerminalBindError("worker lost a live terminal checker or fenced publication")
    if not any(isinstance(node, ast.If) and "ms_director" in ast.unparse(node.test)
               and "_verify_director_outcome" in _calls(node)
               for node in ast.walk(worker)):
        raise TerminalBindError("Director result lost its claimed terminal verification")
    gate_line = next(node.lineno for node in ast.walk(worker) if isinstance(node, ast.Call)
                     and isinstance(node.func, ast.Name)
                     and node.func.id == "_gate_fact_success_contract_issues")
    final_sync_line = next(node.lineno for node in ast.walk(worker) if isinstance(node, ast.Call)
                           and isinstance(node.func, ast.Attribute)
                           and node.func.attr == "sync_project_tree" and node.lineno > gate_line)
    if gate_line >= final_sync_line:
        raise TerminalBindError("terminal graph fact check moved after destructive tree sync")

    cli = _function(ROOT / "pipeline" / "media" / "cli.py", "_run")
    export_ifs = [node for node in ast.walk(cli) if isinstance(node, ast.If)
                  and any(isinstance(part, ast.Constant) and part.value == "export"
                          for part in ast.walk(node.test))]
    if not any({"run_native_export", "verify_native_export_terminal"} <= _calls(node)
               for node in export_ifs):
        raise TerminalBindError("export CLI lost its real producer or terminal verifier")


if __name__ == "__main__":
    check_live_operation_routes()
    print("active operation producer/checker bindings: OK")
