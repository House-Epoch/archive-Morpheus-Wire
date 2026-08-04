"""Subprocess adapter for the vendored story-atom authoring pipeline.

Runtime code never imports from ``vendors/`` (the boundary codified in
``core/vendor_pins.py`` and ``docs/VENDORS.md``).  The vendored ``storyatom``
package therefore executes as a child process: ``sys.executable -m storyatom``
with ``cwd`` inside the submodule and an **absolute**
``STORYATOM_SANDBOX_ROOT`` pointing at ``<project_dir>/story_atom`` so project
sandboxes never pollute the vendored checkout (the vendor resolves relative
sandbox roots against its own workspace).

Engine selection: the live :class:`SubprocessStoryAtomEngine` spawns the
vendor. Unit tests inject the deterministic fixture engine in
``pipeline/storyatom/testing.py`` (repository-owned sandbox JSON) so they
never spawn the vendor.

Provider credentials (``XAI_API_KEY``, ``DEEPSEEK_API``) are forwarded through
the inherited parent environment; values are never logged or copied — only key
names appear in diagnostics.

Vocabulary mapping (wire ``projectScope`` / ``creativeFreedom`` → story-atom
``--scope`` / ``--freedom``) lives in :data:`WIRE_SCOPE_TO_STORYATOM` and
:data:`WIRE_FREEDOM_TO_STORYATOM`.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import subprocess
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Sequence

from core.vendor_pins import STORY_SUBMODULE, submodule_initialized, vendors_root
from pipeline.project_runtime_config import read_onboarding_config


logger = logging.getLogger(__name__)

# Ordered story-atom phase plans for the wire's stage delegation.
# atom_outline / stage 1 = the container pass, before the reference gate.
# stage 3 = post-reference script authoring.
# stage 4 = post-script-approval frame authoring.
#
# Story Atom no longer runs one phase list for every scope: `PHASE_ORDER` is a
# superset and each scope declares the plan its form needs
# (``storyatom/policy.py`` ``SCOPES[<key>].phase_plan``). A trailer replaces
# scenes+beats with `cut`; a comic replaces beats+frames with `pages`. The
# vendor validates ``--phases`` for membership and DAG order but does **not**
# filter it against the scope, so asking a trailer for `scenes` runs the film
# cascade and silently returns a chronological synopsis instead of a cut. The
# per-scope split therefore has to happen here.
#
# The replacements still write the graph paths they replace — `cut` writes
# ``graph/scenes.json`` and ``graph/beats.json``, `pages` writes those plus
# ``graph/frames.json`` — so the file contract translate.py reads is unchanged
# and only the stage boundaries move.
STAGE1_PHASES: tuple[str, ...] = ("world", "story", "enrich", "scenes")
ATOM_OUTLINE_PHASES: tuple[str, ...] = STAGE1_PHASES
STAGE3_PHASES: tuple[str, ...] = ("beats",)
STAGE4_PHASES: tuple[str, ...] = ("frames",)

# story-atom scope -> (stage 1, stage 3, stage 4) phase plans.
#
# trailer: `cut` selects and reorders shots from the whole graph, so it cannot
#   run until the graph exists and there is nothing for stage 1 to segment. It
#   sits at stage 3, where the film scope authors beats, and stage 1 stops
#   after `enrich`.
# comic: `pages` authors the whole issue in one pass — panels *are* the frames —
#   so it stands in for stage 3 and leaves stage 4 with nothing to run.
_SCOPE_STAGE_PHASES: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    "trailer": (("world", "story", "enrich"), ("cut",), ("frames",)),
    "comic": (("world", "story", "enrich", "scenes"), ("pages",), ()),
}


def stage_phases(storyatom_scope: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """The (stage 1, stage 3, stage 4) plans for one story-atom scope."""
    return _SCOPE_STAGE_PHASES.get(
        str(storyatom_scope or "").strip().lower(),
        (STAGE1_PHASES, STAGE3_PHASES, STAGE4_PHASES),
    )


@lru_cache(maxsize=4)
def installed_story_atom_ref(app_dir: Path | None = None) -> str:
    """The Story Atom commit actually present in this tree, or ``""``.

    ``scripts/restore_story_atom.sh`` strips ``.git`` from the runtime image, so
    it stamps the ref it installed into ``vendors/story_atom/.story_atom_ref``;
    that stamp is the authority in a deployed container. A local checkout is a
    real submodule instead, whose ``.git`` is a gitlink *file* rather than a
    directory — asking git is more reliable than reimplementing its layout.

    This exists because a version mismatch between the wire and the vendor is
    otherwise invisible: the wire sends a phase name, the vendor's argparse
    rejects it, and the only evidence is a truncated usage string. Live on
    2026-08-04 a stale image failed every trailer `cut` and comic `pages` that
    way. Cached because it cannot change within a process.
    """
    vendor = vendors_root(app_dir) / STORY_SUBMODULE
    stamp = vendor / ".story_atom_ref"
    try:
        if stamp.is_file():
            value = stamp.read_text(encoding="utf-8").strip()
            if value:
                return value
    except OSError:
        pass
    return _git_head_commit(vendor)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return ""


def _git_head_commit(repo: Path) -> str:
    """HEAD's commit for a work tree, read from git's files — never a subprocess.

    Diagnostics must not spawn processes: the story-atom fixture lanes assert
    that nothing in this module shells out (tests/test_storyatom_runner_switch),
    and a `git` binary is not guaranteed at runtime anyway.

    A submodule's ``.git`` is a *gitlink file* (``gitdir: <path>``), not a
    directory, which is why reading ``<repo>/.git/HEAD`` found nothing here.
    """
    marker = repo / ".git"
    if marker.is_dir():
        git_dir = marker
    elif marker.is_file():
        pointer = _read_text(marker)
        if not pointer.startswith("gitdir:"):
            return ""
        git_dir = (repo / pointer.split(":", 1)[1].strip()).resolve()
    else:
        return ""

    head = _read_text(git_dir / "HEAD")
    if not head:
        return ""
    if not head.startswith("ref:"):
        # Detached HEAD — a checked-out submodule pin is the usual case.
        return head
    ref_name = head.split(":", 1)[1].strip()
    direct = _read_text(git_dir / ref_name)
    if direct:
        return direct
    for line in _read_text(git_dir / "packed-refs").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == ref_name:
            return parts[0]
    return ""


def stage1_authors_scenes(wire_scope: str) -> bool:
    """Whether one wire scope's Story Atom stage 1 authors scene containers.

    A trailer's stage 1 stops after ``enrich``: the ``cut`` phase builds its
    containers at stage 3, selecting across the whole graph, so there is
    nothing to segment beforehand (see :data:`_SCOPE_STAGE_PHASES`). Readers
    that treat "no scenes yet" as "stage 1 has not finished" therefore wedge a
    trailer permanently — the job contract fails it, and the status ladder can
    never leave the phase-1 authoring window.

    Derived from the stage plans rather than a scope name list so a scope that
    later drops (or gains) ``scenes`` needs no second edit here.
    """
    return "scenes" in stage_phases(map_scope(wire_scope))[0]


def project_scope(project_dir: Path | str, config: dict | None = None) -> str:
    """The story-atom scope one wire project runs under."""
    resolved = Path(project_dir)
    if config is None:
        config = read_onboarding_config(resolved)
    return map_scope(str(config.get("projectScope") or ""))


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


class StoryAtomEngine(ABC):
    """Executable story-atom surface: intake, ordered phase runs, package."""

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
    ) -> StoryAtomRunResult:
        """Create the sandbox project and ingest source files."""

    @abstractmethod
    def run_phases(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        phases: Sequence[str],
    ) -> StoryAtomRunResult:
        """Run an ordered partial phase plan against an existing sandbox."""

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
        completed = subprocess.run(
            command,
            cwd=str(vendor),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=self.timeout_seconds,
        )
        return StoryAtomRunResult(
            ok=completed.returncode == 0,
            returncode=completed.returncode,
            phases=tuple(phases),
            sandbox_dir=sandbox / project_id,
            project_id=project_id,
            stdout_tail=_tail(completed.stdout),
            stderr_tail=_tail(completed.stderr),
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
    ) -> StoryAtomRunResult:
        args: list[str] = ["intake", *[str(Path(item).resolve()) for item in files]]
        args += ["--name", name, "--project-id", project_id]
        if freedom:
            args += ["--freedom", freedom]
        if scope:
            args += ["--scope", scope]
        return self._invoke(args, sandbox_root=sandbox_root, project_id=project_id)

    def run_phases(
        self,
        *,
        sandbox_root: Path,
        project_id: str,
        phases: Sequence[str],
    ) -> StoryAtomRunResult:
        args = ["run", "--project", project_id, "--phases", *phases]
        return self._invoke(
            args, sandbox_root=sandbox_root, project_id=project_id, phases=phases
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
    """Atom outline / stage 1: intake (idempotent) + the scope's container pass.

    Phases: ``world``, ``story``, ``enrich``, ``scenes``
    (:data:`ATOM_OUTLINE_PHASES` / :data:`STAGE1_PHASES`) for film, short-film
    and comic. A trailer stops after ``enrich`` — its containers come from the
    ``cut`` phase at stage 3, which selects across the whole graph and so has
    nothing to segment beforehand.

    Intake is skipped when the sandbox already holds
    ``source/source_grid.json`` — the vendor's own once-per-project intake
    contract.
    """
    root = Path(project_dir).resolve()
    engine = engine or SubprocessStoryAtomEngine()
    config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config)
    sandbox = sandbox_root(root)
    sandbox_dir = sandbox / project_id
    scope = project_scope(root, config)
    if not (sandbox_dir / "source" / "source_grid.json").is_file():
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
        )
        if not intake_result.ok:
            return intake_result
    return engine.run_phases(
        sandbox_root=sandbox, project_id=project_id, phases=stage_phases(scope)[0]
    )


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

    ``beats`` for film and short-film, ``cut`` for a trailer, ``pages`` for a
    comic. The required stage-1 artifact differs with the plan: `cut` builds
    its own containers from the enriched graph, so it needs
    ``graph/entities.json`` rather than the scenes a trailer never authors.
    """
    root = Path(project_dir).resolve()
    engine = engine or SubprocessStoryAtomEngine()
    config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config)
    sandbox = sandbox_root(root)
    sandbox_dir = sandbox / project_id
    scope = project_scope(root, config)
    phases = stage_phases(scope)[1]
    if not (sandbox_dir / "source" / "source_grid.json").is_file():
        raise StoryAtomStageError(
            f"stage 3 requires the intaken story-atom sandbox at {sandbox_dir}; "
            "run stage 1 first"
        )
    required = "graph/entities.json" if "cut" in phases else "graph/scenes.json"
    if not (sandbox_dir / required).is_file():
        raise StoryAtomStageError(
            f"stage 3 ({', '.join(phases)}) requires stage-1 output at "
            f"{sandbox_dir / required}; run stage 1 first"
        )
    return engine.run_phases(
        sandbox_root=sandbox, project_id=project_id, phases=phases
    )


