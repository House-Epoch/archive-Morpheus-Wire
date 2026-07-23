"""O3 — act_frame.json storage + Phase 5 load contract.

One file per FrameNode records the exact in-process 3D solve and its
content-addressed render lineage. Text-only shells exist only in an explicitly
configured degraded mode.

Path (local cache / layout)::

    {project}/spatial/acts/{scene_id}/{beat_id}/{frame_id}/act_frame.json

Cloud keys (Q-B): graph holds storage keys only after upload; this module
writes/reads local paths for dev and Phase 5 resolution. A missing or stale
record blocks generation in the default native-required mode. FCW/text-only
generation exists only in an explicitly selected degraded mode.

No MapCog client here — pure path + JSON IO + load policy.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Mapping, Optional, Union

from pydantic import BaseModel, Field

from pipeline.graph.schema_support import ActFrameRef

logger = logging.getLogger("morpheuswire.act_frame")

ACT_FRAME_FILENAME = "act_frame.json"


class ActFramePayload(BaseModel):
    """Contents of ``act_frame.json``: exact native spatial realization."""

    schema_version: int = 2
    frame_id: str = ""
    beat_id: str = ""
    scene_id: str = ""
    # Spatial world/construct stamp. Required for native schema-v2 records.
    world_version: str = ""
    act_place_ref: str = ""
    coordinate_system: str = "morpheus_world_v1"
    location_construct_path: str = ""
    location_construct_hash: str = ""
    intent_hash: str = ""
    solve_hash: str = ""
    camera_facing: str = ""
    camera: dict[str, Any] = Field(default_factory=dict)
    cast_placement: list[dict[str, Any]] = Field(default_factory=list)
    prop_placement: list[dict[str, Any]] = Field(default_factory=list)
    # Prompt / identity refs for Phase 5 (no story LLM re-run)
    shot_description: str = ""
    lighting: str = ""
    emotion: str = ""
    background_visual_description: str = ""
    cast_ids: list[str] = Field(default_factory=list)
    prop_ids: list[str] = Field(default_factory=list)
    location_id: str = ""
    frame_prompt_node_id: str = ""
    reference_image_keys: list[str] = Field(default_factory=list)
    # Artifact paths relative to project (or cloud keys)
    pov_path: str = ""
    clean_pov_path: str = ""
    review_pov_path: str = ""
    plan_path: str = ""
    depth_path: str = ""
    segmentation_path: str = ""
    labels_path: str = ""
    artifacts: dict[str, dict[str, Any]] = Field(default_factory=dict)
    validation: dict[str, Any] = Field(default_factory=dict)
    source: str = ""  # native3d|degraded_text_only|manual
    meta: dict[str, Any] = Field(default_factory=dict)


def act_frame_dir(
    project_dir: Path | str,
    *,
    scene_id: str,
    beat_id: str,
    frame_id: str,
) -> Path:
    """Directory for one frame's act artifacts."""
    root = Path(project_dir)
    sid = _safe_seg(scene_id) or "scene"
    bid = _safe_seg(beat_id) or sid
    fid = _safe_seg(frame_id) or "frame"
    return root / "spatial" / "acts" / sid / bid / fid


def act_frame_path(
    project_dir: Path | str,
    *,
    scene_id: str,
    beat_id: str,
    frame_id: str,
) -> Path:
    return act_frame_dir(
        project_dir, scene_id=scene_id, beat_id=beat_id, frame_id=frame_id
    ) / ACT_FRAME_FILENAME


def _safe_seg(value: str) -> str:
    text = (value or "").strip().replace("\\", "/").split("/")[-1]
    text = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in text)
    return text.strip("._") or ""


