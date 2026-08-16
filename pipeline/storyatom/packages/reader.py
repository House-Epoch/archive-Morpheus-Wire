"""Read Story Atom generation-package handoff artifacts.

The reader knows the service contract (``storyatom.generation_packages.v1``)
and the sandbox file names. It does not walk raw story nodes or rewrite
prompts.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

HANDOFF_FORMAT = "storyatom.generation_packages.v1"
SUPPORTED_KINDS = frozenset(
    {"cast_base", "cast_variant", "frame", "clip", "comic_page"}
)
FAMILY_KINDS = {
    "cast": frozenset({"cast_base", "cast_variant"}),
    "frame": frozenset({"frame"}),
    "clip": frozenset({"clip"}),
    "comic": frozenset({"comic_page"}),
}


class PackageReadError(ValueError):
    """Corrupt, missing, or unsupported package handoff."""


@dataclass(frozen=True)
class PackageManifest:
    path: Path
    format: str
    families: tuple[str, ...]
    package_count: int
    packages: tuple[dict[str, Any], ...]
    gaps: tuple[dict[str, Any], ...]
    scope: str = ""

    def packages_of(self, *kinds: str) -> tuple[dict[str, Any], ...]:
        wanted = set(kinds)
        return tuple(
            item
            for item in self.packages
            if str(item.get("package_kind") or "") in wanted
        )


def _scope_from_name(path: Path) -> str:
    name = path.name
    if name.startswith("generation_packages.cast."):
        return name[len("generation_packages.cast.") :].removesuffix(".json")
    if name.startswith("generation_packages.") and name != "generation_packages.json":
        rest = name[len("generation_packages.") :].removesuffix(".json")
        if rest and rest != "cast":
            return rest
    return ""


def discover_handoff_paths(
    sandbox_dir: Path | str,
    *,
    scope: str | None = None,
    include_cast_checkpoint: bool = True,
) -> list[Path]:
    """Locate current generation-package JSON files under one SA sandbox."""
    graph = Path(sandbox_dir) / "graph"
    if not graph.is_dir():
        return []
    preferred: list[Path] = []
    if scope:
        preferred.append(graph / f"generation_packages.{scope}.json")
        if include_cast_checkpoint:
            preferred.append(graph / f"generation_packages.cast.{scope}.json")
    preferred.append(graph / "generation_packages.json")
    if include_cast_checkpoint:
        preferred.append(graph / "generation_packages.cast.json")
    found: list[Path] = []
    seen: set[Path] = set()
    for path in preferred:
        resolved = path.resolve() if path.exists() else path
        if path.is_file() and resolved not in seen:
            found.append(path)
            seen.add(resolved)
    if found:
        return found
    extras = sorted(
        path
        for path in graph.glob("generation_packages*.json")
        if path.is_file()
    )
    return extras


def discover_project_handoff_paths(
    project_dir: Path | str,
    *,
    scope: str | None = None,
) -> list[Path]:
    sandbox = _find_sandbox(project_dir)
    if sandbox is None:
        return []
    return discover_handoff_paths(sandbox, scope=scope)


def _find_sandbox(project_dir: Path | str) -> Path | None:
    from pipeline.storyatom.v15_graph import find_sandbox_dir

    return find_sandbox_dir(project_dir)


def load_manifest(path: Path | str) -> PackageManifest:
    file_path = Path(path)
    if not file_path.is_file():
        raise PackageReadError(f"package handoff missing: {file_path}")
    try:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PackageReadError(
            f"package handoff unreadable: {file_path} ({type(exc).__name__})"
        ) from exc
    if not isinstance(payload, dict):
        raise PackageReadError(f"package handoff is not an object: {file_path}")
    fmt = str(payload.get("format") or "").strip()
    if fmt != HANDOFF_FORMAT:
        raise PackageReadError(
            f"unsupported package format {fmt!r} in {file_path}; "
            f"expected {HANDOFF_FORMAT}"
        )
    packages = payload.get("packages")
    gaps = payload.get("gaps")
    if not isinstance(packages, list):
        raise PackageReadError(f"packages[] missing or not a list: {file_path}")
    if not isinstance(gaps, list):
        raise PackageReadError(f"gaps[] missing or not a list: {file_path}")
    typed: list[dict[str, Any]] = []
    for index, item in enumerate(packages):
        if not isinstance(item, dict):
            raise PackageReadError(
                f"packages[{index}] is not an object in {file_path}"
            )
        kind = str(item.get("package_kind") or "").strip()
        if kind not in SUPPORTED_KINDS:
            raise PackageReadError(
                f"unsupported package_kind {kind!r} at packages[{index}] in {file_path}"
            )
        typed.append(dict(item))
    clean_gaps: list[dict[str, Any]] = []
    for index, item in enumerate(gaps):
        if not isinstance(item, dict):
            raise PackageReadError(f"gaps[{index}] is not an object in {file_path}")
        clean_gaps.append(
            {
                "kind": str(item.get("kind") or ""),
                "where": str(item.get("where") or ""),
                "detail": str(item.get("detail") or ""),
            }
        )
    families = payload.get("families")
    family_tuple = (
        tuple(str(item) for item in families)
        if isinstance(families, list)
        else tuple(sorted({item.get("package_kind", "") for item in typed}))
    )
    declared = payload.get("package_count")
    count = len(typed)
    if declared is not None and int(declared) != count:
        raise PackageReadError(
            f"package_count {declared} disagrees with packages[] length {count} in {file_path}"
        )
    return PackageManifest(
        path=file_path,
        format=fmt,
        families=family_tuple,
        package_count=count,
        packages=tuple(typed),
        gaps=tuple(clean_gaps),
        scope=_scope_from_name(file_path),
    )


def packages_available(project_dir: Path | str, *, scope: str | None = None) -> bool:
    return bool(discover_project_handoff_paths(project_dir, scope=scope))


def load_project_manifest(
    project_dir: Path | str,
    *,
    scope: str | None = None,
) -> PackageManifest:
    """Load the authoritative aggregate handoff, preferring scoped files."""
    paths = discover_project_handoff_paths(project_dir, scope=scope)
    if not paths:
        raise PackageReadError(
            f"no Story Atom generation_packages handoff under {project_dir}"
        )
    # Prefer the full aggregate over a cast-only checkpoint.
    ranked = sorted(
        paths,
        key=lambda path: (
            ".cast." in path.name or path.name.endswith("packages.cast.json"),
            path.name,
        ),
    )
    return load_manifest(ranked[0])


def merge_manifests(manifests: Iterable[PackageManifest]) -> PackageManifest:
    """Union packages by package identity; later files win on the same id."""
    rows: dict[str, dict[str, Any]] = {}
    gaps: list[dict[str, Any]] = []
    families: list[str] = []
    last_path = Path(".")
    last_scope = ""
    for manifest in manifests:
        last_path = manifest.path
        last_scope = manifest.scope or last_scope
        for family in manifest.families:
            if family not in families:
                families.append(family)
        for item in manifest.packages:
            rows[package_identity(item)] = dict(item)
        gaps.extend(manifest.gaps)
    packages = tuple(rows.values())
    return PackageManifest(
        path=last_path,
        format=HANDOFF_FORMAT,
        families=tuple(families),
        package_count=len(packages),
        packages=packages,
        gaps=tuple(gaps),
        scope=last_scope,
    )


def package_identity(package: dict[str, Any]) -> str:
    """Stable id for one package item. Never invent a story id."""
    for key in (
        "package_id",
        "clip_id",
        "frame_id",
        "page_id",
        "cast_id",
    ):
        value = str(package.get(key) or "").strip()
        if value:
            kind = str(package.get("package_kind") or "")
            if key == "cast_id" and kind == "cast_variant":
                suffix = str(
                    package.get("target_state_id")
                    or package.get("target_age_id")
                    or ""
                )
                return package.get("package_id") or f"pkg_{value}_{suffix}"
            return value
    raise PackageReadError("package item has no canonical identity")
