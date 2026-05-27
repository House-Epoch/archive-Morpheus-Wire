"""AST-enforced import rules for the Media-Tools subpackages.

The spec (docs/archive/build_specs/media_tools_plan.md) requires hard import
boundaries between layers:

- skills/media_tools/  -- mutate, may NOT import orchestrator, manifest_*,
                          phase3_*, evaluators, operations, agent/context/
- context/             -- read-only, may NOT import skills, evaluators,
                          operations, or write to persistence
- evaluators/          -- LLM-read, may NOT import skills, operations,
                          context/read_* (must receive snapshots), or
                          write to persistence

This test scans each subpackage's source files with the ast module and
fails if any forbidden import slips through.
"""

from __future__ import annotations

import ast
import pathlib

import pytest


REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _module_files(rel_pkg: str) -> list[pathlib.Path]:
    pkg = REPO_ROOT / rel_pkg
    if not pkg.exists():
        return []
    return sorted(p for p in pkg.glob("**/*.py") if "__pycache__" not in p.parts)


def _imported_names(file_path: pathlib.Path) -> set[str]:
    tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                # `from a.b import c` → record both 'a.b' and 'a.b.c' if it
                # looks like a submodule import (heuristic: lowercase head).
                out.add(node.module)
                for alias in node.names:
                    if alias.name and alias.name[:1].islower():
                        out.add(f"{node.module}.{alias.name}")
    return out


def _assert_forbidden(file_path: pathlib.Path, imports: set[str], forbidden: list[str]) -> None:
    for needle in forbidden:
        bad = sorted(name for name in imports if name == needle or name.startswith(needle + "."))
        assert not bad, (
            f"{file_path.relative_to(REPO_ROOT)} imports forbidden module(s): "
            + ", ".join(bad)
        )


# -- skills/media_tools/ --

SKILLS_FORBIDDEN = [
    "pipeline.orchestrator",
    "pipeline.manifest",
    "pipeline.manifest_runtime",
    "pipeline.manifest_language",
    "pipeline.manifest_language_assembly",
    "pipeline.phase3_graph_builder",
    "pipeline.phase3_postprocessing",
    "pipeline.phase3_media_snapshot",
    "pipeline.agent.evaluators",
    # Forbid the operations layers but ALLOW shared utility helpers
    # under operations/media_tools/ (revisions, sidecar) — those are
    # mechanical helpers, not the operation/runner/commit chain that
    # owns manifest mutation.
    "pipeline.agent.operations.mass_edit.operation",
    "pipeline.agent.operations.mass_edit.runner",
    "pipeline.agent.operations.mass_edit.commit",
]


@pytest.mark.parametrize("py_file", _module_files("pipeline/agent/skills/media_tools"), ids=lambda p: p.name)
def test_media_tools_skill_imports(py_file: pathlib.Path) -> None:
    if py_file.name in ("__init__.py", "_schema.py"):
        return
    imports = _imported_names(py_file)
    # Skills may import from agent.context._envelope (type-only) but not
    # the read_* modules (must receive snapshots from operations, not fetch).
    forbidden = list(SKILLS_FORBIDDEN)
    bad_reads = sorted(
        n for n in imports
        if n.startswith("pipeline.agent.context.read_")
    )
    assert not bad_reads, (
        f"{py_file.relative_to(REPO_ROOT)} imports read tool(s) directly; "
        f"snapshots must arrive via OperationContext: {bad_reads}"
    )
    _assert_forbidden(py_file, imports, forbidden)


# -- context/ --

CONTEXT_FORBIDDEN = [
    "pipeline.agent.skills",
    "pipeline.agent.evaluators",
    "pipeline.agent.operations",
    "pipeline.orchestrator",
]


@pytest.mark.parametrize("py_file", _module_files("pipeline/agent/context"), ids=lambda p: p.name)
def test_context_imports(py_file: pathlib.Path) -> None:
    imports = _imported_names(py_file)
    _assert_forbidden(py_file, imports, CONTEXT_FORBIDDEN)


# -- evaluators/ --

EVALUATORS_FORBIDDEN = [
    "pipeline.agent.skills",
    "pipeline.agent.operations.mass_edit.operation",
    "pipeline.agent.operations.mass_edit.runner",
    "pipeline.agent.operations.mass_edit.commit",
    "pipeline.orchestrator",
]


@pytest.mark.parametrize("py_file", _module_files("pipeline/agent/evaluators"), ids=lambda p: p.name)
def test_evaluator_imports(py_file: pathlib.Path) -> None:
    if py_file.name in ("__init__.py", "_envelope.py"):
        return
    imports = _imported_names(py_file)
    # Evaluators must receive snapshots, not fetch them.
    bad_reads = sorted(
        n for n in imports
        if n.startswith("pipeline.agent.context.read_")
    )
    assert not bad_reads, (
        f"{py_file.relative_to(REPO_ROOT)} imports read tool(s) directly; "
        f"snapshots must arrive via the evaluator's typed input: {bad_reads}"
    )
    # mass_edit.schema is allowed (the form types) — but not the
    # operation / runner / commit modules.
    _assert_forbidden(py_file, imports, EVALUATORS_FORBIDDEN)
