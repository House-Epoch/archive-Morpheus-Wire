"""Subprocess adapter for the vendored story-atom authoring pipeline (v1.5 waves).

Runtime code never imports from ``vendors/`` (the boundary codified in
``core/vendor_pins.py`` and ``docs/VENDORS.md``).  The vendored ``storyatom``
package therefore executes as a child process: ``sys.executable -m storyatom``
with ``cwd`` inside the submodule and an **absolute**
``STORYATOM_SANDBOX_ROOT`` pointing at ``<project_dir>/story_atom`` so project
sandboxes never pollute the vendored checkout (the vendor resolves relative
sandbox roots against its own workspace).

v1.5 surface: ``intake`` · ``run --waves … --gate none`` · ``package``. The
legacy ``--phases`` cascade is gone. Stage bundles on the wire map onto wave
lists (see :data:`STAGE1_WAVES`).

Engine selection: the live :class:`SubprocessStoryAtomEngine` spawns the
vendor. Unit tests inject the deterministic fixture engine in
``pipeline/storyatom/testing.py`` so they never spawn the vendor.

Provider credentials (``XAI_API_KEY``, ``DEEPSEEK_API``) are forwarded through
the inherited parent environment; values are never logged or copied — only key
names appear in diagnostics.

Vocabulary mapping (wire ``projectScope`` / ``creativeFreedom`` → story-atom
``--scope`` / ``--freedom``) lives in :data:`WIRE_SCOPE_TO_STORYATOM` and
:data:`WIRE_FREEDOM_TO_STORYATOM`.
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
from abc import ABC, abstractmethod
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO, Sequence

from core.vendor_pins import (
    STORY_SUBMODULE,
    story_atom_installed_ref,
    submodule_initialized,
    vendors_root,
)
from pipeline.project_runtime_config import read_onboarding_config


logger = logging.getLogger(__name__)

# Ordered story-atom **wave** plans for wire stage delegation (SA v1.5).
# atom_outline / stage 1 = ground through wave-4 containers (scenes/pages/cuts).
# stage 3 = post-reference atoms (beats / panels / cuts depending on scope).
# stage 4 = frames + wave-7 lenses + package (8) — media *leaves*, not clips.
# video clips phase (produce) = wave 9 (video_prompt) **only** — never earlier.
#
# Vendor CLI is wave-native: ``python -m storyatom run --waves … --gate none``.
# MW product gates still sit between these stage bundles. SA in-wave gates are
# suppressed for stage automation (``--gate none``) until the host surfaces them.
#
# Scope exclusive lanes (storyatom/waves/spec.py + policy.SCOPES):
#   film/short/feature: wave4=scene, wave5=beat, wave6=frame
#   comic: wave4=page, wave5=panel, wave6 empty
#   trailer: wave4=cut, wave5 empty, wave6=frame

# Wave 2.2 body roster, 2.7 thematic+choreography, 3.4 arc are load-bearing
# on Story Atom main @ b2894d9. Omitting them leaves extras/crowds, nar_/thm_,
# and character continuity unauthored before Chrono.
STAGE1_WAVES: tuple[str, ...] = (
    "1",
    "2",
    "2.2",
    "2.5",
    "2.7",
    "3",
    "3.2",
    "3.4",
    "3.5",
    "4",
)
ATOM_OUTLINE_WAVES: tuple[str, ...] = STAGE1_WAVES
STAGE3_WAVES: tuple[str, ...] = ("5",)
# Frame path: stills + package leaves. Wave 9 is **not** here.
STAGE4_WAVES: tuple[str, ...] = ("6", "7", "8")
# Produce / video_generation only — scene-level video_prompt on video_ leaves.
STAGE_VIDEO_WAVES: tuple[str, ...] = ("9",)

# Back-compat aliases — historical name was "phases"; values are now wave ids.
STAGE1_PHASES = STAGE1_WAVES
ATOM_OUTLINE_PHASES = ATOM_OUTLINE_WAVES
STAGE3_PHASES = STAGE3_WAVES
STAGE4_PHASES = STAGE4_WAVES

# Film-shaped scopes share the default wave plan (scene@4 / beat@5 / frame@6).
_FILM_STAGE_WAVES: tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]] = (
    STAGE1_WAVES,
    STAGE3_WAVES,
    STAGE4_WAVES,
)

# story-atom scope -> (stage 1, stage 3, stage 4) wave plans.
# Keys are SA CLI scopes (after :func:`map_scope`), not wire onboarding names.
_SCOPE_STAGE_WAVES: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    # Film family — scene containers in stage 1, beats in stage 3, frames+package in 4.
    "feature-length": _FILM_STAGE_WAVES,
    "full-feature": _FILM_STAGE_WAVES,
    "short-film": _FILM_STAGE_WAVES,
    # Trailer: containers are cuts at wave 4 — stage 1 stops after 3.5.
    "trailer": (
        ("1", "2", "2.2", "2.5", "2.7", "3", "3.2", "3.4", "3.5"),
        ("4",),
        ("6", "7", "8"),
    ),
    # Comic: pages@4 + panels@5 in stage 3; stage 4 is lenses+package only
    # (no film frame wave — panels *are* the pictures).
    "comic": (
        ("1", "2", "2.2", "2.5", "2.7", "3", "3.2", "3.4", "3.5"),
        ("4", "5"),
        ("7", "8"),
    ),
}
_SCOPE_STAGE_PHASES = _SCOPE_STAGE_WAVES


def stage_phases(storyatom_scope: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """The (stage 1, stage 3, stage 4) **wave** plans for one story-atom scope."""
    scope = str(storyatom_scope or "").strip().lower()
    # Wire names that slip through without map_scope still resolve.
    if scope in WIRE_SCOPE_TO_STORYATOM:
        scope = WIRE_SCOPE_TO_STORYATOM[scope]
    return _SCOPE_STAGE_WAVES.get(scope, _FILM_STAGE_WAVES)


def stage_waves(storyatom_scope: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Alias for :func:`stage_phases` — preferred name under v1.5."""
    return stage_phases(storyatom_scope)


