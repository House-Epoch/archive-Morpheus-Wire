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
from pipeline.storyatom.production_state import (
    durable_artifact_exists,
    get_artifact,
    load_production_state,
)

WAITING = "waiting_for_reference"
VIDEO_V2_SCHEMA = "storyatom.video_generation.v2"
# People plates share one R2V slot after execute stitches them. Frame
# anchors and place/prop plates stay one-slot-each — those are distinct
# chronological or spatial facts, not interchangeable identity tiles.
VIDEO_V2_CAST_TRANSPORT_ROLES = frozenset({"cast", "extra", "crowd"})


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


def _artifact_digest(path: Path, row: dict[str, Any]) -> str:
    """Content identity from local bytes, or the durable lineage mirror.

    Worker-local media may disappear after object-storage sync. A binding
    fingerprint must therefore not change merely because the next worker sees
    the same durable artifact through its storage row instead of its old local
    file. New package outputs stamp ``artifact_content_hash``; older rows keep
    a deterministic provenance fallback until they are naturally refreshed.
    """
    durable = str(row.get("artifact_content_hash") or "").strip()
    if durable:
        return durable
    local = _file_digest(path)
    has_storage_evidence = bool(
        str(row.get("storage_bucket") or "").strip()
        and str(row.get("storage_object_path") or "").strip()
    )
    if local and not has_storage_evidence:
        return local
    provenance = "|".join(
        str(row.get(key) or "").strip()
        for key in (
            "image_artifact_id",
            "video_artifact_id",
            "storage_object_path",
            "input_package_hash",
            "reference_binding_hash",
            "provider_request_id",
        )
    )
    if provenance:
        return hashlib.sha256(provenance.encode("utf-8")).hexdigest()
    return local


def _durable_artifact_exists(project_dir: Path, rel: str, row: dict[str, Any]) -> bool:
    """True when the still is on disk or already uploaded to project storage."""
    return durable_artifact_exists(project_dir, row, rel=rel)


def _place_artifact_pointer(
    project_dir: Path,
    state: dict[str, Any],
    keys: dict[str, str],
) -> dict[str, str]:
    """Resolve a place binding to a durable location still.

    Frame packages name camera views as ``view_id`` (``rad_000``). That is a
    Story Atom facing key, not a production-state cid. Live 2026-08-22 on
    readiness_live_0822_1753: consume-only stills blocked on
    ``place:{cid: loc_*, view_id: rad_000}`` while the primary location
    still was already on disk. Prefer an exact view cell when one exists,
    otherwise consume the location cid.
    """
    view_id = str(keys.get("view_id") or "").strip()
    cid = str(keys.get("cid") or keys.get("location_id") or "").strip()
    candidates = []
    # Never look up a bare view id (`orb_000`). Location grids used to stamp
    # that alias, so the first location that generated the orbit answered for
    # every later place_view — live Sinatra scene 2 bound Martoni's and got
    # United Western Recorders cells.
    if cid and view_id:
        candidates.extend(
            (
                f"{cid}_{view_id}",
                f"{cid}:{view_id}",
                f"pkg_{cid}_{view_id}",
            )
        )
    if cid:
        candidates.append(cid)
    empty = {"cid": (f"{cid}_{view_id}" if cid and view_id else view_id or cid), "path": "", "digest": "", "exists": False, "status": ""}
    for target in candidates:
        found = _artifact_pointer(project_dir, state, target)
        if found.get("exists") and found.get("path"):
            return found
    return empty


