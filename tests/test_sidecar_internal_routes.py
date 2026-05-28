from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.internal import InternalGenerationRouteDependencies, create_internal_generation_router


def _dump_model(model: Any) -> dict[str, Any]:
    if hasattr(model, "model_dump"):
        return model.model_dump()
    return model.dict()


def _client_for(calls: list[tuple[str, str, dict[str, Any]]]) -> TestClient:
    def handler(name: str):
        async def _handle(req: Any) -> dict[str, str]:
            calls.append((name, req.__class__.__name__, _dump_model(req)))
            return {"route": name}

        return _handle

    app = FastAPI()
    app.include_router(
        create_internal_generation_router(
            InternalGenerationRouteDependencies(
                generate_image=handler("generate_image"),
                generate_frame=handler("generate_frame"),
                edit_image=handler("edit_image"),
                fresh_generation=handler("fresh_generation"),
                generate_image_xai=handler("generate_image_xai"),
                generate_video=handler("generate_video"),
                generate_video_transition=handler("generate_video_transition"),
                extend_video=handler("extend_video"),
                generate_location_grid=handler("generate_location_grid"),
                batch_generate_image=handler("batch_generate_image"),
                batch_generate_frame=handler("batch_generate_frame"),
                batch_generate_video=handler("batch_generate_video"),
                batch_generate_location_grid=handler("batch_generate_location_grid"),
                upload_to_replicate=handler("upload_to_replicate"),
                refine_video_prompts=handler("refine_video_prompts"),
            )
        )
    )
    return TestClient(app)


def test_internal_generation_router_mounts_all_bridge_routes() -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []
    client = _client_for(calls)
    cases = [
        ("/internal/generate-image", {"prompt": "p", "output_path": "cast/a.png"}, "generate_image"),
        ("/internal/generate-frame", {"prompt": "p", "output_path": "frames/f_001.png"}, "generate_frame"),
        (
            "/internal/edit-image",
            {"input_path": "frames/f_001.png", "prompt": "p", "output_path": "frames/f_001_edit.png"},
            "edit_image",
        ),
        ("/internal/fresh-generation", {"prompt": "p", "output_path": "assets/hero.png"}, "fresh_generation"),
        ("/internal/generate-image-xai", {"prompt": "p", "output_path": "frames/f_001.png"}, "generate_image_xai"),
        ("/internal/generate-video", {"prompt": "p", "output_path": "video/f_001.mp4"}, "generate_video"),
        (
            "/internal/generate-video-transition",
            {
                "prompt": "p",
                "previous_video_path": "video/f_001_tail.mp4",
                "next_video_path": "video/f_002_head.mp4",
                "output_path": "video/transitions/f_001__f_002.mp4",
            },
            "generate_video_transition",
        ),
        ("/internal/extend-video", {"video_path": "video/f_001.mp4", "output_path": "video/f_001_ext.mp4"}, "extend_video"),
        (
            "/internal/generate-location-grid",
            {"prompt": "p", "location_id": "loc_1", "output_path": "locations/loc_1.png"},
            "generate_location_grid",
        ),
        (
            "/internal/batch-generate-image",
            {"items": [{"prompt": "p", "output_path": "cast/a.png"}], "max_concurrent": 1},
            "batch_generate_image",
        ),
        (
            "/internal/batch-generate-frame",
            {"items": [{"prompt": "p", "output_path": "frames/f_001.png"}], "max_concurrent": 1},
            "batch_generate_frame",
        ),
        (
            "/internal/batch-generate-video",
            {"items": [{"prompt": "p", "output_path": "video/f_001.mp4"}], "max_concurrent": 1},
            "batch_generate_video",
        ),
        (
            "/internal/batch-generate-location-grid",
            {"items": [{"prompt": "p", "location_id": "loc_1", "output_path": "locations/loc_1.png"}], "max_concurrent": 1},
            "batch_generate_location_grid",
        ),
        ("/internal/upload-to-replicate", {"file_path": "frames/f_001.png"}, "upload_to_replicate"),
        ("/internal/refine-video-prompts", {"frame_ids": ["f_001"], "concurrency": 2}, "refine_video_prompts"),
    ]

    for path, payload, route_name in cases:
        response = client.post(path, json=payload)
        assert response.status_code == 200
        assert response.json() == {"route": route_name}

    assert [call[0] for call in calls] == [case[2] for case in cases]
    assert calls[0][1] == "GenerateImageRequest"
    assert calls[-1][1] == "RefineVideoPromptsRequest"


def test_internal_batch_routes_preserve_concurrency_validation() -> None:
    client = _client_for([])

    response = client.post(
        "/internal/batch-generate-frame",
        json={"items": [{"prompt": "p", "output_path": "frames/f_001.png"}], "max_concurrent": 11},
    )

    assert response.status_code == 422
