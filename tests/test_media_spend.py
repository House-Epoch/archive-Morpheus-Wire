"""Paid media is plan-bound, explicit, idempotent, and capped for canaries."""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pipeline.ensemble.spend import (
    SpendAuthorizationError,
    authorization_database_row,
    authorize_spend_plan,
    build_spend_plan,
    job_spend_ceiling_usd,
)
from web.routes.media_spend import MediaSpendRouteDependencies, create_media_spend_router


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


