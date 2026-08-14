from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from web.sidecar_internal_generation import (
    InternalGenerationHandlerDependencies,
    InternalGenerationUtilityDependencies,
    batch_generate_frame,
    batch_generate_image,
    batch_generate_location_grid,
    batch_generate_video,
    edit_image,
    extend_video,
    fresh_generation,
    generate_frame,
    generate_image,
    generate_image_xai,
    generate_location_grid,
    generate_video,
    generate_video_transition,
    refine_video_prompts,
    upload_to_replicate,
)
from web.sidecar_generation_helpers import publish_location_grid_bundle


def test_publish_location_grid_bundle_keeps_previs_cells_and_provenance(tmp_path: Path) -> None:
    work = tmp_path / "work"
    primary = work / "locations/loc_lab_grid.png"
    rough = work / "locations/rough_location_loc_lab_grid.png"
    variant = work / "locations/variants/loc_lab_mid_eye.png"
    provenance = work / "locations/variants/loc_lab.grid.json"
    for path, payload in (
        (primary, b"primary"),
        (rough, b"rough"),
        (variant, b"variant"),
        (provenance, b"{}"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)

    output = tmp_path / "locations/primary/loc_lab.png"
    published = publish_location_grid_bundle(
        project_dir=tmp_path,
        requested_output=output,
        location_id="loc_lab",
        image_path=primary,
        rough_grid_path=rough,
        variant_paths={"mid_eye": variant},
        provenance_path=provenance,
    )

    assert output.read_bytes() == b"primary"
    assert (tmp_path / "locations/rough_location_loc_lab_grid.png").read_bytes() == b"rough"
    assert (tmp_path / "locations/variants/loc_lab_mid_eye.png").read_bytes() == b"variant"
    assert (tmp_path / "locations/variants/loc_lab.grid.json").read_bytes() == b"{}"
    assert published["variants"]["mid_eye"].name == "loc_lab_mid_eye.png"


def _deps(
    project_dir: Path,
    *,
    upload_calls: list[Path] | None = None,
    refine_video_prompt=None,
    refine_all_video_prompts=None,
) -> InternalGenerationUtilityDependencies:
    async def upload(path: Path) -> str:
        if upload_calls is not None:
            upload_calls.append(path)
        return f"replicate://{path.name}"

    return InternalGenerationUtilityDependencies(
        project_dir=lambda: project_dir,
        upload_to_replicate=upload,
        refine_video_prompt=refine_video_prompt,
        refine_all_video_prompts=refine_all_video_prompts,
    )


@pytest.mark.asyncio
async def test_upload_to_replicate_resolves_relative_project_path(tmp_path: Path) -> None:
    calls: list[Path] = []

    result = await upload_to_replicate(
        SimpleNamespace(file_path="frames/f_001.png"),
        deps=_deps(tmp_path, upload_calls=calls),
    )

    assert calls == [tmp_path / "frames/f_001.png"]
    assert result == {"url": "replicate://f_001.png"}


@pytest.mark.asyncio
async def test_upload_to_replicate_preserves_absolute_path(tmp_path: Path) -> None:
    calls: list[Path] = []
    source = tmp_path / "source.png"

    result = await upload_to_replicate(
        SimpleNamespace(file_path=str(source)),
        deps=_deps(tmp_path / "project", upload_calls=calls),
    )

    assert calls == [source]
    assert result == {"url": "replicate://source.png"}


@pytest.mark.asyncio
async def test_refine_video_prompts_refines_requested_frames(tmp_path: Path) -> None:
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    (prompt_dir / "f_001_video.json").write_text(json.dumps({"prompt": "one"}), encoding="utf-8")
    (prompt_dir / "f_002_video.json").write_text(
        json.dumps({"prompt": "two", "refined_by": "grok-vision"}),
        encoding="utf-8",
    )
    (prompt_dir / "f_003_video.json").write_text(json.dumps({"prompt": "three"}), encoding="utf-8")
    refined_inputs: list[dict[str, Any]] = []

    async def refine_one(data: dict[str, Any], project_dir: Path) -> dict[str, Any]:
        assert project_dir == tmp_path
        refined_inputs.append(data)
        if data["prompt"] == "three":
            return {"prompt": "three", "refined_by": "grok-vision-failed"}
        return {"prompt": data["prompt"], "refined_by": "grok-vision"}

    result = await refine_video_prompts(
        SimpleNamespace(frame_ids=["f_001", "f_002", "missing", "f_003"], concurrency=3),
        deps=_deps(tmp_path, refine_video_prompt=refine_one, refine_all_video_prompts=None),
    )

    assert result == {"refined": 1, "skipped": 2, "failed": 1}
    assert refined_inputs == [{"prompt": "one"}, {"prompt": "three"}]
    assert json.loads((prompt_dir / "f_001_video.json").read_text(encoding="utf-8"))["refined_by"] == "grok-vision"
    assert json.loads((prompt_dir / "f_003_video.json").read_text(encoding="utf-8"))["refined_by"] == "grok-vision-failed"


@pytest.mark.asyncio
async def test_refine_video_prompts_delegates_full_run(tmp_path: Path) -> None:
    calls: list[dict[str, Any]] = []

    async def refine_all(project_dir: Path, *, concurrency: int) -> dict[str, int]:
        calls.append({"project_dir": project_dir, "concurrency": concurrency})
        return {"refined": 2}

    result = await refine_video_prompts(
        SimpleNamespace(frame_ids=None, concurrency=7),
        deps=_deps(tmp_path, refine_video_prompt=None, refine_all_video_prompts=refine_all),
    )

    assert calls == [{"project_dir": tmp_path, "concurrency": 7}]
    assert result == {"refined": 2}


class FakeLocationGridHandler:
    def __init__(self, result: Any) -> None:
        self.result = result
        self.inputs: list[Any] = []
        self.batch_inputs: list[Any] = []
        self.batch_max_concurrent: int | None = None
        self.closed = False

    async def generate(self, item: Any) -> Any:
        self.inputs.append(item)
        return self.result

    async def generate_batch(self, items: list[Any], max_concurrent: int) -> Any:
        self.batch_inputs = items
        self.batch_max_concurrent = max_concurrent
        return self.result

    async def close(self) -> None:
        self.closed = True


class FakeXAIVideoClient:
    """Records the xAI video submit and serves scripted poll bodies.

    Video extension is an asynchronous two-step call — POST returns only a
    ``request_id`` and the clip arrives on ``GET /v1/videos/{request_id}`` —
    so a fake has to model both halves for the lane to be exercised at all.
    """

    def __init__(self, poll_bodies: list[dict[str, Any]] | None = None) -> None:
        self.posts: list[dict[str, Any]] = []
        self.gets: list[str] = []
        self._poll_bodies = list(
            poll_bodies or [{"status": "done", "video": {"url": "https://example/ext.mp4"}}]
        )

    class _Response:
        def __init__(self, payload: Any) -> None:
            self._payload = payload

        def json(self) -> Any:
            return self._payload

        def raise_for_status(self) -> None:
            return None

    async def post(self, url: str, *, json: dict[str, Any], headers: dict[str, str]) -> Any:
        self.posts.append({"url": url, "json": json, "headers": headers})
        return self._Response({"request_id": "req_ext_1"})

    async def get(self, url: str, *, headers: dict[str, str]) -> Any:
        self.gets.append(url)
        body = self._poll_bodies.pop(0) if self._poll_bodies else {"status": "pending"}
        return self._Response(body)


def _location_deps(
    project_dir: Path,
    *,
    handler: FakeLocationGridHandler | None = None,
    expected_handler: str = "location_grid",
    locked: bool = False,
    publish_calls: list[dict[str, Any]] | None = None,
    publish_batch_calls: list[dict[str, Any]] | None = None,
    events: list[dict[str, Any]] | None = None,
    log_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] | None = None,
    upload_calls: list[Path] | None = None,
    fallback_calls: list[dict[str, Any]] | None = None,
    fallback_result: dict[str, Any] | None = None,
    inferred_aspect_ratio: str = "16:9",
    aspect_calls: list[dict[str, Any]] | None = None,
    replicate_calls: list[dict[str, Any]] | None = None,
    poll_calls: list[dict[str, Any]] | None = None,
    download_calls: list[dict[str, Any]] | None = None,
    replicate_result: dict[str, Any] | None = None,
    poll_result: dict[str, Any] | None = None,
    xai_client: Any = None,
) -> InternalGenerationHandlerDependencies:
    def entity_locked(_project_dir: Path, _entity_type: str, _entity_id: str, _output: Path) -> bool:
        return locked

    def publish(generated_path: Path | None, requested_output: Path, **kwargs: Any) -> Path:
        if publish_calls is not None:
            publish_calls.append(
                {"generated_path": generated_path, "requested_output": requested_output, **kwargs}
            )
        return requested_output

    def publish_batch(entry: dict[str, Any], generated_path: Path | None, requested_output: Path, **kwargs: Any) -> bool:
        if publish_batch_calls is not None:
            publish_batch_calls.append(
                {
                    "entry": dict(entry),
                    "generated_path": generated_path,
                    "requested_output": requested_output,
                    **kwargs,
                }
            )
        return generated_path is not None

    def batch_response(results: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "success": all(bool(item.get("success")) for item in results),
            "results": results,
        }

    def emit(project_dir_arg: Path, **kwargs: Any) -> None:
        if events is not None:
            events.append({"project_dir": project_dir_arg, **kwargs})

    def handler_factory(*args: Any, **kwargs: Any) -> FakeLocationGridHandler:
        assert args == (expected_handler,)
        assert kwargs["replicate_token"] == "rep-token"
        if "xai_key" in kwargs:
            assert kwargs["xai_key"] == "xai-key"
        assert kwargs["http_client"] == "client"
        assert handler is not None
        return handler

    async def upload(path: Path) -> str:
        if upload_calls is not None:
            upload_calls.append(path)
        return f"data://{path.name}"

    async def generate_with_fallback(
        pred_input: dict[str, Any],
        headers: dict[str, Any],
        output: Path,
        prompt: str,
        reference_images: list[str],
        aspect_ratio: str,
        t0: float,
        **kwargs: Any,
    ) -> dict[str, Any]:
        if fallback_calls is not None:
            fallback_calls.append(
                {
                    "pred_input": pred_input,
                    "headers": headers,
                    "output": output,
                    "prompt": prompt,
                    "reference_images": reference_images,
                    "aspect_ratio": aspect_ratio,
                    "t0": t0,
                    **kwargs,
                }
            )
        return dict(fallback_result or {"success": True, "path": str(output), "model": "fallback-model"})

    def infer_aspect(output: Path, **kwargs: Any) -> str:
        if aspect_calls is not None:
            aspect_calls.append({"output": output, **kwargs})
        return inferred_aspect_ratio

    async def replicate_predict(model: str, pred_input: dict[str, Any], headers: dict[str, Any]) -> dict[str, Any]:
        if replicate_calls is not None:
            replicate_calls.append({"model": model, "pred_input": pred_input, "headers": headers})
        return dict(replicate_result or {"id": "pred_1", "status": "succeeded", "output": "https://example/out.mp4"})

    async def poll_replicate_prediction(prediction_id: str, headers: dict[str, Any]) -> dict[str, Any]:
        if poll_calls is not None:
            poll_calls.append({"prediction_id": prediction_id, "headers": headers})
        return dict(poll_result or {"id": prediction_id, "status": "succeeded", "output": "https://example/out.mp4"})

    async def download_file(url: str, output: Path) -> None:
        if download_calls is not None:
            download_calls.append({"url": url, "output": output})
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"video")

    return InternalGenerationHandlerDependencies(
        project_dir=lambda: project_dir,
        current_project_dir=lambda: project_dir,
        get_http_client=lambda: xai_client if xai_client is not None else "client",
        replicate_api_token=lambda: "rep-token",
        xai_api_key=lambda: "xai-key",
        resolve_output=lambda output_path: project_dir / output_path,
        infer_xai_image_aspect_ratio=infer_aspect,
        upload_to_replicate=upload,
        generate_with_fallback=generate_with_fallback,
        replicate_predict=replicate_predict,
        poll_replicate_prediction=poll_replicate_prediction,
        download_file=download_file,
        entity_type_for_asset_kind=lambda asset_kind: {
            "cast_asset": "cast",
            "prop_asset": "prop",
            "location_asset": "location",
        }.get(asset_kind, asset_kind),
        entity_reference_is_locked=entity_locked,
        temp_handler_output_dir=lambda _project_dir, category, entity_id: project_dir / "tmp" / category / entity_id,
        publish_handler_output=publish,
        publish_batch_handler_output=publish_batch,
        batch_response=batch_response,
        normalize_video_request_duration=lambda value: int(value or 0),
        emit_event=emit,
        log=lambda *args, **kwargs: log_calls.append((args, kwargs)) if log_calls is not None else None,
        monotonic=lambda: 12.5,
        handler_factory=handler_factory,
    )


