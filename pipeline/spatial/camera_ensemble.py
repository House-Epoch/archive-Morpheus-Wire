"""Deterministic collision-aware six-camera ensemble for each authored beat."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from typing import Iterable


CAMERA_ROLES = (
    "establishing",
    "wide_action",
    "medium_primary",
    "medium_secondary",
    "close_emotion",
    "detail_insert",
)


@dataclass(frozen=True, slots=True)
class CameraCandidate:
    ordinal: int
    role: str
    grid_column: int
    grid_row: int
    azimuth_degrees: float
    elevation: str
    shot_scale: str
    target_entity_ids: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def solve_six_camera_ensemble(
    beat_id: str,
    *,
    entity_ids: Iterable[str] = (),
    blocked_azimuths: Iterable[float] = (),
) -> tuple[CameraCandidate, ...]:
    """Return six stable shots arranged in the authored cells of a 2x4 grid.

    Blocked azimuths represent walls/occluders reported by native 3D. Each
    candidate rotates in 30-degree steps until it is at least 20 degrees away.
    """
    if not beat_id:
        raise ValueError("beat_id is required")
    targets = tuple(dict.fromkeys(str(item) for item in entity_ids if str(item)))
    digest = hashlib.sha256(beat_id.encode("utf-8")).digest()
    base = float((digest[0] % 12) * 30)
    blocked = tuple(float(value) % 360 for value in blocked_azimuths)
    offsets = (180, 135, 30, 330, 0, 270)
    elevations = ("high", "eye", "eye", "eye", "eye", "low")
    scales = ("establishing", "wide", "medium", "medium", "close", "detail")
    result: list[CameraCandidate] = []
    used: list[float] = []
    for index, role in enumerate(CAMERA_ROLES):
        azimuth = (base + offsets[index]) % 360
        for _ in range(12):
            collisions = blocked + tuple(used)
            if all(_angular_distance(azimuth, other) >= 20 for other in collisions):
                break
            azimuth = (azimuth + 30) % 360
        used.append(azimuth)
        result.append(
            CameraCandidate(
                ordinal=index + 1,
                role=role,
                grid_column=index % 4,
                grid_row=index // 4,
                azimuth_degrees=azimuth,
                elevation=elevations[index],
                shot_scale=scales[index],
                target_entity_ids=targets[:1] if role == "detail_insert" else targets,
            )
        )
    return tuple(result)


def _angular_distance(left: float, right: float) -> float:
    delta = abs((left - right) % 360)
    return min(delta, 360 - delta)


__all__ = ["CAMERA_ROLES", "CameraCandidate", "solve_six_camera_ensemble"]

