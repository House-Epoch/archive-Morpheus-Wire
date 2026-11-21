"""Subprocess adapter for the vendored story-atom authoring pipeline (v1.5 waves).

Runtime code never imports from the Story Atom engine (the boundary codified in
``core/vendor_pins.py``). The vendored ``storyatom``
package therefore executes through the child-process wrapper:
``sys.executable -m pipeline.storyatom.local_cli``
with ``cwd`` inside the submodule and an **absolute**
``STORYATOM_SANDBOX_ROOT`` pointing at ``<project_dir>/story_atom`` so project
sandboxes never pollute the vendored checkout.

v1.5 surface: ``intake`` · ``run --waves … --gate none`` · ``package``. Stage
bundles on the wire map onto wave lists. Video v2 is a three-wave directing
bundle: clip planning (9), acting/dialogue ownership (10), then motion (11).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from abc import ABC, abstractmethod
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, Any, Sequence

from core.vendor_pins import (
    STORY_SUBMODULE,
    story_atom_installed_ref,
    submodule_initialized,
    story_atom_dir,
)
from core.storyatom_paths import WIRE_SCOPE_TO_STORYATOM as _WIRE_SCOPE_TO_STORYATOM
from core.windows_path import path_for_io, path_is_dir, path_is_file, path_read_text, path_write_bytes_atomic
from pipeline.project_runtime_config import project_scopes_from_config, read_onboarding_config

logger = logging.getLogger(__name__)

# The outline runs the reading of the source and stops: index, extract, declare,
# compose the world. It ends after wave 3.5 because wave 4 is the first wave that
# *cuts* — `scene_agent` turns the chronology into the scene list — and the gate
# after the outline exists so an operator approves the story the writer found
# before anything is cut from it. Running wave 4 first meant approving the
# outline was approving a scene cut nobody had been shown yet, and the Script tab
# lit up during the cast phase off scenes the operator had never seen.
#
# Story Atom's roster is untouched by this: wave 4 is still `scene_agent` and
# still runs before beats. Only how far Morpheus advances per phase changed.
EXPAND_PROMPT_WAVE = "0.5"
STAGE1_WAVES: tuple[str, ...] = (
    "1", "2", "2.2", "2.5", "2.7", "3", "3.2", "3.4", "3.5",
)
ATOM_OUTLINE_WAVES: tuple[str, ...] = STAGE1_WAVES
# Scenes then beats, in that order and in one pass, after the reference images
# are built. `beat_agent` fans out over `scene_`, so these two cannot be split
# across a gate without stage 3 resuming into a half-cut graph.
STAGE3_WAVES: tuple[str, ...] = ("4", "5")
STAGE4_WAVES: tuple[str, ...] = ("6", "7", "8")
# Video v2 is one ordered semantic bundle. Do not execute only wave 9: that
# produces clip containers without the exact Acting ledger or Motion direction.
STAGE_VIDEO_WAVES: tuple[str, ...] = ("9", "10", "11")

STAGE1_PHASES = STAGE1_WAVES
ATOM_OUTLINE_PHASES = ATOM_OUTLINE_WAVES
STAGE3_PHASES = STAGE3_WAVES
STAGE4_PHASES = STAGE4_WAVES

_FILM_STAGE_WAVES: tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]] = (
    STAGE1_WAVES, STAGE3_WAVES, STAGE4_WAVES,
)

_SCOPE_STAGE_WAVES: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    "feature-length": _FILM_STAGE_WAVES,
    "full-feature": _FILM_STAGE_WAVES,
    "short-film": _FILM_STAGE_WAVES,
    # Every scope now reads the source the same way and stops at the same place:
    # the outline is the reading, and the cut is what the scope argues about. The
    # branch is entirely in stage 3 — the trailer cuts straight to shots with no
    # beat layer, the comic and the films cut containers then fill them.
    "trailer": (STAGE1_WAVES, ("4",), STAGE4_WAVES),
    "comic": (STAGE1_WAVES, ("4", "5"), ("7", "8")),
}
_SCOPE_STAGE_PHASES = _SCOPE_STAGE_WAVES


def stage_phases(storyatom_scope: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    scope = str(storyatom_scope or "").strip().lower()
    if scope in WIRE_SCOPE_TO_STORYATOM:
        scope = WIRE_SCOPE_TO_STORYATOM[scope]
    return _SCOPE_STAGE_WAVES.get(scope, _FILM_STAGE_WAVES)


def stage_waves(storyatom_scope: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    return stage_phases(storyatom_scope)


def stage_video_waves(storyatom_scope: str) -> tuple[str, ...]:
    """Layered video directing waves for one scope.

    Comic primary scope has no film clip lane. Film/trailer/short-form execute
    Clip Planner -> Acting -> Motion as one ordered bundle.
    """
    scope = str(storyatom_scope or "").strip().lower()
    if scope in WIRE_SCOPE_TO_STORYATOM:
        scope = WIRE_SCOPE_TO_STORYATOM[scope]
    if scope == "comic":
        return ()
    return STAGE_VIDEO_WAVES


def scope_authors_film_frames(storyatom_scope: str) -> bool:
    return "6" in stage_phases(storyatom_scope)[2]


def scope_authors_pages(storyatom_scope: str) -> bool:
    scope = str(storyatom_scope or "").strip().lower()
    if scope in WIRE_SCOPE_TO_STORYATOM:
        scope = WIRE_SCOPE_TO_STORYATOM[scope]
    return scope == "comic" and "4" in stage_phases(scope)[1]


def load_generation_packages(project_dir: Path | str, *, scope: str | None = None):
    from pipeline.storyatom.packages import PackageRegistry, packages_available
    if not packages_available(project_dir, scope=scope):
        return None
    return PackageRegistry.load(project_dir, scope=scope)


def installed_story_atom_ref(app_dir: Path | None = None) -> str:
    return story_atom_installed_ref(app_dir)


def stage1_authors_scenes(wire_scope: str) -> bool:
    """Whether this scope's outline stage cuts containers, rather than only reading.

    This answers ``no`` for every scope now that wave 4 moved into stage 3 — the
    outline reads the source and the cut happens after references. It stays
    derived from the stage plan rather than returning a constant so that moving
    wave 4 back is a one-line edit above and not a hunt through the callers that
    phrase copy and completion contracts in terms of it.
    """
    return "4" in stage_phases(map_scope(wire_scope))[0]


def project_scope(project_dir: Path | str, config: dict | None = None) -> str:
    resolved = Path(project_dir)
    if config is None:
        config = read_onboarding_config(resolved)
    return map_scope(project_scopes_from_config(config)[0])


def storyatom_authors_pages(project_dir: Path | str, config: dict | None = None) -> bool:
    return scope_authors_pages(project_scope(project_dir, config))


WIRE_SCOPE_TO_STORYATOM: dict[str, str] = dict(_WIRE_SCOPE_TO_STORYATOM)
WIRE_FREEDOM_TO_STORYATOM: dict[str, str] = {
    "strict": "strict", "balanced": "balanced", "creative": "creative",
}
SUPPORTED_SOURCE_SUFFIXES: frozenset[str] = frozenset(
    {".txt", ".md", ".markdown", ".json", ".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"}
)
INTERNAL_SOURCE_NAMES: frozenset[str] = frozenset(
    {"onboarding_config.json", "source_index.json", "source_freeze.v1.json", "visual_references.md"}
)

_STDIO_TAIL_LIMIT = 4000
_STREAM_TAIL_LINES = 200
# Whole-graph Sol authoring can emit up to 128k tokens in one purchase. Allow
# thirty minutes for that response, two minutes to prepare durable submission
# identity, and two minutes to persist its checkpoint/response.
# Heartbeats alone do not establish semantic progress or extend this deadline.
# That budget is idle-since-progress, not wall-clock: a new agent usage/output
# or eval wave file resets it so a progressing atom_outline is not killed for
# taking longer than one provider response.
DEFAULT_SOL_REQUEST_TIMEOUT_SECONDS = 1800.0
DEFAULT_TIMEOUT_SECONDS = DEFAULT_SOL_REQUEST_TIMEOUT_SECONDS + 240.0
_SPAWN_PROGRESS_SLICE_SECONDS = 5.0
_TERMINAL_SANDBOX_STATUSES = frozenset({"completed", "gated", "failed"})
_WINDOWS_SAFE_PATH_LIMIT = 240
# Story Atom writes substantially deeper runtime evidence than intake/raw.
# Keep enough room for agents/wave_<n>/<agent>/<scope>/<attempt>/<artifact>.
_WINDOWS_STORYATOM_RUNTIME_SUFFIX_BUDGET = 96
_RETRY_CHECKPOINT_NAME = ".morpheuswire_retry_checkpoint.json"
_EXECUTION_FRONTIER_NAME = ".morpheuswire_execution_frontier.json"
# Preferred vendor CLI terminology. Handoff/worker payloads retain the old
# ``authoring_revision`` field strictly as a compatibility wire name.
PACKAGE_FINGERPRINT_FORMAT = "storyatom.package_fingerprint.v1"
AUTHORING_REVISION_FORMAT = "storyatom.authoring_revision.v1"


class StoryAtomError(RuntimeError):
    pass


class StoryAtomUnavailableError(StoryAtomError):
    pass


class StoryAtomStageError(StoryAtomError):
    pass


class StoryAtomRevisionError(StoryAtomError):
    """Story Atom could not fingerprint its current agent-authored truth."""


def map_scope(wire_scope: str) -> str:
    return WIRE_SCOPE_TO_STORYATOM.get(str(wire_scope or "").strip().lower(), WIRE_SCOPE_TO_STORYATOM["film"])


def map_creative_freedom(wire_freedom: str) -> str:
    return WIRE_FREEDOM_TO_STORYATOM.get(str(wire_freedom or "").strip().lower(), "balanced")


def project_expand_prompt(config: dict | None) -> bool:
    """Whether the wizard asked Story Atom to run expand_prompt_agent."""
    if not isinstance(config, dict):
        return False
    raw = config.get("expandPrompt", config.get("expand_prompt"))
    if isinstance(raw, bool):
        return raw
    return str(raw or "").strip().lower() in {"1", "true", "yes", "on"}


def stage1_waves_for_config(storyatom_scope: str, config: dict | None) -> tuple[str, ...]:
    """Stage 1 waves, with optional wave 0.5 when expand-prompt is on and not STRICT."""
    waves = stage_phases(storyatom_scope)[0]
    if not project_expand_prompt(config):
        return waves
    freedom = map_creative_freedom(str((config or {}).get("creativeFreedom") or ""))
    if freedom == "strict":
        return waves
    if EXPAND_PROMPT_WAVE in waves:
        return waves
    return (EXPAND_PROMPT_WAVE, *waves)


def project_frame_budget_int(project_dir: Path | str, config: dict | None = None) -> int | None:
    resolved = Path(project_dir)
    if config is None:
        config = read_onboarding_config(resolved)
    raw = config.get("frameBudget", config.get("frame_budget", "auto"))
    if raw in (None, "", "auto"):
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def sandbox_root(project_dir: Path | str) -> Path:
    return (Path(project_dir) / "story_atom").resolve()


def storyatom_runtime_sandbox_root(sandbox: Path | str) -> str:
    """Path spelling used only across the Windows subprocess boundary.

    Story Atom correctly resolves its sandbox root before opening files.  On
    Windows, however, a normal absolute spelling re-enters the legacy MAX_PATH
    namespace and deep agent artifacts can fail as FileNotFoundError even when
    every parent exists.  The extended-length spelling survives ``resolve()``
    and addresses the exact same directory; the durable Morpheus project tree
    and Story Atom project id do not change.
    """
    resolved = str(Path(sandbox).resolve())
    if os.name != "nt" or resolved.startswith("\\\\?\\"):
        return resolved
    if resolved.startswith("\\\\"):
        return "\\\\?\\UNC\\" + resolved.lstrip("\\")
    return "\\\\?\\" + resolved


def _sandbox_identity_evidence(sandbox: Path) -> bool:
    return path_is_dir(sandbox) and any(
        path_is_file(path)
        for path in (
            sandbox / "store.db",
            sandbox / _RETRY_CHECKPOINT_NAME,
            sandbox / "intake" / "manifest.json",
            sandbox / "graph" / "project_graph.json",
        )
    )


def _windows_short_sandbox_required(resolved: Path, cleaned: str, config: dict) -> bool:
    if os.name != "nt":
        return False
    source_names = ["pitch.md", *(Path(str(item)).name for item in config.get("sourceFiles") or [])]
    longest_name = max((len(name) for name in source_names), default=32)
    probe = resolved / "story_atom" / cleaned / (
        "x" * max(longest_name, _WINDOWS_STORYATOM_RUNTIME_SUFFIX_BUDGET)
    )
    return len(str(probe)) >= _WINDOWS_SAFE_PATH_LIMIT


def _migrate_windows_sandbox_alias(resolved: Path, configured: Path, cleaned: str) -> str:
    """Copy a long authoritative sandbox to a durable short Windows identity."""
    root = sandbox_root(resolved)
    digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:20]
    short_id = f"sw_{digest}"
    target = root / short_id
    alias_path = root / ".morpheuswire_storyatom_project_id.json"
    try:
        alias = json.loads(path_read_text(alias_path))
    except (OSError, ValueError, TypeError):
        alias = {}
    if str(alias.get("projectId") or "") == short_id and _sandbox_identity_evidence(target):
        return short_id
    migration_stamp = time.time_ns()
    staging = root / f".{short_id}.migrating-{migration_stamp}"

    def _extended(path: Path) -> str:
        return str(path_for_io(path.resolve(), force=True))

    try:
        shutil.copytree(_extended(configured), _extended(staging))
        if path_is_dir(target) or path_is_file(target):
            archived = root / f".{short_id}.orphaned-{migration_stamp}"
            path_for_io(target).replace(path_for_io(archived))
        path_for_io(staging).replace(path_for_io(target))
    except Exception:
        # A failed staging tree is deliberately unselectable and retained for
        # diagnosis; no alias is written until the complete rename commits.
        raise
    path_write_bytes_atomic(
        alias_path,
        (json.dumps(
            {
                "format": "morpheuswire.storyatom_project_id.v1",
                "projectId": short_id,
                "sourceProjectId": cleaned,
            },
            sort_keys=True,
        ) + "\n").encode("utf-8"),
    )
    return short_id


def storyatom_project_id(project_dir: Path | str, config: dict | None = None) -> str:
    resolved = Path(project_dir)
    if config is None:
        config = read_onboarding_config(resolved)
    raw = str(config.get("projectId") or resolved.name)
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", raw.strip()).strip("-") or "project"
    configured_sandbox = sandbox_root(resolved) / cleaned
    if _sandbox_identity_evidence(configured_sandbox):
        if _windows_short_sandbox_required(resolved, cleaned, config):
            return _migrate_windows_sandbox_alias(resolved, configured_sandbox, cleaned)
        return cleaned
    # Existing projects keep the Story Atom sandbox id that authored their
    # checkpoints.  Hashing a long id is only a creation-time fallback; doing
    # it during recovery points the worker at an empty sibling and makes every
    # valid package look missing.
    try:
        from pipeline.storyatom.v15_graph import find_sandbox_dir

        existing = find_sandbox_dir(resolved)
    except Exception:
        existing = None
    if existing is not None:
        return existing.name
    if _windows_short_sandbox_required(resolved, cleaned, config):
        digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:20]
        return f"sw_{digest}"
    return cleaned


def project_wiki_slug(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(name or "").strip()).strip("-").lower()
    return cleaned[:64] or "project"


def _tail(text: str, limit: int = _STDIO_TAIL_LIMIT) -> str:
    value = str(text or "")
    return value if len(value) <= limit else value[-limit:]


@dataclass(frozen=True)
class StoryAtomRunResult:
    ok: bool
    returncode: int
    phases: tuple[str, ...]
    sandbox_dir: Path
    project_id: str
    stdout_tail: str = ""
    stderr_tail: str = ""
    wiki_pdf: Path | None = None


def intake_complete(sandbox_dir: Path | str) -> bool:
    root = Path(sandbox_dir)
    return path_is_file(root / "source" / "grid.json") or path_is_file(root / "source" / "source_grid.json")


def _outline_artifacts_present(sandbox_dir: Path | str) -> bool:
    root = Path(sandbox_dir)
    return path_is_file(root / "store.db") or path_is_file(root / "graph" / "project_graph.json")


def _stopped_inside_stage1(sandbox: Path) -> bool:
    """True when Story Atom's last run ended failed, cancelled or timed out on a Stage 1 wave."""
    try:
        status = json.loads(path_read_text(sandbox / "status.json"))
    except (OSError, ValueError, TypeError):
        return False
    if not isinstance(status, dict):
        return False
    state = str(status.get("status") or "").strip().lower()
    phase = str(status.get("phase") or "").strip()
    return state in {"failed", "cancelled", "timed_out"} and phase in STAGE1_WAVES


