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
    """Resolve the project's selected Story Atom medium for package reads.

    Story Atom intentionally writes both a combined package and one package per
    authored medium. Morpheus executes the selected project medium, not the
    combined book. Callers can still pass an explicit scope (or ``""`` for the
    aggregate) when they deliberately need a different view.
    """
    try:
        from pipeline.storyatom.adapter import project_scope

        return project_scope(project_dir) or None
    except Exception:
        # Tests, migration utilities, and partially-created projects may not yet
        # have onboarding config. Preserve the historical aggregate fallback in
        # that case rather than inventing a scope.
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
