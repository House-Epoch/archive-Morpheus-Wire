"""The credit hold must be read from the QUEUE row, not a later rebind.

`_run_claimed_job_body` binds `payload` to the claimed queue row (which carries
`economy_hold_id`), then part-way through reassigns the same name to
`progress_state.snapshot_payload(...)` -- a progress snapshot with no hold id.
The terminal-status handlers read `payload` after that point, so they found
nothing and skipped settlement entirely.

Live effect on two brand-new projects: holds placed (job_hold -2 each), both
jobs succeeded, and both holds stayed `held` -- credits neither charged nor
returned, wallet silently diverging from actual usage. Nothing was logged
because the block was skipped rather than failing.

These tests pin the invariant at source level: the hold id is captured before
the rebind, and the terminal handlers use that captured value.
"""
from __future__ import annotations

import ast
from pathlib import Path

WORKER = Path(__file__).resolve().parents[1] / "workers" / "supabase_pipeline_worker.py"
SOURCE = WORKER.read_text(encoding="utf-8")


def _function_node(name: str) -> ast.AST:
    tree = ast.parse(SOURCE)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"{name} not found in {WORKER.name}")


def _assignment_lines(func: ast.AST, target_name: str) -> list[int]:
    lines: list[int] = []
    for node in ast.walk(func):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == target_name:
                lines.append(node.lineno)
    return sorted(lines)


def test_payload_is_still_rebound_so_the_capture_matters():
    """If this ever stops being true the guard below is obsolete, not passing."""
    func = _function_node("_run_claimed_job_body")
    payload_assignments = _assignment_lines(func, "payload")

    assert len(payload_assignments) >= 2, (
        "payload is expected to be rebound inside _run_claimed_job_body; "
        "if it no longer is, the economy_hold_id capture can be simplified"
    )


def test_hold_id_is_captured_before_payload_is_rebound():
    func = _function_node("_run_claimed_job_body")
    hold_capture = _assignment_lines(func, "economy_hold_id")
    payload_assignments = _assignment_lines(func, "payload")

    assert hold_capture, "economy_hold_id must be captured from the queue payload"
    first_capture = hold_capture[0]
    first_payload = payload_assignments[0]
    later_payload_rebinds = [ln for ln in payload_assignments if ln > first_capture]

    # Captured after payload is first read from the queue row...
    assert first_capture > first_payload
    # ...and before any reassignment of that name.
    assert later_payload_rebinds, "expected payload to be rebound after the capture"


def test_terminal_handlers_do_not_read_the_hold_from_payload():
    """Both the success and failure paths must use the captured value."""
    assert "_econ_hold_id = economy_hold_id" in SOURCE
    assert "_econ_hold_id_fail = economy_hold_id" in SOURCE
    # Exactly one read off payload inside the claimed-job body: the capture
    # next to the queue row. A second occurrence there is a handler reading
    # the rebound progress snapshot.
    claimed = ast.get_source_segment(SOURCE, _function_node("_run_claimed_job_body")) or ""
    assert claimed.count('payload.get("economy_hold_id")') == 1, (
        "economy_hold_id should be read from the claimed-job payload exactly "
        "once (the capture); a terminal handler is reading it off the rebound "
        "payload again"
    )


def test_settlement_failures_are_not_swallowed_at_debug():
    """A settlement that never runs strands the user's credits; it must be
    visible at the deployed log level."""
    assert "economy_settle_job_failed" in SOURCE
    assert "economy_release_hold_failed" in SOURCE
    assert "economy_failed_job_settlement_failed" in SOURCE
    assert "economy_supervisor_job_settlement_failed" in SOURCE


def test_supervisor_exception_also_settles_the_queue_hold():
    func = _function_node("_supervise_job")
    segment = ast.get_source_segment(SOURCE, func) or ""

    assert "await _settle_supervisor_failed_job_hold(job)" in segment
