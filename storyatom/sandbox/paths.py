"""Canonical relative paths inside a project sandbox — contract §11.

One module names the layout so that nothing else has to guess at it. The v1
phase-directory map is gone with the phases: a run is now a sequence of waves,
and the artifacts a wave leaves behind are keyed by wave and agent rather than
by a position in a fixed cascade.

Two things here are worth saying out loud because they look like omissions.

**There is no `story_atom.json` alias any more.** v1 wrote the coalesced graph
twice under two names so the plan's word and the code's word could both be
right. Two files that are supposed to be identical are two files that can
disagree, and §11 names one: `graph/project_graph.json`.

**The store is a path, not a directory of paths.** `store.db` is the source of
truth and every projection under `map/`, `graph/` and `wiki/` is derived from
it. A reader that wants to know what the graph holds opens the database; a
reader that wants to *read* it opens the map. Nothing flows back the other way.

Everything here is a string relative to `sandboxes/<project>/`. Resolution
against a real directory — and the traversal check that makes it safe — belongs
to `SandboxProject.resolve`, which is the only thing that knows where the
sandbox actually is.
"""

from __future__ import annotations

from pathlib import PurePosixPath

# ---- the source of truth ---------------------------------------------------

STORE_DB = "store.db"

# ---- wave 0, intake --------------------------------------------------------

INTAKE_MANIFEST = "intake/manifest.json"
# Immutable after accept. The copy under here is *the* asset — v1 wrote images a
# second time under source/assets and then had two paths for one file, either of
# which could be the one a later wave was handed.
INTAKE_RAW = "intake/raw"

SOURCE_DIR = "source"
SOURCE_GRID_JSON = "source/grid.json"
# The coordinate substrate itself, fixed-width. Written as text as well as JSON
# because a person checking a citation reads `r0412` in a text editor, and a
# coordinate nobody can look up by hand is a coordinate nobody checks.
SOURCE_GRID_TXT = "source/grid.txt"
SOURCE_ASSETS = "source/assets"

# ---- the projections -------------------------------------------------------

# `map/<type>/<cid>.md` — read-only. Editing the markdown does not flow back;
# the assistant SDK is the write path.
MAP_DIR = "map"
GRAPH_DIR = "graph"
PROJECT_GRAPH = "graph/project_graph.json"
WIKI_DIR = "wiki"
PROJECT_WIKI_PDF = "wiki/project_wiki.pdf"
# Not in §11 and written anyway: the model is the deterministic input the PDF is
# rendered from, so a page that reads wrong can be diffed without a PDF reader.
WIKI_MODEL = "wiki/wiki_model.json"

# ---- the run's own record --------------------------------------------------

AGENTS_DIR = "agents"
GATES_DIR = "gates"

STATUS = "status.json"
USAGE = "usage.json"
REPORT = "REPORT.md"

# Additive to §11, and the same argument the gate file makes one more time: the
# thing a run learned has to outlive the process that learned it. `status.json`
# carries a problem *count*, which is a number nobody can act on; this carries
# the sentences behind it, per wave and per agent, and the runner rewrites it as
# the run goes rather than at the end — so a run that dies at wave 7 still leaves
# waves 1..6's diagnostics on disk instead of on a crashed terminal.
RUN_REPORT = "run_report.json"

#: The per-call twin of the above, beside the output it came from:
#: `agents/wave_<w>/<agent>/<target>.p<n>.problems.json`. Written for every call,
#: including a clean one, because a missing file otherwise reads the same as a
#: call whose problems were never recorded.
CALL_PROBLEMS_SUFFIX = ".problems.json"

# Additive to §11. `ask` proposes a patch set and applies nothing, so the
# proposal has to survive between two CLI invocations — a person reads it, then
# approves it by id. Keeping it on disk rather than in memory is the same
# argument the gate file makes: the thing a person was shown before they said
# go has to outlive the process that showed it.
ASKS_DIR = "asks"

#: Directories created up front so a run never fails on a missing parent, and so
#: an empty sandbox still reads as the shape it is going to take.
SANDBOX_DIRS: tuple[str, ...] = (
    INTAKE_RAW,
    SOURCE_DIR,
    SOURCE_ASSETS,
    MAP_DIR,
    AGENTS_DIR,
    GATES_DIR,
    GRAPH_DIR,
    WIKI_DIR,
    ASKS_DIR,
)


def map_page(type: str, cid: str) -> str:  # noqa: A002 - `type` is the node's word
    """`map/<type>/<cid>.md` — one document-map page."""
    return f"{MAP_DIR}/{type}/{cid}.md"


def agent_dir(wave: str, agent: str) -> str:
    """`agents/wave_<w>/<agent>/` — everything one agent left behind at one wave."""
    return f"{AGENTS_DIR}/wave_{wave}/{agent}"


def agent_prompt_bundle(wave: str, agent: str) -> str:
    """The payload as it went on the wire.

    §11 names one file per agent. The runner writes `prefix.md` for segments
    1..8 plus a `<target>.p<n>.prompt.md` per call, because a fan-out of four
    hundred frames shares one prefix by assertion and copying the manuscript
    four hundred times to record that would be storage spent proving a fact the
    prefix assertion already proved. This constant names the whole-bundle form;
    `agent_dir` is what a reader wants for a fan-out.
    """
    return f"{agent_dir(wave, agent)}/prompt_bundle.md"


def agent_output(wave: str, agent: str) -> str:
    """The agent's own bytes, verbatim — including a response that did not parse."""
    return f"{agent_dir(wave, agent)}/output.json"


def agent_usage(wave: str, agent: str) -> str:
    return f"{agent_dir(wave, agent)}/usage.json"


def gate(wave: str) -> str:
    """`gates/<wave>.json` — the payload a person was shown, and whether they released it."""
    return f"{GATES_DIR}/{wave}.json"


def gate_markdown(wave: str) -> str:
    """The same gate as a page. The JSON is what a resume reads; this is what a person reads."""
    return f"{GATES_DIR}/{wave}.md"


def ask(ask_id: str) -> str:
    """`asks/<id>.json` — one proposed patch set, awaiting a person."""
    return f"{ASKS_DIR}/{ask_id}.json"


def is_under_sandbox(rel: str) -> bool:
    """Reject path traversal; require relative path with no parent escapes."""
    p = PurePosixPath(rel.replace("\\", "/"))
    if p.is_absolute():
        return False
    return ".." not in p.parts