def run_stage4(
    project_dir: Path | str,
    engine: StoryAtomEngine | None = None,
) -> StoryAtomRunResult:
    """Stage 4: ``frames`` after the script/beat approval gate.

    A comic has no stage 4 — its ``pages`` pass already authored the panels and
    wrote ``graph/frames.json``, so re-running `frames` would overwrite the
    issue with per-event shots. The call is a no-op that reports the frames
    stage-3 produced.
    """
    root = Path(project_dir).resolve()
    engine = engine or SubprocessStoryAtomEngine()
    config = read_onboarding_config(root)
    project_id = storyatom_project_id(root, config)
    sandbox = sandbox_root(root)
    sandbox_dir = sandbox / project_id
    scope = project_scope(root, config)
    phases = stage_phases(scope)[2]
    if not (sandbox_dir / "source" / "source_grid.json").is_file():
        raise StoryAtomStageError(
            f"stage 4 requires the intaken story-atom sandbox at {sandbox_dir}; "
            "run stage 1 first"
        )
    if not (sandbox_dir / "graph" / "beats.json").is_file():
        raise StoryAtomStageError(
            f"stage 4 requires stage-3 beat output at {sandbox_dir / 'graph' / 'beats.json'}; "
            "run stage 3 first"
        )
    if not phases:
        return StoryAtomRunResult(
            ok=True,
            returncode=0,
            phases=(),
            sandbox_dir=sandbox_dir,
            project_id=project_id,
            stdout_tail=(
                f"scope {scope!r} authors frames in its stage-3 phase; "
                "stage 4 has nothing to run"
            ),
        )
    return engine.run_phases(
        sandbox_root=sandbox, project_id=project_id, phases=phases
    )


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
    "STAGE1_PHASES",
    "run_atom_outline",
    "STAGE3_PHASES",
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
    "map_creative_freedom",
    "map_scope",
    "package_wiki",
    "project_scope",
    "project_wiki_slug",
    "stage_phases",
    "run_stage1",
    "run_stage3",
    "run_stage4",
    "STAGE4_PHASES",
    "sandbox_root",
    "select_intake_files",
    "stage1_authors_scenes",
    "storyatom_project_id",
]
