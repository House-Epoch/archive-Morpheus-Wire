#!/usr/bin/env python3
"""MW002: no blocking call on the event loop of the web gateway (AGENTS.md rule 7).

The web pod is one uvicorn process on one event loop. A synchronous Story
Atom graph open, file read, directory walk, subprocess or sleep inside an
``async def`` stalls every request on the replica for as long as it runs;
that is what made sign-in "fail to fetch" on 2026-09-02 and 2026-09-04
(docs/03-runbooks/Deploy.md, docs/05-reports/2026-09-04 Production Audit.md).

This lint walks every ``async def`` under the gateway-facing packages and
reports calls to known blocking helpers that are not the argument of
``asyncio.to_thread`` / ``run_in_executor`` and not inside a nested ``def``
(a sync inner function handed to a thread). Existing violations live in
``scripts/loop_lint_allowlist.txt`` as ``path::function::callee`` keys so
the rule fails only on NEW ones; burn the list down, never grow it.

Usage::

    python scripts/loop_lint.py                 # exit 1 on a violation not in the allowlist
    python scripts/loop_lint.py --write-allowlist   # regenerate the allowlist from the tree
"""
from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ALLOWLIST = REPO / "scripts" / "loop_lint_allowlist.txt"
SCOPE = ("web", "persistence", "media", "core")
RULE = "MW002"

# Callee names (attribute or plain) that block: Story Atom opens, file and
# directory I/O, process spawning, sleeping, hashing whole files, the advisory
# lock. json.loads is deliberately absent: it is everywhere on small strings
# and the large-body decodes are covered by the response.json() entry.
BLOCKING_NAMES = frozenset({
    "open_story_atom_graph",
    "story_atom_graph_read_scope",
    "build_project_summary_scoped",
    "build_project_summary_from_dir",
    "build_workspace_snapshot",
    "derive_storyatom_status",
    "reconcile_storyatom_production",
    "load_production_state",
    "save_production_state",
    "read_json_if_exists",
    "load_json",
    "read_text",
    "read_bytes",
    "write_text",
    "write_bytes",
    "rglob",
    "iterdir",
    "walk",
    "scandir",
    "rmtree",
    "copytree",
    "copy2",
    "copyfile",
    "Popen",
    "run",
    "check_output",
    "check_call",
    "sleep",
    "advisory_path_lock",
    "disk_usage",
})
# Module-qualified spellings that the bare name would over-match on.
BLOCKING_QUALIFIED = frozenset({
    "time.sleep",
    "subprocess.run",
    "subprocess.Popen",
    "subprocess.check_output",
    "subprocess.check_call",
    "os.walk",
    "os.scandir",
    "shutil.rmtree",
    "shutil.copytree",
    "shutil.copy2",
    "shutil.copyfile",
    "shutil.disk_usage",
    "json.load",
})
# Bare names that only count when qualified (too generic otherwise).
QUALIFIED_ONLY = frozenset({"run", "sleep", "walk", "scandir", "load", "check_output", "check_call"})
THREAD_HANDOFFS = frozenset({"to_thread", "run_in_executor"})


def _callee(node: ast.Call) -> tuple[str, str]:
    """(bare name, dotted name) of a call target."""
    func = node.func
    if isinstance(func, ast.Name):
        return func.id, func.id
    if isinstance(func, ast.Attribute):
        parts = [func.attr]
        cur = func.value
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
        return func.attr, ".".join(reversed(parts))
    return "", ""


def _is_blocking(node: ast.Call) -> str | None:
    bare, dotted = _callee(node)
    if not bare:
        return None
    if dotted in BLOCKING_QUALIFIED:
        return dotted
    if bare in QUALIFIED_ONLY:
        return None
    if bare in BLOCKING_NAMES:
        return dotted
    if bare == "json" or dotted.endswith(".json"):
        # response.json() on a large body decodes on the loop.
        return dotted
    return None


class _AsyncWalker(ast.NodeVisitor):
    def __init__(self, rel_path: str) -> None:
        self.rel_path = rel_path
        self.violations: list[tuple[str, int, str]] = []
        self._async_stack: list[str] = []
        self._thread_depth = 0

    # An `async def` opens a checked region; a nested plain `def` closes it
    # (its body runs wherever it is called, usually in a thread).
    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._async_stack.append(node.name)
        self.generic_visit(node)
        self._async_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        saved = self._async_stack
        self._async_stack = []
        self.generic_visit(node)
        self._async_stack = saved

    def visit_Lambda(self, node: ast.Lambda) -> None:
        saved = self._async_stack
        self._async_stack = []
        self.generic_visit(node)
        self._async_stack = saved

    def visit_Call(self, node: ast.Call) -> None:
        bare, _dotted = _callee(node)
        if bare in THREAD_HANDOFFS:
            # Arguments of to_thread / run_in_executor run on a thread.
            self._thread_depth += 1
            self.generic_visit(node)
            self._thread_depth -= 1
            return
        if self._async_stack and self._thread_depth == 0:
            blocking = _is_blocking(node)
            if blocking:
                key = f"{self.rel_path}::{self._async_stack[-1]}::{blocking}"
                self.violations.append((key, node.lineno, blocking))
        self.generic_visit(node)


def scan(repo: Path = REPO) -> list[tuple[str, int, str]]:
    found: list[tuple[str, int, str]] = []
    for package in SCOPE:
        for path in sorted((repo / package).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except (SyntaxError, UnicodeDecodeError):
                continue
            rel = path.relative_to(repo).as_posix()
            walker = _AsyncWalker(rel)
            walker.visit(tree)
            found.extend(walker.violations)
    return found


def load_allowlist(path: Path = ALLOWLIST) -> set[str]:
    if not path.exists():
        return set()
    return {
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write-allowlist", action="store_true", help="regenerate scripts/loop_lint_allowlist.txt")
    args = parser.parse_args(argv)
    found = scan()
    keys = sorted({key for key, _line, _callee in found})
    if args.write_allowlist:
        header = [
            "# MW002 allowlist: blocking calls that still run on an event loop.",
            "# Format: path::async_function::callee. Regenerate with",
            "#   python scripts/loop_lint.py --write-allowlist",
            "# Burn it down, never grow it: a new key here is a new stall.",
        ]
        ALLOWLIST.write_text("\n".join(header + keys) + "\n", encoding="utf-8")
        print(f"wrote {len(keys)} allowlist entries to {ALLOWLIST}")
        return 0
    allowed = load_allowlist()
    new = [(key, line, callee) for key, line, callee in found if key not in allowed]
    for key, line, callee in sorted(new):
        path, func, _ = key.split("::", 2)
        print(f"{path}:{line}: {RULE} blocking call {callee} on the event loop in async def {func}")
    stale = sorted(allowed - set(keys))
    if stale:
        print(f"{RULE}: {len(stale)} allowlist entries no longer match; regenerate with --write-allowlist")
    if new:
        print(f"{RULE}: {len(new)} new blocking call(s) on the loop; move them into asyncio.to_thread or a sync helper handed to it")
        return 1
    print(f"{RULE}: clean ({len(keys)} known entries still allowlisted)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
