"""Pinned SpatialLang v3.8 registry access for the in-process MW runtime."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable


PACKAGE_ROOT = Path(__file__).resolve().parent
REGISTRY_PATH = PACKAGE_ROOT / "spec" / "spatiallang-core.registry.json"
EXECUTION_PROFILE_PATH = PACKAGE_ROOT / "spec" / "spatiallang-web-lowram.profile.json"


def _codes(values: Iterable[dict[str, Any]]) -> frozenset[str]:
    return frozenset(str(item.get("code") or "") for item in values if item.get("code"))


@dataclass(frozen=True, slots=True)
class SpatialRegistry:
    payload: dict[str, Any]
    sha256: str
    version: str
    wire_revision: str
    objects: frozenset[str]
    materials: frozenset[str]
    relations: frozenset[str]
    poses: frozenset[str]
    cameras: frozenset[str]
    rules: frozenset[str]
    aliases: dict[str, str]

    def canonical_code(self, value: str) -> str:
        return self.aliases.get(value, value)


@lru_cache(maxsize=1)
def load_registry() -> SpatialRegistry:
    raw = REGISTRY_PATH.read_bytes()
    payload = json.loads(raw.decode("utf-8"))
    if payload.get("status") != "published":
        raise RuntimeError("SpatialLang registry must be published")
    if str(payload.get("version") or "") != "3.8.0":
        raise RuntimeError("Morpheus Wire requires the pinned SpatialLang 3.8.0 registry")

    aliases: dict[str, str] = {}
    collections = (
        payload.get("entries") or [],
        payload.get("materials") or [],
        payload.get("relations") or [],
        payload.get("poses") or [],
        payload.get("cameras") or [],
        payload.get("rules") or [],
    )
    for collection in collections:
        for item in collection:
            canonical = str(item.get("code") or "")
            for alias in item.get("aliases") or item.get("legacyAliases") or []:
                if isinstance(alias, dict):
                    alias = alias.get("code") or alias.get("alias")
                if alias:
                    aliases[str(alias)] = canonical

    return SpatialRegistry(
        payload=payload,
        sha256=hashlib.sha256(raw).hexdigest(),
        version=str(payload["version"]),
        wire_revision=str(payload["wireRevision"]),
        objects=_codes(payload.get("entries") or []),
        materials=_codes(payload.get("materials") or []),
        relations=_codes(payload.get("relations") or []),
        poses=_codes(payload.get("poses") or []),
        cameras=_codes(payload.get("cameras") or []) | frozenset({"auto"}),
        rules=_codes(payload.get("rules") or []),
        aliases=aliases,
    )


def registry_hash() -> str:
    return load_registry().sha256


__all__ = [
    "EXECUTION_PROFILE_PATH",
    "PACKAGE_ROOT",
    "REGISTRY_PATH",
    "SpatialRegistry",
    "load_registry",
    "registry_hash",
]