def _prop_artifact_pointer(
    project_dir: Path,
    state: dict[str, Any],
    keys: dict[str, str],
) -> dict[str, str]:
    """Resolve a prop binding to a durable still.

    Frame packages name ``mode_id`` (``mode_motorcycle_in_motion``). Composite
    prop grids stamp the package identity ``pkg_prop_*_mode_*`` and, after the
    live 0824 film, also the mode and ``prop_id_mode_id`` aliases. Look those
    up before falling back to the bare prop base — never treat a missing mode
    as a hard miss when the grid cell already exists.
    """
    prop_id = str(keys.get("prop_id") or keys.get("cid") or "").strip()
    mode_id = str(keys.get("mode_id") or "").strip()
    # An uploaded prop plate is the object itself (WP-11 O9): the frame binds
    # it directly, the way an uploaded cast plate is identity truth, instead
    # of a mode-grid cell the model redrew from it. Users reported uploaded
    # props "not used"; this is why — the grid cell won every lookup. The
    # pointer shape is unchanged on purpose: it feeds the binding digest, and
    # an extra key would mark every frame stale where the path did not move.
    if prop_id:
        base_row = get_artifact(state, prop_id)
        if _operator_supplied(base_row):
            base = _artifact_pointer(project_dir, state, prop_id)
            if base.get("exists") and base.get("path"):
                return base
    candidates: list[str] = []
    if prop_id and mode_id:
        candidates.extend(
            (
                mode_id,
                f"{prop_id}_{mode_id}",
                f"{prop_id}:{mode_id}",
                f"pkg_{prop_id}_{mode_id}",
            )
        )
    if mode_id:
        candidates.append(mode_id)
    if prop_id:
        candidates.append(prop_id)
    empty = {
        "cid": mode_id or prop_id,
        "path": "",
        "digest": "",
        "exists": False,
        "status": "",
    }
    seen: set[str] = set()
    for target in candidates:
        if not target or target in seen:
            continue
        seen.add(target)
        found = _artifact_pointer(project_dir, state, target)
        if found.get("exists") and found.get("path"):
            return found
    return empty


def _artifact_pointer(project_dir: Path, state: dict[str, Any], cid: str, *, field: str = "image_artifact_id") -> dict[str, str]:
    row = get_artifact(state, cid)
    rel = str(row.get(field) or row.get("image_artifact_id") or row.get("video_artifact_id") or "").strip()
    if not rel: rel = str(row.get("storage_object_path") or "").strip()
    abs_path = (project_dir / rel) if rel and not Path(rel).is_absolute() else Path(rel) if rel else None
    digest = _artifact_digest(abs_path, row) if abs_path is not None else ""
    exists = durable_artifact_exists(project_dir, row, rel=rel)
    return {"cid": cid, "path": rel, "digest": digest, "exists": exists, "status": str(row.get("status") or "")}


_SUPPLIED_MARKERS = frozenset({"user_uploaded", "user-upload", "uploaded", "ui_upload", "user_upload"})


def _operator_supplied(row: dict[str, Any]) -> bool:
    """True when the operator uploaded this plate (the same test the supplied-root pointer uses)."""
    marker = str(row.get("modified_by") or row.get("source") or "").lower()
    status = str(row.get("status") or "").lower()
    source_asset = str(row.get("source_asset_id") or "").strip()
    return (
        row.get("user_uploaded") is True
        or marker in _SUPPLIED_MARKERS
        or status == "user_uploaded"
    )


def _supplied_source_pointer(
    project_dir: Path,
    state: dict[str, Any],
    entity_id: str,
) -> dict[str, str] | None:
    """Resolve the durable user input, never its materialized canonical copy.

    A supplied base overwrites the entity alias with the canonical artifact
    after materialization.  The original upload remains recorded as
    ``source_asset_id``.  Fingerprinting the canonical alias on the next plan
    changed the binding shape and made an unchanged supplied package
    immediately stale; fingerprinting the durable source keeps the package
    stable and makes an actual replacement change the digest deterministically.
    """
    row = get_artifact(state, entity_id)
    marker = str(row.get("modified_by") or row.get("source") or "").lower()
    source_asset = str(row.get("source_asset_id") or "").strip()
    # ``source_mode`` is copied onto canonical materialized output. It is not
    # operator provenance: treating it as such feeds a generated plate back as
    # a supplied root, mutates the binding hash after render, and makes the
    # package immediately stale on its gate check.
    operator_supplied = _operator_supplied(row)
    if not operator_supplied:
        return None
    rel = source_asset or str(row.get("image_artifact_id") or "").strip()
    if not rel:
        return None
    path = project_dir / rel if not Path(rel).is_absolute() else Path(rel)
    pointer = {
        "cid": entity_id,
        "path": rel,
        # This is the operator's SOURCE binding, not a generated downstream
        # artifact. When a replacement is present locally its bytes must win
        # immediately even if the prior source already has durable storage
        # metadata. Cold workers fall back to the durable lineage digest.
        "digest": _file_digest(path) or _artifact_digest(path, row),
        "exists": durable_artifact_exists(project_dir, row, rel=rel),
        "status": str(row.get("status") or ""),
    }
    return pointer if pointer["exists"] else None