def stage1_complete(sandbox_dir: Path | str, scope: str | None = None) -> bool:
    """True when the outline CID contract is present, not merely a graph file.

    File existence is not graphing-done. The outline owes chronology, cast,
    and locations. See ``pipeline.storyatom.readiness.outline_shape``.
    """
    from pipeline.storyatom.readiness import inspect_sandbox

    root = Path(sandbox_dir)
    from pipeline.storyatom.authoring_checkpoint import source_repair_frontier
    if source_repair_frontier(root, STAGE1_WAVES, scope):
        return False
    # The outline minimum (chr/cast/loc) can exist while a later Stage 1 wave failed —
    # 3.5 hitting a CLI input limit left the CHR handoff empty and every retry
    # "resumed from a complete checkpoint". A run that stopped inside Stage 1 is not complete.
    if _stopped_inside_stage1(root):
        return False
    outline = inspect_sandbox(root, scope or "").outline
    if outline.complete:
        return True
    if any(issue.startswith("authoring_incomplete@") for issue in outline.issues):
        return False
    # Character-free stories are valid. Require authored evidence that the
    # cast agent actually ran successfully and deliberately wrote no cast;
    # this keeps an accidental missing cast from being mistaken for success.
    if set(outline.missing) != {"cast_"}:
        return False
    try:
        report = json.loads(path_read_text(root / "run_report.json"))
    except (OSError, ValueError, TypeError):
        return False
    for wave in report.get("waves") or []:
        for agent in wave.get("agents") or []:
            if str(agent.get("agent") or "") != "cast_agent":
                continue
            return int(agent.get("calls") or 0) > 0 and not (agent.get("problems") or [])
    return False


def store_checkpoint_complete(sandbox_dir: Path | str) -> bool:
    path = Path(sandbox_dir) / "store.db"
    try:
        return path_is_file(path) and path_for_io(path).stat().st_size > 0
    except OSError:
        return False


def _stage3_package_complete(sandbox_dir: Path | str, scope: str) -> bool:
    from pipeline.storyatom.readiness import inspect_sandbox

    return inspect_sandbox(sandbox_dir, scope).script.complete


def _require_stage3_comic_package(sandbox_dir: Path | str) -> None:
    """Stop at script authoring if its page contract cannot fund production."""
    from pipeline.storyatom.packages.reader import discover_handoff_paths, load_manifest

    paths = discover_handoff_paths(sandbox_dir, scope="comic", include_cast_checkpoint=False)
    if not paths:
        raise StoryAtomStageError("storyatom_package_incomplete: comic script has no generation-package handoff")
    manifest = load_manifest(paths[0])
    gaps = [gap for gap in manifest.gaps if str(gap.get("kind") or "").startswith("page_")]
    if gaps:
        first = gaps[0]
        raise StoryAtomStageError(
            "storyatom_package_incomplete: comic script has "
            f"{len(gaps)} page handoff gap(s); first "
            f"{first.get('kind') or 'unknown'}@{first.get('where') or '?'}"
        )