@pytest.mark.asyncio
async def test_generate_video_transition_posts_seedance_reference_video_payload(tmp_path: Path) -> None:
    previous = tmp_path / "video/transitions/sources/f_001__f_002_tail.mp4"
    next_video = tmp_path / "video/transitions/sources/f_001__f_002_head.mp4"
    previous.parent.mkdir(parents=True)
    previous.write_bytes(b"previous")
    next_video.write_bytes(b"next")
    upload_calls: list[Path] = []
    replicate_calls: list[dict[str, Any]] = []
    download_calls: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []

    result = await generate_video_transition(
        SimpleNamespace(
            previous_video_path="video/transitions/sources/f_001__f_002_tail.mp4",
            next_video_path="video/transitions/sources/f_001__f_002_head.mp4",
            output_path="video/transitions/f_001__f_002.mp4",
            transition_id="f_001__f_002",
            prompt="no new dialogue",
            duration=-1,
            resolution="480p",
            model="bytedance/seedance-2.0-fast",
            generate_audio=True,
            extra_params={},
            run_id="run_1",
            phase="phase_6",
        ),
        deps=_location_deps(
            tmp_path,
            upload_calls=upload_calls,
            replicate_calls=replicate_calls,
            download_calls=download_calls,
            events=events,
        ),
    )

    assert upload_calls == [previous, next_video]
    assert replicate_calls[0]["model"] == "bytedance/seedance-2.0-fast"
    assert replicate_calls[0]["pred_input"] == {
        "prompt": "no new dialogue",
        "reference_videos": ["data://f_001__f_002_tail.mp4", "data://f_001__f_002_head.mp4"],
        "duration": -1,
        "resolution": "480p",
        "aspect_ratio": "16:9",
        "generate_audio": True,
    }
    assert download_calls == [
        {"url": "https://example/out.mp4", "output": tmp_path / "video/transitions/f_001__f_002.mp4"}
    ]
    assert events[0]["event"] == "video_transition_generated"
    assert result["success"] is True
    assert result["duration"] == -1
    assert result["resolution"] == "480p"


