"""Every shipped module stays parseable on the oldest runtime we deploy to.

Python only began allowing a backslash inside an f-string expression in 3.12
(PEP 701). Morpheus Wire runs the vendored package on 3.11, where such a
module raises `SyntaxError` at import and takes the whole outline job down.
The interpreter running these tests is usually newer, so it accepts the
offending source happily; this walks the AST instead of trusting the parse.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "storyatom"


def backslash_fstring_expressions(path: Path) -> list[tuple[int, str]]:
    source = path.read_text(encoding="utf-8", errors="ignore")
    faults: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.JoinedStr):
            continue
        for value in node.values:
            if not isinstance(value, ast.FormattedValue):
                continue
            segment = ast.get_source_segment(source, value.value) or ""
            if "\\" in segment:
                faults.append((value.lineno, segment.strip()))
    return faults


class EveryModuleImportsOnPython311(unittest.TestCase):
    def test_no_backslash_inside_fstring_expression(self) -> None:
        for path in sorted(PACKAGE.rglob("*.py")):
            with self.subTest(module=str(path.relative_to(ROOT))):
                faults = backslash_fstring_expressions(path)
                self.assertEqual(
                    faults,
                    [],
                    "escape the value before the f-string; 3.11 rejects a "
                    "backslash inside the expression part",
                )


if __name__ == "__main__":
    unittest.main()
