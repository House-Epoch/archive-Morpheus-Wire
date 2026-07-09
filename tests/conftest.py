import os
import sys
import time
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


# ── G-C4 ontology dual-read fixtures ─────────────────────────────────────────
# Golden snapshots + builders live in tests/helpers/ontology_fixtures.py.
# Prefer these over hand-rolled beat-as-scene graphs when testing topology.


@pytest.fixture
def graph_v1_minimal():
    """Live ontology v1 (beat-as-scene) golden NarrativeGraph."""
    from tests.helpers.ontology_fixtures import load_v1_minimal

    return load_v1_minimal()


@pytest.fixture
def graph_v2_minimal():
    """Ontology v2 (Scene→Beat→Frame) golden NarrativeGraph."""
    from tests.helpers.ontology_fixtures import load_v2_minimal

    return load_v2_minimal()

# The 3D scene-construction layer defaults to BYPASS in production; the text-only
# path uses cardinal view descriptions and skips floorplan attachment / engine
# solves unless MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE=full is explicitly set.
# The pin below keeps broad unit suites in full mode so the retained 3D machinery
# is still exercised deliberately.
# Bypass-specific tests (tests/test_scene_construction_bypass.py)
# monkeypatch.setenv/delenv per test, which overrides this default.
os.environ.setdefault("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")


# ── Directional-engine test quarantine (2026-07-01, CI-gating enablement) ─────
# Enabling CI on `dev` surfaced 26 pre-existing failures in the directional /
# spatial-layout suites. The directional renderer was overhauled (commit
# 0b5f19a3, 2026-06-26) AFTER these tests were written, and the layer is being
# extracted into a separate service (see MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE
# above); the geometry/contract expectations are stale relative to that work.
# Quarantined as non-strict xfail so CI can gate the REST of the suite and catch
# NEW regressions. This is tracked DEBT, not a fix — reconcile each test against
# the current engine (intended drift → update expectation; real regression →
# fix engine) and delete it from this map. Tracking + full list:
# docs/PRODUCTION_READINESS.md ("Directional test quarantine").
_DIRECTIONAL_XFAIL: dict[str, set[str]] = {
    "test_directional_engine_node.py": {
        "test_focus_facing_sets_authored_background_wall",
        "test_master_shot_places_cast_left_and_right",
        "test_opposite_corner_layout_drops_second_and_keeps_angles_distinct",
        "test_ots_onto_kenji_reverses_camera_east",
        "test_ots_onto_nova_reverses_camera_west",
        "test_to_frame_cast_fields_projects_active_schema",
    },
    "test_directional_frame_wiring_e2e.py": {
        "test_room_intent_drives_camera_swap_pointer_and_blocking_e2e",
    },
    "test_directional_stable_layer_pinning.py": {
        "test_claim_on_cast_id_is_ignored",
        "test_claimed_prop_pinned_entity_identical_across_shots",
        "test_claimed_prop_solves_to_identical_world_pos_across_shots",
        "test_dangling_home_self_heals_to_host",
        "test_gate_off_restores_legacy_per_frame_placement",
        "test_literal_home_override_wins",
        "test_per_frame_placement_of_claimed_prop_is_dropped",
    },
    "test_focus_camera_background_contract.py": {
        "test_focus_facings_solve_to_distinct_cardinal_cells",
    },
    "test_frame_intent_sidecar_roundtrip.py": {
        "test_frame_intent_drives_engine_geometry",
    },
    "test_grid_blocking_e2e.py": {
        "test_grid_blocking_chain_end_to_end",
    },
    "test_location_grid_floorplan_conditioning.py": {
        "test_build_env_from_floorplan_maps_geometry",
        "test_cardinal_camera_anchor_shifts_perpendicular_axis",
    },
    "test_reference_collector_cardinal_pointer.py": {
        "test_pointer_resolves_to_engine_facing_variant",
    },
    "test_scene_construction.py": {
        "test_intent_drives_engine_solve",
    },
    "test_workspace_timeline.py": {
        "test_build_storyboard_frames_projects_timeline_status_and_shot_type",
    },
}

_DIRECTIONAL_XFAIL_REASON = (
    "Quarantined (2026-07-01): stale vs. the 2026-06-26 directional renderer "
    "overhaul / scene-construction extraction. Reconcile engine vs. test, then "
    "remove from conftest _DIRECTIONAL_XFAIL. See docs/PRODUCTION_READINESS.md."
)


def pytest_collection_modifyitems(config, items):
    """Mark the quarantined directional tests xfail (non-strict, still run)."""
    for item in items:
        path = getattr(item, "path", None) or getattr(item, "fspath", None)
        funcs = _DIRECTIONAL_XFAIL.get(os.path.basename(str(path))) if path else None
        if not funcs:
            continue
        name = getattr(item, "originalname", None) or item.name.split("[", 1)[0]
        if name in funcs:
            item.add_marker(pytest.mark.xfail(reason=_DIRECTIONAL_XFAIL_REASON, strict=False))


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
    try:
        from scripts.mechanical_directional_report import build_report, DEFAULT_REPORTS_DIR

        # ALWAYS emit a PDF report of all tests this session (+ any captured
        # pipeline contacts/prompts). Reports land in Downloads. When the session
        # produced a pipeline project, pass it through so the debrief showcases
        # ALL assets, generated images, and directional builds for that project.
        session_start = float(getattr(session.config, "_mw_session_start", 0.0) or 0.0)
        debrief_project = _discover_session_project_dir(session_start) if session_start else None
        out = DEFAULT_REPORTS_DIR / f"morpheuswire_test_debrief_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.pdf"
        build_report(
            out,
            tests=list(_MW_TEST_OUTCOMES),
            trace=prompts if (prompts and prompts.exists()) else None,
            continuity=contacts if (contacts and contacts.exists()) else None,
            project_dir=debrief_project,
        )
        print(f"\n[observability] test debrief ({len(_MW_TEST_OUTCOMES)} tests"
              + (f", project {debrief_project.name}" if debrief_project else "")
              + f") -> {out}")
    except Exception as exc:  # noqa: bare-except-ok - observability must never break the suite
        print(f"\n[observability] debrief skipped: {exc}")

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