def stage_video_waves(storyatom_scope: str) -> tuple[str, ...]:
    """Waves that run only in MW's video clips / produce phase.

    Wave 9 (``video_prompt_agent``) authors motion prompts for clip render.
    Comic primary scope does not run it (pages are the deliverable).
    """
    scope = str(storyatom_scope or "").strip().lower()
    if scope in WIRE_SCOPE_TO_STORYATOM:
        scope = WIRE_SCOPE_TO_STORYATOM[scope]
    if scope == "comic":
        return ()
    return STAGE_VIDEO_WAVES


def scope_authors_film_frames(storyatom_scope: str) -> bool:
    """Whether stage 4 runs wave 6 (film/trailer frames), not comic panels."""
    return "6" in stage_phases(storyatom_scope)[2]


def scope_authors_pages(storyatom_scope: str) -> bool:
    """Whether stage 3 runs wave 4 as pages (comic)."""
    scope = str(storyatom_scope or "").strip().lower()
    if scope in WIRE_SCOPE_TO_STORYATOM:
        scope = WIRE_SCOPE_TO_STORYATOM[scope]
    return scope == "comic" and "4" in stage_phases(scope)[1]


def load_generation_packages(project_dir: Path | str, *, scope: str | None = None):
    """Discover and validate Story Atom generation packages for a project.

    Adapter remains the subprocess/vendor boundary. Downstream consumers
    receive typed package records, not a NarrativeGraphV5 translation.
    """
    from pipeline.storyatom.packages import PackageRegistry, packages_available

    if not packages_available(project_dir, scope=scope):
        return None
    return PackageRegistry.load(project_dir, scope=scope)


def installed_story_atom_ref(app_dir: Path | None = None) -> str:
    """The Story Atom commit actually present in this tree, or ``""``.

    Thin alias for :func:`core.vendor_pins.story_atom_installed_ref` so callers
    in this package need not reach across to the pin module. Exposed because a
    version mismatch between the wire and the vendor is otherwise invisible: the
    wire sends a phase name, the vendor's argparse rejects it, and the only
    evidence is a truncated usage string. Live on 2026-08-04 a stale image
    failed every trailer `cut` and comic `pages` exactly that way.
    """
    return story_atom_installed_ref(app_dir)


def stage1_authors_scenes(wire_scope: str) -> bool:
    """Whether one wire scope's Story Atom stage 1 authors scene containers.

    Film scopes run wave 4 (scene) in stage 1. Trailer and comic leave wave 4
    for stage 3 (cuts / pages). Readers that treat "no scenes yet" as "stage 1
    unfinished" must not wedge trailer/comic — use this helper.
    """
    sa_scope = map_scope(wire_scope)
    waves = stage_phases(sa_scope)[0]
    return "4" in waves and sa_scope not in {"trailer", "comic"}


def project_scope(project_dir: Path | str, config: dict | None = None) -> str:
    """The story-atom scope one wire project runs under."""
    resolved = Path(project_dir)
    if config is None:
        config = read_onboarding_config(resolved)
    return map_scope(str(config.get("projectScope") or ""))


def storyatom_authors_pages(project_dir: Path | str, config: dict | None = None) -> bool:
    """Whether Story Atom's stage 3 lays THIS project's issue out in pages.

    Primary ``projectScope`` only — a film+comic mix still runs the film wave
    plan. Comic primary scope runs wave 4 (page) + wave 5 (panel) in stage 3.
    """
    return scope_authors_pages(project_scope(project_dir, config))


# Wire onboarding vocabulary -> story-atom CLI vocabulary.  The wire's "film"
# scope maps to story-atom's "feature-length" by default, while the onboarding
# "short_story" option selects Story Atom's "short-film" scope. "comic" and
# "trailer" are shared names. "music_video" has no exact Story Atom equivalent
# and is also treated as a short-form scope.
WIRE_SCOPE_TO_STORYATOM: dict[str, str] = {
    "film": "feature-length",
    "short_story": "short-film",
    "comic": "comic",
    "trailer": "trailer",
    "music_video": "short-film",
}
# Creative-freedom tiers are name-identical on both sides.
WIRE_FREEDOM_TO_STORYATOM: dict[str, str] = {
    "strict": "strict",
    "balanced": "balanced",
    "creative": "creative",
}

# Mirror of the vendor's supported intake suffixes
# (storyatom/ingest/multi.py SUPPORTED_SUFFIXES + image.py IMAGE_SUFFIXES).
SUPPORTED_SOURCE_SUFFIXES: frozenset[str] = frozenset(
    {".txt", ".md", ".markdown", ".json", ".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"}
)

# Wire-internal bookkeeping files inside source_files/ that must never reach
# story-atom intake (see pipeline/project_template/source_files and the
# ensemble phase-0 freeze artifacts).
INTERNAL_SOURCE_NAMES: frozenset[str] = frozenset(
    {
        "onboarding_config.json",
        "source_index.json",
        "source_freeze.v1.json",
        "visual_references.md",
    }
)

_STDIO_TAIL_LIMIT = 4000
# Lines held per stream while the child runs. The result only ever exposes
# ``_STDIO_TAIL_LIMIT`` characters, so this just bounds memory on a chatty run.
_STREAM_TAIL_LINES = 200
DEFAULT_TIMEOUT_SECONDS = 3600.0
_WINDOWS_SAFE_PATH_LIMIT = 240


class StoryAtomError(RuntimeError):
    """Base error for the story-atom adapter."""


class StoryAtomUnavailableError(StoryAtomError):
    """The vendors/story_atom submodule is not checked out in this tree."""


class StoryAtomStageError(StoryAtomError):
    """A stage was invoked out of order or without required inputs."""


def map_scope(wire_scope: str) -> str:
    """Translate a wire ``projectScope`` into a story-atom ``--scope`` value."""
    return WIRE_SCOPE_TO_STORYATOM.get(
        str(wire_scope or "").strip().lower(), WIRE_SCOPE_TO_STORYATOM["film"]
    )


