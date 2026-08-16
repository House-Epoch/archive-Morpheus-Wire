"""Resolve Story Atom binding metadata to Morpheus production artifacts.

The resolver never inspects story prose. It maps declared ids to files/URLs
already recorded in production_state (or explicit user-supplied assets).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pipeline.storyatom.packages.hashes import reference_binding_hash
from pipeline.storyatom.production_state import get_artifact, load_production_state

WAITING = "waiting_for_reference"


@dataclass(frozen=True)
class BindingRequirement:
    role: str
    keys: dict[str, str]
    required: bool = True


@dataclass
class ResolvedBindings:
    items: list[dict[str, Any]] = field(default_factory=list)
    missing: list[dict[str, Any]] = field(default_factory=list)
    digest: str = ""

    @property
    def complete(self) -> bool:
        return not self.missing

    def payload(self) -> dict[str, Any]:
        return {"items": list(self.items)}


def _file_digest(path: Path) -> str:
    if not path.is_file():
        return ""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _artifact_pointer(
    project_dir: Path,
    state: dict[str, Any],
    cid: str,
    *,
    field: str = "image_artifact_id",
) -> dict[str, str]:
    row = get_artifact(state, cid)
    rel = str(row.get(field) or row.get("image_artifact_id") or row.get("video_artifact_id") or "").strip()
    if not rel:
        for name in ("storage_object_path",):
            rel = str(row.get(name) or "").strip()
            if rel:
                break
    abs_path = (project_dir / rel) if rel and not Path(rel).is_absolute() else Path(rel) if rel else None
    digest = _file_digest(abs_path) if abs_path is not None else ""
    exists = bool(abs_path is not None and abs_path.is_file())
    return {
        "cid": cid,
        "path": rel,
        "digest": digest,
        "exists": exists,
        "status": str(row.get("status") or ""),
    }


def _pick_cast_cid(binding: dict[str, Any]) -> str:
    return str(
        binding.get("state_id")
        or binding.get("age_id")
        or binding.get("cast_id")
        or ""
    ).strip()


def binding_requirements(package: dict[str, Any]) -> list[BindingRequirement]:
    kind = str(package.get("package_kind") or "")
    reqs: list[BindingRequirement] = []
    if kind == "cast_base":
        if str(package.get("source_mode") or "") == "supplied":
            assets = package.get("reference_assets") or []
            if assets:
                reqs.append(
                    BindingRequirement(
                        role="supplied_root",
                        keys={"asset": str(assets[0])},
                        required=True,
                    )
                )
            else:
                reqs.append(
                    BindingRequirement(role="supplied_root", keys={"asset": ""}, required=True)
                )
        return reqs
    if kind == "cast_variant":
        reqs.append(
            BindingRequirement(
                role="parent",
                keys={"parent_package_id": str(package.get("parent_package_id") or "")},
                required=True,
            )
        )
        return reqs
    bindings = package.get("reference_bindings") if isinstance(package.get("reference_bindings"), dict) else {}
    for row in bindings.get("cast") or []:
        if not isinstance(row, dict) or not row.get("cast_id"):
            continue
        reqs.append(
            BindingRequirement(
                role="cast",
                keys={
                    "cast_id": str(row.get("cast_id") or ""),
                    "age_id": str(row.get("age_id") or ""),
                    "state_id": str(row.get("state_id") or ""),
                },
                required=True,
            )
        )
    for cid in bindings.get("presence") or []:
        reqs.append(
            BindingRequirement(
                role="presence",
                keys={"cid": str(cid)},
                required=False,
            )
        )
    for row in bindings.get("props") or []:
        if not isinstance(row, dict) or not row.get("prop_id"):
            continue
        reqs.append(
            BindingRequirement(
                role="prop",
                keys={
                    "prop_id": str(row.get("prop_id") or ""),
                    "mode_id": str(row.get("mode_id") or ""),
                },
                required=True,
            )
        )
    for cid in bindings.get("places") or []:
        reqs.append(
            BindingRequirement(role="place", keys={"cid": str(cid)}, required=True)
        )
    if kind == "clip":
        # Clip media manifest is frames_consumed. Other bindings are inspectable
        # provenance and must not block clip execution when frames exist.
        reqs = [
            BindingRequirement(role=req.role, keys=req.keys, required=False)
            for req in reqs
        ]
        for frame_id in package.get("frames_consumed") or []:
            reqs.append(
                BindingRequirement(
                    role="frame",
                    keys={"frame_id": str(frame_id)},
                    required=True,
                )
            )
    return reqs


def resolve_bindings(
    project_dir: Path | str,
    package: dict[str, Any],
    *,
    state: dict[str, Any] | None = None,
    package_artifacts: dict[str, str] | None = None,
) -> ResolvedBindings:
    root = Path(project_dir)
    production = state if state is not None else load_production_state(root)
    package_artifacts = package_artifacts or {}
    resolved = ResolvedBindings()
    for req in binding_requirements(package):
        pointer: dict[str, Any]
        if req.role == "parent":
            parent_id = req.keys.get("parent_package_id") or ""
            rel = package_artifacts.get(parent_id) or ""
            if not rel:
                parent_row = get_artifact(production, parent_id)
                rel = str(parent_row.get("image_artifact_id") or "").strip()
            pointer = {
                "role": "parent",
                "parent_package_id": parent_id,
                "path": rel,
                "digest": _file_digest(root / rel) if rel else "",
                "exists": bool(rel and (root / rel).is_file()),
            }
        elif req.role == "supplied_root":
            asset = req.keys.get("asset") or ""
            pointer = {
                "role": "supplied_root",
                "path": asset,
                "digest": _file_digest(root / asset) if asset else "",
                "exists": bool(asset and (root / asset).is_file()),
            }
        elif req.role == "cast":
            cid = _pick_cast_cid(req.keys)
            found = _artifact_pointer(root, production, cid)
            pointer = {"role": "cast", **req.keys, **found}
        elif req.role == "prop":
            cid = str(req.keys.get("mode_id") or req.keys.get("prop_id") or "")
            found = _artifact_pointer(root, production, cid)
            pointer = {"role": "prop", **req.keys, **found}
        elif req.role == "place":
            found = _artifact_pointer(root, production, req.keys["cid"])
            pointer = {"role": "place", **found}
        elif req.role == "presence":
            found = _artifact_pointer(root, production, req.keys["cid"])
            pointer = {"role": "presence", **found}
        elif req.role == "frame":
            found = _artifact_pointer(root, production, req.keys["frame_id"])
            pointer = {"role": "frame", **found}
        else:
            pointer = {"role": req.role, **req.keys, "exists": False, "path": ""}

        ok = bool(pointer.get("exists") and pointer.get("path"))
        if ok:
            resolved.items.append(pointer)
        elif req.required:
            resolved.missing.append(
                {
                    "role": req.role,
                    "keys": dict(req.keys),
                    "detail": f"required {req.role} artifact is not resolved",
                }
            )
        else:
            # Optional presence with no plate stays inspectable but does not block.
            resolved.items.append({**pointer, "optional_missing": True})
    resolved.digest = reference_binding_hash(resolved.payload())
    return resolved
