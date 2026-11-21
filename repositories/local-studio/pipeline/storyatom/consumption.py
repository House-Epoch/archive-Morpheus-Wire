"""Single mechanical consumption of Story Atom packaged truth.

Morpheus may look up, iterate, validate, persist, and schedule what Story Atom
already authored. It may not infer clip identity, rank references, choose a
primary age, or recompute a package fingerprint from a web-pod CLI.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pipeline.storyatom.diagnostics import ExecutionDiagnostic

LOGGER = logging.getLogger(__name__)

REVISION_SOURCE_PACKAGE = "package"
REVISION_SOURCE_PACKAGE_FINGERPRINT = "package_fingerprint"
REVISION_SOURCE_COMPLETED_JOB = "completed_job"
REVISION_SOURCE_UNAVAILABLE = "unavailable"

_ANCHOR_ROLES = frozenset(
    {"opening_anchor", "intermediate_anchor", "terminal_anchor"}
)


def _text(value: Any) -> str:
    return str(value or "").strip()


@dataclass(frozen=True)
class ConsumedReference:
    """One authored video-v2 reference row, in authored order."""

    reference_id: str
    role: str
    required: bool
    order: int


@dataclass(frozen=True)
class ConsumedClip:
    """One authored clip. Frame ownership is listed; it is not a clip set."""

    package_id: str
    clip_id: str
    frame_ids: tuple[str, ...]
    references: tuple[ConsumedReference, ...]

    @property
    def required_references(self) -> tuple[ConsumedReference, ...]:
        return tuple(row for row in self.references if row.required)

    @property
    def optional_references(self) -> tuple[ConsumedReference, ...]:
        return tuple(row for row in self.references if not row.required)

    @property
    def opening_frame_only(self) -> bool:
        required = self.required_references
        return (
            len(required) == 1
            and required[0].role == "opening_anchor"
            and required[0].reference_id == (self.frame_ids[0] if self.frame_ids else "")
        )


@dataclass(frozen=True)
class ConsumedHandoff:
    """Mechanical view of the current generation-package handoff.

    An unreadable or missing handoff is not permission to invent clips from
    frames. ``available`` is false and ``diagnostic`` explains why.
    """

    available: bool
    package_native: bool
    authoring_revision: str
    revision_source: str
    execution_lane: str = ""
    clip_ids: tuple[str, ...] = ()
    frame_ids: tuple[str, ...] = ()
    page_ids: tuple[str, ...] = ()
    reference_package_ids: tuple[str, ...] = ()
    clips: tuple[ConsumedClip, ...] = ()
    diagnostic: ExecutionDiagnostic | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def clip_set_known(self) -> bool:
        """True when Story Atom packaged a cut, including an empty cut.

        A cast-only unversioned checkpoint is not a cut. Inventing one clip
        per frame is how live projects reported ``clips 0/30``.
        """
        if self.clips:
            return True
        return (
            self.package_native
            and self.revision_source == REVISION_SOURCE_PACKAGE
        )

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "available": self.available,
            "packageNative": self.package_native,
            "authoringRevision": self.authoring_revision or None,
            "revisionSource": self.revision_source,
            "executionLane": self.execution_lane or None,
            "clipIds": list(self.clip_ids),
            "frameIds": list(self.frame_ids),
            "pageIds": list(self.page_ids),
            "referencePackageIds": list(self.reference_package_ids),
            "clipSetKnown": self.clip_set_known,
            "clips": [
                {
                    "packageId": clip.package_id,
                    "clipId": clip.clip_id,
                    "frameIds": list(clip.frame_ids),
                    "openingFrameOnly": clip.opening_frame_only,
                    "references": [
                        {
                            "referenceId": row.reference_id,
                            "role": row.role,
                            "required": row.required,
                            "order": row.order,
                        }
                        for row in clip.references
                    ],
                }
                for clip in self.clips
            ],
        }
        if self.diagnostic is not None:
            payload["diagnostic"] = self.diagnostic.as_dict()
        return payload


def _empty_handoff(
    *,
    revision: str = "",
    source: str = REVISION_SOURCE_UNAVAILABLE,
    diagnostic: ExecutionDiagnostic | None = None,
) -> ConsumedHandoff:
    return ConsumedHandoff(
        available=False,
        package_native=False,
        authoring_revision=_text(revision),
        revision_source=source if _text(revision) else REVISION_SOURCE_UNAVAILABLE,
        diagnostic=diagnostic,
    )


def _frame_ids_from_package(package: dict[str, Any]) -> tuple[str, ...]:
    frames = package.get("frames")
    if isinstance(frames, list) and frames:
        ids: list[str] = []
        for row in frames:
            if not isinstance(row, dict):
                continue
            frame_id = _text(row.get("frame_id"))
            if frame_id:
                ids.append(frame_id)
        if ids:
            return tuple(ids)
    consumed = package.get("frames_consumed")
    if isinstance(consumed, list):
        return tuple(_text(item) for item in consumed if _text(item))
    return ()


def _references_from_package(package: dict[str, Any]) -> tuple[ConsumedReference, ...]:
    refs = package.get("references")
    if not isinstance(refs, dict):
        return ()
    rows: list[ConsumedReference] = []
    order = 0
    for bucket, required in (("required", True), ("optional", False)):
        source = refs.get(bucket)
        if not isinstance(source, list):
            continue
        for item in source:
            if not isinstance(item, dict):
                continue
            reference_id = _text(item.get("reference_id"))
            role = _text(item.get("role"))
            if not reference_id or not role:
                continue
            rows.append(
                ConsumedReference(
                    reference_id=reference_id,
                    role=role,
                    required=required,
                    order=order,
                )
            )
            order += 1
    return tuple(rows)


def consume_handoff(
    project_dir: Path | str,
    *,
    completed_job_revision: str | None = None,
    scope: str | None = None,
) -> ConsumedHandoff:
    """Read the packaged contract. Never calls ``storyatom revision``.

    The packaged ``authoring_revision`` is authored truth. A completed worker
    stamp is the fallback when the handoff is unreadable. A web-pod CLI hash
    is never consulted.
    """
    root = Path(project_dir)
    inherited = _text(completed_job_revision)
    try:
        from pipeline.storyatom.packages.reader import (
            PackageReadError,
            packages_available,
        )
        from pipeline.storyatom.packages.registry import (
            LANE_STORYATOM_PACKAGE,
            LANE_VIDEO_V2_PACKAGE,
            PackageRegistry,
        )
    except Exception as exc:  # noqa: BLE001 - workspace must stay readable
        LOGGER.warning("storyatom_consumption_import_failed error=%s", type(exc).__name__)
        return _empty_handoff(
            revision=inherited,
            source=REVISION_SOURCE_COMPLETED_JOB if inherited else REVISION_SOURCE_UNAVAILABLE,
            diagnostic=ExecutionDiagnostic(
                operation="consume_handoff",
                status="incomplete",
                failure_class=type(exc).__name__,
                failure_detail="Story Atom package reader is unavailable.",
                blocking=False,
                retryable=True,
            ),
        )

    try:
        if not packages_available(root, scope=scope):
            return _empty_handoff(
                revision=inherited,
                source=REVISION_SOURCE_COMPLETED_JOB if inherited else REVISION_SOURCE_UNAVAILABLE,
            )
        registry = PackageRegistry.load(root, scope=scope, allow_legacy=True)
    except PackageReadError as exc:
        LOGGER.warning(
            "storyatom_handoff_unreadable error=%s code=%s",
            type(exc).__name__,
            getattr(exc, "code", ""),
        )
        return _empty_handoff(
            revision=inherited,
            source=REVISION_SOURCE_COMPLETED_JOB if inherited else REVISION_SOURCE_UNAVAILABLE,
            diagnostic=ExecutionDiagnostic(
                operation="consume_handoff",
                status="incomplete",
                failure_class=getattr(exc, "code", "") or type(exc).__name__,
                failure_detail=str(exc)[:400],
                blocking=False,
                retryable=True,
            ),
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("storyatom_handoff_unreadable error=%s", type(exc).__name__)
        return _empty_handoff(
            revision=inherited,
            source=REVISION_SOURCE_COMPLETED_JOB if inherited else REVISION_SOURCE_UNAVAILABLE,
            diagnostic=ExecutionDiagnostic(
                operation="consume_handoff",
                status="incomplete",
                failure_class=type(exc).__name__,
                failure_detail="Package handoff could not be read.",
                blocking=False,
                retryable=True,
            ),
        )

    packaged_revision = _text(registry.manifest.authoring_revision)
    derived_revision = _text(getattr(registry, "_derived_revision", ""))
    revision = (
        packaged_revision
        or derived_revision
        or _text(registry.authoring_revision)
        or inherited
    )
    source = (
        REVISION_SOURCE_PACKAGE
        if packaged_revision
        else REVISION_SOURCE_PACKAGE_FINGERPRINT
        if derived_revision or _text(registry.authoring_revision)
        else REVISION_SOURCE_COMPLETED_JOB
        if inherited
        else REVISION_SOURCE_UNAVAILABLE
    )

    clips: list[ConsumedClip] = []
    clip_ids: list[str] = []
    for record in registry.clips_in_order():
        package = record.package
        clip_id = _text(package.get("clip_id") or record.identity)
        clips.append(
            ConsumedClip(
                package_id=_text(record.identity),
                clip_id=clip_id,
                frame_ids=_frame_ids_from_package(package),
                references=_references_from_package(package),
            )
        )
        clip_ids.append(clip_id)

    frame_ids = tuple(
        _text(record.package.get("frame_id") or record.identity)
        for record in registry.of_kind("frame")
    )
    page_ids = tuple(
        _text(record.package.get("page_id") or record.identity)
        for record in registry.of_kind("comic_page")
    )
    reference_package_ids = tuple(
        record.identity for record in registry.of_kind("cast_base", "cast_variant")
    )
    package_native = bool(packaged_revision or derived_revision) or (
        registry.execution_lane
        in {
            LANE_STORYATOM_PACKAGE,
            LANE_VIDEO_V2_PACKAGE,
        }
    )
    return ConsumedHandoff(
        available=True,
        package_native=package_native,
        authoring_revision=revision,
        revision_source=source,
        execution_lane=registry.execution_lane,
        clip_ids=tuple(clip_ids),
        frame_ids=frame_ids,
        page_ids=page_ids,
        reference_package_ids=reference_package_ids,
        clips=tuple(clips),
        extra={"registry": registry},
    )


def consume_package_authority(
    project_dir: Path | str,
    *,
    scope: str | None = None,
    expected_authoring_revision: str | None = None,
    allow_incomplete: bool = False,
    allowed_gap_kinds: tuple[str, ...] = (),
) -> Any:
    """Canonical execution-authority entrypoint for downstream consumers.

    The authority resolver remains the sole strict/legacy dispatcher; placing
    this facade in the consumption layer keeps reference, frame, and video
    callers on one public Story Atom boundary.
    """
    from pipeline.storyatom.packages.authority import resolve_package_authority

    return resolve_package_authority(
        project_dir,
        scope=scope,
        expected_authoring_revision=expected_authoring_revision,
        allow_incomplete=allow_incomplete,
        allowed_gap_kinds=allowed_gap_kinds,
    )


def resolve_presentation_revision(
    project_dir: Path | str,
    *,
    completed_job_revision: str | None = None,
) -> tuple[str, str, bool]:
    """Revision Studio and overlay may compare against.

    Returns ``(revision, source, available)``. Never shells out to
    ``storyatom revision``.
    """
    consumed = consume_handoff(
        project_dir,
        completed_job_revision=completed_job_revision,
    )
    revision = _text(consumed.authoring_revision)
    return revision, consumed.revision_source, bool(revision)


__all__ = [
    "REVISION_SOURCE_COMPLETED_JOB",
    "REVISION_SOURCE_PACKAGE",
    "REVISION_SOURCE_PACKAGE_FINGERPRINT",
    "REVISION_SOURCE_UNAVAILABLE",
    "ConsumedClip",
    "ConsumedHandoff",
    "ConsumedReference",
    "consume_handoff",
    "resolve_presentation_revision",
]