def map_creative_freedom(wire_freedom: str) -> str:
    """Translate a wire ``creativeFreedom`` tier into ``--freedom``."""
    return WIRE_FREEDOM_TO_STORYATOM.get(
        str(wire_freedom or "").strip().lower(), "balanced"
    )


def project_frame_budget_int(
    project_dir: Path | str, config: dict | None = None
) -> int | None:
    """Numeric frame budget from onboarding, or None when auto/unset.

    Story Atom's ``--frame-budget`` is a positive integer; ``auto`` means omit.
    """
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
    """Absolute story-atom sandbox root for one wire project."""
    return (Path(project_dir) / "story_atom").resolve()


def storyatom_project_id(project_dir: Path | str, config: dict | None = None) -> str:
    """Deterministic story-atom sandbox folder name for a wire project.

    The wire project id is passed as the explicit ``--project-id`` so the
    sandbox folder name is stable, and the exact full folder name is always
    used afterwards (``SandboxProject.open`` prefix-matches otherwise).
    """
    resolved = Path(project_dir)
    if config is None:
        config = read_onboarding_config(resolved)
    raw = str(config.get("projectId") or resolved.name)
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", raw.strip()).strip("-")
    cleaned = cleaned or "project"

    # The local worker stores projects under a user/project layout.  On
    # Windows, the vendor intake path adds ``story_atom/<project-id>/intake/
    # raw/<original filename>`` to that already-long path.  A legitimate
    # uploaded filename can therefore hit the legacy Win32 MAX_PATH boundary
    # before Story Atom has a chance to ingest it (WinError 3 from shutil.copy2).
    # Keep the full wire project id in the parent project and use a stable,
    # collision-resistant sandbox id only when the actual intake path would be
    # unsafe.  Linux/Railway paths and short Windows projects retain their
    # readable ids.
    if os.name == "nt":
        source_names = ["pitch.md"]
        for relative in config.get("sourceFiles") or []:
            source_names.append(Path(str(relative)).name)
        longest_name = max((len(name) for name in source_names), default=32)
        intake_probe = (
            resolved
            / "story_atom"
            / cleaned
            / "intake"
            / "raw"
            / ("x" * max(longest_name, 32))
        )
        if len(str(intake_probe)) >= _WINDOWS_SAFE_PATH_LIMIT:
            digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:20]
            return f"sw_{digest}"
    return cleaned


def project_wiki_slug(name: str) -> str:
    """Slug-safe project name for the harvested ``<name>_wiki.pdf``."""
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(name or "").strip()).strip("-").lower()
    return cleaned[:64] or "project"


def _tail(text: str, limit: int = _STDIO_TAIL_LIMIT) -> str:
    value = str(text or "")
    return value if len(value) <= limit else value[-limit:]


@dataclass(frozen=True)
class StoryAtomRunResult:
    """Outcome of one story-atom subcommand against a project sandbox."""

    ok: bool
    returncode: int
    phases: tuple[str, ...]
    sandbox_dir: Path
    project_id: str
    stdout_tail: str = ""
    stderr_tail: str = ""
    wiki_pdf: Path | None = None


def intake_complete(sandbox_dir: Path | str) -> bool:
    """Whether wave-0 intake has written a coordinate grid (v1.5 or legacy path)."""
    root = Path(sandbox_dir)
    return (root / "source" / "grid.json").is_file() or (
        root / "source" / "source_grid.json"
    ).is_file()


def stage1_complete(sandbox_dir: Path | str) -> bool:
    """Heuristic: stage 1 left a store or project graph projection."""
    root = Path(sandbox_dir)
    return (root / "store.db").is_file() or (
        root / "graph" / "project_graph.json"
    ).is_file() or (root / "graph" / "scenes.json").is_file()


def store_checkpoint_complete(sandbox_dir: Path | str) -> bool:
    """Whether Story Atom's authored SQLite checkpoint is present.

    ``project_graph.json`` is a read projection and cannot resume a later wave:
    the vendor intentionally never imports it back into ``store.db``. Accepting
    the projection as a resumable checkpoint created a fresh empty store on the
    next worker pod, paid for an empty agent call, and then packaged an empty
    graph over the real outline. Distributed stage boundaries therefore require
    the durable Store checkpoint, not merely one of its views.
    """
    path = Path(sandbox_dir) / "store.db"
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _packaged_node_cids(sandbox_dir: Path | str) -> set[str]:
    """CIDs in the packaged JSON siblings plus current ``store.db`` rows.

    The JSON export is a projection. Wave 5 can land beats in the store
    while ``project_graph.json`` still holds the outline package — that is
    the live 2026-08-13 script-gate failure. The checkpoint is the contract.
    """
    from pipeline.storyatom.v15_graph import (
        _load_packaged_graph_files,
        _node_cids,
        store_node_cids,
    )

    packaged = _load_packaged_graph_files(sandbox_dir)
    return _node_cids(packaged) | store_node_cids(sandbox_dir)


def _json_has_nonempty_rows(path: Path, *keys: str) -> bool:
    """Whether an offline/legacy fixture contains actual authored rows."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    if isinstance(payload, list):
        return bool(payload)
    if not isinstance(payload, dict):
        return False
    if any(isinstance(payload.get(key), list) and bool(payload[key]) for key in keys):
        return True
    by_scene = payload.get("by_scene")
    return isinstance(by_scene, dict) and any(
        isinstance(group, dict)
        and any(isinstance(group.get(key), list) and bool(group[key]) for key in keys)
        for group in by_scene.values()
    )


def _stage3_package_complete(sandbox_dir: Path | str, scope: str) -> bool:
    """Whether the canonical package contains this scope's Stage-3 nodes."""
    authored = _packaged_node_cids(sandbox_dir)
    normalized = WIRE_SCOPE_TO_STORYATOM.get(str(scope or "").strip().lower(), scope)
    if normalized == "comic":
        return any(cid.startswith("page_") for cid in authored) and any(
            cid.startswith("panel_") for cid in authored
        )
    if normalized == "trailer":
        return any(cid.startswith("cut_") for cid in authored)
    return any(cid.startswith("beat_") for cid in authored)


