"""Recovery uses actual sampled pixels; new spending keeps conservative guards.

Cloud storage and paid services are test doubles. FFmpeg decoding, complete
director/observer inputs and published SDK checks are real. No provider call.
"""

import json
import shutil
import subprocess
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing import intent_authoring as owner
from pipeline.directing import runtime as runtime_module
from pipeline.directing.observer import prepare_observer, restore_observer
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_samples import (
    derive_video_samples,
    video_observer_sample_timestamps,
)
from pipeline.production.artifacts import CloudArtifacts
from tests.test_ms_director_media import fixture
from tests.test_ms_executor_config import config_fixture
from tests.test_ms_still_observer_capacity import lane_runtime
from tests.test_ms_video_media import LIMITS
from tests.test_ms_video_observer_capacity import prepared_context


def stored_states(runtime, states):
    async def select(table, *, filters, columns):
        assert table == "morpheuswire_production_attempts"
        assert filters["run_id"] == "eq." + runtime.context["run_id"]
        identity = filters["id"][3:]
        return [
            {
                "id": identity,
                "run_id": runtime.context["run_id"],
                "status": states[identity],
                "provider_request_id": None,
            }
        ]

    runtime.client = SimpleNamespace(select_rows=AsyncMock(side_effect=select))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stage,look_block", [("frames", False), ("clips", False), ("frames", True)]
)
async def test_reserved_director_has_no_post_yet_and_must_pass_capacity(
    monkeypatch, stage, look_block
):
    count = 14 if stage == "frames" else 12
    prepared = SimpleNamespace(
        assembled=SimpleNamespace(task_json=json.dumps({"CALL": {}})),
        attachments=tuple(
            SimpleNamespace(artifact=SimpleNamespace(artifact_id=str(index)))
            for index in range(count)
        ),
        record=lambda: {"complete": "unchanged"},
    )
    limits = replace(LIMITS, images=replace(LIMITS.images, max_images=14))
    runtime = lane_runtime(prepared, limits, stage=stage)
    runtime.attempt_id = AsyncMock(return_value="director")
    runtime._attempt_exists = AsyncMock(return_value=True)
    stored_states(runtime, {"director": "reserved"})
    monkeypatch.setattr(runtime_module, "preflight_video_renderer", lambda _: None)
    if look_block:
        runtime.context["plan"] = fixture("budget")
        runtime.context["refs"].update(
            executor_config={"artifact_id": "config"},
            visual_bible={"artifact_id": "look"},
        )
        bible = fixture("visual-bible")
        bible["values"]["lighting_grammar"] = ["Exact lamp. " * 600]
        original = runtime.read.side_effect

        async def read(ref, role):
            if ref == {}:
                return {"frame_intents": [{"frame_id": "target-1"}]}
            return config_fixture() if ref["artifact_id"] == "config" else bible

        runtime.read.side_effect = read
        assert original is None
    with pytest.raises(
        DirectorInputError,
        match="look alone" if look_block else "observer capacity before generation",
    ):
        await runtime.execute_lane(stage)
    runtime.client.select_rows.assert_awaited_once()
    runtime.directors[stage].reserve.assert_not_awaited()
    runtime.directors[stage].execute.assert_not_awaited()
    runtime.renderers[stage].reserve.assert_not_awaited()
    runtime.renderers[stage].execute.assert_not_awaited()
    if look_block:
        runtime._prepare_target.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,expected",
    [
        ("reserved", True),
        ("submitting", False),
        ("submitted", False),
        ("reconcile_required", False),
        ("complete", False),
        ("canceled", False),
    ],
)
async def test_capacity_bypass_uses_exact_persisted_status(status, expected):
    runtime = lane_runtime(None, LIMITS)
    stored_states(runtime, {"attempt": status})
    assert await runtime._attempt_is_reserved("attempt") is expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {"id": "foreign"},
        {"run_id": "foreign"},
        {"status": "unknown"},
        {"provider_request_id": "contradicts-reserved"},
    ],
)
async def test_capacity_status_read_fails_closed_on_wrong_or_contradictory_rows(change):
    runtime = lane_runtime(None, LIMITS)
    runtime.client = SimpleNamespace(
        select_rows=AsyncMock(
            return_value=[
                {
                    "id": "attempt",
                    "run_id": runtime.context["run_id"],
                    "status": "reserved",
                    "provider_request_id": None,
                    **change,
                }
            ]
        )
    )
    with pytest.raises(DirectorInputError):
        await runtime._attempt_is_reserved("attempt")


