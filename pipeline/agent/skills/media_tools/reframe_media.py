"""reframe_media skill — timeline reframe via camera re-solve or crop/outpaint.

Path A (``camera_resolve``): on a direct graph-v5 project whose frame has a
validated act_frame with a stamped :class:`CameraPose`, the pan/tilt/zoom
delta is applied to the pose (pan mirrored onto the authored
``CameraIntent.azimuth_degrees``), the v5-aware camera wave re-renders the
previs and restamps the act_frame from the mutated pose, the graph is
persisted through the atomic v5 writer, and the frame is marked dirty
through the invalidation choke point so the dirty-scoped frame render
regenerates the image. A failed wave never reports success: ``resolve``
mode raises; ``auto`` mode falls through to Path B.

Path B (``crop`` / ``outpaint``): legacy lineage, degraded spatial, or no
stamped camera. ``zoom_factor > 1`` center-crops mechanically (aspect crops
via ``media.format_transforms``); widening (``zoom_factor < 1`` or a wider
target aspect) outpaints via ``run_edit_media`` with the ``reframe_outpaint``
preset. Output is always a versioned sibling — the source is never
overwritten.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import time
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from pipeline.agent.skills.media_tools._schema import MediaRef


logger = logging.getLogger("agent.skills.media_tools.reframe_media")


ReframeMode = Literal["auto", "resolve", "crop", "outpaint"]
ReframePath = Literal["camera_resolve", "crop", "outpaint"]

_ASPECT_SIZE_TOKENS = {
    "1:1": "square",
    "4:3": "landscape_4_3",
    "3:2": "landscape_3_2",
    "16:9": "landscape_16_9",
    "3:4": "portrait_3_4",
    "2:3": "portrait_2_3",
    "9:16": "portrait_9_16",
}


class ReframeMediaInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    media_ref: MediaRef
    pan_degrees: float = Field(default=0.0, ge=-180.0, le=180.0)
    tilt_degrees: float = Field(default=0.0, ge=-89.0, le=89.0)
    zoom_factor: float = Field(default=1.0, gt=0.0, le=8.0)
    target_aspect: str | None = Field(default=None, description="e.g. '16:9', '9:16', '1:1'")
    mode: ReframeMode = "auto"
    output_rel_path: str | None = None

    @model_validator(mode="after")
    def _requires_a_delta(self) -> "ReframeMediaInput":
        if (
            self.pan_degrees == 0.0
            and self.tilt_degrees == 0.0
            and self.zoom_factor == 1.0
            and not self.target_aspect
        ):
            raise ValueError(
                "reframe requires a camera delta (pan/tilt/zoom) or a target_aspect"
            )
        if self.target_aspect is not None and ":" not in self.target_aspect:
            raise ValueError("target_aspect must look like 'W:H', e.g. '16:9'")
        return self


class ReframeMediaResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source_media_ref: MediaRef
    output_media_ref: MediaRef | None
    output_rel_path: str
    path_used: ReframePath
    frame_id: str = ""
    marked_dirty: bool = False
    prediction_id: str | None = None
    model: str | None = None


def _frame_id_from_ref(media_ref: MediaRef) -> str:
    media_id = str(media_ref.media_id or "")
    if media_id.startswith("frame:"):
        return media_id.split(":", 1)[1]
    return ""


def _derive_output_rel(rel_path: str, suffix_tag: str) -> str:
    base, dot, ext = rel_path.rpartition(".")
    stem = base if dot else rel_path
    ts = time.strftime("%Y%m%d%H%M%S")
    final_ext = f".{ext}" if dot else ".png"
    return f"{stem}_{suffix_tag}_{ts}{final_ext}"


def _rotated_pose(pose: Any, *, pan_degrees: float, tilt_degrees: float, zoom_factor: float) -> Any:
    """Apply the mechanical delta to a stamped CameraPose.

    Canonical ``morpheus_world_v1`` poses are y-up; an explicit ``basis``
    (up vector) overrides the vertical axis so other conventions rotate
    around the correct plane.
    """
    eye = tuple(float(v) for v in pose.eye)
    target = tuple(float(v) for v in pose.target)
    up = tuple(float(v) for v in (pose.basis or (0.0, 1.0, 0.0)))
    vertical = max(range(3), key=lambda index: abs(up[index]))
    h1, h2 = (index for index in range(3) if index != vertical)
    delta = [target[index] - eye[index] for index in range(3)]
    yaw = math.radians(pan_degrees)
    cos_y, sin_y = math.cos(yaw), math.sin(yaw)
    a = delta[h1] * cos_y - delta[h2] * sin_y
    b = delta[h1] * sin_y + delta[h2] * cos_y
    horizontal = math.hypot(a, b)
    pitch = math.atan2(delta[vertical], horizontal) + math.radians(tilt_degrees)
    pitch = max(-math.radians(89.0), min(math.radians(89.0), pitch))
    distance = math.sqrt(sum(value * value for value in delta)) or 1.0
    heading = math.atan2(b, a)
    rotated = [0.0, 0.0, 0.0]
    rotated[h1] = distance * math.cos(pitch) * math.cos(heading)
    rotated[h2] = distance * math.cos(pitch) * math.sin(heading)
    rotated[vertical] = distance * math.sin(pitch)
    new_target = tuple(eye[index] + rotated[index] for index in range(3))
    new_fov = max(1.0, min(179.0, float(pose.fov_degrees) / float(zoom_factor)))
    return pose.model_copy(update={"target": new_target, "fov_degrees": new_fov})


def _resolvable_frame(graph: Any, frame_id: str) -> Any | None:
    if graph is None or not frame_id:
        return None
    for frame in getattr(graph, "frames", []) or []:
        if getattr(frame, "frame_id", "") == frame_id:
            act_frame = getattr(frame, "act_frame", None)
            if (
                act_frame is not None
                and getattr(act_frame, "status", "") == "validated"
                and getattr(act_frame, "camera", None) is not None
            ):
                return frame
            return None
    return None


def _solve_v5_scene(project_dir: Path, graph: Any, beat: Any, frame: Any) -> dict[str, Any]:
    """Re-solve one direct graph-v5 frame against its compiled construct."""
    from pipeline.spatial import native_provider
    from pipeline.spatial.constructs import load_location_construct

    location_id = str(frame.location_id or beat.sublocation_id or beat.location_id or "")
    node = next(
        (
            item
            for item in [*graph.sublocations, *graph.locations]
            if item.location_id == location_id
        ),
        None,
    )
    if node is None:
        raise ValueError(f"unknown location {location_id!r} for frame {frame.frame_id}")
    ref = node.spatial_construct
    construct = load_location_construct(
        project_dir,
        location_id=location_id,
        ref={
            "location_id": location_id,
            "construct_id": ref.construct_id,
            "construct_path": ref.canonical_path,
            "construct_hash": ref.construct_hash,
            "revision": ref.revision,
            "status": ref.status,
        },
    )
    if construct is None:
        raise ValueError(f"location construct missing for {location_id}")
    return native_provider.resolve_graph_v5_frame_scene(construct, graph, beat, frame)


def _restamp_v5_act_frame(project_dir: Path, graph: Any, frame: Any) -> dict[str, Any]:
    """V5-aware camera wave: re-solve, then restamp from the mutated pose.

    The intent re-solve only carries the pan (mirrored onto
    ``CameraIntent.azimuth_degrees``); exact tilt/zoom live solely on the
    stamped :class:`CameraPose`, so the solved camera is overridden with the
    mutated pose before the previs re-render — no content-hash-sensitive
    ``CameraIntent`` schema change. Frame mutations happen only after every
    provider step succeeded so a failed wave leaves the node untouched.
    """
    from pipeline.spatial import native_provider

    summary: dict[str, Any] = {
        "ok": False,
        "backend": "native3d_graph_v5",
        "stamped": 0,
        "frames": [],
        "errors": [],
    }
    health = native_provider.native3d_health()
    if not health.get("ok"):
        summary["errors"].append(
            f"native3d unavailable: {health.get('error') or 'unknown error'}"
        )
        return summary
    try:
        beat = next((item for item in graph.beats if item.beat_id == frame.beat_id), None)
        if beat is None:
            raise ValueError(f"unknown beat {frame.beat_id!r} for frame {frame.frame_id}")
        scene = dict(_solve_v5_scene(project_dir, graph, beat, frame))
        pose = frame.act_frame.camera
        up = tuple(float(v) for v in (pose.basis or (0.0, 1.0, 0.0)))
        # Canonical morpheus_world_v1 <-> engine transform is a z-negate.
        engine_eye = {"x": pose.eye[0], "y": pose.eye[1], "z": -pose.eye[2]}
        engine_look = {"x": pose.target[0], "y": pose.target[1], "z": -pose.target[2]}
        scene["render_camera"] = {
            "eye": engine_eye,
            "look": engine_look,
            "look_at": engine_look,
            "up": {"x": up[0], "y": up[1], "z": up[2]},
            "fov_deg": float(pose.fov_degrees),
        }
        canonical = dict(scene.get("canonical_camera") or {})
        canonical.update(
            {
                "eye": {"x": pose.eye[0], "y": pose.eye[1], "z": pose.eye[2]},
                "look_at": {"x": pose.target[0], "y": pose.target[1], "z": pose.target[2]},
                "fov_deg": float(pose.fov_degrees),
                "source": "reframe_pose_override",
            }
        )
        scene["canonical_camera"] = canonical
        rendered = native_provider.render_native_frame_artifacts(
            project_dir, frame_id=frame.frame_id, scene=scene
        )
        artifacts = dict(rendered.get("artifacts") or {})
        clean = dict(artifacts.get("clean_pov") or {})
        review = dict(artifacts.get("review_pov") or {})
        plan = dict(artifacts.get("plan") or {})
        act_rel = str(frame.act_frame.artifact_id or "")
        act_hash = str(frame.act_frame.content_hash or "")
        if act_rel:
            act_path = Path(project_dir) / act_rel
            try:
                payload = json.loads(act_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                payload = {}
            payload.update(
                {
                    "camera": canonical,
                    "clean_pov_path": clean.get("path") or payload.get("clean_pov_path"),
                    "review_pov_path": review.get("path") or payload.get("review_pov_path"),
                    "plan_path": plan.get("path") or payload.get("plan_path"),
                    "artifacts": artifacts or payload.get("artifacts"),
                    "source": "native3d_graph_v5_reframe",
                }
            )
            act_path.parent.mkdir(parents=True, exist_ok=True)
            act_path.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            act_hash = hashlib.sha256(act_path.read_bytes()).hexdigest()
        # All provider steps succeeded — stamp the node.
        if clean.get("path"):
            frame.act_frame.clean_pov_artifact_id = str(clean["path"])
            frame.act_frame.clean_pov_hash = str(clean.get("sha256") or "")
            frame.previs_artifact_id = str(clean["path"])
        if review.get("path"):
            frame.act_frame.review_pov_artifact_id = str(review["path"])
            frame.act_frame.review_pov_hash = str(review.get("sha256") or "")
        if plan.get("path"):
            frame.act_frame.plan_artifact_id = str(plan["path"])
            frame.act_frame.plan_hash = str(plan.get("sha256") or "")
        if act_hash:
            frame.act_frame.content_hash = act_hash
            frame.act_frame_hash = act_hash
        frame.act_frame.status = "validated"
        summary["ok"] = True
        summary["stamped"] = 1
        summary["frames"] = [frame.frame_id]
    except Exception as exc:  # noqa: BLE001 - wave failures surface via ok/errors
        summary["errors"].append(f"{frame.frame_id}: {type(exc).__name__}: {exc}")
    return summary


def _run_camera_wave(project_dir: Path, graph: Any, frame: Any) -> dict[str, Any]:
    """Dispatch the atomic place+camera wave for the graph's lineage."""
    from pipeline.graph.v5.models import NarrativeGraphV5

    if isinstance(graph, NarrativeGraphV5):
        return _restamp_v5_act_frame(project_dir, graph, frame)
    from pipeline.spatial import camera_wave

    # Legacy store lineage: place+camera is one atomic authored intent.
    return dict(
        camera_wave.run_place_and_camera_wave(
            project_dir, graph, frame_ids=[frame.frame_id]
        )
        or {}
    )


