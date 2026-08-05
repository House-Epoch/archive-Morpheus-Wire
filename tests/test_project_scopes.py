"""Multi-scope onboarding contract: projectScopes[] config plumbing (Tranche 2)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from pipeline.project_runtime_config import (
    active_project_scopes,
    project_scopes_from_config,
    read_project_scopes,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _create_project_module():
    spec = importlib.util.spec_from_file_location(
        "create_project_scopes_test", REPO_ROOT / "scripts" / "create_project.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- config read helpers ----------------------------------------------------


def test_project_scopes_from_config_prefers_explicit_list() -> None:
    config = {"projectScopes": ["comic", "film"], "projectScope": "film"}
    assert project_scopes_from_config(config) == ["comic", "film"]


def test_project_scopes_from_config_falls_back_to_legacy_scalar() -> None:
    assert project_scopes_from_config({"projectScope": "trailer"}) == ["trailer"]
    assert project_scopes_from_config({}) == ["film"]


def test_project_scopes_from_config_normalizes_and_dedupes() -> None:
    config = {"projectScopes": [" Film ", "film", "", "COMIC"]}
    assert project_scopes_from_config(config) == ["film", "comic"]


def test_read_project_scopes_reads_onboarding_config(tmp_path: Path) -> None:
    source = tmp_path / "source_files"
    source.mkdir()
    (source / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "film", "projectScopes": ["film", "comic"]}),
        encoding="utf-8",
    )
    assert read_project_scopes(tmp_path) == ["film", "comic"]


def test_active_project_scopes_leads_with_graph_primary() -> None:
    config = {"projectScope": "film", "projectScopes": ["film", "comic"]}
    assert active_project_scopes(config, "film") == ("film", "comic")


def test_active_project_scopes_keeps_the_selection_when_the_graph_has_no_scope() -> None:
    # The graph scalar is missing whenever the checkpoint has not been stamped
    # (pre-phase-0) or this pod's replica has not hydrated it. Defaulting that
    # to film used to prepend a scope the user never chose, so a comic ran as
    # ("film", "comic") -- clip render, video export and frame images all
    # scheduled for a project whose deliverable is a printed page.
    config = {"projectScope": "comic", "projectScopes": ["comic"]}
    assert active_project_scopes(config, "") == ("comic",)


def test_active_project_scopes_selection_wins_over_a_stale_graph_scalar() -> None:
    # Scope changed after the graph was stamped: the graph carries the old
    # value until phase 0 re-runs, and it is a copy of this same selection, so
    # it can never be the better answer.
    config = {"projectScope": "comic", "projectScopes": ["comic"]}
    assert active_project_scopes(config, "film") == ("comic",)


def test_active_project_scopes_legacy_config_stays_single_scope() -> None:
    # A legacy config (no projectScopes list) must stay single-scope on the
    # graph's scalar even when its projectScope disagrees with a graph edited
    # after creation (e.g. trailer derivatives cloned from film projects).
    assert active_project_scopes({"projectScope": "film"}, "trailer") == ("trailer",)


# --- create_project round-trip ----------------------------------------------


def _created_onboarding(module, tmp_path: Path, monkeypatch, **kwargs) -> dict:
    monkeypatch.setattr(module, "PROJECTS_DIR", tmp_path / "projects")
    # Pin the template explicitly: other suites leak MORPHEUSWIRE_APP_ROOT into
    # the process env, which would otherwise re-root the module-level default.
    monkeypatch.setattr(module, "TEMPLATE_DIR", REPO_ROOT / "pipeline" / "project_template")
    project_dir = module.create_project("scope_case_001", "Scope Case", **kwargs)
    return json.loads(
        (project_dir / "source_files" / "onboarding_config.json").read_text(encoding="utf-8")
    )


def test_create_project_writes_multi_scope_config_round_trip(tmp_path: Path, monkeypatch) -> None:
    module = _create_project_module()
    onboarding = _created_onboarding(
        module, tmp_path, monkeypatch, project_scopes=["film", "comic"]
    )
    assert onboarding["projectScopes"] == ["film", "comic"]
    # The primary scope stays mirrored for pre-multi-scope readers.
    assert onboarding["projectScope"] == "film"
    assert project_scopes_from_config(onboarding) == ["film", "comic"]


def test_create_project_scalar_scope_still_works(tmp_path: Path, monkeypatch) -> None:
    module = _create_project_module()
    onboarding = _created_onboarding(module, tmp_path, monkeypatch, project_scope="comic")
    assert onboarding["projectScope"] == "comic"
    assert onboarding["projectScopes"] == ["comic"]


def test_create_project_short_story_scope_round_trips(tmp_path: Path, monkeypatch) -> None:
    module = _create_project_module()
    onboarding = _created_onboarding(
        module, tmp_path, monkeypatch, project_scope="short_story"
    )
    assert onboarding["projectScope"] == "short_story"
    assert onboarding["projectScopes"] == ["short_story"]


def test_create_project_rejects_unknown_scope_in_list(tmp_path: Path, monkeypatch) -> None:
    module = _create_project_module()
    monkeypatch.setattr(module, "PROJECTS_DIR", tmp_path / "projects")
    with pytest.raises(SystemExit):
        module.create_project(
            "scope_bad_001", "Scope Bad", project_scopes=["film", "musical"]
        )


def test_cli_scopes_flag_parses_multi_select(tmp_path: Path, monkeypatch) -> None:
    module = _create_project_module()
    captured: dict = {}
    monkeypatch.setattr(module, "create_project", lambda **kwargs: captured.update(kwargs))
    monkeypatch.setattr(
        sys,
        "argv",
        ["create_project.py", "--name", "N", "--id", "x", "--scopes", "film", "comic"],
    )
    module.main()
    assert captured["project_scopes"] == ["film", "comic"]


def test_cli_project_scope_flag_still_works(tmp_path: Path, monkeypatch) -> None:
    module = _create_project_module()
    captured: dict = {}
    monkeypatch.setattr(module, "create_project", lambda **kwargs: captured.update(kwargs))
    monkeypatch.setattr(
        sys,
        "argv",
        ["create_project.py", "--name", "N", "--id", "x", "--project-scope", "comic"],
    )
    module.main()
    assert captured["project_scopes"] is None
    assert captured["project_scope"] == "comic"


# --- summary read-model round-trips ------------------------------------------
# Every project-summary emitter must carry the full projectScopes list (with
# the scalar mirror intact) or wizard re-entry silently collapses a
# multi-scope selection back to the primary.


MULTI_SCOPE_CONFIG = {"projectScope": "film", "projectScopes": ["film", "comic"]}
LEGACY_CONFIG = {"projectScope": "trailer"}


def _write_onboarding(project_dir: Path, config: dict) -> None:
    source = project_dir / "source_files"
    source.mkdir(parents=True, exist_ok=True)
    (source / "onboarding_config.json").write_text(json.dumps(config), encoding="utf-8")


def test_gateway_summary_round_trips_project_scopes(tmp_path: Path) -> None:
    from web.gateway_project_summary import (
        GatewayProjectSummaryDependencies,
        build_project_summary_from_dir,
    )

    deps = GatewayProjectSummaryDependencies(
        projects_root=tmp_path,
        user_project_approval_columns={},
        user_project_dir=lambda owner, project_id: tmp_path / owner / project_id,
        gateway_log=lambda *args, **kwargs: None,
    )
    project_dir = tmp_path / "proj_multi"
    _write_onboarding(project_dir, MULTI_SCOPE_CONFIG)
    summary = build_project_summary_from_dir("proj_multi", project_dir, deps=deps)
    assert summary["projectScopes"] == ["film", "comic"]
    assert summary["projectScope"] == "film"

    legacy_dir = tmp_path / "proj_legacy"
    _write_onboarding(legacy_dir, LEGACY_CONFIG)
    legacy = build_project_summary_from_dir("proj_legacy", legacy_dir, deps=deps)
    assert legacy["projectScopes"] == ["trailer"]
    assert legacy["projectScope"] == "trailer"


def test_workspace_summary_round_trips_project_scopes(tmp_path: Path) -> None:
    from web import workspace_project_summary

    completion = {index: False for index in range(8)}
    summary = workspace_project_summary._build_project_summary(
        "proj_multi", tmp_path, {}, MULTI_SCOPE_CONFIG, completion_state=completion
    )
    assert summary["projectScopes"] == ["film", "comic"]
    assert summary["projectScope"] == "film"

    legacy = workspace_project_summary._build_project_summary(
        "proj_legacy", tmp_path, {}, LEGACY_CONFIG, completion_state=completion
    )
    assert legacy["projectScopes"] == ["trailer"]
    assert legacy["projectScope"] == "trailer"


def test_bridge_row_summary_round_trips_project_scopes() -> None:
    from types import SimpleNamespace

    from web.routes.gateway_bridge_projects import summary_from_row

    deps = SimpleNamespace(current_gate_for_status=lambda status: None)
    summary = summary_from_row(
        {"id": "proj_multi", "concept": dict(MULTI_SCOPE_CONFIG)}, deps=deps
    )
    assert summary["projectScopes"] == ["film", "comic"]
    assert summary["projectScope"] == "film"

    legacy = summary_from_row({"id": "proj_legacy", "concept": dict(LEGACY_CONFIG)}, deps=deps)
    assert legacy["projectScopes"] == ["trailer"]
    assert legacy["projectScope"] == "trailer"


def test_share_link_observer_payload_passes_project_scopes_through() -> None:
    from web.routes.gateway_share_links import _observer_project_payload

    payload = _observer_project_payload(
        {"id": "proj", "projectScope": "film", "projectScopes": ["film", "comic"]}
    )
    assert payload["projectScopes"] == ["film", "comic"]

    fallback = _observer_project_payload({"id": "proj", "projectScope": "comic"})
    assert fallback["projectScopes"] == ["comic"]


def test_scene_less_direct_graph_with_submitted_concept_is_not_onboarding() -> None:
    from tests.test_workspace_progress_v5 import _graph as _v5_graph
    from web.workspace_progress_v5 import ensemble_phase_status

    graph = _v5_graph(scenes=False)
    # Wizard re-entry hole: pre-submit the project is onboarding, but once
    # the concept is submitted the scene-less phase-1 window must not
    # reopen the wizard.
    assert ensemble_phase_status(graph, {}) == ("onboarding", 2)
    assert ensemble_phase_status(graph, {}, concept_submitted=True) == ("generating_assets", 30)
