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


def pytest_sessionfinish(session, exitstatus):
    if not _observability_enabled():
        return
    run_dir = getattr(session.config, "_mw_obs_run_dir", None)
    if not run_dir:
        return
    run_dir = Path(run_dir)
    contacts = run_dir / "continuity_contacts.jsonl"
    prompts = run_dir / "prompts.jsonl"
    if not (contacts.exists() or prompts.exists()):
        return  # nothing exercised the pipeline this session → no report
    try:
        from scripts.mechanical_directional_report import build_report, DEFAULT_REPORTS_DIR

        out = DEFAULT_REPORTS_DIR / f"morpheuswire_observability_debrief_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.pdf"
        build_report(
            out,
            trace=prompts if prompts.exists() else None,
            continuity=contacts if contacts.exists() else None,
        )
        print(f"\n[observability] mechanical debrief -> {out}")
    except Exception as exc:  # noqa: BLE001 - observability must never break the suite
        print(f"\n[observability] debrief skipped: {exc}")