@pytest.mark.asyncio
async def test_generate_location_grid_returns_locked_reference_without_handler(tmp_path: Path) -> None:
    result = await generate_location_grid(
        SimpleNamespace(
            output_path="locations/primary/loc_lab.png",
            location_id="loc_lab",
            seed=123,
        ),
        deps=_location_deps(tmp_path, locked=True),
    )

    assert result == {
        "success": True,
        "path": str(tmp_path / "locations/primary/loc_lab.png"),
        "seed": 123,
        "prediction_id": "",
        "model": "existing-locked-reference",
        "resolution": "",
        "locked_reference": True,
    }


@pytest.mark.asyncio
async def test_generate_location_grid_publishes_success_and_emits_event(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    generated = tmp_path / "tmp/location/loc_lab/generated.png"
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            success=True,
            image_path=generated,
            model_used="nano-banana-pro",
            resolution="2K",
            error="",
            error_detail=None,
        )
    )
    publish_calls: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []

    result = await generate_location_grid(
        SimpleNamespace(
            output_path="locations/primary/loc_lab.png",
            location_id="loc_lab",
            prompt="laboratory exterior",
            template_type="exterior",
            media_style="cinematic",
            seed=123,
            output_format="png",
            run_id="run_1",
            phase="phase_4",
            sensitive_context=True,
        ),
        deps=_location_deps(
            tmp_path,
            handler=handler,
            publish_calls=publish_calls,
            events=events,
        ),
    )

    assert handler.closed is True
    assert handler.inputs[0].location_id == "loc_lab"
    assert handler.inputs[0].output_dir == tmp_path / "tmp/location/loc_lab"
    assert publish_calls == [
        {
            "generated_path": generated,
            "requested_output": tmp_path / "locations/primary/loc_lab.png",
            "handler": "location_grid",
            "asset_id": "loc_lab",
        }
    ]
    assert events[0]["event"] == "location_generated"
    assert events[0]["details"]["resolution"] == "2K"
    assert result["success"] is True
    assert result["model"] == "nano-banana-pro"
    assert result["resolution"] == "2K"


@pytest.mark.asyncio
async def test_generate_location_grid_emits_failure_and_raises_http_error(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            success=False,
            image_path=None,
            model_used="nano-banana-pro",
            resolution="",
            error="blocked",
            error_detail={"failure_type": "MODEL_ERROR", "error": "blocked"},
        )
    )
    events: list[dict[str, Any]] = []

    with pytest.raises(HTTPException) as exc_info:
        await generate_location_grid(
            SimpleNamespace(
                output_path="locations/primary/loc_lab.png",
                location_id="loc_lab",
                prompt="laboratory exterior",
                template_type="exterior",
                media_style="cinematic",
                seed=123,
                output_format="png",
                run_id="run_1",
                phase="phase_4",
                sensitive_context=True,
            ),
            deps=_location_deps(tmp_path, handler=handler, events=events),
        )

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == {"failure_type": "MODEL_ERROR", "error": "blocked"}
    assert handler.closed is True
    assert events[0]["event"] == "location_generation_failed"


@pytest.mark.asyncio
async def test_batch_generate_location_grid_publishes_successes_and_errors(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    success_path = tmp_path / "tmp/loc_lab.png"
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            results=[
                SimpleNamespace(
                    success=True,
                    image_path=success_path,
                    model_used="nano-banana-pro",
                    resolution="2K",
                    error="",
                    error_detail=None,
                ),
                SimpleNamespace(
                    success=False,
                    image_path=None,
                    model_used="nano-banana-pro",
                    resolution="",
                    error="blocked",
                    error_detail={"error": "blocked"},
                ),
            ]
        )
    )
    publish_batch_calls: list[dict[str, Any]] = []

    result = await batch_generate_location_grid(
        SimpleNamespace(
            max_concurrent=2,
            items=[
                SimpleNamespace(
                    output_path="locations/primary/loc_lab.png",
                    location_id="loc_lab",
                    prompt="lab exterior",
                    template_type="exterior",
                    media_style="cinematic",
                    seed=1,
                    output_format="png",
                    run_id="run_1",
                    phase="phase_4",
                ),
                SimpleNamespace(
                    output_path="locations/primary/loc_street.png",
                    location_id="loc_street",
                    prompt="street exterior",
                    template_type="exterior",
                    media_style="cinematic",
                    seed=2,
                    output_format="png",
                    run_id="run_1",
                    phase="phase_4",
                ),
            ],
        ),
        deps=_location_deps(tmp_path, handler=handler, publish_batch_calls=publish_batch_calls),
    )

    assert handler.closed is True
    assert handler.batch_max_concurrent == 2
    assert [item.location_id for item in handler.batch_inputs] == ["loc_lab", "loc_street"]
    assert publish_batch_calls == [
        {
            "entry": {"success": True, "path": str(tmp_path / "locations/primary/loc_lab.png")},
            "generated_path": success_path,
            "requested_output": tmp_path / "locations/primary/loc_lab.png",
            "handler": "location_grid",
            "asset_id": "loc_lab",
        }
    ]
    assert result == {
        "success": False,
        "results": [
            {
                "success": True,
                "path": str(tmp_path / "locations/primary/loc_lab.png"),
                "model": "nano-banana-pro",
                "resolution": "2K",
            },
            {
                "success": False,
                "path": str(tmp_path / "locations/primary/loc_street.png"),
                "error": "blocked",
                "error_detail": {"error": "blocked"},
            },
        ],
    }


