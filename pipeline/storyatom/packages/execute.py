"""Package-native generation adapters.

V2 Story Atom clips arrive already planned. Morpheus resolves artifacts, applies
provider conditioning, transports the exact Acting/Motion contract, verifies,
stitches, persists and aliases. It does not reopen Story Atom or invent another
semantic cut. Provider transport may segment a logical primary or extension
that exceeds one Grok request, but each window remains a serialization of
Story Atom-authored timing and Motion.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
from copy import deepcopy
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Mapping

from pipeline.media.billing import (
    MediaItemBillingError,
    MediaItemLease,
    media_item_rate,
    reserve_media_item,
)
from core.windows_path import path_for_io, path_write_bytes_atomic
from media.paths import (
    cast_age_identity_path, cast_composite_path, cast_state_variant_rel,
    frame_image_path, location_photo_grid_path, location_primary_path,
    location_variant_path, prop_image_path, prop_state_grid_path,
    is_prop_state_grid_path,
    prop_variant_path,
)
from pipeline.ensemble.edit_presets import (
    age_change_prompt,
    age_of_life_label,
    outfit_change_prompt,
)
from pipeline.graph.progress_markers import emit_activity
from pipeline.handlers.models import (
    COMIC_PAGE_MODEL,
    CastImageInput,
    FrameInput,
    LocationGridInput,
    VideoClipInput,
    assert_comic_page_model,
)
from pipeline.handlers.reference_pack import cast_reference_sheet
from pipeline.media_style import compose_generation_prompt
from pipeline.video_clip_preset import lead_with_video_clip_prefix
from pipeline.storyatom.graph_operations import execute_graph_reference_operations
from pipeline.media_style import FRAME_STILL_PRESET
from pipeline.storyatom.packages.dialogue_fallback import (
    GraphLine,
    append_graph_lines,
    graph_dialogue_gap,
)
from pipeline.storyatom.packages.clip_runtime import (
    VIDEO_V2_PROVIDER_PRESET,
    _direction_is_timestamped_prose,
    _format_records,
    _v2_light_from_opening,
    _voices_by_cast,
    clip_owned_prompt,
    clip_runtime_spec,
    format_v2_provider_prose,
    is_video_v2,
    overlay_clip_plan_row,
)
from pipeline.storyatom.packages.instruction import (
    cast_age_should_alter,
    cast_base_age_lineage,
    enveloped_instruction,
    package_instruction,
    reference_provider_preset,
    reference_provider_preset_hash,
)
from pipeline.storyatom.packages.planner import COMPLETE, READY_FOR_GENERATION, STALE, PlannedItem, plan_packages
from pipeline.storyatom.packages.resolver import VIDEO_V2_CAST_TRANSPORT_ROLES
from pipeline.storyatom.packages.reader import (
    PackageCurrentRevisionError,
    PackageLegacyRevisionError,
    PackageReadError,
)
from pipeline.storyatom.packages.registry import (
    LANE_LEGACY_PACKAGE,
    LANE_VIDEO_V2_PACKAGE,
    PackageRegistry,
)
from pipeline.storyatom.packages.clip_transport import (
    authored_transport_boundaries,
    plan_provider_windows,
    provider_request_seconds,
)
from pipeline.storyatom.packages.video_capabilities import default_video_capabilities
from pipeline.storyatom.production_state import (
    ensure_production_style,
    load_production_state,
    save_production_state,
    stamp_artifact,
    stamp_package_execution,
)

LOGGER = logging.getLogger(__name__)
GenerateFn = Callable[[str, Any], Awaitable[Any]]
_REFERENCE_KINDS = frozenset({
    "cast_base", "cast_variant", "prop_base", "prop_variant",
    "location_base", "location_variant",
})
_XAI_R2V_MAX_IMAGES = default_video_capabilities().max_reference_images


@dataclass
class ExecutionReport:
    rendered: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    completed: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    blocked_ids: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    item_errors: dict[str, str] = field(default_factory=dict)
    planned: list[PlannedItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    authoring_revision: str = ""
    execution_lane: str = ""
    progress_clip_ids: list[str] = field(default_factory=list)
    progress_completed_clip_ids: list[str] = field(default_factory=list)


def _emit_clip_activity(report: ExecutionReport, item: PlannedItem) -> None:
    """Point the worker's live ``currentActivity`` at the clip about to render.

    A clip render is the longest silent stretch in the pipeline: one provider
    call per clip, minutes each, no per-item output.  Story Atom waves and the
    frame lanes already publish ``[ACTIVITY]`` markers, so the worker's
    ``JobProgressState`` had nothing to absorb here and the job row carried a
    null ``currentActivity`` for the whole render -- Studio's progress button
    fell back to "waiting to start" while clips were actually landing.

    Content-free by design: package ids and counts only, never prompt text.
    ``done`` follows the marker convention used by ``_RenderProgress`` -- the
    number of clips already finished before this one -- so the UI derives
    "clip 3/7" while the third clip renders.
    """
    planned = report.progress_clip_ids or [row.identity for row in report.planned if row.kind == "clip"]
    completed = set(report.completed) | set(report.progress_completed_clip_ids)
    done = sum(1 for identity in planned if identity in completed)
    emit_activity(
        kind="clip",
        id=item.identity,
        action="render",
        done=done,
        total=len(planned),
    )


_REFERENCE_RENDER_ATTEMPTS = 2
_PROVIDER_TRANSIENT_RENDER_ATTEMPTS = 3
_PROVIDER_TRANSIENT_BACKOFF_SECONDS = (2.0, 8.0)


def _provider_failure_retryable(value: Any) -> bool:
    """Honor the provider's retry classification without rewriting its prompt."""
    detail = getattr(value, "error_detail", None)
    if isinstance(detail, dict):
        if bool(detail.get("is_retryable") or detail.get("retryable")):
            return True
    message = str(value or getattr(value, "error", "") or "").lower()
    return any(
        marker in message
        for marker in (
            '"is_retryable": true',
            '"retryable": true',
            "upstream_transient",
            "modelratelimiterror",
            "please try again later",
        )
    )


def _keep_reservation_on_failure(exc: BaseException) -> bool:
    """A cancelled attempt keeps its media reservation (D-16, Reliability Contract rule 1).

    A Stop arrives as ``CancelledError`` while the provider call may already
    have returned. Releasing here handed the credits back before the worker's
    cancel settlement could bill the clips and frames that did land, so
    delivered work went unbilled and the healer re-rendered it on the next
    attempt. The worker settles or releases the reservation from the
    durable state; the executor only records that it stepped aside.
    """
    from pipeline.handlers.replicate_recovery import ProviderOutcomeUncertain

    return isinstance(exc, (asyncio.CancelledError, ProviderOutcomeUncertain))


def _provider_failure_cause(value: Any) -> str:
    from core.replicate_retry_window import is_provider_transient_text

    message = str(value or getattr(value, "error", "") or "")
    # Providers can flag a transport failure structurally without including a
    # rate-limit phrase in their public error text. Treat that explicit signal
    # exactly like the known high-demand responses so the sidecar's bounded
    # retry window can requeue only the unfinished package instead of leaving
    # the project stopped after its first attempt.
    if _provider_failure_retryable(value) or is_provider_transient_text(message):
        return "provider_transient"
    return "retryable"


async def _sleep_provider_retry(attempt: int) -> None:
    index = max(0, attempt - 1)
    if index >= len(_PROVIDER_TRANSIENT_BACKOFF_SECONDS):
        return
    await asyncio.sleep(_PROVIDER_TRANSIENT_BACKOFF_SECONDS[index])


def _provider_failure_message(kind: str, output: Any) -> str:
    """Preserve provider diagnostics when a handler returns no artifact."""
    error = str(getattr(output, "error", "") or "").strip()
    detail = getattr(output, "error_detail", None)
    detail_text = ""
    if isinstance(detail, dict) and detail:
        detail_text = json.dumps(detail, sort_keys=True, ensure_ascii=False)
    parts = [f"{kind} provider returned no usable artifact"]
    if error:
        parts.append(error)
    if detail_text:
        parts.append(detail_text)
    return ": ".join(parts)


def _resolved_paths(project_dir: Path, item: PlannedItem, role: str | None = None) -> list[Path]:
    paths: list[Path] = []
    for row in item.bindings.items:
        if role and row.get("role") != role:
            continue
        rel = str(row.get("path") or "").strip()
        if not rel or row.get("optional_missing"):
            continue
        path = project_dir / rel if not Path(rel).is_absolute() else Path(rel)
        if path.is_file():
            paths.append(path)
    return paths


def _sequential_audit(item: PlannedItem, packed: Sequence[Path]) -> dict[str, Any]:
    """What the continuation binding asked for, and whether it shipped.

    Recorded even when nothing shipped, because a continuation that quietly
    evaporates is otherwise indistinguishable from a frame that never had one
    -- which is how this went unnoticed through every live run.
    """
    rows = [row for row in item.bindings.items if row.get("role") == "sequential"]
    if not rows:
        return {}
    return {
        "requested": [str(row.get("frame_id") or "") for row in rows],
        "same": [str(row.get("same") or "") for row in rows],
        "difference": [str(row.get("difference") or "") for row in rows],
        "shipped": [path.name for path in packed],
        "unresolved": [
            str(row.get("frame_id") or "")
            for row in rows
            if row.get("optional_missing") or not str(row.get("path") or "").strip()
        ],
    }


_REUSE_CHAIN_MAX_HOPS = 8


def _package_reuse(package: Mapping[str, Any]) -> dict[str, Any]:
    bindings = package.get("reference_bindings")
    reuse = bindings.get("reuse") if isinstance(bindings, Mapping) else None
    return dict(reuse) if isinstance(reuse, Mapping) and str(reuse.get("of") or "").strip() else {}


def _frame_package_for(packages_by_id: Mapping[str, Mapping[str, Any]], frame_id: str) -> Mapping[str, Any]:
    direct = packages_by_id.get(frame_id)
    if isinstance(direct, Mapping) and direct.get("package_kind") == "frame":
        return direct
    for package in packages_by_id.values():
        if isinstance(package, Mapping) and package.get("package_kind") == "frame" and str(package.get("frame_id") or "") == frame_id:
            return package
    return {}


def _sequential_chain_fallback(
    root: Path,
    package: Mapping[str, Any],
    packages_by_id: Mapping[str, Mapping[str, Any]],
) -> tuple[list[Path], list[str]]:
    """The closest earlier rendered still in this frame's reuse chain.

    Blocking points each continued picture at the nearest earlier one, so a
    chain runs frame 4 -> 3 -> 2 -> 1. When the named still is not on disk
    (it failed, or this is a retry that outran it), the next link back that
    did render is still the right base to edit; drawing from plates would
    break the chain for every frame after this one.
    """
    hops: list[str] = []
    seen: set[str] = set()
    of = str(_package_reuse(package).get("of") or "").strip()
    while of and of not in seen and len(hops) < _REUSE_CHAIN_MAX_HOPS:
        seen.add(of)
        hops.append(of)
        candidate = root / frame_image_path(of)
        if candidate.is_file() and candidate.stat().st_size > 32:
            return [candidate], hops
        of = str(_package_reuse(_frame_package_for(packages_by_id, of)).get("of") or "").strip()
    return [], hops


def reuse_edit_prefix(reuse: Mapping[str, Any], *, base_frame_id: str = "") -> str:
    """The first words a continued frame's renderer reads: what to change.

    The earlier still ships as image 1; Story Atom's difference sentence is
    the edit. Placed ahead of the style envelope so no preset outranks it.
    """
    difference = str(reuse.get("difference") or "").strip().rstrip(".")
    if not difference:
        return ""
    base = base_frame_id or str(reuse.get("of") or "").strip()
    same = reuse.get("same")
    kept = f"; {same}% of the picture stays as it is" if same not in (None, "") else ""
    return f"edit image: {difference}. Edit the provided previous frame image ({base}){kept}."


