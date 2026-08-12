"""Segments 7, 8 and 9.5 — what this agent is for, the shape its answer takes,
and the one-paragraph restatement that lands last.

Contract §7. Three functions, and the whole of their job is assembly: read the
files, put them in one order, hand back a string. Nothing here decides anything
about content.

**The order is the point, and the standing instruction is last.** A role prompt
is four pieces — the agent's own role file, the scope's overlay on it, the
freedom directive, and the standing instruction. The first three narrow, from
"you are the cast agent" down to how far this run may travel from its source. The
fourth is identical for every agent in the system, which is exactly why it closes
the segment: it is the part that says *nothing you write will be corrected*, and
it reads as the last word rather than as preamble somebody else wrote. Putting it
first would also make five agents' segment 7 open with the same paragraph and
diverge afterwards, which buys nothing — the shared prefix ends at segment 6 by
construction, because segment 7 is the per-agent segment.

**The resolved run policy used to be the fourth of five pieces, and it is not
here any more.** It is composed from the freedom tier, the scope and the source
size and from nothing about the agent, so it was twenty-nine byte-identical
copies of one string sitting in the one segment the cache cannot share — and it
sat *after* the role prompt's failure-mode section, which is the recency
position, where it contradicts about eleven role prompts outright. It tells
`lore_agent` invention is allowed where the role says leave the gap,
`chrono_agent` to merge until it fits where the role says an index has no
ceiling, and `location_agent` to write cardinal views and unevidenced
atmosphere, which are that agent's two most emphasised prohibitions. It is
segment 2.5 now, in the shared region, read once as run framing. See
`context.assembly`.

**`role_anchor` is what fills the slot it left.** A payload is 78k–150k tokens
with the agent's job at segment 7, in the middle. Segment 9.5 is two hundred to
three hundred tokens of that job restated immediately before the ask: the
opening line, the first named failure, the one namespace. It is **derived from
the role prompt text itself** rather than written per agent, so there is no
second document to keep in step — a summary that can disagree with the thing it
summarises is worse than no summary, because it is read last.

**A missing role file raises, and the error names the file.** There is no
generic fallback and there must not be one. Segment 7 is the segment that says
what the agent is for; substituting a plausible stand-in produces a well-formed
call that asks a strong model to do nothing in particular, at full price, and
hands back something that looks like an answer. `agent_prompts/roles/` is
written by hand, one file per agent, and a file that is not there is a fact to
report before the call is made rather than after it is billed.

The output mandate is **composed from the agent's own spec** rather than read
from a file. There is no per-agent mandate on disk, and the one v1 file
(`agent_prompts/output_mandate.md`) is written for a pipeline that no longer
exists — it names the world phase, the enrichment phase and `cast_age_state`
pointers, none of which v1.5 has. What segment 8 has to say is the envelope, and
the envelope is the same for every agent apart from four facts the spec already
carries: which namespaces this agent may mint in, whether it emits nodes or
patches, which fields it patches, and — for the two agents that make a roster
call — whether that roster is a set of nodes or a plan. Deriving those means the
mandate cannot tell an agent it owns a namespace the roster gave to somebody
else.

**The fourth of those was missing and it cost a run.** The envelope offered
`nodes[]` and nothing else, so `dlgx_agent`'s roster call — which declares
*exchanges*, a fan-out unit nothing in the graph points at — had nowhere legal to
put its rows and made them look like nodes, minting an id for each. Twelve
`dlgx_ex_0001`-shaped ids reached the store, none of them a number in an ordinal
namespace. The fix is not a reader that recognises a roster row and declines to
write it — that would be code deciding what an agent meant. It is `ROSTER_KEY`,
so that an agent asked for a plan has somewhere to put one.

**Where `agent_prompts/examples/<agent>.json` exists, it is embedded verbatim and
it goes last.** A prose description of a JSON shape is a shape a strong model
infers and a cheap model approximates, and waves 5 and 6 are the cheap model and
by a long way the largest generation in the system: a `beat_agent` that returns
`{"beats": [...]}` because the mandate said the word "beats" produces a
well-formed document with no `nodes` key, which the runner records and writes
nothing from — once per scene, in parallel, with nothing able to correct it. The
generic mandate above it stays: it is what says how an edge is shaped, what
`has_more` means and that a key nobody named is kept. The example is what says
which keys. It sits at the end of segment 8 for the same reason the standing
instruction sits at the end of segment 7 — the next thing the model reads after
it is segment 9, the chunk it has to apply the shape to.

The example is embedded **verbatim**, not re-serialised. What is checked is that
it parses; a file that does not is a `MalformedExample` naming the path, raised
before the call is billed rather than after a cheap model has been taught
malformed JSON four hundred times. The prose around it is derived from the
document itself — the tag namespaces it names are the ones the example carries —
so the mandate cannot describe a shape the example does not have.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from storyatom.canon import TAG_VOCABULARY
from storyatom.config import WORKSPACE_ROOT
from storyatom.context.standing import STANDING_INSTRUCTION
from storyatom.waves.spec import (
    AGENTS,
    NODES,
    PATCH_TARGETS,
    PATCHES,
    ROSTER_PLAN,
    AgentSpec,
)

if TYPE_CHECKING:  # annotation only; policy imports nothing from this package
    from storyatom.policy import RunPolicy

__all__ = [
    "BODY_KEY",
    "CID_KEY",
    "EDGES_KEY",
    "HAS_MORE_KEY",
    "NODES_KEY",
    "PATCHES_KEY",
    "ROSTER_KEY",
    "TAGS_KEY",
    "RUN_SCOPED_TAG",
    "MalformedExample",
    "MissingRolePrompt",
    "PromptSet",
    "default_prompts",
    "example_document",
    "output_mandate",
    "role_anchor",
    "role_prompt",
]


# The envelope. Declared here, in the module that *tells* an agent what to
# return, and imported by `agents/runner.py`, which reads what was declared. Two
# copies of a key name is two protocols that agree until the day they do not.
NODES_KEY = "nodes"
EDGES_KEY = "edges"
PATCHES_KEY = "patches"
HAS_MORE_KEY = "has_more"
CID_KEY = "cid"
BODY_KEY = "body"
TAGS_KEY = "tags"

# The fourth top-level key, and it exists because leaving it out cost a run. An
# agent whose roster call declares FAN-OUT UNITS rather than nodes had only
# `nodes[]` to answer in, so it made its roster rows look like nodes and minted
# an id for each — twelve ids in an ordinal namespace, none of them a number,
# none of them anything the graph points at. A roster is planning data. It gets
# its own key so that returning one is not the same act as declaring a node.
ROSTER_KEY = "roster"

_JOIN = "\n\n"


class MalformedExample(ValueError):
    """`agent_prompts/examples/<agent>.json` is on disk and does not parse.

    Raised before the call is billed rather than after a cheap model has been
    taught malformed JSON four hundred times. The message names the path,
    because the fix is to that file and to nothing else.
    """


class MissingRolePrompt(FileNotFoundError):
    """`agent_prompts/roles/<agent>.md` is not on disk.

    A `FileNotFoundError` rather than a bespoke error because that is what it
    is, and because a caller that wants to say "the prompt set is incomplete"
    should be able to catch it beside every other missing file.
    """


@dataclass(frozen=True)
class PromptSet:
    """One prompt directory, resolved. The runner carries one of these.

    A class as well as the two module functions because `WaveRunner` takes a
    `prompts` object (contract §6) and a run against a checked-out prompt set
    should not have to reach through global config to find it. The module
    functions are the contract's signature and delegate here.
    """

    prompts_dir: Path

    @property
    def roles_dir(self) -> Path:
        return self.prompts_dir / "roles"

    @property
    def examples_dir(self) -> Path:
        return self.prompts_dir / "examples"

    def role_path(self, agent: str) -> Path:
        return self.roles_dir / f"{agent}.md"

    def example_path(self, agent: str) -> Path:
        return self.examples_dir / f"{agent}.json"

    def overlay_path(self, agent: str, policy: "RunPolicy") -> Path:
        """The scope's re-brief of this agent, if the scope wrote one.

        A trailer beat and a comic beat are different jobs, not the same job at
        a different size, and an overlay lets a scope say so without forking the
        base role file.
        """
        return self.prompts_dir / "scope" / policy.scope.overlay_dir() / f"{agent}.md"

    def freedom_path(self, policy: "RunPolicy") -> Path:
        return self.prompts_dir / "creative" / f"{policy.freedom.tier}.md"

    # ---- segment 7 ------------------------------------------------------

    def role_prompt(self, agent: str, policy: "RunPolicy") -> str:
        """Assemble segment 7 for one agent under one run policy.

        The resolved run policy is deliberately **not** here. It is composed from
        the policy and the source size and from nothing about the agent, so it
        belongs in the shared region, and it rides at segment 2.5. What is left
        here is the four pieces that are genuinely about this agent or about how
        far this run may travel, closing on the standing instruction.
        """
        role = _read(self.role_path(agent))
        if role is None:
            raise MissingRolePrompt(
                f"segment 7 for {agent} is {self.role_path(agent)}, and that file is "
                f"not there. Nothing substitutes for it: a role prompt is the segment "
                f"that says what the agent is for, and a generic stand-in produces a "
                f"well-formed call that asks a strong model to do nothing in "
                f"particular and hands back something that reads like an answer."
            )

        parts: list[str] = [role]

        overlay = _read(self.overlay_path(agent, policy))
        if overlay:
            parts.append(overlay)

        # The freedom tier's own directive text. Omitted rather than replaced
        # when the file is absent: the resolved-policy block at segment 2.5
        # carries this tier's directive, failure mode, prevention and dialogue
        # permissions already, so nothing is lost, and inventing a substitute
        # would be this module deciding how far a run may travel from its source.
        freedom = _read(self.freedom_path(policy))
        if freedom:
            parts.append(freedom)

        # Last, and identical for every agent in the system. Point 7 of it is
        # the sentence that changes behaviour most, and it lands hardest as the
        # closing word of the segment.
        parts.append(
            "# THE STANDING INSTRUCTION (identical for every agent in this system)\n\n"
            + STANDING_INSTRUCTION
        )
        return _JOIN.join(part.strip() for part in parts if part.strip())

    # ---- segment 8 ------------------------------------------------------

    def example_document(self, agent: str) -> str | None:
        """This agent's worked example, verbatim, or None where there is no file.

        Verbatim rather than re-serialised: the file on disk is what a reviewer
        reads and what the model is taught, and two renderings of it would drift.
        What is checked is that it parses — a file that does not is a
        `MalformedExample`, raised here rather than discovered downstream in the
        shape of four hundred cheap calls that copied it.
        """
        raw = _read(self.example_path(agent))
        if raw is None:
            return None
        try:
            json.loads(raw)
        except json.JSONDecodeError as exc:
            raise MalformedExample(
                f"{self.example_path(agent)} is the worked example embedded in "
                f"{agent}'s output mandate, and it does not parse: {exc}. It is "
                f"the shape every call of this agent is taught, so it is fixed "
                f"before the wave runs rather than after."
            ) from exc
        return raw

    def output_mandate(self, agent: str) -> str:
        """Assemble segment 8 — the envelope, with this agent's own facts in it."""
        return _with_example(
            _mandate_body(agent), agent, self.example_document(agent)
        )


