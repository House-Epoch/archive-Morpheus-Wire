"""Spend estimation from package execution state, not story semantics."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pipeline.storyatom.packages.planner import COMPLETE, GENERATING, QUEUED, plan_packages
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
    only: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    registry = PackageRegistry.load(project_dir, scope=scope)
    wanted = {str(item).strip() for item in only or () if str(item).strip()}
    items = []
    for planned in plan_packages(project_dir, registry, kinds=kinds):
        if wanted and not {
            planned.identity,
            f"{planned.kind}:{planned.identity}",
        }.intersection(wanted):
            continue
        # A gate prices the work the upcoming job can reach, not only packages
        # that happen to be executable before that job starts.  Frame packages
        # commonly wait for Story Atom leaves or references at Script approval;
        # failed packages are exactly what Retry must re-price.  Excluding those
        # states made a 55/56 frame recovery answer "no payable items" and kept
        # the Retry request from ever reaching the atomic server endpoint.
        if planned.readiness in {COMPLETE, QUEUED, GENERATING}:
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
