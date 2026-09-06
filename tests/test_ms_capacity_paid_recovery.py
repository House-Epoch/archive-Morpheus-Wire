"""Recovery uses actual sampled pixels; new spending keeps conservative guards.

Cloud storage and paid services are test doubles. FFmpeg decoding, complete
director/observer inputs and published SDK checks are real. No provider call.
"""

import json
import shutil
import subprocess
from copy import deepcopy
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
from tests.test_ms_still_observer_capacity import lane_runtime
from tests.test_ms_video_observer_capacity import prepared_context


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
async def test_historical_identical_samples_restore_and_publish_exact_review_without_new_spend(
    monkeypatch, static_clip, tmp_path
):
    db, cloud, prepared, limits, put = await prepared_context(monkeypatch, 12)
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
async def test_existing_direction_is_recovered_but_unpurchased_render_still_requires_capacity(
    monkeypatch, stage, count
):
    _, _, prepared, limits, _ = await prepared_context(monkeypatch, count)
    runtime = lane_runtime(prepared, limits, stage=stage)
    runtime.attempt_id = AsyncMock(
        side_effect=lambda target, purpose, revision: purpose
    )
    runtime._attempt_exists = AsyncMock(
        side_effect=lambda identity: identity == "director"
    )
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
    with pytest.raises(DirectorInputError, match="observer capacity before generation"):
        await runtime.execute_lane(stage)
    runtime.directors[stage].execute.assert_awaited_once()
    runtime.directors[stage].reserve.assert_not_awaited()
    runtime.renderers[stage].reserve.assert_not_awaited()
    runtime.renderers[stage].execute.assert_not_awaited()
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