def _image_dimensions(path: str) -> tuple[int, int]:
    from PIL import Image

    with Image.open(path) as image:
        return int(image.width), int(image.height)


def _fallback_kind(inp: ReframeMediaInput, input_abs: str) -> ReframePath:
    if inp.mode == "crop":
        return "crop"
    if inp.mode == "outpaint":
        return "outpaint"
    if inp.zoom_factor > 1.0:
        return "crop"
    if inp.zoom_factor < 1.0:
        return "outpaint"
    # Aspect-only reframe: widening beyond the source frame needs new
    # content (outpaint); narrowing is a mechanical crop.
    try:
        width, height = _image_dimensions(input_abs)
    except Exception:  # noqa: BLE001 - videos / unreadable: prefer the mechanical path
        return "crop"
    aw, ah = (float(part) for part in str(inp.target_aspect).split(":", 1))
    return "outpaint" if (aw / ah) > (width / height) else "crop"


def _mechanical_crop(
    inp: ReframeMediaInput, input_abs: str, output_abs: str
) -> None:
    if inp.target_aspect:
        from media.format_transforms import convert_aspect_ratio

        convert_aspect_ratio(input_abs, output_abs, inp.target_aspect, mode="crop")
        return
    if inp.media_ref.kind != "image":
        raise ValueError("zoom-only reframe of video media requires target_aspect")
    from PIL import Image

    with Image.open(input_abs) as image:
        width, height = image.width, image.height
        crop_w = max(1, int(round(width / inp.zoom_factor)))
        crop_h = max(1, int(round(height / inp.zoom_factor)))
        # Pan/tilt shift the crop window across the freed margin
        # (+/-90 degrees maps to the full margin in that direction).
        shift_x = max(-1.0, min(1.0, inp.pan_degrees / 90.0))
        shift_y = max(-1.0, min(1.0, inp.tilt_degrees / 90.0))
        left = int(round((width - crop_w) * (0.5 + shift_x / 2.0)))
        top = int(round((height - crop_h) * (0.5 - shift_y / 2.0)))
        os.makedirs(os.path.dirname(output_abs), exist_ok=True)
        image.crop((left, top, left + crop_w, top + crop_h)).save(output_abs)