def _cast_artifact_pointer(
    project_dir: Path,
    state: dict[str, Any],
    keys: dict[str, str],
) -> dict[str, str]:
    """Resolve a cast binding to the most specific durable still that exists.

    A frame binds the exact state (``state_*``) it was authored against. When
    Story Atom declared that state without a renderable instruction
    (``provider_ready: false``), the references gate defers it instead of
    blocking (docs/01-architecture/Reliability Contract.md rule 6) and the frame
    must still render: fall back to the age identity, then the cast base, and
    say so on the pointer so the binding hash and the audit both carry it.
    """
    exact = _pick_cast_cid(keys)
    candidates: list[str] = [exact]
    for key in ("age_id", "cast_id"):
        value = str(keys.get(key) or "").strip()
        if value and value not in candidates:
            candidates.append(value)
    empty = {"cid": exact, "path": "", "digest": "", "exists": False, "status": ""}
    for target in candidates:
        if not target:
            continue
        found = _artifact_pointer(project_dir, state, target)
        if found.get("exists") and found.get("path"):
            if target != exact:
                found = {**found, "fallback": "parent", "requested_cid": exact}
            return found
    return empty


def _pick_cast_cid(binding: dict[str, Any]) -> str:
    return str(
        binding.get("cid")
        or binding.get("reference_id")
        or binding.get("state_id")
        or binding.get("age_id")
        or binding.get("cast_id")
        or ""
    ).strip()


def _invalid_v2_reference(
    detail: str,
    *,
    bucket: str = "",
    index: int | None = None,
) -> BindingRequirement:
    keys = {"detail": detail}
    if bucket:
        keys["bucket"] = bucket
    if index is not None:
        keys["index"] = str(index)
    return BindingRequirement("invalid_v2_reference_plan", keys, required=True)


