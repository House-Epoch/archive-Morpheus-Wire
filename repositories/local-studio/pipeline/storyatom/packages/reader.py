"""Read Story Atom generation-package handoff artifacts.

The reader knows the service contract (``storyatom.generation_packages.v1``)
and the sandbox file names. It does not walk raw story nodes or rewrite
prompts.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from core.windows_path import path_for_io, path_is_dir, path_is_file, path_read_text

HANDOFF_FORMAT = "storyatom.generation_packages.v1"
VIDEO_V2_SCHEMA = "storyatom.video_generation.v2"
SUPPORTED_KINDS = frozenset(
    {
        "cast_base", "cast_variant", "prop_base", "prop_variant",
        "location_base", "location_variant", "frame", "clip", "comic_page",
    }
)
FAMILY_KINDS = {
    "cast": frozenset({"cast_base", "cast_variant"}),
    "frame": frozenset({"frame"}),
    "clip": frozenset({"clip"}),
    "comic": frozenset({"comic_page"}),
}


class PackageReadError(ValueError):
    """Base class for an unusable Story Atom package handoff.

    ``code`` is intentionally stable: media reports surface it to Studio and
    worker logs so callers can offer the right recovery action without parsing
    prose.
    """

    code = "package_read_error"


class PackageMissingError(PackageReadError):
    code = "package_missing"


class PackageCorruptError(PackageReadError):
    code = "package_corrupt"


class PackageUnsupportedSchemaError(PackageReadError):
    code = "package_schema_unsupported"


class PackageLegacyRevisionError(PackageReadError):
    code = "package_revision_missing"


class PackageStaleError(PackageReadError):
    code = "package_stale"


class PackageIncompleteError(PackageReadError):
    code = "storyatom_package_incomplete"


class PackageCurrentRevisionError(PackageReadError):
    code = "package_current_revision_unavailable"


class PackageAmbiguousError(PackageReadError):
    code = "package_ambiguous"


_PACKAGE_PRICING_RECOVERY = {
    "package_revision_missing": (
        "Story Atom wrote packages without a stable authored revision. "
        "Re-run Story Atom packaging so the handoff includes authoring_revision, then retry."
    ),
    "package_missing": (
        "This project has no generation-package handoff. Re-run Story Atom packaging."
    ),
    "package_stale": (
        "The job revision does not match the current package handoff. "
        "Refresh the project from Story Atom and retry."
    ),
    "storyatom_package_incomplete": (
        "Story Atom recorded unresolved authored-package gaps. Repair or re-run "
        "the failed authoring operation, then package the resulting graph again."
    ),
    "package_corrupt": (
        "The generation-package handoff is unreadable. Re-run Story Atom packaging."
    ),
    "package_ambiguous": (
        "Story Atom wrote more than one equally current package file. "
        "Re-package to a single handoff and retry."
    ),
    "package_schema_unsupported": (
        "The package handoff uses an unsupported schema. Re-run Story Atom packaging."
    ),
    "package_current_revision_unavailable": (
        "This paid step needs the exact package revision on the job. "
        "Retry from Studio so the worker receives the current fingerprint."
    ),
}


def pricing_failure_detail(stage: str, exc: BaseException) -> dict[str, str]:
    """Operator-facing payload for a gate/spawn pricing failure.

    The previous wrap kept only the exception class name
    (``PackageLegacyRevisionError``), which hid the handoff diagnosis.
    """
    stage_name = str(stage or "this step").strip() or "this step"
    code = str(getattr(exc, "code", "") or "").strip()
    failure_class = type(exc).__name__
    technical = str(exc).strip()
    recovery = _PACKAGE_PRICING_RECOVERY.get(code)
    if not recovery:
        if failure_class.startswith("Package") or code.startswith("package_"):
            recovery = "Re-run Story Atom packaging and retry this step."
        else:
            recovery = "Retry this step. If it persists, re-run Story Atom packaging."
    display = (
        f"{stage_name} cannot be priced: {technical}. {recovery}"
        if technical
        else f"{stage_name} cannot be priced ({failure_class}). {recovery}"
    )
    return {
        "error": code or failure_class,
        "code": code or "spend_unpriceable",
        "message": display,
        "displayMessage": display,
        "detail": technical or failure_class,
        "recovery": recovery,
        "failureClass": failure_class,
        "stage": stage_name,
    }


@dataclass(frozen=True)
class PackageManifest:
    path: Path
    format: str
    families: tuple[str, ...]
    package_count: int
    packages: tuple[dict[str, Any], ...]
    gaps: tuple[dict[str, Any], ...]
    scope: str = ""
    authoring_revision: str = ""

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
    if not path_is_dir(graph):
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
        io_path = path_for_io(path)
        resolved = Path(os.path.normcase(str(io_path)))
        if path_is_file(path) and resolved not in seen:
            found.append(io_path)
            seen.add(resolved)
    extras = sorted(
        path_for_io(path)
        for path in path_for_io(graph).glob("generation_packages*.json")
        if path_is_file(path)
    )
    for path in extras:
        resolved = Path(os.path.normcase(str(path_for_io(path))))
        if resolved not in seen:
            found.append(path)
            seen.add(resolved)
    return found


def _ensure_packages_manifest(sandbox_dir: Path | str, *, scope: str | None = None) -> None:
    """Compile deterministic package handoff from store.db or project_graph.json if absent."""
    import sys

    try:
        import storyatom  # noqa: F401
    except ImportError:
        vendor_path = Path(__file__).resolve().parents[3] / "skills" / "story_atom" / "engine"
        if (vendor_path / "storyatom").is_dir() and str(vendor_path) not in sys.path:
            sys.path.insert(0, str(vendor_path))

    sandbox = Path(sandbox_dir)
    target_scope = None
    if scope:
        try:
            from storyatom.package.handoff import _ALLOWED_SCOPES

            if scope in _ALLOWED_SCOPES:
                target_scope = scope
            else:
                from pipeline.storyatom.adapter import WIRE_SCOPE_TO_STORYATOM

                mapped = WIRE_SCOPE_TO_STORYATOM.get(str(scope).strip().lower())
                if mapped in _ALLOWED_SCOPES:
                    target_scope = mapped
        except Exception:
            pass

    db_path = sandbox / "store.db"
    if path_is_file(db_path):
        try:
            from storyatom.package.handoff import write_cast_checkpoint, write_generation_handoff
            from storyatom.store.db import Store

            store = Store(db_path, sandbox.name)
            try:
                write_generation_handoff(store, sandbox, scope=None)
                write_cast_checkpoint(store, sandbox, scope=None)
                if target_scope:
                    write_generation_handoff(store, sandbox, scope=target_scope)
                    write_cast_checkpoint(store, sandbox, scope=target_scope)
                return
            finally:
                store.close()
        except Exception:
            pass

    graph_path = sandbox / "graph" / "project_graph.json"
    if path_is_file(graph_path):
        try:
            from storyatom.package.handoff import write_generation_handoff_from_graph

            write_generation_handoff_from_graph(graph_path, sandbox, scope=None)
            if target_scope:
                write_generation_handoff_from_graph(graph_path, sandbox, scope=target_scope)
        except Exception:
            pass


def discover_project_handoff_paths(
    project_dir: Path | str,
    *,
    scope: str | None = None,
) -> list[Path]:
    sandbox = _find_sandbox(project_dir)
    if sandbox is None:
        return []
    paths = discover_handoff_paths(sandbox, scope=scope)
    if not paths:
        _ensure_packages_manifest(sandbox, scope=scope)
        paths = discover_handoff_paths(sandbox, scope=scope)
    return paths


def _find_sandbox(project_dir: Path | str) -> Path | None:
    from pipeline.storyatom.v15_graph import find_sandbox_dir

    return find_sandbox_dir(project_dir)


def load_manifest(path: Path | str) -> PackageManifest:
    file_path = path_for_io(path)
    if not path_is_file(file_path):
        raise PackageMissingError(f"package handoff missing: {file_path}")
    try:
        payload = json.loads(path_read_text(file_path, encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PackageCorruptError(
            f"package handoff unreadable: {file_path} ({type(exc).__name__})"
        ) from exc
    if not isinstance(payload, dict):
        raise PackageCorruptError(f"package handoff is not an object: {file_path}")
    fmt = str(payload.get("format") or "").strip()
    if fmt != HANDOFF_FORMAT:
        raise PackageUnsupportedSchemaError(
            f"unsupported package format {fmt!r} in {file_path}; "
            f"expected {HANDOFF_FORMAT}"
        )
    packages = payload.get("packages")
    gaps = payload.get("gaps")
    if not isinstance(packages, list):
        raise PackageCorruptError(f"packages[] missing or not a list: {file_path}")
    if not isinstance(gaps, list):
        raise PackageCorruptError(f"gaps[] missing or not a list: {file_path}")
    typed: list[dict[str, Any]] = []
    for index, item in enumerate(packages):
        if not isinstance(item, dict):
            raise PackageCorruptError(
                f"packages[{index}] is not an object in {file_path}"
            )
        kind = str(item.get("package_kind") or "").strip()
        if kind not in SUPPORTED_KINDS:
            raise PackageUnsupportedSchemaError(
                f"unsupported package_kind {kind!r} at packages[{index}] in {file_path}"
            )
        typed.append(dict(item))
    clean_gaps: list[dict[str, Any]] = []
    for index, item in enumerate(gaps):
        if not isinstance(item, dict):
            raise PackageCorruptError(f"gaps[{index}] is not an object in {file_path}")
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
    if declared is not None:
        if isinstance(declared, bool) or not isinstance(declared, int):
            raise PackageCorruptError(
                f"package_count {declared!r} is not an authored JSON integer in {file_path}"
            )
        if declared != count:
            raise PackageCorruptError(
                f"package_count {declared} disagrees with packages[] length {count} in {file_path}"
            )
    filename_scope = _scope_from_name(file_path)
    raw_scope = payload.get("scope")
    if raw_scope is not None and not isinstance(raw_scope, str):
        raise PackageCorruptError(f"package scope must be a string in {file_path}")
    declared_scope = str(raw_scope or "").strip()
    if filename_scope and declared_scope and filename_scope != declared_scope:
        raise PackageCorruptError(
            f"package scope {declared_scope!r} disagrees with filename scope "
            f"{filename_scope!r} in {file_path}"
        )
    raw_revision = payload.get("authoring_revision")
    if raw_revision is not None and not isinstance(raw_revision, str):
        raise PackageCorruptError(
            f"authoring_revision must be a string in {file_path}"
        )
    return PackageManifest(
        path=file_path,
        format=fmt,
        families=family_tuple,
        package_count=count,
        packages=tuple(typed),
        gaps=tuple(clean_gaps),
        scope=declared_scope or filename_scope,
        authoring_revision=str(raw_revision or "").strip(),
    )


def packages_available(project_dir: Path | str, *, scope: str | None = None) -> bool:
    return bool(discover_project_handoff_paths(project_dir, scope=scope))


def load_project_manifest(
    project_dir: Path | str,
    *,
    scope: str | None = None,
    current_authoring_revision: str | None = None,
    allow_legacy: bool = True,
) -> PackageManifest:
    """Load one authoritative handoff.

    When ``current_authoring_revision`` is supplied, existence and filename
    preference are never enough: only an exact revision match is eligible.
    ``allow_legacy`` exists solely for explicit migration/legacy lanes.
    """
    paths = discover_project_handoff_paths(project_dir, scope=scope)
    if not paths:
        raise PackageMissingError(
            f"no Story Atom generation_packages handoff under {project_dir}"
        )
    manifests: list[PackageManifest] = []
    errors: list[PackageReadError] = []
    for path in paths:
        try:
            manifests.append(load_manifest(path))
        except PackageReadError as exc:
            errors.append(exc)
    if not manifests:
        # Preserve the most specific structural/schema diagnosis.
        raise errors[0] if errors else PackageCorruptError(
            f"no readable Story Atom generation_packages handoff under {project_dir}"
        )

    requested_scope = str(scope or "").strip()
    exact_scope = [m for m in manifests if requested_scope and m.scope == requested_scope]
    unscoped = [m for m in manifests if not m.scope]
    # Revision freshness outranks filename/scope preference. During an atomic
    # vendor handoff there may briefly be an old scope file beside the current
    # aggregate; choosing the old exact-scope file first would report a false
    # stale error even though the requested scope is present in the current
    # aggregate. Other named scopes remain ineligible.
    candidates = (
        [*exact_scope, *unscoped]
        if requested_scope
        else unscoped or manifests
    )
    if not candidates:
        available = ", ".join(sorted({m.scope or "<unscoped>" for m in manifests}))
        raise PackageMissingError(
            f"no package handoff for scope {requested_scope!r}; available scopes: {available}"
        )

    current = str(current_authoring_revision or "").strip()
    if current:
        matching = [m for m in candidates if m.authoring_revision == current]
        if not matching:
            from pipeline.storyatom.packages.hashes import derived_handoff_revision

            matching = [
                manifest
                for manifest in candidates
                if not manifest.authoring_revision
                and derived_handoff_revision(
                    format=manifest.format,
                    scope=manifest.scope,
                    packages=manifest.packages,
                    gaps=manifest.gaps,
                )
                == current
            ]
        if not matching:
            available = ", ".join(
                sorted({m.authoring_revision or "<unversioned>" for m in candidates})
            )
            raise PackageStaleError(
                f"no package handoff matches current Story Atom revision {current!r}; "
                f"available revisions: {available}"
            )
        candidates = matching
    elif not allow_legacy and any(not m.authoring_revision for m in candidates):
        raise PackageLegacyRevisionError(
            "package handoff has no authoring_revision; re-run Story Atom packaging"
        )

    # Prefer a full aggregate over the cast checkpoint, then exact declared
    # scope over an unscoped compatibility file. Equal-ranked duplicates are a
    # contract error instead of a filename lottery.
    ranked = sorted(
        candidates,
        key=lambda manifest: (
            ".cast." in manifest.path.name
            or manifest.path.name.endswith("packages.cast.json"),
            bool(requested_scope and manifest.scope != requested_scope),
            manifest.path.name,
        ),
    )
    best_rank = (
        ".cast." in ranked[0].path.name
        or ranked[0].path.name.endswith("packages.cast.json"),
        bool(requested_scope and ranked[0].scope != requested_scope),
    )
    equally_ranked = [
        m
        for m in ranked
        if (
            ".cast." in m.path.name or m.path.name.endswith("packages.cast.json"),
            bool(requested_scope and m.scope != requested_scope),
        )
        == best_rank
    ]
    if len(equally_ranked) > 1:
        identities = {
            tuple(
                package_identity(
                    item,
                    allow_legacy_fallback=not bool(manifest.authoring_revision),
                )
                for item in manifest.packages
            )
            for manifest in equally_ranked
        }
        if len(identities) > 1:
            raise PackageAmbiguousError(
                "multiple equally authoritative package handoffs disagree: "
                + ", ".join(str(m.path) for m in equally_ranked)
            )
    return ranked[0]


def merge_manifests(manifests: Iterable[PackageManifest]) -> PackageManifest:
    """Union packages by package identity; later files win on the same id."""
    rows: dict[str, dict[str, Any]] = {}
    gaps: list[dict[str, Any]] = []
    families: list[str] = []
    last_path = Path(".")
    last_scope = ""
    authoring_revision = ""
    seen_revision: str | None = None
    for manifest in manifests:
        last_path = manifest.path
        last_scope = manifest.scope or last_scope
        if seen_revision is not None and manifest.authoring_revision != seen_revision:
            raise PackageStaleError(
                "cannot merge package handoffs from different authoring revisions"
            )
        seen_revision = manifest.authoring_revision
        authoring_revision = manifest.authoring_revision
        for family in manifest.families:
            if family not in families:
                families.append(family)
        for item in manifest.packages:
            rows[
                package_identity(
                    item,
                    allow_legacy_fallback=not bool(manifest.authoring_revision),
                )
            ] = dict(item)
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
        authoring_revision=authoring_revision,
    )


def package_identity(
    package: dict[str, Any],
    *,
    allow_legacy_fallback: bool = True,
) -> str:
    """Stable id for one package item. Never invent a story id."""
    if not allow_legacy_fallback:
        kind = package.get("package_kind")
        if kind in {
            "cast_base", "cast_variant", "prop_base", "prop_variant",
            "location_base", "location_variant",
        }:
            key = "package_id"
        elif kind == "frame":
            key = "frame_id"
        elif kind == "comic_page":
            key = "page_id"
        elif kind == "clip":
            if "schema" in package and package.get("schema") != VIDEO_V2_SCHEMA:
                raise PackageCorruptError(
                    f"revisioned clip has unsupported schema {package.get('schema')!r}"
                )
            clip_id = package.get("clip_id")
            if (
                not isinstance(clip_id, str)
                or not clip_id.strip()
                or clip_id != clip_id.strip()
            ):
                raise PackageCorruptError(
                    "revisioned clip package must carry an exact non-empty clip_id"
                )
            package_id = package.get("package_id")
            if package.get("schema") == VIDEO_V2_SCHEMA:
                if (
                    not isinstance(package_id, str)
                    or not package_id.strip()
                    or package_id != package_id.strip()
                ):
                    raise PackageCorruptError(
                        "revisioned Video v2 clip must carry an exact non-empty package_id"
                    )
                if package_id != clip_id:
                    raise PackageCorruptError(
                        "revisioned Video v2 package_id must exactly equal clip_id"
                    )
            elif package_id is not None and package_id != clip_id:
                raise PackageCorruptError(
                    "revisioned clip package_id must not disagree with clip_id"
                )
            return clip_id
        else:  # load_manifest rejects this, but keep the helper fail-closed.
            raise PackageCorruptError(
                f"revisioned package item has unsupported package_kind {kind!r}"
            )
        value = package.get(key)
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            raise PackageCorruptError(
                f"revisioned {kind} package must carry an exact non-empty {key}"
            )
        return value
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
