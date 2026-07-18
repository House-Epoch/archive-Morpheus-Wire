"""Paid media is plan-bound, explicit, idempotent, and capped for canaries."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    authorize_spend_plan,
    build_spend_plan,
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


def test_media_spend_route_rejects_stale_hash_and_records_authorization(
    built_pipeline,
) -> None:
    app = FastAPI()
    app.include_router(
        create_media_spend_router(
            MediaSpendRouteDependencies(
                assert_project=lambda _project_id: built_pipeline.project_dir,
                current_actor_id=lambda: "00000000-0000-0000-0000-000000000001",
                get_persistence_bundle=lambda _client: None,
                get_http_client=lambda: None,
            )
        )
    )
    client = TestClient(app)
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