def default_prompts() -> PromptSet:
    """The repo's own `agent_prompts/`.

    Derived from `WORKSPACE_ROOT` rather than from `load_config()` so that
    resolving a role prompt does not read the environment, start a dotenv load,
    or fail because a provider key is unset.
    """
    return PromptSet(prompts_dir=WORKSPACE_ROOT / "agent_prompts")


def role_prompt(agent: str, policy: "RunPolicy") -> str:
    """Contract §7. See `PromptSet.role_prompt`."""
    return default_prompts().role_prompt(agent, policy)


def example_document(agent: str) -> str | None:
    """The repo's worked example for this agent. See `PromptSet.example_document`."""
    return default_prompts().example_document(agent)


# --------------------------------------------------------------------------- #
# Segment 9.5 — the role anchor
# --------------------------------------------------------------------------- #

#: The heading every role prompt in `agent_prompts/roles/` puts its failure modes
#: under. All thirty carry it, which is what makes the anchor derivable rather
#: than written. A role file that drops it loses its failure clause and keeps the
#: rest — the anchor degrades, it never guesses.
FAILURE_HEADING = "## How you will go wrong"

# Enough for one restated job and one restated failure and no more. The anchor is
# two hundred to three hundred tokens by design: long enough to carry the
# sentence that changes behaviour, short enough that it cannot become a second
# role prompt competing with the first.
_JOB_LIMIT = 480
_FAILURE_LIMIT = 620