def _v2_requirements(package: dict[str, Any]) -> list[BindingRequirement]:
    refs = package.get("references")
    if not isinstance(refs, dict):
        return [_invalid_v2_reference("references must be an authored object")]

    reqs: list[BindingRequirement] = []
    seen: set[str] = set()
    for bucket, required in (("required", True), ("optional", False)):
        source = refs.get(bucket)
        if not isinstance(source, list):
            reqs.append(
                _invalid_v2_reference(
                    f"references.{bucket} must be an authored list",
                    bucket=bucket,
                )
            )
            continue
        for index, row in enumerate(source):
            if not isinstance(row, dict):
                reqs.append(
                    _invalid_v2_reference(
                        f"references.{bucket}[{index}] must be an object",
                        bucket=bucket,
                        index=index,
                    )
                )
                continue
            reference_id = row.get("reference_id")
            role_value = row.get("role")
            role = role_value.strip() if isinstance(role_value, str) else ""
            reference_id = (
                reference_id.strip() if isinstance(reference_id, str) else ""
            )
            if not reference_id or not role:
                reqs.append(
                    _invalid_v2_reference(
                        f"references.{bucket}[{index}] must carry authored string reference_id and role",
                        bucket=bucket,
                        index=index,
                    )
                )
                continue
            if row.get("required") is not required:
                reqs.append(
                    _invalid_v2_reference(
                        f"references.{bucket}[{index}].required must be {str(required).lower()}",
                        bucket=bucket,
                        index=index,
                    )
                )
                continue
            if reference_id in seen:
                reqs.append(
                    _invalid_v2_reference(
                        f"reference_id {reference_id!r} appears more than once",
                        bucket=bucket,
                        index=index,
                    )
                )
                continue
            seen.add(reference_id)
            # ``reference_id`` is the complete, agent-authored artifact
            # pointer.  Role selects only the mechanical transport slot; no
            # entity/state/frame alias is consulted or ranked here.
            keys = {
                "reference_role": role,
                "reference_id": reference_id,
                "cid": reference_id,
            }
            if role in {"opening_anchor", "intermediate_anchor", "terminal_anchor"}:
                keys["frame_id"] = reference_id
                reqs.append(BindingRequirement("frame", keys, required=required))
            elif role in {"cast_state", "cast_identity"}:
                reqs.append(BindingRequirement("cast", keys, required=required))
            elif role == "extra_identity":
                reqs.append(BindingRequirement("extra", keys, required=required))
            elif role in {"prop_reference", "prop_state"}:
                if role == "prop_state":
                    # Story Atom v2 references authored prop-mode identities.
                    # The prop resolver already knows how to bind a mode_id to
                    # its generated variant; preserve that exact pointer.
                    keys["mode_id"] = reference_id
                reqs.append(BindingRequirement("prop", keys, required=required))
            elif role == "location_reference":
                reqs.append(BindingRequirement("place", keys, required=required))
            else:
                reqs.append(
                    _invalid_v2_reference(
                        f"references.{bucket}[{index}] has unsupported role {role!r}",
                        bucket=bucket,
                        index=index,
                    )
                )

    authored_frames = package.get("frames")
    if not isinstance(authored_frames, list) or not authored_frames:
        reqs.append(
            _invalid_v2_reference(
                "v2 package frames must be a non-empty authored list"
            )
        )
        return reqs
    expected_anchors: list[tuple[str, str]] = []
    for index, row in enumerate(authored_frames):
        if not isinstance(row, dict):
            reqs.append(
                _invalid_v2_reference(
                    f"frames[{index}] must be an authored object"
                )
            )
            continue
        frame_id = row.get("frame_id")
        frame_role = row.get("role")
        if (
            not isinstance(frame_id, str)
            or not frame_id.strip()
            or not isinstance(frame_role, str)
            or frame_role.strip() not in {
                "opening_anchor",
                "intermediate_anchor",
                "terminal_anchor",
            }
        ):
            reqs.append(
                _invalid_v2_reference(
                    f"frames[{index}] must carry an authored frame_id and anchor role"
                )
            )
            continue
        expected_anchors.append((frame_id.strip(), frame_role.strip()))

    if not expected_anchors:
        return reqs
    _opening_id, opening_role = expected_anchors[0]
    if opening_role != "opening_anchor":
        reqs.append(
            _invalid_v2_reference(
                "v2 frames[0] must be the authored opening_anchor"
            )
        )
        return reqs

    # Morpheus owns the provider transport rule: every Story Atom clip frame is
    # transported first in authored order, with frames[0] as image1. Story Atom
    # still owns which frames those are and their opening/intermediate/terminal
    # roles. Repeated anchor rows in references are mechanical duplicates.
    anchor_roles = dict(expected_anchors)
    for bucket in ("required", "optional"):
        for index, row in enumerate(refs.get(bucket) or []):
            if not isinstance(row, dict):
                continue
            reference_id = str(row.get("reference_id") or "")
            if reference_id not in anchor_roles:
                continue
            if row.get("role") != anchor_roles[reference_id]:
                reqs.append(
                    _invalid_v2_reference(
                        f"Story Atom frame {reference_id!r} has contradictory reference role",
                        bucket=bucket,
                        index=index,
                    )
                )

    reqs = [
        req
        for req in reqs
        if not (
            req.role == "frame"
            and req.keys.get("reference_id") in anchor_roles
        )
    ]
    frames = [
        BindingRequirement(
            "frame",
            {
                "reference_role": role,
                "reference_id": frame_id,
                "cid": frame_id,
                "frame_id": frame_id,
                "provider_slot": "image1" if index == 0 else f"image{index + 1}",
            },
            required=True,
        )
        for index, (frame_id, role) in enumerate(expected_anchors)
    ]
    return [*frames, *reqs]