def stage3_complete(sandbox_dir: Path | str, storyatom_scope: str = "") -> bool:
    from pipeline.storyatom.readiness import inspect_sandbox

    return inspect_sandbox(sandbox_dir, storyatom_scope).script.complete


def stage4_complete(sandbox_dir: Path | str, storyatom_scope: str = "") -> bool:
    from pipeline.storyatom.readiness import inspect_sandbox

    return inspect_sandbox(sandbox_dir, storyatom_scope).pictures.complete


def _stage4_handoff_complete(sandbox_dir: Path | str, storyatom_scope: str) -> bool:
    """Whether the executable handoff contains every authored picture.

    Picture/image nodes can be durable in Store before wave-8's package file is
    rewritten.  Treating those nodes as package readiness leaves the following
    frame job with an empty executable set even though authoring succeeded.
    """
    from pipeline.storyatom.packages.reader import discover_handoff_paths, load_manifest
    from pipeline.storyatom.readiness import inspect_sandbox, normalize_scope

    root = Path(sandbox_dir)
    readiness = inspect_sandbox(root, storyatom_scope)
    normalized_scope = normalize_scope(storyatom_scope)
    # Comics author an image leaf per panel, but their paid/executable package
    # unit is the page. Comparing panel count to ``comic_page`` package count
    # makes a valid multi-panel issue fail immediately after stage 4 has
    # durably authored and packaged it.
    expected_key = "pages" if normalized_scope == "comic" else "pictures"
    expected = int(
        (readiness.counts if normalized_scope == "comic" else readiness.pictures.observed)
        .get(expected_key)
        or 0
    )
    if expected < 1:
        return False
    paths = discover_handoff_paths(root, scope=storyatom_scope)
    if not paths:
        return False
    try:
        manifest = load_manifest(paths[0])
    except Exception:
        return False
    kind = "comic_page" if normalized_scope == "comic" else "frame"
    packaged = sum(
        1 for item in manifest.packages if str(item.get("package_kind") or "") == kind
    )
    return packaged == expected


def _current_video_v2_clips(
    project_dir: Path | str,
    engine: "StoryAtomEngine | None" = None,
    *,
    allow_incomplete: bool = False,
) -> tuple[Any, ...]:
    """Current Video v2 clip records, or empty when the handoff is not that lane."""
    from pipeline.storyatom.packages import (
        FRESHNESS_CURRENT,
        LANE_VIDEO_V2_PACKAGE,
        resolve_package_authority,
    )

    current = current_authoring_revision(project_dir, engine=engine)
    authority = resolve_package_authority(
        project_dir,
        current_authoring_revision=current,
        allow_incomplete=allow_incomplete,
    )
    if authority.registry is None:
        return ()
    if authority.lane != LANE_VIDEO_V2_PACKAGE:
        return ()
    if authority.registry.freshness != FRESHNESS_CURRENT:
        return ()
    return authority.registry.of_kind("clip")


def _video_v2_contract_status(
    project_dir: Path | str,
    engine: "StoryAtomEngine | None" = None,
    *,
    require_provider_ready: bool,
) -> tuple[bool, tuple[Any, ...]]:
    """Validate the exact ordered one-frame/one-clip Video v2 handoff.

    Story Atom's current contract authors one clip for every approved frame.
    Looking only at emitted clips lets an interrupted 11/24 package set certify
    itself complete and permanently skips waves 9--11 on every retry.
    """
    from pipeline.storyatom.packages import (
        FRESHNESS_CURRENT,
        LANE_VIDEO_V2_PACKAGE,
        resolve_package_authority,
    )

    current = current_authoring_revision(project_dir, engine=engine)
    authority = resolve_package_authority(
        project_dir,
        current_authoring_revision=current,
        allow_incomplete=True,
    )
    registry = authority.registry
    if (
        registry is None
        or authority.lane != LANE_VIDEO_V2_PACKAGE
        or registry.freshness != FRESHNESS_CURRENT
    ):
        return False, ()
    frames = registry.of_kind("frame")
    clips = tuple(registry.clips_in_order())
    if not frames or not clips or len(frames) != len(clips):
        return False, clips
    ordered_frames = sorted(
        frames,
        key=lambda record: (
            str(record.package.get("container_id") or ""),
            record.sequence is None,
            record.sequence if record.sequence is not None else 0,
            record.identity,
        ),
    )
    expected_ids = [
        str(record.package.get("frame_id") or record.identity).strip()
        for record in ordered_frames
    ]
    consumed_ids: list[str] = []
    for record in clips:
        package = record.package
        consumed = package.get("frames_consumed")
        duration = package.get("duration_s")
        if (
            not _is_video_v2_clip(record)
            or not isinstance(consumed, list)
            or len(consumed) != 1
            or not isinstance(consumed[0], str)
            or not consumed[0].strip()
            or isinstance(duration, bool)
            or not isinstance(duration, (int, float))
            or not 2 <= float(duration) <= 10
            or (require_provider_ready and not record.provider_ready)
        ):
            return False, clips
        consumed_ids.append(consumed[0].strip())
    return consumed_ids == expected_ids and len(set(consumed_ids)) == len(consumed_ids), clips


def _is_video_v2_clip(record: Any) -> bool:
    package = record.package if hasattr(record, "package") else {}
    return str(package.get("schema") or "") == "storyatom.video_generation.v2"


def stage_video_authored(
    project_dir: Path | str,
    engine: "StoryAtomEngine | None" = None,
) -> bool:
    """True when video agents packaged current Video v2 clips.

    ``video_generation`` is one gate with two sets: waves 9-11 finish here,
    then clip production renders the ready siblings. A leftover
    ``provider_ready=false`` clip must not hide that the agents already
    finished.
    """
    try:
        complete, _clips = _video_v2_contract_status(
            project_dir,
            engine,
            require_provider_ready=False,
        )
    except Exception:
        return False
    return complete


def stage_video_complete(
    project_dir: Path | str,
    engine: "StoryAtomEngine | None" = None,
) -> bool:
    """True only when every current clip is provider-ready Video v2."""
    try:
        complete, _clips = _video_v2_contract_status(
            project_dir,
            engine,
            require_provider_ready=True,
        )
    except Exception:
        return False
    return complete


def _video_agents_complete_line(
    project_dir: Path | str,
    engine: "StoryAtomEngine | None" = None,
) -> str:
    try:
        clips = _current_video_v2_clips(
            project_dir, engine=engine, allow_incomplete=True
        )
    except Exception:
        clips = ()
    v2 = [record for record in clips if _is_video_v2_clip(record)]
    ready = sum(1 for record in v2 if record.provider_ready)
    return (
        f"VIDEO_AGENTS_COMPLETE clips={len(v2)} ready={ready} "
        f"waiting={len(v2) - ready}"
    )


def stage4_package_complete(sandbox_dir: Path | str) -> bool:
    root = Path(sandbox_dir)
    if (root / "graph" / "video_prompts.json").is_file():
        return True
    if (root / "package" / "media_index.json").is_file():
        return True
    graph_path = root / "graph" / "project_graph.json"
    if graph_path.is_file():
        try:
            text = graph_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        if any(token in text for token in ('"image_', '"video_', '"sound_', '"panel_')):
            return True
    return (root / "store.db").is_file() and graph_path.is_file()


def _authoring_progress_stamp(sandbox_dir: Path | None) -> int:
    """Newest agent/eval artifact mtime. Heartbeat stdout is not progress."""
    if sandbox_dir is None or not sandbox_dir.is_dir():
        return 0
    newest = 0
    for folder, pattern in (
        (sandbox_dir / "agents", "*.json"),
        (sandbox_dir / "eval", "wave_*.json"),
    ):
        if not folder.is_dir():
            continue
        for path in folder.rglob(pattern):
            try:
                newest = max(newest, path.stat().st_mtime_ns)
            except OSError:
                continue
    return newest


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def mark_sandbox_status_terminal(
    sandbox_dir: Path | str,
    *,
    error: str,
    status: str = "failed",
) -> dict[str, Any]:
    """Move Story Atom ``status.json`` off ``running`` after a Wire-side kill.

    SIGKILL from the subprocess watchdog never reaches the vendor
    ``except BaseException`` that would have written ``status=failed``.
    """
    root = Path(sandbox_dir)
    path = root / "status.json"
    current: dict[str, Any] = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                current = loaded
        except (OSError, UnicodeError, json.JSONDecodeError):
            current = {}
    existing = str(current.get("status") or "").strip().lower()
    if existing in _TERMINAL_SANDBOX_STATUSES:
        return current
    current["status"] = status
    current["error"] = str(error or "")[:1000]
    current["updated_at"] = datetime.now(timezone.utc).isoformat()
    _atomic_write_json(path, current)
    logger.info(
        "storyatom_status_marked_terminal sandbox=%s status=%s",
        root,
        status,
    )
    return current


def _persist_timeout_run_artifacts(
    sandbox_dir: Path,
    *,
    error: str,
    project_id: str,
) -> None:
    """Durable usage + status writes the vendor cannot make after SIGKILL."""
    mark_sandbox_status_terminal(sandbox_dir, error=error)
    try:
        from pipeline.storyatom.observability import persist_reconciled_usage_at

        persist_reconciled_usage_at(sandbox_dir, project_id=project_id)
    except Exception:  # noqa: BLE001 - timeout result must still return
        logger.warning(
            "storyatom_timeout_usage_persist_failed sandbox=%s",
            sandbox_dir,
            exc_info=True,
        )


