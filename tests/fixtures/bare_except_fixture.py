"""Fixture for ``tools/morpheus_lint.py`` — not executed at runtime.

Each handler below is annotated with the expected verdict (``FAIL`` / ``PASS``).
The companion test ``tests/test_morpheus_lint.py`` parses this file with the
linter and asserts the violating line numbers match ``EXPECTED_FAIL_LINES``.

# @AI_STATUS:TESTED
# @AI_REASONING: Cases are grouped to exercise every branch of
# ``_handler_catches_broad``, ``_handler_body_is_handled`` and
# ``_handler_is_suppressed``. Keep the ``EXPECTED_FAIL_LINES`` list in sync
# whenever handlers are added/removed above.
"""

from __future__ import annotations

import logging


logger = logging.getLogger(__name__)


def log_exception(exc):  # stand-in for project's runtime_logging.log_exception
    logger.error("stub: %s", exc)


# ---------------------------------------------------------------------------
# FAIL cases — silent swallow of broad exceptions (no logging, no raise,
# no suppression). Line numbers captured in EXPECTED_FAIL_LINES below.
# ---------------------------------------------------------------------------


def fail_pass():
    try:
        int("x")
    except Exception:  # FAIL line  (recorded below)
        pass


def fail_return_none():
    try:
        int("x")
    except Exception:  # FAIL line
        return None


def fail_bare_except():
    try:
        int("x")
    except:  # FAIL line — bare `except:` is broad too
        return 0


def fail_tuple_with_exception():
    try:
        int("x")
    except (ValueError, Exception):  # FAIL line — tuple contains Exception
        return 0


def fail_base_exception():
    try:
        int("x")
    except BaseException:  # FAIL line
        return 0


def fail_nested_inside_try():
    try:
        try:
            int("x")
        except Exception:  # FAIL line — nested handler, still silent
            pass
    except ValueError:
        pass  # narrow handler → not a violation


# ---------------------------------------------------------------------------
# PASS cases — these must NOT trigger the rule.
# ---------------------------------------------------------------------------


def pass_log_exception_helper():
    try:
        int("x")
    except Exception as exc:
        log_exception(exc)  # project-style helper


def pass_logger_exception():
    try:
        int("x")
    except Exception:
        logger.exception("boom")  # stdlib logger method


def pass_logger_error():
    try:
        int("x")
    except Exception as exc:
        logger.error("boom: %s", exc)


def pass_logging_warning():
    try:
        int("x")
    except Exception:
        logging.warning("boom")


def pass_reraise():
    try:
        int("x")
    except Exception:
        raise  # re-raise is acceptable (escalates, doesn't swallow)


def pass_raise_new():
    try:
        int("x")
    except Exception as exc:
        raise RuntimeError("wrapped") from exc


def pass_narrow_handler():
    try:
        int("x")
    except ValueError:
        pass  # narrow exception — rule does not apply


def pass_narrow_tuple():
    try:
        int("x")
    except (ValueError, KeyError):
        return 0  # no broad member — rule does not apply


# ---------------------------------------------------------------------------
# SUPPRESSION cases — broad handlers that explicitly opt out via
# `# noqa: bare-except-ok`. Must NOT trigger the rule.
# ---------------------------------------------------------------------------


def suppressed_on_except_line():
    try:
        int("x")
    except Exception:  # noqa: bare-except-ok — defensive shutdown path
        pass


def suppressed_on_body_line():
    try:
        int("x")
    except Exception:
        pass  # noqa: bare-except-ok — intentional fire-and-forget


# ---------------------------------------------------------------------------
# Expected violation line numbers. Update whenever cases above change.
# ---------------------------------------------------------------------------

EXPECTED_FAIL_LINES = [
    35,  # fail_pass               → `except Exception:` before pass
    42,  # fail_return_none
    49,  # fail_bare_except
    56,  # fail_tuple_with_exception
    63,  # fail_base_exception
    71,  # fail_nested_inside_try (inner handler)
]
