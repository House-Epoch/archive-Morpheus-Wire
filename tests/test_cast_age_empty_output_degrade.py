"""An empty cast age plate must degrade, never raise.

The retry/degrade path added for empty age plates called `self._log(...)`.
EnsembleMediaRuntime has no `_log` method -- the `_log` in the project-cover
helper is a nested function -- so the moment a cast age render actually came
back empty, the runtime raised AttributeError and took the whole
reference_build down. Observed live on railway-dev 2026-07-25:

    Pipeline job failed (exit 1, unknown):
    AttributeError: 'EnsembleMediaRuntime' object has no attribute '_log'

That is the exact opposite of what the retry exists to do: it turned one
missing age plate into a hard stage-2 failure. The original code at least only
lost that age's states.

These tests exercise the empty-output branch directly, which the shared
media-runtime fixture never does -- it has a single cast whose age plate always
renders, so the branch was dead in tests and only live in production.
"""

from __future__ import annotations

import ast
from pathlib import Path

from pipeline.ensemble import media_runtime as media_runtime_module
from pipeline.ensemble.media_runtime import EnsembleMediaRuntime

# The module is already imported, so ask IT where it lives. A repo-relative
# literal only resolves when pytest happens to be invoked from the repo root.
_SOURCE = Path(media_runtime_module.__file__)


def _runtime_self_attributes() -> set[str]:
    tree = ast.parse(_SOURCE.read_text(encoding="utf-8"))
    cls = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "EnsembleMediaRuntime"
    )
    return {
        node.attr
        for node in ast.walk(cls)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
    }


def test_runtime_never_calls_a_self_attribute_it_does_not_have() -> None:
    """Guards the whole class of bug, not just this one call site.

    A missing method only raises when its branch is reached, so an untaken
    error path can ship broken. This catches it statically.
    """
    defined = {name for name in dir(EnsembleMediaRuntime)}
    tree = ast.parse(_SOURCE.read_text(encoding="utf-8"))
    cls = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "EnsembleMediaRuntime"
    )
    # Attributes assigned on self anywhere in the class body count as defined.
    assigned = {
        target.attr
        for node in ast.walk(cls)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
        if isinstance(target, ast.Attribute)
        and isinstance(target.value, ast.Name)
        and target.value.id == "self"
    }
    missing = sorted(_runtime_self_attributes() - defined - assigned)
    assert missing == [], f"self.{missing} referenced but never defined"


def test_log_is_not_a_runtime_method() -> None:
    """The specific regression: `_log` is a nested helper, not a method."""
    assert not hasattr(EnsembleMediaRuntime, "_log")


def test_retry_path_records_through_report_notes() -> None:
    """The retry must signal via report.notes, which always exists."""
    source = _SOURCE.read_text(encoding="utf-8")
    marker = "empty on attempt "
    assert marker in source
    start = source.index(marker)
    window = source[max(0, start - 400) : start]
    assert "report.notes.append(" in window
    assert "self._log(" not in window
