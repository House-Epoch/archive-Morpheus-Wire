#!/usr/bin/env python3
"""Scoped FIX-11 checks for project-path IO boundaries.

The first local enforcement slice protects the new and repaired contract
bindings from raw pathlib reads/writes. The repository-wide historical sweep
remains deliberately out of scope.
"""
from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROJECT_IO_BINDINGS = {
    "web/sidecar_chat_state.py": (
        "load_conversations_index", "save_conversations_index",
        "load_conversation_history", "save_conversation_history", "save_chat_focus",
    ),
    "pipeline/storyatom/adapter.py": (
        "intake_complete", "_outline_artifacts_present", "stage1_complete",
        "store_checkpoint_complete",
    ),
    "pipeline/storyatom/readiness.py": ("_json_has_nonempty_rows", "_authored_empty_cast"),
    "pipeline/storyatom/authoring_checkpoint.py": (
        "incomplete_authoring_frontier", "source_repair_frontier", "preserved_chrono_frontier",
        "stage3_authorship_complete", "later_authorship_started", "unfinished_authorship",
        "frame_authorship_complete",
    ),
    "pipeline/storyatom/outline_artifacts.py": (
        "materialize_atom_outline_artifacts", "materialize_creative_output",
    ),
}
REQUIRED_BINDINGS = (
    ("pipeline/storyatom/outline_artifacts.py", "materialize_creative_output"),
    ("workers/supabase_pipeline_worker.py", "_publish_script_creative_output"),
)
REQUIRED_CALLS = (
    ("workers/supabase_pipeline_worker.py", "_publish_script_creative_output", "materialize_creative_output"),
    ("workers/supabase_pipeline_worker.py", "_run_claimed_job_body", "_publish_script_creative_output"),
)
RAW_PROJECT_IO = frozenset({"read_text", "write_text", "read_bytes", "write_bytes", "open", "is_file", "is_dir", "exists"})


def scan_source(source: str, protected_functions: tuple[str, ...]) -> list[tuple[int, str]]:
    tree = ast.parse(source)
    wanted = set(protected_functions)
    findings: list[tuple[int, str]] = []

    class Visitor(ast.NodeVisitor):
        def __init__(self) -> None:
            self.functions: list[str] = []
            self.found: set[str] = set()

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            self.functions.append(node.name)
            if node.name in wanted:
                self.found.add(node.name)
                self.generic_visit(node)
            self.functions.pop()

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Call(self, node: ast.Call) -> None:
            bare = node.func.attr if isinstance(node.func, ast.Attribute) else ""
            if self.functions and self.functions[-1] in wanted and bare in RAW_PROJECT_IO:
                receiver = node.func.value if isinstance(node.func, ast.Attribute) else None
                # An explicit windows_path conversion owns the filesystem boundary.
                if not (isinstance(receiver, ast.Call) and isinstance(receiver.func, ast.Name)
                        and receiver.func.id in {"path_for_io", "path_read_text", "path_write_bytes_atomic"}):
                    findings.append((node.lineno, f"{self.functions[-1]} uses raw {bare}()"))
            self.generic_visit(node)

    visitor = Visitor()
    visitor.visit(tree)
    for missing in sorted(wanted - visitor.found):
        findings.append((0, f"registered project IO binding is missing: {missing}"))
    return findings


def has_call(source: str, caller: str, callee: str) -> bool:
    tree = ast.parse(source)
    caller_node = next((node for node in tree.body
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and node.name == caller), None)
    return caller_node is not None and any(
        isinstance(node, ast.Call)
        and ((isinstance(node.func, ast.Name) and node.func.id == callee)
             or (isinstance(node.func, ast.Attribute) and node.func.attr == callee))
        for node in ast.walk(caller_node)
    )


def scan(repo: Path = REPO) -> list[tuple[str, int, str]]:
    findings: list[tuple[str, int, str]] = []
    for relative, functions in PROJECT_IO_BINDINGS.items():
        source = (repo / relative).read_text(encoding="utf-8")
        findings.extend((relative, line, message) for line, message in scan_source(source, functions))
    for relative, function in REQUIRED_BINDINGS:
        source = (repo / relative).read_text(encoding="utf-8")
        tree = ast.parse(source)
        if not any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == function
                   for node in tree.body):
            findings.append((relative, 0, f"required producer binding is missing: {function}"))
    for relative, caller, callee in REQUIRED_CALLS:
        source = (repo / relative).read_text(encoding="utf-8")
        if not has_call(source, caller, callee):
            tree = ast.parse(source)
            caller_node = next((node for node in tree.body
                                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                                and node.name == caller), None)
            findings.append((relative, getattr(caller_node, "lineno", 0),
                             f"required producer call is missing: {caller} -> {callee}"))
    return findings


def main() -> int:
    findings = scan()
    for path, line, message in findings:
        print(f"{path}:{line}: MW003 {message}")
    if not findings:
        print("MW003 project IO bindings are clean")
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