def role_anchor(agent: str, role_text: str) -> str:
    """Segment 9.5 — this agent's job, its worst failure and its namespace.

    A payload is 78k–150k tokens and the agent's actual job is at segment 7, in
    the middle of it. This is the last thing read before the ask, and it is
    **derived from `role_text` itself**: the opening line the role prompt leads
    with, and the first failure it names under its own failure heading. Nothing
    here is authored, so there is no second document to keep in step — a
    restatement that can drift from what it restates is worse than none, because
    it is the one in the recency position.

    `role_text` is the assembled segment 7, not the file on disk. Deriving from
    the string that is about to be sent is the only arrangement in which the
    anchor cannot summarise a prompt this call is not carrying.

    The namespace clause is the one part read off the spec rather than the prose,
    because the prose is where an agent is most likely to be told it owns
    something the roster gave somebody else. An agent the roster does not carry
    gets the clause omitted rather than invented: `output_mandate` already refuses
    that agent outright, before the call is billed, and a restatement is not the
    place to raise a second time.
    """
    job = _clip(_opening_line(role_text), _JOB_LIMIT)
    failure = _clip(_first_failure(role_text), _FAILURE_LIMIT)
    namespace = _namespace_clause(agent)
    if not job and not failure and not namespace:
        return ""

    lines = [
        "Nothing new — this is segment 7 in three lines, put where the payload "
        "actually ends. Where it and the role prompt differ, the role prompt is "
        "the text and this is the summary.",
        "",
    ]
    if job:
        lines += [f"**What you answer.** {job}", ""]
    if failure:
        lines += [f"**How this goes wrong.** {failure}", ""]
    if namespace:
        lines += [f"**What is yours.** {namespace}", ""]
    return "\n".join(lines).rstrip()