def stage3_complete(sandbox_dir: Path | str, storyatom_scope: str = "") -> bool:
    """Whether stage 3 left scope-appropriate atoms (beats / pages / cuts).

    Film: beats (or beat_ nodes in project_graph). Comic: pages + panels.
    Trailer: cut containers (scenes.json / cut_ nodes) after wave 4.
    """
    root = Path(sandbox_dir)
    scope = str(storyatom_scope or "").strip().lower()
    if scope in WIRE_SCOPE_TO_STORYATOM:
        scope = WIRE_SCOPE_TO_STORYATOM[scope]
    graph_path = root / "graph" / "project_graph.json"
    if scope == "comic":
        # v1.5: both page_ containers and panel_ pictures must land in the
        # authored package. A page-only graph is not a script/layout, and an
        # empty agent output file is not evidence of authorship.
        if graph_path.is_file():
            cids = _packaged_node_cids(root)
            return any(cid.startswith("page_") for cid in cids) and any(
                cid.startswith("panel_") for cid in cids
            )
        # Offline v1 fixtures predate the flat package and keep the two
        # deterministic intermediates. Production v1.5 always takes the graph
        # branch above.
        return _json_has_nonempty_rows(
            root / "graph" / "pages.json", "pages", "nodes"
        ) and _json_has_nonempty_rows(
            root / "graph" / "panels.json", "panels", "nodes"
        )
    if scope == "trailer":
        if graph_path.is_file():
            return any(cid.startswith("cut_") for cid in _packaged_node_cids(root))
        return _json_has_nonempty_rows(
            root / "graph" / "scenes.json", "cuts", "scenes", "nodes"
        ) or _json_has_nonempty_rows(
            root / "agents" / "phase_04_cut" / "output.json",
            "cuts",
            "scenes",
            "nodes",
        )
    # Film family: beats
    if graph_path.is_file():
        return any(cid.startswith("beat_") for cid in _packaged_node_cids(root))
    return _json_has_nonempty_rows(
        root / "graph" / "beats.json", "beats", "nodes"
    ) or _json_has_nonempty_rows(
        root / "agents" / "phase_05_beats" / "output.json", "beats", "nodes"
    )


def stage4_complete(sandbox_dir: Path | str, storyatom_scope: str = "") -> bool:
    """Whether stage 4 already authored every picture *and* its ``image_`` leaf.

    Stage 4 is frames (wave 6) + lenses (wave 7) + package (wave 8), and it was
    the only stage with no completeness guard: ``run_stage4`` re-ran those waves
    on every ``frame_generation`` job even when the pictures and their image
    leaves were already packaged. That redundant re-run is what parked The
    Orchids Gambit -- and two older projects, one for eleven days -- in
    ``generating_frames``. The authoring child hangs inside a
    ``capture_output`` subprocess carrying a one hour timeout, so
    ``pipeline.media.cli --render frames`` (the only step that calls the image
    provider) is never reached and Replicate receives nothing at all.

    The bar is *every* picture, not any. A half-authored stage 4 must still
    re-run, because the render would otherwise draw from prompts that were
    never written. This also makes the guard self-healing after a story edit:
    new beats mint picture cids that carry no ``image_`` leaf yet, the ``all``
    fails, and stage 4 re-runs exactly when there is new authoring to do.

    :func:`stage4_package_complete` cannot serve here -- it falls back to
    "``store.db`` and a graph exist", which is true of any project that got
    through stage 1, so using it would skip stage 4 for projects that have
    never authored a single frame.
    """
    cids = _packaged_node_cids(sandbox_dir)
    if not cids:
        return False
    scope = str(storyatom_scope or "").strip().lower()
    scope = WIRE_SCOPE_TO_STORYATOM.get(scope, scope)
    if scope == "comic":
        pictures = {cid for cid in cids if cid.startswith("panel_")}
    else:
        # Film family. SA v1.5 packages events rather than ``frame_`` cids on
        # some scopes -- the same fallback ``graph_handle.pictures()`` reads.
        pictures = {cid for cid in cids if cid.startswith("frame_")}
        if not pictures:
            pictures = {cid for cid in cids if cid.startswith("evt_")}
    if not pictures:
        return False
    return all(f"image_{cid}" in cids for cid in pictures)


def stage_video_complete(project_dir: Path | str) -> bool:
    """Whether wave 9 already authored provider-ready clip packages.

    ``video_generation`` is authoring *then* render. Re-running wave 9 after
    the packages exist restarts a fulfilled gate and can stall the paid clip
    render the same way a complete stage 4 used to stall frame generation.
    """
    try:
        from pipeline.storyatom.packages import PackageRegistry, packages_available

        if not packages_available(project_dir):
            return False
        clips = PackageRegistry.load(project_dir).of_kind("clip")
    except Exception:
        return False
    return bool(clips) and all(record.provider_ready for record in clips)


def stage4_package_complete(sandbox_dir: Path | str) -> bool:
    """Whether stage 4 package left media leaves or a package export.

    Wave 8 mints image_/sound_/video_ leaves and writes package artifacts.
    Comic and film both end stage 4 on package (wave 8).
    """
    root = Path(sandbox_dir)
    if (root / "graph" / "video_prompts.json").is_file():
        return True
    if (root / "package" / "media_index.json").is_file():
        return True
    # Package re-writes project_graph after wave 8; presence of store + graph is
    # not enough alone (stage 1 also packages). Prefer media leaf evidence.
    graph_path = root / "graph" / "project_graph.json"
    if graph_path.is_file():
        try:
            text = graph_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        # image_/video_/sound_ leaves or media package markers
        if any(token in text for token in ('"image_', '"video_', '"sound_', '"panel_')):
            return True
    return (root / "store.db").is_file() and graph_path.is_file()


