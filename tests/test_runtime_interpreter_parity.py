"""One interpreter everywhere (docs/01-architecture/Reliability Contract.md rule 7).

Live 2026-08-23 lost two ``atom_outline`` jobs to ``SyntaxError: f-string
expression part cannot include a backslash``: the vendored Story Atom code was
written and tested on CPython 3.12 while the Railway image ran 3.11. The
worker, the sidecar and the Story Atom subprocess all run on the image's
interpreter, so the image must pin the same minor version the suite runs on.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
RUNTIME_PYTHON = (3, 12)


def test_dockerfile_runtime_pins_the_supported_interpreter() -> None:
    dockerfile = (REPO / "Dockerfile").read_text(encoding="utf-8")
    match = re.search(r"^FROM python:(\d+)\.(\d+)-slim AS runtime$", dockerfile, re.MULTILINE)
    assert match, "Dockerfile runtime stage must build FROM python:<major>.<minor>-slim"
    assert (int(match.group(1)), int(match.group(2))) == RUNTIME_PYTHON


@pytest.mark.skipif(
    sys.version_info[:2] != RUNTIME_PYTHON,
    reason="parse check is meaningful only on the runtime interpreter",
)
def test_vendored_story_atom_parses_on_the_runtime_interpreter() -> None:
    vendor = REPO / "vendors" / "story_atom" / "storyatom"
    if not vendor.is_dir():
        pytest.skip("vendors/story_atom submodule is not initialized")
    failures: list[str] = []
    for path in sorted(vendor.rglob("*.py")):
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:  # pragma: no cover - the assertion reports it
            failures.append(f"{path.relative_to(REPO)}:{exc.lineno}: {exc.msg}")
    assert not failures, "\n".join(failures)