def binding_requirements(
    package: dict[str, Any],
    project_dir: Path | str | None = None,
) -> list[BindingRequirement]:
    kind = str(package.get("package_kind") or "")
    if kind == "clip" and str(package.get("schema") or "") == VIDEO_V2_SCHEMA:
        reqs = _v2_requirements(package)
        if project_dir is not None:
            from pipeline.storyatom.packages.graph_recovery import (
                recover_v2_requirements,
            )

            return recover_v2_requirements(project_dir, package, reqs)
        return reqs
    reqs: list[BindingRequirement] = []
    if kind in {"cast_base", "prop_base", "location_base"}:
        if str(package.get("source_mode") or "") == "supplied":
            assets = package.get("reference_assets") or []
            reqs.append(BindingRequirement(role="supplied_root", keys={"asset": str(assets[0]) if assets else ""}, required=True))
        parent_id = str(package.get("parent_package_id") or "")
        if parent_id:
            reqs.append(BindingRequirement(role="parent", keys={"parent_package_id": parent_id}, required=True))
        return reqs
    if kind in {"cast_variant", "prop_variant", "location_variant"}:
        reqs.append(BindingRequirement(role="parent", keys={"parent_package_id": str(package.get("parent_package_id") or "")}, required=True)); return reqs
    bindings = package.get("reference_bindings") if isinstance(package.get("reference_bindings"), dict) else {}
    for row in bindings.get("cast") or []:
        if isinstance(row, dict) and row.get("cast_id"):
            reqs.append(BindingRequirement("cast", {"cast_id": str(row.get("cast_id") or ""), "age_id": str(row.get("age_id") or ""), "state_id": str(row.get("state_id") or "")}, True))
    for cid in bindings.get("presence") or []: reqs.append(BindingRequirement("presence", {"cid": str(cid)}, False))
    for row in bindings.get("props") or []:
        if isinstance(row, dict) and row.get("prop_id"):
            reqs.append(BindingRequirement("prop", {"prop_id": str(row.get("prop_id") or ""), "mode_id": str(row.get("mode_id") or "")}, True))
    place_views = bindings.get("place_views") or []
    if place_views:
        for row in place_views:
            if isinstance(row, dict) and row.get("location_id") and row.get("view_id"):
                reqs.append(BindingRequirement(
                    "place", {"cid": str(row["location_id"]), "view_id": str(row["view_id"])}, True
                ))
    else:
        for cid in bindings.get("places") or []: reqs.append(BindingRequirement("place", {"cid": str(cid)}, True))
    reuse = bindings.get("reuse") if isinstance(bindings.get("reuse"), dict) else {}
    if kind == "frame" and str(reuse.get("of") or "").strip():
        # The already-rendered still this shot continues from. Optional by
        # choice: an unresolvable continuation must not block a frame that is
        # otherwise fully bound. execute() records the omission in provider
        # evidence instead, because silently dropping it is precisely what hid
        # this for months.
        reqs.append(BindingRequirement(
            "sequential",
            {
                "frame_id": str(reuse.get("of") or "").strip(),
                "same": str(reuse.get("same") or ""),
                "difference": str(reuse.get("difference") or ""),
            },
            False,
        ))
    if kind == "clip":
        reqs = [BindingRequirement(req.role, req.keys, False) for req in reqs]
        for frame_id in package.get("frames_consumed") or []:
            reqs.append(BindingRequirement("frame", {"frame_id": str(frame_id), "reference_role": "legacy_frame"}, True))
    return reqs


def _v2_required_transport_slots(
    resolved: ResolvedBindings,
) -> tuple[list[str], list[str]]:
    """Return (non-cast paths, cast paths) that occupy provider slots.

    Cast/extra/crowd plates become one sheet at send time, so they count as
    one slot here. Story Atom still selected every plate; nothing is dropped.
    """
    other: list[str] = []
    cast: list[str] = []
    seen_other: set[str] = set()
    seen_cast: set[str] = set()
    for row in resolved.items:
        if not row.get("binding_required") or not row.get("exists"):
            continue
        path = str(row.get("path") or "").strip()
        if not path:
            continue
        role = str(row.get("role") or "")
        if role in VIDEO_V2_CAST_TRANSPORT_ROLES:
            if path not in seen_cast:
                seen_cast.add(path)
                cast.append(path)
            continue
        if path not in seen_other:
            seen_other.add(path)
            other.append(path)
    return other, cast


