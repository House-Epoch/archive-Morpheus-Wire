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
    finalize_spend_plan,
    load_gate_spend_approval,
    record_gate_spend_approval,
)
from pipeline.storyatom.packages import (
    HANDOFF_FORMAT,
    PackageAuthority,
    PackageLegacyRevisionError,
    PackageRegistry,
    PackageStaleError,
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
        "package_id": "pkg_clip_0001",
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


def test_store_backed_project_rejects_unversioned_handoff(tmp_path: Path) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_frame()))
    (graph.parent / "store.db").write_bytes(b"story-atom-store")

    with pytest.raises(PackageLegacyRevisionError, match="authoring_revision"):
        resolve_package_authority(project)


def test_unversioned_video_v2_never_enters_a_legacy_lane(tmp_path: Path) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_v2_clip()))

    with pytest.raises(PackageLegacyRevisionError, match="Video v2"):
        resolve_package_authority(project)

    called = False

    async def generate(_name: str, _payload: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("unversioned Video v2 must stop before provider work")

    import asyncio

    with pytest.raises(PackageLegacyRevisionError, match="Video v2"):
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
    artifact.unlink()
    missing = plan_packages(project, registry, kinds=["frame"], state=state)[0]
    assert missing.readiness == "stale"
    assert missing.reason == "artifact_missing"
    artifact.write_bytes(b"frame")
    state["artifacts"][seed.identity]["input_authoring_revision"] = REV_B
    stale = plan_packages(project, registry, kinds=["frame"], state=state)[0]
    assert stale.readiness == "stale"
    assert stale.reason == "authoring_revision_changed"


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

    report = asyncio.run(
        execute_packages(
            project,
            generate=generate,
            kinds=["frame"],
            scope="short-film",
            force=True,
            gate_required=True,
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


def test_package_comic_page_uses_canonical_comic_pages_path(tmp_path: Path) -> None:
    project, graph = _project(tmp_path)
    _write(graph, _manifest(_page()))

    async def generate(_name: str, _payload: object) -> object:
        source = project / "provider-page.png"
        source.write_bytes(b"page")
        return SimpleNamespace(image_path=source)

    import asyncio

    report = asyncio.run(
        execute_packages(
            project,
            generate=generate,
            kinds=["comic_page"],
            scope="short-film",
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