@pytest.mark.asyncio
async def test_generate_image_returns_locked_cast_reference_without_handler(tmp_path: Path) -> None:
    result = await generate_image(
        SimpleNamespace(
            output_path="cast/composites/cast_nova_ref.png",
            cast_id=None,
            seed=123,
        ),
        deps=_location_deps(tmp_path, locked=True),
    )

    assert result == {
        "success": True,
        "path": str(tmp_path / "cast/composites/cast_nova_ref.png"),
        "seed": 123,
        "prediction_id": "",
        "model": "existing-locked-reference",
        "upscaled": False,
        "locked_reference": True,
    }


@pytest.mark.asyncio
async def test_generate_image_publishes_success_and_emits_event(tmp_path: Path) -> None:
    generated = tmp_path / "tmp/cast/cast_nova/generated.png"
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            success=True,
            image_path=generated,
            model_used="p-image",
            upscaled=True,
            error="",
            error_detail=None,
        )
    )
    publish_calls: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []

    result = await generate_image(
        SimpleNamespace(
            output_path="cast/composites/cast_nova_ref.png",
            cast_id=None,
            prompt="cast reference",
            media_style="cinematic",
            seed=123,
            run_id="run_1",
            phase="phase_4",
        ),
        deps=_location_deps(
            tmp_path,
            handler=handler,
            expected_handler="cast_image",
            publish_calls=publish_calls,
            events=events,
        ),
    )

    assert handler.closed is True
    assert handler.inputs[0].cast_id == "cast_nova"
    assert handler.inputs[0].output_dir == tmp_path / "tmp/cast/cast_nova"
    assert publish_calls == [
        {
            "generated_path": generated,
            "requested_output": tmp_path / "cast/composites/cast_nova_ref.png",
            "handler": "cast_image",
            "asset_id": "cast_nova",
        }
    ]
    assert events[0]["event"] == "asset_generated"
    assert events[0]["details"]["upscaled"] is True
    assert result == {
        "success": True,
        "path": str(tmp_path / "cast/composites/cast_nova_ref.png"),
        "seed": 123,
        "prediction_id": "",
        "model": "p-image",
        "upscaled": True,
    }


@pytest.mark.parametrize(
    ("output_path", "expected_aspect"),
    [
        # Operator-uploaded hero regeneration and the all-states grid are both
        # prop references: square, never the cast lane's 9:16 default. The
        # grid lives under props/variants/, which carries no asset-kind
        # descriptor, so the path is what has to identify it.
        ("props/generated/prop_lantern.png", "1:1"),
        ("props/variants/prop_lantern_state_grid.png", "1:1"),
        # Cast keeps the empty override so the handler's own 9:16 stands.
        ("cast/composites/cast_nova_ref.png", ""),
    ],
)
@pytest.mark.asyncio
async def test_generate_image_requests_square_for_props_only(
    tmp_path: Path,
    output_path: str,
    expected_aspect: str,
) -> None:
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            success=True,
            image_path=tmp_path / "tmp/generated.png",
            model_used="p-image",
            upscaled=False,
            error="",
            error_detail=None,
        )
    )

    await generate_image(
        SimpleNamespace(
            output_path=output_path,
            cast_id=None,
            prompt="reference",
            media_style="cinematic",
            seed=None,
            run_id="run_1",
            phase="phase_4",
        ),
        deps=_location_deps(tmp_path, handler=handler, expected_handler="cast_image"),
    )

    assert handler.inputs[0].aspect_ratio == expected_aspect


@pytest.mark.asyncio
async def test_generate_image_emits_failure_and_raises_http_error(tmp_path: Path) -> None:
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            success=False,
            image_path=None,
            model_used="p-image",
            upscaled=False,
            error="blocked",
            error_detail={"error": "blocked", "failure_type": "MODEL_ERROR"},
        )
    )
    events: list[dict[str, Any]] = []

    with pytest.raises(HTTPException) as exc_info:
        await generate_image(
            SimpleNamespace(
                output_path="cast/composites/cast_nova_ref.png",
                cast_id=None,
                prompt="cast reference",
                media_style="cinematic",
                seed=123,
                run_id="run_1",
                phase="phase_4",
            ),
            deps=_location_deps(
                tmp_path,
                handler=handler,
                expected_handler="cast_image",
                events=events,
            ),
        )

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == {"error": "blocked", "failure_type": "MODEL_ERROR"}
    assert handler.closed is True
    assert events[0]["event"] == "asset_generation_failed"


@pytest.mark.asyncio
async def test_generate_frame_resolves_references_publishes_and_emits_event(tmp_path: Path) -> None:
    ref_path = tmp_path / "cast/composites/cast_nova_ref.png"
    ref_path.parent.mkdir(parents=True)
    ref_path.write_bytes(b"ref")
    generated = tmp_path / "tmp/f_001.png"
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            success=True,
            image_path=generated,
            model_used="nano-banana-2",
            downshifted=False,
            error="",
            error_detail=None,
        )
    )
    publish_calls: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    log_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    result = await generate_frame(
        SimpleNamespace(
            output_path="frames/composed/f_001_gen.png",
            frame_id=None,
            prompt="frame prompt",
            prompt_sheet_nodes_text="nodes",
            reference_images=["cast/composites/cast_nova_ref.png", "missing.png"],
            seed=123,
            output_format="gif",
            run_id="run_1",
            phase="phase_5",
            sensitive_context=True,
        ),
        deps=_location_deps(
            tmp_path,
            handler=handler,
            expected_handler="frame",
            publish_calls=publish_calls,
            events=events,
            log_calls=log_calls,
        ),
    )

    assert handler.closed is True
    assert handler.inputs[0].frame_id == "f_001"
    assert handler.inputs[0].reference_images == [ref_path]
    assert handler.inputs[0].output_format == "png"
    assert log_calls[0][0] == ("FrameGen", "WARNING: Reference image not found: missing.png")
    assert publish_calls == [
        {
            "generated_path": generated,
            "requested_output": tmp_path / "frames/composed/f_001_gen.png",
            "handler": "frame",
            "asset_id": "f_001",
        }
    ]
    assert events[0]["event"] == "frame_generated"
    assert events[0]["details"]["reference_count"] == 1
    assert result == {
        "success": True,
        "path": str(tmp_path / "frames/composed/f_001_gen.png"),
        "seed": 123,
        "prediction_id": "",
        "model": "nano-banana-2",
        "downshifted": False,
    }


@pytest.mark.asyncio
async def test_generate_frame_emits_failure_and_raises_http_error(tmp_path: Path) -> None:
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            success=False,
            image_path=None,
            model_used="nano-banana-2",
            downshifted=False,
            error="blocked",
            error_detail={"error": "blocked"},
        )
    )
    events: list[dict[str, Any]] = []

    with pytest.raises(HTTPException) as exc_info:
        await generate_frame(
            SimpleNamespace(
                output_path="frames/composed/f_001_gen.png",
                frame_id=None,
                prompt="frame prompt",
                prompt_sheet_nodes_text="nodes",
                reference_images=[],
                seed=123,
                output_format="png",
                run_id="run_1",
                phase="phase_5",
                sensitive_context=True,
            ),
            deps=_location_deps(
                tmp_path,
                handler=handler,
                expected_handler="frame",
                events=events,
            ),
        )

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == {"error": "blocked"}
    assert handler.closed is True
    assert events[0]["event"] == "frame_generation_failed"