def _apply_v2_capacity_guard(package: dict[str, Any], resolved: ResolvedBindings) -> None:
    """Fail before generation if required Story Atom images cannot fit the handler.

    This is transport validation, not planning. Story Atom chose every required
    reference. Morpheus may omit optional plates, but it may not choose one
    required anchor/state image to sacrifice for another. Cast plates are
    stitched into one sheet, so they occupy one handler slot rather than N.
    """
    if str(package.get("schema") or "") != VIDEO_V2_SCHEMA:
        return
    from pipeline.storyatom.packages.video_capabilities import default_video_capabilities

    capabilities = default_video_capabilities()
    other_paths, cast_paths = _v2_required_transport_slots(resolved)
    authored_count = len(other_paths) + len(cast_paths)
    transport_count = len(other_paths) + (1 if cast_paths else 0)
    if transport_count <= capabilities.max_reference_images:
        return
    resolved.missing.append({
        "role": "provider_capacity",
        "keys": {
            "provider": capabilities.provider,
            "model": capabilities.primary_model,
            "required_reference_count": str(transport_count),
            "authored_reference_count": str(authored_count),
            "cast_sheet_plates": str(len(cast_paths)),
            "max_reference_images": str(capabilities.max_reference_images),
        },
        "detail": (
            f"Story Atom requires {authored_count} distinct video references "
            f"({transport_count} provider slots after stitching "
            f"{len(cast_paths) or 0} cast plates into one sheet), but "
            f"{capabilities.provider}/{capabilities.primary_model} accepts at most "
            f"{capabilities.max_reference_images}; Morpheus refuses to drop required Story Atom data"
        ),
    })


def resolve_bindings(project_dir: Path | str, package: dict[str, Any], *, state: dict[str, Any] | None = None,
                     package_artifacts: dict[str, str] | None = None) -> ResolvedBindings:
    root = Path(project_dir); production = state if state is not None else load_production_state(root)
    package_artifacts = package_artifacts or {}; resolved = ResolvedBindings()
    kind = str(package.get("package_kind") or "")
    # An entity alias may retain an operator-lock marker after a prior UI
    # action, even when the current Story Atom package explicitly selected the
    # generated branch.  The package is the contract authority: do not let
    # mutable alias provenance turn a generated base into a supplied root on a
    # subsequent plan, or the post-render binding digest changes and the gate
    # immediately marks the successful package stale.
    if (
        kind.endswith("_base")
        and str(package.get("source_mode") or "").strip() == "supplied"
        and isinstance(package.get("reference_contract"), dict)
    ):
        entity_id = str(
            package.get("entity_id") or package.get("cast_id")
            or package.get("prop_id") or package.get("location_id") or ""
        )
        found = _supplied_source_pointer(root, production, entity_id)
        if found is not None:
            resolved.items.append({
                "role": "supplied_root", "asset": found["path"],
                **found, "binding_required": True,
            })
    for req in binding_requirements(package, project_dir=root):
        pointer: dict[str, Any]
        if req.role == "parent":
            parent_id = req.keys.get("parent_package_id") or ""; rel = package_artifacts.get(parent_id) or ""
            parent_row = get_artifact(production, parent_id)
            if not rel:
                rel = str(parent_row.get("image_artifact_id") or "").strip()
            pointer = {"role": "parent", "parent_package_id": parent_id, "path": rel,
                       "digest": _artifact_digest(root / rel, parent_row) if rel else "",
                       "exists": bool(rel and package_artifacts.get(parent_id)) or _durable_artifact_exists(root, rel, parent_row)}
        elif req.role == "supplied_root":
            asset = req.keys.get("asset") or ""; pointer = {"role": "supplied_root", "path": asset,
                "digest": _file_digest(root / asset) if asset else "", "exists": bool(asset and (root / asset).is_file())}
            if any(
                row.get("role") == "supplied_root"
                and str(row.get("path") or "") == str(pointer.get("path") or "")
                for row in resolved.items
            ):
                continue
        elif req.role == "cast":
            found = _cast_artifact_pointer(root, production, req.keys); pointer = {"role": "cast", **req.keys, **found}
        elif req.role == "extra":
            found = _artifact_pointer(root, production, req.keys.get("cid") or ""); pointer = {"role": "extra", **req.keys, **found}
        elif req.role == "prop":
            found = _prop_artifact_pointer(root, production, req.keys)
            pointer = {"role": "prop", **req.keys, **found}
        elif req.role == "place":
            found = _place_artifact_pointer(root, production, req.keys)
            pointer = {"role": "place", **req.keys, **found}
        elif req.role == "presence":
            found = _artifact_pointer(root, production, req.keys["cid"]); pointer = {"role": "presence", **req.keys, **found}
        elif req.role == "frame":
            found = _artifact_pointer(root, production, req.keys.get("frame_id") or ""); pointer = {"role": "frame", **req.keys, **found}
        elif req.role == "sequential":
            found = _artifact_pointer(root, production, req.keys.get("frame_id") or ""); pointer = {"role": "sequential", **req.keys, **found}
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
