import os
import sys
import time
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


# ── Observability: mechanical all-contact reports as part of the test harness ──
# Every session captures continuity contact-point records + prompt traces; on
# finish, a mechanical debrief PDF is written to the operator's Downloads IFF
# something was captured (trivial unit runs produce nothing). Opt out with
# MORPHEUSWIRE_OBSERVABILITY_REPORTS=0. Fail-safe: never breaks the suite.
def _observability_enabled() -> bool:
    return os.getenv("MORPHEUSWIRE_OBSERVABILITY_REPORTS", "1").strip().lower() not in ("0", "false", "no", "")


def pytest_configure(config):
    if not _observability_enabled():
        return
    run_dir = Path(os.getenv("MORPHEUSWIRE_OBS_RUN_DIR") or (Path("/tmp") / f"mw_obs_{int(time.time())}"))
    try:
        run_dir.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001
        return
    # Only set if the operator hasn't pinned their own capture dirs.
    os.environ.setdefault("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(run_dir))
    os.environ.setdefault("MORPHEUSWIRE_PROMPT_TRACE_DIR", str(run_dir))
    config._mw_obs_run_dir = str(run_dir)


_MW_TEST_OUTCOMES: list = []


def pytest_runtest_logreport(report):
    # Collect every test's outcome (the call phase, or a failing setup/teardown)
    # so the debrief PDF can report ALL tests in the session.
    if not _observability_enabled():
        return
    if report.when == "call" or (report.when in ("setup", "teardown") and report.outcome != "passed"):
        _MW_TEST_OUTCOMES.append({
            "nodeid": report.nodeid,
            "outcome": report.outcome,
            "duration": float(getattr(report, "duration", 0.0) or 0.0),
            "detail": (str(report.longrepr)[:2000]
                       if report.outcome != "passed" and getattr(report, "longrepr", None) else ""),
        })


def pytest_sessionfinish(session, exitstatus):
    if not _observability_enabled():
        return
    run_dir = getattr(session.config, "_mw_obs_run_dir", None)
    run_dir = Path(run_dir) if run_dir else None
    contacts = (run_dir / "continuity_contacts.jsonl") if run_dir else None
    prompts = (run_dir / "prompts.jsonl") if run_dir else None
    try:
        from scripts.mechanical_directional_report import build_report, DEFAULT_REPORTS_DIR

        # ALWAYS emit a PDF report of all tests this session (+ any captured
        # pipeline contacts/prompts). Reports land in Downloads.
        out = DEFAULT_REPORTS_DIR / f"morpheuswire_test_debrief_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.pdf"
        build_report(
            out,
            tests=list(_MW_TEST_OUTCOMES),
            trace=prompts if (prompts and prompts.exists()) else None,
            continuity=contacts if (contacts and contacts.exists()) else None,
        )
        print(f"\n[observability] test debrief ({len(_MW_TEST_OUTCOMES)} tests) -> {out}")
    except Exception as exc:  # noqa: BLE001 - observability must never break the suite
        print(f"\n[observability] debrief skipped: {exc}")
