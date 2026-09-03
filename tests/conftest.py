import os
import socket
import sys
import time
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Unit tests must not touch real cloud services unless explicitly opted in.
# Set MORPHEUSWIRE_ALLOW_NETWORK_TESTS=1 for live integration/smoke suites.
_ALLOW_NETWORK = (os.getenv("MORPHEUSWIRE_ALLOW_NETWORK_TESTS") or "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# Prevent later imports from rehydrating real credentials from the repository's
# dotenv files. Socket monkeypatching alone does not cover every async resolver
# path used by httpx. Live suites must opt in before pytest starts.
if not _ALLOW_NETWORK:
    for _credential_key in (
        "SUPABASE_URL",
        "SUPABASE_SERVICE_ROLE_KEY",
        "SUPABASE_ANON_KEY",
        "DATABASE_URL",
        "REPLICATE_API_TOKEN",
        "XAI_API_KEY",
        "STRIPE_SECRET_KEY",
        "STRIPE_PUBLISHABLE_KEY",
        "STRIPE_TEST_SANDBOX_SECRET",
        "STRIPE_TEST_SANDBOX_PUBLISHABLE",
        "STRIPE_SECRET",
        "STRIPE_PUBLISHABLE",
        "STRIPE_WEBHOOK_SECRET",
    ):
        os.environ.pop(_credential_key, None)
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"
else:
    # MORPHEUSWIRE_ALLOW_NETWORK_TESTS=1 hands the suite whatever credentials
    # are in the environment -- and in a deploy shell or CI runner those are
    # the PRODUCTION service-role keys, which bypass RLS entirely. Several
    # tests upsert fixture rows keyed on stable ids (`project`, `blue_door_001`)
    # with on_conflict=id, so an opted-in run silently writes fixture data into
    # the live database and storage, and would overwrite a real project whose
    # id ever collided.
    #
    # Opting in to network access must not also mean opting in to production.
    # Require a second, deliberate acknowledgement naming the target, so
    # reaching live data is always an explicit act rather than a side effect of
    # enabling integration tests.
    #
    # Resolve dotenv HERE, before validating, and claim the loaded flag. Both
    # halves matter:
    #
    #   * web/gateway_app.py:30-33 (and sidecar_app.py, pipeline/ensemble/cli.py)
    #     run `load_dotenv(".env")` then `load_dotenv(".env.local", override=True)`
    #     guarded only on MORPHEUSWIRE_DOTENV_LOADED. The offline branch above
    #     claims that flag; this branch did not. So importing any of those
    #     modules mid-run could rewrite SUPABASE_URL *after* the check and land
    #     the suite on an unacknowledged target -- exactly the writes this guard
    #     exists to stop.
    #   * With SUPABASE_URL absent from the shell, the old condition's leading
    #     `_SUPABASE_TARGET and ...` short-circuited to False and allowed the
    #     run, so dotenv could then supply a production URL unchallenged.
    #
    # Validating the post-dotenv environment and then claiming the flag makes
    # the checked value the final one for the whole session.
    from dotenv import load_dotenv as _load_dotenv

    _REPO_ROOT_FOR_ENV = Path(__file__).resolve().parents[1]
    if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
        _load_dotenv(_REPO_ROOT_FOR_ENV / ".env")
        _load_dotenv(_REPO_ROOT_FOR_ENV / ".env.local", override=True)
        os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"

    _SUPABASE_TARGET = (os.getenv("SUPABASE_URL") or "").strip()
    _TEST_TARGET_OK = (os.getenv("MORPHEUSWIRE_TEST_SUPABASE_URL") or "").strip()
    # Both empty is genuinely safe now: the flag is claimed, so no later import
    # can introduce a target, and with no SUPABASE_URL there is nothing to write
    # to. Anything else -- a target with no acknowledgement, an acknowledgement
    # with no target, or a mismatch -- refuses.
    if (_SUPABASE_TARGET or _TEST_TARGET_OK) and _SUPABASE_TARGET != _TEST_TARGET_OK:
        raise pytest.UsageError(
            "Refusing to run the suite against "
            f"{_SUPABASE_TARGET!r} with MORPHEUSWIRE_ALLOW_NETWORK_TESTS enabled.\n"
            "\n"
            "Tests upsert fixture rows (on_conflict=id) and write storage "
            "objects. With a service-role key these bypass RLS and land in "
            "whatever project SUPABASE_URL names -- production included.\n"
            "\n"
            "To run live tests, point SUPABASE_URL at a throwaway project and "
            "echo it back to confirm the target is not production:\n"
            "    export MORPHEUSWIRE_TEST_SUPABASE_URL=\"$SUPABASE_URL\"\n"
            "\n"
            "To run the offline suite instead, unset "
            "MORPHEUSWIRE_ALLOW_NETWORK_TESTS (credentials are then stripped "
            "automatically)."
        )


@pytest.fixture(autouse=True)
def _reset_global_queue_snapshot_cache():
    """Drop the process-wide queue snapshot between tests.

    web.sidecar_worker_payloads caches the unscoped running/queued reads and
    worker capacity for a few seconds so N websocket clients cannot multiply
    identical global queries. That cache is deliberately process-wide, so each
    test must start from a cold one or it inherits the previous test's fake
    persistence rows.
    """
    from web import sidecar_worker_payloads
    from web.routes import gateway_bridge_covers, gateway_bridge_media, project_ws

    def _reset() -> None:
        sidecar_worker_payloads.reset_queue_snapshot_cache()
        project_ws.reset_project_feeds()
        gateway_bridge_media.reset_asset_index_cache()
        gateway_bridge_covers.reset_cover_row_stamp_memo()

    _reset()
    yield
    _reset()


@pytest.fixture(autouse=True)
def _reset_usage_context():
    """Keep request/job attribution ContextVars isolated between tests."""
    from core.usage_tracking import CURRENT_CONTEXT, UsageContext

    token = CURRENT_CONTEXT.set(UsageContext())
    try:
        yield
    finally:
        CURRENT_CONTEXT.reset(token)


@pytest.fixture(autouse=True)
def _deny_network_by_default(request, monkeypatch):
    """Block outbound sockets for unit tests unless live-test flag is set."""
    if _ALLOW_NETWORK:
        yield
        return
    # Live / e2e markers opt out
    if request.node.get_closest_marker("live") or request.node.get_closest_marker("network"):
        yield
        return
    if request.node.get_closest_marker("e2e"):
        yield
        return

    real_connect = socket.socket.connect

    def _blocked_connect(self, address):  # type: ignore[no-untyped-def]
        host = None
        if isinstance(address, tuple) and address:
            host = address[0]
        elif isinstance(address, str):
            host = address
        # Allow loopback for local test servers; block external cloud.
        if host in {"127.0.0.1", "localhost", "::1"}:
            return real_connect(self, address)
        raise RuntimeError(
            f"Network disabled in unit tests (attempted connect to {address!r}). "
            "Set MORPHEUSWIRE_ALLOW_NETWORK_TESTS=1 for live tests."
        )

    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)

    # The socket patch does not intercept asyncio on Windows (the Proactor loop
    # connects through overlapped ConnectEx, never socket.connect), so a bare
    # httpx.AsyncClient still reached production on 2026-09-03. Guard the httpx
    # transports too; MockTransport-based tests never touch these classes.
    import httpx

    _LOOPBACK = {"127.0.0.1", "localhost", "::1"}

    def _refuse(url):  # type: ignore[no-untyped-def]
        raise RuntimeError(
            f"Network disabled in unit tests (attempted HTTP request to {url}). "
            "Set MORPHEUSWIRE_ALLOW_NETWORK_TESTS=1 for live tests."
        )

    real_sync_handle = httpx.HTTPTransport.handle_request
    real_async_handle = httpx.AsyncHTTPTransport.handle_async_request

    def _guarded_sync(self, request):  # type: ignore[no-untyped-def]
        if request.url.host not in _LOOPBACK:
            _refuse(request.url)
        return real_sync_handle(self, request)

    async def _guarded_async(self, request):  # type: ignore[no-untyped-def]
        if request.url.host not in _LOOPBACK:
            _refuse(request.url)
        return await real_async_handle(self, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _guarded_sync)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _guarded_async)
    yield