def _binding_path(root: Path, row: dict[str, Any]) -> Path | None:
    rel = str(row.get("path") or "").strip()
    if not rel or row.get("optional_missing"):
        return None
    path = root / rel if not Path(rel).is_absolute() else Path(rel)
    return path if path.is_file() else None


def _cast_output_rel(package: dict[str, Any]) -> str:
    kind = str(package.get("package_kind") or "")
    cast_id = str(package.get("cast_id") or "")
    if kind == "cast_base":
        return cast_composite_path(cast_id)
    if package.get("variant_kind") == "age":
        return cast_age_identity_path(cast_id, str(package.get("target_age_id") or ""))
    return cast_state_variant_rel(
        cast_id,
        state_id=str(package.get("target_state_id") or ""),
        age_id=str(package.get("target_age_id") or ""),
    )


def _reference_output_rel(package: dict[str, Any]) -> str:
    kind = str(package.get("package_kind") or "")
    if kind.startswith("cast_"):
        return _cast_output_rel(package)
    if kind == "prop_base":
        return prop_image_path(str(package.get("prop_id") or ""))
    if kind == "prop_variant":
        return prop_variant_path(
            str(package.get("prop_id") or ""), str(package.get("variant_id") or "")
        )
    if kind == "location_base":
        return location_primary_path(str(package.get("location_id") or ""))
    if kind == "location_variant":
        return location_variant_path(
            str(package.get("location_id") or ""),
            str(package.get("variant_id") or ""),
        )
    raise RuntimeError(f"unsupported reference package kind {kind!r}")


def _grid_group_key(package: dict[str, Any]) -> tuple[str, ...] | None:
    kind = str(package.get("package_kind") or "")
    if kind == "prop_variant":
        return ("prop", str(package.get("prop_id") or ""))
    if kind == "location_variant":
        return (
            "location",
            str(package.get("location_id") or ""),
            str(package.get("view_family") or ""),
        )
    return None


def _grid_group_records(registry: PackageRegistry, item: PlannedItem) -> list[str]:
    key = _grid_group_key(item.package)
    if key is None:
        return []
    return [
        identity
        for identity in registry.order
        if _grid_group_key(registry.records[identity].package) == key
    ]


def _billing_stage(kind: str) -> str:
    if kind in _REFERENCE_KINDS:
        return "references"
    return {
        "frame": "frames",
        "comic_page": "pages",
        "clip": "clips",
    }.get(kind, "")


def _package_uses_provider(
    item: PlannedItem,
    packages_by_id: Mapping[str, Mapping[str, Any]],
) -> bool:
    if item.kind not in _REFERENCE_KINDS:
        return item.kind in {"frame", "comic_page", "clip"}
    package = item.package
    if item.kind.endswith("_base") and (
        str(package.get("source_mode") or "") == "supplied"
        or any(
            row.get("role") == "supplied_root" and row.get("exists")
            for row in item.bindings.items
        )
    ):
        return False
    if (
        item.kind == "cast_variant"
        and str(package.get("variant_kind") or "").strip() == "age"
        and not cast_age_should_alter(
            package,
            **_age_lineage_kwargs(package, packages_by_id),
        )
    ):
        return False
    return True


def _billing_item_id(items: Sequence[PlannedItem]) -> str:
    first = items[0]
    if first.kind == "prop_variant":
        return f"prop_grid:{str(first.package.get('prop_id') or '').strip()}"
    if first.kind == "location_variant":
        location_id = str(first.package.get("location_id") or "").strip()
        family = str(first.package.get("view_family") or "").strip()
        role = "interior" if family == "radial" else "exterior"
        return f"location_grid:{location_id}:{role}"
    prefix = {
        "frame": "frame",
        "comic_page": "page",
        "clip": "clip",
    }.get(first.kind, first.kind)
    return f"{prefix}:{first.identity}"