def _opening_line(role_text: str) -> str:
    """The first paragraph of prose, past the `# <agent>` heading.

    Every role prompt opens the same way — the agent's name as an h1, then one
    paragraph saying which wave it runs at, in what shape, and what question it
    answers. That paragraph is the agent's job in the agent's own words, which is
    exactly what the anchor needs and exactly what nobody should be retyping.
    """
    collected: list[str] = []
    for raw in role_text.splitlines():
        line = raw.strip()
        if not line:
            if collected:
                break
            continue
        if line.startswith("#"):
            if collected:
                break
            continue
        collected.append(line)
    return " ".join(collected)


def _first_failure(role_text: str) -> str:
    """The first failure named under `## How you will go wrong`.

    Two shapes are in use across the thirty role prompts and both are handled:
    an `### ` subheading with its paragraph under it, and a paragraph that opens
    with the claim in bold. Whichever comes first is the one the role prompt put
    first, and the role prompts put their characteristic failure first.
    """
    start = role_text.find(FAILURE_HEADING)
    if start < 0:
        return ""
    body = role_text[start + len(FAILURE_HEADING):]
    title = ""
    collected: list[str] = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            if collected:
                break
            continue
        if line.startswith("####") or line.startswith("## "):
            # A second section began before any prose did. Nothing was named.
            break
        if line.startswith("###"):
            if collected or title:
                break
            title = line.lstrip("#").strip()
            continue
        collected.append(line)
    paragraph = " ".join(collected)
    if title and paragraph:
        return f"{title} — {paragraph}"
    return title or paragraph


def _namespace_clause(agent: str) -> str:
    """What this agent may write, off the spec — one sentence, no more.

    Read from `AGENTS` rather than from the role prompt's prose. The prose is
    where the mistake lives: an agent's own file is the document most likely to
    discuss a neighbouring namespace at length, and a summary taken from it is a
    summary that can hand an agent somebody else's prefix in the last thing it
    reads.
    """
    spec = AGENTS.get(agent)
    if spec is None:
        return ""
    if spec.emits == PATCHES:
        fields = ", ".join(f"`{name}`" for name in spec.patch_fields)
        targets = _patch_target_labels(spec)
        if spec.name == "video_prompt_agent":
            return (
                f"You mint nothing and you have no prefix. You patch {fields} on every "
                f"`video_` leaf under your container, with a distinct frame-local plan "
                f"on each, and no other field or node. Wave 7 is closed; your inputs are "
                f"the complete container, every frame/edge, all media leaves, `mov_` "
                f"movement/action/performance, atmosphere, sound, cast, and dialogue."
            )
        return (
            f"You mint nothing and you have no prefix. You patch {fields} on the "
            f"{targets} nodes listed in your slice, and no other field and no other "
            f"node. Three sibling lenses are writing the rest of those nodes right "
            f"now; a patch outside your own field is refused and reported."
        )
    minted = ", ".join(f"`{prefix}`" for prefix in spec.namespaces)
    return (
        f"You mint in {minted} and nowhere else. Every id in `{CID_KEY}`, on every "
        f"node. An id in another agent's prefix is not corrected — it is stored in a "
        f"namespace you do not own, and it dangles."
    )