def _spawn_streaming(
    command: Sequence[str],
    *,
    cwd: str,
    env: dict[str, str],
    timeout: float,
    progress_dir: Path | None = None,
) -> tuple[int, str, str]:
    process = subprocess.Popen(
        list(command), cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
    )
    captured: dict[str, list[str]] = {"stdout": [], "stderr": []}
    last_output_at = time.monotonic()
    output_lock = threading.Lock()
    heartbeat_stop = threading.Event()

    def drain(stream: IO[str] | None, name: str, sink: IO[str]) -> None:
        nonlocal last_output_at
        if stream is None:
            return
        try:
            for line in stream:
                with output_lock:
                    last_output_at = time.monotonic()
                kept = captured[name]
                kept.append(line)
                if len(kept) > _STREAM_TAIL_LINES:
                    del kept[: len(kept) - _STREAM_TAIL_LINES]
                with suppress(Exception):
                    sink.write(line if line.endswith("\n") else f"{line}\n")
                    sink.flush()
        finally:
            with suppress(Exception):
                stream.close()

    def heartbeat() -> None:
        """Publish child-process liveness while the vendor is silent.

        This marker intentionally keeps the database lease fresh.  The worker
        normalizes its volatile elapsed detail when evaluating *semantic*
        progress, so liveness cannot conceal a graph/provider stall.
        """
        started = time.monotonic()
        while not heartbeat_stop.wait(30):
            if process.poll() is not None:
                return
            with output_lock:
                idle = time.monotonic() - last_output_at
            if idle < 30:
                continue
            elapsed = int(time.monotonic() - started)
            marker = (
                f"[ACTIVITY] kind=storyatom id=vendor action=running "
                f"detail=elapsed_{elapsed}s\n"
            )
            with output_lock:
                kept = captured["stdout"]
                kept.append(marker)
                if len(kept) > _STREAM_TAIL_LINES:
                    del kept[: len(kept) - _STREAM_TAIL_LINES]
            with suppress(Exception):
                sys.stdout.write(marker)
                sys.stdout.flush()

    pumps = [
        threading.Thread(target=drain, args=(process.stdout, "stdout", sys.stdout), name="storyatom-stdout", daemon=True),
        threading.Thread(target=drain, args=(process.stderr, "stderr", sys.stderr), name="storyatom-stderr", daemon=True),
        threading.Thread(target=heartbeat, name="storyatom-heartbeat", daemon=True),
    ]
    for pump in pumps:
        pump.start()
    progress_stamp = _authoring_progress_stamp(progress_dir)
    deadline = time.monotonic() + float(timeout)
    returncode: int | None = None
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(list(command), timeout)
            slice_s = min(max(remaining, 0.05), _SPAWN_PROGRESS_SLICE_SECONDS)
            try:
                returncode = process.wait(timeout=slice_s)
                break
            except subprocess.TimeoutExpired:
                current = _authoring_progress_stamp(progress_dir)
                if current > progress_stamp:
                    progress_stamp = current
                    deadline = time.monotonic() + float(timeout)
                    logger.info(
                        "storyatom subprocess idle deadline reset after authoring progress"
                    )
    except subprocess.TimeoutExpired:
        process.kill()
        with suppress(Exception):
            process.wait(timeout=10)
        heartbeat_stop.set()
        for pump in pumps:
            pump.join(timeout=5)
        raise subprocess.TimeoutExpired(list(command), timeout, output="".join(captured["stdout"]), stderr="".join(captured["stderr"])) from None
    heartbeat_stop.set()
    for pump in pumps:
        pump.join(timeout=30)
    return int(returncode or 0), "".join(captured["stdout"]), "".join(captured["stderr"])


class StoryAtomEngine(ABC):
    @abstractmethod
    def intake(self, *, sandbox_root: Path, project_id: str, name: str, files: Sequence[Path], freedom: str = "", scope: str = "", frame_budget: int | None = None, expand_prompt: bool = False) -> StoryAtomRunResult:
        pass

    @abstractmethod
    def run_waves(self, *, sandbox_root: Path, project_id: str, waves: Sequence[str], frame_budget: int | None = None, scope: str | None = None) -> StoryAtomRunResult:
        pass

    def run_phases(self, *, sandbox_root: Path, project_id: str, phases: Sequence[str], frame_budget: int | None = None, scope: str | None = None) -> StoryAtomRunResult:
        return self.run_waves(sandbox_root=sandbox_root, project_id=project_id, waves=phases, frame_budget=frame_budget, scope=scope)

    @abstractmethod
    def package(self, *, sandbox_root: Path, project_id: str, scope: str | None = None) -> StoryAtomRunResult:
        pass

    def apply_patchset(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        ask_id: str,
        approved_by: str,
    ) -> StoryAtomRunResult:
        """Write one approved patch set into the store (``storyatom apply``).

        ADR-010: a Morpheus story edit is a patch set under ``asks/``; the
        vendor writes it into ``store.db``, locks the field and marks the
        dependents stale. Engines that cannot reach a store say so.
        """
        raise StoryAtomError(f"{type(self).__name__} cannot apply patch sets")

    def drain_story_asks(self, *, sandbox_root: Path, project_id: str) -> list[dict[str, Any]]:
        """Apply every pending Morpheus ask before a wave runs (ADR-010).

        Called by ``run_waves`` implementations. Fail-open: a broken ask is
        logged and left pending; the wave still runs.
        """
        from pipeline.storyatom.story_patch import drain_pending_asks

        try:
            return drain_pending_asks(self, sandbox_root=sandbox_root, project_id=project_id)
        except Exception:  # noqa: BLE001 - never park a wave on the proposal ledger
            logger.warning("story_asks_drain_failed project=%s", project_id, exc_info=True)
            return []

    def current_authoring_revision(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        scope: str = "",
    ) -> str:
        """Return the package fingerprint of current agent-authored Store truth.

        ``authoring_revision`` is retained as the wire/API field name for
        compatibility. Determinism applies only to fingerprint packaging, not
        to any creative field, node, relationship, order, or decision.
        """
        raise StoryAtomRevisionError(
            f"{type(self).__name__} does not expose a Story Atom package fingerprint"
        )


