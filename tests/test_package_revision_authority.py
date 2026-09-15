"""Exact Story Atom package revision, fingerprint, gate, and alias fences."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    authorization_database_row,
    authorize_spend_for_gate_approval,
    authorize_spend_plan,
    bind_spend_authorization_for_authoring_transition,
    bind_spend_authorization_from_gate_approval,
    build_spend_plan,
    finalize_spend_plan,
    load_gate_spend_approval,
    record_gate_spend_approval,
)
from pipeline.storyatom.packages import (
    HANDOFF_FORMAT,
    PackageAuthority,
    PackageIncompleteError,
    PackageLegacyRevisionError,
    PackageRegistry,
    PackageStaleError,
    VIDEO_CONSUME_ALLOWED_GAP_KINDS,
    load_project_manifest,
    plan_packages,
    resolve_package_authority,
)
from pipeline.storyatom.packages.execute import execute_packages
from pipeline.storyatom.packages.planner import COMPLETE
from pipeline.storyatom.production_state import empty_state, stamp_package_execution


REV_A = "sha256:revision-a"
REV_B = "sha256:revision-b"


def _frame(frame_id: str = "frame_0001") -> dict:
    return {
        "package_kind": "frame",
        "package_id": f"pkg_{frame_id}",
        "frame_id": frame_id,
        "sequence": 1,
        "prompt": f"Draw {frame_id} exactly as authored.",
        "provider_ready": True,
        "reference_bindings": {
            "cast": [],
            "presence": [],
            "props": [],
            "places": [],
            "carried": [],
        },
    }


def _page(page_id: str = "page_0001") -> dict:
    return {
        "package_kind": "comic_page",
        "package_id": f"pkg_{page_id}",
        "page_id": page_id,
        "sequence": 1,
        "provider_ready": True,
        "panels": [],
        "reference_bindings": {
            "cast": [],
            "presence": [],
            "props": [],
            "places": [],
            "carried": [],
        },
    }


def _v2_clip() -> dict:
    return {
        "schema": "storyatom.video_generation.v2",
        "package_kind": "clip",
        "package_id": "clip_0001",
        "clip_id": "clip_0001",
        "sequence": 1,
        "frames_consumed": ["frame_0001"],
        "duration_s": 4,
        "provider_ready": True,
        "frames": [
            {"frame_id": "frame_0001", "role": "opening_anchor", "order": 1}
        ],
        "references": {
            "required": [
                {
                    "reference_id": "frame_0001",
                    "role": "opening_anchor",
                    "required": True,
                }
            ],
            "optional": [],
        },
    }


def _manifest(*packages: dict, revision: str = "", scope: str = "short-film") -> dict:
    payload = {
        "format": HANDOFF_FORMAT,
        "scope": scope,
        "families": sorted({str(row["package_kind"]).split("_")[0] for row in packages}),
        "package_count": len(packages),
        "packages": list(packages),
        "gaps": [],
    }
    if revision:
        payload["authoring_revision"] = revision
    return payload


def _project(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "project"
    graph = project / "story_atom" / "sw_project" / "graph"
    graph.mkdir(parents=True)
    source = project / "source_files"
    source.mkdir(parents=True)
    (source / "onboarding_config.json").write_text(
        json.dumps(
            {
                "projectId": "sw_project",
                "projectScope": "short_story",
                "projectScopes": ["short_story"],
                "storyEngine": "storyatom",
            }
        ),
        encoding="utf-8",
    )
    return project, graph


def _write(graph: Path, payload: dict, name: str = "generation_packages.short-film.json") -> None:
    (graph / name).write_text(json.dumps(payload), encoding="utf-8")


def test_current_revision_outranks_an_old_exact_scope_file(tmp_path: Path) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_frame("frame_old"), revision=REV_A))
    _write(
        graph,
        _manifest(_frame("frame_current"), revision=REV_B, scope=""),
        "generation_packages.json",
    )

    selected = load_project_manifest(
        project,
        scope="short-film",
        current_authoring_revision=REV_B,
        allow_legacy=False,
    )

    assert selected.authoring_revision == REV_B
    assert selected.packages[0]["frame_id"] == "frame_current"


def test_store_backed_unversioned_handoff_gets_a_derived_revision(tmp_path: Path) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_frame()))
    (graph.parent / "store.db").write_bytes(b"story-atom-store")

    authority = resolve_package_authority(project)
    assert authority.registry is not None
    assert authority.authoring_revision.startswith("sha256:")
    assert authority.file_authoring_revision == ""
    assert authority.package_native is True
    assert authority.registry.execution_lane == "legacy_package"


def test_revisioned_handoff_with_authored_gaps_fails_closed(tmp_path: Path) -> None:
    project, graph = _project(tmp_path)
    payload = _manifest(_frame(), revision=REV_A)
    payload["gaps"] = [{
        "kind": "state_cast_missing",
        "where": "state_mei_working",
        "detail": "state names a cast identity that was not authored",
    }]
    _write(graph, payload)

    with pytest.raises(PackageIncompleteError) as caught:
        resolve_package_authority(project)

    assert caught.value.code == "storyatom_package_incomplete"
    assert "state_cast_missing@state_mei_working" in str(caught.value)

    inspected = resolve_package_authority(project, allow_incomplete=True)
    assert inspected.registry is not None
    assert inspected.registry.gaps() == tuple(payload["gaps"])


def test_frame_execution_allows_only_future_clip_plan_gaps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.media import workflow as media_workflow

    project, graph = _project(tmp_path)
    payload = _manifest(_frame(), revision=REV_A)
    payload["gaps"] = [{"kind": "clip_plan_missing", "where": "scene_0001"}]
    _write(graph, payload)
    observed: dict[str, object] = {}

    async def fake_run_package_family(project_dir, **kwargs):
        observed.update(kwargs)
        return media_workflow.WorkflowReport(kind="image_generation", stage="frames")

    monkeypatch.setattr(media_workflow, "_run_package_family", fake_run_package_family)

    import asyncio

    report = asyncio.run(
        media_workflow.run_image_generation(
            project,
            handler=object(),
            require_spend=False,
            expected_authoring_revision=REV_A,
        )
    )

    assert report.stage == "frames"
    assert observed["kind"] == "frame"

    payload["gaps"] = [{"kind": "frame_prompt_missing", "where": "frame_0001"}]
    _write(graph, payload)
    blocked = asyncio.run(
        media_workflow.run_image_generation(
            project,
            handler=object(),
            require_spend=False,
            expected_authoring_revision=REV_A,
        )
    )
    assert blocked.failed
    assert "storyatom_package_incomplete" in str(blocked.failed)


def test_reference_execution_allows_future_clip_plan_gaps(tmp_path: Path) -> None:
    from pipeline.media.reference_workflow import REFERENCE_CONSUME_ALLOWED_GAP_KINDS

    project, graph = _project(tmp_path)
    payload = _manifest(_frame(), revision=REV_A)
    payload["gaps"] = [
        {"kind": "clip_plan_missing", "where": "scene_0001"},
        {"kind": "clip_plan_missing", "where": "scene_0002"},
    ]
    _write(graph, payload)

    authority = resolve_package_authority(
        project,
        allowed_gap_kinds=REFERENCE_CONSUME_ALLOWED_GAP_KINDS,
    )
    assert authority.registry is not None
    assert "clip_plan_missing" in REFERENCE_CONSUME_ALLOWED_GAP_KINDS

    with pytest.raises(PackageIncompleteError) as caught:
        resolve_package_authority(project)
    assert "clip_plan_missing@scene_0001" in str(caught.value)

    payload["gaps"] = [{"kind": "state_cast_missing", "where": "state_florist"}]
    _write(graph, payload)
    with pytest.raises(PackageIncompleteError) as blocked:
        resolve_package_authority(
            project,
            allowed_gap_kinds=REFERENCE_CONSUME_ALLOWED_GAP_KINDS,
        )
    assert "state_cast_missing@state_florist" in str(blocked.value)

    payload["gaps"] = [
        {"kind": "state_age_variant_missing", "where": "state_mei_escape_bridal"},
        {"kind": "prop_mode_not_declared_by_parent", "where": "mode_bronze_shears_pruning"},
    ]
    _write(graph, payload)
    allowed = resolve_package_authority(
        project,
        allowed_gap_kinds=REFERENCE_CONSUME_ALLOWED_GAP_KINDS,
    )
    assert allowed.registry is not None
    assert "state_age_variant_missing" in REFERENCE_CONSUME_ALLOWED_GAP_KINDS
    assert "prop_mode_not_declared_by_parent" in REFERENCE_CONSUME_ALLOWED_GAP_KINDS


def test_video_consume_allows_clip_local_reference_gaps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Live 0824: orb_* location plates must not refuse ready sibling clips."""
    from pipeline.media import workflow as media_workflow

    project, graph = _project(tmp_path)
    payload = _manifest(_v2_clip(), revision=REV_A)
    payload["gaps"] = [
        {
            "kind": "video_v2_reference_outside_clip",
            "where": "clip_scene_0003_0001",
            "detail": "references.required names loc_united_western_recorders_orb_000",
        }
    ]
    _write(graph, payload)

    authority = resolve_package_authority(
        project,
        allowed_gap_kinds=VIDEO_CONSUME_ALLOWED_GAP_KINDS,
    )
    assert authority.registry is not None

    with pytest.raises(PackageIncompleteError):
        resolve_package_authority(project)

    observed: dict[str, object] = {}

    async def fake_run_package_family(project_dir, **kwargs):
        observed.update(kwargs)
        return media_workflow.WorkflowReport(kind="clip_generation", stage="clips")

    monkeypatch.setattr(media_workflow, "_run_package_family", fake_run_package_family)
    import asyncio

    report = asyncio.run(
        media_workflow.run_clip_generation(
            project,
            handler=object(),
            require_spend=False,
            expected_authoring_revision=REV_A,
        )
    )

    assert report.stage == "clips"
    assert not report.failed
    assert observed["kind"] == "clip"