def _spawn_streaming(
    command: Sequence[str],
    *,
    cwd: str,
    env: dict[str, str],
    timeout: float,
) -> tuple[int, str, str]:
    """Run the vendor child, mirroring its output line by line as it runs.

    Returns ``(returncode, stdout_text, stderr_text)``.

    This used to be ``subprocess.run(capture_output=True)``, which made the
    Story Atom waves a black box for the whole ``timeout`` window: not one line
    escaped until the child returned, so "grinding through wave 6" and "wedged
    forever" looked identical for up to an hour.

    That silence was not merely inconvenient — it disabled recovery. The
    worker's ``StuckProgressWatchdog`` decides liveness from the *semantic*
    progress markers it parses off this process's stdout. Swallowing the
    child's output froze that signal, so the watchdog reaped runs at its
    phase-5 threshold, spent its recovery budget on a cause that never changed,
    and finally left the project sitting in ``generating_frames`` with no error
    a user could read. Three projects were parked that way, one for eleven days.

    Mirroring restores the signal: real wave progress reaches the watchdog, so
    long-but-healthy runs survive and only genuinely silent ones are reaped.

    Each pipe gets its own drain thread. A bare ``wait()`` on a filled pipe is
    the classic deadlock, and it is precisely the failure this function must
    never reintroduce. Content is not logged here — the worker fingerprints
    these lines before they reach operational logs, which is what keeps
    authored prose and provider bodies out of them.
    """
    process = subprocess.Popen(
        list(command),
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    captured: dict[str, list[str]] = {"stdout": [], "stderr": []}

    def drain(stream: IO[str] | None, name: str, sink: IO[str]) -> None:
        if stream is None:
            return
        try:
            for line in stream:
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

    pumps = [
        threading.Thread(
            target=drain,
            args=(process.stdout, "stdout", sys.stdout),
            name="storyatom-stdout",
            daemon=True,
        ),
        threading.Thread(
            target=drain,
            args=(process.stderr, "stderr", sys.stderr),
            name="storyatom-stderr",
            daemon=True,
        ),
    ]
    for pump in pumps:
        pump.start()
    try:
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        with suppress(Exception):
            process.wait(timeout=10)
        for pump in pumps:
            pump.join(timeout=5)
        # Callers already handle TimeoutExpired, so keep that contract — but
        # hand back whatever the child managed to say before it was reaped.
        raise subprocess.TimeoutExpired(
            list(command),
            timeout,
            output="".join(captured["stdout"]),
            stderr="".join(captured["stderr"]),
        ) from None
    for pump in pumps:
        pump.join(timeout=30)
    return returncode, "".join(captured["stdout"]), "".join(captured["stderr"])


class StoryAtomEngine(ABC):
    """Executable story-atom surface: intake, ordered wave runs, package."""

    @abstractmethod
    def intake(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        name: str,
        files: Sequence[Path],
        freedom: str = "",
        scope: str = "",
        frame_budget: int | None = None,
    ) -> StoryAtomRunResult:
        """Create the sandbox project and ingest source files."""

    @abstractmethod
    def run_waves(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        waves: Sequence[str],
        frame_budget: int | None = None,
    ) -> StoryAtomRunResult:
        """Run an ordered wave list against an existing sandbox (``--gate none``)."""

    def run_phases(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        phases: Sequence[str],
        frame_budget: int | None = None,
    ) -> StoryAtomRunResult:
        """Back-compat alias — ``phases`` are wave ids under v1.5."""
        return self.run_waves(
            sandbox_root=sandbox_root,
            project_id=project_id,
            waves=phases,
            frame_budget=frame_budget,
        )

    @abstractmethod
    def package(self, *, sandbox_root: Path, project_id: str) -> StoryAtomRunResult:
        """Coalesce the sandbox graph and emit ``wiki/project_wiki.pdf``."""


class SubprocessStoryAtomEngine(StoryAtomEngine):
    """Live engine spawning ``python -m storyatom`` inside the submodule.

    The child environment is the inherited parent environment plus an absolute
    ``STORYATOM_SANDBOX_ROOT`` and UTF-8 stdio pins; the vendor's own
    ``load_dotenv`` never overrides values that are already set.  Secret values
    are never logged — diagnostics reference environment keys by name only.
    """

    def __init__(
        self,
        *,
        app_dir: Path | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.app_dir = Path(app_dir).resolve() if app_dir is not None else None
        self.timeout_seconds = float(timeout_seconds)

    def vendor_dir(self) -> Path:
        """Resolve the Story Atom package tree or raise a clear unavailability.

        Docker/Railway images clone the pin then strip nested ``.git`` to keep
        the runtime image small. Availability is therefore package presence
        (``storyatom/__init__.py``), not a git submodule pointer. Local
        checkouts still work with either a real submodule or a vendored tree.
        """
        vendor = vendors_root(self.app_dir) / STORY_SUBMODULE
        package_init = vendor / "storyatom" / "__init__.py"
        if not package_init.is_file():
            hint = (
                "run `git submodule update --init` (see docs/VENDORS.md)"
                if not submodule_initialized(vendor)
                else "storyatom package directory is incomplete"
            )
            raise StoryAtomUnavailableError(
                f"vendors/{STORY_SUBMODULE} is not initialized at {vendor}; {hint}"
            )
        return vendor

    def _invoke(
        self,
        args: Sequence[str],
        *,
        sandbox_root: Path,
        project_id: str,
        phases: Sequence[str] = (),
    ) -> StoryAtomRunResult:
        vendor = self.vendor_dir()
        sandbox = Path(sandbox_root).resolve()
        sandbox.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env["STORYATOM_SANDBOX_ROOT"] = str(sandbox)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        command = [sys.executable, "-m", "storyatom", *[str(item) for item in args]]
        logger.info(
            "storyatom subprocess: %s (cwd=%s, sandbox env key STORYATOM_SANDBOX_ROOT, "
            "provider keys forwarded by name: XAI_API_KEY=%s DEEPSEEK_API=%s)",
            " ".join(command[:4]),
            vendor,
            "set" if env.get("XAI_API_KEY") else "missing",
            "set" if env.get("DEEPSEEK_API") else "missing",
        )
        returncode, out_text, err_text = _spawn_streaming(
            command, cwd=str(vendor), env=env, timeout=self.timeout_seconds
        )
        return StoryAtomRunResult(
            ok=returncode == 0,
            returncode=returncode,
            phases=tuple(phases),
            sandbox_dir=sandbox / project_id,
            project_id=project_id,
            stdout_tail=_tail(out_text),
            stderr_tail=_tail(err_text),
        )

    def intake(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        name: str,
        files: Sequence[Path],
        freedom: str = "",
        scope: str = "",
        frame_budget: int | None = None,
    ) -> StoryAtomRunResult:
        args: list[str] = ["intake", *[str(Path(item).resolve()) for item in files]]
        args += ["--name", name, "--project-id", project_id]
        if freedom:
            args += ["--freedom", freedom]
        if scope:
            args += ["--scope", scope]
        if frame_budget is not None and int(frame_budget) > 0:
            args += ["--frame-budget", str(int(frame_budget))]
        return self._invoke(args, sandbox_root=sandbox_root, project_id=project_id)

    def run_waves(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        waves: Sequence[str],
        frame_budget: int | None = None,
    ) -> StoryAtomRunResult:
        # --gate none: MW owns product stop/continue between stage bundles for now.
        args = [
            "run",
            "--project",
            project_id,
            "--waves",
            *[str(w) for w in waves],
            "--gate",
            "none",
        ]
        if frame_budget is not None and int(frame_budget) > 0:
            args += ["--frame-budget", str(int(frame_budget))]
        return self._invoke(
            args, sandbox_root=sandbox_root, project_id=project_id, phases=waves
        )

    def package(self, *, sandbox_root: Path, project_id: str) -> StoryAtomRunResult:
        result = self._invoke(
            ["package", "--project", project_id],
            sandbox_root=sandbox_root,
            project_id=project_id,
            phases=("package",),
        )
        wiki = result.sandbox_dir / "wiki" / "project_wiki.pdf"
        if result.ok and wiki.is_file():
            result = replace(result, wiki_pdf=wiki)
        return result


def select_intake_files(project_dir: Path | str) -> list[Path]:
    """Resolve the wire source files that story-atom intake should ingest.

    Primary selection is the onboarding declaration (``sourceFiles[]``,
    resolved under the project directory) plus ``source_files/pitch.md`` when
    present.  When the declaration yields nothing, fall back to every directly
    contained ``source_files/`` file with a story-atom-supported suffix.  Both
    paths exclude wire-internal bookkeeping names and anything under
    subdirectories (``source_files/.normalized/`` and other wire-managed
    trees stay wire-side).
    """
    root = Path(project_dir).resolve()
    source_dir = root / "source_files"
    config = read_onboarding_config(root)

    selected: list[Path] = []
    seen: set[Path] = set()

    def _add(candidate: Path) -> None:
        if not candidate.is_file():
            return
        if candidate.name in INTERNAL_SOURCE_NAMES:
            return
        if candidate.suffix.lower() not in SUPPORTED_SOURCE_SUFFIXES:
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
    return selected


def run_stage1(
    project_dir: Path | str,
    engine: StoryAtomEngine | None = None,
) -> StoryAtomRunResult:
    """Atom outline / stage 1: intake (idempotent) + stage-1 wave plan.

    Default film plan: waves ``1 2 2.5 3 3.2 3.5 4`` (through scene containers).
    Trailer/comic stop before wave 4 (containers land in stage 3).

    Intake is skipped when the sandbox already holds ``source/grid.json``
    (v1.5) or legacy ``source/source_grid.json``.
    """
    root = Path(project_dir).resolve()
    engine = engine or SubprocessStoryAtomEngine()
    config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config)
    sandbox = sandbox_root(root)
    sandbox_dir = sandbox / project_id
    scope = project_scope(root, config)
    budget = project_frame_budget_int(root, config)
    if not intake_complete(sandbox_dir):
        files = select_intake_files(root)
        if not files:
            raise StoryAtomStageError(
                f"no ingestable source files found under {root / 'source_files'}"
            )
        intake_result = engine.intake(
            sandbox_root=sandbox,
            project_id=project_id,
            name=str(config.get("projectName") or root.name),
            files=files,
            freedom=map_creative_freedom(str(config.get("creativeFreedom") or "")),
            scope=scope,
            frame_budget=budget,
        )
        if not intake_result.ok:
            return intake_result
    waves = stage_phases(scope)[0]
    result = engine.run_waves(
        sandbox_root=sandbox,
        project_id=project_id,
        waves=waves,
        frame_budget=budget,
    )
    if result.ok:
        # Waves write the SQLite store; translate reads project_graph.json.
        # Export the projection before MW harvest (wave 8 media leaves optional).
        # Soft-fail: a missing graph is recoverable via later package; never
        # fail the wave stage because export alone exploded.
        try:
            export = engine.package(sandbox_root=sandbox, project_id=project_id)
        except StoryAtomError as exc:
            logger.warning("storyatom graph export after stage 1 raised: %s", exc)
        else:
            if not export.ok:
                logger.warning(
                    "storyatom graph export after stage 1 failed (translate may be empty): %s",
                    export.stderr_tail or export.stdout_tail,
                )
    return result


def run_atom_outline(
    project_dir: Path | str,
    engine: StoryAtomEngine | None = None,
) -> StoryAtomRunResult:
    """Product name for :func:`run_stage1` — Story Atom phases 1–4 only."""
    return run_stage1(project_dir, engine)


def run_stage3(
    project_dir: Path | str,
    engine: StoryAtomEngine | None = None,
) -> StoryAtomRunResult:
    """Stage 3 against an existing stage-1 sandbox.

    Film: wave ``5`` (beats). Trailer: wave ``4`` (cuts). Comic: waves ``4 5``
    (pages + panels).
    """
    root = Path(project_dir).resolve()
    engine = engine or SubprocessStoryAtomEngine()
    config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config)
    sandbox = sandbox_root(root)
    sandbox_dir = sandbox / project_id
    scope = project_scope(root, config)
    waves = stage_phases(scope)[1]
    if not intake_complete(sandbox_dir):
        raise StoryAtomStageError(
            f"stage 3 requires the intaken story-atom sandbox at {sandbox_dir}; "
            "run stage 1 first"
        )
    if not store_checkpoint_complete(sandbox_dir):
        raise StoryAtomStageError(
            f"stage 3 ({', '.join(waves)}) requires Story Atom's authored "
            f"store.db checkpoint at {sandbox_dir}; graph/project_graph.json "
            "is a read projection and cannot resume waves; run stage 1 first"
        )
    result = engine.run_waves(
        sandbox_root=sandbox,
        project_id=project_id,
        waves=waves,
        frame_budget=project_frame_budget_int(root, config),
    )
    if result.ok:
        try:
            export = engine.package(sandbox_root=sandbox, project_id=project_id)
        except StoryAtomError as exc:
            raise StoryAtomStageError(
                f"story-atom canonical package after stage 3 raised: {exc}"
            ) from exc
        if not export.ok:
            raise StoryAtomStageError(
                "story-atom canonical package after stage 3 failed: "
                f"{export.stderr_tail or export.stdout_tail or 'no vendor detail'}"
            )
    if result.ok and not _stage3_package_complete(sandbox_dir, scope):
        try:
            from pipeline.storyatom.v15_graph import refresh_project_graph_if_store_ahead

            refresh_project_graph_if_store_ahead(sandbox_dir)
        except Exception:  # noqa: BLE001 - the completeness check below is the contract
            logger.warning(
                "stage3_store_projection_refresh_failed sandbox=%s",
                sandbox_dir,
                exc_info=True,
            )
    if result.ok and not _stage3_package_complete(sandbox_dir, scope):
        raise StoryAtomStageError(
            f"story-atom stage 3 returned success without scope {scope!r} output "
            f"in the authored package at {sandbox_dir} (film: beats; comic: "
            "pages and panels; trailer: cuts)"
        )
    return result