@pytest.mark.asyncio
async def test_edit_image_uploads_source_uses_fallback_and_augments_result(tmp_path: Path) -> None:
    source = tmp_path / "source.png"
    source.write_bytes(b"source")
    upload_calls: list[Path] = []
    fallback_calls: list[dict[str, Any]] = []
    log_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    result = await edit_image(
        SimpleNamespace(
            input_path="source.png",
            prompt="edit prompt",
            size="portrait_3_4",
            output_path="frames/edited/f_001.png",
            seed=77,
            output_format="gif",
            image_search=True,
            google_search=True,
            run_id="run_1",
            phase="phase_5",
        ),
        deps=_location_deps(
            tmp_path,
            upload_calls=upload_calls,
            fallback_calls=fallback_calls,
            fallback_result={"success": True, "path": "out", "model": "nano-banana-2"},
            log_calls=log_calls,
        ),
    )

    assert upload_calls == [source]
    assert fallback_calls == [
        {
            "pred_input": {
                "prompt": "edit prompt",
                "image_input": ["data://source.png"],
                "aspect_ratio": "3:4",
                "resolution": "1K",
                "output_format": "png",
                "seed": 77,
                "image_search": True,
                "google_search": True,
            },
            "headers": {
                "Authorization": "Bearer rep-token",
                "Content-Type": "application/json",
                "Prefer": "wait",
            },
            "output": tmp_path / "frames/edited/f_001.png",
            "prompt": "edit prompt",
            "reference_images": [],
            "aspect_ratio": "3:4",
            "t0": 12.5,
            "model_chain": ["google/nano-banana-2-lite", "google/nano-banana-pro"],
        }
    ]
    assert result == {
        "success": True,
        "path": "out",
        "model": "nano-banana-2",
        "source": str(source),
        "grounding": ["image_search", "google_search"],
    }
    assert log_calls[0][0] == (
        "EditImage",
        "Edited source.png \u2192 f_001.png (grounding: image_search,google_search)",
    )


@pytest.mark.asyncio
async def test_edit_image_rejects_missing_source(tmp_path: Path) -> None:
    with pytest.raises(HTTPException) as exc_info:
        await edit_image(
            SimpleNamespace(
                input_path="missing.png",
                output_path="frames/edited/f_001.png",
                prompt="edit prompt",
                size="landscape_16_9",
                seed=None,
                output_format="png",
                image_search=False,
                google_search=False,
                run_id=None,
                phase="",
            ),
            deps=_location_deps(tmp_path),
        )

    assert exc_info.value.status_code == 400
    assert "Source image not found" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_fresh_generation_uploads_references_uses_fallback_and_augments_result(tmp_path: Path) -> None:
    reference = tmp_path / "refs" / "style.png"
    reference.parent.mkdir(parents=True)
    reference.write_bytes(b"reference")
    upload_calls: list[Path] = []
    fallback_calls: list[dict[str, Any]] = []
    log_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    result = await fresh_generation(
        SimpleNamespace(
            prompt="fresh prompt",
            size="square",
            output_path="assets/hero.png",
            seed=None,
            output_format="webp",
            image_search=False,
            google_search=True,
            reference_images=["refs/style.png", "refs/missing.png"],
            run_id="run_1",
            phase="phase_5",
        ),
        deps=_location_deps(
            tmp_path,
            upload_calls=upload_calls,
            fallback_calls=fallback_calls,
            fallback_result={"success": True, "path": "out", "model": "nano-banana-2"},
            log_calls=log_calls,
        ),
    )

    assert upload_calls == [reference]
    assert fallback_calls == [
        {
            "pred_input": {
                "prompt": "fresh prompt",
                "aspect_ratio": "1:1",
                "resolution": "1K",
                "output_format": "png",
                "google_search": True,
                "image_input": ["data://style.png"],
            },
            "headers": {
                "Authorization": "Bearer rep-token",
                "Content-Type": "application/json",
                "Prefer": "wait",
            },
            "output": tmp_path / "assets/hero.png",
            "prompt": "fresh prompt",
            "reference_images": ["refs/style.png", "refs/missing.png"],
            "aspect_ratio": "1:1",
            "t0": 12.5,
            "model_chain": ["google/nano-banana-2-lite", "google/nano-banana-pro"],
        }
    ]
    assert result == {
        "success": True,
        "path": "out",
        "model": "nano-banana-2",
        "reference_count": 2,
        "grounding": ["google_search"],
    }
    assert [args for args, _kwargs in log_calls] == [
        ("FreshGen", "Attached reference: style.png"),
        ("FreshGen", "WARNING: Reference image not found: refs/missing.png"),
        ("FreshGen", "Generated \u2192 hero.png (grounding: google_search)"),
    ]


@pytest.mark.asyncio
async def test_generate_image_xai_resolves_references_and_emits_success(tmp_path: Path) -> None:
    reference = tmp_path / "refs" / "style.png"
    reference.parent.mkdir(parents=True)
    reference.write_bytes(b"reference")
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            success=True,
            image_path=tmp_path / "out.png",
            model_used="grok-imagine-image-pro",
            response_id="img_123",
            endpoint="edits",
            reference_count=1,
            error="",
            error_detail=None,
        )
    )
    events: list[dict[str, Any]] = []
    log_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    aspect_calls: list[dict[str, Any]] = []

    result = await generate_image_xai(
        SimpleNamespace(
            prompt="xai prompt",
            output_path="frames/composed/f_001_gen.png",
            reference_images=["refs/style.png", "refs/missing.png"],
            size="auto",
            resolution="2K",
            output_format="webp",
            model="grok-imagine-image-pro",
            frame_id=None,
            asset_id="cast_nova",
            run_id="run_1",
            phase="phase_5",
            sensitive_context=True,
            rescue_reason="MODEL_ERROR",
        ),
        deps=_location_deps(
            tmp_path,
            handler=handler,
            expected_handler="xai_image",
            events=events,
            log_calls=log_calls,
            inferred_aspect_ratio="9:16",
            aspect_calls=aspect_calls,
        ),
    )

    assert aspect_calls == [
        {
            "output": tmp_path / "frames/composed/f_001_gen.png",
            "size": "auto",
            "frame_id": "",
            "asset_id": "cast_nova",
        }
    ]
    assert handler.closed is True
    assert len(handler.inputs) == 1
    inp = handler.inputs[0]
    assert inp.prompt == "xai prompt"
    assert inp.output_path == tmp_path / "frames/composed/f_001_gen.png"
    assert inp.reference_images == [reference]
    assert inp.aspect_ratio == "9:16"
    assert inp.resolution == "2K"
    assert inp.output_format == "png"
    assert inp.model == "grok-imagine-image-pro"
    assert inp.frame_id == ""
    assert inp.asset_id == "cast_nova"
    assert inp.sensitive_context is True
    assert inp.rescue_reason == "MODEL_ERROR"
    assert [args for args, _kwargs in log_calls] == [
        ("XAIImage", "WARNING: Reference image not found: refs/missing.png")
    ]
    assert events[0]["event"] == "xai_image_generated"
    assert events[0]["project_dir"] == tmp_path
    assert events[0]["details"]["aspect_ratio"] == "9:16"
    assert result == {
        "success": True,
        "path": str(tmp_path / "frames/composed/f_001_gen.png"),
        "model": "grok-imagine-image-pro",
        "response_id": "img_123",
        "endpoint": "edits",
        "reference_count": 1,
        "aspect_ratio": "9:16",
    }


