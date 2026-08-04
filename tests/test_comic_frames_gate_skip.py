"""A comic must be able to leave its script gate, which needs no frame spend.

The media-spend route skips plan construction for stages a scope does not
render -- `clips` for a mix with no video deliverable, `pages` for a mix with no
comic. The third case was missing: `frames`.

A comic draws each page whole from its authored panel prose (Story Atom's
`pages` phase replaced beats and frames for the scope), so `FRAME_RENDER_SCOPES`
excludes it and `spend._expected` returns `()` for the stage. `build_spend_plan`
turns an empty item set into `SpendAuthorizationError("frames plan has no
payable items")`, this route into a 409, and the Studio into a failed Accept.

Live on 2026-08-04: `Scope Validate Comic 0804` sat at Script Approval and every
click of Accept logged

    Failed checkpoint action accept: Error: frames plan has no payable items

with no server-side error event to find it by -- a 409 is a refusal, not a
fault. The comic could never advance to drawing its pages.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline.graph.v5.models import NarrativeGraphV5
from web.routes.media_spend import MediaSpendRouteDependencies, create_media_spend_router


FIXTURE = (
    Path(__file__).resolve().parent / "fixtures" / "graph_v5" / "smoke_project_graph.v5.json"
)


async def _stub_upload(_project_dir: Path, rel: str | Path) -> dict[str, str]:
    return {"storage_object_path": str(rel)}


def _project(tmp_path: Path, scope: str) -> Path:
    graph = NarrativeGraphV5.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
    graph = graph.model_copy(
        update={"project": graph.project.model_copy(update={"scope": scope})}
    )
    (tmp_path / "graph").mkdir(parents=True, exist_ok=True)
    (tmp_path / "graph" / "narrative_graph.v5.json").write_text(
        graph.model_dump_json(), encoding="utf-8"
    )
    (tmp_path / "source_files").mkdir(parents=True, exist_ok=True)
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectScope": scope, "projectScopes": [scope]}), encoding="utf-8"
    )
    return tmp_path


def _client(project_dir: Path) -> TestClient:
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


def _frames_plan(project_dir: Path):
    return _client(project_dir).get("/api/projects/p/media-spend-plans/frames")


def test_building_a_comic_frames_plan_really_does_raise(tmp_path: Path) -> None:
    # The precondition the route must skip around. Without this, the test below
    # could pass for the wrong reason.
    from pipeline.ensemble.spend import SpendAuthorizationError, build_spend_plan

    project_dir = _project(tmp_path, "comic")
    graph = NarrativeGraphV5.model_validate_json(
        (project_dir / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")
    )
    with pytest.raises(SpendAuthorizationError, match="frames plan has no payable items"):
        build_spend_plan(graph, "frames", project_dir=project_dir)


def test_a_comic_needs_no_frame_spend_and_is_not_refused(tmp_path: Path) -> None:
    response = _frames_plan(_project(tmp_path, "comic"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["spendRequired"] is False
    assert body["plan"] is None


@pytest.mark.parametrize("scope", ["film", "short_story", "trailer"])
def test_a_scope_that_renders_frames_still_gets_a_plan(tmp_path: Path, scope: str) -> None:
    # The skip must be narrow: every frame-rendering scope keeps being priced,
    # and an active frame scope with nothing to price still 409s rather than
    # silently authorizing nothing.
    response = _frames_plan(_project(tmp_path, scope))
    assert response.status_code in (200, 409), response.text
    if response.status_code == 200:
        body = response.json()
        assert body["spendRequired"] is True
        assert body["plan"]["stage"] == "frames"


def test_the_comic_skip_does_not_leak_into_its_own_page_spend(tmp_path: Path) -> None:
    # Pages are what a comic actually pays for; skipping frames must not skip
    # the stage that renders the deliverable.
    project_dir = _project(tmp_path, "comic")
    response = _client(project_dir).get("/api/projects/p/media-spend-plans/pages")
    assert response.status_code in (200, 409), response.text
    if response.status_code == 200:
        assert response.json()["spendRequired"] is True