async def run_reframe_media(
    *,
    inp: ReframeMediaInput,
    project_dir: Path,
    graph: Any | None = None,
    sidecar_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> ReframeMediaResult:
    project_dir = Path(project_dir)
    frame_id = _frame_id_from_ref(inp.media_ref)

    # ── Path A: camera re-solve on the stamped act_frame pose ───────────
    frame = _resolvable_frame(graph, frame_id) if inp.mode in {"auto", "resolve"} else None
    if inp.mode == "resolve" and frame is None:
        raise ValueError(
            "mode='resolve' requires a direct graph-v5 frame with a validated "
            "act_frame and stamped camera pose"
        )
    if frame is not None:
        original_pose = frame.act_frame.camera
        original_azimuth = float(frame.camera.azimuth_degrees)
        frame.act_frame.camera = _rotated_pose(
            original_pose,
            pan_degrees=inp.pan_degrees,
            tilt_degrees=inp.tilt_degrees,
            zoom_factor=inp.zoom_factor,
        )
        # Mirror the pan onto the authored intent so a full re-solve from
        # intent agrees with the stamped pose. Tilt/zoom have no CameraIntent
        # fields — they survive only on the stamped pose the wave restamps
        # from, so an intent-only re-solve keeps just the pan.
        frame.camera.azimuth_degrees = (original_azimuth + inp.pan_degrees) % 360.0
        wave = _run_camera_wave(project_dir, graph, frame)
        if not wave.get("ok") or not int(wave.get("stamped") or 0):
            # Never report camera_resolve success on a failed wave, and never
            # mark_dirty — that would trigger a paid re-render of an
            # unchanged frame.
            frame.act_frame.camera = original_pose
            frame.camera.azimuth_degrees = original_azimuth
            errors = "; ".join(
                str(item) for item in wave.get("errors") or []
            ) or "wave stamped no frames"
            if inp.mode == "resolve":
                raise RuntimeError(f"camera re-solve failed for {frame_id}: {errors}")
            logger.warning(
                "reframe camera wave failed for %s (%s); falling back to crop/outpaint",
                frame_id,
                errors,
            )
        else:
            from pipeline.graph.v5.models import NarrativeGraphV5

            if isinstance(graph, NarrativeGraphV5):
                # Persist the mutated pose through the v5 atomic writer
                # BEFORE mark_dirty: the invalidation choke point reloads
                # from disk and would otherwise discard the in-memory
                # mutation (the writer restamps the content hash).
                from web.workspace_graph_v5 import _write_graph_v5

                _write_graph_v5(Path(project_dir), graph)
            from pipeline.graph.v5.invalidation import mark_dirty

            mark_dirty(
                project_dir,
                kind="frame",
                target_id=frame_id,
                reason="reframe",
                source="media_tools",
            )
            return ReframeMediaResult(
                source_media_ref=inp.media_ref,
                output_media_ref=None,
                output_rel_path="",
                path_used="camera_resolve",
                frame_id=frame_id,
                marked_dirty=True,
            )

    # ── Path B: mechanical crop or outpaint fallback ────────────────────
    input_abs = os.path.join(str(project_dir), inp.media_ref.rel_path)
    if not os.path.exists(input_abs):
        raise FileNotFoundError(f"source media missing: {input_abs}")
    output_rel = inp.output_rel_path or _derive_output_rel(inp.media_ref.rel_path, "reframe")
    kind = _fallback_kind(inp, input_abs)
    if kind == "crop":
        _mechanical_crop(inp, input_abs, os.path.join(str(project_dir), output_rel))
        output_ref = MediaRef(
            project_id=inp.media_ref.project_id,
            media_id=f"{inp.media_ref.media_id}@reframe_crop_{int(time.time())}",
            kind=inp.media_ref.kind,
            rel_path=output_rel,
        )
        return ReframeMediaResult(
            source_media_ref=inp.media_ref,
            output_media_ref=output_ref,
            output_rel_path=output_rel,
            path_used="crop",
            frame_id=frame_id,
        )

    if inp.media_ref.kind != "image":
        raise ValueError("outpaint reframe supports image media only")
    from pipeline.agent.skills.media_tools.edit_media import EditMediaInput, run_edit_media
    from pipeline.ensemble.edit_presets import render_preset

    size = _ASPECT_SIZE_TOKENS.get(str(inp.target_aspect or ""), "landscape_16_9")
    edit_result = await run_edit_media(
        inp=EditMediaInput(
            media_ref=inp.media_ref,
            user_prompt=render_preset("reframe_outpaint"),
            output_rel_path=output_rel,
            size=size,
        ),
        project_dir=project_dir,
        sidecar_url=sidecar_url,
        http_client=http_client,
    )
    return ReframeMediaResult(
        source_media_ref=inp.media_ref,
        output_media_ref=edit_result.media_ref,
        output_rel_path=edit_result.output_rel_path,
        path_used="outpaint",
        frame_id=frame_id,
        prediction_id=edit_result.prediction_id,
        model=edit_result.model,
    )