def _clip(text: str, limit: int) -> str:
    """`text`, cut at the last sentence end that fits, with an ellipsis if cut.

    Cut at a sentence rather than at a character so the anchor never ends
    mid-clause: half a prohibition read last is worse than none, because it reads
    as a whole one. Where no sentence fits, the whole first sentence is kept —
    over the limit rather than mangled.
    """
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text.rfind(". ", 0, limit + 1)
    if cut <= 0:
        end = text.find(". ")
        return text if end < 0 else text[: end + 1]
    return text[: cut + 1] + " …"


def output_mandate(agent: str) -> str:
    """Contract §7, segment 8: the JSON envelope this agent's answer arrives in.

    Composed from `AGENTS[agent]`, so the namespaces it names are the namespaces
    the roster gave this agent and the patch fields it names are the fields wave
    7 made disjoint. An agent the roster does not carry raises rather than
    receiving a generic mandate — a call built for an agent nothing dispatches is
    a bug worth seeing before it is billed.

    The agent's worked example is appended last. A prose description of a JSON
    shape is a shape a strong model infers and a cheap model approximates, and
    the live run proved the prose alone is not enough at any tier: `viewer_agent`
    runs on the strong model and still keyed all thirty-nine of its nodes
    `vw_id`, because segment 7 called the field that and segment 8 called it
    `cid`. The example is the third document, it is unambiguous, and it is the
    last thing read before the payload.
    """
    return _with_example(_mandate_body(agent), agent, example_document(agent))


def _mandate_body(agent: str) -> str:
    """The mandate without its example — the part composed from the spec alone."""
    spec = AGENTS.get(agent)
    if spec is None:
        raise ValueError(
            f"{agent!r} is not in the v1.5 roster, so there is no spec to write an "
            f"output mandate from. The roster is `storyatom/waves/spec.py`; "
            f"`assistant_agent` is deliberately not in it, because it sits outside "
            f"the wave model and is invoked by a person rather than dispatched."
        )
    if spec.emits == PATCHES:
        return _patch_mandate(spec)
    return _node_mandate(spec)


# --------------------------------------------------------------------------- #
# The two mandates
# --------------------------------------------------------------------------- #

_VERBATIM = (
    "Everything you return is stored exactly as you wrote it. No code corrects an "
    "id, coerces a shape, fills a default, dedupes a list or re-asks because an "
    "answer looked wrong. A key nobody named below is kept verbatim; a key that is "
    "missing stays missing."
)


