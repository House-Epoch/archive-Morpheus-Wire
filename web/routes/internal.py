from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field


class GenerateImageRequest(BaseModel):
    prompt: str
    size: str = "landscape_16_9"
    output_path: str
    seed: Optional[int] = None
    output_format: str = "png"
    reference_images: list[str] = Field(default_factory=list)
    cast_id: Optional[str] = None
    media_style: Optional[str] = None
    # Resolved media-style prefix TEXT, when the caller has one. The cast_image
    # handler guarantees the prompt leads with the style envelope and resolves
    # through this before ``media_style``, so a project whose onboarding
    # supplied a custom prefix is led with that text rather than the table
    # entry its slug maps to. Absent -> resolved from ``media_style``.
    media_style_prefix: str = ""
    run_id: Optional[str] = None
    phase: str = ""


class EditImageRequest(BaseModel):
    input_path: str
    prompt: str
    size: str = "landscape_16_9"
    output_path: str
    seed: Optional[int] = None
    output_format: str = "png"
    image_search: bool = False
    google_search: bool = False
    run_id: Optional[str] = None
    phase: str = ""
    reference_images: list[str] = Field(default_factory=list)


class FreshGenerationRequest(BaseModel):
    prompt: str
    size: str = "landscape_16_9"
    output_path: str
    seed: Optional[int] = None
    output_format: str = "png"
    reference_images: list[str] = Field(default_factory=list)
    model: Optional[str] = None
    image_search: bool = False
    google_search: bool = False
    run_id: Optional[str] = None
    phase: str = ""


class XAIImageRequest(BaseModel):
    prompt: str
    size: str = "auto"
    output_path: str
    output_format: str = "png"
    reference_images: list[str] = Field(default_factory=list)
    resolution: str = "1k"
    model: Optional[str] = None
    frame_id: Optional[str] = ""
    asset_id: Optional[str] = ""
    run_id: Optional[str] = None
    phase: str = ""
    sensitive_context: bool = False
    rescue_reason: str = ""


class GenerateVideoRequest(BaseModel):
    prompt: str
    image_path: Optional[str] = None
    reference_images: list[str] = Field(default_factory=list)
    prompt_sheet_video_text: str = ""
    duration: float = 5
    resolution: str = "720p"
    output_path: str
    extra_params: dict[str, Any] = Field(default_factory=dict)
    frame_id: Optional[str] = None
    dialogue_text: Optional[str] = None
    run_id: Optional[str] = None
    phase: str = ""


class GenerateVideoTransitionRequest(BaseModel):
    prompt: str
    previous_video_path: str
    next_video_path: str
    duration: float = -1
    resolution: str = "480p"
    output_path: str
    model: str = "bytedance/seedance-2.0-fast"
    generate_audio: bool = True
    extra_params: dict[str, Any] = Field(default_factory=dict)
    transition_id: Optional[str] = None
    run_id: Optional[str] = None
    phase: str = ""


class ExtendVideoRequest(BaseModel):
    prompt: str = ""
    video_path: str
    duration: float = 5
    output_path: str
    extra_params: dict[str, Any] = Field(default_factory=dict)
    frame_id: Optional[str] = None
    run_id: Optional[str] = None
    phase: str = ""


class UploadToReplicateRequest(BaseModel):
    file_path: str


class GenerateFrameRequest(BaseModel):
    prompt: str
    prompt_sheet_nodes_text: str = ""
    size: str = "landscape_16_9"
    output_path: str
    seed: Optional[int] = None
    output_format: str = "png"
    reference_images: list[str] = Field(default_factory=list)
    frame_id: Optional[str] = ""
    run_id: Optional[str] = None
    phase: str = ""
    sensitive_context: bool = False


class GenerateLocationGridRequest(BaseModel):
    prompt: str
    location_id: str
    output_path: str
    seed: Optional[int] = None
    output_format: str = "png"
    template_type: str = "exterior"
    media_style: str = ""
    run_id: Optional[str] = None
    phase: str = ""
    sensitive_context: bool = False
    # Optional LLM-authored top-down room model (Floorplan JSON). Carried as JSON,
    # NOT through the text manifest DSL. When present the handler derives
    # per-cardinal panels and renders a rough directional grid PNG to condition
    # the nano-banana generation. Absent → legacy generic preset-template path.
    floorplan: Optional[dict] = None
    # Per-cardinal semantic view text (prompt-driven panel source; the only
    # source in scene-construction bypass mode).
    cardinal_views: Optional[dict] = None
    # Free-text location seed for solid-lit media3d rough grid (structures, etc.)
    location_seed: Optional[dict] = None
    # SUB-LOCATION (first-class) generation: when this request is for a
    # sub-location, ``location_id`` IS the sub id, ``root_floorplan`` carries the
    # parent root's Floorplan JSON, and ``sub_anchor`` is the sub's authored
    # normalized {x, z} within that root room. The handler builds the directional
    # env from ``root_floorplan`` and positions the cardinal cameras at
    # ``sub_anchor``. Absent → root-location path unchanged.
    root_floorplan: Optional[dict] = None
    sub_anchor: Optional[dict] = None
    spatial_construct: Optional[dict] = None


