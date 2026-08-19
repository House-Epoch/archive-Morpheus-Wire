"""Spend estimation from package execution state, not story semantics."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline.storyatom.packages.planner import (
    READY_FOR_GENERATION,
    STALE,
    plan_packages,
)
from pipeline.storyatom.packages.registry import PackageRegistry


_SLOT = {
    "cast_base": "cast_image",
    "cast_variant": "cast_state",
    "frame": "frame_image",
    "comic_page": "comic_page",
    "clip": "video_clip",
}

# A package may enter a new authorization only when the executor could make the
# provider call now. Waiting-for-parent/reference/Story-Atom/gate states are
# evidence for the planner and UI, not payable work. COMPLETE force retries are
# priced explicitly by the executing workflow after the caller supplies force;
# this census has no such authorization context.
_CHARGEABLE = {READY_FOR_GENERATION, STALE}


@dataclass(frozen=True)
class PackageSpendCensus:
    """Both halves of the package answer, so callers can tell them apart.

    ``package_spend_items`` alone cannot distinguish the two situations that
    both produce an empty payable list, and collapsing them is what made the
    frames gate 409 while the clips gate re-priced finished work:

    * ``authored == 0`` — Story Atom has not written packages of this kind yet.
      At the script gate that is the *normal* state, because wave 8 writes frame
      packages inside ``frame_generation`` — the job the gate has to authorize.
      The graph enumeration is the correct price here.
    * ``authored > 0 and not payable`` — every authored unit is complete, in
      flight, or blocked on a prerequisite/user gate. The correct price *now*
      is zero. Falling back to the graph would either re-charge rendered media
      or authorize a provider call the executor must refuse.
    """

    authored: int
    payable: tuple[dict[str, Any], ...]
    authoring_revision: str = ""
    execution_lane: str = ""

    @property
    def has_packages(self) -> bool:
        return self.authored > 0

    def __bool__(self) -> bool:  # ``if census:`` means "there is work to price"
        return bool(self.payable)


def package_spend_census(
    project_dir: Path | str,
    *,
    kinds: set[str] | None = None,
    scope: str | None = None,
    only: Sequence[str] | None = None,
    registry: PackageRegistry | None = None,
) -> PackageSpendCensus:
    """How many packages exist, and which can enter a provider authorization now."""
    registry = registry or PackageRegistry.load(project_dir, scope=scope)
    # An explicit retry scope is force-regeneration authority for exactly
    # those package aliases. The executor will call the provider again even
    # when the prior artifact is durable (for example, a clip that rendered
    # but failed transcript QA), so pricing must include the same exact unit.
    # Unscoped census calls retain the no-rebilling COMPLETE behavior.
    force_retry = only is not None
    payable: list[dict[str, Any]] = []
    authored = 0
    for planned in plan_packages(project_dir, registry, kinds=kinds, only=only):
        authored += 1
        # A hold/authorization must describe work the corresponding executor can
        # actually perform. Dependencies are separate ordered paid scopes; force
        # never turns their waiting states into provider authority.
        if planned.readiness not in _CHARGEABLE and not (
            force_retry and planned.readiness == "complete"
        ):
            continue
        payable.append(
            {
                "id": planned.identity,
                "kind": planned.kind,
                "slot": _SLOT.get(planned.kind, planned.kind),
                "readiness": planned.readiness,
                "package_hash": planned.package_hash,
                "authoring_revision": planned.authoring_revision,
                "execution_lane": planned.execution_lane,
            }
        )
    return PackageSpendCensus(
        authored=authored,
        payable=tuple(payable),
        authoring_revision=registry.authoring_revision,
        execution_lane=registry.execution_lane,
    )


def package_spend_items(
    project_dir: Path | str,
    *,
    kinds: set[str] | None = None,
    scope: str | None = None,
    only: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Payable package rows only. Prefer :func:`package_spend_census`.

    An empty list from this function is ambiguous — see
    :class:`PackageSpendCensus` for why that ambiguity is a money bug.
    """
    return list(
        package_spend_census(project_dir, kinds=kinds, scope=scope, only=only).payable
    )
