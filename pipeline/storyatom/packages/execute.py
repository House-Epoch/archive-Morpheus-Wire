"""Package-native generation adapters.

These adapters map a planned package item + resolved artifacts onto the
existing provider handlers. They do not reconstruct Story Atom semantics.
"""

from __future__ import annotations

import logging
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


@dataclass
class ExecutionReport:
    rendered: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    planned: list[PlannedItem] = field(default_factory=list)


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
    if kind in {"cast_base", "cast_variant"}:
        if kind == "cast_base" and str(package.get("source_mode") or "") == "supplied":
            asset = str((package.get("reference_assets") or [""])[0] or "")
            _stamp(state, item, status=COMPLETE, artifact=asset, extra={"source_mode": "supplied"})
            return asset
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
        image = Path(getattr(output, "image_path", "") or "")
        if image and image != root / output_rel and image.is_file():
            dest = root / output_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(image.read_bytes())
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
        image = Path(getattr(output, "image_path", "") or "")
        rel = frame_image_path(frame_id)
        if image.is_file():
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if image != dest:
                dest.write_bytes(image.read_bytes())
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
        image = Path(getattr(output, "image_path", "") or "")
        rel = f"pages/{page_id}.png"
        if image.is_file():
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if image != dest:
                dest.write_bytes(image.read_bytes())
        _stamp(state, item, status=COMPLETE, artifact=rel)
        return rel

    if kind == "clip":
        frames = _resolved_paths(root, item, "frame")
        if not frames:
            raise RuntimeError(f"{item.identity} has no resolved frame artifacts")
        duration = package.get("duration_s")
        try:
            seconds = int(duration) if duration is not None else 5
        except (TypeError, ValueError):
            seconds = 5
        prompt = str(package.get("prompt") or package.get("authored_prompt") or "")
        payload = VideoClipInput(
            frame_id=str(package.get("clip_id") or item.identity),
            dialogue_text="",
            motion_prompt=prompt,
            frame_image_path=frames[0],
            reference_images=frames[1:],
            suggested_duration=seconds,
            output_dir=root,
        )
        output = await generate("video_clip", payload)
        video = Path(getattr(output, "video_path", "") or "")
        rel = f"video/clips/{package.get('clip_id') or item.identity}.mp4"
        if video.is_file():
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if video != dest:
                dest.write_bytes(video.read_bytes())
        _stamp(state, item, status=COMPLETE, artifact=rel, video=True)
        return rel

    raise RuntimeError(f"unsupported package kind {kind!r}")


async def execute_packages(
    project_dir: Path | str,
    *,
    generate: GenerateFn,
    kinds: list[str] | None = None,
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
            state=state,
            gate_required=gate_required,
            force=force,
        )
    )
    for item in report.planned:
        if item.readiness == COMPLETE and not force:
            report.skipped.append(item.identity)
            continue
        if item.readiness != READY_FOR_GENERATION and not (
            force and item.provider_ready and item.bindings.complete
        ):
            report.blocked.append(item.why())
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
        except Exception as exc:  # noqa: BLE001 - one item must not kill the family
            LOGGER.exception("package_execution_failed id=%s", item.identity)
            _stamp(state, item, status="failed", extra={"error": f"{type(exc).__name__}: {exc}"})
            report.failed.append(item.identity)
    save_production_state(root, state)
    return report