@pytest.fixture(scope="module")
def static_clip(tmp_path_factory):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg required for real repeated sample pixels")
    path = tmp_path_factory.mktemp("historical-static-clip") / "static.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=160x90:r=24",
            "-t",
            "5",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    raw = path.read_bytes()
    path.unlink()
    return raw


@pytest.mark.asyncio
@pytest.mark.parametrize("capacity_kind", ["count", "bytes"])
async def test_historical_identical_samples_restore_and_publish_exact_review_without_new_spend(
    monkeypatch, static_clip, tmp_path, capacity_kind
):
    db, cloud, prepared, limits, put = await prepared_context(monkeypatch, 12)
    if capacity_kind == "bytes":
        limits = replace(limits, images=replace(limits.images, max_images=32, max_total_bytes=2_000_000))
        with pytest.raises(DirectorInputError, match="observer byte capacity"):
            runtime_module.preflight_video_observer_capacity(prepared, limits=limits)
    original = prepared.record()
    source = await put(static_clip, "clip", "video/mp4")
    input_ref = (await put(original, "manifest")).reference()
    sampled = await derive_video_samples(
        cloud=cloud,
        project_id="test-project",
        user_id=db.user,
        reference=source.reference(),
        clip_id="clip_0001",
        timestamps_ms=video_observer_sample_timestamps(5000),
        limits=limits,
    )
    assert len(sampled["evidence"]["samples"]) == 3
    assert (
        len({row["artifact"]["artifact_id"] for row in sampled["evidence"]["samples"]})
        == 1
    )
    observed = await prepare_observer(
        cloud=cloud,
        project_id="test-project",
        user_id=db.user,
        director_input_reference=input_ref,
        artifact_reference=source.reference(),
        observation_id="observation_observer",
        limits=limits,
        observation_evidence_reference=sampled["manifest"],
    )
    assert len(observed.attachments) == 13
    observation_input = (await put(observed.record(), "manifest")).reference()
    # New service instance and no original video file: exact inputs rehydrate.
    recovered = await restore_observer(
        cloud=CloudArtifacts(db, namespace=cloud.namespace),
        project_id="test-project",
        user_id=db.user,
        input_reference=observation_input,
        limits=limits,
    )
    assert recovered.record() == observed.record()

    runtime = lane_runtime(prepared, limits, stage="clips")
    runtime.clips.snapshot.return_value["slots"][0]["clip_id"] = "clip_0001"
    runtime.identity.update(project_id="test-project", user_id=db.user)
    runtime.project_dir, runtime.cloud = (
        tmp_path,
        CloudArtifacts(db, namespace=cloud.namespace),
    )
    runtime.attempt_id = AsyncMock(
        side_effect=lambda target, purpose, revision: purpose
    )
    runtime._attempt_exists = AsyncMock(return_value=True)
    stored_states(runtime, {"director": "complete", "render": "complete"})
    decision = {"envelope": {"result": {"target_duration_ms": 5000}}}
    decision_ref = (await put(decision, "observation")).reference()
    observation_ref = (
        await put(
            {"recommendation": "review", "differences": [], "uncertainties": []},
            "observation",
        )
    ).reference()

    async def read(ref, role):
        if ref == {}:
            return {"clip_intents": [{"clip_id": "clip_0001"}]}
        artifact, raw = await runtime.cloud.read(
            project_id="test-project", user_id=db.user, artifact_id=ref["artifact_id"]
        )
        assert artifact.reference() == ref and artifact.role == role
        return json.loads(raw)

    async def runtime_put(value, role="manifest"):
        return (await put(value, role)).reference()

    runtime.read, runtime.put = read, runtime_put
    runtime.config = {
        "videos": [{"request_profile_id": "historical-profile", "tariff": {}}]
    }
    compiled = {
        "request_profile_id": "historical-profile",
        "timing": {"target_duration_ms": 5000},
        "references": [{}],
    }
    # This test isolates sampling/review recovery. Exact compiled request
    # validation is exercised by test_ms_named_renderer_projection.
    runtime._stored_request = AsyncMock(return_value=compiled)
    monkeypatch.setattr("pipeline.directing.video_routes.validate_compiled_video_request", lambda value: value)
    monkeypatch.setattr(
        runtime_module, "compile_video_direction", AsyncMock(return_value=compiled)
    )
    monkeypatch.setattr(runtime_module, "preflight_video_renderer", lambda _: None)
    monkeypatch.setattr(
        runtime_module,
        "measured_video_timing",
        lambda request, measured: {
            "delivered_start_ms": 0,
            "delivered_end_ms": measured,
        },
    )
    runtime.directors["clips"].execute.return_value = {
        "status": "direction_ready",
        "attempt": {"id": "director"},
        "output_reference": decision_ref,
    }
    runtime.renderers["clips"].execute.return_value = {
        "status": "delivered",
        "output_reference": source.reference(),
    }
    runtime.observer.execute.return_value = {
        "status": "observation_ready",
        "output_reference": observation_ref,
    }
    runtime.runs = SimpleNamespace(publish_review=AsyncMock())
    result = await runtime.execute_lane("clips")
    assert result["status"] == "pending_review"
    runtime._ensure_observer_affordability.assert_not_awaited()
    published = runtime.runs.publish_review.await_args.kwargs
    candidate = await read(published["candidate_reference"], "manifest")
    assert candidate["artifact_reference"] == source.reference()
    assert candidate["observation_reference"] == observation_ref
    assert candidate["acceptance"]["direction_reference"] == decision_ref
    for service in (
        runtime.directors["clips"],
        runtime.renderers["clips"],
        runtime.observer,
    ):
        service.reserve.assert_not_awaited()
        service.execute.assert_awaited_once()
    assert prepared.record() == original