def _node_mandate(spec: AgentSpec) -> str:
    minted = ", ".join(f"`{prefix}`" for prefix in spec.namespaces) or "your own prefix"
    # The exact key this agent is most likely to write instead, named so the
    # sentence refuses the one spelling rather than a generic class of them. The
    # role prompt's prose calls the id `vw_id`; the key is `cid`, and an agent
    # reading two documents needs the disagreement resolved by name.
    wrong = ", ".join(f"`{prefix}id`" for prefix in spec.namespaces) or "`<prefix>_id`"
    return f"""# OUTPUT — the shape (binding)

Return **one** JSON object and nothing else: no markdown fence, no commentary, no
prose outside the object.

```json
{{
  "{NODES_KEY}": [ … ],
  "{EDGES_KEY}": [ … ],
  "{HAS_MORE_KEY}": false
}}
```

{_VERBATIM}

## `{CID_KEY}` — the one key that decides whether a node exists

**Every object in `{NODES_KEY}[]` carries `{CID_KEY}`, spelled exactly that.** Not
{wrong}, not `id`, not `name`. Your role prompt discusses that id in prose and may call
it {wrong} there; the **key you write in the JSON** is `{CID_KEY}`, on every node,
without exception.

**A node with no `{CID_KEY}` is not written.** There is no id to store it under and
nothing here mints one for you — the object is kept verbatim in the recorded output and
it never reaches the graph. Nothing re-asks you. Nothing repairs it. The call returns,
the wave reports done, and the namespace is empty.

That is not hypothetical. A run lost an agent's **entire output** to this: thirty-nine
nodes, correct in every other respect, each one keyed `vw_id` instead of `{CID_KEY}`.
All thirty-nine were rejected, nothing was written, and the four waves downstream read
an empty namespace and composed around a hole nobody could see until the piece was
finished. Getting this key right is worth more than everything else on this page.

## `{NODES_KEY}[]` — one object per node you declare

| key | |
|---|---|
| `{CID_KEY}` | **required.** The id you mint, in {minted}. A node with no `{CID_KEY}` cannot be written and is reported instead. |
| `{BODY_KEY}` | optional prose. The node's descriptive text, written out in full. |
| `{TAGS_KEY}` | optional `{{namespace: value}}` from the closed tag vocabulary. |
| `{EDGES_KEY}` | optional list, in the shape below, with `from` implied to be this node. |
| anything else | **yours.** Every other key is a field of the node and is stored exactly as written, in the order you wrote it. |

Mint only in {minted}. An id in another agent's prefix is not corrected — it is
stored as a node in a namespace you do not own, and it dangles.

## `{EDGES_KEY}[]` — what points at what

```json
{{"from": "<cid>", "to": "<cid>", "type": "cites", "evidence": "why", "span": [412, 428]}}
```

`type` is the relation — `participates_in`, `cites`, `belongs_to`, `depicts`,
`owns`, `delivers`. `span` is a row range, inclusive, and is optional. An edge
pointing at an id nobody declared is **kept**, because that is the most
informative row in the graph: it is you naming something an earlier wave left
out, and it is reported rather than deleted.

## `{HAS_MORE_KEY}` — the record that you did not finish

**This is your only call.** Nothing continues you, nothing re-asks you, and no
later call goes back for what you leave out. Whatever is not in this answer is
not in the graph, and the waves after you will read your namespace as complete
because a short answer looks exactly like a finished one.

So `{HAS_MORE_KEY}` asks for nothing. It must be a JSON boolean. `false` says you
finished the job in your role prompt. `true` says **you did not finish it** — it
is recorded against this run as a fault with your name on it, and no second call
is made, because there is no second call. Do not budget your answer, do not stop
early meaning to carry on, and do not shorten anything to make it fit.
{_roster_mandate(spec)}"""


def _roster_mandate(spec: AgentSpec) -> str:
    """The extra section for an agent whose first call is a roster call.

    It is in **segment 8**, which is part of the prefix and therefore identical
    for the roster call and for every call behind it. So it describes both
    shapes and says which ask uses which, rather than being swapped per call —
    varying it would move the prefix mid-fan-out, which is the one failure
    `waves/runner` stops the run on.

    Two rosters, two sections, and the difference is read off the spec. Telling
    an agent whose roster mints nothing that its rows are nodes is exactly the
    instruction that produced twelve ids in an ordinal namespace with `ex_0001`
    where the number goes.
    """
    if spec.roster_emits == NODES:
        return f"""
## Your first call is the roster call, and its rows are nodes

It declares the whole set with all of it in view, because containment and scale
cannot be decided one item at a time. Those rows go in `{NODES_KEY}[]` in the shape
above, each with the `{CID_KEY}` you mint. Every call after this one is handed one of
them back and writes that one out in full.
"""
    if spec.roster_emits != ROSTER_PLAN:
        return ""
    unit = spec.roster_unit or "unit"
    return f"""
## Your first call is the roster call, and it does NOT return nodes

A roster row is **not a node**. Nothing in the graph points at one, nothing mints
an id for one, and it belongs to no namespace: it exists to divide this job into
calls and it has no further job once the lines are written. So it does not go in
`{NODES_KEY}[]`. It has its own key:

```json
{{
  "{ROSTER_KEY}": [ {{ "{unit}": 1, … }}, {{ "{unit}": 2, … }} ],
  "{NODES_KEY}": [],
  "{HAS_MORE_KEY}": false
}}
```

`{NODES_KEY}` is empty on the roster call — you mint nothing here. The fields of a row
are the ones your role prompt lists, and **none of them is a `{CID_KEY}`**.

`{unit}` is an **integer**: `1`, `2`, `3`. Never `"{unit}_01"`, never `"ex_0001"`,
never any string with an underscore and digits in it. That shape is the shape of
an ordinal id, so a rehydrator sweeping for ids and a dangling check looking for
their nodes would both go hunting for something that must never exist.

This roster is recorded and it is read to plan the calls behind it. **It is never
stored.** Every call after this one is about one {unit} and returns its lines in
`{NODES_KEY}[]` exactly as described above.
"""


