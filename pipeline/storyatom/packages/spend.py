"""Spend estimation from package execution state, not story semantics."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.storyatom.packages.planner import COMPLETE, READY_FOR_GENERATION, plan_packages
from pipeline.storyatom.packages.registry import PackageRegistry


_SLOT = {
    "cast_base": "cast_image",
    "cast_variant": "cast_state",
    "frame": "frame_image",
    "comic_page": "comic_page",
    "clip": "video_clip",
}


def package_spend_items(
    project_dir: Path | str,
    *,
    kinds: set[str] | None = None,
    scope: str | None = None,
) -> list[dict[str, Any]]:
    registry = PackageRegistry.load(project_dir, scope=scope)
    items = []
    for planned in plan_packages(project_dir, registry, kinds=kinds):
        if planned.readiness == COMPLETE:
            continue
        if planned.readiness not in {READY_FOR_GENERATION, "stale", "waiting_for_parent"}:
            continue
        items.append(
            {
                "id": planned.identity,
                "kind": planned.kind,
                "slot": _SLOT.get(planned.kind, planned.kind),
                "readiness": planned.readiness,
                "package_hash": planned.package_hash,
            }
        )
    return items