def _billing_input_hash(items: Sequence[PlannedItem]) -> str:
    payload = "\n".join(
        f"{item.identity}:{item.package_hash}:{item.bindings.digest}"
        for item in items
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _billing_artifact_rel(items: Sequence[PlannedItem]) -> str:
    first = items[0]
    package = first.package
    if first.kind == "prop_variant":
        variant_ids = [
            str(item.package.get("variant_id") or "").strip()
            for item in items
        ]
        return prop_state_grid_path(
            str(package.get("prop_id") or "").strip(),
            variant_ids,
        )
    if first.kind == "location_variant":
        family = str(package.get("view_family") or "").strip()
        role = "interior" if family == "radial" else "exterior"
        return location_photo_grid_path(
            str(package.get("location_id") or "").strip(),
            view_class=role,
        )
    if first.kind in _REFERENCE_KINDS:
        return _reference_output_rel(package)
    if first.kind == "frame":
        return frame_image_path(
            str(package.get("frame_id") or first.identity).strip()
        )
    if first.kind == "comic_page":
        page_id = str(package.get("page_id") or first.identity).strip()
        return f"comic/pages/{page_id}.png"
    if first.kind == "clip":
        clip_id = str(package.get("clip_id") or first.identity).strip()
        return f"video/clips/{clip_id}.mp4"
    return ""


async def _reserve_package_item(
    root: Path,
    items: Sequence[PlannedItem],
    packages_by_id: Mapping[str, Mapping[str, Any]],
) -> MediaItemLease:
    first = items[0]
    stage = _billing_stage(first.kind)
    if not stage or not _package_uses_provider(first, packages_by_id):
        return MediaItemLease(
            enabled=False,
            item_id=first.identity,
            stage=stage,
        )
    duration: float | None = None
    if first.kind == "clip":
        from pipeline.storyatom.packages.clip_transport import billed_clip_seconds

        measured = billed_clip_seconds(first.package)
        duration = measured if measured > 0 else None
    rate = media_item_rate(stage, duration_seconds=duration)
    return await reserve_media_item(
        project_dir=root,
        stage=stage,
        item_id=_billing_item_id(items),
        input_hash=_billing_input_hash(items),
        provider=rate.provider,
        model=rate.model,
        max_cost_usd=rate.max_cost_usd,
        durable_artifact_path=_billing_artifact_rel(items),
        recover_interrupted_reservation=(
            str(
                os.getenv("MORPHEUSWIRE_RECOVER_INTERRUPTED_MEDIA_RESERVATIONS")
                or ""
            ).strip().lower()
            in {"1", "true", "yes", "on"}
        ),
        metadata={
            "package_ids": [item.identity for item in items],
            "package_kind": first.kind,
            **({"duration_seconds": duration} if duration is not None else {}),
        },
    )


def _package_artifact_rels(items: Sequence[PlannedItem]) -> list[str]:
    first = items[0]
    if first.kind == "location_variant":
        location_id = str(first.package.get("location_id") or "").strip()
        return [
            location_variant_path(
                location_id,
                str(item.package.get("variant_id") or "").strip(),
            )
            for item in items
        ]
    shared = _billing_artifact_rel(items)
    return [shared for _item in items]


def _stamp_reconciled_package_items(
    root: Path,
    items: Sequence[PlannedItem],
    *,
    state: dict[str, Any],
    packages_by_id: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    artifacts = _package_artifact_rels(items)
    for item, artifact in zip(items, artifacts, strict=True):
        if not artifact or not (root / artifact).is_file():
            raise RuntimeError(
                f"reserved media item artifact missing during reconciliation: {item.identity}"
            )
        extra: dict[str, Any] = {
            "artifact_content_hash": _artifact_content_hash(root, artifact),
            "billing_crash_reconciled": True,
        }
        if item.kind in _REFERENCE_KINDS:
            extra.update(
                _reference_lineage(
                    item,
                    packages_by_id=packages_by_id,
                )
            )
            _stamp(
                state,
                item,
                status=COMPLETE,
                artifact=artifact,
                extra=extra,
            )
            package = item.package
            if item.kind.startswith("cast_"):
                alias = str(
                    package.get("target_state_id")
                    or package.get("target_age_id")
                    or package.get("cast_id")
                    or ""
                )
            else:
                entity = item.kind.split("_", 1)[0]
                alias = str(
                    package.get("variant_id")
                    or package.get(f"{entity}_id")
                    or ""
                )
            _stamp_alias(
                state,
                item,
                alias,
                status=COMPLETE,
                artifact=artifact,
                extra=extra,
            )
        elif item.kind == "clip":
            package = _enrich_clip_package(
                root,
                item.package,
                allow_legacy_graph=(
                    item.execution_lane == LANE_LEGACY_PACKAGE
                ),
            )
            spec = clip_runtime_spec(
                package,
                allow_legacy_aliases=(
                    item.execution_lane == LANE_LEGACY_PACKAGE
                ),
            )
            _stamp_clip_aliases(
                state,
                item,
                spec,
                status=COMPLETE,
                artifact=artifact,
                extra=extra,
            )
        else:
            alias_key = "frame_id" if item.kind == "frame" else "page_id"
            alias = str(item.package.get(alias_key) or item.identity)
            _stamp(
                state,
                item,
                status=COMPLETE,
                artifact=artifact,
                extra=extra,
            )
            _stamp_alias(
                state,
                item,
                alias,
                status=COMPLETE,
                artifact=artifact,
                extra=extra,
            )
    return list(dict.fromkeys(artifacts))


async def _execute_reference_grid_group(
    root: Path,
    items: Sequence[PlannedItem],
    *,
    generate: GenerateFn,
    state: dict[str, Any],
    style: str,
    style_prefix: str,
) -> dict[str, str]:
    """Execute authored prop modes or location views as one composite call."""
    if not items:
        return {}
    first = items[0]
    kind = first.kind
    parents = _resolved_paths(root, first, "parent")
    if not parents:
        raise RuntimeError(
            "location_reference_parent_missing"
            if kind == "location_variant"
            else "prop_reference_parent_missing"
        )
    parent = parents[0]
    parent_rel = parent.relative_to(root).as_posix()
    descriptions: list[tuple[str, str]] = []
    for item in items:
        package = item.package
        variant_id = _exact_authored_text(package, "variant_id", package_kind=kind)
        description = package_instruction(package).strip()
        if not description:
            raise RuntimeError(f"{kind} package has no authored renderer instruction")
        descriptions.append((variant_id, description))
    authored_cells = "\n".join(
        f"CELL {index}: {variant_id}: {description}"
        for index, (variant_id, description) in enumerate(descriptions, start=1)
    )
    prompt = compose_generation_prompt(
        style_prefix or style,
        reference_provider_preset(first.package),
        authored_cells,
    )

    if kind == "prop_variant":
        prop_id = _exact_authored_text(first.package, "prop_id", package_kind=kind)
        variant_ids = [variant_id for variant_id, _ in descriptions]
        output_rel = prop_state_grid_path(prop_id, variant_ids)
        output = await generate(
            "cast_image",
            CastImageInput(
                cast_id=prop_id,
                prompt=prompt,
                media_style=style,
                media_style_prefix=style_prefix,
                output_dir=root,
                base_image=parent,
                output_path=root / output_rel,
                aspect_ratio="1:1",
            ),
        )
        _copy_verified_output(root, getattr(output, "image_path", None), output_rel, kind=kind)
        tagged, visible_label = _tag_reference_output(
            root,
            output_rel,
            kind,
            first.package,
        )
        artifacts = {item.identity: output_rel for item in items}
    else:
        location_id = _exact_authored_text(first.package, "location_id", package_kind=kind)
        family = _exact_authored_text(first.package, "view_family", package_kind=kind)
        if family not in {"radial", "orbital"}:
            raise RuntimeError("location grid has invalid authored view_family")
        if len(items) != 6:
            raise RuntimeError(
                f"location grid requires six authored {family} views; received {len(items)}"
            )
        role = "interior" if family == "radial" else "exterior"
        staging_key = hashlib.sha256(
            "\n".join(item.identity for item in items).encode("utf-8")
        ).hexdigest()[:16]
        staging_root = root / ".morpheus-staging" / "reference-grids" / staging_key
        # Keep the canonical project path everywhere Story Atom and Studio can
        # see it, but cross the filesystem boundary through Win32's
        # extended-length namespace. LocationGridHandler derives its sheet,
        # guide, provenance, and six cropped cells from output_dir, so applying
        # this once protects the complete temporary subtree without leaking a
        # wrapper-specific path rewrite into the authored package.
        staging_io_root = path_for_io(staging_root, force=True)
        output = await generate(
            "location_grid",
            LocationGridInput(
                location_id=location_id,
                prompt=authored_cells,
                template_type=role,
                grid_role=role,
                media_style=style_prefix or style,
                # The location handler derives all of its output paths from
                # output_dir.  Keep the entire provider result (sheet, guide,
                # and cuts) outside canonical project paths until the generate
                # callback has revalidated the consumed authoring revision.
                output_dir=staging_io_root,
                location_seed={
                    "degree_cells": [
                        {"key": variant_id, "prose": description}
                        for variant_id, description in descriptions
                    ]
                },
                base_image=parent,
            ),
        )
        grid_rel = location_photo_grid_path(location_id, view_class=role)
        _copy_verified_output(root, getattr(output, "image_path", None), grid_rel, kind=kind)
        tagged, visible_label = _tag_reference_output(
            root,
            grid_rel,
            kind,
            first.package,
        )
        variants = getattr(output, "variant_paths", None) or {}
        artifacts = {}
        for item, (variant_id, _description) in zip(items, descriptions, strict=True):
            candidate = variants.get(variant_id)
            cell_rel = location_variant_path(location_id, variant_id)
            if candidate is not None:
                _copy_verified_output(root, candidate, cell_rel, kind=kind)
            elif not (root / cell_rel).is_file():
                raise RuntimeError(f"location grid did not produce authored cell {variant_id}")
            cell_tagged, _cell_label = _tag_reference_output(
                root,
                cell_rel,
                kind,
                item.package,
            )
            tagged = tagged and cell_tagged
            artifacts[item.identity] = cell_rel

    for item in items:
        artifact = artifacts[item.identity]
        lineage = _reference_lineage(
            item, prompt=prompt, parent=parent_rel, output=output
        )
        lineage.update(
            {
                "artifact_content_hash": _artifact_content_hash(root, artifact),
                "visible_label": visible_label,
                "image_tagged": tagged,
                "shared_composite_artifact_id": (
                    output_rel if kind == "prop_variant" else grid_rel
                ),
                "provider_reference_order": [parent_rel, "locations/grid_guide.png"]
                if kind == "location_variant"
                else [parent_rel],
            }
        )
        _stamp(state, item, status=COMPLETE, artifact=artifact, extra=lineage)
        location_id = str(item.package.get("location_id") or "")
        prop_id = str(item.package.get("prop_id") or "")
        variant_id = str(item.package.get("variant_id") or "")
        if location_id and variant_id:
            _stamp_alias(
                state,
                item,
                f"{location_id}_{variant_id}",
                status=COMPLETE,
                artifact=artifact,
                extra=lineage,
            )
            _stamp_alias(
                state,
                item,
                f"{location_id}:{variant_id}",
                status=COMPLETE,
                artifact=artifact,
                extra=lineage,
            )
            _stamp_alias(
                state,
                item,
                f"pkg_{location_id}_{variant_id}",
                status=COMPLETE,
                artifact=artifact,
                extra=lineage,
            )
        if prop_id and variant_id:
            # Frame bindings look up bare mode_id. Composite grids used to
            # stamp only pkg_prop_*_mode_*, so live 0824 waited on
            # mode_motorcycle_in_motion while the still already existed.
            _stamp_alias(
                state,
                item,
                variant_id,
                status=COMPLETE,
                artifact=artifact,
                extra=lineage,
            )
            _stamp_alias(
                state,
                item,
                f"{prop_id}_{variant_id}",
                status=COMPLETE,
                artifact=artifact,
                extra=lineage,
            )
            _stamp_alias(
                state,
                item,
                f"{prop_id}:{variant_id}",
                status=COMPLETE,
                artifact=artifact,
                extra=lineage,
            )
    return artifacts


def _packages_by_id_from_registry(
    registry: PackageRegistry | None,
) -> dict[str, dict[str, Any]]:
    if registry is None:
        return {}
    return {
        identity: dict(rec.package)
        for identity, rec in registry.records.items()
    }


def _age_lineage_kwargs(
    package: dict[str, Any],
    packages_by_id: Mapping[str, Mapping[str, Any]] | None,
) -> dict[str, Any]:
    primary_age_id, age_variant_ids = cast_base_age_lineage(
        package, packages_by_id
    )
    return {
        "primary_age_id": primary_age_id,
        "age_variant_ids": age_variant_ids,
    }


def _reference_lineage(
    item: PlannedItem,
    *,
    prompt: str = "",
    parent: str = "",
    output: Any = None,
    packages_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    package = item.package
    lineage_kwargs = _age_lineage_kwargs(package, packages_by_id)
    provider_result = None
    if output is not None:
        if hasattr(output, "model_dump"):
            provider_result = output.model_dump(mode="json")
        else:
            provider_result = {
                key: str(getattr(output, key))
                for key in ("image_path", "error", "status")
                if getattr(output, key, None) is not None
            }
    return {
        "entity_id": str(package.get("entity_id") or package.get("cast_id") or package.get("prop_id") or package.get("location_id") or ""),
        "entity_kind": str(package.get("entity_kind") or item.kind.split("_", 1)[0]),
        "reference_contract_type": str(package.get("reference_contract_type") or package.get("selected_branch") or "gen_reference"),
        "source_package_id": item.identity,
        "authoring_revision": item.authoring_revision,
        "parent_artifact_id": parent,
        "age_id": str(package.get("target_age_id") or package.get("primary_age_id") or ""),
        "state_id": str(package.get("target_state_id") or ""),
        "mode_id": str(package.get("variant_id") or "") if item.kind == "prop_variant" else "",
        "view_id": str(package.get("variant_id") or "") if item.kind == "location_variant" else "",
        "source_asset_id": str((package.get("reference_assets") or [""])[0] or ""),
        "exact_provider_prompt": prompt,
        "provider_operation_preset_hash": reference_provider_preset_hash(
            package, **lineage_kwargs
        ),
        "reference_images_supplied": [parent] if parent else [],
        "provider": str(getattr(output, "provider", "") or "") if output is not None else "",
        "provider_request_id": str(getattr(output, "request_id", "") or getattr(output, "provider_request_id", "") or "") if output is not None else "",
        "provider_cost": getattr(output, "cost_usd", None) if output is not None else None,
        "provider_result": provider_result,
        "story_atom_package": package,
        "selected_branch": str(package.get("selected_branch") or package.get("reference_contract_type") or ""),
        "input_hash": item.package_hash,
        # A retry starts a new attempt for the same canonical package row.
        # Clear terminal evidence from the previous attempt before spend; a
        # new failure will stamp its current exact error in the outer loop.
        "error": "",
        "error_detail": {},
        "cast_age_alters": cast_age_should_alter(package, **lineage_kwargs),
    }


def _provider_observability(
    package: dict[str, Any],
    output: Any,
    *,
    prompt: str,
    reference_images: Sequence[Path],
) -> dict[str, Any]:
    """Serializable exact transport evidence shared by frames and clips."""
    if hasattr(output, "model_dump"):
        provider_result: Any = output.model_dump(mode="json")
    else:
        provider_result = {
            key: str(getattr(output, key))
            for key in ("image_path", "video_path", "error", "status")
            if getattr(output, key, None) is not None
        }
    return {
        "story_atom_package": package,
        "exact_provider_prompt": prompt,
        "provider_reference_order": [str(path) for path in reference_images],
        "provider": str(getattr(output, "provider", "") or ""),
        "provider_request_id": str(
            getattr(output, "request_id", "")
            or getattr(output, "provider_request_id", "")
            or ""
        ),
        "provider_cost": getattr(output, "cost_usd", None),
        "provider_result": provider_result,
    }


def _exact_authored_text(
    package: dict[str, Any], key: str, *, package_kind: str
) -> str:
    """Return one exact package-authored identifier or fail closed."""
    value = package.get(key)
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise RuntimeError(
            f"current {package_kind} package has no exact authored {key}"
        )
    return value


def _stamp(
    state: dict[str, Any],
    item: PlannedItem,
    *,
    status: str,
    artifact: str = "",
    video: bool = False,
    extra: dict[str, Any] | None = None,
) -> None:
    stamp_package_execution(
        state,
        item.identity,
        package_id=item.identity,
        package_kind=item.kind,
        input_authoring_revision=item.authoring_revision,
        current_authoring_revision=item.current_authoring_revision,
        input_package_hash=item.package_hash,
        reference_binding_hash=item.bindings.digest,
        execution_lane=item.execution_lane,
        status=status,
        artifact=artifact,
        video=video,
        resolved_artifact_ids=[
            str(row.get("cid") or row.get("parent_package_id") or row.get("path") or "")
            for row in item.bindings.items
            if row.get("path")
        ],
        stale_reason="" if status == COMPLETE else item.reason,
        **(extra or {}),
    )


def _stamp_alias(
    state: dict[str, Any],
    item: PlannedItem,
    alias: str,
    *,
    status: str,
    artifact: str,
    video: bool = False,
    extra: dict[str, Any] | None = None,
) -> None:
    """Write a logical/UI lookup row that can never prove package freshness."""
    key = str(alias or "").strip()
    if not key or key == item.identity:
        return
    stamp_package_execution(
        state,
        key,
        package_id=item.identity,
        package_kind=item.kind,
        input_authoring_revision=item.authoring_revision,
        current_authoring_revision=item.current_authoring_revision,
        input_package_hash=item.package_hash,
        reference_binding_hash=item.bindings.digest,
        execution_lane=item.execution_lane,
        artifact_alias_of=item.identity,
        status=status,
        artifact=artifact,
        video=video,
        resolved_artifact_ids=[
            str(row.get("cid") or row.get("parent_package_id") or row.get("path") or "")
            for row in item.bindings.items
            if row.get("path")
        ],
        **(extra or {}),
    )


def _copy_verified_output(root: Path, source: Any, rel: str, *, kind: str) -> str:
    source_path = Path(source or "")
    if not source_path.is_file() or source_path.stat().st_size <= 0:
        raise RuntimeError(f"{kind} provider returned no usable artifact")
    dest = root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if source_path != dest:
        # Temp file + rename: a kill mid-copy used to leave a truncated
        # frame or clip at the canonical path, which billing then treated as
        # the durable artifact and charged for (2026-09-04 audit, D-19).
        path_write_bytes_atomic(dest, source_path.read_bytes())
    if not dest.is_file() or dest.stat().st_size <= 0:
        raise RuntimeError(f"{kind} artifact was not materialized at {rel}")
    return rel


def _reference_label(
    root: Path,
    rel: str,
    kind: str,
    package: dict[str, Any],
) -> str:
    """Resolve the authored display label without assembling visual identity."""
    generation_fields = package.get("generation_fields")
    explicit = next(
        (
            str(value).strip()
            for value in (
                package.get("name"),
                package.get("label"),
                generation_fields.get("name") if isinstance(generation_fields, dict) else "",
            )
            if str(value or "").strip()
        ),
        "",
    )
    # Base cast packages carry their authored name directly. Prop/location and
    # derivative package rows currently rely on the same canonical graph name
    # projection used by Studio cards and the legacy tagger.
    if explicit and kind.endswith("_base"):
        return explicit
    try:
        from media.image_tagger import resolve_entity_name, resolve_label

        entity_type = {
            "cast_base": "cast",
            "cast_variant": "cast_variant",
            "prop_base": "prop",
            "prop_variant": "prop_variant",
            "location_base": "location",
            "location_variant": "location_variant",
        }.get(kind, "")
        entity_id = str(
            package.get("entity_id")
            or package.get("cast_id")
            or package.get("prop_id")
            or package.get("location_id")
            or ""
        ).strip()
        # A location grid/cell and a prop grid belong to the entity as a whole;
        # their filenames are composite implementation details, not authored
        # display names. Cast/prop derivatives keep the path-specific state
        # label when the graph provides one.
        if kind in {"location_base", "location_variant", "prop_base"} or (
            kind == "prop_variant"
            and is_prop_state_grid_path(rel, str(package.get("prop_id") or ""))
        ):
            entity_name = str(resolve_entity_name(entity_id, root) or "").strip()
            if entity_name:
                return entity_name
        resolved = str(resolve_label(root / rel, entity_type, root) or "").strip()
        if resolved:
            return resolved
        entity_name = str(resolve_entity_name(entity_id, root) or "").strip()
        if entity_name:
            return entity_name
    except Exception as exc:  # noqa: BLE001 - visible tagging is advisory
        LOGGER.warning("reference_label_resolution_failed kind=%s rel=%s error=%s", kind, rel, exc)
    return explicit


def _tag_reference_output(
    root: Path,
    rel: str,
    kind: str,
    package: dict[str, Any],
    *,
    inherited_from: Path | None = None,
) -> tuple[bool, str]:
    """Burn the human name chip onto a cast or prop plate.

    Location plates stay unlabeled — their wrap cells already carry bearing
    keys, and a second name chip is not needed for identity. Cast and prop
    tags stay; video/frame prefixes forbid painting those chips into the shot.
    """
    if kind.startswith("location"):
        label = _reference_label(root, rel, kind, package)
        return False, label
    label = _reference_label(root, rel, kind, package)
    target = root / rel
    if not label or not target.is_file():
        LOGGER.warning("reference_image_tag_skipped kind=%s rel=%s label=%r", kind, rel, label)
        return False, label
    from media.image_tagger import inherit_tag_record, tag_image

    if inherited_from is not None and inherit_tag_record(
        Path(inherited_from),
        target,
        root,
        expected_label=label,
    ):
        return True, label
    tagged = bool(tag_image(target, label, root, force=False))
    return tagged, label


def _artifact_content_hash(root: Path, rel: str) -> str:
    """Stable output identity that survives worker-local file eviction."""
    target = root / rel
    if not target.is_file():
        return ""
    digest = hashlib.sha256()
    with target.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _primary_clip_duration(package: dict[str, Any]) -> int:
    return clip_runtime_spec(package).duration_s


_NAME_RESOLVERS: dict[str, tuple[float, Any]] = {}


def _named_frame_package(root: Path, package: Mapping[str, Any]) -> dict[str, Any]:
    """The frame package with its prompt's ids read as names for the renderer."""
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph
        from pipeline.storyatom.packages.prompt_names import graph_name_resolver

        key = str(root)
        stamp = 0.0
        graph_file = root / "story_atom"
        try:
            stamp = graph_file.stat().st_mtime
        except OSError:
            pass
        cached = _NAME_RESOLVERS.get(key)
        if cached is None or cached[0] != stamp:
            resolver = graph_name_resolver(open_story_atom_graph(root))
            _NAME_RESOLVERS[key] = (stamp, resolver)
        else:
            resolver = cached[1]
        named = dict(package)
        named["prompt"] = resolver(str(package.get("prompt") or ""))
        return named
    except Exception as exc:  # noqa: BLE001 - names are a courtesy to the renderer, ids still render
        LOGGER.warning("frame_prompt_names_unavailable frame=%s error=%s", package.get("frame_id"), exc)
        return dict(package)


def _graph_dialogue_gap_for_clip(root: Path, spec: Any) -> list[GraphLine]:
    """Authored lines on the clip's pictures that the package does not own."""
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        graph = open_story_atom_graph(root)
        if not graph.ready:
            return []
        return graph_dialogue_gap(graph, spec.frame_ids, spec.dialogue_ids)
    except Exception as exc:  # noqa: BLE001 - the package still renders; the gap read is advisory
        LOGGER.warning("clip_dialogue_graph_fallback_unavailable clip=%s error=%s", spec.clip_id, exc)
        return []


def _enrich_clip_package(
    root: Path,
    package: dict[str, Any],
    *,
    allow_legacy_graph: bool,
) -> dict[str, Any]:
    """Compatibility-only graph overlay.

    A revisioned package of any schema is a closed authoring contract.
    Prompt, dialogue, duration, and frame lists stay as packaged. Binding
    recovery for an already-authored wave 1–3.5 location lives in
    ``graph_recovery`` and only remaps a place-view token onto that loc_*.
    Filling a missing creative field from the graph is still forbidden.
    """
    if is_video_v2(package) or not allow_legacy_graph:
        return package
    clip_id = str(package.get("clip_id") or package.get("package_id") or "").strip()
    if not clip_id:
        return package
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        sa = open_story_atom_graph(root)
        row = sa.clip_plan_row_for(clip_id)
        if row is None:
            for frame_id in package.get("frames_consumed") or package.get("frame_ids") or []:
                row = sa.clip_plan_row_for(str(frame_id))
                if row is not None:
                    break
        return overlay_clip_plan_row(package, row)
    except Exception:
        return package


def _clip_reference_images(root: Path, item: PlannedItem) -> list[Path]:
    """Non-chronological plates in the package's authored order."""
    if is_video_v2(item.package):
        seen: set[Path] = set()
        out: list[Path] = []
        for row in item.bindings.items:
            if str(row.get("role") or "") == "frame":
                continue
            path = _binding_path(root, row)
            if path is None or path in seen:
                continue
            seen.add(path)
            out.append(path)
        return out

    seen: set[Path] = set()
    ordered: list[Path] = []
    for role in ("cast", "place", "prop"):
        for path in _resolved_paths(root, item, role):
            if path not in seen:
                seen.add(path)
                ordered.append(path)
    frame_paths = set(_resolved_paths(root, item, "frame"))
    for path in _resolved_paths(root, item):
        if path not in seen and path not in frame_paths:
            seen.add(path)
            ordered.append(path)
    return ordered


def _v2_ordered_frame_paths(root: Path, item: PlannedItem) -> list[Path]:
    wanted = [
        str(row.get("frame_id") or "").strip()
        for row in item.package.get("frames") or []
        if isinstance(row, dict) and str(row.get("frame_id") or "").strip()
    ]
    by_id: dict[str, Path] = {}
    for row in item.bindings.items:
        if str(row.get("role") or "") != "frame":
            continue
        frame_id = str(row.get("frame_id") or row.get("cid") or "").strip()
        path = _binding_path(root, row)
        if frame_id and path is not None:
            by_id[frame_id] = path
    missing = [frame_id for frame_id in wanted if frame_id not in by_id]
    if missing:
        raise RuntimeError(
            f"{item.identity} declares frames {wanted} but missing resolved stills: {missing}"
        )
    return [by_id[frame_id] for frame_id in wanted]


def _v2_ordered_reference_paths(root: Path, item: PlannedItem) -> list[Path]:
    """Transport frames first, then identities, props, and places.

    Within each class the package/binding order is preserved. This is purely a
    provider-slot adaptation: Story Atom still selects every frame and entity.
    """
    ordered: list[Path] = []
    seen: set[Path] = set()

    def append(row: dict[str, Any]) -> None:
        path = _binding_path(root, row)
        if path is not None and path not in seen:
            seen.add(path)
            ordered.append(path)

    frame_rows = {
        str(row.get("frame_id") or row.get("cid") or ""): row
        for row in item.bindings.items
        if str(row.get("role") or "") == "frame"
    }
    for frame in item.package.get("frames") or []:
        if isinstance(frame, dict):
            row = frame_rows.get(str(frame.get("frame_id") or ""))
            if row is not None:
                append(row)

    role_groups = (
        {"cast", "extra", "crowd"},
        {"prop"},
        {"place", "location"},
    )
    for roles in role_groups:
        for row in item.bindings.items:
            if str(row.get("role") or "") in roles:
                append(row)
    for row in item.bindings.items:
        append(row)
    return ordered


def _identity_plate_label(root: Path, row: dict[str, Any], path: Path) -> str:
    from media.image_tagger import resolve_label

    for entity_type in ("cast_variant", "cast", "prop_variant", "prop"):
        try:
            resolved = str(resolve_label(path, entity_type, root) or "").strip()
        except Exception:
            resolved = ""
        if resolved and resolved not in {path.stem, path.name}:
            return resolved
    cid = str(row.get("reference_id") or row.get("cid") or path.stem).strip()
    return cid.replace("_", " ") or path.stem


def _v2_cast_sheet_entries(root: Path, item: PlannedItem) -> list[tuple[Path, str]]:
    """Cast/extra/crowd plates in the same order the provider would have seen."""
    seen: set[Path] = set()
    entries: list[tuple[Path, str]] = []
    for row in item.bindings.items:
        if str(row.get("role") or "") not in VIDEO_V2_CAST_TRANSPORT_ROLES:
            continue
        path = _binding_path(root, row)
        if path is None or path in seen:
            continue
        seen.add(path)
        entries.append((path, _identity_plate_label(root, row, path)))
    return entries


def _v2_cast_sheet_paths(root: Path, item: PlannedItem) -> list[Path]:
    return [path for path, _label in _v2_cast_sheet_entries(root, item)]


def _v2_transport_reference_paths(root: Path, item: PlannedItem) -> list[Path]:
    """Provider image list after stitching people plates into one sheet.

    Story Atom still selected every plate. This only changes how many Grok
    slots those plates occupy.
    """
    ordered = _v2_ordered_reference_paths(root, item)
    people = _v2_cast_sheet_entries(root, item)
    if len(people) < 2:
        return ordered
    clip_id = str(item.package.get("clip_id") or item.identity or "clip").strip()
    sheet = cast_reference_sheet(
        [path for path, _label in people],
        root / "video" / "ref_packs" / clip_id / "cast_sheet.jpg",
        labels=[label for _path, label in people],
    )
    people_set = {path for path, _label in people}
    transported: list[Path] = []
    inserted = False
    for path in ordered:
        if path in people_set:
            if not inserted:
                transported.append(sheet)
                inserted = True
            continue
        transported.append(path)
    return transported


def _v2_reference_inputs(
    frames: list[Path],
    ordered_references: list[Path],
) -> tuple[list[Path], list[Path]]:
    """Move only the authored opening anchor into the provider primary slot.

    Every remaining image stays in the mechanical provider order: later clip
    frames, cast/extra/crowd identities, props, then locations. Required-
    capacity validation happens in the binding resolver before this helper.
    """
    if not frames:
        raise RuntimeError("Story Atom v2 clip has no resolved opening anchor")
    opening = frames[0]
    remaining = list(ordered_references)
    try:
        remaining.remove(opening)
    except ValueError as exc:
        raise RuntimeError(
            "Story Atom v2 reference plan does not contain its opening anchor"
        ) from exc
    later_frames = set(frames[1:])
    owned_later = [path for path in remaining if path in later_frames]
    return remaining, owned_later


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RuntimeError(f"v2 {label} must be an authored JSON number")
    if isinstance(value, float) and not math.isfinite(value):
        raise RuntimeError(f"v2 {label} must be finite")
    if isinstance(value, int) and value.bit_length() > 1024:
        raise RuntimeError(f"v2 {label} is too large for a provider clock")
    return float(value)


def _timeline_rows(value: Any, label: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise RuntimeError(f"v2 {label} must be the authored JSON list from Story Atom")
    rows: list[dict[str, Any]] = []
    for index, row in enumerate(value):
        if not isinstance(row, dict):
            raise RuntimeError(f"v2 {label}[{index}] is not an authored object")
        start_key = "start_s" if "start_s" in row else "start"
        end_key = "end_s" if "end_s" in row else "end"
        if start_key not in row or end_key not in row:
            raise RuntimeError(f"v2 {label}[{index}] must carry authored start_s/end_s timing")
        start = _number(row.get(start_key), f"{label}[{index}].{start_key}")
        end = _number(row.get(end_key), f"{label}[{index}].{end_key}")
        if start < 0 or end <= start:
            raise RuntimeError(f"v2 {label}[{index}] has invalid authored timing {start:g}-{end:g}s")
        rows.append(dict(row))
    return rows


def _timeline_interval(row: dict[str, Any], label: str) -> tuple[float, float]:
    start_key = "start_s" if "start_s" in row else "start"
    end_key = "end_s" if "end_s" in row else "end"
    return (
        _number(row.get(start_key), f"{label}.{start_key}"),
        _number(row.get(end_key), f"{label}.{end_key}"),
    )


def _dialogue_rows(extension: dict[str, Any]) -> list[dict[str, Any]]:
    value = extension.get("dialogue")
    if not isinstance(value, list):
        raise RuntimeError("v2 extension.dialogue must be the authored Story Atom list")
    rows: list[dict[str, Any]] = []
    for index, row in enumerate(value):
        if not isinstance(row, dict):
            raise RuntimeError(f"v2 extension.dialogue[{index}] is not an authored object")
        start = _number(row.get("start_s"), f"extension.dialogue[{index}].start_s")
        end = _number(row.get("end_s"), f"extension.dialogue[{index}].end_s")
        if start < 0 or end <= start:
            raise RuntimeError(f"v2 extension.dialogue[{index}] has invalid authored timing")
        rows.append(row)
    return rows


def _acting_dialogue_rows(package: dict[str, Any]) -> list[dict[str, Any]]:
    acting = package.get("acting")
    if not isinstance(acting, dict):
        return []
    value = acting.get("dialogue")
    if value is None:
        return []
    if not isinstance(value, list):
        raise RuntimeError("v2 acting.dialogue must be the authored Story Atom list")
    rows: list[dict[str, Any]] = []
    for index, row in enumerate(value):
        if not isinstance(row, dict):
            raise RuntimeError(f"v2 acting.dialogue[{index}] is not an authored object")
        start = _number(row.get("start_s"), f"acting.dialogue[{index}].start_s")
        end = _number(row.get("end_s"), f"acting.dialogue[{index}].end_s")
        if start < 0 or end <= start:
            raise RuntimeError(f"v2 acting.dialogue[{index}] has invalid authored timing")
        rows.append(row)
    return rows


def _format_v2_primary_window(
    package: dict[str, Any], start_s: float, end_s: float
) -> str:
    """Serialize one authored primary window, including the first request."""
    motion = package.get("motion")
    if not isinstance(motion, dict):
        raise RuntimeError("v2 motion must be the authored Story Atom object")
    direction = motion.get("direction")
    if not isinstance(direction, str) or not direction.strip():
        raise RuntimeError("v2 motion.direction must be the authored Story Atom string")
    return format_v2_provider_prose(
        direction=direction.strip(),
        motion_timeline=motion.get("timeline"),
        motion_label="motion.timeline",
        acting_rows=_acting_dialogue_rows(package),
        light=_v2_light_from_opening(package) if start_s == 0.0 else "",
        window_start=start_s,
        window_end=end_s,
        window_note=(
            "Continue the same clip from "
            f"{start_s:.2f}s through {end_s:.2f}s. Do not replay earlier action."
            if start_s > 0
            else ""
        ),
        include_spoken=True,
        voices_by_cast=_voices_by_cast(package),
    )


def _v2_primary_overflow_transport(
    package: dict[str, Any], duration_s: int
) -> tuple[float, tuple[str, ...], tuple[float, ...]]:
    """Partition one authored primary with the shared speech/motion-aware planner."""
    dialogue, motion, other = authored_transport_boundaries(package, segment="primary")
    windows = plan_provider_windows(
        float(duration_s),
        dialogue=dialogue,
        motion=motion,
        other=other,
        label="v2 primary",
        # Acting may deliberately carry a delivery beyond the planner's
        # primary cut. Do not expand or retime that authored cut here. The
        # primary request omits a crossing spoken interval and the existing
        # Whisper completion path continues it from the rendered tail.
        allow_dialogue_overflow=True,
    )
    if not windows:
        return 0.0, (), ()
    primary_s = windows[0][1] - windows[0][0]
    overflow = windows[1:]
    if not overflow:
        return primary_s, (), ()
    prompts = tuple(
        _format_v2_primary_window(package, start_s, end_s)
        for start_s, end_s in overflow
    )
    durations = tuple(end_s - start_s for start_s, end_s in overflow)
    return primary_s, prompts, durations


def _format_v2_extension_segment(package: dict[str, Any], start_s: float, end_s: float) -> str:
    extension = package.get("extension")
    if not isinstance(extension, dict):
        raise RuntimeError("v2 extension must be the authored Story Atom object")
    direction = extension.get("motion_direction")
    if not isinstance(direction, str) or not direction.strip():
        raise RuntimeError("v2 extension.motion_direction must be the authored Story Atom string")
    motion_rows = _timeline_rows(extension.get("timeline"), "extension.timeline")
    for index, row in enumerate(_dialogue_rows(extension)):
        line_start = _number(row.get("start_s"), f"extension.dialogue[{index}].start_s")
        line_end = _number(row.get("end_s"), f"extension.dialogue[{index}].end_s")
        if line_end <= start_s or line_start >= end_s:
            continue
        if line_start < start_s or line_end > end_s:
            raise RuntimeError(
                f"v2 extension dialogue {row.get('dialogue_id') or index} crosses provider window {start_s:g}-{end_s:g}s; "
                "Morpheus refuses to duplicate or truncate authored speech"
            )
    return format_v2_provider_prose(
        direction=direction.strip(),
        motion_timeline=extension.get("timeline"),
        motion_label="extension.timeline",
        acting_rows=_dialogue_rows(extension),
        window_start=start_s,
        window_end=end_s,
        window_note=(
            "Continue the same clip from "
            f"{start_s:.2f}s through {end_s:.2f}s. Do not replay earlier action."
        ),
        include_direction=start_s == 0.0 or not motion_rows,
        include_spoken=True,
        voices_by_cast=_voices_by_cast(package),
    )


def _v2_extension_transport(
    package: dict[str, Any], duration_s: int
) -> tuple[tuple[str, ...], tuple[float, ...]]:
    """Partition one logical extension with the same planner as primary overflow."""
    if duration_s <= 0:
        return (), ()
    extension = package.get("extension")
    if not isinstance(extension, dict):
        raise RuntimeError("v2 extension must be the authored Story Atom object")
    capabilities = default_video_capabilities()
    max_window = float(capabilities.max_continuation_duration_s)
    dialogue, motion_rows, other = authored_transport_boundaries(package, segment="extension")
    if float(duration_s) > max_window and not motion_rows:
        extension_direction = str(extension.get("motion_direction") or "")
        if not _direction_is_timestamped_prose(extension_direction):
            raise RuntimeError(
                "v2 logical extension requires multiple provider calls but carries no authored extension.timeline; "
                "Morpheus refuses to duplicate or invent Motion across transport windows"
            )
    windows = plan_provider_windows(
        float(duration_s),
        dialogue=dialogue,
        motion=motion_rows,
        other=other,
        label="v2 extension",
    )
    prompts = tuple(
        _format_v2_extension_segment(package, start, end) for start, end in windows
    )
    durations = tuple(end - start for start, end in windows)
    return prompts, durations


def _reference_audit(item: PlannedItem) -> list[dict[str, Any]]:
    return [
        {
            "role": row.get("role"),
            "reference_role": row.get("reference_role"),
            "cid": row.get("cid"),
            "frame_id": row.get("frame_id"),
            "path": row.get("path"),
            "exists": bool(row.get("exists")),
            "optional_missing": bool(row.get("optional_missing")),
        }
        for row in item.bindings.items
    ]


def _stamp_clip_aliases(
    state: dict[str, Any],
    item: PlannedItem,
    spec,
    *,
    status: str,
    artifact: str,
    extra: dict[str, Any] | None = None,
) -> None:
    payload = extra or {}
    _stamp(state, item, status=status, artifact=artifact, video=True, extra=payload)
    aliases = [spec.clip_id]
    for frame_id in spec.frame_ids:
        aliases.extend((f"video_{frame_id}", frame_id, f"clip_{frame_id}"))
    for alias in dict.fromkeys(aliases):
        if alias == item.identity:
            continue
        if alias in spec.frame_ids:
            # A frame CID owns its image package fingerprints. Clip lookup at
            # that same CID augments the row with namespaced video evidence;
            # it must not replace the frame's canonical package_id/hash/revision.
            stamp_artifact(
                state,
                alias,
                video_artifact_id=artifact,
                video_alias_of=item.identity,
                video_status=status,
                video_input_authoring_revision=item.authoring_revision,
                video_current_authoring_revision=item.current_authoring_revision,
                video_input_package_hash=item.package_hash,
                video_reference_binding_hash=item.bindings.digest,
                video_execution_lane=item.execution_lane,
            )
            continue
        stamp_package_execution(
            state,
            alias,
            package_id=item.identity,
            package_kind=item.kind,
            input_authoring_revision=item.authoring_revision,
            current_authoring_revision=item.current_authoring_revision,
            input_package_hash=item.package_hash,
            reference_binding_hash=item.bindings.digest,
            execution_lane=item.execution_lane,
            artifact_alias_of=item.identity,
            status=status,
            artifact=artifact,
            video=True,
            resolved_artifact_ids=list(spec.frame_ids),
            **payload,
        )


async def execute_planned_item(
    project_dir: Path | str,
    item: PlannedItem,
    *,
    generate: GenerateFn,
    state: dict[str, Any],
    style: str = "",
    style_prefix: str = "",
    packages_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    root = Path(project_dir)
    package = item.package
    kind = item.kind
    legacy_compat = item.execution_lane == LANE_LEGACY_PACKAGE
    packages_by_id = dict(packages_by_id or {})
    age_kwargs = _age_lineage_kwargs(package, packages_by_id)

    if kind in _REFERENCE_KINDS:
        if legacy_compat:
            cast_id = str(package.get("cast_id") or item.identity)
            logical_cast_id = str(
                package.get("target_state_id")
                or package.get("target_age_id")
                or package.get("cast_id")
                or ""
            )
        elif kind.startswith("cast_"):
            _exact_authored_text(package, "package_id", package_kind=kind)
            cast_id = _exact_authored_text(package, "cast_id", package_kind=kind)
            logical_cast_id = cast_id
            if kind == "cast_variant":
                _exact_authored_text(
                    package, "parent_package_id", package_kind=kind
                )
                variant_kind = _exact_authored_text(
                    package, "variant_kind", package_kind=kind
                )
                _exact_authored_text(
                    package, "target_age_id", package_kind=kind
                )
                if variant_kind == "age":
                    logical_cast_id = _exact_authored_text(
                        package, "target_age_id", package_kind=kind
                    )
                elif variant_kind == "state":
                    logical_cast_id = _exact_authored_text(
                        package, "target_state_id", package_kind=kind
                    )
                else:
                    raise RuntimeError(
                        "current cast_variant package has invalid authored variant_kind"
                    )
        else:
            entity_kind = kind.split("_", 1)[0]
            _exact_authored_text(package, "package_id", package_kind=kind)
            cast_id = _exact_authored_text(package, f"{entity_kind}_id", package_kind=kind)
            logical_cast_id = cast_id
            if kind.endswith("_variant"):
                _exact_authored_text(package, "parent_package_id", package_kind=kind)
                logical_cast_id = _exact_authored_text(package, "variant_id", package_kind=kind)
        supplied_bindings = _resolved_paths(root, item, "supplied_root")
        if kind.endswith("_base") and (
            str(package.get("source_mode") or "") == "supplied" or supplied_bindings
        ):
            asset = (
                str(supplied_bindings[0].relative_to(root).as_posix())
                if supplied_bindings
                else str((package.get("reference_assets") or [""])[0] or "")
            )
            supplied = root / asset if asset and not Path(asset).is_absolute() else Path(asset)
            if not asset or not supplied.is_file() or supplied.stat().st_size <= 0:
                raise RuntimeError("supplied_reference_asset_missing")
            package_native_contract = isinstance(package.get("reference_contract"), dict)
            canonical_rel = _reference_output_rel(package) if package_native_contract else asset
            if package_native_contract:
                _copy_verified_output(root, supplied, canonical_rel, kind=kind)
            tagged, visible_label = _tag_reference_output(
                root,
                canonical_rel,
                kind,
                package,
                inherited_from=supplied,
            )
            lineage = _reference_lineage(
                item, packages_by_id=packages_by_id
            )
            lineage.update({
                "source_asset_id": asset,
                "reference_contract_type": "supplied_reference",
                "selected_branch": "supplied_reference",
                "visible_label": visible_label,
                "image_tagged": tagged,
                "artifact_content_hash": _artifact_content_hash(root, canonical_rel),
            })
            alias_row = (state.get("artifacts") or {}).get(cast_id, {})
            alias_status = str(
                alias_row.get("status") if isinstance(alias_row, dict) else ""
            ).strip()
            if alias_status not in {
                "user_uploaded",
                "user-upload",
                "uploaded",
                "ui_upload",
                "user_upload",
                "agent_locked",
            }:
                alias_status = COMPLETE
            _stamp(
                state,
                item,
                status=COMPLETE,
                artifact=canonical_rel,
                extra={"source_mode": "supplied", **lineage},
            )
            _stamp_alias(
                state,
                item,
                cast_id,
                # The alias is also the immutable supplied-input row. Changing
                # its upload status to ``complete`` changes the resolved
                # binding fingerprint immediately after execution, making the
                # package stale despite identical bytes.
                status=alias_status,
                artifact=canonical_rel,
                extra={"source_mode": "supplied", **lineage},
            )
            return canonical_rel
        # Single-age / primary-age plates inherit cast_base as truth. Do not
        # spend a provider age-edit; copy the parent image through.
        if (
            kind == "cast_variant"
            and str(package.get("variant_kind") or "").strip() == "age"
            and not cast_age_should_alter(package, **age_kwargs)
        ):
            parents = _resolved_paths(root, item, "parent")
            if not parents:
                raise RuntimeError("cast_age_passthrough_parent_missing")
            parent_path = parents[0]
            output_rel = _reference_output_rel(package)
            parent_rel = str(parent_path.relative_to(root).as_posix())
            _copy_verified_output(root, parent_path, output_rel, kind=kind)
            tagged, visible_label = _tag_reference_output(
                root,
                output_rel,
                kind,
                package,
                inherited_from=parent_path,
            )
            lineage = _reference_lineage(
                item,
                prompt="",
                parent=parent_rel,
                packages_by_id=packages_by_id,
            )
            lineage.update({
                "source_asset_id": parent_rel,
                "reference_contract_type": "primary_age_passthrough",
                "selected_branch": "primary_age_passthrough",
                "visible_label": visible_label,
                "image_tagged": tagged,
                "artifact_content_hash": _artifact_content_hash(root, output_rel),
                "exact_provider_prompt": "",
            })
            _stamp(
                state,
                item,
                status=COMPLETE,
                artifact=output_rel,
                extra=lineage,
            )
            _stamp_alias(
                state,
                item,
                # The primary-age plate is addressed by its authored age id.
                # Stamping it over the cast root destroys the immutable
                # user-upload pointer used to detect real source replacements.
                logical_cast_id,
                status=COMPLETE,
                artifact=output_rel,
                extra=lineage,
            )
            return output_rel
        if legacy_compat:
            preset = ""
            if kind == "cast_variant" and package.get("variant_kind") == "age":
                if cast_age_should_alter(package, **age_kwargs):
                    preset = age_change_prompt(
                        age_of_life=age_of_life_label(
                            str(package.get("target_age_id") or "")
                        )
                    )
            elif kind == "cast_variant":
                preset = outfit_change_prompt()
            prompt = enveloped_instruction(
                package,
                style=style_prefix or style,
                preset=preset,
                **age_kwargs,
            )
        else:
            # ``delta`` / ``construction`` is already the package-owned
            # renderer instruction. Do not turn an age id into prose or prepend
            # a generic age/outfit edit story: that would make Morpheus a
            # second author.
            authored_instruction = package_instruction(package, **age_kwargs)
            if not authored_instruction.strip():
                raise RuntimeError(
                    f"{kind} package has no authored renderer instruction"
                )
            prompt = enveloped_instruction(
                package,
                style=style_prefix or style,
                preset=reference_provider_preset(package, **age_kwargs),
                **age_kwargs,
            )
        output_rel = _reference_output_rel(package)
        parents = _resolved_paths(root, item, "parent")
        payload = CastImageInput(
            cast_id=cast_id,
            prompt=prompt,
            media_style=style,
            media_style_prefix=style_prefix,
            output_dir=root,
            base_image=parents[0] if parents else None,
            output_path=root / output_rel,
            aspect_ratio=(
                "16:9" if kind.startswith("location_")
                else "1:1" if kind.startswith("prop_")
                else ""
            ),
        )
        parent_rel = str(parents[0].relative_to(root).as_posix()) if parents else ""
        # Persist the exact consumed package, revision, prompt and parent before
        # provider spend.  A thrown provider exception must not erase the input
        # evidence needed to distinguish authoring, resolution and provider
        # failures.
        _stamp(
            state,
            item,
            status="running",
            extra=_reference_lineage(
                item,
                prompt=prompt,
                parent=parent_rel,
                packages_by_id=packages_by_id,
            ),
        )
        save_production_state(root, state)

        attempts = _REFERENCE_RENDER_ATTEMPTS
        output = None
        for attempt in range(1, _PROVIDER_TRANSIENT_RENDER_ATTEMPTS + 1):
            try:
                output = await generate("cast_image", payload)
            except Exception as exc:
                retryable = _provider_failure_retryable(exc)
                if retryable:
                    attempts = _PROVIDER_TRANSIENT_RENDER_ATTEMPTS
                if attempt >= attempts or not retryable:
                    raise
                cause = _provider_failure_cause(exc)
                LOGGER.warning(
                    "package_reference_provider_retry id=%s kind=%s attempt=%s/%s cause=%s error=%s",
                    item.identity,
                    kind,
                    attempt,
                    attempts,
                    cause,
                    exc,
                )
                await _sleep_provider_retry(attempt)
                continue
            source = Path(getattr(output, "image_path", None) or "")
            if source.is_file() and source.stat().st_size > 0:
                break
            retryable = _provider_failure_retryable(output)
            if retryable:
                attempts = _PROVIDER_TRANSIENT_RENDER_ATTEMPTS
            if attempt >= attempts:
                break
            if not retryable and attempt >= _REFERENCE_RENDER_ATTEMPTS:
                break
            if source.is_file() and source.stat().st_size <= 0:
                source.unlink(missing_ok=True)
            LOGGER.warning(
                "package_reference_empty_retry id=%s kind=%s attempt=%s/%s cause=%s error=%s",
                item.identity,
                kind,
                attempt,
                attempts,
                _provider_failure_cause(output) if retryable else "empty",
                _provider_failure_message(kind, output),
            )
            if retryable:
                await _sleep_provider_retry(attempt)
            continue
        source = getattr(output, "image_path", None)
        if not source or not Path(source).is_file() or Path(source).stat().st_size <= 0:
            raise RuntimeError(_provider_failure_message(kind, output))
        _copy_verified_output(root, source, output_rel, kind=kind)
        tagged, visible_label = _tag_reference_output(
            root,
            output_rel,
            kind,
            package,
        )
        lineage = _reference_lineage(
            item,
            prompt=prompt,
            parent=parent_rel,
            output=output,
            packages_by_id=packages_by_id,
        )
        lineage["visible_label"] = visible_label
        lineage["image_tagged"] = tagged
        lineage["artifact_content_hash"] = _artifact_content_hash(root, output_rel)
        _stamp(state, item, status=COMPLETE, artifact=output_rel, extra=lineage)
        _stamp_alias(
            state,
            item,
            logical_cast_id,
            status=COMPLETE,
            artifact=output_rel,
            extra=lineage,
        )
        return output_rel

    if kind == "frame":
        if (
            item.execution_lane != LANE_LEGACY_PACKAGE
            and not package_instruction(package).strip()
        ):
            raise RuntimeError("frame package has no authored renderer instruction")
        prompt = enveloped_instruction(
            _named_frame_package(root, package),
            style=style_prefix or style,
            preset=FRAME_STILL_PRESET,
        )
        refs = _resolved_paths(root, item)
        # Blocking marked this shot as >=75% the same picture as an earlier
        # frame and named the difference, so the named still is the base image
        # this render continues from. It ships as image1, ahead of the plates.
        # It stays in `refs` too; build_reference_pack drops the duplicate.
        sequential_refs = _resolved_paths(root, item, "sequential")
        reuse = _package_reuse(package)
        chain_hops: list[str] = []
        if reuse and not sequential_refs:
            sequential_refs, chain_hops = _sequential_chain_fallback(root, package, packages_by_id)
        if reuse and sequential_refs:
            # The edit leads everything, including the style envelope: the
            # renderer is changing a picture it is given, not drawing one.
            base_frame_id = chain_hops[-1] if chain_hops else str(reuse.get("of") or "")
            prompt = "\n\n".join(
                part for part in (reuse_edit_prefix(reuse, base_frame_id=base_frame_id), prompt) if part
            )
        frame_id = (
            str(package.get("frame_id") or item.identity)
            if legacy_compat
            else _exact_authored_text(package, "frame_id", package_kind=kind)
        )
        payload = FrameInput(
            frame_id=frame_id,
            prompt=prompt,
            reference_images=refs,
            output_dir=root,
            reference_mode="frame",
            sequential_reference_images=sequential_refs,
        )
        output = await generate("frame", payload)
        rel = frame_image_path(frame_id)
        _copy_verified_output(root, getattr(output, "image_path", None), rel, kind=kind)
        provider_evidence = _provider_observability(
            package,
            output,
            prompt=prompt,
            reference_images=refs,
        )
        provider_evidence["artifact_content_hash"] = _artifact_content_hash(root, rel)
        provider_evidence["reference_packing"] = _reference_audit(item)
        continuation = _sequential_audit(item, sequential_refs)
        if continuation:
            if chain_hops:
                continuation["chain"] = chain_hops
            provider_evidence["sequential_continuation"] = continuation
        _stamp(
            state,
            item,
            status=COMPLETE,
            artifact=rel,
            extra=provider_evidence,
        )
        _stamp_alias(
            state,
            item,
            frame_id,
            status=COMPLETE,
            artifact=rel,
            extra=provider_evidence,
        )
        return rel

    if kind == "comic_page":
        if (
            item.execution_lane != LANE_LEGACY_PACKAGE
            and not package_instruction(package).strip()
        ):
            raise RuntimeError(
                "comic_page package has no authored renderer instruction"
            )
        prompt = enveloped_instruction(package, style=style_prefix or style)
        refs = _resolved_paths(root, item)
        page_id = (
            str(package.get("page_id") or item.identity)
            if legacy_compat
            else _exact_authored_text(package, "page_id", package_kind=kind)
        )
        payload = FrameInput(
            frame_id=page_id,
            prompt=prompt,
            reference_images=refs,
            output_dir=root,
            reference_mode="page_panels",
        )
        output = await generate("frame", payload)
        rel = f"comic/pages/{page_id}.png"
        _copy_verified_output(root, getattr(output, "image_path", None), rel, kind=kind)
        # Pages carry the strictest provider lock in the pipeline and used to be
        # its least auditable lane: this branch stamped a content hash and
        # nothing else, while the `frame` branch above recorded full transport
        # evidence. Assert the lock, then record what drew the page, so "a GPT
        # Image 2 page" is a durable claim rather than an assumption.
        model_used = assert_comic_page_model(
            getattr(output, "model_used", ""), page_id=page_id
        )
        provider_evidence = _provider_observability(
            package,
            output,
            prompt=prompt,
            reference_images=refs,
        )
        provider_evidence["artifact_content_hash"] = _artifact_content_hash(root, rel)
        provider_evidence["reference_packing"] = _reference_audit(item)
        # `model` is the canonical stamp field plan-vs-actual reconciliation
        # reads, and it was left empty on this branch. Record the lock beside it
        # so an audit can tell "matched the lock" from "matched by luck".
        provider_evidence["model"] = model_used
        provider_evidence["provider_model_lock"] = COMIC_PAGE_MODEL
        _stamp(
            state,
            item,
            status=COMPLETE,
            artifact=rel,
            extra=provider_evidence,
        )
        _stamp_alias(
            state,
            item,
            page_id,
            status=COMPLETE,
            artifact=rel,
            extra=provider_evidence,
        )
        return rel

    if kind == "clip":
        package = _enrich_clip_package(
            root,
            package,
            allow_legacy_graph=legacy_compat,
        )
        spec = clip_runtime_spec(
            package,
            allow_legacy_aliases=legacy_compat,
        )
        frames = _resolved_paths(root, item, "frame") if not spec.is_v2 else []
        if not spec.is_v2 and not frames:
            raise RuntimeError(f"{item.identity} has no resolved frame artifacts")
        sanitized = dict(package)
        sanitized["prompt"] = clip_owned_prompt(
            package,
            allow_legacy_reconstruction=legacy_compat,
        )
        prompt = lead_with_video_clip_prefix(
            enveloped_instruction(sanitized, style=style_prefix or style)
        )
        if spec.is_v2:
            frames = _v2_ordered_frame_paths(root, item)
            refs, owned_later = _v2_reference_inputs(
                frames,
                _v2_transport_reference_paths(root, item),
            )
            opening_image = frames[0]
        else:
            plates = _clip_reference_images(root, item)
            refs, owned_later = plates, frames[1:]
            opening_image = frames[0]
        overflow_prompts: tuple[str, ...] = ()
        overflow_durations: tuple[float, ...] = ()
        provider_primary_s = spec.duration_s
        if spec.is_v2:
            provider_primary_s, overflow_prompts, overflow_durations = (
                _v2_primary_overflow_transport(package, spec.duration_s)
            )
            if overflow_prompts:
                windowed = _format_v2_primary_window(package, 0.0, float(provider_primary_s))
                sanitized["prompt"] = windowed
                prompt = lead_with_video_clip_prefix(
                    enveloped_instruction(sanitized, style=style_prefix or style)
                )
        primary_dialogue = spec.primary_dialogue if spec.is_v2 else spec.owned_dialogue
        if spec.is_v2 and overflow_prompts:
            in_window = [
                row
                for row in _acting_dialogue_rows(package)
                if float(row.get("end_s") or 0) <= float(provider_primary_s) + 1e-9
                and float(row.get("start_s") or 0) >= -1e-9
            ]
            primary_dialogue = _format_records(
                in_window,
                v2=True,
                voices_by_cast=_voices_by_cast(package),
                include_performance=True,
            )
        if spec.is_v2:
            # The chronicle is the authority on which words a picture carries.
            # A package whose acting rows own fewer lines than its pictures
            # deliver would render a silent clip for a scripted line; append
            # the authored words, and log that the package fell short.
            primary_dialogue = append_graph_lines(
                primary_dialogue,
                _graph_dialogue_gap_for_clip(root, spec),
                project_dir=root,
                clip_id=spec.clip_id,
            )
        payload = VideoClipInput(
            frame_id=spec.primary_frame_id,
            dialogue_text=primary_dialogue,
            motion_prompt=prompt,
            frame_image_path=opening_image,
            reference_images=refs,
            owned_frame_images=owned_later,
            authoritative_reference_plan=spec.is_v2,
            media_style=style,
            suggested_duration=provider_request_seconds(float(provider_primary_s)),
            output_dir=root,
        )
        output = await generate("video_clip", payload)
        rel = f"video/clips/{spec.clip_id}.mp4"
        dest = root / rel
        video_path = getattr(output, "video_path", None)
        if (
            not video_path
            or not Path(video_path).is_file()
            or Path(video_path).stat().st_size <= 0
        ):
            # Video handlers isolate provider failures by returning a typed
            # output rather than raising. Preserve that output's native error
            # before the generic artifact copier can replace it with
            # "clip provider returned no usable artifact".
            raise RuntimeError(_provider_failure_message(kind, output))
        _copy_verified_output(root, video_path, rel, kind=kind)
        from pipeline.ensemble.clip_dialogue import trim_clip_to_logical_seconds

        trim_clip_to_logical_seconds(dest, float(provider_primary_s))

        extension_prompts: tuple[str, ...] = ()
        extension_durations: tuple[float, ...] = ()
        transport_prompts: tuple[str, ...] = ()
        if overflow_prompts:
            transport_prompts = tuple(
                lead_with_video_clip_prefix(item) for item in overflow_prompts
            )
        if spec.extension_duration_s:
            if spec.is_v2:
                authored_prompts, authored_durations = _v2_extension_transport(
                    package, spec.extension_duration_s
                )
                extension_prompts = tuple(
                    lead_with_video_clip_prefix(item) for item in authored_prompts
                )
                extension_durations = authored_durations
            else:
                if spec.extension_prompt:
                    extension_prompts = (spec.extension_prompt,)
                if spec.extension_duration_s:
                    extension_durations = (float(spec.extension_duration_s),)

        expected_conditioning = list(dict.fromkeys(refs))
        available_after_opening = max(0, _XAI_R2V_MAX_IMAGES - 1)
        expected_included = expected_conditioning[:available_after_opening]
        expected_dropped = expected_conditioning[available_after_opening:]
        provider_order = [
            *([opening_image] if opening_image is not None else []),
            *expected_conditioning,
        ]
        provider_included = [
            *([opening_image] if opening_image is not None else []),
            *expected_included,
        ]
        dialogue_extra: dict[str, Any] = {
            "clip_id": spec.clip_id,
            "frame_ids": list(spec.frame_ids),
            "video_schema": spec.schema or "legacy",
            "primary_clip_duration_sec": spec.duration_s,
            "provider_primary_duration_sec": provider_primary_s,
            "primary_overflow_duration_sec": overflow_durations[0] if overflow_durations else None,
            "extension_duration_sec": spec.extension_duration_s or None,
            "provider_preset": VIDEO_V2_PROVIDER_PRESET if spec.is_v2 else None,
            "storyatom_motion": package.get("motion") if spec.is_v2 else None,
            "storyatom_acting": package.get("acting") if spec.is_v2 else None,
            "reference_packing": _reference_audit(item),
            "provider_reference_order": [str(path) for path in provider_order],
            "provider_expected_included": [str(path) for path in provider_included],
            "provider_expected_dropped_optional": [str(path) for path in expected_dropped],
            "submitted_motion_prompt": prompt,
            **_provider_observability(
                package,
                output,
                prompt=prompt,
                reference_images=provider_order,
            ),
        }
        status = COMPLETE
        transport_segments = 0
        overflow_failed = False
        if transport_prompts:
            from pipeline.ensemble.clip_dialogue import apply_provider_continuations

            transport = await asyncio.to_thread(
                apply_provider_continuations,
                spec.primary_frame_id,
                dest,
                transport_prompts,
                overflow_durations,
                project_dir=root,
                logical_base_s=float(provider_primary_s),
            )
            if transport.status == "failed":
                # The primary clip is already written and its cost row
                # recorded. Raising here used to drop the delivered clip,
                # release the lease and re-render it on the next healer pass
                # (2026-09-04 audit, D-17; Reliability Contract rule 1). The
                # overflow window is an annotation, like the Whisper verdict.
                overflow_failed = True
                dialogue_extra["provider_overflow_status"] = "failed"
                dialogue_extra["provider_overflow_detail"] = transport.detail or "see audit"
                LOGGER.warning(
                    "provider_duration_window_failed clip=%s detail=%s",
                    spec.clip_id,
                    transport.detail or "see audit",
                )
            transport_segments = transport.segments if transport.status != "failed" else 0
            dialogue_extra["provider_overflow_segments"] = transport_segments
        if spec.owned_dialogue or spec.primary_dialogue or spec.extension_duration_s:
            from pipeline.ensemble.clip_dialogue import complete_clip_dialogue

            dialogue_text = (
                spec.owned_dialogue
                if (extension_prompts or not spec.is_v2)
                else (spec.primary_dialogue or spec.owned_dialogue)
            )
            outcome = await asyncio.to_thread(
                complete_clip_dialogue,
                spec.primary_frame_id,
                dest,
                dialogue_text,
                project_dir=root,
                motion_prompt=prompt,
                extension_prompts=extension_prompts,
                extension_durations=extension_durations,
                clip_seconds=float(provider_primary_s + sum(overflow_durations)),
                logical_base_s=float(provider_primary_s + sum(overflow_durations)),
                logical_total_s=float(spec.duration_s + spec.extension_duration_s),
            )
            if outcome.extended:
                path_write_bytes_atomic(dest, outcome.video_path.read_bytes())
            dialogue_extra.update(
                {
                    "dialogue_status": outcome.status,
                    "dialogue_detail": outcome.detail or None,
                    "dialogue_segments": outcome.segments + transport_segments,
                }
            )
            # The verifier is advisory (docs/01-architecture/Reliability Contract.md
            # rule 2).  A verifier outage is not evidence that the generated
            # media is bad, and neither is an incomplete transcript after the
            # bounded inline extension budget: the paid clip is durable, so it
            # is delivered with an explicit warning and a per-clip re-roll.
            # Live 0901: seven video jobs died here after every clip already
            # existed, then the breaker quarantined the retries.
            if outcome.status == "unverified":
                status = "complete_with_dialogue_verification_warning"
                dialogue_extra["dialogue_verification_pending"] = True
            elif outcome.status in {"incomplete", "failed"}:
                status = "complete_with_dialogue_verification_warning"
                dialogue_extra["dialogue_status"] = {
                    "incomplete": "dialogue_incomplete",
                    "failed": "dialogue_check_failed",
                }[outcome.status]
                dialogue_extra["dialogue_verified"] = False
                dialogue_extra["dialogue_warning"] = (
                    outcome.detail or "see transcript audit"
                )
        elif transport_segments:
            dialogue_extra["dialogue_segments"] = transport_segments
        if overflow_failed and status == "complete":
            status = "complete_with_provider_overflow_warning"
        _stamp_clip_aliases(
            state,
            item,
            spec,
            status=status,
            artifact=rel,
            extra=dialogue_extra,
        )
        return rel

    raise RuntimeError(f"unsupported package kind {kind!r}")


async def execute_packages(
    project_dir: Path | str,
    *,
    generate: GenerateFn,
    kinds: list[str] | None = None,
    only: Sequence[str] | None = None,
    scope: str | None = None,
    force: bool = False,
    force_only: Sequence[str] | None = None,
    gate_required: bool = False,
    expected_authoring_revision: str | None = None,
    current_authoring_revision: str | None = None,
    include_graph_references: bool = True,
    progress_items: Sequence[PlannedItem] | None = None,
) -> ExecutionReport:
    root = Path(project_dir)
    expected = str(expected_authoring_revision or "").strip()
    current = str(current_authoring_revision or "").strip() or expected
    if expected or current:
        registry = PackageRegistry.load(
            root,
            scope=scope,
            current_authoring_revision=current or None,
            expected_authoring_revision=expected or None,
            require_current=True,
            allow_legacy=False,
        )
        expected = expected or registry.authoring_revision
    else:
        registry = PackageRegistry.load(root, scope=scope)
        if registry.execution_lane == LANE_VIDEO_V2_PACKAGE and not registry.authoring_revision:
            raise PackageLegacyRevisionError(
                "Video v2 package execution requires an authoring_revision; "
                "re-run Story Atom packaging"
            )
        if registry.file_authoring_revision or registry.execution_lane == LANE_VIDEO_V2_PACKAGE:
            raise PackageCurrentRevisionError(
                "revisioned package execution requires expected_authoring_revision"
            )
    state = load_production_state(root)
    style, prefix = ensure_production_style(root, state)
    report = ExecutionReport(
        authoring_revision=registry.authoring_revision,
        execution_lane=registry.execution_lane,
        planned=plan_packages(
            root,
            registry,
            kinds=kinds,
            only=only,
            state=state,
            gate_required=gate_required,
            force=force,
        )
    )
    forced_identities = {
        str(identity).strip() for identity in (force_only or ()) if str(identity).strip()
    }
    packages_by_id = _packages_by_id_from_registry(registry)
    if progress_items is not None:
        # Only the denominator observes blocked siblings. The paid `only`
        # selection and execution plan remain a hard spending ceiling.
        clips = [candidate for candidate in progress_items if candidate.kind == "clip"]
        if any(candidate.identity not in registry.records for candidate in clips):
            raise ValueError("Progress scope contains an item outside the current package registry")
        report.progress_clip_ids = list(dict.fromkeys(candidate.identity for candidate in clips))
        report.progress_completed_clip_ids = [candidate.identity for candidate in clips
            if candidate.readiness == COMPLETE and not force]

    def _forced(item: PlannedItem) -> bool:
        # No force_only preserves the historical whole-scope force contract.
        # A populated force_only lets targeted retries redraw only the units
        # the operator/recovery ledger named, while auto-added DAG parents are
        # reused when already current.
        return bool(
            force and (not forced_identities or item.identity in forced_identities)
        )

    async def _execute_one_or_grid(item: PlannedItem) -> tuple[list[PlannedItem], list[str]]:
        group_ids = _grid_group_records(registry, item)
        if not group_ids:
            executing = [item]
        else:
            key = _grid_group_key(item.package)
            group_plan = plan_packages(
                root,
                registry,
                kinds=kinds,
                only=group_ids,
                state=state,
                gate_required=False,
                force=force,
            )
            executing = [
                candidate
                for candidate in group_plan
                if _grid_group_key(candidate.package) == key
            ]
            if len(executing) != len(group_ids):
                raise RuntimeError(
                    f"reference grid group {key!r} is incomplete: "
                    f"expected {len(group_ids)}, resolved {len(executing)}"
                )

        artifact_state = state.setdefault("artifacts", {})
        prior_artifacts = {
            candidate.identity: deepcopy(artifact_state.get(candidate.identity))
            for candidate in executing
        }
        lease = await _reserve_package_item(
            root,
            executing,
            packages_by_id,
        )
        if not lease.should_execute:
            artifacts = _stamp_reconciled_package_items(
                root,
                executing,
                state=state,
                packages_by_id=packages_by_id,
            )
            save_production_state(root, state)
            try:
                await lease.settle(
                    artifact_content_hash=(
                        lease.reconciled_artifact_hash
                        or _artifact_content_hash(
                            root,
                            _billing_artifact_rel(executing),
                        )
                    ),
                )
            except MediaItemBillingError:
                LOGGER.warning(
                    "media_item_settlement_deferred identities=%s",
                    [row.identity for row in executing],
                    exc_info=True,
                )
            return executing, artifacts

        try:
            with lease.usage_context():
                if group_ids:
                    rendered = await _execute_reference_grid_group(
                        root,
                        executing,
                        generate=generate,
                        state=state,
                        style=style,
                        style_prefix=prefix,
                    )
                    artifacts = list(dict.fromkeys(rendered.values()))
                else:
                    artifact = await execute_planned_item(
                        root,
                        item,
                        generate=generate,
                        state=state,
                        style=style,
                        style_prefix=prefix,
                        packages_by_id=packages_by_id,
                    )
                    artifacts = [artifact]
        except BaseException as exc:
            # Provider execution may stamp an in-memory artifact before a
            # post-call authoring fence is rechecked. Restore the pre-call
            # durable state so a revision drift can never masquerade as a
            # completed or reserved artifact on the next healer pass.
            for candidate in executing:
                previous = prior_artifacts[candidate.identity]
                if bool(getattr(exc, "fatal_execution_fence", False)) or previous is None:
                    artifact_state.pop(candidate.identity, None)
                else:
                    artifact_state[candidate.identity] = previous
            if bool(getattr(exc, "fatal_execution_fence", False)):
                executing_ids = {candidate.identity for candidate in executing}
                for artifact_id, record in list(artifact_state.items()):
                    if not isinstance(record, dict):
                        continue
                    if {
                        str(record.get("package_id") or ""),
                        str(record.get("source_package_id") or ""),
                    } & executing_ids:
                        artifact_state.pop(artifact_id, None)
            save_production_state(root, state)
            if _keep_reservation_on_failure(exc):
                LOGGER.info(
                    "media_item_reservation_kept_on_cancel item=%s identities=%s",
                    lease.item_id,
                    [row.identity for row in executing],
                )
                raise
            try:
                await lease.release(
                    f"{type(exc).__name__}: {exc}",
                    metadata={"package_ids": [row.identity for row in executing]},
                )
            except Exception:
                LOGGER.exception(
                    "media_item_reservation_release_failed item=%s",
                    lease.item_id,
                )
            raise

        # The final artifact path and package fingerprints now exist together.
        # Persist that proof before settlement; a crash after this point is
        # reconciled from the same item/input key without another provider call.
        save_production_state(root, state)
        try:
            await lease.settle(
                artifact_content_hash=_artifact_content_hash(
                    root,
                    _billing_artifact_rel(executing),
                ),
            )
        except MediaItemBillingError:
            LOGGER.warning(
                "media_item_settlement_deferred identities=%s",
                [row.identity for row in executing],
                exc_info=True,
            )
        return executing, artifacts

    for item in report.planned:
        if item.identity in report.completed:
            continue
        # A PlannedItem contains the exact parent binding hash observed when it
        # was created. Earlier items in this same batch may have just replaced
        # that parent. Replan before every execution so a child is stamped from
        # the parent that actually exists now, never from the pre-batch binding
        # snapshot. This preserves topological execution without regenerating
        # a child once with the old parent and again with the new one.
        refreshed = {
            candidate.identity: candidate
            for candidate in plan_packages(
                root,
                registry,
                kinds=kinds,
                only=only,
                state=state,
                gate_required=gate_required,
                force=force,
            )
        }
        item = refreshed.get(item.identity, item)
        if item.readiness == COMPLETE and not _forced(item):
            report.skipped.append(item.identity)
            report.completed.append(item.identity)
            continue
        can_execute = item.readiness == READY_FOR_GENERATION or (
            not gate_required and item.readiness == STALE
        ) or (
            _forced(item) and not gate_required and item.readiness == COMPLETE
        )
        if not can_execute:
            report.blocked.append(item.why())
            report.blocked_ids.append(item.identity)
            continue
        if registry.authoring_revision:
            try:
                PackageRegistry.load(
                    root,
                    scope=scope,
                    current_authoring_revision=current or None,
                    expected_authoring_revision=expected,
                    require_current=True,
                    allow_legacy=False,
                )
            except PackageReadError as exc:
                report.blocked.append(
                    f"{item.identity}: {exc.code} ({exc})"
                )
                report.blocked_ids.extend(
                    remaining.identity
                    for remaining in report.planned
                    if remaining.identity not in report.completed
                    and remaining.identity not in report.blocked_ids
                )
                break
        if item.kind == "clip":
            _emit_clip_activity(report, item)
        executing = [item]
        try:
            executing, artifacts = await _execute_one_or_grid(item)
            report.rendered.extend(artifacts)
            report.completed.extend(
                candidate.identity
                for candidate in executing
                if candidate.identity not in report.completed
            )
            save_production_state(root, state)
        except Exception as exc:
            if bool(getattr(exc, "fatal_execution_fence", False)):
                raise
            LOGGER.exception("package_execution_failed id=%s", item.identity)
            for failed_item in executing:
                error = f"{type(exc).__name__}: {exc}"
                _stamp(
                    state,
                    failed_item,
                    status="failed",
                    extra={"error": error},
                )
                if failed_item.identity not in report.failed:
                    report.failed.append(failed_item.identity)
                report.item_errors[failed_item.identity] = error
            save_production_state(root, state)

    # Items that were current at the start of the batch are skipped, not
    # irrevocably executed. A stale upstream package may change their binding
    # fingerprints during this same operation (notably supplied-base
    # replacement -> age -> state). Keep skipped items eligible for the
    # follow-up replan; unchanged COMPLETE items will naturally remain absent
    # from ``follow`` while newly STALE descendants execute in dependency order.
    executed = (set(report.completed) - set(report.skipped)) | set(report.failed)
    while True:
        follow = [
            item
            for item in plan_packages(
                root,
                registry,
                kinds=kinds,
                only=only,
                state=state,
                gate_required=gate_required,
                force=force,
            )
            if item.identity not in executed
            and (
                item.readiness == READY_FOR_GENERATION
                or (not gate_required and item.readiness == STALE)
                or (_forced(item) and not gate_required and item.readiness == COMPLETE)
            )
        ]
        if not follow:
            break
        item = follow[0]
        executed.add(item.identity)
        if item.identity in report.blocked_ids:
            index = report.blocked_ids.index(item.identity)
            report.blocked_ids.pop(index)
            if index < len(report.blocked):
                report.blocked.pop(index)
        executing = [item]
        try:
            executing, artifacts = await _execute_one_or_grid(item)
            report.rendered.extend(artifacts)
            report.completed.extend(
                candidate.identity
                for candidate in executing
                if candidate.identity not in report.completed
            )
            executed.update(candidate.identity for candidate in executing)
            save_production_state(root, state)
        except Exception as exc:
            if bool(getattr(exc, "fatal_execution_fence", False)):
                raise
            LOGGER.exception("package_execution_failed id=%s", item.identity)
            for failed_item in executing:
                error = f"{type(exc).__name__}: {exc}"
                _stamp(
                    state,
                    failed_item,
                    status="failed",
                    extra={"error": error},
                )
                if failed_item.identity not in report.failed:
                    report.failed.append(failed_item.identity)
                report.item_errors[failed_item.identity] = error
            save_production_state(root, state)

    save_production_state(root, state)

    requested = set(kinds or [])
    reference_operation = kinds is None or bool(requested & _REFERENCE_KINDS)
    # The generic graph bridge is compatibility-only. Revisioned cast packages
    # are closed, package-native semantics; current non-cast graph references
    # run through reference_workflow's exact-field adapter instead of hitching
    # a raw graph pass onto cast execution.
    if (
        reference_operation
        and include_graph_references
        and not registry.manifest.authoring_revision
    ):
        if gate_required:
            report.blocked.append(
                "graph_reference_operations: awaiting_user_gate "
                "(force cannot bypass spend authorization)"
            )
            report.blocked_ids.append("graph_reference_operations")
            return report
        try:
            graph_report = await execute_graph_reference_operations(
                root,
                generate=generate,
                only=only,
                force=force,
            )
            report.rendered.extend(graph_report.rendered)
            report.skipped.extend(graph_report.skipped)
            report.notes.extend(graph_report.notes)
            for failure in graph_report.failed:
                item_id = str(failure.get("id") or "").strip()
                error = str(failure.get("error") or "").strip()
                if item_id:
                    report.failed.append(item_id)
                if error:
                    report.blocked.append(f"{item_id or 'graph_reference'}: {error}")
            if graph_report.planned:
                report.notes.append(
                    "graph_native_references=" + ",".join(graph_report.planned)
                )
        except Exception as exc:
            LOGGER.exception("graph_reference_execution_failed")
            report.failed.append("graph_reference_operations")
            report.blocked.append(
                f"graph_reference_operations: {type(exc).__name__}: {exc}"
            )
    leftover_transient = [
        package_id
        for package_id, error in report.item_errors.items()
        if _provider_failure_cause(error) == "provider_transient"
    ]
    if leftover_transient:
        print(
            "provider_transient: leftover packages " + ",".join(leftover_transient),
            flush=True,
        )
    return report
