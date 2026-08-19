"""Paid media is plan-bound, explicit, idempotent, and capped for canaries."""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.graph.v5.models import stamp_content_hash
from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    authorization_database_row,
    authorize_spend_plan,
    build_spend_plan,
    job_spend_ceiling_usd,
)
from web.routes.media_spend import MediaSpendRouteDependencies, create_media_spend_router

from tests.test_ensemble_media_runtime import _built_pipeline


@pytest.fixture(scope="module")
def built_pipeline(tmp_path_factory):
    return _built_pipeline(tmp_path_factory.mktemp("media-spend"))


def test_frame_plan_hash_ignores_generated_media_but_tracks_authored_beats(built_pipeline) -> None:
    graph = built_pipeline._graph()
    original = build_spend_plan(graph, "frames")

    media_only = graph.model_copy(deep=True)
    media_only.frames[0].image_artifact_id = "frames/composed/new-provider-output.png"
    assert build_spend_plan(media_only, "frames").plan_hash == original.plan_hash

    changed = graph.model_copy(deep=True)
    changed.beats[0].initial_action = changed.beats[0].initial_action + " Authored change."
    assert build_spend_plan(changed, "frames").plan_hash != original.plan_hash


def test_rendering_a_crowd_plate_does_not_reopen_an_approved_plan(built_pipeline) -> None:
    """The crowd base plate is generated media, so it must not move any hash.

    A crowd has no states to hold a reference, so the reference render stamps
    the plate on ``CastNode.base_reference_artifact_id`` -- inside ``cast``,
    which is an input to *every* paid stage. When it counted, rendering
    references silently invalidated the frames and clips authorizations the
    user had already given, and they were asked to approve the same authored
    content twice.
    """
    graph = built_pipeline._graph()
    assert graph.cast, "fixture must carry cast for this guard to mean anything"

    plated = graph.model_copy(deep=True)
    plated.cast[0].base_reference_artifact_id = "cast/composites/crowd_plate.png"

    for stage in ("references", "frames", "clips"):
        assert (
            build_spend_plan(plated, stage).plan_hash
            == build_spend_plan(graph, stage).plan_hash
        ), f"stamping a crowd plate reopened the approved {stage} plan"

    assert (
        stamp_content_hash(plated).authoring_hash
        == stamp_content_hash(graph).authoring_hash
    )


def test_cast_renders_are_priced_where_the_renderer_actually_finds_them() -> None:
    """Pricing must walk the same collection the renderer walks.

    `render_references` draws a base plate, a plate per named age, and
    every state under each age — reading `graph.ages[].states`. Pricing
    read `cast.states`,
    the flat legacy list, so on a graph whose states hang off the ages (where
    the model says they belong) the entire cast rendered as paid work that was
    never in the authorized plan. Measured on a one-cast project: 8 items
    priced, 13 rendered.
    """
    from pipeline.graph.v5.models import (
        CastAgeNode,
        CastNode,
        EntityState,
        NarrativeGraphV5,
        ProjectNode,
    )
    from pipeline.ensemble.spend import _expected

    graph = NarrativeGraphV5(
        project=ProjectNode(project_id="p", title="t"),
        cast=[CastNode(cast_id="cast_lira", name="Lira", age_ids=["age_adult"])],
        ages=[
            CastAgeNode(
                age_id="age_adult",
                cast_id="cast_lira",
                label="adult",
                states=[
                    EntityState(state_id="state_wet", age_id="age_adult", label="wet"),
                    EntityState(state_id="state_dry", age_id="age_adult", label="dry"),
                ],
            )
        ],
    )

    priced = _expected(graph, "references", multi_frame_r2v_verified=False)

    assert "cast:cast_lira:base" in priced, "the base plate is rendered and must be priced"
    assert "cast:cast_lira:age_adult:age" not in priced, (
        "a lone age is the base — do not price a second age-change plate"
    )
    assert "cast:cast_lira:age_adult:state_wet" in priced
    assert "cast:cast_lira:age_adult:state_dry" in priced
    # Nothing is priced twice — a state reachable both flat and via its age is
    # one render, so it is one line on the bill.
    assert len(priced) == len(set(priced))