def _patch_target_prefixes(spec: AgentSpec) -> tuple[str, ...]:
    """Namespaces this patch lens may write to."""
    if spec.name == "video_prompt_agent":
        return ("video_",)
    return PATCH_TARGETS


def _patch_target_labels(spec: AgentSpec) -> str:
    return ", ".join(f"`{prefix}`" for prefix in _patch_target_prefixes(spec)) or "a node"


def _patch_mandate(spec: AgentSpec) -> str:
    fields = ", ".join(f"`{name}`" for name in spec.patch_fields) or "your own field"
    targets = _patch_target_labels(spec)
    if spec.name == "video_prompt_agent":
        return f"""# OUTPUT — the shape (binding)

You patch fields on nodes that already exist. You mint nothing.

Return **one** JSON object and nothing else: no markdown fence, no commentary, no
prose outside the object.

```json
{{
  "{PATCHES_KEY}": [
    {{"{CID_KEY}": "video_frame_scene_0003_0001", "field": "video_prompt", "value": "<clip 1, local 0-10s prompt>"}},
    {{"{CID_KEY}": "video_frame_scene_0003_0001", "field": "video_extension_prompts", "value": ["<clip 2 local prompt>"]}},
    {{"{CID_KEY}": "video_frame_scene_0003_0001", "field": "video_prompt_plan", "value": {{"format": "storyatom.video_prompt_plan.v2", "clip_count": 2, "clips": [{{"index": 1, "duration_s": 10.0}}, {{"index": 2, "duration_s": 4.0}}]}}}}
  ],
  "{HAS_MORE_KEY}": false
}}
```

{_VERBATIM}

## The two keys that decide whether a patch lands

**`{CID_KEY}` and `field`, spelled exactly that, on every patch.** A patch missing
either one is **not written**: it is kept verbatim in the recorded output and the field
it aimed at is untouched.

**`field` is one of {fields} and nothing else.** Patch all three fields on every
`video_*`. Values are distinct per picture; never copy one frame's prompt to another.

## `{PATCHES_KEY}[]`

| key | |
|---|---|
| `{CID_KEY}` | **required.** A {targets} leaf for a picture in your container (`video_{{frame}}`). Must already exist (wave-8 package). |
| `field` | **required.** One of {fields}. |
| `value` | **required.** String for `video_prompt`; ordered string list for `video_extension_prompts`; timing object for `video_prompt_plan`. |

**Inputs in segment 9:** the complete container, every ordered frame and edge, all
package leaves (`video_`, `sound_`, `image_`), and resolved `mov_`, dialogue, cast,
and atmosphere nodes. Do not shorten this to the apparent subject of one frame.

Every prompt owns one clip and starts its timestamps at `0.00`. A clip is at most
10 seconds. Put overflow dialogue/action into the next ordered extension prompt,
grounded on the previous tail frame. Timestamp dialogue separately from action.

**A patch at anything but a {targets} node is refused**, including the `scene_` /
`page_` / `cut_` itself and bare `frame_` nodes.

## `{HAS_MORE_KEY}`

**This is your only call for this container.** `false` means every `video_*` got
all three fields and every required continuation. `true` records that you did not
finish — no second call.
"""

    example_cid = "frame_scene_0012_0003"
    example_field = "position"
    return f"""# OUTPUT — the shape (binding)

You patch fields on nodes that already exist. You mint nothing.

Return **one** JSON object and nothing else: no markdown fence, no commentary, no
prose outside the object.

```json
{{
  "{PATCHES_KEY}": [
    {{"{CID_KEY}": "{example_cid}", "field": "{example_field}", "value": …}}
  ],
  "{HAS_MORE_KEY}": false
}}
```

{_VERBATIM}

## The two keys that decide whether a patch lands

**`{CID_KEY}` and `field`, spelled exactly that, on every patch.** A patch missing
either one is **not written**: it is kept verbatim in the recorded output and the field
it aimed at is untouched. Nothing re-asks you and nothing repairs it — the call returns,
the wave reports done, and that field still holds whatever it held before.

**`field` is one of {fields} and nothing else.** It is the *name of the field on the
node*, not the name of a key inside the value you are writing. Your role prompt's table
describes what goes **inside `value`**; every one of those names is a key in that
object, and naming one of them as `field` is refused. One patch per node per field, with
the whole of the table in `value`.

## `{PATCHES_KEY}[]`

| key | |
|---|---|
| `{CID_KEY}` | **required.** One of the {targets} nodes listed in your slice at segment 9, and nothing else. It must already exist; a patch at an id nobody declared is reported, not created. |
| `field` | **required.** One of {fields} — the field this lens owns. Never a key from inside `value`. |
| `value` | **required.** Whatever the field holds. Any JSON value, stored as written. |

You own {fields} and nothing else. Three other lenses are patching the same nodes
right now, each on its own disjoint field, which is the only reason four passes
over one chunk need no merge step. A patch on a field outside your own is refused
and reported — it would be overwriting a sibling you cannot see.

**A patch at anything but a {targets} node is refused too**, including the chunk
you were asked about. Your frames are in segment 9; the chunk, and every registry
above it, is read into the shared prefix that all of this fan-out's other calls
are assembled from right now, so a write there moves that prefix underneath calls
already in flight and stops the run. If your slice lists no frames, patch nothing
and say so — there is no node above them for the answer to go on instead.

A field a person has locked is refused as well, and reported. That is the lock
working: somebody decided that value by hand and a re-derivation is exactly the
write it exists to stop. Read it as given and write around it.

## `{HAS_MORE_KEY}` — the record that you did not finish

**This is your only call for this chunk.** Nothing continues you and nothing
re-asks you: a frame you do not patch here keeps whatever it held before, and no
later call comes back to it.

`{HAS_MORE_KEY}` asks for nothing. It must be a JSON boolean. `false` says you
patched every frame in your slice that needed it. `true` says **you did not** —
it is recorded against this run as a fault with your name on it, and no second
call is made, because there is no second call.
"""