def run_stage4(
    project_dir: Path | str,
    engine: StoryAtomEngine | None = None,
) -> StoryAtomRunResult:
    """Stage 4: frames (6) + lenses (7) + package (8).

    Comic stage 4 skips wave 6 (no film frames) and packages panel media.
    Wave 9 is **not** here — see :func:`run_stage_video`.
    """
    root = Path(project_dir).resolve()
    engine = engine or SubprocessStoryAtomEngine()
    config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config)
    sandbox = sandbox_root(root)
    sandbox_dir = sandbox / project_id
    scope = project_scope(root, config)
    waves = stage_phases(scope)[2]
    if not intake_complete(sandbox_dir):
        raise StoryAtomStageError(
            f"stage 4 requires the intaken story-atom sandbox at {sandbox_dir}; "
            "run stage 1 first"
        )
    if not store_checkpoint_complete(sandbox_dir):
        raise StoryAtomStageError(
            f"stage 4 requires Story Atom's authored store.db checkpoint at "
            f"{sandbox_dir}; graph/project_graph.json cannot resume waves; "
            "run stage 3 first"
        )
    # Stage 3 must have authored the scope's atoms before lenses/package.
    if not stage3_complete(sandbox_dir, scope):
        raise StoryAtomStageError(
            f"stage 4 requires stage-3 atoms for scope {scope!r} at {sandbox_dir} "
            f"(film: beats; comic: pages/panels; trailer: cuts); run stage 3 first"
        )
    if not waves:
        return StoryAtomRunResult(
            ok=True,
            returncode=0,
            phases=(),
            sandbox_dir=sandbox_dir,
            project_id=project_id,
            stdout_tail=(
                f"scope {scope!r} has an empty stage-4 wave plan; nothing to run"
            ),
        )
    # Idempotence. frame_generation is authoring *then* render, and the render
    # is the only step that reaches the image provider -- so re-running waves
    # 6-8 that already landed buys nothing and risks parking the whole job
    # short of the render. See :func:`stage4_complete`.
    if stage4_complete(sandbox_dir, scope):
        logger.info(
            "storyatom stage 4 already authored every picture and its image "
            "leaf for scope %r; skipping waves %s so the render can run",
            scope,
            ",".join(str(wave) for wave in waves),
        )
        return StoryAtomRunResult(
            ok=True,
            returncode=0,
            phases=(),
            sandbox_dir=sandbox_dir,
            project_id=project_id,
            stdout_tail=(
                "stage 4 already complete: every picture carries an image_ "
                "leaf; skipped waves 6-8 so the frame render can run"
            ),
        )
    result = engine.run_waves(
        sandbox_root=sandbox,
        project_id=project_id,
        waves=waves,
        frame_budget=project_frame_budget_int(root, config),
    )
    # Wave 8 IS package. When it is in the wave list the graph projection has
    # already been written, and calling `storyatom package` again repeats the
    # single most expensive step in the stage for no new output.
    #
    # Measured on the live Orchids Gambit worker (2026-08-14): waves 6-8 ran
    # 06:02 -> 06:53 and wrote project_graph.json (13.6 MB), video_prompts.json
    # (3.9 MB) and REPORT.md; the redundant second package was then still
    # running six minutes later. That is spent against a stalled-progress
    # watchdog whose phase-5 threshold is 2100s, so the duplicate pass can be
    # the difference between finishing stage 4 and being reaped short of the
    # render -- and the render is the only step that reaches the provider.
    #
    # Stage 3 (waves ("5",)) has no package wave, so it still needs this.
    if result.ok and "8" not in {str(wave) for wave in waves}:
        try:
            export = engine.package(sandbox_root=sandbox, project_id=project_id)
        except StoryAtomError as exc:
            logger.warning("storyatom graph export after stage 4 raised: %s", exc)
        else:
            if not export.ok:
                logger.warning(
                    "storyatom graph export after stage 4 failed: %s",
                    export.stderr_tail or export.stdout_tail,
                )
    elif result.ok:
        logger.info(
            "storyatom stage 4 waves %s already include package (wave 8); "
            "skipping the duplicate graph export",
            ",".join(str(wave) for wave in waves),
        )
    return result