def test_job_hold_ceiling_uses_the_full_media_plan(built_pipeline) -> None:
    graph = built_pipeline._graph()
    expected = build_spend_plan(graph, "frames").estimated_max_usd
    assert job_spend_ceiling_usd(graph, "frame_generation") == expected
    assert job_spend_ceiling_usd(graph, "script_generation") == 0


def test_authorization_rejects_underfunding_and_is_plan_idempotent(
    built_pipeline, tmp_path: Path
) -> None:
    plan = build_spend_plan(built_pipeline._graph(), "frames")
    with pytest.raises(SpendAuthorizationError, match="below the plan maximum"):
        authorize_spend_plan(
            tmp_path,
            plan,
            actor_id="00000000-0000-0000-0000-000000000001",
            max_usd=plan.estimated_max_usd - 0.01,
            idempotency_key="underfunded",
        )

    first = authorize_spend_plan(
        tmp_path,
        plan,
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=plan.estimated_max_usd,
        idempotency_key="approve-once",
    )
    replay = authorize_spend_plan(
        tmp_path,
        plan,
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=plan.estimated_max_usd,
        idempotency_key="new-client-retry-key",
    )
    assert replay["authorizationId"] == first["authorizationId"]


def test_gate_step_approval_is_spend_approval_and_rebinds_within_ceiling(
    built_pipeline, tmp_path: Path
) -> None:
    """Approving the pipeline step authorizes spend; plan drift rebinds under ceiling."""
    from pipeline.ensemble.spend import (
        authorize_spend_for_gate_approval,
        require_spend_authorization,
    )

    graph = built_pipeline._graph()
    plan = build_spend_plan(graph, "references")
    result = authorize_spend_for_gate_approval(
        tmp_path,
        plan,
        actor_id="00000000-0000-0000-0000-000000000001",
        gate="skeleton",
        buffer_multiplier=1.5,
    )
    assert result["gateApproval"]["status"] == "authorized"
    assert result["authorization"]["status"] == "authorized"
    assert float(result["gateApproval"]["authorizedMaxUsd"]) >= plan.estimated_max_usd
    audit_row = authorization_database_row(result)
    assert audit_row["id"] == result["authorization"]["authorizationId"]
    assert audit_row["project_id"] == result["authorization"]["projectId"]
    assert audit_row["stage"] == "references"

    # Exact plan still passes.
    assert require_spend_authorization(tmp_path, plan)["planHash"] == plan.plan_hash

    # Simulate Stage-2 preproduction enriching locations (new plan hash) within
    # the gate-approved ceiling — worker must re-bind rather than hard-fail.
    grown = graph.model_copy(deep=True)
    if grown.locations:
        loc = grown.locations[0]
        grown.locations[0] = loc.model_copy(
            update={"description": (loc.description or "") + " Spatially enriched."}
        )
    grown_plan = build_spend_plan(grown, "references")
    if grown_plan.plan_hash == plan.plan_hash:
        # Force a different authoring payload if description did not move hash.
        grown.project = grown.project.model_copy(
            update={"title": (grown.project.title or "Project") + " v2"}
        )
        grown_plan = build_spend_plan(grown, "references")
    assert grown_plan.plan_hash != plan.plan_hash
    rebound = require_spend_authorization(tmp_path, grown_plan)
    assert rebound["planHash"] == grown_plan.plan_hash
    assert float(rebound["authorizedMaxUsd"]) >= grown_plan.estimated_max_usd


def test_gate_approval_auto_raises_ceiling_when_plan_grows_past_it(
    built_pipeline, tmp_path: Path
) -> None:
    """Post-approval authoring drift beyond the priced ceiling must not strand
    the project: consent was given at the gate, so the bound authorization
    re-records at the real (higher) plan cost instead of hard-failing.

    Reproduces the live 2026-07-24 failure: ``frames media plan $85.50 exceeds
    the $84.00 maximum authorized`` — the frames plan grew after the script
    gate priced provisional beat slots.
    """
    from pipeline.ensemble.spend import (
        bind_spend_authorization_from_gate_approval,
        record_gate_spend_approval,
    )

    plan = build_spend_plan(built_pipeline._graph(), "frames")
    # Simulate the script-gate voucher priced below the eventual plan (frames
    # buffer is 1.0, so real multi-frame authoring easily overruns it).
    low_ceiling = round(plan.estimated_max_usd / 2, 6)
    record_gate_spend_approval(
        tmp_path,
        stage="frames",
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=low_ceiling,
        gate="script",
    )

    rebound = bind_spend_authorization_from_gate_approval(tmp_path, plan)
    assert rebound["planHash"] == plan.plan_hash
    assert float(rebound["authorizedMaxUsd"]) >= plan.estimated_max_usd


