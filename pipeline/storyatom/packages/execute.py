"""Package-native generation adapters.

These adapters map a planned package item + resolved artifacts onto the
existing provider handlers. They do not reconstruct Story Atom semantics.

Package-driven and graph-driven production intentionally meet here. Story Atom
packages creative generation units whose planning belongs upstream. Established
Morpheus reference operations for extras/crowds, props and places read their
already-authored fields directly from the canonical Story Atom graph through
``graph_operations``; they do not require new package families or a v5 shadow.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from media.paths import (
    cast_age_identity_path,
    cast_composite_path,
    cast_state_variant_rel,
    frame_image_path,
)
from pipeline.ensemble.edit_presets import age_change_prompt, age_of_life_label, outfit_change_prompt
from pipeline.handlers.models import CastImageInput, FrameInput, VideoClipInput
from pipeline.storyatom.graph_operations import execute_graph_reference_operations
from pipeline.storyatom.packages.clip_runtime import (
    clip_owned_prompt,
    clip_runtime_spec,
    overlay_clip_plan_row,
)
from pipeline.storyatom.packages.instruction import enveloped_instruction
from pipeline.storyatom.packages.planner import (
    COMPLETE,
    READY_FOR_GENERATION,
    PlannedItem,
    plan_packages,
)
from pipeline.storyatom.packages.registry import PackageRegistry
from pipeline.storyatom.production_state import (
    ensure_production_style,
    load_production_state,
    save_production_state,
    stamp_package_execution,
)

LOGGER = logging.getLogger(__name__)

GenerateFn = Callable[[str, Any], Awaitable[Any]]
_CAST_KINDS = frozenset({"cast_base", "cast_variant"})


@dataclass
class ExecutionReport:
    rendered: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    completed: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    blocked_ids: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    planned: list[PlannedItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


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
        input_package_hash=item.package_hash,
        reference_binding_hash=item.bindings.digest,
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


def _copy_verified_output(root: Path, source: Any, rel: str, *, kind: str) -> str:
    """Copy one provider output to its canonical target and prove bytes exist.

    A package is never stamped complete merely because a provider call returned.
    The destination must exist and be non-empty before production_state can claim
    the artifact is complete.
    """

    source_path = Path(source or "")
    if not source_path.is_file() or source_path.stat().st_size <= 0:
        raise RuntimeError(f"{kind} provider returned no usable artifact")
    dest = root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if source_path != dest:
        dest.write_bytes(source_path.read_bytes())
    if not dest.is_file() or dest.stat().st_size <= 0:
        raise RuntimeError(f"{kind} artifact was not materialized at {rel}")
    return rel


def _primary_clip_duration(package: dict[str, Any]) -> int:
    """Return Story Atom's exact primary duration or fail closed."""

    return clip_runtime_spec(package).duration_s


def _enrich_clip_package(root: Path, package: dict[str, Any]) -> dict[str, Any]:
    """Attach the authored clip-plan row when the compiled handoff dropped it."""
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
    except Exception:  # noqa: BLE001 - consume must still run from the package alone
        return package


def _clip_reference_images(root: Path, item: PlannedItem) -> list[Path]:
    """Every resolved plate except owned frame stills (those are explicit)."""
    seen: set[Path] = set()
    ordered: list[Path] = []
    for role in ("cast", "place", "prop"):
        for path in _resolved_paths(root, item, role):
            if path in seen:
                continue
            seen.add(path)
            ordered.append(path)
    frame_paths = set(_resolved_paths(root, item, "frame"))
    for path in _resolved_paths(root, item):
        if path in seen or path in frame_paths:
            continue
        seen.add(path)
        ordered.append(path)
    return ordered