class SubprocessStoryAtomEngine(StoryAtomEngine):
    def __init__(self, *, app_dir: Path | None = None, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS, model_selection: dict[str, Any] | None = None, run_id: str | None = None) -> None:
        self.app_dir = Path(app_dir).resolve() if app_dir is not None else None
        self.timeout_seconds = float(timeout_seconds)
        if model_selection is None:
            try:
                from core.local_workspace_registry import DEFAULT_DATABASE, get_global_model_config
                db_path = Path(os.environ.get("MORPHEUS_LOCAL_WORKSPACE_DB") or DEFAULT_DATABASE)
                if db_path.is_file():
                    model_selection = get_global_model_config(db_path) or {}
            except Exception:
                model_selection = {}
        self.model_selection = dict(model_selection or {})
        self.run_id = run_id or ""

    def vendor_dir(self) -> Path:
        vendor = story_atom_dir(self.app_dir)
        package_init = vendor / "storyatom" / "__init__.py"
        if not package_init.is_file():
            hint = "the story_atom skill engine is missing from this checkout" if not submodule_initialized(vendor) else "storyatom package directory is incomplete"
            raise StoryAtomUnavailableError(f"the Story Atom engine is not at {vendor}; {hint}")
        return vendor

    def _invoke(self, args: Sequence[str], *, sandbox_root: Path, project_id: str, phases: Sequence[str] = ()) -> StoryAtomRunResult:
        vendor = self.vendor_dir()
        sandbox = Path(sandbox_root).resolve()
        sandbox.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        # Keep the returned/monitored path in its ordinary Morpheus spelling,
        # but transport the sandbox through the Windows extended-length
        # namespace so the unmodified vendor can safely resolve deep files.
        env["STORYATOM_SANDBOX_ROOT"] = storyatom_runtime_sandbox_root(sandbox)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        # One shared local/cloud operating default; preserve explicit settings.
        env.setdefault("OPENAI_REQUEST_TIMEOUT_SECONDS", str(DEFAULT_SOL_REQUEST_TIMEOUT_SECONDS))
        # Story Atom reads DEEPSEEK_API. Local .env.local commonly stores
        # DEEPSEEK_API_KEY. Forward the alias so waves 5-6 can run.
        if not str(env.get("DEEPSEEK_API") or "").strip():
            alias = str(env.get("DEEPSEEK_API_KEY") or env.get("DEEPSEEK_API_TOKEN") or "").strip()
            if alias:
                env["DEEPSEEK_API"] = alias
        # The explicit local entrypoint selects the local SQLite submission
        # journal; hosted workers retain their fenced host journal.
        root = Path(__file__).resolve().parents[2]
        env['PYTHONPATH'] = os.pathsep.join([str(root), str(vendor), env.get('PYTHONPATH', '')])
        gateway = None
        if phases and self.model_selection:
            from pipeline.llm.storyatom_cli_gateway import StoryAtomCLIGateway
            gateway = StoryAtomCLIGateway(
                provider_id=str(self.model_selection["providerId"]),
                model_id=str(self.model_selection["modelId"]),
                reasoning_effort=str(self.model_selection["reasoningEffort"]),
                run_id=self.run_id,
                config_revision=int(self.model_selection.get("configRevision", 0)),
                selection_source=str(self.model_selection.get("selectionSource", "global_config")),
                configured_selection=self.model_selection.get("configuredSelection"),
                working_directory=str(Path(sandbox_root).resolve().parent),
            ).start()
            env["STORYATOM_LOCAL_CLI_PROVIDER"] = str(self.model_selection["providerId"])
            env["STORYATOM_LOCAL_CLI_MODEL"] = str(self.model_selection["modelId"])
            env["STORYATOM_LOCAL_CLI_REASONING_EFFORT"] = str(self.model_selection["reasoningEffort"])
            env["STORYATOM_LOCAL_CLI_BASE_URL"] = gateway.base_url
            env["STORYATOM_LOCAL_CLI_TOKEN"] = gateway.token
            # Route every Story Atom tier to the loopback adapter and remove
            # provider keys so a missing or failed CLI can never fall through.
            for key in ("XAI_API_KEY", "DEEPSEEK_API", "DEEPSEEK_API_KEY", "OPENAI_API", "OPENAI_API_KEY"):
                env.pop(key, None)
            for key in ("XAI_BASE_URL", "DEEPSEEK_BASE_URL", "OPENAI_BASE_URL"):
                env[key] = gateway.base_url
            env["XAI_API_KEY"] = env["DEEPSEEK_API"] = env["OPENAI_API"] = gateway.token
        env["MORPHEUSWIRE_STORYATOM_PROVIDER_ID"] = str(self.model_selection.get("providerId") or "")
        env["MORPHEUSWIRE_STORYATOM_MODEL_ID"] = str(self.model_selection.get("modelId") or "")
        command = [sys.executable, "-m", "pipeline.storyatom.local_cli", *[str(item) for item in args]]
        logger.info(
            "storyatom subprocess: %s (cwd=%s, sandbox env key STORYATOM_SANDBOX_ROOT, provider keys forwarded by name: XAI_API_KEY=%s DEEPSEEK_API=%s)",
            " ".join(command[:4]), vendor,
            "set" if env.get("XAI_API_KEY") else "missing",
            "set" if env.get("DEEPSEEK_API") else "missing",
        )
        started_at_ns = time.time_ns()
        sandbox_dir = sandbox / project_id
        try:
            returncode, out_text, err_text = _spawn_streaming(
                command,
                cwd=str(vendor),
                env=env,
                timeout=self.timeout_seconds,
                progress_dir=sandbox_dir,
            )
        except subprocess.TimeoutExpired as exc:
            def _timeout_text(value: object) -> str:
                if isinstance(value, bytes):
                    return value.decode("utf-8", errors="replace")
                return str(value or "")

            out_text = _timeout_text(exc.output)
            err_text = _timeout_text(exc.stderr)
            timeout_marker = (
                "STORYATOM_SUBPROCESS_TIMEOUT "
                f"timeout_seconds={self.timeout_seconds:g} retryable=true"
            )
            err_text = f"{err_text.rstrip()}\n{timeout_marker}".lstrip()
            logger.error(
                "storyatom subprocess exceeded timeout_seconds=%s; "
                "returning a retryable checkpoint result",
                self.timeout_seconds,
            )
            _write_retry_checkpoint(
                sandbox_dir,
                phases,
                started_at_ns=started_at_ns,
            )
            _persist_timeout_run_artifacts(
                sandbox_dir,
                error=timeout_marker,
                project_id=project_id,
            )
            returncode = 124
        finally:
            if gateway is not None:
                gateway.close()
        return StoryAtomRunResult(
            ok=returncode == 0, returncode=returncode, phases=tuple(phases),
            sandbox_dir=sandbox / project_id, project_id=project_id,
            stdout_tail=_tail(out_text), stderr_tail=_tail(err_text),
        )

    def intake(self, *, sandbox_root: Path, project_id: str, name: str, files: Sequence[Path], freedom: str = "", scope: str = "", frame_budget: int | None = None, expand_prompt: bool = False) -> StoryAtomRunResult:
        args: list[str] = ["intake", *[str(Path(item).resolve()) for item in files], "--name", name, "--project-id", project_id]
        if freedom:
            args += ["--freedom", freedom]
        if scope:
            args += ["--scope", scope]
        if frame_budget is not None and int(frame_budget) > 0:
            args += ["--frame-budget", str(int(frame_budget))]
        if expand_prompt:
            args += ["--expand-prompt"]
        return self._invoke(args, sandbox_root=sandbox_root, project_id=project_id)

    def run_waves(self, *, sandbox_root: Path, project_id: str, waves: Sequence[str], frame_budget: int | None = None, scope: str | None = None) -> StoryAtomRunResult:
        # Pending Morpheus story edits go into the store first, so this wave
        # builds from the user's version of the story (ADR-010).
        self.drain_story_asks(sandbox_root=Path(sandbox_root), project_id=project_id)
        args = [
            "run", "--project", project_id, "--waves", *[str(w) for w in waves],
            "--gate", "none",
        ]
        if scope:
            args += ["--scope", str(scope)]
        if frame_budget is not None and int(frame_budget) > 0:
            args += ["--frame-budget", str(int(frame_budget))]
        return self._invoke(args, sandbox_root=sandbox_root, project_id=project_id, phases=waves)

    def apply_patchset(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        ask_id: str,
        approved_by: str,
    ) -> StoryAtomRunResult:
        args = ["apply", "--project", project_id, "--patchset", str(ask_id), "--by", str(approved_by or "morpheus")]
        return self._invoke(args, sandbox_root=sandbox_root, project_id=project_id, phases=("apply",))

    def package(self, *, sandbox_root: Path, project_id: str, scope: str | None = None) -> StoryAtomRunResult:
        args = ["package", "--project", project_id]
        if scope:
            args += ["--scope", str(scope)]
        result = self._invoke(args, sandbox_root=sandbox_root, project_id=project_id, phases=("package",))
        wiki = result.sandbox_dir / "wiki" / "project_wiki.pdf"
        if result.ok and wiki.is_file():
            result = replace(result, wiki_pdf=wiki)
        return result

    def current_authoring_revision(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        scope: str = "",
    ) -> str:
        args = ["revision", "--project", project_id]
        if scope:
            args += ["--scope", scope]
        args.append("--json")
        result = self._invoke(
            args,
            sandbox_root=sandbox_root,
            project_id=project_id,
            phases=("revision",),
        )
        if not result.ok:
            raise StoryAtomRevisionError(
                "Story Atom package-fingerprint query failed: "
                + (result.stderr_tail or result.stdout_tail or "no vendor detail")
            )
        for line in reversed(result.stdout_tail.splitlines()):
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            format_name = str(payload.get("format") or "").strip()
            if format_name == PACKAGE_FINGERPRINT_FORMAT:
                revision = str(payload.get("package_fingerprint") or "").strip()
            elif format_name == AUTHORING_REVISION_FORMAT:
                revision = str(payload.get("authoring_revision") or "").strip()
            else:
                continue
            if revision:
                return revision
        raise StoryAtomRevisionError(
            "Story Atom revision query returned no "
            f"{PACKAGE_FINGERPRINT_FORMAT} package_fingerprint"
        )


def current_authoring_revision(
    project_dir: Path | str,
    engine: StoryAtomEngine | None = None,
    *,
    scope: str | None = None,
    expected_authoring_revision: str | None = None,
) -> str:
    """Read the current agent-truth package fingerprint through Store authority.

    The returned wire field is still named ``authoring_revision``. It fences a
    package/worker attempt to the exact facts agents emitted; it never claims
    that authoring itself was calculated or deterministic.
    """
    root = Path(project_dir).resolve()
    expected = str(expected_authoring_revision or "").strip()
    # Packaged bytes are the fence. Never recompute a second hash via
    # ``storyatom revision`` when a handoff (file revision or derived
    # fingerprint) already names the contract. Web-pod CLI hashes drifted
    # from worker Store hashes and blocked paid media.
    if engine is None:
        try:
            from pipeline.storyatom.consumption import resolve_presentation_revision

            packaged, _source, _available = resolve_presentation_revision(root)
        except Exception:
            packaged = ""
        if packaged:
            if not expected or packaged == expected:
                return packaged
    config = read_onboarding_config(root)
    selected = engine or SubprocessStoryAtomEngine()
    pscope = project_scope(root, config) if scope is None else scope
    sb_root = sandbox_root(root)
    sa_id = storyatom_project_id(root, config)

    revision = str(
        selected.current_authoring_revision(
            sandbox_root=sb_root,
            project_id=sa_id,
            scope=pscope,
        ) or ""
    ).strip()

    if expected and revision == expected:
        return revision

    # If an expected revision was specified and does not match the scoped revision,
    # verify whether the unscoped Store fingerprint matches expected. This reconciles
    # Stage-1/Outline publications (stamped against the root Store) with downstream
    # scoped phases (e.g. film/feature-length).
    if expected and revision != expected and pscope:
        try:
            unscoped_revision = str(
                selected.current_authoring_revision(
                    sandbox_root=sb_root,
                    project_id=sa_id,
                    scope="",
                ) or ""
            ).strip()
            if unscoped_revision == expected:
                return unscoped_revision
        except Exception:
            pass

    if not revision:
        raise StoryAtomRevisionError("Story Atom returned an empty package fingerprint")
    return revision


def select_intake_files(project_dir: Path | str, *, checkpoint: Path | None = None) -> list[Path]:
    from pipeline.storyatom.sources import IMAGE_SOURCE_SUFFIXES, strip_sandbox_image_assets

    root = Path(project_dir).resolve()
    strip_sandbox_image_assets(root)
    source_dir = root / "source_files"
    config = read_onboarding_config(root)
    selected: list[Path] = []
    seen: set[Path] = set()

    def _add(candidate: Path) -> None:
        suffix = candidate.suffix.lower()
        if (
            not candidate.is_file()
            or candidate.name in INTERNAL_SOURCE_NAMES
            or suffix not in SUPPORTED_SOURCE_SUFFIXES
            or suffix in IMAGE_SOURCE_SUFFIXES
        ):
            return
        resolved = candidate.resolve()
        if resolved in seen:
            return
        seen.add(resolved)
        selected.append(resolved)

    for relative in config.get("sourceFiles") or []:
        rel = str(relative or "").strip()
        if not rel:
            continue
        candidate = root / rel
        if not candidate.is_file():
            candidate = source_dir / Path(rel).name
        _add(candidate)
    _add(source_dir / "pitch.md")
    if not selected and source_dir.is_dir():
        for candidate in sorted(source_dir.iterdir()):
            if candidate.is_file():
                _add(candidate)
    from pipeline.source_authority import source_authority_report, require_unique_source_authority, require_checkpoint_source_authority

    report = (require_checkpoint_source_authority(root, checkpoint, selected)
              if checkpoint is not None else source_authority_report(root, selected))
    require_unique_source_authority(report)
    logger.info("storyatom_source_authority %s", json.dumps(report, sort_keys=True))
    authoritative = set(report["canonical_documents"])
    return [path for path in selected if path.relative_to(root).as_posix() in authoritative]