def test_gate_approval_hard_ceiling_still_blocks_when_opted_in(
    built_pipeline, tmp_path: Path, monkeypatch
) -> None:
    """A budget-locked run can opt back into the hard ceiling per stage."""
    from pipeline.ensemble.spend import (
        bind_spend_authorization_from_gate_approval,
        record_gate_spend_approval,
    )

    monkeypatch.setenv("MORPHEUSWIRE_FRAMES_SPEND_HARD_CEILING", "1")
    plan = build_spend_plan(built_pipeline._graph(), "frames")
    record_gate_spend_approval(
        tmp_path,
        stage="frames",
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=round(plan.estimated_max_usd / 2, 6),
        gate="script",
    )
    with pytest.raises(SpendAuthorizationError, match="maximum authorized"):
        bind_spend_authorization_from_gate_approval(tmp_path, plan)


def test_canary_aggregate_has_hard_ceiling(built_pipeline, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_CANARY_RUN", "1")
    references = build_spend_plan(built_pipeline._graph(), "references")
    frames = build_spend_plan(built_pipeline._graph(), "frames")
    cap = references.estimated_max_usd + frames.estimated_max_usd - 0.01
    monkeypatch.setenv("MORPHEUSWIRE_CANARY_MAX_USD", str(cap))
    authorize_spend_plan(
        tmp_path,
        references,
        actor_id="00000000-0000-0000-0000-000000000001",
        max_usd=references.estimated_max_usd,
        idempotency_key="canary-references",
    )
    with pytest.raises(SpendAuthorizationError, match="hard ceiling"):
        authorize_spend_plan(
            tmp_path,
            frames,
            actor_id="00000000-0000-0000-0000-000000000001",
            max_usd=frames.estimated_max_usd,
            idempotency_key="canary-frames",
        )


def test_real_runtime_never_constructs_provider_without_authorization(
    built_pipeline, monkeypatch
) -> None:
    import pipeline.ensemble.media_runtime as media_runtime

    called = False

    def forbidden_handler(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("provider handler must not be constructed")

    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "1")
    monkeypatch.setattr(media_runtime, "get_handler", forbidden_handler)
    runtime = EnsembleMediaRuntime(built_pipeline)
    with pytest.raises(SpendAuthorizationError, match="awaits explicit"):
        asyncio.run(runtime.render_frames())
    assert called is False


def test_legacy_restyle_runtime_never_constructs_provider_without_authorization(
    built_pipeline, monkeypatch
) -> None:
    import pipeline.ensemble.media_runtime as media_runtime

    still = Path(built_pipeline.project_dir) / "frames" / "composed" / "restyle_guard.png"
    still.parent.mkdir(parents=True, exist_ok=True)
    still.write_bytes(b"before")
    called = False

    def forbidden_handler(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("restyle provider handler must not be constructed")

    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "1")
    monkeypatch.setattr(media_runtime, "get_handler", forbidden_handler)
    runtime = EnsembleMediaRuntime(built_pipeline)

    with pytest.raises(SpendAuthorizationError, match="awaits explicit"):
        asyncio.run(runtime.restyle_media())

    assert called is False


def test_generic_v5_spend_planner_never_prices_clips_as_restyle(
    built_pipeline,
) -> None:
    """Restyle inventory belongs to the package-native production overlay."""
    graph = built_pipeline._graph()
    assert graph.beats, "fixture must contain clips for the fallthrough guard"

    with pytest.raises(SpendAuthorizationError, match="restyle plan has no payable items"):
        build_spend_plan(graph, "restyle")


async def _stub_upload(_project_dir: Path, rel: str | Path) -> dict[str, object]:
    """Stands in for a successful publish; the route requires a publisher."""
    return {"storage_object_path": str(rel)}


def _spend_route_client(project_dir: Path) -> TestClient:
    app = FastAPI()
    app.include_router(
        create_media_spend_router(
            MediaSpendRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                current_actor_id=lambda: "00000000-0000-0000-0000-000000000001",
                get_persistence_bundle=lambda _client: None,
                get_http_client=lambda: None,
                sync_project_asset_if_needed=_stub_upload,
            )
        )
    )
    return TestClient(app)


