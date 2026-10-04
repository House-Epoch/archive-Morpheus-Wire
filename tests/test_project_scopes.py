"""Multi-scope onboarding contract: projectScopes[] config plumbing (Tranche 2)."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

from pipeline.project_runtime_config import (
    active_project_scopes,
    project_scopes_from_config,
    read_project_scopes,
)
from core.windows_path import path_for_io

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


def test_create_project_exact_frame_budget_overrides_beat_budget(tmp_path: Path, monkeypatch) -> None:
    module = _create_project_module()
    onboarding = _created_onboarding(
        module, tmp_path, monkeypatch, beat_budget=12, frame_budget=1
    )
    assert onboarding["frameBudget"] == 1
    assert onboarding["beatBudget"] == 1


@pytest.mark.parametrize("budget", [0, True, 1.5, "1.5"])
def test_create_project_rejects_invalid_explicit_frame_budget(tmp_path: Path, monkeypatch, budget) -> None:
    module = _create_project_module()
    monkeypatch.setattr(module, "PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.setattr(module, "TEMPLATE_DIR", REPO_ROOT / "pipeline" / "project_template")
    with pytest.raises(SystemExit):
        module.create_project("bad_frame_budget", "Bad", frame_budget=budget)


def test_create_project_initializes_empty_production_state(tmp_path: Path, monkeypatch) -> None:
    module = _create_project_module()
    monkeypatch.setattr(module, "PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.setattr(module, "TEMPLATE_DIR", REPO_ROOT / "pipeline" / "project_template")

    project_dir = module.create_project("production_state_001", "Production State")

    state_path = project_dir / "graph" / "production_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state["schema"] == "morpheus.production_state/v1"
    assert state["revision"] == 1
    assert state["artifacts"] == {}
    assert "gates" not in state


@pytest.mark.skipif(os.name != "nt", reason="exercises the Win32 MAX_PATH boundary")
def test_create_project_copies_the_scaffold_at_a_long_windows_path(
    tmp_path: Path, monkeypatch
) -> None:
    module = _create_project_module()
    projects_root = tmp_path / ("project-root-" * 11)
    path_for_io(projects_root).mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(module, "PROJECTS_DIR", projects_root)
    monkeypatch.setattr(module, "TEMPLATE_DIR", REPO_ROOT / "pipeline" / "project_template")
    project_id = "long-project-" * 5
    target = projects_root / project_id
    assert len(str(target / "creative_output" / "scenes")) >= 260

    project_dir = module.create_project(project_id, "Long Windows Project")

    assert path_for_io(project_dir / "graph" / "production_state.json").is_file()
    # Proves recursive scaffold entries past the legacy boundary were copied,
    # rather than only the first-level directories being created.
    assert path_for_io(project_dir / "source_files" / "onboarding_config.json").is_file()
    from web.gateway_project_summary import update_onboarding_description

    update_onboarding_description(project_dir, "A description written by the live gateway.")
    assert json.loads(
        path_for_io(project_dir / "source_files" / "onboarding_config.json").read_text(encoding="utf-8")
    )["initialDescription"] == "A description written by the live gateway."
    from media.mirror import _iter_project_files

    mirrored = {relative for _, relative in _iter_project_files(project_dir)}
    assert "source_files/onboarding_config.json" in mirrored
    assert json.loads(
        path_for_io(project_dir / "project_manifest.json").read_text(encoding="utf-8")
    )["projectId"] == f"sw_lg_{project_id}"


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


def test_cli_frame_budget_is_forwarded_with_precedence(tmp_path: Path, monkeypatch) -> None:
    module = _create_project_module()
    captured: dict = {}
    monkeypatch.setattr(module, "create_project", lambda **kwargs: captured.update(kwargs))
    monkeypatch.setattr(
        sys,
        "argv",
        ["create_project.py", "--name", "N", "--id", "x", "--beat-budget", "12", "--frame-budget", "1"],
    )
    module.main()
    assert captured["beat_budget"] == "12"
    assert captured["frame_budget"] == "1"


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


def test_gateway_summary_durable_approvals_replace_stale_local_cache(tmp_path: Path) -> None:
    from web.gateway_project_summary import (
        GatewayProjectSummaryDependencies,
        workspace_state_with_user_project_row,
    )

    deps = GatewayProjectSummaryDependencies(
        projects_root=tmp_path,
        user_project_approval_columns={
            "skeletonApprovedAt": "skeleton_approved_at",
            "scriptApprovedAt": "script_approved_at",
        },
        user_project_dir=lambda owner, project_id: tmp_path / owner / project_id,
        gateway_log=lambda *args, **kwargs: None,
    )
    state = {
        "approvals": {
            "skeletonApprovedAt": "old",
            "scriptApprovedAt": "revoked",
        }
    }

    reconciled = workspace_state_with_user_project_row(
        state,
        {"skeleton_approved_at": "durable", "script_approved_at": None},
        deps=deps,
    )

    assert reconciled["approvals"] == {"skeletonApprovedAt": "durable"}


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


# --- the durable row is the record of the wizard's selection ------------------
# Storage is not. Live on 2026-08-05 a project whose user_projects row read
# `comic` hydrated a `film` onboarding_config on every pod -- the creation
# scaffold -- so the Studio drew the film tab strip (Frames + Video, no Pages)
# and the worker would have run the film phase plan for a comic.

# What create_project.py writes before the wizard has run: an explicit scope,
# defaulted to film, and no conceptSubmittedAt.
SCAFFOLD_CONFIG = {
    "projectName": "N",
    "projectScope": "film",
    "projectScopes": ["film"],
    "beatBudget": "auto",
}
# What POST /concept writes, and mirrors to user_projects.concept.
SUBMITTED_COMIC_CONFIG = {
    **SCAFFOLD_CONFIG,
    "projectScope": "comic",
    "projectScopes": ["comic"],
    "conceptSubmittedAt": "2026-08-05T10:03:17+00:00",
}


def test_only_a_wizard_submission_counts_as_a_recorded_selection() -> None:
    from pipeline.project_runtime_config import onboarding_selection_recorded

    # A scope alone proves nothing -- creation always writes one.
    assert onboarding_selection_recorded(SCAFFOLD_CONFIG) is False
    assert onboarding_selection_recorded(SUBMITTED_COMIC_CONFIG) is True
    assert onboarding_selection_recorded({}) is False


def test_durable_row_restores_the_selection_a_scaffold_replica_lost() -> None:
    from pipeline.project_runtime_config import reconcile_project_selection

    restored = reconcile_project_selection(SCAFFOLD_CONFIG, SUBMITTED_COMIC_CONFIG)
    assert restored["projectScope"] == "comic"
    assert restored["projectScopes"] == ["comic"]


def test_reconcile_never_overrides_a_config_that_has_been_through_the_wizard() -> None:
    from pipeline.project_runtime_config import reconcile_project_selection

    # Disk is the newer write, or the same one; the row trails it by design for
    # the upload-authored keys, so it must not win here.
    local = dict(SUBMITTED_COMIC_CONFIG)
    stale_row = {**SCAFFOLD_CONFIG, "conceptSubmittedAt": "2026-08-05T09:00:00+00:00"}
    assert reconcile_project_selection(local, stale_row) == local
    # Nor when the row records no submission at all.
    assert reconcile_project_selection(SCAFFOLD_CONFIG, SCAFFOLD_CONFIG) == SCAFFOLD_CONFIG
    assert reconcile_project_selection(SCAFFOLD_CONFIG, None) == SCAFFOLD_CONFIG


def test_reconcile_keeps_locally_authored_keys() -> None:
    from pipeline.project_runtime_config import reconcile_project_selection

    # Concept uploads append sourceFiles/normalizedSources to disk without
    # patching the row, so a blanket row-wins would delete them.
    local = {**SCAFFOLD_CONFIG, "sourceFiles": ["source_files/brief.md"]}
    restored = reconcile_project_selection(local, SUBMITTED_COMIC_CONFIG)
    assert restored["sourceFiles"] == ["source_files/brief.md"]
    assert restored["projectScope"] == "comic"


def test_gateway_summary_prefers_the_row_scope_over_a_scaffold_replica(tmp_path: Path) -> None:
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
    project_dir = tmp_path / "proj_comic"
    _write_onboarding(project_dir, SCAFFOLD_CONFIG)
    summary = build_project_summary_from_dir(
        "proj_comic",
        project_dir,
        user_project_row={"id": "proj_comic", "concept": dict(SUBMITTED_COMIC_CONFIG)},
        deps=deps,
    )
    assert summary["projectScope"] == "comic"
    assert summary["projectScopes"] == ["comic"]


def test_gateway_summary_keeps_disk_scope_when_the_row_has_no_submission(tmp_path: Path) -> None:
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
    project_dir = tmp_path / "proj_trailer"
    _write_onboarding(project_dir, dict(SUBMITTED_COMIC_CONFIG, projectScope="trailer", projectScopes=["trailer"]))
    summary = build_project_summary_from_dir(
        "proj_trailer",
        project_dir,
        user_project_row={"id": "proj_trailer", "concept": dict(SCAFFOLD_CONFIG)},
        deps=deps,
    )
    assert summary["projectScope"] == "trailer"
    assert summary["projectScopes"] == ["trailer"]