class BatchGenerateImageRequest(BaseModel):
    items: list[GenerateImageRequest]
    max_concurrent: int = Field(default=10, ge=1, le=10)


class BatchGenerateFrameRequest(BaseModel):
    items: list[GenerateFrameRequest]
    max_concurrent: int = Field(default=10, ge=1, le=10)


class BatchGenerateVideoRequest(BaseModel):
    items: list[GenerateVideoRequest]
    max_concurrent: int = Field(default=10, ge=1, le=10)


class BatchGenerateLocationGridRequest(BaseModel):
    items: list[GenerateLocationGridRequest]
    max_concurrent: int = Field(default=10, ge=1, le=10)


class RefineVideoPromptsRequest(BaseModel):
    frame_ids: Optional[list[str]] = None
    concurrency: int = 3


@dataclass(frozen=True)
class InternalGenerationRouteDependencies:
    generate_image: Callable[[GenerateImageRequest], Awaitable[Any]]
    generate_frame: Callable[[GenerateFrameRequest], Awaitable[Any]]
    edit_image: Callable[[EditImageRequest], Awaitable[Any]]
    fresh_generation: Callable[[FreshGenerationRequest], Awaitable[Any]]
    generate_image_xai: Callable[[XAIImageRequest], Awaitable[Any]]
    generate_video: Callable[[GenerateVideoRequest], Awaitable[Any]]
    generate_video_transition: Callable[[GenerateVideoTransitionRequest], Awaitable[Any]]
    extend_video: Callable[[ExtendVideoRequest], Awaitable[Any]]
    generate_location_grid: Callable[[GenerateLocationGridRequest], Awaitable[Any]]
    batch_generate_image: Callable[[BatchGenerateImageRequest], Awaitable[Any]]
    batch_generate_frame: Callable[[BatchGenerateFrameRequest], Awaitable[Any]]
    batch_generate_video: Callable[[BatchGenerateVideoRequest], Awaitable[Any]]
    batch_generate_location_grid: Callable[[BatchGenerateLocationGridRequest], Awaitable[Any]]
    upload_to_replicate: Callable[[UploadToReplicateRequest], Awaitable[Any]]
    refine_video_prompts: Callable[[RefineVideoPromptsRequest], Awaitable[Any]]


def create_internal_generation_router(deps: InternalGenerationRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.post("/internal/generate-image")
    async def generate_image(req: GenerateImageRequest) -> Any:
        return await deps.generate_image(req)

    @router.post("/internal/generate-frame")
    async def generate_frame(req: GenerateFrameRequest) -> Any:
        return await deps.generate_frame(req)

    @router.post("/internal/edit-image")
    async def edit_image(req: EditImageRequest) -> Any:
        return await deps.edit_image(req)

    @router.post("/internal/fresh-generation")
    async def fresh_generation(req: FreshGenerationRequest) -> Any:
        return await deps.fresh_generation(req)

    @router.post("/internal/generate-image-xai")
    async def generate_image_xai(req: XAIImageRequest) -> Any:
        return await deps.generate_image_xai(req)

    @router.post("/internal/generate-video")
    async def generate_video(req: GenerateVideoRequest) -> Any:
        return await deps.generate_video(req)

    @router.post("/internal/generate-video-transition")
    async def generate_video_transition(req: GenerateVideoTransitionRequest) -> Any:
        return await deps.generate_video_transition(req)

    @router.post("/internal/extend-video")
    async def extend_video(req: ExtendVideoRequest) -> Any:
        return await deps.extend_video(req)

    @router.post("/internal/generate-location-grid")
    async def generate_location_grid(req: GenerateLocationGridRequest) -> Any:
        return await deps.generate_location_grid(req)

    @router.post("/internal/batch-generate-image")
    async def batch_generate_image(req: BatchGenerateImageRequest) -> Any:
        return await deps.batch_generate_image(req)

    @router.post("/internal/batch-generate-frame")
    async def batch_generate_frame(req: BatchGenerateFrameRequest) -> Any:
        return await deps.batch_generate_frame(req)

    @router.post("/internal/batch-generate-video")
    async def batch_generate_video(req: BatchGenerateVideoRequest) -> Any:
        return await deps.batch_generate_video(req)

    @router.post("/internal/batch-generate-location-grid")
    async def batch_generate_location_grid(req: BatchGenerateLocationGridRequest) -> Any:
        return await deps.batch_generate_location_grid(req)

    @router.post("/internal/upload-to-replicate")
    async def upload_to_replicate(req: UploadToReplicateRequest) -> Any:
        return await deps.upload_to_replicate(req)

    @router.post("/internal/refine-video-prompts")
    async def refine_video_prompts(req: RefineVideoPromptsRequest) -> Any:
        return await deps.refine_video_prompts(req)

    return router