def wrap_bags_unpaid(result: StoryAtomRunResult) -> bool:
    """True when Story Atom declared places and refused them for missing wraps."""
    text = f"{result.stderr_tail or ''}\n{result.stdout_tail or ''}".lower()
    if "node refused" not in text:
        return False
    return any(
        marker in text
        for marker in (
            "require radial",
            "require orbital",
            "has_interior and entered require",
            "has_exterior true requires orbital",
        )
    )


def _waves_from(waves: Sequence[str], start: str) -> tuple[str, ...]:
    try:
        floor = float(start)
    except ValueError:
        return tuple(str(wave) for wave in waves)
    return tuple(str(wave) for wave in waves if float(wave) >= floor)


def _retry_checkpoint_path(sandbox_dir: Path) -> Path:
    return sandbox_dir / _RETRY_CHECKPOINT_NAME


def _execution_frontier_path(sandbox_dir: Path) -> Path:
    return sandbox_dir / _EXECUTION_FRONTIER_NAME


def _write_execution_frontier(
    sandbox_dir: Path,
    *,
    project_id: str,
    wave_plan: Sequence[str],
    requested_waves: Sequence[str],
) -> None:
    """Atomically record the exact paid execution boundary before dispatch.

    The retry marker describes what remains after an interrupted attempt.  This
    receipt describes what *this* process is authorized to execute.  Keeping
    both makes the handoff auditable and lets billing reject calls from waves
    behind the restored frontier even if a stale container or malformed CLI
    invocation attempts to replay them.
    """
    sandbox_dir.mkdir(parents=True, exist_ok=True)
    path = _execution_frontier_path(sandbox_dir)
    temporary = path.with_suffix(".tmp")
    requested = [str(wave) for wave in requested_waves]
    plan = [str(wave) for wave in wave_plan]
    temporary.write_text(
        json.dumps(
            {
                "format": "morpheuswire.storyatom_execution_frontier.v1",
                "projectId": str(project_id),
                "wavePlan": plan,
                "requestedWaves": requested,
                "firstWave": requested[0] if requested else None,
                "correlationId": str(
                    os.getenv("MORPHEUSWIRE_CORRELATION_ID")
                    or os.getenv("MORPHEUSWIRE_REQUEST_ID")
                    or ""
                ),
                "writtenAt": datetime.now(timezone.utc).isoformat(),
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    temporary.replace(path)


def execution_frontier_waves(
    sandbox_dir: Path,
    *,
    expected_project_id: str | None = None,
) -> tuple[str, ...] | None:
    """Return the exact wave suffix authorized for the current invocation.

    ``None`` means the receipt is missing or invalid.  Callers must distinguish
    that from a valid empty suffix so a damaged receipt cannot silently turn
    into either a full-plan replay or a zero-billing success.
    """
    try:
        payload = json.loads(
            _execution_frontier_path(sandbox_dir).read_text(encoding="utf-8")
        )
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("format") != "morpheuswire.storyatom_execution_frontier.v1":
        return None
    if expected_project_id is not None and str(payload.get("projectId") or "") != str(
        expected_project_id
    ):
        return None
    return tuple(str(wave) for wave in payload.get("requestedWaves") or ())


def execution_frontier_plan_waves(
    sandbox_dir: Path,
    *,
    expected_project_id: str | None = None,
) -> tuple[str, ...] | None:
    """Return the receipted logical wave plan for settlement authorization.

    ``requestedWaves`` is the subprocess execution suffix.  Billing settlement
    operates over the cumulative logical stage, so a timeout retry must also
    accept completed prefix calls named by the signed/durable ``wavePlan``.
    """
    try:
        payload = json.loads(
            _execution_frontier_path(sandbox_dir).read_text(encoding="utf-8")
        )
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("format") != "morpheuswire.storyatom_execution_frontier.v1":
        return None
    if expected_project_id is not None and str(payload.get("projectId") or "") != str(
        expected_project_id
    ):
        return None
    plan = tuple(str(wave) for wave in payload.get("wavePlan") or ())
    requested = tuple(str(wave) for wave in payload.get("requestedWaves") or ())
    if not plan or not any(plan[index:] == requested for index in range(len(plan) + 1)):
        return None
    return plan


def _checkpointed_waves(sandbox_dir: Path, waves: Sequence[str]) -> tuple[str, ...]:
    """Return only the unfinished suffix recorded by a timed-out subprocess."""
    ordered = tuple(str(wave) for wave in waves)
    try:
        payload = json.loads(
            _retry_checkpoint_path(sandbox_dir).read_text(encoding="utf-8")
        )
    except (OSError, ValueError, TypeError):
        return ordered
    marker_plan = tuple(str(item) for item in payload.get("wavePlan") or ())
    remaining = tuple(str(item) for item in payload.get("remainingWaves") or ())
    remaining_is_suffix = any(
        ordered[index:] == remaining for index in range(len(ordered))
    )
    # The subprocess receives only the requested suffix. If that narrowed run
    # times out again, its v1 writer necessarily records the suffix as both the
    # wave plan and the remaining frontier. Accept that self-consistent form,
    # but only when it is also an exact suffix of the canonical caller plan.
    marker_is_canonical_or_narrowed = marker_plan in (ordered, remaining)
    if remaining_is_suffix and marker_is_canonical_or_narrowed:
        return remaining
    return ordered


def _write_retry_checkpoint(
    sandbox_dir: Path,
    waves: Sequence[str],
    *,
    started_at_ns: int,
) -> None:
    """Persist the first unfinished wave using fresh per-wave evaluations."""
    ordered = tuple(str(wave) for wave in waves)
    if len(ordered) < 2:
        return
    completed_index = -1
    for index, wave in enumerate(ordered):
        evaluation = sandbox_dir / "eval" / f"wave_{wave}.json"
        try:
            fresh = evaluation.stat().st_mtime_ns >= started_at_ns
        except OSError:
            fresh = False
        if not fresh:
            break
        completed_index = index
    remaining = ordered[completed_index + 1 :]
    if not remaining:
        return
    path = _retry_checkpoint_path(sandbox_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(
            {
                "format": "morpheuswire.storyatom_retry_checkpoint.v1",
                "wavePlan": list(ordered),
                "remainingWaves": list(remaining),
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    temporary.replace(path)


def _clear_retry_checkpoint(sandbox_dir: Path) -> None:
    with suppress(OSError):
        _retry_checkpoint_path(sandbox_dir).unlink()


def _checkpoint_stage1_config(sandbox_dir: Path, config: dict, scope: str) -> dict:
    """Use hydrated intake policy for resumed invocation with resilient local fallbacks."""
    status: dict = {}
    try:
        status_file = sandbox_dir / "status.json"
        if status_file.is_file():
            status = json.loads(status_file.read_text(encoding="utf-8"))
    except Exception:
        status = {}

    freedom = status.get("creative_freedom") or config.get("creativeFreedom", "balanced")
    if freedom not in {"strict", "balanced", "creative"}:
        freedom = "balanced"

    saved_scope = status.get("scope") or scope
    expand = status.get("expand_prompt", config.get("expandPrompt", False))
    if type(expand) is not bool:
        expand = False

    return {**config, "creativeFreedom": freedom, "expandPrompt": expand, "scope": saved_scope}


def _failed_at_call_zero(sandbox_dir: Path) -> bool:
    try:
        report_path = sandbox_dir / "run_report.json"
        status_path = sandbox_dir / "status.json"
        if report_path.is_file() and status_path.is_file():
            run_report = json.loads(path_read_text(report_path))
            status_doc = json.loads(path_read_text(status_path))
            if (
                isinstance(run_report, dict)
                and isinstance(status_doc, dict)
                and int(run_report.get("call_count") or 0) == 0
                and str(status_doc.get("status") or "").strip().lower() == "failed"
            ):
                return True
    except Exception:
        pass
    return False


def run_stage1(project_dir: Path | str, engine: StoryAtomEngine | None = None) -> StoryAtomRunResult:
    root = Path(project_dir).resolve(); engine = engine or SubprocessStoryAtomEngine(); config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config); sandbox = sandbox_root(root); sandbox_dir = sandbox / project_id
    scope = project_scope(root, config); budget = project_frame_budget_int(root, config)
    if intake_complete(sandbox_dir) and not _failed_at_call_zero(sandbox_dir):
        config = _checkpoint_stage1_config(sandbox_dir, config, scope)
    from pipeline.source_authority import SourceAuthorityError
    from pipeline.storyatom.sources import strip_sandbox_image_assets
    had_sandbox_images = strip_sandbox_image_assets(root)
    try:
        files = select_intake_files(root, checkpoint=sandbox_dir)
    except SourceAuthorityError as exc:
        raise StoryAtomStageError(f"SOURCE_AUTHORITY_REPAIR: {exc}") from exc
    if not had_sandbox_images and intake_complete(sandbox_dir) and stage1_complete(sandbox_dir, scope):
        _clear_retry_checkpoint(sandbox_dir)
        logger.info(
            "storyatom_stage1_resume_from_complete_checkpoint project_id=%s sandbox=%s",
            project_id,
            sandbox_dir,
        )
        return StoryAtomRunResult(
            ok=True,
            returncode=0,
            phases=(),
            sandbox_dir=sandbox_dir,
            project_id=project_id,
            stdout_tail="resumed from complete authored checkpoint",
        )
    if had_sandbox_images or not intake_complete(sandbox_dir) or _failed_at_call_zero(sandbox_dir):
        if not files:
            raise StoryAtomStageError(f"no ingestable source files found under {root / 'source_files'}")
        intake_result = engine.intake(
            sandbox_root=sandbox,
            project_id=project_id,
            name=str(config.get("projectName") or root.name),
            files=files,
            freedom=map_creative_freedom(str(config.get("creativeFreedom") or "")),
            scope=scope,
            frame_budget=budget,
            expand_prompt=project_expand_prompt(config),
        )
        if not intake_result.ok:
            return intake_result
        # Intake is mechanical. Verify/report its coordinate authority before
        # the first semantic request, including newly generated grid row counts.
        try:
            select_intake_files(root, checkpoint=sandbox_dir)
        except SourceAuthorityError as exc:
            raise StoryAtomStageError(f"SOURCE_AUTHORITY_REPAIR: {exc}") from exc
    wave_plan = stage1_waves_for_config(scope, config)
    from pipeline.storyatom.authoring_checkpoint import source_repair_frontier, incomplete_authoring_frontier, preserved_chrono_frontier
    waves = (
        preserved_chrono_frontier(sandbox_dir, tuple(wave_plan), scope)
        or source_repair_frontier(sandbox_dir, tuple(wave_plan), scope)
        or incomplete_authoring_frontier(sandbox_dir, tuple(wave_plan), scope,
            freedom=map_creative_freedom(str(config.get("creativeFreedom") or "")))
        or _checkpointed_waves(sandbox_dir, wave_plan)
    )
    # A local per-call ledger can authorize a narrower suffix even when an old
    # vendor store has no authoring_calls table. It never authorizes a suffix
    # across missing or indeterminate call states.
    try:
        from pipeline.storyatom.authoring_ledger import safe_wave_suffix
        ledger_suffix = safe_wave_suffix(
            sandbox_dir,
            tuple(str(wave) for wave in wave_plan),
            scope=scope,
            run=getattr(engine, "run_id", None),
        )
        if ledger_suffix:
            waves = ledger_suffix
    except Exception:
        logger.warning("storyatom_ledger_frontier_unavailable sandbox=%s", sandbox_dir, exc_info=True)
    _write_execution_frontier(
        sandbox_dir,
        project_id=project_id,
        wave_plan=wave_plan,
        requested_waves=waves,
    )
    logger.info(
        "storyatom_execution_frontier project_id=%s requested_waves=%s checkpointed=%s",
        project_id,
        ",".join(waves),
        waves != tuple(str(wave) for wave in wave_plan),
    )
    result = engine.run_waves(
        sandbox_root=sandbox,
        project_id=project_id,
        waves=waves,
        frame_budget=budget,
        scope=scope,
    )
    if not result.ok and wrap_bags_unpaid(result):
        # Location_agent declared places and the write layer refused them.
        # Ask Story Atom again from wave 2 so it can author the owed interiors
        # and exteriors. Morpheus does not invent wrap prose.
        recovery_waves = _waves_from(waves, "2")
        logger.info(
            "storyatom wrap bags unpaid; requesting location_agent to author interiors and exteriors waves=%s",
            ",".join(recovery_waves),
        )
        result = engine.run_waves(
            sandbox_root=sandbox,
            project_id=project_id,
            waves=recovery_waves,
            frame_budget=budget,
            scope=scope,
        )
    if result.ok:
        if not _outline_artifacts_present(sandbox_dir):
            raise StoryAtomStageError(
                "story-atom stage 1 returned success without durable authored state "
                f"at {sandbox_dir}"
            )
        _clear_retry_checkpoint(sandbox_dir)
        try:
            export = engine.package(sandbox_root=sandbox, project_id=project_id, scope=scope)
        except StoryAtomError as exc:
            raise StoryAtomStageError(
                f"story-atom stage 1 succeeded but graph package failed at {sandbox_dir}: {exc}"
            ) from exc
        if not export.ok:
            raise StoryAtomStageError(
                "story-atom stage 1 succeeded but graph package failed at "
                f"{sandbox_dir}: {export.stderr_tail or export.stdout_tail}"
            )
        if _outline_artifacts_present(sandbox_dir) and not stage1_complete(sandbox_dir, scope):
            try:
                from pipeline.storyatom.v15_graph import refresh_project_graph_if_store_ahead

                refresh_project_graph_if_store_ahead(sandbox_dir)
            except Exception:
                logger.warning("stage1_store_projection_refresh_failed sandbox=%s", sandbox_dir, exc_info=True)
        if _outline_artifacts_present(sandbox_dir) and not stage1_complete(sandbox_dir, scope):
            from pipeline.storyatom.readiness import inspect_sandbox

            missing = ", ".join(inspect_sandbox(sandbox_dir).outline.missing) or "outline nodes"
            raise StoryAtomStageError(
                "story-atom stage 1 returned success without a complete outline "
                f"at {sandbox_dir} (need chr_, cast_, loc_; missing {missing})"
            )
    _sync_canonical_files(root)
    return result


def _ensure_store_checkpoint(root: Path, sandbox_dir: Path, stage_name: str) -> None:
    """Ensure Story Atom's store.db exists, auto-rebuilding it from project_graph.json if missing."""
    if not store_checkpoint_complete(sandbox_dir):
        graph_candidates = [
            Path(sandbox_dir) / "graph" / "project_graph.json",
            root / "graph" / "project_graph.json",
            *sorted(root.glob("**/project_graph*.json")),
        ]
        if any(p.is_file() for p in graph_candidates):
            logger.info("store.db missing at %s; auto-rebuilding SQLite index from canonical project_graph.json", sandbox_dir)
            from core.local_project import LocalProject
            LocalProject(root).rebuild_store_from_files(sandbox_dir)
        else:
            raise StoryAtomStageError(
                    f"{stage_name} requires Story Atom's authored narrative data and store.db checkpoint at {sandbox_dir}; run earlier stage first"
            )


def _sync_canonical_files(root: Path) -> None:
    """Sync latest Story Atom narrative content into canonical files on disk."""
    try:
        from core.local_project import LocalProject
        proj = LocalProject(root)
        proj.export_canonical_files()
        proj.sync_to_sqlite()
    except Exception:
        logger.warning("Failed to sync canonical files after stage completion", exc_info=True)


def run_atom_outline(project_dir: Path | str, engine: StoryAtomEngine | None = None) -> StoryAtomRunResult:
    return run_stage1(project_dir, engine)


def script_tail_resume_ready(project_dir: Path | str) -> bool:
    """Exact durable evidence that a retry no longer needs stage-three inputs."""
    from pipeline.storyatom.authoring_checkpoint import stage3_authorship_complete, later_authorship_started

    root = Path(project_dir).resolve()
    config = read_onboarding_config(root)
    sandbox = sandbox_root(root) / storyatom_project_id(root, config)
    scope = project_scope(root, config)
    return bool(
        stage3_authorship_complete(sandbox, scope)
        and _stage3_package_complete(sandbox, scope)
        and later_authorship_started(sandbox, scope)
    )


def run_stage3(project_dir: Path | str, engine: StoryAtomEngine | None = None) -> StoryAtomRunResult:
    root = Path(project_dir).resolve(); engine = engine or SubprocessStoryAtomEngine(); config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config); sandbox = sandbox_root(root); sandbox_dir = sandbox / project_id
    scope = project_scope(root, config); waves = stage_phases(scope)[1]
    if not intake_complete(sandbox_dir):
        raise StoryAtomStageError(f"stage 3 requires the intaken story-atom sandbox at {sandbox_dir}; run stage 1 first")
    _ensure_store_checkpoint(root, sandbox_dir, f"stage 3 ({', '.join(waves)})")
    from pipeline.storyatom.authoring_checkpoint import stage3_authorship_complete, later_authorship_started

    if stage3_authorship_complete(sandbox_dir, scope) and _stage3_package_complete(sandbox_dir, scope):
        if later_authorship_started(sandbox_dir, scope):
            return StoryAtomRunResult(ok=True, returncode=0, phases=(), sandbox_dir=sandbox_dir,
                project_id=project_id, stdout_tail='Recovered complete stage-three authorship; resume the unfinished later wave')
        # A PDF/package failure is not permission to buy completed authorship
        # again. The exact whole fan-out ledger must be complete, not just one
        # page/beat visible in an older graph projection.
        result = StoryAtomRunResult(ok=True, returncode=0, phases=(), sandbox_dir=sandbox_dir,
            project_id=project_id, stdout_tail='Recovered complete stage-three authorship; packaging only')
    else:
        result = engine.run_waves(sandbox_root=sandbox, project_id=project_id, waves=waves, frame_budget=project_frame_budget_int(root, config), scope=scope)
    if result.ok:
        try:
            export = engine.package(sandbox_root=sandbox, project_id=project_id, scope=scope)
        except StoryAtomError as exc:
            raise StoryAtomStageError(f"story-atom canonical package after stage 3 raised: {exc}") from exc
        if not export.ok:
            raise StoryAtomStageError("story-atom canonical package after stage 3 failed: " + (export.stderr_tail or export.stdout_tail or "no vendor detail"))
    if result.ok and not _stage3_package_complete(sandbox_dir, scope):
        try:
            from pipeline.storyatom.v15_graph import refresh_project_graph_if_store_ahead
            refresh_project_graph_if_store_ahead(sandbox_dir)
        except Exception:
            logger.warning("stage3_store_projection_refresh_failed sandbox=%s", sandbox_dir, exc_info=True)
    if result.ok and not _stage3_package_complete(sandbox_dir, scope):
        raise StoryAtomStageError(f"story-atom stage 3 returned success without scope {scope!r} output in the authored package at {sandbox_dir} (film: beats; comic: pages and panels; trailer: cuts)")
    if result.ok and scope == "comic":
        _require_stage3_comic_package(sandbox_dir)
    _sync_canonical_files(root)
    return result


def run_stage4(project_dir: Path | str, engine: StoryAtomEngine | None = None) -> StoryAtomRunResult:
    root = Path(project_dir).resolve(); engine = engine or SubprocessStoryAtomEngine(); config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config); sandbox = sandbox_root(root); sandbox_dir = sandbox / project_id
    scope = project_scope(root, config); waves = stage_phases(scope)[2]
    if not intake_complete(sandbox_dir):
        raise StoryAtomStageError(f"stage 4 requires the intaken story-atom sandbox at {sandbox_dir}; run stage 1 first")
    _ensure_store_checkpoint(root, sandbox_dir, "stage 4")
    if not stage3_complete(sandbox_dir, scope):
        raise StoryAtomStageError(f"stage 4 requires stage-3 atoms for scope {scope!r} at {sandbox_dir} (film: beats; comic: pages/panels; trailer: cuts); run stage 3 first")
    if not waves:
        return StoryAtomRunResult(ok=True, returncode=0, phases=(), sandbox_dir=sandbox_dir, project_id=project_id, stdout_tail=f"scope {scope!r} has an empty stage-4 wave plan; nothing to run")
    from pipeline.storyatom.authoring_checkpoint import has_unfinished_authorship
    authorship_ready = not has_unfinished_authorship(sandbox_dir, scope)
    if authorship_ready and stage4_complete(sandbox_dir, scope) and _stage4_handoff_complete(sandbox_dir, scope):
        logger.info("storyatom stage 4 already authored every picture and its image leaf for scope %r; skipping waves %s so the render can run", scope, ",".join(str(wave) for wave in waves))
        return StoryAtomRunResult(ok=True, returncode=0, phases=(), sandbox_dir=sandbox_dir, project_id=project_id,
            stdout_tail="stage 4 already complete: every picture carries an image_ leaf; skipped waves 6-8 so the frame render can run")
    if authorship_ready and stage4_complete(sandbox_dir, scope):
        logger.info(
            "storyatom stage 4 authored pictures but handoff is incomplete; repackaging without rerunning waves"
        )
        export = engine.package(sandbox_root=sandbox, project_id=project_id, scope=scope)
        if not export.ok or not _stage4_handoff_complete(sandbox_dir, scope):
            raise StoryAtomStageError(
                "story-atom stage 4 repackaging did not produce every executable picture package: "
                + (export.stderr_tail or export.stdout_tail or "no vendor detail")
            )
        return export
    from pipeline.storyatom.authoring_checkpoint import frame_authorship_complete
    if '6' in waves and frame_authorship_complete(sandbox_dir, scope):
        waves = tuple(wave for wave in waves if wave != '6')
    result = engine.run_waves(sandbox_root=sandbox, project_id=project_id, waves=waves, frame_budget=project_frame_budget_int(root, config), scope=scope)
    if result.ok and has_unfinished_authorship(sandbox_dir, scope):
        raise StoryAtomStageError('Picture authoring returned success with unfinished authoring calls')
    if result.ok:
        try:
            export = engine.package(sandbox_root=sandbox, project_id=project_id, scope=scope)
        except StoryAtomError as exc:
            logger.warning("storyatom graph export after stage 4 raised: %s", exc)
        else:
            if not export.ok:
                logger.warning("storyatom graph export after stage 4 failed: %s", export.stderr_tail or export.stdout_tail)
            elif not _stage4_handoff_complete(sandbox_dir, scope):
                raise StoryAtomStageError(
                    "story-atom canonical package after stage 4 omitted authored picture packages"
                )
    _sync_canonical_files(root)
    return result


def run_stage_video(project_dir: Path | str, engine: StoryAtomEngine | None = None) -> StoryAtomRunResult:
    """Run the complete Story Atom Video v2 directing bundle, then package once."""
    root = Path(project_dir).resolve(); engine = engine or SubprocessStoryAtomEngine(); config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config); sandbox = sandbox_root(root); sandbox_dir = sandbox / project_id
    scope = project_scope(root, config); waves = stage_video_waves(scope)
    if not waves:
        return StoryAtomRunResult(ok=True, returncode=0, phases=(), sandbox_dir=sandbox_dir, project_id=project_id,
            stdout_tail=f"scope {scope!r} has no film video-directing lane; skipping waves 9-11")
    if not intake_complete(sandbox_dir):
        raise StoryAtomStageError(f"video stage requires the intaken story-atom sandbox at {sandbox_dir}; run stage 1 first")
    _ensure_store_checkpoint(root, sandbox_dir, "video stage")
    if not stage4_package_complete(sandbox_dir):
        raise StoryAtomStageError(f"video stage requires stage-4 package media leaves at {sandbox_dir}; run stage 4 (frames/lenses + package) first")

    # Refresh the optional pixel-realization context before deciding whether the
    # semantic video layer needs to run. Missing renders remain labelled rows and
    # Story Atom falls back to graph-only directing rather than using source art.
    try:
        from pipeline.storyatom.video_context import write_rendered_frame_context
        manifest = write_rendered_frame_context(root, scope=scope)
        if manifest is not None:
            logger.info("storyatom video rendered-frame context wrote %s", manifest)
    except Exception:
        logger.warning("storyatom video rendered-frame context failed; continuing graph-only", exc_info=True)

    # One gate, two sets: video agents (waves 9-11 + package), then clip
    # production. If the agents already stamped current v2 clips, skip the
    # authoring child so Native_media_render_clips can run the ready
    # siblings. Leftover not-ready clips stay waiting_for_story_atom.
    if stage_video_authored(root, engine=engine):
        agents_line = _video_agents_complete_line(root, engine)
        if stage_video_complete(root, engine=engine):
            logger.info("storyatom video v2 clip packages already provider-ready; skipping waves 9-11 so clip production can run")
            reason = (
                "stage video already complete: provider-ready "
                "storyatom.video_generation.v2 clips exist"
            )
        else:
            logger.info("storyatom video agents already finished; skipping waves 9-11 so clip production can run")
            reason = (
                "video agents already finished: storyatom.video_generation.v2 "
                "clip packages exist"
            )
        print(agents_line, flush=True)
        return StoryAtomRunResult(
            ok=True,
            returncode=0,
            phases=(),
            sandbox_dir=sandbox_dir,
            project_id=project_id,
            stdout_tail=f"{reason}; skipped waves 9-11 so clip production can run",
        )

    result = engine.run_waves(sandbox_root=sandbox, project_id=project_id, waves=waves, frame_budget=project_frame_budget_int(root, config), scope=scope)
    # Package exactly once after all three semantic layers. This makes first run
    # and retry see the same self-contained v2 contract before Morpheus chooses
    # an execution lane.
    if result.ok:
        try:
            export = engine.package(sandbox_root=sandbox, project_id=project_id, scope=scope)
            if not export.ok:
                raise StoryAtomStageError("story-atom canonical package after video v2 failed: " + (export.stderr_tail or export.stdout_tail or "no vendor detail"))
        except StoryAtomStageError:
            raise
        except Exception as exc:
            raise StoryAtomStageError(f"story-atom canonical package after video v2 raised: {exc}") from exc
        if not stage_video_authored(root, engine=engine):
            raise StoryAtomStageError(
                "Story Atom video waves completed but no "
                "storyatom.video_generation.v2 clip packages were produced"
            )
        _sync_canonical_files(root)
        agents_line = _video_agents_complete_line(root, engine)
        print(agents_line, flush=True)
        return replace(result, stdout_tail=agents_line)
    _sync_canonical_files(root)
    return result


def package_wiki(project_dir: Path | str, engine: StoryAtomEngine | None = None) -> StoryAtomRunResult:
    root = Path(project_dir).resolve(); engine = engine or SubprocessStoryAtomEngine(); config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config)
    result = engine.package(sandbox_root=sandbox_root(root), project_id=project_id, scope=project_scope(root, config))
    if not result.ok or result.wiki_pdf is None or not Path(result.wiki_pdf).is_file():
        return replace(result, wiki_pdf=None)
    slug = project_wiki_slug(str(config.get("projectName") or root.name))
    target = root / "reports" / f"{slug}_wiki.pdf"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(result.wiki_pdf, target)
    return replace(result, wiki_pdf=target)


__all__ = [
    "AUTHORING_REVISION_FORMAT", "PACKAGE_FINGERPRINT_FORMAT", "DEFAULT_TIMEOUT_SECONDS", "INTERNAL_SOURCE_NAMES", "ATOM_OUTLINE_PHASES", "ATOM_OUTLINE_WAVES",
    "mark_sandbox_status_terminal",
    "STAGE1_PHASES", "STAGE1_WAVES", "run_atom_outline", "STAGE3_PHASES", "STAGE3_WAVES",
    "SUPPORTED_SOURCE_SUFFIXES", "StoryAtomEngine", "StoryAtomError", "StoryAtomRunResult", "StoryAtomStageError",
    "StoryAtomRevisionError", "current_authoring_revision",
    "StoryAtomUnavailableError", "SubprocessStoryAtomEngine", "WIRE_FREEDOM_TO_STORYATOM", "WIRE_SCOPE_TO_STORYATOM",
    "installed_story_atom_ref", "load_generation_packages", "intake_complete", "map_creative_freedom", "map_scope",
    "EXPAND_PROMPT_WAVE", "project_expand_prompt", "stage1_waves_for_config",
    "execution_frontier_waves", "execution_frontier_plan_waves",
    "package_wiki", "project_frame_budget_int", "project_scope", "project_wiki_slug", "stage_phases", "stage_waves",
    "stage1_complete", "stage3_complete", "stage4_complete", "stage4_package_complete", "run_stage1", "run_stage3",
    "wrap_bags_unpaid",
    "run_stage4", "STAGE4_PHASES", "STAGE4_WAVES", "STAGE_VIDEO_WAVES", "sandbox_root", "select_intake_files",
    "scope_authors_film_frames", "scope_authors_pages", "stage1_authors_scenes", "stage_video_waves",
    "stage_video_authored", "stage_video_complete", "run_stage_video", "storyatom_authors_pages", "storyatom_project_id",
]
