"""Phase 4 asset validation, regeneration, and audit helpers."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from media.paths import (
    cast_composite_path,
    cast_composites_dir,
    location_primary_dir,
    location_primary_path,
    prop_generated_dir,
    prop_image_path,
)

AR_TO_SIZE_MAP: dict[str, str] = {
    "16:9": "landscape_16_9",
    "9:16": "portrait_9_16",
    "4:3": "landscape_4_3",
    "1:1": "square_hd",
}

MIN_VALID_SIZE = 10240
MAX_REGEN_ATTEMPTS = 2
LOCKED_ENTITY_IMAGE_STATUSES = {"user_uploaded", "agent_locked"}


@dataclass(frozen=True)
class Phase4AssetValidationContext:
    skills_dir: Path
    pipeline_run_id: str
    phase: str
    graph_store_factory: Callable[[str], Any]
    read_onboarding_config: Callable[[Path], dict[str, Any]]
    resolve_regen_image_size: Callable[..., str]
    stream_subprocess: Callable[..., Any]
    assemble_composite_prompt: Callable[[Any, str], dict[str, Any]]
    assemble_location_prompt: Callable[[Any, str], dict[str, Any]]
    assemble_prop_prompt: Callable[[Any, str], dict[str, Any]]
    mark_cast_asset: Callable[..., None]
    mark_location_asset: Callable[..., None]
    mark_prop_asset: Callable[..., None]
    save_graph_projection: Callable[..., None]
    log: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    python_executable: str = sys.executable


def build_phase4_asset_validation_context(
    *,
    skills_dir: Path,
    pipeline_run_id: str,
    phase: str,
    read_onboarding_config: Callable[[Path], dict[str, Any]],
    resolve_regen_image_size: Callable[..., str],
    stream_subprocess: Callable[..., Any],
    log: Callable[[str], None],
    log_ok: Callable[[str], None],
    log_warn: Callable[[str], None],
    graph_store_factory: Callable[[str], Any] | None = None,
    assemble_composite_prompt_fn: Callable[[Any, str], dict[str, Any]] | None = None,
    assemble_location_prompt_fn: Callable[[Any, str], dict[str, Any]] | None = None,
    assemble_prop_prompt_fn: Callable[[Any, str], dict[str, Any]] | None = None,
    mark_cast_asset_fn: Callable[..., None] | None = None,
    mark_location_asset_fn: Callable[..., None] | None = None,
    mark_prop_asset_fn: Callable[..., None] | None = None,
    save_graph_projection_fn: Callable[..., None] | None = None,
    python_executable: str = sys.executable,
) -> Phase4AssetValidationContext:
    if graph_store_factory is None:
        from pipeline.graph.store import GraphStore

        graph_store_factory = GraphStore
    if (
        assemble_composite_prompt_fn is None
        or assemble_location_prompt_fn is None
        or assemble_prop_prompt_fn is None
    ):
        from pipeline.graph.prompt_assembler import (
            assemble_composite_prompt,
            assemble_location_prompt,
            assemble_prop_prompt,
        )

        assemble_composite_prompt_fn = assemble_composite_prompt_fn or assemble_composite_prompt
        assemble_location_prompt_fn = assemble_location_prompt_fn or assemble_location_prompt
        assemble_prop_prompt_fn = assemble_prop_prompt_fn or assemble_prop_prompt
    if (
        mark_cast_asset_fn is None
        or mark_location_asset_fn is None
        or mark_prop_asset_fn is None
        or save_graph_projection_fn is None
    ):
        from pipeline.graph.runtime_state import (
            mark_cast_asset,
            mark_location_asset,
            mark_prop_asset,
            save_graph_projection,
        )

        mark_cast_asset_fn = mark_cast_asset_fn or mark_cast_asset
        mark_location_asset_fn = mark_location_asset_fn or mark_location_asset
        mark_prop_asset_fn = mark_prop_asset_fn or mark_prop_asset
        save_graph_projection_fn = save_graph_projection_fn or save_graph_projection

    return Phase4AssetValidationContext(
        skills_dir=skills_dir,
        pipeline_run_id=pipeline_run_id,
        phase=phase,
        graph_store_factory=graph_store_factory,
        read_onboarding_config=read_onboarding_config,
        resolve_regen_image_size=resolve_regen_image_size,
        stream_subprocess=stream_subprocess,
        assemble_composite_prompt=assemble_composite_prompt_fn,
        assemble_location_prompt=assemble_location_prompt_fn,
        assemble_prop_prompt=assemble_prop_prompt_fn,
        mark_cast_asset=mark_cast_asset_fn,
        mark_location_asset=mark_location_asset_fn,
        mark_prop_asset=mark_prop_asset_fn,
        save_graph_projection=save_graph_projection_fn,
        log=log,
        log_ok=log_ok,
        log_warn=log_warn,
        python_executable=python_executable,
    )


def programmatic_image_checks(base: Path) -> list[str]:
    """Run programmatic checks on generated images."""
    issues: list[str] = []
    for subdir, label in [
        (base / cast_composites_dir(), "cast composite"),
        (base / location_primary_dir(), "location image"),
        (base / prop_generated_dir(), "prop image"),
    ]:
        if not subdir.exists():
            continue
        for image_path in subdir.glob("*.png"):
            if image_path.stat().st_size < MIN_VALID_SIZE:
                issues.append(f"{label} {image_path.name} is {image_path.stat().st_size} bytes - likely corrupt")
    return issues


def phase4_entity_image_status(node: Any, target: str) -> str:
    if target == "cast":
        return str(getattr(node, "composite_status", "") or "").strip().lower()
    return str(getattr(node, "image_status", "") or "").strip().lower()


def phase4_preserve_locked_entity_from_disk(store: Any, graph: Any, target: str, entity_id: str) -> bool:
    """Keep late user/agent reference locks from being clobbered by Phase 4."""
    try:
        current = store.load()
    except Exception:
        return False

    if target == "cast":
        current_node = current.cast.get(entity_id)
        graph_node = graph.cast.get(entity_id)
        status_field = "composite_status"
        path_field = "composite_path"
    elif target == "location":
        current_node = current.locations.get(entity_id)
        graph_node = graph.locations.get(entity_id)
        status_field = "image_status"
        path_field = "primary_image_path"
    elif target == "prop":
        current_node = current.props.get(entity_id)
        graph_node = graph.props.get(entity_id)
        status_field = "image_status"
        path_field = "image_path"
    else:
        return False

    if current_node is None or graph_node is None:
        return False
    status = str(getattr(current_node, status_field, "") or "").strip().lower()
    if status not in LOCKED_ENTITY_IMAGE_STATUSES:
        return False
    setattr(graph_node, status_field, getattr(current_node, status_field, ""))
    setattr(graph_node, path_field, getattr(current_node, path_field, ""))
    for field in ("storage_object_path", "storage_bucket"):
        value = str(getattr(current_node, field, "") or "").strip()
        if value:
            setattr(graph_node, field, value)
    return True


def programmatic_asset_validation_and_regen(base: Path, context: Phase4AssetValidationContext) -> None:
    """Validate entity assets, regenerate missing/corrupt outputs, and reproject graph state."""
    stats = {"reviewed": 0, "missing_regen": 0, "corrupt_regen": 0, "regen_ok": 0, "regen_fail": 0}

    onboarding = context.read_onboarding_config(base)
    project_ar = str(onboarding.get("aspectRatio", "")).strip()
    run_id = context.pipeline_run_id
    phase = context.phase
    store = context.graph_store_factory(str(base))
    graph = store.load()
    graph_dirty = False

    prompt_builders = {
        "cast": (graph.cast, context.assemble_composite_prompt),
        "location": (graph.locations, context.assemble_location_prompt),
        "prop": (graph.props, context.assemble_prop_prompt),
    }

    for target, (registry, prompt_builder) in prompt_builders.items():
        for entity_id in sorted(registry.keys()):
            node = registry.get(entity_id)
            prompt_data = prompt_builder(graph, entity_id)
            output_path = base / prompt_data["out_path"]
            prompt_file = base / {
                "cast": f"cast/prompts/{entity_id}_composite.json",
                "location": f"locations/prompts/{entity_id}_location.json",
                "prop": f"props/prompts/{entity_id}_prop.json",
            }[target]
            stats["reviewed"] += 1
            status = phase4_entity_image_status(node, target)
            if status in LOCKED_ENTITY_IMAGE_STATUSES:
                if output_path.exists() and output_path.stat().st_size >= MIN_VALID_SIZE:
                    context.log_ok(f"Locked {target} image preserved: {output_path.name} ({status})")
                else:
                    context.log_warn(
                        f"Locked {target} image missing/corrupt and will not be regenerated: "
                        f"{output_path.name} ({status})"
                    )
                continue

            needs_regen = False
            if not output_path.exists():
                context.log_warn(f"Missing {target} image: {output_path.name}")
                stats["missing_regen"] += 1
                needs_regen = True
            elif output_path.stat().st_size < MIN_VALID_SIZE:
                context.log_warn(f"Corrupt {target} image ({output_path.stat().st_size}B): {output_path.name}")
                stats["corrupt_regen"] += 1
                needs_regen = True

            if needs_regen:
                gen_prompt = prompt_data.get("prompt", prompt_data.get("text", ""))
                if not gen_prompt:
                    context.log_warn(f"  No prompt available for {entity_id} - skipping regen")
                    stats["regen_fail"] += 1
                    continue

                try:
                    size = context.resolve_regen_image_size(prompt_data, prompt_file=prompt_file)
                except ValueError as exc:
                    context.log_warn(f"  {exc} - skipping regen")
                    stats["regen_fail"] += 1
                    continue

                if target in ("location", "prop") and project_ar:
                    expected_size = AR_TO_SIZE_MAP.get(project_ar, "landscape_16_9")
                    if size != expected_size:
                        context.log_warn(
                            f"  {prompt_file.name}: aspect ratio mismatch - "
                            f"prompt size={size!r} but project aspectRatio={project_ar!r} "
                            f"expects {expected_size!r}. Proceeding with prompt value."
                        )

                regen_ok = False
                for attempt in range(1, MAX_REGEN_ATTEMPTS + 1):
                    context.log(f"  Regenerating {output_path.name} (attempt {attempt}/{MAX_REGEN_ATTEMPTS})...")
                    regen_result = context.stream_subprocess(
                        [
                            context.python_executable,
                            str(context.skills_dir / "sw_fresh_generation"),
                            "--prompt",
                            gen_prompt,
                            "--size",
                            size,
                            "--out",
                            str(output_path),
                            "--run-id",
                            run_id,
                            "--phase",
                            phase,
                        ],
                        cwd=base,
                        timeout=120,
                        label=f"regen_{entity_id}",
                    )
                    if regen_result.returncode == 0 and output_path.exists() and output_path.stat().st_size >= MIN_VALID_SIZE:
                        context.log_ok(f"  Regenerated {output_path.name} successfully")
                        regen_ok = True
                        break
                    gen_prompt = gen_prompt.replace("sexy", "").replace("violent", "").replace("bloody", "").strip()

                if regen_ok:
                    stats["regen_ok"] += 1
                else:
                    stats["regen_fail"] += 1
                    context.log_warn(f"  Failed to regenerate {output_path.name} after {MAX_REGEN_ATTEMPTS} attempts - skipping")
                    continue

            if output_path.exists() and output_path.stat().st_size >= MIN_VALID_SIZE:
                if phase4_preserve_locked_entity_from_disk(store, graph, target, entity_id):
                    graph_dirty = True
                    continue
                rel_path = str(output_path.relative_to(base))
                if target == "cast":
                    context.mark_cast_asset(graph, entity_id, rel_path, run_id=run_id, actor="asset_validation", phase=phase)
                elif target == "location":
                    context.mark_location_asset(graph, entity_id, rel_path, run_id=run_id, actor="asset_validation", phase=phase)
                elif target == "prop":
                    context.mark_prop_asset(graph, entity_id, rel_path, run_id=run_id, actor="asset_validation", phase=phase)
                graph_dirty = True

    if graph_dirty:
        context.save_graph_projection(graph, base, store=store)
        context.log_ok("Graph and manifest refreshed from validated asset outputs")

    context.log(
        f"Asset validation complete: {stats['reviewed']} reviewed, "
        f"{stats['missing_regen']} missing, {stats['corrupt_regen']} corrupt, "
        f"{stats['regen_ok']} regenerated OK, {stats['regen_fail']} failed"
    )


def audit_phase4_assets(project_dir: Path, *, graph_store_factory: Callable[[str], Any]) -> dict[str, Any]:
    """Check that all expected Phase 4 assets exist before composing frames."""
    store = graph_store_factory(str(project_dir))
    graph = store.load()
    base = project_dir

    missing_cast: list[str] = []
    missing_locations: list[str] = []
    missing_props: list[str] = []

    for cast_id, cast in graph.cast.items():
        if cast.composite_path:
            path = base / cast.composite_path
            if not path.exists() or path.stat().st_size < MIN_VALID_SIZE:
                missing_cast.append(cast_id)
        else:
            expected = base / cast_composite_path(cast_id)
            if not expected.exists() or expected.stat().st_size < MIN_VALID_SIZE:
                missing_cast.append(cast_id)

    for location_id, location in graph.locations.items():
        if location.primary_image_path:
            path = base / location.primary_image_path
            if not path.exists() or path.stat().st_size < MIN_VALID_SIZE:
                missing_locations.append(location_id)
        else:
            expected = base / location_primary_path(location_id)
            if not expected.exists() or expected.stat().st_size < MIN_VALID_SIZE:
                missing_locations.append(location_id)

    for prop_id, prop in graph.props.items():
        if prop.image_path:
            path = base / prop.image_path
            if not path.exists() or path.stat().st_size < MIN_VALID_SIZE:
                missing_props.append(prop_id)
        else:
            expected = base / prop_image_path(prop_id)
            if not expected.exists() or expected.stat().st_size < MIN_VALID_SIZE:
                missing_props.append(prop_id)

    total = len(missing_cast) + len(missing_locations) + len(missing_props)

    return {
        "ready": total == 0,
        "missing_cast": missing_cast,
        "missing_locations": missing_locations,
        "missing_props": missing_props,
        "total_missing": total,
    }