def _stamp_clip_aliases(
    state: dict[str, Any],
    item: PlannedItem,
    spec,
    *,
    status: str,
    artifact: str,
    extra: dict[str, Any] | None = None,
) -> None:
    """Stamp the package id and every consumed frame so Studio can find the take."""

    payload = extra or {}
    _stamp(state, item, status=status, artifact=artifact, video=True, extra=payload)
    for frame_id in spec.frame_ids:
        for alias in (f"video_{frame_id}", frame_id, f"clip_{frame_id}"):
            stamp_package_execution(
                state,
                alias,
                package_id=item.identity,
                package_kind=item.kind,
                input_package_hash=item.package_hash,
                reference_binding_hash=item.bindings.digest,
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
) -> str:
    """Run one ready package item. Returns the artifact relative path."""
    root = Path(project_dir)
    package = item.package
    kind = item.kind
    if kind in _CAST_KINDS:
        if kind == "cast_base" and str(package.get("source_mode") or "") == "supplied":
            asset = str((package.get("reference_assets") or [""])[0] or "")
            supplied = root / asset if asset and not Path(asset).is_absolute() else Path(asset)
            if not asset or not supplied.is_file() or supplied.stat().st_size <= 0:
                raise RuntimeError("supplied cast root has no materialized reference asset")
            _stamp(state, item, status=COMPLETE, artifact=asset, extra={"source_mode": "supplied"})
            return asset

        # Historical Morpheus execution contract is deliberately preserved:
        # media_style -> fixed execution preset -> exact Story Atom delta.
        # The preset tells an image editor *how* to perform the operation; the
        # Story Atom package remains the sole authority for *what* changes.
        preset = ""
        if kind == "cast_variant" and package.get("variant_kind") == "age":
            preset = age_change_prompt(
                age_of_life=age_of_life_label(str(package.get("target_age_id") or ""))
            )
        elif kind == "cast_variant":
            preset = outfit_change_prompt()
        prompt = enveloped_instruction(package, style=style_prefix or style, preset=preset)
        output_rel = _cast_output_rel(package)
        parents = _resolved_paths(root, item, "parent")
        payload = CastImageInput(
            cast_id=str(package.get("cast_id") or item.identity),
            prompt=prompt,
            media_style=style,
            media_style_prefix=style_prefix,
            output_dir=root,
            base_image=parents[0] if parents else None,
            output_path=root / output_rel,
        )
        output = await generate("cast_image", payload)
        _copy_verified_output(root, getattr(output, "image_path", None), output_rel, kind=kind)
        _stamp(state, item, status=COMPLETE, artifact=output_rel)
        return output_rel

    if kind == "frame":
        prompt = enveloped_instruction(package, style=style_prefix or style)
        refs = _resolved_paths(root, item)
        frame_id = str(package.get("frame_id") or item.identity)
        payload = FrameInput(
            frame_id=frame_id,
            prompt=prompt,
            reference_images=refs,
            output_dir=root,
            reference_mode="frame",
        )
        output = await generate("frame", payload)
        rel = frame_image_path(frame_id)
        _copy_verified_output(root, getattr(output, "image_path", None), rel, kind=kind)
        _stamp(state, item, status=COMPLETE, artifact=rel)
        return rel

    if kind == "comic_page":
        prompt = enveloped_instruction(package, style=style_prefix or style)
        refs = _resolved_paths(root, item)
        page_id = str(package.get("page_id") or item.identity)
        payload = FrameInput(
            frame_id=page_id,
            prompt=prompt,
            reference_images=refs,
            output_dir=root,
            reference_mode="page_panels",
        )
        output = await generate("frame", payload)
        rel = f"pages/{page_id}.png"
        _copy_verified_output(root, getattr(output, "image_path", None), rel, kind=kind)
        _stamp(state, item, status=COMPLETE, artifact=rel)
        return rel

    if kind == "clip":
        package = _enrich_clip_package(root, package)
        frames = _resolved_paths(root, item, "frame")
        if not frames:
            raise RuntimeError(f"{item.identity} has no resolved frame artifacts")
        spec = clip_runtime_spec(package)
        # Clip-local prompt, then the same package envelope cast/frame/page use.
        sanitized = dict(package)
        sanitized["prompt"] = clip_owned_prompt(package)
        prompt = enveloped_instruction(sanitized, style=style_prefix or style)
        refs = _clip_reference_images(root, item)
        payload = VideoClipInput(
            frame_id=spec.primary_frame_id,
            dialogue_text=spec.owned_dialogue,
            motion_prompt=prompt,
            frame_image_path=frames[0],
            reference_images=refs,
            owned_frame_images=frames[1:],
            suggested_duration=spec.duration_s,
            output_dir=root,
        )
        output = await generate("video_clip", payload)
        rel = f"video/clips/{spec.clip_id}.mp4"
        dest = root / rel
        _copy_verified_output(root, getattr(output, "video_path", None), rel, kind=kind)
        dialogue_extra: dict[str, Any] = {
            "clip_id": spec.clip_id,
            "frame_ids": list(spec.frame_ids),
            "primary_clip_duration_sec": spec.duration_s,
            "extension_required": spec.extension_required,
            "extension_duration_sec": spec.extension_duration_s or None,
        }
        status = COMPLETE
        if spec.owned_dialogue or spec.extension_required:
            from pipeline.ensemble.clip_dialogue import complete_clip_dialogue

            outcome = await asyncio.to_thread(
                complete_clip_dialogue,
                spec.primary_frame_id,
                dest,
                spec.owned_dialogue,
                project_dir=root,
                motion_prompt=prompt,
                extension_prompts=(spec.extension_prompt,) if spec.extension_prompt else (),
                extension_durations=(
                    (float(spec.extension_duration_s),)
                    if spec.extension_duration_s
                    else ()
                ),
                clip_seconds=float(spec.duration_s),
            )
            if outcome.extended:
                dest.write_bytes(outcome.video_path.read_bytes())
            dialogue_extra.update(
                {
                    "dialogue_status": outcome.status,
                    "dialogue_detail": outcome.detail or None,
                    "dialogue_segments": outcome.segments,
                }
            )
            if outcome.status in {"incomplete", "failed"}:
                status = {
                    "incomplete": "dialogue_incomplete",
                    "failed": "dialogue_check_failed",
                }[outcome.status]
                _stamp_clip_aliases(
                    state, item, spec, status=status, artifact=rel, extra=dialogue_extra
                )
                raise RuntimeError(
                    f"{status}: {outcome.detail or 'see transcript audit'}"
                )
        _stamp_clip_aliases(
            state, item, spec, status=status, artifact=rel, extra=dialogue_extra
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
    gate_required: bool = False,
) -> ExecutionReport:
    root = Path(project_dir)
    registry = PackageRegistry.load(root, scope=scope)
    state = load_production_state(root)
    style, prefix = ensure_production_style(root, state)
    report = ExecutionReport(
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
    for item in report.planned:
        if item.readiness == COMPLETE and not force:
            report.skipped.append(item.identity)
            report.completed.append(item.identity)
            continue
        if item.readiness != READY_FOR_GENERATION and not (
            force and item.provider_ready and item.bindings.complete
        ):
            report.blocked.append(item.why())
            report.blocked_ids.append(item.identity)
            continue
        try:
            artifact = await execute_planned_item(
                root,
                item,
                generate=generate,
                state=state,
                style=style,
                style_prefix=prefix,
            )
            report.rendered.append(artifact)
            report.completed.append(item.identity)
        except Exception as exc:  # noqa: BLE001 - one item must not kill the family
            LOGGER.exception("package_execution_failed id=%s", item.identity)
            _stamp(state, item, status="failed", extra={"error": f"{type(exc).__name__}: {exc}"})
            report.failed.append(item.identity)

    # Persist package results before graph-driven reference operations open the
    # same production_state file. Never write the stale pre-bridge dict back on
    # top of those subsequent stamps.
    save_production_state(root, state)

    requested = set(kinds or [])
    reference_operation = kinds is None or bool(requested & _CAST_KINDS)
    if reference_operation:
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
        except Exception as exc:  # noqa: BLE001 - expose graph lane failure in report
            LOGGER.exception("graph_reference_execution_failed")
            report.failed.append("graph_reference_operations")
            report.blocked.append(
                f"graph_reference_operations: {type(exc).__name__}: {exc}"
            )

    return report
