"""In-memory package registry. Mechanical index only — not a story graph."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from pipeline.storyatom.packages.hashes import package_hash
from pipeline.storyatom.packages.reader import (
    PackageCurrentRevisionError,
    PackageCorruptError,
    PackageLegacyRevisionError,
    PackageManifest,
    PackageReadError,
    PackageStaleError,
    load_project_manifest,
    package_identity,
)

FRESHNESS_CURRENT = "current"
FRESHNESS_UNVERIFIED = "unverified"
FRESHNESS_LEGACY = "legacy_unversioned"

LANE_STORYATOM_PACKAGE = "storyatom_package"
LANE_VIDEO_V2_PACKAGE = "video_v2_package"
LANE_LEGACY_PACKAGE = "legacy_package"
LANE_LEGACY_GRAPH = "legacy_graph"

_VIDEO_V2_SCHEMA = "storyatom.video_generation.v2"


@dataclass
class PackageRecord:
    identity: str
    kind: str
    package: dict[str, Any]
    package_hash: str
    provider_ready: bool
    sequence: int | None = None
    parent_package_id: str = ""


def _active_scope(project_dir: Path | str) -> str | None:
    """Read the project's recorded primary Story Atom medium, or no opinion.

    Story Atom intentionally writes both a combined package and one package per
    authored medium. A real Morpheus project has its selection in
    ``source_files/onboarding_config.json``; the handler follows that record and
    does not invent a film scope when the config is absent (unit tests, migration
    tools, partially-created projects).
    """
    root = Path(project_dir)
    config_path = root / "source_files" / "onboarding_config.json"
    if not config_path.is_file():
        return None
    try:
        from pipeline.project_runtime_config import read_onboarding_config, project_scopes_from_config
        from pipeline.storyatom.adapter import map_scope

        config = read_onboarding_config(root)
        scopes = project_scopes_from_config(config)
        return map_scope(scopes[0]) if scopes else None
    except Exception:
        return None


@dataclass
class PackageRegistry:
    manifest: PackageManifest
    records: dict[str, PackageRecord] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    current_authoring_revision: str = ""
    freshness: str = FRESHNESS_UNVERIFIED
    execution_lane: str = LANE_LEGACY_PACKAGE

    @property
    def authoring_revision(self) -> str:
        return self.manifest.authoring_revision

    @property
    def is_current(self) -> bool:
        return self.freshness == FRESHNESS_CURRENT

    @classmethod
    def from_manifest(
        cls,
        manifest: PackageManifest,
        *,
        current_authoring_revision: str | None = None,
    ) -> "PackageRegistry":
        current = str(current_authoring_revision or "").strip()
        if current and manifest.authoring_revision != current:
            raise PackageStaleError(
                f"package revision {manifest.authoring_revision or '<unversioned>'!r} "
                f"does not match current Story Atom revision {current!r}"
            )
        has_v2 = any(
            str(item.get("schema") or "") == _VIDEO_V2_SCHEMA
            for item in manifest.packages
            if str(item.get("package_kind") or "") == "clip"
        )
        freshness = (
            FRESHNESS_CURRENT
            if current and manifest.authoring_revision == current
            else FRESHNESS_UNVERIFIED
            if manifest.authoring_revision
            else FRESHNESS_LEGACY
        )
        lane = (
            LANE_VIDEO_V2_PACKAGE
            if has_v2
            else LANE_STORYATOM_PACKAGE
            if manifest.authoring_revision
            else LANE_LEGACY_PACKAGE
        )
        registry = cls(
            manifest=manifest,
            current_authoring_revision=current,
            freshness=freshness,
            execution_lane=lane,
        )
        for item in manifest.packages:
            identity = package_identity(item)
            if identity in registry.records:
                raise PackageCorruptError(
                    f"duplicate package identity {identity!r} in {manifest.path}"
                )
            sequence = item.get("sequence")
            try:
                seq = int(sequence) if sequence is not None else None
            except (TypeError, ValueError):
                seq = None
            record = PackageRecord(
                identity=identity,
                kind=str(item.get("package_kind") or ""),
                package=dict(item),
                package_hash=package_hash(item),
                provider_ready=bool(item.get("provider_ready")),
                sequence=seq,
                parent_package_id=str(item.get("parent_package_id") or ""),
            )
            registry.records[identity] = record
            registry.order.append(identity)
        return registry

    @classmethod
    def load(
        cls,
        project_dir: Path | str,
        *,
        scope: str | None = None,
        current_authoring_revision: str | None = None,
        expected_authoring_revision: str | None = None,
        require_current: bool = False,
        allow_legacy: bool = True,
    ) -> "PackageRegistry":
        resolved_scope = _active_scope(project_dir) if scope is None else scope
        current = str(current_authoring_revision or "").strip()
        expected = str(expected_authoring_revision or "").strip()
        if require_current and not current:
            try:
                from pipeline.storyatom.adapter import current_authoring_revision as read_revision

                current = read_revision(project_dir)
            except Exception as exc:
                raise PackageCurrentRevisionError(
                    f"cannot read current Story Atom authoring revision: {exc}"
                ) from exc
        if expected and current and expected != current:
            raise PackageStaleError(
                f"expected Story Atom revision {expected!r}, current revision is {current!r}"
            )
        manifest = load_project_manifest(
            project_dir,
            scope=resolved_scope,
            current_authoring_revision=current or None,
            allow_legacy=allow_legacy,
        )
        if require_current and not manifest.authoring_revision:
            raise PackageLegacyRevisionError(
                "package handoff has no authoring_revision; re-run Story Atom packaging"
            )
        if expected and manifest.authoring_revision != expected:
            raise PackageStaleError(
                f"expected package revision {expected!r}, selected handoff is "
                f"{manifest.authoring_revision or '<unversioned>'!r}"
            )
        return cls.from_manifest(
            manifest,
            current_authoring_revision=current or None,
        )

    def get(self, identity: str) -> PackageRecord:
        try:
            return self.records[identity]
        except KeyError as exc:
            raise PackageReadError(f"unknown package id {identity!r}") from exc

    def of_kind(self, *kinds: str) -> list[PackageRecord]:
        wanted = set(kinds)
        return [self.records[key] for key in self.order if self.records[key].kind in wanted]

    def clips_in_order(self) -> list[PackageRecord]:
        """Clip packages in Story Atom's declared order.

        A cut IS an ordering: clip N follows clip N-1, and `sequence` is where
        Story Atom records that. :meth:`of_kind` returns manifest array order
        instead, which is only incidentally the same — nothing in the handoff
        contract promises the array is sorted, and a merged manifest
        (``merge_manifests`` unions by identity, later files winning) can
        reorder it outright.

        Records without a sequence sort last in manifest order rather than
        being dropped or forced to the front, so a partially-sequenced handoff
        degrades predictably instead of silently reshuffling the cut.
        """
        clips = self.of_kind("clip")
        return sorted(
            clips,
            key=lambda record: (
                record.sequence is None,
                record.sequence if record.sequence is not None else 0,
                self.order.index(record.identity),
            ),
        )

    def children_of(self, parent_id: str) -> list[PackageRecord]:
        return [
            self.records[key]
            for key in self.order
            if self.records[key].parent_package_id == parent_id
        ]

    def gaps(self) -> tuple[dict[str, Any], ...]:
        return self.manifest.gaps

    def iter_records(self) -> Iterable[PackageRecord]:
        for key in self.order:
            yield self.records[key]
