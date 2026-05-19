"""morpheus_lint — AST-based exception-handling auditor for Morpheus Wire IO.

Enforces Pillar 2.1 of
``docs/operational_symmetry_and_observability_plan.md``:

    Block any bare ``except Exception`` / ``except BaseException`` block that
    lacks a logging call (or re-raise). Intentional swallowing requires an
    explicit ``# noqa: bare-except-ok`` suppression comment so the decision is
    made consciously, not accidentally.

This module exposes two entry points:

* ``BareExceptChecker`` — flake8 plugin (``tree``, ``filename`` constructor;
  ``run()`` generator yielding ``(line, col, msg, type)`` tuples). Register via
  flake8 plugin config — see ``.flake8`` at the repo root.
* ``main()`` — a standalone CLI so the same rule runs in pre-commit hooks
  without requiring flake8 to be installed. Usage::

      python scripts/morpheus_lint.py path/to/file.py [more.py ...]

  Exit code ``0`` = clean. Exit code ``1`` = one or more violations printed to
  stdout in ``path:line:col: MW001 <message>`` form.

# @AI_STATUS:TESTED
# @AI_REASONING: AST-based detection is robust against whitespace / line-break
# variants that defeat the original `git grep "except Exception"` workflow.
# We intentionally treat re-raises (``raise`` / ``raise exc``) as "handled" —
# re-raising surfaces the failure upstream, which is the opposite of the
# silent-swallow pattern this rule targets.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Generator, Iterable, List, Tuple

__version__ = "1.0.0"

#: Comment token that opts a handler out of this rule. Paired with ``noqa`` so
#: it is recognised by human code reviewers scanning for suppression markers.
SUPPRESSION_TAG = "bare-except-ok"

#: Exception names considered "too broad" — catching these without logging is
#: the silent-swallow antipattern. Narrow exceptions (ValueError, KeyError,
#: httpx.HTTPError, pydantic.ValidationError, …) are intentionally ignored.
BROAD_EXCEPTION_NAMES = frozenset({"Exception", "BaseException"})

#: Callable names (or attribute-access tails) accepted as "this handler logged
#: the failure". Matched case-insensitively against either ``func.id`` (bare
#: call) or ``func.attr`` (method / module call).
LOGGING_CALLABLE_NAMES = frozenset(
    {
        "exception",
        "error",
        "warning",
        "warn",
        "critical",
        "fatal",
        "info",
        "debug",
        "log",
        "log_event",
        "log_exception",
        "capture_exception",
        "capture_message",
        "report_error",
    }
)

#: Substring hints that identify logging callables even when the leaf name
#: doesn't exactly match above (e.g. ``log_exception_safely``,
#: ``structured_logger_error``). Matched case-insensitively.
LOGGING_NAME_HINTS: Tuple[str, ...] = (
    "log_",
    "_log",
    "logger",
    "logging",
    "sentry",
    "telemetry",
)

#: Rule identifier surfaced to flake8 and pre-commit. The ``MW`` prefix keeps
#: it out of the reserved flake8 / pycodestyle / pyflakes namespaces.
RULE_CODE = "MW001"
RULE_MESSAGE = (
    f"{RULE_CODE} bare `except Exception` / `except BaseException` without a "
    f"logging call or re-raise — add a log_* / logger.* call, `raise`, or "
    f"suppress with `# noqa: {SUPPRESSION_TAG}`"
)


# ---------------------------------------------------------------------------
# AST inspection helpers
# ---------------------------------------------------------------------------


def _is_broad_exception_node(node: ast.expr) -> bool:
    """Return True if ``node`` references ``Exception`` or ``BaseException``.

    Handles both bare names (``Exception``) and attribute access
    (``builtins.Exception``).
    """

    if isinstance(node, ast.Name):
        return node.id in BROAD_EXCEPTION_NAMES
    if isinstance(node, ast.Attribute):
        return node.attr in BROAD_EXCEPTION_NAMES
    return False


def _handler_catches_broad(handler: ast.ExceptHandler) -> bool:
    """Return True if the ``except`` clause catches Exception / BaseException.

    Cases covered:
        * ``except:`` (bare) — treated as broad.
        * ``except Exception:`` / ``except BaseException:`` — broad.
        * ``except (ValueError, Exception):`` — broad (tuple containing a
          broad member).
        * ``except builtins.Exception:`` — broad (attribute form).

    Narrow handlers (e.g. ``except ValueError:``) return False and are ignored
    by the rule.
    """

    exc = handler.type
    if exc is None:
        # Bare `except:` is strictly worse than `except Exception:` — it also
        # swallows KeyboardInterrupt / SystemExit. Treat as broad.
        return True
    if _is_broad_exception_node(exc):
        return True
    if isinstance(exc, ast.Tuple):
        return any(_is_broad_exception_node(elt) for elt in exc.elts)
    return False


def _call_looks_like_logging(call: ast.Call) -> bool:
    """Return True if the call expression looks like a logging/alert call.

    Matches by leaf callable name only — we deliberately do not try to
    resolve aliases. False positives (calling an unrelated ``.info(...)``
    method) are preferable to false negatives that would let silent
    swallows through.
    """

    func = call.func
    if isinstance(func, ast.Name):
        name = func.id
    elif isinstance(func, ast.Attribute):
        name = func.attr
    else:
        return False

    lowered = name.lower()
    if lowered in LOGGING_CALLABLE_NAMES:
        return True
    return any(hint in lowered for hint in LOGGING_NAME_HINTS)


def _handler_body_is_handled(handler: ast.ExceptHandler) -> bool:
    """Return True if the handler body logs, re-raises, or otherwise escalates.

    Walks every statement in ``handler.body`` (recursively — nested calls,
    nested try/except inside the handler, etc.). A handler is considered
    "handled" if ANY of the following is true anywhere in its body:

        * A ``Call`` whose leaf name looks like a logging callable.
        * A ``Raise`` node (re-raise or explicit raise of a new exception).

    This is intentionally permissive: the goal of the rule is to catch
    complete silence (``pass`` / ``return None`` / ``continue``), not to
    mandate a specific logging API.
    """

    for stmt in handler.body:
        for node in ast.walk(stmt):
            if isinstance(node, ast.Raise):
                return True
            if isinstance(node, ast.Call) and _call_looks_like_logging(node):
                return True
    return False


def _handler_is_suppressed(
    handler: ast.ExceptHandler, source_lines: List[str]
) -> bool:
    """Return True if any line inside the handler carries the suppression tag.

    We accept the suppression on the ``except`` line itself or on any line
    of the body — both forms are idiomatic::

        except Exception:  # noqa: bare-except-ok
            pass

        except Exception:
            pass  # noqa: bare-except-ok
    """

    start = handler.lineno
    end = getattr(handler, "end_lineno", None) or start
    # Guard against corrupt AST metadata where end < start.
    if end < start:
        end = start
    for lineno in range(start, end + 1):
        idx = lineno - 1
        if 0 <= idx < len(source_lines):
            line = source_lines[idx]
            if "noqa" in line and SUPPRESSION_TAG in line:
                return True
    return False


# ---------------------------------------------------------------------------
# Shared violation collection
# ---------------------------------------------------------------------------


def _iter_violations(
    tree: ast.AST, source_lines: List[str]
) -> Generator[Tuple[int, int, str], None, None]:
    """Yield ``(lineno, col, message)`` for every violating handler in ``tree``."""

    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if not _handler_catches_broad(node):
            continue
        if _handler_body_is_handled(node):
            continue
        if _handler_is_suppressed(node, source_lines):
            continue
        yield (node.lineno, node.col_offset, RULE_MESSAGE)


# ---------------------------------------------------------------------------
# flake8 plugin entry point
# ---------------------------------------------------------------------------


class BareExceptChecker:
    """flake8 plugin exposing the ``MW001`` rule.

    Register in ``.flake8`` / ``pyproject.toml``:

        [flake8]
        extend-select = MW001

        [flake8.plugins]  # via entry_points when packaged
        morpheus-except-check = scripts.morpheus_lint:BareExceptChecker
    """

    name = "morpheus-except-check"
    version = __version__

    def __init__(self, tree: ast.AST, filename: str = "(none)") -> None:
        self.tree = tree
        self.filename = filename
        # flake8 hands us the parsed tree but not the raw source; we need the
        # source to detect `# noqa: bare-except-ok` suppressions. Read it
        # ourselves and fall back to an empty list for synthetic/stdin input.
        self._source_lines: List[str]
        try:
            self._source_lines = Path(filename).read_text(
                encoding="utf-8"
            ).splitlines()
        except (OSError, UnicodeDecodeError, ValueError):
            self._source_lines = []

    def run(self) -> Generator[Tuple[int, int, str, type], None, None]:
        for lineno, col, msg in _iter_violations(self.tree, self._source_lines):
            yield (lineno, col, msg, type(self))


# ---------------------------------------------------------------------------
# Standalone CLI (used by pre-commit so flake8 is not a hard dependency)
# ---------------------------------------------------------------------------


def lint_path(path: Path) -> List[Tuple[int, int, str]]:
    """Lint a single file. Returns an empty list if the file is clean."""

    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        # Surface the read error as a pseudo-violation so CI doesn't silently
        # skip unreadable files.
        return [(0, 0, f"MW000 cannot read {path}: {exc}")]

    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        return [
            (
                exc.lineno or 0,
                exc.offset or 0,
                f"MW000 syntax error in {path}: {exc.msg}",
            )
        ]

    return list(_iter_violations(tree, source.splitlines()))


def main(argv: Iterable[str] | None = None) -> int:
    """CLI entry point. Returns 0 if clean, 1 if any violation was printed."""

    args = list(argv) if argv is not None else sys.argv[1:]
    if not args:
        print(
            "usage: python scripts/morpheus_lint.py <file.py> [file.py ...]",
            file=sys.stderr,
        )
        return 2

    exit_code = 0
    for raw in args:
        path = Path(raw)
        if not path.is_file() or path.suffix != ".py":
            continue
        for lineno, col, msg in lint_path(path):
            print(f"{path}:{lineno}:{col}: {msg}")
            exit_code = 1
    return exit_code


if __name__ == "__main__":  # pragma: no cover - CLI shim
    raise SystemExit(main())