def test_media_spend_route_rejects_stale_hash_and_records_authorization(
    built_pipeline,
) -> None:
    client = _spend_route_client(built_pipeline.project_dir)
    response = client.get(
        f"/api/projects/{built_pipeline.project_dir.name}/media-spend-plans/frames"
    )
    assert response.status_code == 200
    plan = response.json()["plan"]

    stale = client.post(
        f"/api/projects/{built_pipeline.project_dir.name}/media-spend-authorizations",
        headers={"Idempotency-Key": "stale-plan"},
        json={"stage": "frames", "planHash": "0" * 64, "maxUsd": 10},
    )
    assert stale.status_code == 409

    authorized = client.post(
        f"/api/projects/{built_pipeline.project_dir.name}/media-spend-authorizations",
        headers={"Idempotency-Key": "current-plan"},
        json={
            "stage": "frames",
            "planHash": plan["planHash"],
            "maxUsd": plan["estimatedMaxUsd"],
        },
    )
    assert authorized.status_code == 200
    assert authorized.json()["authorization"]["status"] == "authorized"


def test_media_spend_plan_route_reports_no_spend_for_comic_only_clips(
    built_pipeline, tmp_path: Path
) -> None:
    """Comic-only timeline approval consumes this exact {plan: null,
    spendRequired: false} shape in WorkflowAPI.approve and must skip
    spend authorization entirely (nothing payable, not a conflict)."""
    from pipeline.graph.v5.models import NarrativeGraphV5, stamp_content_hash

    project_dir = tmp_path / "comic_only"
    shutil.copytree(built_pipeline.project_dir, project_dir)
    config_path = project_dir / "source_files" / "onboarding_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["projectScope"] = "comic"
    config["projectScopes"] = ["comic"]
    config_path.write_text(json.dumps(config), encoding="utf-8")
    graph_path = project_dir / "graph" / "narrative_graph.v5.json"
    graph = NarrativeGraphV5.model_validate_json(graph_path.read_text(encoding="utf-8"))
    comic = stamp_content_hash(
        graph.model_copy(update={"project": graph.project.model_copy(update={"scope": "comic"})})
    )
    graph_path.write_text(comic.model_dump_json(indent=2) + "\n", encoding="utf-8")

    client = _spend_route_client(project_dir)
    response = client.get(f"/api/projects/{project_dir.name}/media-spend-plans/clips")

    assert response.status_code == 200
    assert response.json() == {"plan": None, "spendRequired": False}


