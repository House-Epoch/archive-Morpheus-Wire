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
VIDEO_V2_SCHEMA = "storyatom.video_generation.v2"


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
    def complete(self) -> bool: return not self.missing
    def payload(self) -> dict[str, Any]: return {"items": list(self.items)}


def _file_digest(path: Path) -> str:
    if not path.is_file(): return ""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""): hasher.update(chunk)
    return hasher.hexdigest()


def _artifact_pointer(project_dir: Path, state: dict[str, Any], cid: str, *, field: str = "image_artifact_id") -> dict[str, str]:
    row = get_artifact(state, cid)
    rel = str(row.get(field) or row.get("image_artifact_id") or row.get("video_artifact_id") or "").strip()
    if not rel: rel = str(row.get("storage_object_path") or "").strip()
    abs_path = (project_dir / rel) if rel and not Path(rel).is_absolute() else Path(rel) if rel else None
    digest = _file_digest(abs_path) if abs_path is not None else ""
    exists = bool(abs_path is not None and abs_path.is_file())
    return {"cid": cid, "path": rel, "digest": digest, "exists": exists, "status": str(row.get("status") or "")}


def _pick_cast_cid(binding: dict[str, Any]) -> str:
    return str(binding.get("state_id") or binding.get("age_id") or binding.get("cast_id") or "").strip()


def _v2_requirements(package: dict[str, Any]) -> list[BindingRequirement]:
    refs = package.get("references") if isinstance(package.get("references"), dict) else {}
    reqs: list[BindingRequirement] = []
    for required, source in ((True, refs.get("required")), (False, refs.get("optional"))):
        for row in source or []:
            if not isinstance(row, dict): continue
            role = str(row.get("role") or "").strip(); keys = {"reference_role": role}
            declared_required = required or bool(row.get("required"))
            if role in {"opening_anchor", "intermediate_anchor", "terminal_anchor"}:
                keys["frame_id"] = str(row.get("frame_id") or row.get("reference_id") or "")
                reqs.append(BindingRequirement("frame", keys, required=declared_required))
            elif role in {"cast_state", "cast_identity"}:
                keys.update({
                    "cast_id": str(row.get("entity_id") or row.get("cast_id") or ""),
                    "age_id": str(row.get("age_id") or ""),
                    "state_id": str(row.get("state_id") or row.get("reference_id") or "") if role == "cast_state" else "",
                })
                reqs.append(BindingRequirement("cast", keys, required=declared_required))
            elif role == "extra_identity":
                keys["cid"] = str(row.get("entity_id") or row.get("reference_id") or "")
                reqs.append(BindingRequirement("extra", keys, required=declared_required))
            elif role == "prop_reference":
                keys.update({"prop_id": str(row.get("entity_id") or row.get("reference_id") or ""), "mode_id": str(row.get("mode_id") or "")})
                reqs.append(BindingRequirement("prop", keys, required=declared_required))
            elif role == "location_reference":
                keys["cid"] = str(row.get("entity_id") or row.get("reference_id") or "")
                reqs.append(BindingRequirement("place", keys, required=declared_required))
            elif declared_required:
                reqs.append(BindingRequirement("unsupported_v2_reference", {**keys, "cid": str(row.get("reference_id") or "")}, required=True))
    return reqs


def binding_requirements(package: dict[str, Any]) -> list[BindingRequirement]:
    kind = str(package.get("package_kind") or "")
    if kind == "clip" and str(package.get("schema") or "") == VIDEO_V2_SCHEMA: return _v2_requirements(package)
    reqs: list[BindingRequirement] = []
    if kind == "cast_base":
        if str(package.get("source_mode") or "") == "supplied":
            assets = package.get("reference_assets") or []
            reqs.append(BindingRequirement(role="supplied_root", keys={"asset": str(assets[0]) if assets else ""}, required=True))
        return reqs
    if kind == "cast_variant":
        reqs.append(BindingRequirement(role="parent", keys={"parent_package_id": str(package.get("parent_package_id") or "")}, required=True)); return reqs
    bindings = package.get("reference_bindings") if isinstance(package.get("reference_bindings"), dict) else {}
    for row in bindings.get("cast") or []:
        if isinstance(row, dict) and row.get("cast_id"):
            reqs.append(BindingRequirement("cast", {"cast_id": str(row.get("cast_id") or ""), "age_id": str(row.get("age_id") or ""), "state_id": str(row.get("state_id") or "")}, True))
    for cid in bindings.get("presence") or []: reqs.append(BindingRequirement("presence", {"cid": str(cid)}, False))
    for row in bindings.get("props") or []:
        if isinstance(row, dict) and row.get("prop_id"):
            reqs.append(BindingRequirement("prop", {"prop_id": str(row.get("prop_id") or ""), "mode_id": str(row.get("mode_id") or "")}, True))
    for cid in bindings.get("places") or []: reqs.append(BindingRequirement("place", {"cid": str(cid)}, True))
    if kind == "clip":
        reqs = [BindingRequirement(req.role, req.keys, False) for req in reqs]
        for frame_id in package.get("frames_consumed") or []:
            reqs.append(BindingRequirement("frame", {"frame_id": str(frame_id), "reference_role": "legacy_frame"}, True))
    return reqs


