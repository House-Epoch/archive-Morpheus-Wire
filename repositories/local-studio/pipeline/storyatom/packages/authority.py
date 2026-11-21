"""One explicit dispatch decision for Story Atom package execution.

Package/read errors are never a signal to change semantic lanes.  Callers use
this module before opening a legacy graph, so an authoritative but stale or
corrupt handoff fails closed instead of becoming permission to re-plan media.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Collection

from pipeline.storyatom.packages.reader import (
    PackageLegacyRevisionError,
    PackageIncompleteError,
    PackageMissingError,
    PackageReadError,
    PackageStaleError,
    discover_project_handoff_paths,
    load_manifest,
    packages_available,
)
from pipeline.storyatom.packages.registry import (
    LANE_LEGACY_GRAPH,
    LANE_LEGACY_PACKAGE,
    LANE_VIDEO_V2_PACKAGE,
    PackageRegistry,
)

# Future clip-plan gaps. Frames may render before waves 9–11 shape the cut.
#
# The picture-local surface gaps are declared by the compiler's
# `_surface_gaps` when one manifested cast member cannot be mapped to a single
# authored wardrobe state for that picture; the compiler already marks that
# one package ``provider_ready: false`` and the family runner skips a non-ready
# item while its ready siblings render (Reliability Contract rule 6). Refusing
# the whole revision for it rendered 0 of 48 frames live on 2026-09-04
# ("The Orchid and the Florist take 2", frame_surface_missing on one frame).
# Malformed frame packages (missing prompt, missing frame) still fail closed.
FRAME_CONSUME_ALLOWED_GAP_KINDS = (
    "clip_plan_missing",
    "frame_surface_missing",
    "frame_surface_ambiguous",
    "frame_cast_age_missing",
)

# Clip-local Video v2 findings. Story Atom already marks those clips
# provider_ready=false. They must not refuse ready siblings. The produce
# gate has two sets: agents finish, then clip production renders the
# ready set. A leftover ``video_v2_*`` gap is waiting_for_story_atom, not
# a reason to skip Native_media_render_clips.
VIDEO_CONSUME_ALLOWED_GAP_KINDS = (
    "video_v2_*",
    "video_v2_reference_outside_clip",
    "video_v2_reference_duplicate",
    "video_v2_reference_role_missing",
    "video_v2_reference_role_unknown",
    "video_v2_reference_requirement",
    "video_v2_references_shape",
    "video_v2_reference_row_shape",
    "video_v2_reference_id_missing",
    "video_v2_frame_reference_role",
)


def is_leftover_video_v2_gap(kind: object) -> bool:
    """True when a handoff finding is a leftover Video v2 clip wait."""
    return str(kind or "").strip().startswith("video_v2_")


@dataclass(frozen=True)
class PackageAuthority:
    lane: str
    registry: PackageRegistry | None = None
    current_authoring_revision: str = ""

    @property
    def authoring_revision(self) -> str:
        return self.registry.authoring_revision if self.registry is not None else ""

    @property
    def file_authoring_revision(self) -> str:
        if self.registry is None:
            return ""
        return self.registry.file_authoring_revision

    @property
    def package_native(self) -> bool:
        return self.registry is not None


def _has_store(project_dir: Path | str) -> bool:
    try:
        from pipeline.storyatom.v15_graph import find_sandbox_dir

        sandbox = find_sandbox_dir(project_dir)
    except Exception:
        return False
    return bool(sandbox is not None and (Path(sandbox) / "store.db").is_file())


def _explicit_legacy_project(project_dir: Path | str) -> bool:
    """Whether compatibility (including unversioned packages) is intentional."""
    try:
        from pipeline.project_runtime_config import (
            STORY_ENGINE_ENSEMBLE,
            read_story_engine,
        )

        if read_story_engine(project_dir) == STORY_ENGINE_ENSEMBLE:
            return True
    except Exception:
        pass
    # Pre-Store projects and isolated package fixtures predate the revision
    # contract. They may keep executing their declared package lane, but an
    # unversioned Video-v2 package still never falls back to a per-frame cut.
    return not _has_store(project_dir)


def resolve_package_authority(
    project_dir: Path | str,
    *,
    scope: str | None = None,
    expected_authoring_revision: str | None = None,
    current_authoring_revision: str | None = None,
    allow_incomplete: bool = False,
    allowed_gap_kinds: Collection[str] = (),
) -> PackageAuthority:
    """Resolve current package authority or an explicit legacy lane."""
    root = Path(project_dir)
    expected = str(expected_authoring_revision or "").strip()
    current = str(current_authoring_revision or "").strip()
    if not packages_available(root, scope=scope):
        if _explicit_legacy_project(root):
            if expected:
                raise PackageStaleError(
                    f"job expects Story Atom revision {expected!r}, but project has no package handoff"
                )
            return PackageAuthority(lane=LANE_LEGACY_GRAPH)
        raise PackageMissingError(
            "current Story Atom project has no generation-package handoff; re-run packaging"
        )

    manifests = []
    first_error = None
    for path in discover_project_handoff_paths(root, scope=scope):
        try:
            manifests.append(load_manifest(path))
        except PackageReadError as exc:
            first_error = first_error or exc
    if not manifests and first_error is not None:
        raise first_error
    requested_scope = str(scope or "").strip()
    relevant = [
        manifest
        for manifest in manifests
        if not requested_scope or manifest.scope in {"", requested_scope}
    ] or manifests
    if any(manifest.authoring_revision for manifest in relevant):
        if not current and _has_store(root):
            try:
                from pipeline.storyatom.adapter import current_authoring_revision

                current = str(
                    current_authoring_revision(
                        root,
                        expected_authoring_revision=expected or None,
                    ) or ""
                ).strip()
            except Exception:
                current = ""
        registry = PackageRegistry.load(
            root,
            scope=scope,
            current_authoring_revision=current or None,
            expected_authoring_revision=expected or None,
            require_current=True,
            allow_legacy=False,
        )
        _require_complete_handoff(
            registry,
            allow_incomplete=allow_incomplete,
            allowed_gap_kinds=allowed_gap_kinds,
        )
        return PackageAuthority(
            lane=registry.execution_lane,
            registry=registry,
            current_authoring_revision=registry.current_authoring_revision,
        )

    inspected = PackageRegistry.load(root, scope=scope, allow_legacy=True)
    if inspected.authoring_revision:
        if expected and inspected.authoring_revision != expected:
            raise PackageStaleError(
                f"job expects Story Atom revision {expected!r}, but handoff is "
                f"{inspected.authoring_revision!r}"
            )
        _require_complete_handoff(
            inspected,
            allow_incomplete=allow_incomplete,
            allowed_gap_kinds=allowed_gap_kinds,
        )
        return PackageAuthority(
            lane=inspected.execution_lane,
            registry=inspected,
            current_authoring_revision=inspected.current_authoring_revision,
        )
    if inspected.execution_lane == LANE_VIDEO_V2_PACKAGE:
        raise PackageLegacyRevisionError(
            "Video v2 handoff has no authoring_revision; "
            "re-run Story Atom packaging"
        )
    if expected:
        raise PackageStaleError(
            f"job expects Story Atom revision {expected!r}, but handoff is unversioned"
        )
    return PackageAuthority(
        lane=LANE_LEGACY_PACKAGE,
        registry=inspected,
    )


def _require_complete_handoff(
    registry: PackageRegistry,
    *,
    allow_incomplete: bool,
    allowed_gap_kinds: Collection[str] = (),
) -> None:
    """Reject current authored gaps without interpreting or repairing them."""
    allowed = {str(kind).strip() for kind in allowed_gap_kinds if str(kind).strip()}
    prefixes = tuple(item[:-1] for item in allowed if item.endswith("*"))
    exact = {item for item in allowed if not item.endswith("*")}
    gaps = tuple(
        gap
        for gap in registry.gaps()
        if (
            (kind := str(gap.get("kind") or "").strip())
            and kind not in exact
            and not any(kind.startswith(prefix) for prefix in prefixes)
        )
    )
    if allow_incomplete or not registry.file_authoring_revision or not gaps:
        return
    sample = "; ".join(
        f"{gap.get('kind') or 'unknown'}@{gap.get('where') or '?'}"
        for gap in gaps[:8]
    )
    suffix = f"; first gaps: {sample}" if sample else ""
    raise PackageIncompleteError(
        f"Story Atom package revision {registry.authoring_revision!r} declares "
        f"{len(gaps)} unresolved handoff gap(s){suffix}"
    )


__all__ = [
    "FRAME_CONSUME_ALLOWED_GAP_KINDS",
    "PackageAuthority",
    "VIDEO_CONSUME_ALLOWED_GAP_KINDS",
    "is_leftover_video_v2_gap",
    "resolve_package_authority",
]