@pytest.mark.asyncio
async def test_generate_image_xai_emits_failure_and_raises_http_error(tmp_path: Path) -> None:
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            success=False,
            image_path=None,
            model_used="grok-imagine-image-pro",
            response_id=None,
            endpoint="generations",
            reference_count=0,
            error="blocked",
            error_detail={"error": "blocked"},
        )
    )
    events: list[dict[str, Any]] = []

    with pytest.raises(HTTPException) as exc_info:
        await generate_image_xai(
            SimpleNamespace(
                prompt="xai prompt",
                output_path="frames/composed/f_001_gen.png",
                reference_images=[],
                size="square",
                resolution="1K",
                output_format="png",
                model="grok-imagine-image-pro",
                frame_id="f_001",
                asset_id=None,
                run_id="run_1",
                phase="phase_5",
                sensitive_context=False,
                rescue_reason=None,
            ),
            deps=_location_deps(
                tmp_path,
                handler=handler,
                expected_handler="xai_image",
                events=events,
            ),
        )

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == {"error": "blocked"}
    assert handler.closed is True
    assert events[0]["event"] == "xai_image_generation_failed"
    assert events[0]["frame_id"] == "f_001"
    assert events[0]["details"] == {"error": "blocked", "model": "grok-imagine-image-pro"}


@pytest.mark.asyncio
async def test_generate_video_requires_existing_image(tmp_path: Path) -> None:
    with pytest.raises(HTTPException) as exc_info:
        await generate_video(
            SimpleNamespace(
                output_path="video/clips/f_001_clip.mp4",
                frame_id=None,
                image_path="frames/composed/missing.png",
                reference_images=[],
                duration=5,
                dialogue_text="",
                prompt="motion",
                prompt_sheet_video_text="video nodes",
                run_id="run_1",
                phase="phase_6",
            ),
            deps=_location_deps(tmp_path),
        )

    assert exc_info.value.status_code == 400
    assert "image_path is required" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_generate_video_resolves_media_publishes_and_emits_success(tmp_path: Path) -> None:
    image_path = tmp_path / "frames/composed/f_001_gen.png"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"frame")
    ref_path = tmp_path / "cast/composites/cast_nova_ref.png"
    ref_path.parent.mkdir(parents=True)
    ref_path.write_bytes(b"ref")
    generated_video = tmp_path / "tmp/f_001.mp4"
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            success=True,
            video_path=generated_video,
            model_used="grok-imagine-r2v",
            duration=8,
            error="",
            error_detail=None,
        )
    )
    publish_calls: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []

    result = await generate_video(
        SimpleNamespace(
            output_path="video/clips/f_001_clip.mp4",
            frame_id=None,
            image_path="frames/composed/f_001_gen.png",
            reference_images=["cast/composites/cast_nova_ref.png", "missing.png"],
            duration=14.2,
            dialogue_text=None,
            prompt="motion",
            prompt_sheet_video_text="video nodes",
            run_id="run_1",
            phase="phase_6",
        ),
        deps=_location_deps(
            tmp_path,
            handler=handler,
            expected_handler="video_clip",
            publish_calls=publish_calls,
            events=events,
        ),
    )

    assert handler.closed is True
    assert len(handler.inputs) == 1
    inp = handler.inputs[0]
    assert inp.frame_id == "f_001"
    assert inp.dialogue_text == ""
    assert inp.motion_prompt == "motion"
    assert inp.frame_image_path == image_path
    assert inp.reference_images == [ref_path]
    assert inp.prompt_sheet_video_text == "video nodes"
    assert inp.suggested_duration == 10
    assert inp.output_dir == tmp_path
    assert publish_calls == [
        {
            "generated_path": generated_video,
            "requested_output": tmp_path / "video/clips/f_001_clip.mp4",
            "handler": "video_clip",
            "asset_id": "f_001",
        }
    ]
    assert events[0]["event"] == "video_generated"
    assert events[0]["details"] == {
        "path": str(tmp_path / "video/clips/f_001_clip.mp4"),
        "model": "grok-imagine-r2v",
        "duration": 8,
    }
    assert result == {
        "success": True,
        "path": str(tmp_path / "video/clips/f_001_clip.mp4"),
        "prediction_id": "",
        "model": "grok-imagine-r2v",
        "duration": 8,
    }
    audit_rows = [
        json.loads(line)
        for line in (tmp_path / "logs/video_api_inputs/video_api_inputs.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert audit_rows[0]["event"] == "sidecar_generate_video_request"
    assert audit_rows[0]["payload"]["request_body"]["prompt"] == "motion"
    assert audit_rows[0]["payload"]["resolved"]["reference_images_missing"] == [
        str(tmp_path / "missing.png")
    ]


@pytest.mark.asyncio
async def test_generate_video_emits_failure_and_raises_augmented_error(tmp_path: Path) -> None:
    image_path = tmp_path / "frames/composed/f_001_gen.png"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"frame")
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            success=False,
            video_path=None,
            model_used="grok-imagine-r2v",
            duration=0,
            error="blocked",
            error_detail={"failure_type": "MODEL_ERROR"},
        )
    )
    events: list[dict[str, Any]] = []

    with pytest.raises(HTTPException) as exc_info:
        await generate_video(
            SimpleNamespace(
                output_path="video/clips/f_001_clip.mp4",
                frame_id="f_001",
                image_path="frames/composed/f_001_gen.png",
                reference_images=[],
                duration=1,
                dialogue_text="hello",
                prompt="motion",
                prompt_sheet_video_text="video nodes",
                run_id="run_1",
                phase="phase_6",
            ),
            deps=_location_deps(
                tmp_path,
                handler=handler,
                expected_handler="video_clip",
                events=events,
            ),
        )

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == {
        "failure_type": "MODEL_ERROR",
        "error": "blocked",
        "model": "grok-imagine-r2v",
    }
    assert handler.closed is True
    assert events[0]["event"] == "video_generation_failed"
    assert events[0]["frame_id"] == "f_001"
    assert events[0]["details"] == {"error": "blocked", "model": "grok-imagine-r2v"}


