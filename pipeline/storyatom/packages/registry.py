"""In-memory package registry. Mechanical index only — not a story graph."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from pipeline.storyatom.packages.hashes import package_hash
from pipeline.storyatom.packages.reader import (
    PackageManifest,
    PackageReadError,
    load_project_manifest,
    package_identity,
)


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

    @classmethod
    def from_manifest(cls, manifest: PackageManifest) -> "PackageRegistry":
        registry = cls(manifest=manifest)
        for item in manifest.packages:
            identity = package_identity(item)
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
    def load(cls, project_dir: Path | str, *, scope: str | None = None) -> "PackageRegistry":
        resolved_scope = _active_scope(project_dir) if scope is None else scope
        return cls.from_manifest(load_project_manifest(project_dir, scope=resolved_scope))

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
