"""Media-generation cost rows must carry project/team/user attribution.

Live evidence (2026-06-09): every Replicate media generation DID write a
morpheuswire_token_usage row, but with NULL project_id/team_id/user_id —
media generation runs in the sidecar process where the worker's
MORPHEUSWIRE_CURRENT_* env attribution (planted only on the orchestrator
subprocess) is invisible. Team-scoped Admin Console queries and the
project-scoped live_pipeline_probe therefore saw zero media cost rows
(`cost_observability_media_assets_without_cost_rows`).

The fix has two halves, tested here:

1. web/sidecar_internal_generation binds a project-scoped usage context per
   /internal/* generation, deriving the project id from the request's
   resolved output path.
2. UsageTracker resolves team AND owner user from the project id at write
   time (user_projects.owner_user_id → morpheuswire_team_members.team_id).
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from core.usage_tracking import (
    PROJECTS_TABLE,
    TEAM_MEMBERS_TABLE,
    TOKEN_USAGE_TABLE,
    USER_PROJECTS_TABLE,
    UsageTracker,
    activate_usage_context,
    get_current_context,
)
from web.sidecar_internal_generation import (
    InternalGenerationHandlerDependencies,
    _media_cost_attribution,
    _project_id_for_output,
    generate_frame,
)


# ---------------------------------------------------------------------------
# _project_id_for_output
# ---------------------------------------------------------------------------


def test_project_id_for_output_prefers_output_path_component(tmp_path: Path) -> None:
    projects_root = tmp_path / "projects"
    default_project = projects_root / "default_project"
    sibling_output = projects_root / "other_project" / "frames" / "composed" / "f_001_gen.png"

    assert _project_id_for_output(default_project, sibling_output) == "other_project"
    assert (
        _project_id_for_output(default_project, default_project / "frames" / "f_001.png")
        == "default_project"
    )


def test_project_id_for_output_falls_back_to_project_dir_name(tmp_path: Path) -> None:
    project_dir = tmp_path / "projects" / "proj_a"
    outside_output = tmp_path / "elsewhere" / "out.png"

    assert _project_id_for_output(project_dir, outside_output) == "proj_a"
    assert _project_id_for_output(project_dir, None) == "proj_a"


# ---------------------------------------------------------------------------
# _media_cost_attribution
# ---------------------------------------------------------------------------


def test_media_cost_attribution_binds_project_and_restores(tmp_path: Path) -> None:
    project_dir = tmp_path / "projects" / "proj_a"
    before = get_current_context().project_id

    with _media_cost_attribution(project_dir, project_dir / "frames" / "f_001.png"):
        assert get_current_context().project_id == "proj_a"

    assert get_current_context().project_id == before


def test_media_cost_attribution_keeps_existing_context(tmp_path: Path) -> None:
    project_dir = tmp_path / "projects" / "proj_a"

    with activate_usage_context(project_id="ui-bound-project"):
        with _media_cost_attribution(project_dir, None):
            assert get_current_context().project_id == "ui-bound-project"


# ---------------------------------------------------------------------------
# UsageTracker project → team/owner resolution
# ---------------------------------------------------------------------------


class _AttributionPersistence:
    """Fake Supabase client: project owner exists, owner belongs to a team."""

    def __init__(self) -> None:
        self.select_calls: list[str] = []

    async def select_rows(self, table: str, *, filters: dict | None = None, columns: str | None = None):
        self.select_calls.append(table)
        if table == PROJECTS_TABLE:
            raise RuntimeError("column projects.team_id does not exist")
        if table == USER_PROJECTS_TABLE:
            return [{"owner_user_id": "owner-1"}]
        if table == TEAM_MEMBERS_TABLE:
            return [{"team_id": "team-1"}]
        return []


def test_record_flat_rate_call_resolves_team_and_owner_from_project() -> None:
    persistence = _AttributionPersistence()
    tracker = UsageTracker(persistence)
    captured: list[tuple[str, dict[str, Any]]] = []

    async def fake_enqueue(table: str, row: dict[str, Any]) -> None:
        captured.append((table, row))

    tracker._enqueue = fake_enqueue  # type: ignore[method-assign]

    async def run() -> None:
        await tracker.record_flat_rate_call(
            provider="replicate",
            model="google/nano-banana-2",
            project_id="proj-1",
            request_kind="image",
            metadata={"media_generation": True},
        )
        # Second call must hit the per-project cache, not the DB again.
        await tracker.record_flat_rate_call(
            provider="replicate",
            model="google/nano-banana-2",
            project_id="proj-1",
            request_kind="image",
        )

    asyncio.run(run())

    assert len(captured) == 2
    table, row = captured[0]
    assert table == TOKEN_USAGE_TABLE
    assert row["project_id"] == "proj-1"
    assert row["team_id"] == "team-1"
    assert row["user_id"] == "owner-1"
    assert row["request_kind"] == "image"
    assert row["per_call_cost_usd"] == 0.039
    assert row["estimated_cost_usd"] == 0.039
    assert row["metadata"]["media_generation"] is True

    first_call_queries = persistence.select_calls.count(USER_PROJECTS_TABLE)
    assert first_call_queries == 1, "project attribution must be cached after the first write"


def test_record_token_usage_falls_back_to_project_owner_for_user() -> None:
    tracker = UsageTracker(_AttributionPersistence())
    captured: list[tuple[str, dict[str, Any]]] = []

    async def fake_enqueue(table: str, row: dict[str, Any]) -> None:
        captured.append((table, row))

    tracker._enqueue = fake_enqueue  # type: ignore[method-assign]

    asyncio.run(
        tracker.record_token_usage(
            provider="xai",
            model="grok-latest",
            request_kind="chat",
            project_id="proj-1",
            input_tokens=10,
        )
    )

    _table, row = captured[0]
    assert row["team_id"] == "team-1"
    assert row["user_id"] == "owner-1"

    # Explicit caller identity always wins over the project owner.
    asyncio.run(
        tracker.record_token_usage(
            provider="xai",
            model="grok-latest",
            request_kind="chat",
            project_id="proj-1",
            user_id="caller-user",
            input_tokens=10,
        )
    )
    _table, row = captured[1]
    assert row["user_id"] == "caller-user"


# ---------------------------------------------------------------------------
# generate_frame binds the usage context around handler.generate
# ---------------------------------------------------------------------------


def test_generate_frame_binds_project_attribution(tmp_path: Path) -> None:
    projects_root = tmp_path / "projects"
    project_dir = projects_root / "proj_frame"
    project_dir.mkdir(parents=True)
    output = project_dir / "frames" / "composed" / "f_001_gen.png"
    generated = tmp_path / "handler_out.png"
    generated.write_bytes(b"png")

    seen_project_ids: list[str | None] = []

    class _FakeFrameHandler:
        async def generate(self, inp: Any) -> Any:
            seen_project_ids.append(get_current_context().project_id)
            return SimpleNamespace(
                success=True,
                image_path=generated,
                model_used="google/nano-banana-2",
                downshifted=False,
                error=None,
                error_detail=None,
            )

        async def close(self) -> None:
            return None

    deps = InternalGenerationHandlerDependencies(
        project_dir=lambda: project_dir,
        current_project_dir=lambda: project_dir,
        get_http_client=lambda: None,
        replicate_api_token=lambda: "token",
        xai_api_key=lambda: "key",
        resolve_output=lambda _path: output,
        infer_xai_image_aspect_ratio=lambda *a, **k: "16:9",
        upload_to_replicate=None,  # type: ignore[arg-type]
        generate_with_fallback=None,  # type: ignore[arg-type]
        replicate_predict=None,  # type: ignore[arg-type]
        poll_replicate_prediction=None,  # type: ignore[arg-type]
        download_file=None,  # type: ignore[arg-type]
        entity_type_for_asset_kind=lambda _kind: "frame",
        entity_reference_is_locked=lambda *a, **k: False,
        temp_handler_output_dir=lambda *a, **k: tmp_path / "tmp_out",
        publish_handler_output=lambda src, dst, **k: dst,
        publish_batch_handler_output=lambda *a, **k: True,
        batch_response=lambda results: {"results": results},
        normalize_video_request_duration=lambda value: int(value or 5),
        emit_event=lambda *a, **k: None,
        log=lambda *a, **k: None,
        handler_factory=lambda *a, **k: _FakeFrameHandler(),
    )

    req = SimpleNamespace(
        prompt="frame prompt",
        prompt_sheet_nodes_text="",
        output_path=str(output),
        seed=None,
        output_format="png",
        reference_images=[],
        frame_id="f_001",
        run_id="run-1",
        phase="phase_5",
        sensitive_context=False,
    )

    result = asyncio.run(generate_frame(req, deps=deps))

    assert result["success"] is True
    assert seen_project_ids == ["proj_frame"]


# ---------------------------------------------------------------------------
# Rate-card coverage for media models that recorded $0 in production
# (see supabase/migrations/20260609230000_media_model_pricing.sql)
# ---------------------------------------------------------------------------


def test_replicate_cost_shape_classifies_r2v_as_per_second_video() -> None:
    from pipeline.handlers.base import _replicate_cost_shape

    multiplier, kind = _replicate_cost_shape(
        "xai/grok-imagine-r2v",
        {"duration": 6, "resolution": "720p"},
    )
    assert kind == "video"
    assert multiplier == 6 * 1.4  # $0.05/sec 480p base scaled to 720p

    multiplier_480, kind_480 = _replicate_cost_shape(
        "xai/grok-imagine-r2v",
        {"duration": 6, "resolution": "480p"},
    )
    assert (multiplier_480, kind_480) == (6.0, "video")


def test_fallback_pricing_covers_live_media_models() -> None:
    from core.usage_tracking import estimate_per_call_cost

    assert estimate_per_call_cost(
        provider="replicate", model="openai/gpt-image-2"
    ) == 0.25
    assert estimate_per_call_cost(
        provider="replicate", model="xai/grok-imagine-r2v", multiplier=6 * 1.4
    ) == 0.42
    assert estimate_per_call_cost(
        provider="replicate", model="bytedance/seedance-2.0-fast", multiplier=5
    ) == 0.11
    assert estimate_per_call_cost(
        provider="replicate", model="xai/grok-imagine-video-extension", multiplier=5
    ) == 0.25


# ---------------------------------------------------------------------------
# Previously-unrecorded sidecar generation paths
# ---------------------------------------------------------------------------


def _capture_cost_tracker(recorded: list[dict[str, Any]]):
    from core import cost_tracking

    class Tracker:
        async def record_flat_rate_call(self, **kwargs: Any) -> float:
            recorded.append(kwargs)
            return 0.0

    cost_tracking.set_cost_tracker_for_testing(
        cost_tracking.CostTracker(tracker_factory=lambda: Tracker())
    )


def test_generate_with_fallback_records_cost_row(tmp_path: Path) -> None:
    """The sidecar-local media-tool chain (edit-image / fresh-generation)
    must record a flat-rate cost row on success — it bypasses BaseHandler's
    _track_replicate_cost and previously recorded nothing."""
    import time as _time

    from core import cost_tracking
    from web.sidecar_replicate import GenerateFallbackDependencies, generate_with_fallback

    recorded: list[dict[str, Any]] = []
    _capture_cost_tracker(recorded)
    try:
        async def fake_predict(model: str, _inp: dict, _headers: dict) -> dict[str, Any]:
            return {
                "id": "pred-mt",
                "status": "succeeded",
                "output": ["https://example.test/out.png"],
                "metrics": {},
                "input": {},
            }

        async def fake_download(_url: str, _output: Path) -> None:
            return None

        deps = GenerateFallbackDependencies(
            log=lambda *a, **k: None,
            replicate_predict=fake_predict,
            poll_replicate_prediction=None,  # type: ignore[arg-type]
            build_prediction_error=lambda *a, **k: {},
            log_composition=lambda *a, **k: None,
            download_file=fake_download,
        )

        async def run() -> None:
            with activate_usage_context(project_id="proj-mt"):
                result = await generate_with_fallback(
                    {"prompt": "edit"},
                    {},
                    tmp_path / "out.png",
                    "edit",
                    [],
                    "16:9",
                    _time.monotonic(),
                    deps=deps,
                )
            assert result["success"] is True
            await asyncio.sleep(0)

        asyncio.run(run())
    finally:
        cost_tracking.set_cost_tracker_for_testing(None)

    assert recorded, "generate_with_fallback must record a cost row on success"
    row = recorded[0]
    assert row["provider"] == "replicate"
    assert row["model"] == "google/nano-banana-2-lite"
    assert row["project_id"] == "proj-mt"
    assert row["metadata"]["media_generation"] is True
    assert row["metadata"]["prediction_id"] == "pred-mt"


def test_record_media_generation_cost_scales_by_duration(tmp_path: Path) -> None:
    from core import cost_tracking
    from web.sidecar_internal_generation import _record_media_generation_cost

    recorded: list[dict[str, Any]] = []
    _capture_cost_tracker(recorded)
    try:
        async def run() -> None:
            with activate_usage_context(project_id="proj-vid"):
                _record_media_generation_cost(
                    model="bytedance/seedance-2.0-fast",
                    handler="video_transition",
                    duration_seconds=8.0,
                    prediction_id="pred-tr",
                    output=tmp_path / "transition.mp4",
                )
            await asyncio.sleep(0)

        asyncio.run(run())
    finally:
        cost_tracking.set_cost_tracker_for_testing(None)

    assert recorded
    row = recorded[0]
    assert row["request_kind"] == "video"
    assert row["per_call_multiplier"] == 8.0
    assert row["project_id"] == "proj-vid"
    assert row["metadata"]["handler"] == "video_transition"