def run_stage_video(
    project_dir: Path | str,
    engine: StoryAtomEngine | None = None,
) -> StoryAtomRunResult:
    """Produce / video clips phase: wave 9 (``video_prompt``) only.

    Fires when MW runs clip generation — not during frame stage 4. Package
    wave 8 must already have minted ``video_`` leaves.
    """
    root = Path(project_dir).resolve()
    engine = engine or SubprocessStoryAtomEngine()
    config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config)
    sandbox = sandbox_root(root)
    sandbox_dir = sandbox / project_id
    scope = project_scope(root, config)
    waves = stage_video_waves(scope)
    if not waves:
        return StoryAtomRunResult(
            ok=True,
            returncode=0,
            phases=(),
            sandbox_dir=sandbox_dir,
            project_id=project_id,
            stdout_tail=(
                f"scope {scope!r} has no video-prompt wave (comic package path); "
                "skipping wave 9"
            ),
        )
    if not intake_complete(sandbox_dir):
        raise StoryAtomStageError(
            f"video stage requires the intaken story-atom sandbox at {sandbox_dir}; "
            "run stage 1 first"
        )
    if not store_checkpoint_complete(sandbox_dir):
        raise StoryAtomStageError(
            f"video stage requires Story Atom's authored store.db checkpoint "
            f"at {sandbox_dir}; "
            "run stage 4 (frames + package) first"
        )
    # Wave 9 patches video_ leaves minted by wave 8 package.
    if not stage4_package_complete(sandbox_dir):
        raise StoryAtomStageError(
            f"video stage (wave 9) requires stage-4 package media leaves at "
            f"{sandbox_dir}; run stage 4 (frames/lenses + package) first"
        )
    if stage_video_complete(root):
        logger.info(
            "storyatom wave 9 clip packages already provider-ready; "
            "skipping video authoring so clip render can run"
        )
        return StoryAtomRunResult(
            ok=True,
            returncode=0,
            phases=(),
            sandbox_dir=sandbox_dir,
            project_id=project_id,
            stdout_tail=(
                "stage video already complete: provider-ready clip packages exist; "
                "skipped wave 9 so clip render can run"
            ),
        )
    result = engine.run_waves(
        sandbox_root=sandbox,
        project_id=project_id,
        waves=waves,
        frame_budget=project_frame_budget_int(root, config),
    )
    # Package after wave 9 so graph/video_prompts.json lands under the project
    # sandbox (project-relative). MW clip pack reads that export — no host paths.
    if result.ok:
        try:
            export = engine.package(sandbox_root=sandbox, project_id=project_id)
            if not export.ok:
                logger.warning(
                    "storyatom graph export after wave 9 failed: %s",
                    export.stderr_tail or export.stdout_tail,
                )
        except Exception as exc:  # noqa: BLE001 — soft-fail; clip path may still synthesize
            logger.warning("storyatom graph export after wave 9 raised: %s", exc)
    return result