def test_media_spend_plan_route_prices_and_authorizes_dirty_scope(
    built_pipeline, tmp_path: Path
) -> None:
    from pipeline.graph.v5.invalidation import record_graph_dirty

    project_dir = tmp_path / "dirty_scope"
    shutil.copytree(built_pipeline.project_dir, project_dir)
    client = _spend_route_client(project_dir)

    # Without dirty records (and no legacy rows) a dirtyOnly plan request
    # reports nothing to render instead of pricing the full stage.
    clean = client.get(
        f"/api/projects/{project_dir.name}/media-spend-plans/references",
        params={"dirty_only": "true"},
    )
    assert clean.status_code == 200
    assert clean.json() == {"plan": None, "spendRequired": False}

    assert record_graph_dirty(
        project_dir, kind="entity", target_id="cast_mara", reason="edit"
    )
    scoped = client.get(
        f"/api/projects/{project_dir.name}/media-spend-plans/references",
        params={"dirty_only": "true"},
    )
    full = client.get(f"/api/projects/{project_dir.name}/media-spend-plans/references")
    assert scoped.status_code == 200 and full.status_code == 200
    scoped_plan = scoped.json()["plan"]
    full_plan = full.json()["plan"]
    # The scoped plan prices only the dirty entity's items.
    assert scoped_plan["expectedItems"]
    assert all(":cast_mara:" in item or item.endswith(":cast_mara") for item in scoped_plan["expectedItems"])
    assert set(scoped_plan["expectedItems"]) < set(full_plan["expectedItems"])
    assert scoped_plan["estimatedMaxUsd"] < full_plan["estimatedMaxUsd"]

    # The operator can authorize exactly the scoped plan the runtime demands.
    authorized = client.post(
        f"/api/projects/{project_dir.name}/media-spend-authorizations",
        headers={"Idempotency-Key": "dirty-references"},
        json={
            "stage": "references",
            "planHash": scoped_plan["planHash"],
            "maxUsd": scoped_plan["estimatedMaxUsd"],
            "dirtyOnly": True,
        },
    )
    assert authorized.status_code == 200
    assert authorized.json()["authorization"]["planHash"] == scoped_plan["planHash"]


