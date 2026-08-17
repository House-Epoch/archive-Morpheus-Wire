"""Spend estimation from package execution state, not story semantics."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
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

# Packages in these states owe no *new* money: COMPLETE is already rendered and
# paid, QUEUED/GENERATING are in flight under an authorization that already
# exists. Everything else (waiting, awaiting gate, ready, failed, stale) is work
# the upcoming job can still reach and must therefore be priced.
_SETTLED = {COMPLETE, QUEUED, GENERATING}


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
    * ``authored > 0 and not payable`` — every authored unit is complete or in
      flight. The correct price is zero. Falling back to the graph here would
      re-charge for media that already rendered.
    """

    authored: int
    payable: tuple[dict[str, Any], ...]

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
) -> PackageSpendCensus:
    """How many packages of ``kinds`` exist, and which of them still owe money."""
    registry = PackageRegistry.load(project_dir, scope=scope)
    payable: list[dict[str, Any]] = []
    authored = 0
    for planned in plan_packages(project_dir, registry, kinds=kinds, only=only):
        authored += 1
        # A gate prices the work the upcoming job can reach, not only packages
        # that happen to be executable before that job starts.  Frame packages
        # commonly wait for Story Atom leaves or references at Script approval;
        # failed packages are exactly what Retry must re-price.  Excluding those
        # states made a 55/56 frame recovery answer "no payable items" and kept
        # the Retry request from ever reaching the atomic server endpoint.
        if planned.readiness in _SETTLED:
            continue
        payable.append(
            {
                "id": planned.identity,
                "kind": planned.kind,
                "slot": _SLOT.get(planned.kind, planned.kind),
                "readiness": planned.readiness,
                "package_hash": planned.package_hash,
            }
        )
    return PackageSpendCensus(authored=authored, payable=tuple(payable))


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
