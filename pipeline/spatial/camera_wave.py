"""D5 — S-CAM camera forms + act_frame stamp write (mock-capable).

Builds camera layer after place forms. Stores act_frame.json + empty PNG
placeholders under project spatial/acts when MapCog render is unavailable.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from pipeline.spatial.act_frame import (
    ActFramePayload,
    attach_act_frame_ref_to_frame_node,
    write_act_frame,
)
from pipeline.spatial.artifact_store import stamp_storage_keys_on_ref


def build_camera_form_for_frame(
    graph: Any,
    frame_id: str,
    *,
    world_version: Any = 1,
    act_place_ref: str = "",
    project_token: str = "",
) -> dict[str, Any]:
    frames = getattr(graph, "frames", None) or {}
    frame = frames.get(frame_id) if isinstance(frames, Mapping) else None
    if frame is None:
        raise ValueError(f"unknown frame {frame_id}")

    beat_id = str(getattr(frame, "parent_beat_id", None) or "")
    cast_ids = list(getattr(frame, "cast_ids", None) or [])
    # Cannot invent cast ids not already on place layer
    look = cast_ids[0] if cast_ids else "scene"
    facing = str(getattr(frame, "camera_facing", None) or "south")
    kind = str(getattr(frame, "visual_flow_element", None) or "medium")

    return {
        "project_token": project_token or "mw_local",
        "world_version": world_version,
        "run_id": "cam_wave",
        "frames": [
            {
                "frame_id": frame_id,
                "beat_id": beat_id,
                "rank": int(getattr(frame, "rank", 1) or 1),
                "shot_kind_hint": kind,
                "cam_direction_hint": facing,
                "target_focus": look,
                "act_place_ref": act_place_ref or f"place:{frame_id}",
            }
        ],
        "options": {
            "max_cameras_per_beat": 3,
            "render_primary": True,
            "include_plan": True,
        },
    }


def mock_camera_stamp(
    frame_id: str,
    *,
    beat_id: str = "",
    scene_id: str = "",
    world_version: Any = 1,
    cast_ids: Optional[Sequence[str]] = None,
    camera_facing: str = "south",
    shot_description: str = "",
) -> ActFramePayload:
    cast_placement = [
        {
            "id": cid,
            "world_facing": 180,
            "posture": "standing",
            "screen": {"position": "center", "depth": "mid"},
        }
        for cid in (cast_ids or [])
    ]
    return ActFramePayload(
        schema_version=1,
        frame_id=frame_id,
        beat_id=beat_id,
        scene_id=scene_id,
        world_version=str(world_version),
        act_place_ref=f"place:{frame_id}",
        camera_facing=camera_facing or "south",
        camera={"fov": 40, "shot_kind": "medium"},
        cast_placement=cast_placement,
        prop_placement=[],
        shot_description=shot_description,
        cast_ids=list(cast_ids or []),
        source="mapcog_mock",
        meta={"take": "take_primary", "rank": 1},
    )


def store_act_frame_for_frame(
    project_dir: Path | str,
    graph: Any,
    frame_id: str,
    *,
    world_version: Any = 1,
    write_png_placeholders: bool = True,
) -> dict[str, Any]:
    """Write act_frame.json + optional empty PNG placeholders; attach ref on graph."""
    project_dir = Path(project_dir)
    frames = getattr(graph, "frames", None) or {}
    frame = frames.get(frame_id)
    if frame is None:
        raise ValueError(f"unknown frame {frame_id}")

    beat_id = str(getattr(frame, "parent_beat_id", None) or "")
    scene_id = str(getattr(frame, "scene_id", None) or beat_id)
    cast_ids = list(getattr(frame, "cast_ids", None) or [])
    facing = str(getattr(frame, "camera_facing", None) or "south")
    shot = str(getattr(frame, "narrative_beat", None) or getattr(frame, "shot_description", None) or "")

    payload = mock_camera_stamp(
        frame_id,
        beat_id=beat_id,
        scene_id=scene_id,
        world_version=world_version,
        cast_ids=cast_ids,
        camera_facing=facing,
        shot_description=shot,
    )
    # Paths for previs
    from pipeline.spatial.act_frame import act_frame_dir

    dest = act_frame_dir(
        project_dir, scene_id=scene_id or "scene", beat_id=beat_id or scene_id, frame_id=frame_id
    )
    dest.mkdir(parents=True, exist_ok=True)
    pov = dest / "pov.png"
    plan = dest / "plan.png"
    if write_png_placeholders:
        # Minimal valid-ish PNG header bytes so media paths exist
        png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 20
        if not pov.is_file():
            pov.write_bytes(png)
        if not plan.is_file():
            plan.write_bytes(png)
    payload.pov_path = str(pov.relative_to(project_dir)).replace("\\", "/")
    payload.plan_path = str(plan.relative_to(project_dir)).replace("\\", "/")

    ref = write_act_frame(
        project_dir,
        payload,
        scene_id=scene_id,
        beat_id=beat_id,
        frame_id=frame_id,
        project_id=project_dir.name,
    )
    ref = stamp_storage_keys_on_ref(ref, project_id=project_dir.name)
    ref.pov_path = payload.pov_path
    ref.plan_path = payload.plan_path
    ref.status = "stamped"
    attach_act_frame_ref_to_frame_node(frame, ref)
    # Mirror facing onto frame for prompt assemblers
    if hasattr(frame, "camera_facing") and payload.camera_facing:
        try:
            frame.camera_facing = payload.camera_facing
        except Exception:  # noqa: BLE001
            pass

    return {
        "frameId": frame_id,
        "actFramePath": ref.act_frame_path,
        "storageKey": ref.storage_key,
        "povPath": ref.pov_path,
        "planPath": ref.plan_path,
        "cameraFacing": payload.camera_facing,
        "worldVersion": str(world_version),
    }


def _decode_png_b64(data: Any) -> Optional[bytes]:
    if not data:
        return None
    import base64

    raw = str(data).strip()
    if raw.startswith("data:"):
        raw = raw.split(",", 1)[-1]
    try:
        return base64.b64decode(raw)
    except Exception:  # noqa: BLE001
        return None


def _apply_live_camera_response(
    project_dir: Path,
    graph: Any,
    frame_id: str,
    cam_resp: Mapping[str, Any],
    *,
    world_version: Any,
) -> dict[str, Any]:
    """Map MapCog acts/camera response → act_frame.json + PNG files."""
    frames_out = cam_resp.get("frames") or []
    fr_data = None
    for fr in frames_out:
        if isinstance(fr, Mapping) and str(fr.get("frame_id") or "") == frame_id:
            fr_data = fr
            break
    if fr_data is None and frames_out and isinstance(frames_out[0], Mapping):
        fr_data = frames_out[0]
    if not isinstance(fr_data, Mapping):
        return store_act_frame_for_frame(
            project_dir, graph, frame_id, world_version=world_version
        )

    stamp = fr_data.get("stamp") if isinstance(fr_data.get("stamp"), Mapping) else {}
    previs = fr_data.get("previs") if isinstance(fr_data.get("previs"), Mapping) else {}
    frame = (getattr(graph, "frames", None) or {}).get(frame_id)
    beat_id = str(getattr(frame, "parent_beat_id", None) or "") if frame else ""
    scene_id = str(getattr(frame, "scene_id", None) or beat_id) if frame else ""
    cast_ids = list(getattr(frame, "cast_ids", None) or []) if frame else []

    cast_placement = []
    cast_map = stamp.get("cast") if isinstance(stamp.get("cast"), Mapping) else {}
    for cid, cdata in cast_map.items():
        if isinstance(cdata, Mapping):
            cast_placement.append({"id": cid, **dict(cdata)})
        else:
            cast_placement.append({"id": cid})

    payload = ActFramePayload(
        schema_version=1,
        frame_id=frame_id,
        beat_id=beat_id,
        scene_id=scene_id,
        world_version=str(
            stamp.get("mapcog_world_version") or stamp.get("world_version") or world_version
        ),
        act_place_ref=str(stamp.get("act_place_ref") or fr_data.get("act_place_ref") or ""),
        camera_facing=str(stamp.get("camera_facing") or ""),
        camera=dict(stamp.get("camera") or {}) if isinstance(stamp.get("camera"), Mapping) else {},
        cast_placement=cast_placement or [
            {"id": c} for c in cast_ids
        ],
        prop_placement=[],
        shot_description=str(getattr(frame, "narrative_beat", None) or "") if frame else "",
        cast_ids=cast_ids,
        source="mapcog",
        meta={
            "camera_take_id": fr_data.get("camera_take_id") or stamp.get("camera_take_id"),
            "live": True,
        },
    )

    from pipeline.spatial.act_frame import act_frame_dir

    dest = act_frame_dir(
        project_dir,
        scene_id=scene_id or "scene",
        beat_id=beat_id or scene_id or "beat",
        frame_id=frame_id,
    )
    dest.mkdir(parents=True, exist_ok=True)
    pov_bytes = _decode_png_b64(
        previs.get("pov_png_base64") or previs.get("povPngBase64")
    )
    plan_bytes = _decode_png_b64(
        previs.get("plan_png_base64") or previs.get("planPngBase64")
    )
    pov = dest / "pov.png"
    plan = dest / "plan.png"
    if pov_bytes:
        pov.write_bytes(pov_bytes)
    elif not pov.is_file():
        pov.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 24)
    if plan_bytes:
        plan.write_bytes(plan_bytes)
    elif not plan.is_file():
        plan.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 24)
    payload.pov_path = str(pov.relative_to(project_dir)).replace("\\", "/")
    payload.plan_path = str(plan.relative_to(project_dir)).replace("\\", "/")

    ref = write_act_frame(
        project_dir,
        payload,
        scene_id=scene_id,
        beat_id=beat_id,
        frame_id=frame_id,
        project_id=project_dir.name,
    )
    ref = stamp_storage_keys_on_ref(ref, project_id=project_dir.name)
    ref.pov_path = payload.pov_path
    ref.plan_path = payload.plan_path
    ref.status = "stamped"
    if frame is not None:
        attach_act_frame_ref_to_frame_node(frame, ref)
        if hasattr(frame, "camera_facing") and payload.camera_facing:
            try:
                frame.camera_facing = payload.camera_facing
            except Exception:  # noqa: BLE001
                pass
    return {
        "frameId": frame_id,
        "actFramePath": ref.act_frame_path,
        "storageKey": ref.storage_key,
        "povPath": ref.pov_path,
        "planPath": ref.plan_path,
        "cameraFacing": payload.camera_facing,
        "worldVersion": payload.world_version,
        "source": "mapcog_live",
    }


def _existing_act_place_ref(project_dir: Path, graph: Any, frame_id: str) -> str:
    """Prefer stored act_frame place ref when camera-only re-run."""
    try:
        from pipeline.spatial.act_frame import load_act_frame

        frame = (getattr(graph, "frames", None) or {}).get(frame_id)
        beat_id = str(getattr(frame, "parent_beat_id", None) or "") if frame else ""
        scene_id = str(getattr(frame, "scene_id", None) or beat_id) if frame else ""
        payload = load_act_frame(
            project_dir,
            scene_id=scene_id or "scene",
            beat_id=beat_id or scene_id or "beat",
            frame_id=frame_id,
        )
        if payload is not None:
            ref = str(getattr(payload, "act_place_ref", None) or "")
            if ref:
                return ref
            if isinstance(payload, Mapping):
                return str(payload.get("act_place_ref") or "")
    except Exception:  # noqa: BLE001
        pass
    return f"place:{frame_id}"


def run_place_and_camera_wave(
    project_dir: Path | str,
    graph: Any,
    *,
    pin: Optional[Mapping[str, Any]] = None,
    force_mock: bool = False,
    frame_ids: Optional[Sequence[str]] = None,
    camera_only: bool = False,
) -> dict[str, Any]:
    """D4+D5: place forms → MapCog place/camera when live → act_frame storage.

    D6: pass ``frame_ids`` to limit the wave; ``camera_only=True`` skips place
    and never triggers world export (caller responsibility).
    """
    from pipeline.spatial.frame_act_form import (
        build_place_form_for_frame,
        build_place_forms_for_project,
        write_place_forms,
    )
    from pipeline.spatial.mapcog_client import MapCogClient, MapCogError, MapCogUnavailable
    from pipeline.spatial.world_export import load_world_pin

    project_dir = Path(project_dir)
    pin = dict(pin or load_world_pin(project_dir) or {})
    world_version = pin.get("world_version") or 1
    cref = pin.get("construct_ref_map") or {}
    token = str(pin.get("project_token") or f"mw_{project_dir.name}")

    order_all = list(
        getattr(graph, "frame_order", None) or (getattr(graph, "frames", None) or {}).keys()
    )
    if frame_ids is not None:
        want = {str(f) for f in frame_ids}
        order = [fid for fid in order_all if str(fid) in want]
        # include explicit ids even if not in order_all
        for fid in frame_ids:
            if str(fid) not in {str(x) for x in order} and str(fid) in (
                getattr(graph, "frames", None) or {}
            ):
                order.append(str(fid))
    else:
        order = order_all

    forms = []
    if not camera_only:
        if frame_ids is not None:
            forms = [
                build_place_form_for_frame(
                    graph,
                    fid,
                    world_version=world_version,
                    construct_ref_map=cref,
                    project_token=token,
                )
                for fid in order
            ]
            write_place_forms(project_dir, forms)
        else:
            forms = build_place_forms_for_project(
                graph,
                world_version=world_version,
                construct_ref_map=cref,
                project_token=token,
            )
            write_place_forms(project_dir, forms)

    use_live = False
    client: Optional[MapCogClient] = None
    if not force_mock:
        client = MapCogClient(project_id=project_dir.name, run_id="acts_wave")
        if client.configured():
            health = client.health()
            use_live = health.ok

    stamped: list[dict[str, Any]] = []
    live_place_ok = 0
    live_cam_ok = 0

    for fid in order:
        try:
            if use_live and client is not None:
                act_place_ref = _existing_act_place_ref(project_dir, graph, fid)
                if not camera_only:
                    form = build_place_form_for_frame(
                        graph,
                        fid,
                        world_version=world_version,
                        construct_ref_map=cref,
                        project_token=token,
                    )
                    # MapCog place expects beats[] at top level in contract fixtures
                    place_body = {
                        "project_token": token,
                        "world_version": world_version,
                        "run_id": client.run_id,
                        "beats": [
                            {
                                "beat_id": form.get("beat_id") or fid,
                                "marker": form.get("marker") or fid,
                                "location_id": form.get("location_id") or "",
                                "event": (
                                    ((form.get("act") or {}).get("act_instance") or {})
                                    .get("beats")
                                    or [{}]
                                )[0].get("event")
                                or fid,
                                "cast": [
                                    {"id": it["id"], "name": it.get("name") or it["id"]}
                                    for it in (
                                        ((form.get("act") or {}).get("act_instance") or {}).get(
                                            "items"
                                        )
                                        or []
                                    )
                                    if it.get("kind") == "person"
                                ],
                                "props": [
                                    {"id": it["id"], "name": it.get("name") or it["id"]}
                                    for it in (
                                        ((form.get("act") or {}).get("act_instance") or {}).get(
                                            "items"
                                        )
                                        or []
                                    )
                                    if it.get("kind") == "object"
                                ],
                            }
                        ],
                        "options": {"resolve": True, "reject_cameras": True},
                    }
                    try:
                        place_resp = client.acts_place(place_body)
                        live_place_ok += 1
                        act_place_ref = ""
                        for b in place_resp.get("beats") or []:
                            if isinstance(b, Mapping):
                                act_place_ref = str(b.get("act_place_ref") or "")
                                break
                        act_place_ref = act_place_ref or f"place:{fid}"
                    except (MapCogError, MapCogUnavailable) as exc:
                        stamped.append(
                            {
                                **store_act_frame_for_frame(
                                    project_dir, graph, fid, world_version=world_version
                                ),
                                "placeError": str(exc)[:200],
                                "source": "mock_after_place_fail",
                            }
                        )
                        continue

                cam_body = build_camera_form_for_frame(
                    graph,
                    fid,
                    world_version=world_version,
                    act_place_ref=act_place_ref or f"place:{fid}",
                    project_token=token,
                )
                try:
                    cam_resp = client.acts_camera(cam_body)
                    live_cam_ok += 1
                    stamped.append(
                        _apply_live_camera_response(
                            project_dir,
                            graph,
                            fid,
                            cam_resp,
                            world_version=world_version,
                        )
                    )
                except (MapCogError, MapCogUnavailable) as exc:
                    stamped.append(
                        {
                            **store_act_frame_for_frame(
                                project_dir, graph, fid, world_version=world_version
                            ),
                            "cameraError": str(exc)[:200],
                            "source": "mock_after_camera_fail",
                        }
                    )
            else:
                stamped.append(
                    store_act_frame_for_frame(
                        project_dir, graph, fid, world_version=world_version
                    )
                )
        except Exception as exc:  # noqa: BLE001 — per-frame soft continue
            stamped.append({"frameId": fid, "error": str(exc)[:200], "status": "failed"})

    summary = {
        "ok": True,
        "placeForms": len(forms),
        "stamped": len([s for s in stamped if not s.get("error") or s.get("actFramePath")]),
        "failed": len([s for s in stamped if s.get("status") == "failed" and not s.get("actFramePath")]),
        "frames": stamped,
        "frameIds": list(order),
        "cameraOnly": bool(camera_only),
        "worldExported": False,
        "worldVersion": world_version,
        "live": use_live,
        "livePlaceOk": live_place_ok,
        "liveCameraOk": live_cam_ok,
        "stepType": "spatial.camera_frames" if camera_only else "spatial.place_frames",
    }
    out = project_dir / "spatial" / "acts_wave_summary.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


__all__ = [
    "build_camera_form_for_frame",
    "mock_camera_stamp",
    "run_place_and_camera_wave",
    "store_act_frame_for_frame",
]