@pytest.mark.asyncio
@pytest.mark.parametrize("stage,count", [("frames", 14), ("clips", 12)])
@pytest.mark.parametrize("media_state", [None, "reserved", "submitted"])
@pytest.mark.parametrize("capacity_kind", ["count", "bytes"])
async def test_existing_direction_is_recovered_but_unpurchased_render_still_requires_capacity(
    monkeypatch, stage, count, media_state, capacity_kind
):
    _, _, prepared, limits, _ = await prepared_context(monkeypatch, 4 if capacity_kind == "bytes" else count)
    if capacity_kind == "bytes":
        source_bytes = sum(len(image.content) for image in prepared.attachments)
        output_count = 1 if stage == "frames" else 3
        limits = replace(limits, images=replace(limits.images,
            max_total_bytes=source_bytes + output_count * limits.images.max_image_bytes - 1))
    runtime = lane_runtime(prepared, limits, stage=stage)
    runtime.attempt_id = AsyncMock(
        side_effect=lambda target, purpose, revision: purpose
    )
    runtime._attempt_exists = AsyncMock(
        side_effect=lambda identity: identity == "director" or media_state is not None
    )
    stored_states(runtime, {"director": "complete", "render": media_state})
    direction = {"operation": "generate", "target_duration_ms": 5000}
    decision = (
        {"result": direction}
        if stage == "frames"
        else {"envelope": {"result": direction}}
    )

    async def read(ref, role):
        return (
            {
                "frame_intents" if stage == "frames" else "clip_intents": [
                    {"frame_id" if stage == "frames" else "clip_id": "target-1"}
                ]
            }
            if ref == {}
            else decision
        )

    runtime.read = read
    runtime.directors[stage].execute.return_value = {
        "status": "direction_ready",
        "output_reference": {"artifact_id": "direction"},
    }
    compiled = {
        "request_profile_id": "profile",
        "timing": {"target_duration_ms": 5000},
        "references": [{}],
    }
    runtime._stored_request = AsyncMock(return_value=compiled)
    monkeypatch.setattr("pipeline.directing.video_routes.validate_compiled_video_request", lambda value: value)
    runtime.config = {
        "image": {"tariff": {}},
        "videos": [{"request_profile_id": "profile", "tariff": {}}],
    }
    monkeypatch.setattr(
        runtime_module, "compile_image_direction", AsyncMock(return_value=compiled)
    )
    monkeypatch.setattr(
        runtime_module, "compile_video_direction", AsyncMock(return_value=compiled)
    )
    monkeypatch.setattr(runtime_module, "preflight_video_renderer", lambda _: None)
    if media_state == "submitted":
        runtime.project_dir = None
        runtime.renderers[stage].execute.return_value = {
            "status": "awaiting_same_artifact"
        }
        assert (await runtime.execute_lane(stage))["status"] == "awaiting_provider"
        runtime.renderers[stage].execute.assert_awaited_once()
    else:
        with pytest.raises(
            DirectorInputError, match="observer byte capacity" if capacity_kind == "bytes" else "observer capacity before generation"
        ):
            await runtime.execute_lane(stage)
        runtime.renderers[stage].execute.assert_not_awaited()
    runtime.directors[stage].execute.assert_awaited_once()
    runtime.directors[stage].reserve.assert_not_awaited()
    runtime.renderers[stage].reserve.assert_not_awaited()
    runtime.observer.reserve.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "output",
    [
        None,
        1,
        "text",
        {},
        [None],
        ["item"],
        [{"type": "message", "role": "assistant", "content": None}],
        [{"type": "message", "role": "assistant", "content": {}}],
        [{"type": "message", "role": "assistant", "content": [None, "part"]}],
        [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": 4}],
            }
        ],
        [
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "output_text", "text": "{}"},
                    {"type": "output_text", "text": "{}"},
                ],
            }
        ],
    ],
)
async def test_malformed_settled_visual_response_uses_exact_pending_diagnostic(
    monkeypatch, output
):
    response = {"status": "completed", "model": "grok-4.6", "output": output}
    paid = {
        "status": "needs_input",
        "diagnostic_reference": {"artifact_id": "original-diagnostic"},
        "attempt": {
            "status": "complete",
            "tariff_snapshot": {"model": "grok-4.6"},
            "input_manifest": {"artifact_id": "request"},
            "response_manifest": {"artifact_id": "response"},
        },
    }
    unchanged = deepcopy((paid, response))

    async def read(ref, role):
        return (
            {"input_reference": {"artifact_id": "original-input"}}
            if role == "manifest"
            else response
        )

    pending = {
        "status": "needs_input",
        "diagnostic_reference": paid["diagnostic_reference"],
    }
    runtime = SimpleNamespace(
        identity={"project_id": "project", "user_id": "owner"},
        cloud=object(),
        limits=SimpleNamespace(images=object()),
        read=read,
        _pending=AsyncMock(return_value=pending),
        put=AsyncMock(),
        runs=SimpleNamespace(publish_review=AsyncMock()),
    )
    restore = AsyncMock(return_value=object())
    accept = AsyncMock()
    monkeypatch.setattr(owner, "restore_story_owner", restore)
    monkeypatch.setattr(owner, "accept_story_owner", accept)
    assert (
        await owner._finish_owner(runtime, None, paid, "visuals", "authoring_visuals")
        == pending
    )
    runtime._pending.assert_awaited_once_with(
        paid, "prepare", "authoring_visuals", 0, 1
    )
    accept.assert_not_awaited()
    runtime.put.assert_not_awaited()
    runtime.runs.publish_review.assert_not_awaited()
    assert (paid, response) == unchanged
