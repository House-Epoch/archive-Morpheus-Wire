"""Tests for ``tools/morpheus_lint.py``.

Drives the linter across ``tests/fixtures/bare_except_fixture.py`` and
asserts every annotated FAIL case fires, every PASS / suppressed case stays
silent. Also exercises the flake8 plugin class and the CLI ``main()`` entry
point.

# @AI_STATUS:TESTED
# @AI_DEPENDS: tools/morpheus_lint.py, tests/fixtures/bare_except_fixture.py
"""

from __future__ import annotations

import ast
import importlib.util
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
LINTER_PATH = REPO_ROOT / "tools" / "morpheus_lint.py"
FIXTURE_PATH = REPO_ROOT / "tests" / "fixtures" / "bare_except_fixture.py"


def _load_linter():
    """Import tools/morpheus_lint.py by path (tools/ has no __init__.py)."""

    spec = importlib.util.spec_from_file_location(
        "morpheus_lint_under_test", LINTER_PATH
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _load_fixture_expectations() -> list[int]:
    spec = importlib.util.spec_from_file_location(
        "bare_except_fixture", FIXTURE_PATH
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return list(module.EXPECTED_FAIL_LINES)


def test_lint_path_reports_every_fail_case() -> None:
    linter = _load_linter()
    violations = linter.lint_path(FIXTURE_PATH)
    got_lines = sorted(v[0] for v in violations)
    expected = sorted(_load_fixture_expectations())
    assert got_lines == expected, (
        f"linter fired on {got_lines}, expected {expected}. "
        "If you edited the fixture, update EXPECTED_FAIL_LINES in it."
    )


def test_all_violations_have_rule_code() -> None:
    linter = _load_linter()
    violations = linter.lint_path(FIXTURE_PATH)
    for _, _, msg in violations:
        assert msg.startswith("MW001 "), f"unexpected message: {msg!r}"


def test_flake8_plugin_emits_same_findings() -> None:
    """The flake8 plugin class and the CLI must agree line-for-line."""

    linter = _load_linter()
    source = FIXTURE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(FIXTURE_PATH))
    checker = linter.BareExceptChecker(tree=tree, filename=str(FIXTURE_PATH))
    plugin_lines = sorted(row[0] for row in checker.run())
    cli_lines = sorted(v[0] for v in linter.lint_path(FIXTURE_PATH))
    assert plugin_lines == cli_lines


def test_main_cli_exits_nonzero_on_violation(capsys) -> None:
    linter = _load_linter()
    rc = linter.main([str(FIXTURE_PATH)])
    assert rc == 1
    out = capsys.readouterr().out
    assert "MW001" in out
    # Every FAIL line must appear in the CLI output.
    for lineno in _load_fixture_expectations():
        assert f":{lineno}:" in out, f"missing violation on line {lineno}: {out}"


def test_main_cli_exits_zero_on_clean_file(tmp_path) -> None:
    linter = _load_linter()
    clean = tmp_path / "clean.py"
    clean.write_text(
        "def f():\n"
        "    try:\n"
        "        int('1')\n"
        "    except ValueError:\n"
        "        return None\n",
        encoding="utf-8",
    )
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = linter.main([str(clean)])
    assert rc == 0
    assert buf.getvalue() == ""


def test_main_cli_reports_usage_when_no_args(capsys) -> None:
    linter = _load_linter()
    rc = linter.main([])
    assert rc == 2
    err = capsys.readouterr().err
    assert "usage" in err.lower()


def test_suppression_requires_both_noqa_and_tag(tmp_path) -> None:
    """A lone `# noqa` without the specific tag must NOT suppress the rule."""

    linter = _load_linter()
    bad = tmp_path / "bad.py"
    bad.write_text(
        "def f():\n"
        "    try:\n"
        "        int('x')\n"
        "    except Exception:  # noqa\n"
        "        pass\n",
        encoding="utf-8",
    )
    assert linter.lint_path(bad), "generic `# noqa` must not suppress MW001"

    good = tmp_path / "good.py"
    good.write_text(
        "def f():\n"
        "    try:\n"
        "        int('x')\n"
        "    except Exception:  # noqa: bare-except-ok\n"
        "        pass\n",
        encoding="utf-8",
    )
    assert linter.lint_path(good) == []


def test_syntax_error_surfaces_as_mw000(tmp_path) -> None:
    linter = _load_linter()
    broken = tmp_path / "broken.py"
    broken.write_text("def f(:\n", encoding="utf-8")
    results = linter.lint_path(broken)
    assert results and results[0][2].startswith("MW000")


if __name__ == "__main__":  # pragma: no cover - manual debug helper
    sys.exit(0 if _load_linter().main([str(FIXTURE_PATH)]) == 1 else 1)
