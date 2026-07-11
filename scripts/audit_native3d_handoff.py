"""Audit whether authored 3D intent survives into native Phase 5 references.

This is deliberately read-only. It can inspect legacy benchmark projects and
new native projects using raw JSON, so an outdated graph schema cannot hide the
handoff failure that the audit is meant to report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

CARDINALS = {"north", "east", "south", "west"}


def _mapping(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _nonzero_coordinates(value: Mapping[str, Any], *keys: str) -> bool:
    for key in keys:
        try:
            if abs(float(value.get(key) or 0.0)) > 1e-9:
                return True
        except (TypeError, ValueError):
            continue
    return False


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _reference_paths(prompt: Mapping[str, Any]) -> list[str]:
    paths: list[str] = []
    for key in ("ref_images", "reference_images"):
        for item in prompt.get(key) or []:
            if isinstance(item, str):
                paths.append(item.replace("\\", "/"))
            elif isinstance(item, Mapping) and item.get("path"):
                paths.append(str(item["path"]).replace("\\", "/"))
    manifest = _mapping(prompt.get("reference_manifest"))
    stack: list[Any] = [manifest]
    while stack:
        item = stack.pop()
        if isinstance(item, Mapping):
            path = item.get("path")
            if path:
                paths.append(str(path).replace("\\", "/"))
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return list(dict.fromkeys(paths))


def _is_native_previs(path: str) -> bool:
    value = path.lower().replace("\\", "/")
    return (
        ("frames/grounding/" in value and value.endswith("_cam.png"))
        or ("spatial/acts/" in value and ("clean" in value or value.endswith("pov.png")))
    )


def audit_project(project_dir: Path | str) -> dict[str, Any]:
    root = Path(project_dir).resolve()
    graph_path = root / "graph" / "narrative_graph.json"
    if not graph_path.is_file():
        raise FileNotFoundError(f"narrative graph not found: {graph_path}")
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    frames = _mapping(graph.get("frames"))
    order = [str(item) for item in graph.get("frame_order") or []]
    frame_ids = [item for item in order if item in frames]
    frame_ids.extend(key for key in frames if key not in set(frame_ids))

    placements_total = 0
    nonzero_placements = 0
    frames_with_placements = 0
    cameras_total = 0
    nonzero_cameras = 0
    authored_facing = Counter()
    persisted_facing = Counter()
    facing_mismatches: list[dict[str, str]] = []
    frames_with_grounding = 0
    frames_with_act_frame = 0
    act_lineage_errors: list[str] = []

    for frame_id in frame_ids:
        frame = _mapping(frames.get(frame_id))
        intent = _mapping(frame.get("scene_intent"))
        placements = [
            _mapping(item)
            for item in intent.get("placements") or []
            if isinstance(item, Mapping)
        ]
        if placements:
            frames_with_placements += 1
        placements_total += len(placements)
        nonzero_placements += sum(
            1
            for item in placements
            if _nonzero_coordinates(item, "x", "z", "elevation_m")
        )

        camera = _mapping(intent.get("camera"))
        if camera:
            cameras_total += 1
            if _nonzero_coordinates(camera, "x", "z", "elevation_m"):
                nonzero_cameras += 1
        authored = str(camera.get("facing") or "").strip().lower()
        persisted = str(frame.get("camera_facing") or "").strip().lower()
        if authored:
            authored_facing[authored] += 1
        if persisted:
            persisted_facing[persisted] += 1
        if authored in CARDINALS and persisted in CARDINALS and authored != persisted:
            facing_mismatches.append(
                {"frame_id": frame_id, "authored": authored, "persisted": persisted}
            )

        if frame.get("spatial_grounding"):
            frames_with_grounding += 1
        act_ref = _mapping(frame.get("act_frame"))
        if act_ref:
            frames_with_act_frame += 1
            rel = str(act_ref.get("act_frame_path") or "")
            path = root / rel if rel else None
            if path is None or not path.is_file():
                act_lineage_errors.append(f"{frame_id}: missing act_frame file {rel!r}")
            elif act_ref.get("act_frame_hash") and _sha256(path) != act_ref["act_frame_hash"]:
                act_lineage_errors.append(f"{frame_id}: act_frame hash mismatch")
            else:
                try:
                    from pipeline.spatial.act_frame import (
                        ActFramePayload,
                        validate_act_frame_lineage,
                    )

                    payload = ActFramePayload.model_validate(
                        json.loads(path.read_text(encoding="utf-8"))
                    )
                    for error in validate_act_frame_lineage(root, payload, ref=act_ref):
                        act_lineage_errors.append(f"{frame_id}: {error}")
                except Exception as exc:  # noqa: BLE001
                    act_lineage_errors.append(
                        f"{frame_id}: invalid act_frame ({type(exc).__name__}: {exc})"
                    )

    location_nodes = {
        **_mapping(graph.get("locations")),
        **_mapping(graph.get("sublocations")),
    }
    locations_with_construct = sum(
        1 for node in location_nodes.values() if _mapping(node).get("spatial_construct")
    )
    spatial_world = _mapping(graph.get("spatial_world"))
    world_constructs = _mapping(spatial_world.get("construct_ref_map"))

    prompts_found = 0
    prompts_with_native_previs = 0
    prompts_missing_native_previs: list[str] = []
    prompt_dir = root / "frames" / "prompts"
    for frame_id in frame_ids:
        prompt_path = prompt_dir / f"{frame_id}_image.json"
        if not prompt_path.is_file():
            continue
        prompts_found += 1
        try:
            prompt = json.loads(prompt_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            prompts_missing_native_previs.append(frame_id)
            continue
        if any(_is_native_previs(path) for path in _reference_paths(_mapping(prompt))):
            prompts_with_native_previs += 1
        else:
            prompts_missing_native_previs.append(frame_id)

    total = len(frame_ids)
    required_location_ids = {
        str(_mapping(frames[frame_id]).get("location_id") or "")
        for frame_id in frame_ids
    } - {""}
    complete = (
        total > 0
        and frames_with_placements == total
        and cameras_total == total
        and frames_with_act_frame == total
        and frames_with_grounding == total
        and not facing_mismatches
        and not act_lineage_errors
        and required_location_ids.issubset(world_constructs)
        and (prompts_found == 0 or prompts_with_native_previs == prompts_found)
    )
    return {
        "schema_version": "morpheus.native3d_handoff_audit/v1",
        "project_dir": str(root),
        "ready": complete,
        "frames": {
            "total": total,
            "with_placements": frames_with_placements,
            "placements_total": placements_total,
            "nonzero_placements": nonzero_placements,
            "with_cameras": cameras_total,
            "nonzero_camera_coordinates": nonzero_cameras,
            "with_act_frame": frames_with_act_frame,
            "with_spatial_grounding": frames_with_grounding,
        },
        "camera_facing": {
            "authored": dict(sorted(authored_facing.items())),
            "persisted": dict(sorted(persisted_facing.items())),
            "mismatch_count": len(facing_mismatches),
            "mismatches": facing_mismatches,
        },
        "locations": {
            "total": len(location_nodes),
            "with_node_construct": locations_with_construct,
            "world_construct_count": len(world_constructs),
            "required_by_frames": sorted(required_location_ids),
            "missing_world_constructs": sorted(required_location_ids - set(world_constructs)),
        },
        "image_prompts": {
            "found": prompts_found,
            "with_native_previs": prompts_with_native_previs,
            "missing_native_previs": prompts_missing_native_previs,
        },
        "lineage_errors": act_lineage_errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    report = audit_project(args.project_dir)
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")
    return 1 if args.strict and not report["ready"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