# The packaged 3D scene-construction layer is the production default. Pin the
# broad unit suite to the same contract; bypass-specific tests override it.
# Bypass-specific tests (tests/test_scene_construction_bypass.py)
# monkeypatch.setenv/delenv per test, which overrides this default.
os.environ.setdefault("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")


# ── Observability: mechanical all-contact reports as part of the test harness ──
# When enabled, every session captures continuity contact-point records + prompt
# traces; on finish a mechanical debrief PDF is written to the operator's
# Downloads IFF something was captured (trivial unit runs produce nothing).
# Opt-IN, default OFF: set MORPHEUSWIRE_OBSERVABILITY_REPORTS=1 to enable. It
# previously defaulted ON and wrote a PDF to Downloads on EVERY run (including
# --collect-only); it now stays silent unless explicitly turned on, and never
# runs during collection-only. Fail-safe: never breaks the suite.
def _observability_enabled() -> bool:
    # Truthy opt-in only; unset/empty/"0"/"false"/"no" all stay OFF.
    return os.getenv("MORPHEUSWIRE_OBSERVABILITY_REPORTS", "").strip().lower() in ("1", "true", "yes", "on")


# --collect-only is a discovery pass, not a run, so it must never emit a debrief
# (it historically still wrote a PDF to Downloads). Captured once in
# pytest_configure and honoured by every observability hook below.
_MW_COLLECT_ONLY = False


def _is_collection_only(config) -> bool:
    try:
        return bool(config.getoption("--collect-only", default=False))
    except Exception:  # noqa: bare-except-ok - option may be absent on old pytest
        return False