@pytest.mark.asyncio
async def test_extend_video_requires_existing_video(tmp_path: Path) -> None:
    with pytest.raises(HTTPException) as exc_info:
        await extend_video(
            SimpleNamespace(
                video_path="video/clips/missing.mp4",
                output_path="video/clips/f_001_ext.mp4",
                duration=5,
                prompt="",
                extra_params={},
                run_id="run_1",
                phase="phase_6",
            ),
            deps=_location_deps(tmp_path),
        )

    assert exc_info.value.status_code == 400
    assert "video_path is required" in str(exc_info.value.detail)


@pytest.mark.asyncio
async def test_extend_video_predicts_polls_downloads_and_emits_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "web.sidecar_internal_generation.XAI_VIDEO_POLL_INTERVAL_S", 0
    )
    source_video = tmp_path / "video/clips/f_001.mp4"
    source_video.parent.mkdir(parents=True)
    source_video.write_bytes(b"source")
    upload_calls: list[Path] = []
    download_calls: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    client = FakeXAIVideoClient([
        {"status": "pending"},
        {"status": "done", "video": {"url": "https://example/ext.mp4"}},
    ])

    result = await extend_video(
        SimpleNamespace(
            video_path="video/clips/f_001.mp4",
            output_path="video/clips/f_001_ext.mp4",
            duration=6.7,
            prompt="  extend the move  ",
            extra_params={"camera": "pan"},
            frame_id="f_001",
            run_id="run_1",
            phase="phase_6",
        ),
        deps=_location_deps(
            tmp_path,
            upload_calls=upload_calls,
            download_calls=download_calls,
            events=events,
            xai_client=client,
        ),
    )

    assert upload_calls == [source_video]
    # xAI's own extension endpoint, not Replicate's proxy: `video` is an
    # object and model/prompt sit at the top level rather than inside an
    # `input` envelope.
    assert len(client.posts) == 1
    assert client.posts[0]["url"].endswith("/videos/extensions")
    assert client.posts[0]["json"] == {
        "model": "grok-imagine-video",
        "video": {"url": "data://f_001.mp4"},
        "duration": 6,
        "prompt": "extend the move",
        "camera": "pan",
    }
    assert client.posts[0]["headers"]["Authorization"] == "Bearer xai-key"
    # Polled until done rather than abandoned on the first pending body.
    assert client.gets == ["https://api.x.ai/v1/videos/req_ext_1"] * 2

    assert download_calls == [
        {"url": "https://example/ext.mp4", "output": tmp_path / "video/clips/f_001_ext.mp4"}
    ]
    assert (tmp_path / "video/clips/f_001_ext.mp4").read_bytes() == b"video"
    assert events[0]["event"] == "video_extended"
    assert events[0]["details"] == {
        "path": str(tmp_path / "video/clips/f_001_ext.mp4"),
        "model": "grok-imagine-video",
        "duration": 6,
        "source": str(source_video),
    }
    assert result == {
        "success": True,
        "path": str(tmp_path / "video/clips/f_001_ext.mp4"),
        "prediction_id": "req_ext_1",
        "model": "grok-imagine-video",
        "duration": 6,
    }
    audit_rows = [
        json.loads(line)
        for line in (tmp_path / "logs/video_api_inputs/video_api_inputs.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert [row["event"] for row in audit_rows] == [
        "sidecar_extend_video_request",
        "xai_video_extension_request_input",
    ]
    assert [row["frame_id"] for row in audit_rows] == ["f_001", "f_001"]
    assert audit_rows[1]["payload"]["input"]["prompt"] == "extend the move"
    assert audit_rows[1]["payload"]["provider"] == "xai"


@pytest.mark.asyncio
async def test_extend_video_rejects_failed_prediction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "web.sidecar_internal_generation.XAI_VIDEO_POLL_INTERVAL_S", 0
    )
    source_video = tmp_path / "video/clips/f_001.mp4"
    source_video.parent.mkdir(parents=True)
    source_video.write_bytes(b"source")

    with pytest.raises(HTTPException) as exc_info:
        await extend_video(
            SimpleNamespace(
                video_path="video/clips/f_001.mp4",
                output_path="video/clips/f_001_ext.mp4",
                duration=5,
                prompt="",
                extra_params={},
                run_id="run_1",
                phase="phase_6",
            ),
            deps=_location_deps(
                tmp_path,
                xai_client=FakeXAIVideoClient([
                    {
                        "status": "failed",
                        "error": {"code": "invalid_argument", "message": "blocked"},
                    }
                ]),
            ),
        )

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == {
        "error": "Video extension generation failed",
        "prediction_id": "req_ext_1",
        "provider_status": "failed",
        # The provider's own code survives — invalid_argument means fix the
        # request, service_unavailable means retry, and a generic failure
        # message would lose that distinction.
        "provider_error": {"code": "invalid_argument", "message": "blocked"},
    }


@pytest.mark.asyncio
async def test_batch_generate_video_resolves_media_and_publishes_results(tmp_path: Path) -> None:
    image_path = tmp_path / "frames/composed/f_001_gen.png"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"frame")
    image_path_2 = tmp_path / "frames/composed/f_002_gen.png"
    image_path_2.write_bytes(b"frame")
    ref_path = tmp_path / "cast/composites/cast_nova_ref.png"
    ref_path.parent.mkdir(parents=True)
    ref_path.write_bytes(b"ref")
    success_path = tmp_path / "tmp/f_001.mp4"
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            results=[
                SimpleNamespace(
                    success=True,
                    video_path=success_path,
                    model_used="grok-imagine-r2v",
                    duration=5,
                    error="",
                    error_detail=None,
                ),
                SimpleNamespace(
                    success=False,
                    video_path=None,
                    model_used="grok-imagine-r2v",
                    duration=0,
                    error="blocked",
                    error_detail={"error": "blocked"},
                ),
            ]
        )
    )
    publish_batch_calls: list[dict[str, Any]] = []

    result = await batch_generate_video(
        SimpleNamespace(
            max_concurrent=2,
            items=[
                SimpleNamespace(
                    output_path="video/clips/f_001_clip.mp4",
                    frame_id=None,
                    image_path="frames/composed/f_001_gen.png",
                    reference_images=["cast/composites/cast_nova_ref.png", "missing.png"],
                    duration=5.4,
                    dialogue_text="hello",
                    prompt="motion",
                    prompt_sheet_video_text="video nodes",
                    run_id="run_1",
                    phase="phase_6",
                ),
                SimpleNamespace(
                    output_path="video/clips/f_002_clip.mp4",
                    frame_id="custom_frame",
                    image_path="frames/composed/f_002_gen.png",
                    reference_images=[],
                    duration=3,
                    dialogue_text=None,
                    prompt="motion",
                    prompt_sheet_video_text="video nodes",
                    run_id="run_1",
                    phase="phase_6",
                ),
            ],
        ),
        deps=_location_deps(
            tmp_path,
            handler=handler,
            expected_handler="video_clip",
            publish_batch_calls=publish_batch_calls,
        ),
    )

    assert handler.closed is True
    assert [item.frame_id for item in handler.batch_inputs] == ["f_001", "custom_frame"]
    assert handler.batch_inputs[0].frame_image_path == image_path
    assert handler.batch_inputs[0].reference_images == [ref_path]
    assert [item.dialogue_text for item in handler.batch_inputs] == ["hello", ""]
    assert [item.suggested_duration for item in handler.batch_inputs] == [5, 3]
    assert publish_batch_calls == [
        {
            "entry": {"success": True, "path": str(tmp_path / "video/clips/f_001_clip.mp4")},
            "generated_path": success_path,
            "requested_output": tmp_path / "video/clips/f_001_clip.mp4",
            "handler": "video_clip",
            "asset_id": "f_001",
        }
    ]
    assert result == {
        "success": False,
        "results": [
            {
                "success": True,
                "path": str(tmp_path / "video/clips/f_001_clip.mp4"),
                "model": "grok-imagine-r2v",
                "duration": 5,
            },
            {
                "success": False,
                "path": str(tmp_path / "video/clips/f_002_clip.mp4"),
                "error": "blocked",
                "error_detail": {"error": "blocked"},
            },
        ],
    }