def _with_example(mandate: str, agent: str, example: str | None) -> str:
    """The mandate, with the agent's worked example fenced onto the end of it.

    Nothing is substituted when there is no example: an invented one would be
    this module deciding what the agent's fields are called, which is exactly
    the authority constraint 1 denies the mechanical layer. A missing example is
    a missing file to write, not a gap to fill at assembly time.

    It goes **last** for the same reason the standing instruction closes segment
    7 — the next thing the model reads after it is segment 9, the chunk it has
    to apply the shape to.

    One example, and an agent with a **planning roster** has two shapes to
    arrive in — so the example is the one that carries the work, and the heading
    says which call it is. A single document cannot show both without showing an
    answer that is legal in neither: a roster call has `nodes` empty, and no
    other call has a roster at all. The roster's own envelope is written out in
    the section above rather than left to be inferred from an example that is
    not of it.
    """
    if not example:
        return mandate
    spec = AGENTS.get(agent)
    which = ""
    if spec is not None and spec.roster_emits == ROSTER_PLAN:
        unit = spec.roster_unit or "unit"
        which = (
            f" **It is the answer to one {unit} call**, which is the shape all but one "
            f"of your calls take; the roster call's envelope is the one written out in "
            f"the section above, `{ROSTER_KEY}` filled in and `{NODES_KEY}` empty."
        )
    return mandate + f"""
## A worked answer — `{agent}`

Real, and in exactly the shape yours must arrive in.{which} Read the **keys**: the id on
every node is `{CID_KEY}`, whatever the table in your role prompt calls that id in prose.
The content is another piece and yours will say different things; the shape is not
negotiable.

```json
{example}
```
"""


def _read(path: Path) -> str | None:
    """The file's text, or None where there is no file. Never a default."""
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8").strip()
