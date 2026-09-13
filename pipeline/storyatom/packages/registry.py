"""In-memory package registry. Mechanical index only — not a story graph."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from pipeline.storyatom.packages.hashes import derived_handoff_revision, package_hash
from pipeline.storyatom.packages.reader import (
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
    _derived_revision: str = ""

    @property
    def authoring_revision(self) -> str:
        return self.manifest.authoring_revision or self._derived_revision

    @property
    def file_authoring_revision(self) -> str:
        """Story Atom-stamped file revision, if any.

        The derived fingerprint is spend/spawn identity. Renderer contract
        flips (strict prompts, fail-closed empty packages) stay on this field.
        """
        return str(self.manifest.authoring_revision or "").strip()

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
        file_revision = str(manifest.authoring_revision or "").strip()
        fingerprint = file_revision or derived_handoff_revision(
            format=manifest.format,
            scope=manifest.scope,
            packages=manifest.packages,
            gaps=manifest.gaps,
        )
        current = str(current_authoring_revision or "").strip() or fingerprint
        if current and file_revision and file_revision != current:
            raise PackageStaleError(
                f"package revision {file_revision!r} "
                f"does not match current Story Atom revision {current!r}"
            )
        if current and not file_revision and current != fingerprint:
            raise PackageStaleError(
                f"package revision {fingerprint!r} "
                f"does not match current Story Atom revision {current!r}"
            )
        has_v2 = any(
            str(item.get("schema") or "") == _VIDEO_V2_SCHEMA
            for item in manifest.packages
            if str(item.get("package_kind") or "") == "clip"
        )
        # A derived fingerprint is spend/spawn identity, not a Story Atom
        # authored revision. Unversioned files keep the legacy adapter lane
        # (or Video-v2 when that schema is present).
        freshness = (
            FRESHNESS_CURRENT
            if current and current == fingerprint
            else FRESHNESS_UNVERIFIED
            if fingerprint
            else FRESHNESS_LEGACY
        )
        lane = (
            LANE_VIDEO_V2_PACKAGE
            if has_v2
            else LANE_STORYATOM_PACKAGE
            if file_revision
            else LANE_LEGACY_PACKAGE
        )
        registry = cls(
            manifest=manifest,
            current_authoring_revision=current,
            freshness=freshness,
            execution_lane=lane,
            _derived_revision="" if file_revision else fingerprint,
        )
        for item in manifest.packages:
            revisioned = bool(file_revision)
            identity = package_identity(
                item,
                allow_legacy_fallback=not revisioned,
            )
            if identity in registry.records:
                raise PackageCorruptError(
                    f"duplicate package identity {identity!r} in {manifest.path}"
                )
            sequence = item.get("sequence")
            if revisioned:
                if sequence is not None and (
                    isinstance(sequence, bool) or not isinstance(sequence, int)
                ):
                    raise PackageCorruptError(
                        f"{identity} sequence must be an authored JSON integer"
                    )
                if isinstance(sequence, int) and sequence <= 0:
                    raise PackageCorruptError(
                        f"{identity} sequence must be a positive authored integer"
                    )
                seq = sequence
                raw_ready = item.get("provider_ready")
                if not isinstance(raw_ready, bool):
                    raise PackageCorruptError(
                        f"{identity} provider_ready must be an authored JSON boolean"
                    )
                provider_ready = raw_ready
            else:
                try:
                    seq = int(sequence) if sequence is not None else None
                except (TypeError, ValueError):
                    seq = None
                provider_ready = bool(item.get("provider_ready"))
            record = PackageRecord(
                identity=identity,
                kind=str(item.get("package_kind") or ""),
                package=dict(item),
                package_hash=package_hash(item),
                provider_ready=provider_ready,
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
        manifest = load_project_manifest(
            project_dir,
            scope=resolved_scope,
            current_authoring_revision=current or expected or None,
            allow_legacy=allow_legacy,
        )
        # The packaged fingerprint is authored truth. A web pod must not
        # recompute a second hash via ``storyatom revision``. Workers that
        # can hydrate the Store pass current_authoring_revision explicitly.
        if not current:
            current = str(manifest.authoring_revision or "").strip()
        if not current:
            current = derived_handoff_revision(
                format=manifest.format,
                scope=manifest.scope,
                packages=manifest.packages,
                gaps=manifest.gaps,
            )
        if expected and current and expected != current:
            raise PackageStaleError(
                f"expected Story Atom revision {expected!r}, current revision is {current!r}"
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
        """Clip packages in Story Atom's authored cut order.

        Current Video v2 packages carry global ``logical_sequence`` as well as
        a container-local ``sequence`` that restarts for every scene. Prefer
        the global authored field when every clip has it. Older packages keep
        their historical ``sequence`` ordering with unsequenced rows trailing.
        No ordering is inferred from clip IDs or scene names.
        """
        clips = self.of_kind("clip")
        logical = [record.package.get("logical_sequence") for record in clips]
        if clips and all(
            isinstance(value, int) and not isinstance(value, bool) and value > 0
            for value in logical
        ):
            if len(set(logical)) == len(logical):
                return sorted(
                    clips,
                    key=lambda record: int(record.package["logical_sequence"]),
                )
            # Some Story Atom versions emitted ``logical_sequence`` within
            # each scene as well. Duplicate values cannot define a global
            # order; the manifest is the authored cross-container ordering.
            return clips
        sequenced = [record for record in clips if record.sequence is not None]
        trailing = [record for record in clips if record.sequence is None]
        sequenced.sort(key=lambda record: int(record.sequence or 0))
        return [*sequenced, *trailing]

    def children_of(self, parent_id: str) -> list[PackageRecord]:
        return [
            self.records[key]
            for key in self.order
            if self.records[key].parent_package_id == parent_id
        ]

    def gaps(self) -> tuple[dict[str, Any], ...]:
        from pipeline.storyatom.graph_authority import RETIRED_AGENTS
        return tuple(gap for gap in self.manifest.gaps
            if not (gap.get("kind") == "authoring_incomplete"
                    and str(gap.get("where", "")).split(":", 1)[0] in RETIRED_AGENTS))

    def iter_records(self) -> Iterable[PackageRecord]:
        for key in self.order:
            yield self.records[key]