def _rel(project_dir: Path, path: Path) -> str:
    try:
        return str(path.relative_to(project_dir)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def write_act_frame(
    project_dir: Path | str,
    payload: Union[ActFramePayload, Mapping[str, Any]],
    *,
    scene_id: str = "",
    beat_id: str = "",
    frame_id: str = "",
    project_id: str = "",
    stamp_cloud_keys: bool = True,
) -> ActFrameRef:
    """Write act_frame.json (local cache) and return an ActFrameRef for the graph.

    G-H7: always stamps deterministic ``storage_key`` / ``storage_bucket`` when
    ``stamp_cloud_keys`` is True. Upload is a separate step
    (``artifact_store.upload_act_artifacts``).
    """
    project_dir = Path(project_dir)
    if isinstance(payload, ActFramePayload):
        data = payload
    else:
        data = ActFramePayload.model_validate(dict(payload or {}))

    sid = scene_id or data.scene_id
    bid = beat_id or data.beat_id or sid
    fid = frame_id or data.frame_id
    if not fid:
        raise ValueError("write_act_frame requires frame_id")

    data.scene_id = sid
    data.beat_id = bid
    data.frame_id = fid
    if data.clean_pov_path and not data.pov_path:
        data.pov_path = data.clean_pov_path
    elif data.pov_path and not data.clean_pov_path:
        data.clean_pov_path = data.pov_path

    dest_dir = act_frame_dir(project_dir, scene_id=sid, beat_id=bid, frame_id=fid)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / ACT_FRAME_FILENAME
    dest.write_text(
        json.dumps(data.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    act_hash = hashlib.sha256(dest.read_bytes()).hexdigest()
    rel = _rel(project_dir, dest)
    ref = ActFrameRef(
        scene_id=sid,
        beat_id=bid,
        frame_id=fid,
        act_frame_path=rel,
        act_place_ref=data.act_place_ref,
        world_version=data.world_version,
        location_construct_path=data.location_construct_path,
        location_construct_hash=data.location_construct_hash,
        intent_hash=data.intent_hash,
        solve_hash=data.solve_hash,
        act_frame_hash=act_hash,
        pov_path=data.pov_path,
        clean_pov_path=data.clean_pov_path,
        review_pov_path=data.review_pov_path,
        plan_path=data.plan_path,
        depth_path=data.depth_path,
        segmentation_path=data.segmentation_path,
        labels_path=data.labels_path,
        artifacts=data.artifacts,
        status=(
            "stamped"
            if data.source.startswith(("native3d", "media3d", "mapcog"))
            else (data.source or "draft")
        ),
    )
    if stamp_cloud_keys:
        try:
            from pipeline.spatial.artifact_store import stamp_storage_keys_on_ref

            pid = (project_id or project_dir.name or "").strip()
            ref = stamp_storage_keys_on_ref(ref, project_id=pid)
        except Exception as exc:  # noqa: BLE001
            logger.debug("act_frame storage key stamp skipped: %s", exc)
    return ref


def load_act_frame(
    project_dir: Path | str,
    *,
    scene_id: str = "",
    beat_id: str = "",
    frame_id: str = "",
    ref: Optional[Union[ActFrameRef, Mapping[str, Any]]] = None,
    project_id: str = "",
    prefer_cloud: bool = False,
    cloud_store: Any = None,
) -> Optional[ActFramePayload]:
    """Load act_frame.json from local cache and/or cloud storage keys (G-H7).

    Order (default): local path → cloud via ``storage_key``.
    With ``prefer_cloud=True`` (post-H9): cloud first, then local cache.
    No external checkout is required. Missing returns ``None``; the caller's
    native-required policy decides whether to block or enter degraded mode.
    """
    project_dir = Path(project_dir)

    # Fast path: local file from layout / ref path
    path: Optional[Path] = None
    ref_data: Optional[ActFrameRef] = None

    if ref is not None:
        ref_data = ref if isinstance(ref, ActFrameRef) else ActFrameRef.model_validate(dict(ref))
        if ref_data.act_frame_path and not prefer_cloud:
            candidate = project_dir / ref_data.act_frame_path
            if candidate.is_file():
                path = candidate
        scene_id = scene_id or ref_data.scene_id
        beat_id = beat_id or ref_data.beat_id
        frame_id = frame_id or ref_data.frame_id

    if path is None and frame_id and not prefer_cloud:
        candidate = act_frame_path(
            project_dir,
            scene_id=scene_id or "scene",
            beat_id=beat_id or scene_id or "beat",
            frame_id=frame_id,
        )
        if candidate.is_file():
            path = candidate

    if path is not None and path.is_file() and not prefer_cloud:
        try:
            if ref_data is not None and ref_data.act_frame_hash:
                actual = hashlib.sha256(path.read_bytes()).hexdigest()
                if actual != ref_data.act_frame_hash:
                    raise ValueError(
                        f"act_frame hash mismatch: expected {ref_data.act_frame_hash}, got {actual}"
                    )
            raw = json.loads(path.read_text(encoding="utf-8"))
            return ActFramePayload.model_validate(raw if isinstance(raw, dict) else {})
        except Exception as exc:  # noqa: BLE001
            logger.warning("act_frame load failed at %s: %s", path, exc)
            # A stale local cache must not shadow a valid content-addressed
            # cloud copy carried by the graph ref.
            prefer_cloud = True

    # G-H7: cloud keys / prefer_cloud resolution
    try:
        from pipeline.spatial.artifact_store import load_act_frame_payload_cloud_first

        raw_dict = load_act_frame_payload_cloud_first(
            project_dir,
            ref=ref_data or ref,
            scene_id=scene_id,
            beat_id=beat_id,
            frame_id=frame_id,
            project_id=project_id or project_dir.name,
            store=cloud_store,
            prefer_cloud=prefer_cloud,
        )
        if raw_dict is not None:
            return ActFramePayload.model_validate(raw_dict)
    except Exception as exc:  # noqa: BLE001
        logger.debug("act_frame cloud resolve skipped: %s", exc)

    # prefer_cloud may have skipped local first — try local again
    if prefer_cloud and frame_id:
        candidate = act_frame_path(
            project_dir,
            scene_id=scene_id or "scene",
            beat_id=beat_id or scene_id or "beat",
            frame_id=frame_id,
        )
        if candidate.is_file():
            try:
                raw = json.loads(candidate.read_text(encoding="utf-8"))
                return ActFramePayload.model_validate(raw if isinstance(raw, dict) else {})
            except Exception as exc:  # noqa: BLE001
                logger.warning("act_frame load failed at %s: %s", candidate, exc)

    return None


def validate_act_frame_lineage(
    project_dir: Path | str,
    payload: ActFramePayload,
    *,
    ref: Optional[Union[ActFrameRef, Mapping[str, Any]]] = None,
) -> list[str]:
    """Validate construct and local artifact hashes before generation use."""
    project_dir = Path(project_dir)
    errors: list[str] = []

    def valid_digest(value: str) -> bool:
        text = str(value or "").strip().lower()
        return len(text) == 64 and all(ch in "0123456789abcdef" for ch in text)

    native_payload = str(payload.source or "").startswith("native3d")
    if native_payload:
        if payload.schema_version != 2:
            errors.append("native act_frame must use schema version 2")
        if payload.coordinate_system != "morpheus_world_v1":
            errors.append("native act_frame coordinate system mismatch")
        for field_name in ("location_construct_hash", "intent_hash", "solve_hash"):
            if not valid_digest(str(getattr(payload, field_name, "") or "")):
                errors.append(f"act_frame missing valid {field_name}")
        if not isinstance(payload.camera.get("authored_intent"), Mapping):
            errors.append("act_frame missing authored camera intent")
        if not payload.camera.get("eye") or not payload.camera.get("look_at"):
            errors.append("act_frame missing resolved camera eye/look_at")
    ref_obj = None
    if ref is not None:
        try:
            ref_obj = ref if isinstance(ref, ActFrameRef) else ActFrameRef.model_validate(ref)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"invalid act-frame ref: {exc}")
    if ref_obj is not None and ref_obj.act_frame_path and ref_obj.act_frame_hash:
        path = project_dir / ref_obj.act_frame_path
        if not path.is_file():
            errors.append(f"missing act_frame file: {ref_obj.act_frame_path}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != ref_obj.act_frame_hash:
            errors.append("act_frame content hash mismatch")
    if ref_obj is not None:
        for field_name in (
            "location_construct_path",
            "location_construct_hash",
            "intent_hash",
            "solve_hash",
        ):
            ref_value = str(getattr(ref_obj, field_name, "") or "")
            payload_value = str(getattr(payload, field_name, "") or "")
            if ref_value and ref_value != payload_value:
                errors.append(f"act_frame ref {field_name} mismatch")

    if payload.location_construct_path and payload.location_construct_hash:
        try:
            from pipeline.spatial.constructs import load_location_construct

            construct = load_location_construct(
                project_dir,
                location_id=payload.location_id,
                ref={
                    "location_id": payload.location_id,
                    "construct_path": payload.location_construct_path,
                    "construct_hash": payload.location_construct_hash,
                },
            )
            if construct is None:
                errors.append("location construct missing")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"location construct invalid: {exc}")
    else:
        errors.append("act_frame missing location construct lineage")

    for name, artifact in (payload.artifacts or {}).items():
        path_text = str((artifact or {}).get("path") or "")
        expected = str((artifact or {}).get("sha256") or "")
        if not path_text:
            errors.append(f"artifact {name} missing path")
            continue
        path = project_dir / path_text
        if not path.is_file():
            errors.append(f"artifact {name} missing: {path_text}")
            continue
        if expected and hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            errors.append(f"artifact {name} hash mismatch")
    if native_payload:
        for name, path_field in (
            ("clean_pov", "clean_pov_path"),
            ("review_pov", "review_pov_path"),
            ("plan", "plan_path"),
        ):
            record = (payload.artifacts or {}).get(name) or {}
            expected_path = str(getattr(payload, path_field, "") or "")
            record_path = str(record.get("path") or "")
            if not expected_path:
                errors.append(f"act_frame missing {path_field}")
            if not record_path:
                errors.append(f"act_frame missing artifact {name}")
            elif expected_path and record_path != expected_path:
                errors.append(f"artifact {name} path does not match {path_field}")
    if not payload.clean_pov_path:
        errors.append("act_frame missing clean_pov_path")
    return errors


def load_act_frame_for_generation(
    project_dir: Path | str,
    *,
    frame_id: str,
    scene_id: str = "",
    beat_id: str = "",
    ref: Optional[Union[ActFrameRef, Mapping[str, Any]]] = None,
    frame_node: Any = None,
    project_id: str = "",
    prefer_cloud: bool = False,
    cloud_store: Any = None,
) -> dict[str, Any]:
    """Phase 5 native lineage load policy (Q-E + G-H7).

    Returns::

        {
          "mode": "act_frame" | "missing_required" | "degraded_text_only",
          "act_frame": ActFramePayload | None,
          "prompt_seed": {shot_description, lighting, ...},
          "blocking": bool,
        }

    After H9, pass ``prefer_cloud=True`` (or set storage keys on ref) so
    resolution does not require a pre-existing local ``spatial/`` cache.
    """
    # Prefer explicit ref, then FrameNode.act_frame if present
    if ref is None and frame_node is not None:
        node_ref = getattr(frame_node, "act_frame", None)
        if node_ref is None and isinstance(frame_node, Mapping):
            node_ref = frame_node.get("act_frame")
        if node_ref:
            ref = node_ref
        if not scene_id:
            scene_id = str(
                getattr(frame_node, "scene_id", None)
                or (frame_node.get("scene_id") if isinstance(frame_node, Mapping) else "")
                or ""
            )
        if not beat_id:
            beat_id = str(
                getattr(frame_node, "parent_beat_id", None)
                or getattr(frame_node, "beat_id", None)
                or (frame_node.get("parent_beat_id") if isinstance(frame_node, Mapping) else "")
                or scene_id
            )

    # Prefer cloud when ref already carries a storage_key (post-H9 graph)
    use_cloud = prefer_cloud
    if not use_cloud and ref is not None:
        key = ""
        if isinstance(ref, Mapping):
            key = str(ref.get("storage_key") or ref.get("storageKey") or "")
        else:
            key = str(getattr(ref, "storage_key", "") or "")
        use_cloud = bool(key.strip())

    payload = load_act_frame(
        project_dir,
        scene_id=scene_id,
        beat_id=beat_id,
        frame_id=frame_id,
        ref=ref,
        project_id=project_id or Path(project_dir).name,
        prefer_cloud=use_cloud,
        cloud_store=cloud_store,
    )
    try:
        from pipeline.spatial.runtime_defaults import native_spatial_required

        required = native_spatial_required()
    except Exception:  # noqa: BLE001
        required = True
    if payload is None:
        seed = _prompt_seed_from_frame_node(frame_node)
        logger.info(
            "act_frame missing for %s (native3d required=%s)", frame_id, required,
        )
        out: dict[str, Any] = {
            "mode": "missing_required" if required else "degraded_text_only",
            "act_frame": None,
            "prompt_seed": seed,
            "blocking": required,
        }
        try:
            from pipeline.spatial.soft_fail import phase5_load_policy_dict

            policy = phase5_load_policy_dict(has_act_frame=False, frame_id=frame_id)
            out["softFail"] = policy.get("softFail")
        except Exception:  # noqa: BLE001
            pass
        return out

    lineage_errors = validate_act_frame_lineage(project_dir, payload, ref=ref)
    if lineage_errors:
        seed = _prompt_seed_from_frame_node(frame_node)
        logger.warning(
            "act_frame lineage invalid for %s (native3d required=%s): %s",
            frame_id,
            required,
            lineage_errors,
        )
        return {
            "mode": "invalid_required" if required else "degraded_text_only",
            "act_frame": None,
            "prompt_seed": seed,
            "blocking": required,
            "lineageErrors": lineage_errors,
        }

    seed = {
        "shot_description": payload.shot_description,
        "lighting": payload.lighting,
        "emotion": payload.emotion,
        "background_visual_description": payload.background_visual_description,
        "camera_facing": payload.camera_facing,
        "cast_ids": list(payload.cast_ids),
        "prop_ids": list(payload.prop_ids),
        "location_id": payload.location_id,
        "reference_image_keys": list(payload.reference_image_keys),
    }
    # Fall back to FrameNode fields when act_frame shell is sparse
    if frame_node is not None:
        node_seed = _prompt_seed_from_frame_node(frame_node)
        for key, value in node_seed.items():
            if not seed.get(key) and value:
                seed[key] = value

    stamp_lock: dict[str, Any] = {}
    try:
        from pipeline.spatial.stamp_policy import (
            stamp_geometry_present,
            prior_frame_may_override_geometry,
        )

        payload_dict = payload.model_dump(mode="json")
        locked = stamp_geometry_present(act_frame=payload_dict)
        stamp_lock = {
            "geometryLocked": locked,
            "priorFrameMayOverrideGeometry": (
                False if locked else prior_frame_may_override_geometry({})
            ),
        }
    except Exception:  # noqa: BLE001
        stamp_lock = {}

    return {
        "mode": "act_frame",
        "act_frame": payload,
        "prompt_seed": seed,
        "blocking": False,
        "stampLock": stamp_lock,
        "lineageErrors": [],
    }


def _prompt_seed_from_frame_node(frame_node: Any) -> dict[str, Any]:
    if frame_node is None:
        return {}
    if isinstance(frame_node, Mapping):
        data = frame_node
    else:
        data = {
            "shot_description": getattr(frame_node, "shot_description", "") or "",
            "lighting": getattr(frame_node, "lighting", "") or "",
            "emotion": getattr(frame_node, "emotion", "") or "",
            "background_visual_description": getattr(
                frame_node, "background_visual_description", ""
            )
            or "",
            "camera_facing": getattr(frame_node, "camera_facing", "") or "",
            "cast_ids": list(getattr(frame_node, "cast_ids", None) or []),
            "prop_ids": list(getattr(frame_node, "prop_ids", None) or []),
            "location_id": getattr(frame_node, "location_id", "") or "",
        }
    return {
        "shot_description": str(data.get("shot_description") or ""),
        "lighting": str(data.get("lighting") or ""),
        "emotion": str(data.get("emotion") or ""),
        "background_visual_description": str(
            data.get("background_visual_description") or ""
        ),
        "camera_facing": str(data.get("camera_facing") or ""),
        "cast_ids": list(data.get("cast_ids") or []),
        "prop_ids": list(data.get("prop_ids") or []),
        "location_id": str(data.get("location_id") or ""),
        "reference_image_keys": [],
    }


def attach_act_frame_ref_to_frame_node(frame_node: Any, ref: ActFrameRef) -> None:
    """Best-effort set FrameNode.act_frame when the field exists."""
    if frame_node is None:
        return
    if hasattr(frame_node, "act_frame"):
        try:
            frame_node.act_frame = ref
            return
        except Exception:  # noqa: BLE001
            pass
    if isinstance(frame_node, dict):
        frame_node["act_frame"] = ref.model_dump(mode="json")