def test_video_consume_allows_leftover_video_v2_handoff_gaps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Live 0826: leftover dialogue/order findings must not skip ready clips."""
    from pipeline.media import workflow as media_workflow

    project, graph = _project(tmp_path)
    payload = _manifest(_v2_clip(), revision=REV_A)
    payload["gaps"] = [
        {
            "kind": "video_v2_dialogue_cross_clip_duplicate",
            "where": "dlg_0003",
            "detail": "dlg_0003 would be sent by multiple clips",
        },
        {
            "kind": "video_v2_container_order_missing",
            "where": "scene_0002",
            "detail": "container order was not authored",
        },
    ]
    _write(graph, payload)

    with pytest.raises(PackageIncompleteError):
        resolve_package_authority(project)
    assert resolve_package_authority(
        project,
        allowed_gap_kinds=VIDEO_CONSUME_ALLOWED_GAP_KINDS,
    ).registry is not None

    observed: dict[str, object] = {}

    async def fake_run_package_family(project_dir, **kwargs):
        observed.update(kwargs)
        return media_workflow.WorkflowReport(kind="clip_generation", stage="clips")

    monkeypatch.setattr(media_workflow, "_run_package_family", fake_run_package_family)
    import asyncio

    report = asyncio.run(
        media_workflow.run_clip_generation(
            project,
            handler=object(),
            require_spend=False,
            expected_authoring_revision=REV_A,
        )
    )

    assert report.stage == "clips"
    assert not report.failed
    assert observed["kind"] == "clip"


def test_leftover_video_v2_clip_waits_while_ready_sibling_is_payable(
    tmp_path: Path,
) -> None:
    leftover = _v2_clip()
    leftover["package_id"] = "clip_scene_0002_0002"
    leftover["clip_id"] = "clip_scene_0002_0002"
    leftover["sequence"] = 2
    leftover["provider_ready"] = False
    leftover["frames_consumed"] = ["frame_0002"]
    leftover["frames"] = [
        {"frame_id": "frame_0002", "role": "opening_anchor", "order": 1}
    ]
    leftover["references"]["required"][0]["reference_id"] = "frame_0002"

    project, graph = _project(tmp_path)
    payload = _manifest(_v2_clip(), leftover, revision=REV_A)
    payload["gaps"] = [
        {
            "kind": "video_v2_dialogue_cross_clip_duplicate",
            "where": "clip_scene_0002_0002",
            "detail": "dialogue already claimed by another clip",
        }
    ]
    _write(graph, payload)
    registry = PackageRegistry.load(
        project,
        scope="short-film",
        current_authoring_revision=REV_A,
    )
    planned = {item.identity: item for item in plan_packages(project, registry, kinds=["clip"])}
    assert planned["clip_0001"].reason.startswith("leftover_video_v2_gap:") is False
    assert planned["clip_scene_0002_0002"].readiness == "waiting_for_story_atom"
    assert planned["clip_scene_0002_0002"].reason.startswith("leftover_video_v2_gap:")
    from pipeline.storyatom.packages.planner import leftover_video_v2_clip_ids

    leftover_ids = leftover_video_v2_clip_ids(project, registry, planned.values())
    assert "clip_scene_0002_0002" in leftover_ids
    assert "clip_0001" not in leftover_ids


def test_clip_family_leftover_does_not_fail_after_ready_siblings_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.media import workflow as media_workflow
    from pipeline.storyatom.packages import execute as execute_mod
    from pipeline.storyatom.packages import planner as planner_mod
    from pipeline.storyatom.packages import clip_runtime as clip_runtime_mod

    leftover = _v2_clip()
    leftover["package_id"] = "clip_scene_0002_0002"
    leftover["clip_id"] = "clip_scene_0002_0002"
    leftover["sequence"] = 2
    leftover["provider_ready"] = False
    leftover["frames_consumed"] = ["frame_0002"]
    leftover["frames"] = [
        {"frame_id": "frame_0002", "role": "opening_anchor", "order": 1}
    ]
    leftover["references"]["required"][0]["reference_id"] = "frame_0002"
    project, graph = _project(tmp_path)
    payload = _manifest(_v2_clip(), leftover, revision=REV_A)
    payload["gaps"] = [
        {
            "kind": "video_v2_dialogue_cross_clip_duplicate",
            "where": "clip_scene_0002_0002",
            "detail": "dialogue already claimed by another clip",
        }
    ]
    _write(graph, payload)

    real_plan = planner_mod.plan_packages

    def fake_plan(project_dir, registry, **kwargs):
        planned = real_plan(project_dir, registry, **kwargs)
        for item in planned:
            if item.identity == "clip_0001":
                item.readiness = planner_mod.READY_FOR_GENERATION
                item.reason = "package valid, bindings resolved, no current artifact"
        return planned

    async def fake_execute(project_dir, **kwargs):
        return SimpleNamespace(
            rendered=["clip_0001"],
            skipped=[],
            failed=[],
            planned=[],
            blocked_ids=[],
            blocked=[],
            notes=[],
            item_errors={},
            completed=["clip_0001"],
        )

    monkeypatch.setattr(planner_mod, "plan_packages", fake_plan)
    monkeypatch.setattr(
        clip_runtime_mod,
        "clip_runtime_spec",
        lambda package, **kwargs: SimpleNamespace(clip_id=str(package.get("clip_id") or "clip_0001")),
    )
    monkeypatch.setattr(execute_mod, "execute_packages", fake_execute)
    monkeypatch.setattr(
        media_workflow,
        "_authorized_plan",
        lambda *args, **kwargs: SimpleNamespace(plan_hash="p", estimated_max_usd=0),
    )
    import asyncio

    report = asyncio.run(
        media_workflow.run_clip_generation(
            project,
            handler=object(),
            require_spend=False,
            expected_authoring_revision=REV_A,
        )
    )
    assert report.rendered == ["clip_0001"]
    assert report.leftover == ["clip_scene_0002_0002"]
    assert report.failed == []
    assert report.complete
    payload = report.to_dict()
    assert payload.get("failure_cause") is None
    assert payload.get("warning_cause") == "waiting_for_story_atom"
    assert payload.get("retryTargets") == []
    assert any("VIDEO_PRODUCE" in note for note in report.notes)


def test_leftover_only_clip_family_still_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pipeline.media import workflow as media_workflow
    from pipeline.storyatom.packages import planner as planner_mod
    from pipeline.storyatom.packages import clip_runtime as clip_runtime_mod

    leftover = _v2_clip()
    leftover["package_id"] = "clip_scene_0002_0002"
    leftover["clip_id"] = "clip_scene_0002_0002"
    leftover["provider_ready"] = False
    leftover["frames_consumed"] = ["frame_0002"]
    leftover["frames"] = [
        {"frame_id": "frame_0002", "role": "opening_anchor", "order": 1}
    ]
    leftover["references"]["required"][0]["reference_id"] = "frame_0002"
    project, graph = _project(tmp_path)
    payload = _manifest(leftover, revision=REV_A)
    payload["gaps"] = [
        {
            "kind": "video_v2_dialogue_cross_clip_duplicate",
            "where": "clip_scene_0002_0002",
            "detail": "dialogue already claimed by another clip",
        }
    ]
    _write(graph, payload)

    real_plan = planner_mod.plan_packages

    def fake_plan(project_dir, registry, **kwargs):
        planned = real_plan(project_dir, registry, **kwargs)
        for item in planned:
            item.readiness = planner_mod.WAITING_FOR_STORY_ATOM
            item.reason = "leftover_video_v2_gap: video_v2_dialogue_cross_clip_duplicate"
        return planned

    monkeypatch.setattr(planner_mod, "plan_packages", fake_plan)
    monkeypatch.setattr(
        clip_runtime_mod,
        "clip_runtime_spec",
        lambda package, **kwargs: SimpleNamespace(
            clip_id=str(package.get("clip_id") or "clip_scene_0002_0002")
        ),
    )
    monkeypatch.setattr(
        media_workflow,
        "_authorized_plan",
        lambda *args, **kwargs: SimpleNamespace(plan_hash="p", estimated_max_usd=0),
    )
    import asyncio

    report = asyncio.run(
        media_workflow.run_clip_generation(
            project,
            handler=object(),
            require_spend=False,
            expected_authoring_revision=REV_A,
        )
    )
    assert report.rendered == []
    assert report.leftover == []
    assert report.failed
    assert not report.complete
    assert report.failed[0]["id"] == "clip_scene_0002_0002"
    assert "waiting_for_story_atom" in report.failed[0]["error"]


def test_unversioned_handoff_consume_uses_derived_fingerprint(tmp_path: Path) -> None:
    from pipeline.storyatom.consumption import (
        REVISION_SOURCE_PACKAGE_FINGERPRINT,
        consume_handoff,
    )
    from pipeline.storyatom.adapter import current_authoring_revision

    project, graph = _project(tmp_path)
    _write(graph, _manifest(_frame()))

    consumed = consume_handoff(project)
    authority = resolve_package_authority(project)

    assert consumed.available is True
    assert consumed.revision_source == REVISION_SOURCE_PACKAGE_FINGERPRINT
    assert consumed.authoring_revision == authority.authoring_revision
    assert consumed.authoring_revision.startswith("sha256:")
    assert consumed.clip_set_known is False
    assert current_authoring_revision(project) == consumed.authoring_revision
    assert current_authoring_revision(project) == authority.authoring_revision


def test_execute_accepts_derived_expected_revision_on_unversioned_handoff(
    tmp_path: Path,
) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_frame("frame_0001")))
    revision = resolve_package_authority(project).authoring_revision
    called = False

    async def generate(_name: str, _payload: object) -> object:
        nonlocal called
        called = True
        source = project / "provider.png"
        source.write_bytes(b"frame")
        return SimpleNamespace(image_path=source)

    import asyncio

    report = asyncio.run(
        execute_packages(
            project,
            generate=generate,
            kinds=["frame"],
            scope="short-film",
            expected_authoring_revision=revision,
        )
    )

    assert called is True
    assert report.failed == []
    assert report.rendered


def test_execute_generates_cast_variant_after_parent_in_same_run(
    tmp_path: Path,
) -> None:
    project, graph = _project(tmp_path)
    base = {
        "package_kind": "cast_base",
        "package_id": "pkg_cast_mei",
        "cast_id": "cast_mei",
        "source_mode": "generated",
        "provider_ready": True,
        "construction": {"genotype": "human", "color": "ink"},
    }
    variant = {
        "package_kind": "cast_variant",
        "package_id": "pkg_cast_mei_adult",
        "cast_id": "cast_mei",
        "parent_package_id": "pkg_cast_mei",
        "variant_kind": "age",
        "target_age_id": "age_mei_adult",
        "provider_ready": True,
        "delta": {"face": "adult"},
    }
    _write(graph, _manifest(base, variant))
    revision = resolve_package_authority(project).authoring_revision
    seen: list[str] = []

    async def generate(_name: str, payload: object) -> object:
        seen.append(str(getattr(payload, "cast_id", "")))
        path = project / f"{getattr(payload, 'cast_id', 'out')}.png"
        path.write_bytes(b"img")
        return SimpleNamespace(image_path=path)

    import asyncio

    report = asyncio.run(
        execute_packages(
            project,
            generate=generate,
            kinds=["cast_base", "cast_variant"],
            expected_authoring_revision=revision,
            include_graph_references=False,
        )
    )

    assert seen == ["cast_mei", "age_mei_adult"] or seen[0] == "cast_mei"
    assert "pkg_cast_mei" in report.completed
    assert "pkg_cast_mei_adult" in report.completed
    assert report.failed == []


def test_unversioned_cast_handoff_does_not_block_graph_frame_render(
    tmp_path: Path,
) -> None:
    from pipeline.media import workflow as media_workflow

    project, graph = _project(tmp_path)
    _write(
        graph,
        _manifest(
            {
                "package_kind": "cast_base",
                "package_id": "pkg_cast_mei",
                "cast_id": "cast_mei",
                "source_mode": "generated",
                "provider_ready": True,
                "construction": {"genotype": "human"},
            }
        ),
    )
    revision = resolve_package_authority(project).authoring_revision

    import asyncio

    try:
        report = asyncio.run(
            media_workflow.run_image_generation(
                project,
                handler=object(),
                require_spend=False,
                expected_authoring_revision=revision,
            )
        )
    except media_workflow.MediaWorkflowError as exc:
        assert "no frame packages" not in str(exc)
        return

    failed = " ".join(str(item) for item in report.failed)
    assert "no frame packages" not in failed


def test_pricing_failure_detail_keeps_legacy_revision_diagnosis() -> None:
    from pipeline.storyatom.packages import (
        PackageLegacyRevisionError,
        pricing_failure_detail,
    )

    payload = pricing_failure_detail(
        "references",
        PackageLegacyRevisionError(
            "package handoff has no authoring_revision; re-run Story Atom packaging"
        ),
    )

    assert payload["code"] == "package_revision_missing"
    assert payload["failureClass"] == "PackageLegacyRevisionError"
    assert "no authoring_revision" in payload["displayMessage"]
    assert "Re-run Story Atom packaging" in payload["recovery"]


def test_authoring_incomplete_handoff_cannot_price_references(tmp_path: Path) -> None:
    project, graph = _project(tmp_path)
    payload = _manifest(_frame(), revision=REV_A)
    payload["gaps"] = [{
        "kind": "authoring_incomplete",
        "where": "viewer_agent:main",
        "detail": "Viewer Agent did not finish",
    }]
    _write(graph, payload)
    (graph / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {"cid": "chr_0001"},
                    {"cid": "cast_ada"},
                    {"cid": "loc_shop"},
                ]
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(SpendAuthorizationError) as caught:
        build_spend_plan(None, "references", project_dir=project)

    payload_out = getattr(caught.value, "payload", None)
    assert isinstance(payload_out, dict)
    assert payload_out["code"] == "storyatom_package_incomplete"
    assert "authoring_incomplete" in payload_out["displayMessage"]

    from web.routes.media_spend import MediaSpendRouteDependencies, create_media_spend_router
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    async def _upload(_project_dir: Path, rel: str) -> dict[str, object]:
        return {"storage_object_path": str(rel)}

    app = FastAPI()
    app.include_router(
        create_media_spend_router(
            MediaSpendRouteDependencies(
                assert_project=lambda _project_id: project,
                current_actor_id=lambda: "00000000-0000-0000-0000-000000000001",
                get_persistence_bundle=lambda _client: None,
                get_http_client=lambda: None,
                sync_project_asset_if_needed=_upload,
            )
        )
    )
    response = TestClient(app).get(
        f"/api/projects/{project.name}/media-spend-plans/references"
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert isinstance(detail, dict)
    assert detail["code"] == "storyatom_package_incomplete"


def test_unversioned_video_v2_stays_on_the_v2_lane_with_derived_revision(
    tmp_path: Path,
) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_v2_clip()))

    authority = resolve_package_authority(project)
    assert authority.registry is not None
    assert authority.registry.execution_lane == "video_v2_package"
    assert authority.authoring_revision.startswith("sha256:")

    called = False

    async def generate(_name: str, _payload: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("unversioned Video v2 must not run without a job revision")

    import asyncio

    from pipeline.storyatom.packages.reader import PackageCurrentRevisionError

    with pytest.raises(PackageCurrentRevisionError, match="expected_authoring_revision"):
        asyncio.run(
            execute_packages(
                project,
                generate=generate,
                kinds=["clip"],
                scope="short-film",
            )
        )
    assert called is False


def test_expected_revision_mismatch_fails_before_provider_call(tmp_path: Path) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_frame(), revision=REV_A))
    called = False

    async def generate(_name: str, _payload: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("revision mismatch must stop before a provider call")

    async def run() -> None:
        with pytest.raises(PackageStaleError):
            await execute_packages(
                project,
                generate=generate,
                kinds=["frame"],
                scope="short-film",
                expected_authoring_revision=REV_A,
                current_authoring_revision=REV_B,
            )

    import asyncio

    asyncio.run(run())
    assert called is False


def test_expected_revision_rejects_unversioned_handoff_before_provider(
    tmp_path: Path,
) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_frame()))
    called = False

    async def generate(_name: str, _payload: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("an unversioned handoff cannot satisfy a revisioned job")

    import asyncio

    with pytest.raises(PackageStaleError):
        asyncio.run(
            execute_packages(
                project,
                generate=generate,
                kinds=["frame"],
                scope="short-film",
                expected_authoring_revision=REV_A,
                current_authoring_revision=REV_A,
            )
        )
    assert called is False


def test_alias_row_is_lookup_only_for_current_package_completion(tmp_path: Path) -> None:
    project, graph = _project(tmp_path)
    package = _frame()
    _write(graph, _manifest(package, revision=REV_A))
    registry = PackageRegistry.load(
        project,
        scope="short-film",
        current_authoring_revision=REV_A,
    )
    artifact = project / "video" / "clips" / "other.mp4"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"clip")
    state = empty_state()
    stamp_package_execution(
        state,
        "frame_0001",
        package_id="pkg_other_clip",
        package_kind="clip",
        input_authoring_revision=REV_A,
        current_authoring_revision=REV_A,
        input_package_hash=registry.get("frame_0001").package_hash,
        reference_binding_hash="not-the-frame-bindings",
        execution_lane=registry.execution_lane,
        artifact_alias_of="pkg_other_clip",
        status="complete",
        artifact=artifact.relative_to(project).as_posix(),
        video=True,
    )

    planned = plan_packages(project, registry, kinds=["frame"], state=state)

    assert planned[0].readiness != COMPLETE
    assert planned[0].production == {}
    state["artifacts"]["pkg_frame_0001"] = state["artifacts"].pop("frame_0001")
    collided = plan_packages(project, registry, kinds=["frame"], state=state)
    assert collided[0].readiness != COMPLETE
    assert collided[0].production == {}


def test_current_completion_requires_all_exact_fingerprints_and_durable_artifact(
    tmp_path: Path,
) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_frame(), revision=REV_A))
    registry = PackageRegistry.load(
        project,
        scope="short-film",
        current_authoring_revision=REV_A,
    )
    seed = plan_packages(project, registry, kinds=["frame"], state=empty_state())[0]
    artifact = project / "frames" / "composed" / "frame_0001.png"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"frame")
    state = empty_state()
    stamp_package_execution(
        state,
        seed.identity,
        package_id=seed.identity,
        package_kind=seed.kind,
        input_authoring_revision=REV_A,
        current_authoring_revision=REV_A,
        input_package_hash=seed.package_hash,
        reference_binding_hash=seed.bindings.digest,
        execution_lane=seed.execution_lane,
        status="complete",
        artifact=artifact.relative_to(project).as_posix(),
    )

    assert plan_packages(project, registry, kinds=["frame"], state=state)[0].readiness == COMPLETE
    state["artifacts"][seed.identity]["status"] = (
        "complete_with_dialogue_verification_warning"
    )
    assert plan_packages(project, registry, kinds=["frame"], state=state)[0].readiness == COMPLETE
    artifact.unlink()
    missing = plan_packages(project, registry, kinds=["frame"], state=state)[0]
    assert missing.readiness == "stale"
    assert missing.reason == "artifact_missing"
    artifact.write_bytes(b"frame")
    state["artifacts"][seed.identity]["input_authoring_revision"] = REV_B
    kept = plan_packages(project, registry, kinds=["frame"], state=state)[0]
    assert kept.readiness == COMPLETE
    assert kept.reason == "durable_artifact_outranks_later_authoring_revision"


def test_in_flight_row_from_another_revision_is_not_treated_as_settled(
    tmp_path: Path,
) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_frame(), revision=REV_A))
    registry = PackageRegistry.load(
        project,
        scope="short-film",
        current_authoring_revision=REV_A,
    )
    seed = plan_packages(project, registry, kinds=["frame"], state=empty_state())[0]
    state = empty_state()
    stamp_package_execution(
        state,
        seed.identity,
        package_id=seed.identity,
        package_kind=seed.kind,
        input_authoring_revision=REV_B,
        current_authoring_revision=REV_B,
        input_package_hash=seed.package_hash,
        reference_binding_hash=seed.bindings.digest,
        execution_lane=seed.execution_lane,
        status="queued",
    )

    planned = plan_packages(project, registry, kinds=["frame"], state=state)[0]

    assert planned.readiness == "stale"
    assert planned.reason == "in_flight_authoring_revision_changed"


def test_force_does_not_bypass_a_required_gate(tmp_path: Path) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_frame()))
    called = False

    async def generate(_name: str, _payload: object) -> object:
        nonlocal called
        called = True
        return SimpleNamespace(image_path=project / "provider.png")

    import asyncio

    revision = resolve_package_authority(project).authoring_revision
    report = asyncio.run(
        execute_packages(
            project,
            generate=generate,
            kinds=["frame"],
            scope="short-film",
            force=True,
            gate_required=True,
            expected_authoring_revision=revision,
            current_authoring_revision=revision,
        )
    )

    assert called is False
    assert report.blocked_ids == ["pkg_frame_0001"]


def test_waiting_package_does_not_reach_spend_authorization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.media import workflow

    project, graph = _project(tmp_path)
    blocked = _frame()
    blocked["reference_bindings"]["places"] = ["loc_missing"]
    _write(graph, _manifest(blocked, revision=REV_A))
    registry = PackageRegistry.load(
        project,
        scope="short-film",
        current_authoring_revision=REV_A,
    )
    authority = PackageAuthority(
        lane=registry.execution_lane,
        registry=registry,
        current_authoring_revision=REV_A,
    )

    def unexpected_authorization(*_args, **_kwargs):
        raise AssertionError("blocked packages must not mint a spend plan")

    monkeypatch.setattr(workflow, "_authorized_plan", unexpected_authorization)
    import asyncio

    report = asyncio.run(
        workflow._run_package_family(
            project,
            kind="frame",
            stage="frames",
            authority=authority,
            handler=object(),
            only=None,
            force=True,
            require_spend=True,
            grant=None,
            publish=None,
        )
    )

    assert report.failed[0]["id"] == "frame_0001"
    assert "waiting_for_reference" in report.failed[0]["error"]
    assert report.plan_hash == ""


def test_package_workflow_preserves_exact_executor_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pipeline.media import workflow
    from pipeline.storyatom.packages import execute as package_execute

    project, graph = _project(tmp_path)
    _write(graph, _manifest(_frame(), revision=REV_A))
    registry = PackageRegistry.load(
        project,
        scope="short-film",
        current_authoring_revision=REV_A,
    )
    authority = PackageAuthority(
        lane=registry.execution_lane,
        registry=registry,
        current_authoring_revision=REV_A,
    )

    monkeypatch.setattr(
        workflow,
        "_authorized_plan",
        lambda *_args, **_kwargs: SimpleNamespace(
            plan_hash="plan",
            estimated_max_usd=0.0,
        ),
    )

    async def failed_execution(*_args, **_kwargs):
        return SimpleNamespace(
            rendered=[],
            skipped=[],
            failed=["frame_0001"],
            item_errors={
                "frame_0001": (
                    "RuntimeError: XAIVideoError: xAI video submit failed "
                    "with HTTP 400: prompt is too long"
                )
            },
            planned=[],
            blocked_ids=[],
            notes=[],
            blocked=[],
        )

    monkeypatch.setattr(package_execute, "execute_packages", failed_execution)
    report = __import__("asyncio").run(
        workflow._run_package_family(
            project,
            kind="frame",
            stage="frames",
            authority=authority,
            handler=object(),
            only=None,
            force=False,
            require_spend=False,
            grant=None,
            publish=None,
        )
    )

    assert report.failed == [
        {
            "id": "frame_0001",
            "error": (
                "RuntimeError: XAIVideoError: xAI video submit failed "
                "with HTTP 400: prompt is too long"
            ),
        }
    ]


def test_provider_failure_message_preserves_typed_clip_error() -> None:
    from pipeline.storyatom.packages.execute import _provider_failure_message

    output = SimpleNamespace(
        video_path=None,
        error=(
            'XAIVideoError: xAI video submit failed with HTTP 400: '
            '{"error":"prompt exceeds maximum length"}'
        ),
        error_detail=None,
    )

    assert _provider_failure_message("clip", output) == (
        "clip provider returned no usable artifact: "
        "XAIVideoError: xAI video submit failed with HTTP 400: "
        '{"error":"prompt exceeds maximum length"}'
    )


def test_package_comic_page_uses_canonical_comic_pages_path(tmp_path: Path) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_page()))

    async def generate(_name: str, _payload: object) -> object:
        source = project / "provider-page.png"
        source.write_bytes(b"page")
        return SimpleNamespace(image_path=source, model_used="openai/gpt-image-2")

    import asyncio

    revision = resolve_package_authority(project).authoring_revision
    report = asyncio.run(
        execute_packages(
            project,
            generate=generate,
            kinds=["comic_page"],
            scope="short-film",
            expected_authoring_revision=revision,
            current_authoring_revision=revision,
        )
    )

    assert report.rendered == ["comic/pages/page_0001.png"]
    assert (project / report.rendered[0]).read_bytes() == b"page"


def test_revision_is_signed_into_plan_authorization_and_gate_binding(tmp_path: Path) -> None:
    common = {
        "project_id": "project",
        "stage": "frames",
        "authoring_hash": "authored",
        "items": ("frame:pkg_frame_0001",),
    }
    plan_a = finalize_spend_plan(**common, authoring_revision=REV_A)
    plan_b = finalize_spend_plan(**common, authoring_revision=REV_B)
    assert plan_a.plan_hash != plan_b.plan_hash

    record = authorize_spend_plan(
        tmp_path,
        plan_a,
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=plan_a.estimated_max_usd,
        idempotency_key="revision-a",
    )
    assert record["authoringRevision"] == REV_A
    assert authorization_database_row(record)["authoring_revision"] == REV_A

    record_gate_spend_approval(
        tmp_path,
        stage="frames",
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=max(plan_a.estimated_max_usd, plan_b.estimated_max_usd),
        gate="script",
        plan=plan_a,
    )
    with pytest.raises(SpendAuthorizationError, match="re-approve"):
        bind_spend_authorization_from_gate_approval(tmp_path, plan_b)


def test_unbound_first_run_voucher_binds_once_to_transition_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = finalize_spend_plan(
        project_id="project",
        stage="frames",
        authoring_hash=REV_B,
        authoring_revision=REV_B,
        items=("frame:pkg_frame_0001",),
    )
    record_gate_spend_approval(
        tmp_path,
        stage="frames",
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=plan.estimated_max_usd,
        gate="script",
        plan=None,
    )
    monkeypatch.setattr(
        "pipeline.storyatom.adapter.current_authoring_revision",
        lambda _project_dir: REV_B,
    )

    record = bind_spend_authorization_for_authoring_transition(
        tmp_path,
        plan,
        input_authoring_revision=REV_A,
        output_authoring_revision=REV_B,
    )

    assert record["authoringRevision"] == REV_B
    voucher = load_gate_spend_approval(tmp_path, "frames")
    assert voucher is not None
    assert voucher["authoringRevisionAtApproval"] == REV_B
    replay = bind_spend_authorization_for_authoring_transition(
        tmp_path,
        plan,
        input_authoring_revision=REV_A,
        output_authoring_revision=REV_B,
    )
    assert replay["authorizationId"] == record["authorizationId"]


def test_a_bound_clips_voucher_rolls_forward_to_transition_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan_a = finalize_spend_plan(
        project_id="project",
        stage="clips",
        authoring_hash=REV_A,
        authoring_revision=REV_A,
        items=("clip:clip_0001",),
    )
    plan_b = finalize_spend_plan(
        project_id="project",
        stage="clips",
        authoring_hash=REV_B,
        authoring_revision=REV_B,
        items=("clip:clip_0001", "clip:clip_0002"),
    )
    record_gate_spend_approval(
        tmp_path,
        stage="clips",
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=max(plan_a.estimated_max_usd, plan_b.estimated_max_usd),
        gate="video",
        plan=plan_a,
    )
    monkeypatch.setattr(
        "pipeline.storyatom.adapter.current_authoring_revision",
        lambda _project_dir: REV_B,
    )

    record = bind_spend_authorization_for_authoring_transition(
        tmp_path,
        plan_b,
        input_authoring_revision=REV_A,
        output_authoring_revision=REV_B,
    )

    assert record["authoringRevision"] == REV_B
    voucher = load_gate_spend_approval(tmp_path, "clips")
    assert voucher is not None
    assert voucher["authoringRevisionAtApproval"] == REV_B


def test_normal_authoring_gate_can_defer_revision_and_plan_authorization(
    tmp_path: Path,
) -> None:
    plan = finalize_spend_plan(
        project_id="project",
        stage="frames",
        authoring_hash=REV_A,
        authoring_revision=REV_A,
        items=("frame:pkg_frame_0001",),
    )

    bundle = authorize_spend_for_gate_approval(
        tmp_path,
        plan,
        actor_id="00000000-0000-0000-0000-000000000001",
        gate="script",
        defer_authoring_binding=True,
    )

    assert bundle["authorization"] is None
    assert bundle["plan"]["authoringRevision"] == REV_A
    assert bundle["gateApproval"]["planHashAtApproval"] == plan.plan_hash
    assert bundle["gateApproval"]["authoringRevisionAtApproval"] is None
    assert not (
        tmp_path
        / "reports"
        / "media_spend_authorizations"
        / f"frames_{plan.plan_hash}.json"
    ).exists()


def test_frame_execution_defers_a_single_unresolved_picture_surface(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One picture with no resolvable wardrobe state must not refuse the family.

    Live 2026-09-04 ("The Orchid and the Florist take 2", 48 frames): the
    compiler declared ``frame_surface_missing@frame_scene_0003_0007`` and marked
    that one package ``provider_ready: false``. Frame consumption refused the
    whole revision, so 0 of 48 frames rendered and the job ended
    ``media_partial_failure`` on the package itself. Reliability Contract
    rule 6: a non-renderable variant defers; it does not block its siblings.
    """
    from pipeline.media import workflow as media_workflow
    from pipeline.storyatom.packages import FRAME_CONSUME_ALLOWED_GAP_KINDS

    for kind in ("frame_surface_missing", "frame_surface_ambiguous", "frame_cast_age_missing"):
        assert kind in FRAME_CONSUME_ALLOWED_GAP_KINDS

    project, graph = _project(tmp_path)
    payload = _manifest(_frame(), revision=REV_A)
    payload["gaps"] = [
        {
            "kind": "frame_surface_missing",
            "where": "frame_scene_0003_0007",
            "detail": "cast_mei is manifested but no canonical wardrobe state resolves for this picture",
        }
    ]
    _write(graph, payload)
    observed: dict[str, object] = {}

    async def fake_run_package_family(project_dir, **kwargs):
        observed.update(kwargs)
        return media_workflow.WorkflowReport(kind="image_generation", stage="frames")

    monkeypatch.setattr(media_workflow, "_run_package_family", fake_run_package_family)

    import asyncio

    report = asyncio.run(
        media_workflow.run_image_generation(
            project,
            handler=object(),
            require_spend=False,
            expected_authoring_revision=REV_A,
        )
    )

    assert not report.failed
    assert observed["kind"] == "frame"