def package_wiki(
    project_dir: Path | str,
    engine: StoryAtomEngine | None = None,
) -> StoryAtomRunResult:
    """Run ``package`` and harvest the wiki PDF into ``reports/``.

    The harvested copy lands at ``reports/<project_name-slug>_wiki.pdf``; the
    returned result's ``wiki_pdf`` points at that copy (``None`` when the
    vendor produced no wiki).
    """
    root = Path(project_dir).resolve()
    engine = engine or SubprocessStoryAtomEngine()
    config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config)
    result = engine.package(sandbox_root=sandbox_root(root), project_id=project_id)
    if not result.ok or result.wiki_pdf is None or not Path(result.wiki_pdf).is_file():
        return replace(result, wiki_pdf=None)
    slug = project_wiki_slug(str(config.get("projectName") or root.name))
    target = root / "reports" / f"{slug}_wiki.pdf"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(result.wiki_pdf, target)
    return replace(result, wiki_pdf=target)


__all__ = [
    "DEFAULT_TIMEOUT_SECONDS",
    "INTERNAL_SOURCE_NAMES",
    "ATOM_OUTLINE_PHASES",
    "ATOM_OUTLINE_WAVES",
    "STAGE1_PHASES",
    "STAGE1_WAVES",
    "run_atom_outline",
    "STAGE3_PHASES",
    "STAGE3_WAVES",
    "SUPPORTED_SOURCE_SUFFIXES",
    "StoryAtomEngine",
    "StoryAtomError",
    "StoryAtomRunResult",
    "StoryAtomStageError",
    "StoryAtomUnavailableError",
    "SubprocessStoryAtomEngine",
    "WIRE_FREEDOM_TO_STORYATOM",
    "WIRE_SCOPE_TO_STORYATOM",
    "installed_story_atom_ref",
    "load_generation_packages",
    "intake_complete",
    "map_creative_freedom",
    "map_scope",
    "package_wiki",
    "project_frame_budget_int",
    "project_scope",
    "project_wiki_slug",
    "stage_phases",
    "stage_waves",
    "stage1_complete",
    "stage3_complete",
    "stage4_complete",
    "stage4_package_complete",
    "run_stage1",
    "run_stage3",
    "run_stage4",
    "STAGE4_PHASES",
    "STAGE4_WAVES",
    "STAGE_VIDEO_WAVES",
    "sandbox_root",
    "select_intake_files",
    "scope_authors_film_frames",
    "scope_authors_pages",
    "stage1_authors_scenes",
    "stage_video_waves",
    "stage_video_complete",
    "run_stage_video",
    "storyatom_authors_pages",
    "storyatom_project_id",
]