def _film_project_with_empty_timeline(built_pipeline, tmp_path: Path) -> Path:
    """Copy the built film project and clear every beat's curated frames."""
    from pipeline.graph.v5.models import NarrativeGraphV5, stamp_content_hash

    project_dir = tmp_path / "film_empty_timeline"
    shutil.copytree(built_pipeline.project_dir, project_dir)
    graph_path = project_dir / "graph" / "narrative_graph.v5.json"
    graph = NarrativeGraphV5.model_validate_json(graph_path.read_text(encoding="utf-8"))
    for beat in graph.beats:
        beat.timeline_slot.frames = []
        beat.timeline_slot.frame_ids = []
    graph_path.write_text(
        stamp_content_hash(graph).model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    return project_dir


def test_media_spend_plan_route_conflicts_for_video_scope_with_empty_clip_selection(
    built_pipeline, tmp_path: Path
) -> None:
    """The clips skip is SCOPE-based, never emptiness-based: a film project
    whose beats have no curated timeline frames is a 409 conflict at the plan
    route, not the comic-only {plan: null, spendRequired: false} skip."""
    project_dir = _film_project_with_empty_timeline(built_pipeline, tmp_path)

    client = _spend_route_client(project_dir)
    response = client.get(f"/api/projects/{project_dir.name}/media-spend-plans/clips")

    assert response.status_code == 409
    assert "no payable items" in response.json()["detail"]


def test_timeline_gate_conflicts_for_empty_film_clip_plan_without_recording_approval(
    built_pipeline, tmp_path: Path, monkeypatch
) -> None:
    """An active video-render scope with an empty clip selection must 409 at
    the timeline gate BEFORE the approval is recorded — the gate must never
    treat a broken (frameless) film plan as the comic-only spend skip."""
    from fastapi import HTTPException

    import web.sidecar_app as server

    project_dir = _film_project_with_empty_timeline(built_pipeline, tmp_path)
    recorded: list[str] = []
    monkeypatch.setattr(server, "_assert_project", lambda _project_id: project_dir)
    monkeypatch.setattr(server, "_workspace_state", lambda: {})
    monkeypatch.setattr(
        server,
        "_apply_gate_approval",
        lambda _state, gate: recorded.append(gate) or {},
    )

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(server._continue_workflow_gate(project_dir.name, "timeline"))

    assert excinfo.value.status_code == 409
    assert "no payable items" in str(excinfo.value.detail)
    assert recorded == []


def test_clips_spend_plan_prices_authored_frames_before_wave9_packages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Timeline approval happens before wave 9 writes clip packages.

    Live orchids gambit short (2026-08-16): stage-4 generation packages made
    ``packages_available`` true, so the clips planner priced only clip
    packages, found none, and the timeline gate 409'd with an empty plan.
    """
    from types import SimpleNamespace

    from pipeline.ensemble import spend
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    project = tmp_path / "orchids_short"
    source = project / "source_files"
    source.mkdir(parents=True)
    (source / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "short_story", "projectScopes": ["short_story"]}),
        encoding="utf-8",
    )
    graph = project / "story_atom" / "handoff" / "graph"
    graph.mkdir(parents=True)
    (graph / "generation_packages.short-film.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "families": ["frame"],
                "package_count": 1,
                "gaps": [],
                "packages": [
                    {
                        "package_kind": "frame",
                        "frame_id": "frame_scene_0004_0011",
                        "provider_ready": True,
                        "prompt": "Mei at the sill.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    class Graph:
        ready = True
        project_dir = project

        def authoring_hash(self, _stage: str) -> str:
            return "frames-only"

        def pictures(self, kinds=None):
            return [SimpleNamespace(cid="frame_scene_0004_0011", video_prompt="")]

        def frames(self):
            return [SimpleNamespace(cid="frame_scene_0004_0011", video_prompt="")]

    monkeypatch.setattr(spend, "_open_story_atom_for_spend", lambda *_args, **_kwargs: Graph())

    plan = build_spend_plan(None, "clips", project_dir=project)

    # `clip_ceiling:`, not `clip:`. Before wave 9 the cut does not exist, so
    # this is a solvency ceiling for the gate rather than the clip set -- one
    # entry per frame, which OVER-counts by the packing ratio because a clip
    # consumes several frames. The distinct prefix stops anything downstream
    # reading these as `clip_id`s, which is how "30 clips" for 30 frames reached
    # the UI and sized an 823-credit hold on live `Brandon`.
    assert plan.expected_items == ("clip_ceiling:frame_scene_0004_0011",)
    assert not any(item.startswith("clip:") for item in plan.expected_items)
    assert plan.estimated_max_usd > 0


def test_frames_price_from_graph_when_package_handoff_is_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Script approval must not 409 when the web pod hashes a drifted revision.

    Live 2026-08-18: script finished, recovery listed 4 frames, and Continue
    died with PackageStaleError because the handoff was 2648… while the web
    pod's ``storyatom revision`` was ed58….
    """
    from types import SimpleNamespace

    from pipeline.ensemble import spend
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    project = tmp_path / "e2e_verify"
    source = project / "source_files"
    source.mkdir(parents=True)
    (source / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "short_story", "projectScopes": ["short_story"]}),
        encoding="utf-8",
    )
    graph = project / "story_atom" / "handoff" / "graph"
    graph.mkdir(parents=True)
    (graph / "generation_packages.short-film.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "authoring_revision": (
                    "sha256:2648fdb685b425167098d099505799288327a5d7791ffe86708127d81e29e737"
                ),
                "families": ["frame"],
                "package_count": 1,
                "gaps": [],
                "packages": [
                    {
                        "package_kind": "frame",
                        "frame_id": "frame_scene_0001_0001",
                        "provider_ready": True,
                        "prompt": "The courier waits.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    class Graph:
        ready = True
        project_dir = project

        def authoring_hash(self, _stage: str) -> str:
            return "a" * 64

        def frames(self):
            return [SimpleNamespace(cid="frame_scene_0001_0001", video_prompt="")]

        def beats(self):
            return [{"cid": "beat_0001"}]

    monkeypatch.setattr(spend, "_open_story_atom_for_spend", lambda *_args, **_kwargs: Graph())
    monkeypatch.setattr(
        "pipeline.storyatom.adapter.current_authoring_revision",
        lambda *_args, **_kwargs: (
            "sha256:ed58237dbdf7a09e11438d521dcc8a72fc9646c8bbf2efc24614ceeebb81747b"
        ),
    )

    plan = build_spend_plan(None, "frames", project_dir=project)

    assert plan.expected_items
    assert any(item.startswith("frame:") or item.startswith("beat_frame:") for item in plan.expected_items)
    assert plan.estimated_max_usd > 0


def test_frames_price_current_packages_before_later_clip_plans_exist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A frame-stage revision may truthfully declare future clip gaps."""
    from types import SimpleNamespace

    from pipeline.ensemble import spend
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    project = tmp_path / "progressive_frame_handoff"
    source = project / "source_files"
    source.mkdir(parents=True)
    (source / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "short_story", "projectScopes": ["short_story"]}),
        encoding="utf-8",
    )
    graph = project / "story_atom" / "handoff" / "graph"
    graph.mkdir(parents=True)
    revision = "sha256:" + "c" * 64
    (graph / "generation_packages.short-film.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "authoring_revision": revision,
                "families": ["frame"],
                "package_count": 1,
                "gaps": [
                    {
                        "kind": "clip_plan_missing",
                        "where": "scene_0001",
                    }
                ],
                "packages": [
                    {
                        "package_kind": "frame",
                        "frame_id": "frame_scene_0001_0001",
                        "provider_ready": True,
                        "prompt": "The singer reaches the microphone.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    class Graph:
        ready = True
        project_dir = project

        def authoring_hash(self, _stage: str) -> str:
            return "d" * 64

        def frames(self):
            return [SimpleNamespace(cid="frame_scene_0001_0001", video_prompt="")]

        def beats(self):
            return [SimpleNamespace(cid="beat_0001")]

    monkeypatch.setattr(spend, "_open_story_atom_for_spend", lambda *_a, **_k: Graph())

    plan = build_spend_plan(None, "frames", project_dir=project)

    assert plan.authoring_revision == revision
    assert plan.expected_items == ("frame:frame_scene_0001_0001",)


def test_job_ceiling_prices_frames_when_package_handoff_is_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from pipeline.media.items import job_ceiling_usd
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    project = tmp_path / "e2e_verify"
    source = project / "source_files"
    source.mkdir(parents=True)
    (source / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "short_story", "projectScopes": ["short_story"]}),
        encoding="utf-8",
    )
    graph = project / "story_atom" / "handoff" / "graph"
    graph.mkdir(parents=True)
    (graph / "generation_packages.short-film.json").write_text(
        json.dumps(
            {
                "format": HANDOFF_FORMAT,
                "authoring_revision": (
                    "sha256:2648fdb685b425167098d099505799288327a5d7791ffe86708127d81e29e737"
                ),
                "families": ["frame"],
                "package_count": 1,
                "gaps": [],
                "packages": [
                    {
                        "package_kind": "frame",
                        "frame_id": "frame_scene_0001_0001",
                        "provider_ready": True,
                        "prompt": "The courier waits.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    class Graph:
        ready = True
        project_dir = project

        def authoring_hash(self, _stage: str) -> str:
            return "a" * 64

        def frames(self):
            return [SimpleNamespace(cid="frame_scene_0001_0001", video_prompt="")]

        def beats(self):
            return [{"cid": "beat_0001"}]

        def pages(self):
            return []

    monkeypatch.setattr(
        "pipeline.storyatom.adapter.current_authoring_revision",
        lambda *_args, **_kwargs: (
            "sha256:ed58237dbdf7a09e11438d521dcc8a72fc9646c8bbf2efc24614ceeebb81747b"
        ),
    )

    ceiling = job_ceiling_usd(Graph(), project, "frame_generation")
    assert ceiling is not None
    assert ceiling > 0


# --- durable spend records (live incident 2026-07-27) ------------------------
#
# frame_generation failed four times with SpendAuthorizationError on three
# different plan hashes and rendered zero frames. The stage prices provisional
# beat slots at approval time and then authors frames inside the same job, so
# the plan hash always moves and the rebind voucher is the only thing that can
# authorize the real plan. Every Retry minted an authorization with no voucher,
# and nothing published either record to Storage.


def _recording_route_client(
    project_dir: Path, *, fail_on: str = "", none_on: str = "", uploader: object = ...
) -> tuple[TestClient, list[str]]:
    uploaded: list[str] = []

    async def _upload(_project_dir: Path, rel: str | Path) -> dict[str, object] | None:
        rel_text = str(rel)
        if fail_on and fail_on in rel_text:
            raise RuntimeError("storage unavailable")
        if none_on and none_on in rel_text:
            # Exactly what the production helper does on ANY upload error:
            # it logs and returns None rather than raising.
            return None
        uploaded.append(rel_text)
        return {"storage_object_path": rel_text}

    app = FastAPI()
    app.include_router(
        create_media_spend_router(
            MediaSpendRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                current_actor_id=lambda: "00000000-0000-0000-0000-000000000001",
                get_persistence_bundle=lambda _client: None,
                get_http_client=lambda: None,
                sync_project_asset_if_needed=(_upload if uploader is ... else uploader),
            )
        )
    )
    return TestClient(app), uploaded


def _authorize_current_frames_plan(client: TestClient, project_dir: Path, key: str):
    plan = client.get(
        f"/api/projects/{project_dir.name}/media-spend-plans/frames"
    ).json()["plan"]
    return client.post(
        f"/api/projects/{project_dir.name}/media-spend-authorizations",
        headers={"Idempotency-Key": key},
        json={
            "stage": "frames",
            "planHash": plan["planHash"],
            "maxUsd": plan["estimatedMaxUsd"],
        },
    )


def test_authorize_route_writes_a_rebindable_voucher(built_pipeline) -> None:
    """Without this the plan-hash drift after frame authoring is unauthorizable."""
    from pipeline.ensemble.spend import gate_approval_rel_path, load_gate_spend_approval

    project_dir = built_pipeline.project_dir
    client, _ = _recording_route_client(project_dir)

    # `built_pipeline` is shared, and the gate-approval tests above may have
    # left a voucher behind. Clear it so this asserts what THIS route wrote.
    (project_dir / gate_approval_rel_path("frames")).unlink(missing_ok=True)
    assert load_gate_spend_approval(project_dir, "frames") is None

    assert _authorize_current_frames_plan(client, project_dir, "k1").status_code == 200

    voucher = load_gate_spend_approval(project_dir, "frames")
    assert voucher is not None
    assert voucher["status"] == "authorized"
    assert voucher["stage"] == "frames"
    # Provenance says which surface recorded the consent.
    assert voucher["gate"] == "media_spend_authorization"


def test_authorize_route_publishes_both_spend_records(built_pipeline) -> None:
    """Storage is the worker's only source of truth; local disk is ephemeral."""
    project_dir = built_pipeline.project_dir
    client, uploaded = _recording_route_client(project_dir)

    assert _authorize_current_frames_plan(client, project_dir, "k2").status_code == 200

    assert "reports/media_spend_gate_approvals/frames.json" in uploaded
    assert any(
        rel.startswith("reports/media_spend_authorizations/frames_") for rel in uploaded
    )


def test_authorize_route_fails_loudly_when_the_voucher_cannot_be_published(
    built_pipeline,
) -> None:
    """A 200 with an unpublished voucher is the exact state that burned four
    minutes of authoring per attempt before dying at the render."""
    project_dir = built_pipeline.project_dir
    client, _ = _recording_route_client(project_dir, fail_on="media_spend_gate_approvals")

    response = _authorize_current_frames_plan(client, project_dir, "k3")

    assert response.status_code == 503
    assert "no provider call was started" in response.json()["detail"]


def test_spend_records_are_essential_uploads() -> None:
    """`reports/` is non-essential wholesale; spend control state must not be.

    A swallowed voucher upload let sync_project_tree report success while the
    paid stage was left unrenderable.
    """
    from persistence.assets.core import is_nonessential_sync_rel

    assert not is_nonessential_sync_rel("reports/media_spend_gate_approvals/frames.json")
    assert not is_nonessential_sync_rel(
        "reports/media_spend_authorizations/frames_" + "a" * 64 + ".json"
    )
    # The rest of reports/ keeps its non-essential treatment.
    assert is_nonessential_sync_rel("reports/agent_outputs/whatever.json")


def test_authorize_route_503s_when_the_upload_returns_none(built_pipeline) -> None:
    """The production uploader NEVER raises -- it logs and returns None.

    Guarding only on an exception made the durability check dead code, so the
    endpoint answered 200 while the voucher never reached Storage. That is the
    precise state this PR exists to prevent.
    """
    project_dir = built_pipeline.project_dir
    client, _ = _recording_route_client(project_dir, none_on="media_spend_gate_approvals")

    response = _authorize_current_frames_plan(client, project_dir, "k4")

    assert response.status_code == 503
    assert "no provider call was started" in response.json()["detail"]