def _apply_v2_capacity_guard(package: dict[str, Any], resolved: ResolvedBindings) -> None:
    """Fail before generation if required Story Atom images cannot fit the handler.

    This is transport validation, not planning. Story Atom chose every required
    reference. Morpheus may omit optional plates, but it may not choose one
    required anchor/state image to sacrifice for another.
    """
    if str(package.get("schema") or "") != VIDEO_V2_SCHEMA:
        return
    from pipeline.storyatom.packages.video_capabilities import default_video_capabilities

    capabilities = default_video_capabilities()
    required_paths = list(dict.fromkeys(
        str(row.get("path") or "").strip()
        for row in resolved.items
        if row.get("binding_required") and row.get("exists") and str(row.get("path") or "").strip()
    ))
    if len(required_paths) <= capabilities.max_reference_images:
        return
    resolved.missing.append({
        "role": "provider_capacity",
        "keys": {
            "provider": capabilities.provider,
            "model": capabilities.model,
            "required_reference_count": str(len(required_paths)),
            "max_reference_images": str(capabilities.max_reference_images),
        },
        "detail": (
            f"Story Atom requires {len(required_paths)} distinct video references, but "
            f"{capabilities.provider}/{capabilities.model} accepts at most "
            f"{capabilities.max_reference_images}; Morpheus refuses to drop required Story Atom data"
        ),
    })


def resolve_bindings(project_dir: Path | str, package: dict[str, Any], *, state: dict[str, Any] | None = None,
                     package_artifacts: dict[str, str] | None = None) -> ResolvedBindings:
    root = Path(project_dir); production = state if state is not None else load_production_state(root)
    package_artifacts = package_artifacts or {}; resolved = ResolvedBindings()
    for req in binding_requirements(package):
        pointer: dict[str, Any]
        if req.role == "parent":
            parent_id = req.keys.get("parent_package_id") or ""; rel = package_artifacts.get(parent_id) or ""
            if not rel:
                parent_row = get_artifact(production, parent_id); rel = str(parent_row.get("image_artifact_id") or "").strip()
            pointer = {"role": "parent", "parent_package_id": parent_id, "path": rel,
                       "digest": _file_digest(root / rel) if rel else "", "exists": bool(rel and (root / rel).is_file())}
        elif req.role == "supplied_root":
            asset = req.keys.get("asset") or ""; pointer = {"role": "supplied_root", "path": asset,
                "digest": _file_digest(root / asset) if asset else "", "exists": bool(asset and (root / asset).is_file())}
        elif req.role == "cast":
            found = _artifact_pointer(root, production, _pick_cast_cid(req.keys)); pointer = {"role": "cast", **req.keys, **found}
        elif req.role == "extra":
            found = _artifact_pointer(root, production, req.keys.get("cid") or ""); pointer = {"role": "extra", **req.keys, **found}
        elif req.role == "prop":
            cid = str(req.keys.get("mode_id") or req.keys.get("prop_id") or ""); found = _artifact_pointer(root, production, cid); pointer = {"role": "prop", **req.keys, **found}
        elif req.role == "place":
            found = _artifact_pointer(root, production, req.keys.get("cid") or ""); pointer = {"role": "place", **req.keys, **found}
        elif req.role == "presence":
            found = _artifact_pointer(root, production, req.keys["cid"]); pointer = {"role": "presence", **req.keys, **found}
        elif req.role == "frame":
            found = _artifact_pointer(root, production, req.keys.get("frame_id") or ""); pointer = {"role": "frame", **req.keys, **found}
        else:
            pointer = {"role": req.role, **req.keys, "exists": False, "path": ""}
        pointer["binding_required"] = bool(req.required)
        ok = bool(pointer.get("exists") and pointer.get("path"))
        if ok: resolved.items.append(pointer)
        elif req.required:
            resolved.missing.append({"role": req.role, "keys": dict(req.keys), "detail": f"required {req.role} artifact is not resolved"})
        else:
            resolved.items.append({**pointer, "optional_missing": True})
    _apply_v2_capacity_guard(package, resolved)
    resolved.digest = reference_binding_hash(resolved.payload()); return resolved


__all__ = ["BindingRequirement", "ResolvedBindings", "binding_requirements", "resolve_bindings"]