@pytest.mark.asyncio
async def test_batch_generate_frame_resolves_references_and_publishes_results(tmp_path: Path) -> None:
    ref_path = tmp_path / "cast/composites/cast_nova_ref.png"
    ref_path.parent.mkdir(parents=True)
    ref_path.write_bytes(b"ref")
    success_path = tmp_path / "tmp/f_001.png"
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            results=[
                SimpleNamespace(
                    success=True,
                    image_path=success_path,
                    model_used="nano-banana-2",
                    downshifted=False,
                    error="",
                    error_detail=None,
                ),
                SimpleNamespace(
                    success=False,
                    image_path=None,
                    model_used="nano-banana-2",
                    downshifted=False,
                    error="blocked",
                    error_detail={"error": "blocked"},
                ),
            ]
        )
    )
    publish_batch_calls: list[dict[str, Any]] = []

    result = await batch_generate_frame(
        SimpleNamespace(
            max_concurrent=2,
            items=[
                SimpleNamespace(
                    output_path="frames/composed/f_001_gen.png",
                    frame_id=None,
                    prompt="frame prompt",
                    prompt_sheet_nodes_text="nodes",
                    reference_images=["cast/composites/cast_nova_ref.png", "missing.png"],
                    seed=1,
                    output_format="gif",
                    run_id="run_1",
                    phase="phase_5",
                ),
                SimpleNamespace(
                    output_path="frames/composed/f_002_gen.png",
                    frame_id="custom_frame",
                    prompt="frame prompt",
                    prompt_sheet_nodes_text="nodes",
                    reference_images=[],
                    seed=2,
                    output_format="jpg",
                    run_id="run_1",
                    phase="phase_5",
                ),
            ],
        ),
        deps=_location_deps(
            tmp_path,
            handler=handler,
            expected_handler="frame",
            publish_batch_calls=publish_batch_calls,
        ),
    )

    assert handler.closed is True
    assert [item.frame_id for item in handler.batch_inputs] == ["f_001", "custom_frame"]
    assert handler.batch_inputs[0].reference_images == [ref_path]
    assert [item.output_format for item in handler.batch_inputs] == ["png", "jpg"]
    assert publish_batch_calls == [
        {
            "entry": {"success": True, "path": str(tmp_path / "frames/composed/f_001_gen.png")},
            "generated_path": success_path,
            "requested_output": tmp_path / "frames/composed/f_001_gen.png",
            "handler": "frame",
            "asset_id": "f_001",
        }
    ]
    assert result == {
        "success": False,
        "results": [
            {
                "success": True,
                "path": str(tmp_path / "frames/composed/f_001_gen.png"),
                "model": "nano-banana-2",
                "downshifted": False,
            },
            {
                "success": False,
                "path": str(tmp_path / "frames/composed/f_002_gen.png"),
                "error": "blocked",
                "error_detail": {"error": "blocked"},
            },
        ],
    }


@pytest.mark.asyncio
async def test_batch_generate_image_publishes_successes_and_errors(tmp_path: Path) -> None:
    success_path = tmp_path / "tmp/cast_nova.png"
    handler = FakeLocationGridHandler(
        SimpleNamespace(
            results=[
                SimpleNamespace(
                    success=True,
                    image_path=success_path,
                    model_used="p-image",
                    upscaled=True,
                    error="",
                    error_detail=None,
                ),
                SimpleNamespace(
                    success=False,
                    image_path=None,
                    model_used="p-image",
                    upscaled=False,
                    error="blocked",
                    error_detail={"error": "blocked"},
                ),
            ]
        )
    )
    publish_batch_calls: list[dict[str, Any]] = []

    result = await batch_generate_image(
        SimpleNamespace(
            max_concurrent=2,
            items=[
                SimpleNamespace(
                    output_path="cast/composites/cast_nova_ref.png",
                    cast_id="cast_nova",
                    prompt="cast reference",
                    media_style="cinematic",
                    seed=1,
                ),
                SimpleNamespace(
                    output_path="cast/composites/cast_orion_ref.png",
                    cast_id=None,
                    prompt="cast reference",
                    media_style=None,
                    seed=2,
                ),
            ],
        ),
        deps=_location_deps(
            tmp_path,
            handler=handler,
            expected_handler="cast_image",
            publish_batch_calls=publish_batch_calls,
        ),
    )

    assert handler.closed is True
    assert handler.batch_max_concurrent == 2
    assert [item.cast_id for item in handler.batch_inputs] == ["cast_nova", "cast_orion"]
    assert [item.media_style for item in handler.batch_inputs] == ["cinematic", ""]
    assert publish_batch_calls == [
        {
            "entry": {"success": True, "path": str(tmp_path / "cast/composites/cast_nova_ref.png")},
            "generated_path": success_path,
            "requested_output": tmp_path / "cast/composites/cast_nova_ref.png",
            "handler": "cast_image",
            "asset_id": "cast_nova",
        }
    ]
    assert result == {
        "success": False,
        "results": [
            {
                "success": True,
                "path": str(tmp_path / "cast/composites/cast_nova_ref.png"),
                "model": "p-image",
                "upscaled": True,
            },
            {
                "success": False,
                "path": str(tmp_path / "cast/composites/cast_orion_ref.png"),
                "error": "blocked",
                "error_detail": {"error": "blocked"},
            },
        ],
    }