def pytest_configure(config):
    global _MW_COLLECT_ONLY
    _MW_COLLECT_ONLY = _is_collection_only(config)
    if not _observability_enabled() or _MW_COLLECT_ONLY:
        return
    run_dir = Path(os.getenv("MORPHEUSWIRE_OBS_RUN_DIR") or (Path("/tmp") / f"mw_obs_{int(time.time())}"))
    try:
        run_dir.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: bare-except-ok
        return
    # Only set if the operator hasn't pinned their own capture dirs.
    os.environ.setdefault("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(run_dir))
    os.environ.setdefault("MORPHEUSWIRE_PROMPT_TRACE_DIR", str(run_dir))
    os.environ.setdefault("MORPHEUSWIRE_PROMPT_TRACE_TEST_MODE", "1")
    config._mw_obs_run_dir = str(run_dir)
    # Stamp the session start so sessionfinish can find the pipeline project(s)
    # this run produced and emit the rich Test_report over the freshest one.
    config._mw_session_start = time.time()


_MW_TEST_OUTCOMES: list = []


def pytest_runtest_logreport(report):
    # Collect every test's outcome (the call phase, or a failing setup/teardown)
    # so the debrief PDF can report ALL tests in the session.
    if not _observability_enabled() or _MW_COLLECT_ONLY:
        return
    if report.when == "call" or (report.when in ("setup", "teardown") and report.outcome != "passed"):
        _MW_TEST_OUTCOMES.append({
            "nodeid": report.nodeid,
            "outcome": report.outcome,
            "duration": float(getattr(report, "duration", 0.0) or 0.0),
            "detail": (str(report.longrepr)[:2000]
                       if report.outcome != "passed" and getattr(report, "longrepr", None) else ""),
        })


def _discover_session_project_dir(session_start: float) -> Path | None:
    """Find the freshest pipeline project produced during this test session.

    A pipeline (e2e) test writes a project tree with ``graph/narrative_graph.json``
    under ``tests/projects/`` (or ``projects/``). We pick the one whose graph was
    written during the session so the Test_report covers the run that just
    happened. Returns None for unit-only sessions (so they pay no Chromium cost).
    """
    roots = [REPO_ROOT / "tests" / "projects", REPO_ROOT / "projects", REPO_ROOT / ".run_projects"]
    best: Path | None = None
    best_mtime = session_start - 2.0  # small skew tolerance
    for root in roots:
        if not root.exists():
            continue
        graphs = list(root.glob("*/graph/narrative_graph.json")) + list(root.glob("*/*/graph/narrative_graph.json"))
        for graph in graphs:
            try:
                mtime = graph.stat().st_mtime
            except OSError:
                continue
            if mtime >= best_mtime:
                best_mtime = mtime
                best = graph.parent.parent
    return best


def pytest_sessionfinish(session, exitstatus):
    if not _observability_enabled() or _MW_COLLECT_ONLY:
        return
    run_dir = getattr(session.config, "_mw_obs_run_dir", None)
    run_dir = Path(run_dir) if run_dir else None
    contacts = (run_dir / "continuity_contacts.jsonl") if run_dir else None
    prompts = (run_dir / "prompts.jsonl") if run_dir else None
    # The mechanical-directional debrief PDF was retired with the spatial lane
    # (2026-09-03); only the Test_report below remains.
    # Rich Test_report (HTML/Chromium): the canonical per-run observability PDF,
    # written to docs/tests/ (gitignored artifact). Emitted only when this session
    # produced a pipeline project, so unit-only runs stay fast. Fail-safe.
    try:
        from scripts.generate_test_report import generate_test_report, DEFAULT_TEST_REPORTS_DIR

        session_start = float(getattr(session.config, "_mw_session_start", 0.0) or 0.0)
        project_dir = _discover_session_project_dir(session_start) if session_start else None
        if project_dir is not None:
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            report_out = DEFAULT_TEST_REPORTS_DIR / f"Test_report_{project_dir.name}_{stamp}.pdf"
            summary = generate_test_report(
                output=report_out,
                project_dir=project_dir,
                project_id=project_dir.name,
                job_key="pytest-session",
                tests=list(_MW_TEST_OUTCOMES),
                prompts_jsonl=prompts if (prompts and prompts.exists()) else None,
                continuity_jsonl=contacts if (contacts and contacts.exists()) else None,
            )
            print(f"[observability] Test_report ({summary.get('render_engine')}, "
                  f"{summary.get('frame_count')} frames) -> {report_out}")
    except Exception as exc:  # noqa: bare-except-ok - observability must never break the suite
        print(f"\n[observability] Test_report skipped: {exc}")


@pytest.fixture
def directional_engine(monkeypatch):
    """Opt into the 3D geometry solver.

    The directional engine is the forward-looking spatial build and is off by
    default: an ordinary run keeps the Story Atom camera facing and the beat
    staging blocking rather than re-solving them. Tests that assert
    engine-projected values must enable it explicitly.
    """
    monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "1")
    monkeypatch.delenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", raising=False)
    return True
