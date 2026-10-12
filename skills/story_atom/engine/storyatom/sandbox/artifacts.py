"""Walking `agents/` — the one place that knows there are two layouts.

`sandbox/paths.py` says where a run *writes*. This says how a reader *finds* what
runs wrote, and it exists as its own module because two readers need it — the
diagnose recorder and `scripts/audit_prompt_cache.py` — and a compatibility rule
implemented twice is a compatibility rule that will disagree with itself.

There are exactly two shapes under one agent directory:

    agents/wave_<w>/<agent>/*.output.json            one unscoped run
    agents/wave_<w>/<agent>/<scope>/*.output.json    one scoped run, per medium

The first is what every run wrote before scopes reached the layout, and it is
still what a run that declares no scope writes today. The second is what a
per-scope run writes at a wave the medium branches at.

**Both may be present at once, and that is not a conflict to resolve.** A project
run once with no `--scope` and then again with `--scope comic` has genuinely made
two different calls at that agent, and each left its own artifacts. So this
reports what is on disk — the loose files as one run with no scope, each
subdirectory as one run with that scope — and never infers one from the other.
Nothing here falls back: a reader asking for the comic artifacts of an agent that
has none is told there are none, rather than handed the unscoped ones, because a
silently wrong prefix is the failure the scope directory was added to end.

A subdirectory is taken to be a scope by position, not by name. Validating
against the scope registry would make an artifact directory unreadable the moment
a scope is renamed, and the run that wrote it is exactly the one somebody would
then be trying to read.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from storyatom.sandbox import paths as P
from storyatom.waves.spec import WAVE_ORDER

__all__ = ["AgentArtifacts", "walk_agent_dirs"]

_OUTPUT_SUFFIX = ".output.json"


@dataclass(frozen=True)
class AgentArtifacts:
    """One agent's calls at one wave under one scope, as they sit on disk."""

    wave: str
    agent: str
    #: The medium this directory's calls were made for, or "" where the run
    #: declared none. Empty is a fact — "nobody said" — and not a default.
    scope: str
    path: Path

    @property
    def rel(self) -> str:
        """The sandbox-relative path, which is what a finding quotes."""
        return P.agent_dir(self.wave, self.agent, self.scope or None)

    def outputs(self) -> list[Path]:
        """Every `*.output.json` directly in this directory, sorted by name."""
        return sorted(self.path.glob("*" + _OUTPUT_SUFFIX))


def walk_agent_dirs(sandbox: Path) -> list[AgentArtifacts]:
    """Every agent directory under `agents/`, in wave order then agent, then scope.

    Wave order and not directory order, because a fault at wave 2 explains a
    fault at wave 6 and the reader wants them in that sequence. A wave the roster
    does not know sorts last rather than being skipped: an artifact nobody can
    place is still an artifact.

    Directories holding no artifacts at all are omitted, so an agent directory
    that contains only scope subdirectories yields one entry per scope and none
    for itself — which is what a per-scope run leaves and what a reader should
    see. `SANDBOX_DIRS` creates `agents/` up front, so an empty list here means a
    run that has not called anything yet, not a missing sandbox.
    """
    root = Path(sandbox) / P.AGENTS_DIR
    if not root.is_dir():
        return []

    found: list[tuple[int, str, str, str, AgentArtifacts]] = []
    for wave_dir in root.iterdir():
        if not wave_dir.is_dir() or not wave_dir.name.startswith("wave_"):
            continue
        wave = wave_dir.name[len("wave_"):]
        order = WAVE_ORDER.index(wave) if wave in WAVE_ORDER else len(WAVE_ORDER)
        for agent_dir in wave_dir.iterdir():
            if not agent_dir.is_dir():
                continue
            for scope, directory in _runs_in(agent_dir):
                found.append(
                    (
                        order,
                        wave,
                        agent_dir.name,
                        scope,
                        AgentArtifacts(
                            wave=wave, agent=agent_dir.name, scope=scope, path=directory
                        ),
                    )
                )
    found.sort(key=lambda row: row[:4])
    return [row[4] for row in found]


def _runs_in(agent_dir: Path) -> list[tuple[str, Path]]:
    """The runs one agent directory holds: the loose one, then one per scope.

    The unscoped entry is emitted only when there is something loose to read, so
    an agent directory that holds nothing but scope subdirectories does not also
    report an empty run with no scope — which a caller would then have to tell
    apart from a run that made no call.
    """
    runs: list[tuple[str, Path]] = []
    if any(agent_dir.glob("*" + _OUTPUT_SUFFIX)) or (agent_dir / "prefix.md").is_file():
        runs.append(("", agent_dir))
    runs.extend(
        (child.name, child)
        for child in sorted(agent_dir.iterdir(), key=lambda p: p.name)
        if child.is_dir()
    )
    return runs
