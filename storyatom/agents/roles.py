"""Assemble role, output-shape, and recency-anchor prompt segments.

The role files author semantic judgment. This module only assembles them and
states the structural envelope an answer must use. Scope and creative-freedom
packs seat in segment 7 only for the agents that need them — never in the
shared cacheable prefix, and never on every agent by default.

Layered Video-v2 agents are a distinct patch family: each writes exactly one
high-confidence authored plan to the canonical opening ``video_`` leaf for the
complete container. No prompt or deterministic layer repairs that authored plan
after the fact.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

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

if TYPE_CHECKING:
    from storyatom.policy import RunPolicy

__all__ = [
    "BODY_KEY",
    "CID_KEY",
    "EDGES_KEY",
    "HAS_MORE_KEY",
    "NODES_KEY",
    "PATCHES_KEY",
    "ROSTER_KEY",
    "FRAME_BUDGET_SEAT_AGENTS",
    "SCOPE_SEAT_AGENTS",
    "STORY_SIZE_SEAT_AGENTS",
    "TAGS_KEY",
    "MalformedExample",
    "MissingRolePrompt",
    "PromptSet",
    "default_prompts",
    "example_document",
    "output_mandate",
    "receives_frame_budget",
    "receives_freedom",
    "receives_scope",
    "receives_story_size",
    "role_anchor",
    "role_prompt",
]

# Scope packs seat only on the agents that decide medium grain / container shape.
# Wave-4 alternatives (cuts_agent, page_agent) are deliberately excluded: the
# medium branch already chose them; only scene_agent is named as a scope seat.
SCOPE_SEAT_AGENTS = frozenset({"chrono_agent", "dlgx_agent", "scene_agent"})

# Job-submitted frame budget seats only on scene_agent — never the shared prefix.
FRAME_BUDGET_SEAT_AGENTS = frozenset({"scene_agent"})

# Under CREATIVE, the same integer is a story-size commission for the agents
# that author the index. Wave 4 still grounds container selection to the
# picture count — it does not wrap the whole index for its own sake.
STORY_SIZE_SEAT_AGENTS = frozenset({
    "synopsis_agent", "thematic_agent", "chrono_agent",
})

# Creative-freedom packs seat on story-authoring waves 1-4 (including subwaves
# 2.2 / 2.5 / 2.7 / 3.2 / 3.4 / 3.5). dlgx_agent and movement_action_agent fall
# inside that band; named here so the seating rule stays readable.
_FREEDOM_WAVE_CEILING = 4.0
_FREEDOM_SEAT_EXTRAS = frozenset({"dlgx_agent", "movement_action_agent"})


def receives_freedom(agent: str) -> bool:
    """Whether segment 7 should carry the creative-freedom pack for this agent."""
    if agent in _FREEDOM_SEAT_EXTRAS:
        return True
    spec = AGENTS.get(agent)
    if spec is None:
        return False
    try:
        return float(spec.wave) <= _FREEDOM_WAVE_CEILING
    except ValueError:
        return False


def receives_scope(agent: str) -> bool:
    """Whether segment 7 should carry the scope pack for this agent."""
    return agent in SCOPE_SEAT_AGENTS


def receives_frame_budget(agent: str) -> bool:
    """Whether segment 7 should carry the job's frame-budget block for this agent."""
    return agent in FRAME_BUDGET_SEAT_AGENTS


def receives_story_size(agent: str) -> bool:
    """Whether CREATIVE should see the commissioned picture-count as story size."""
    return agent in STORY_SIZE_SEAT_AGENTS

NODES_KEY = "nodes"
EDGES_KEY = "edges"
PATCHES_KEY = "patches"
HAS_MORE_KEY = "has_more"
CID_KEY = "cid"
BODY_KEY = "body"
TAGS_KEY = "tags"
ROSTER_KEY = "roster"
_JOIN = "\n\n"
_LAYERED_VIDEO_PATCHERS = frozenset(
    {"clip_planner_agent", "video_performance_agent"}
)
_SCOPE_PACK = {
    "comic": "comic",
    "short-film": "short_film",
    "feature-length": "feature_length",
    "full-feature": "feature_length",
    "trailer": "trailer",
}
_WORKED_ANSWER_HEADING = "## A worked answer —"
_JSON_FENCE = re.compile(r"```json\s*\n(.*?)```", re.DOTALL)


class MalformedExample(ValueError):
    """A worked example exists but does not parse as JSON."""


class MissingRolePrompt(FileNotFoundError):
    """An agent's required role file is absent."""


@dataclass(frozen=True)
class PromptSet:
    prompts_dir: Path

    @property
    def agents_dir(self) -> Path:
        return self.prompts_dir / "agents"

    @property
    def shared_context_dir(self) -> Path:
        return self.prompts_dir / "shared_context"

    def agent_dir(self, agent: str) -> Path:
        return self.agents_dir / agent

    def role_path(self, agent: str) -> Path:
        return self.agent_dir(agent) / "1_role.md"

    def emit_path(self, agent: str) -> Path:
        return self.agent_dir(agent) / "2_emit.md"

    def thinking_path(self, agent: str) -> Path:
        return self.agent_dir(agent) / "3_thinking.md"

    def example_path(self, agent: str) -> Path:
        """Worked examples live in ``2_emit.md``, not a sibling JSON tree."""
        return self.emit_path(agent)

    def overlay_path(self, agent: str, policy: "RunPolicy") -> Path:
        # Shared pack — one file per scope, not a leftover per-agent overlay.
        del agent
        pack = _SCOPE_PACK.get(policy.scope.name, policy.scope.name.replace("-", "_"))
        return self.shared_context_dir / "scope" / f"{pack}.md"

    def freedom_path(self, policy: "RunPolicy") -> Path:
        return self.shared_context_dir / "creative_freedom" / f"{policy.freedom.tier}.md"

    def role_text(self, agent: str) -> str | None:
        """Authored role as ``1_role`` + ``3_thinking``. Segment 7's first piece.

        ``2_emit.md`` is the emit contract and lives in segment 8, not here.
        Speak-order of the payload is unchanged: this blob is still segment 7's
        first piece, then (when seated) overlay / freedom, then standing.
        """
        role = _read(self.role_path(agent))
        if role is None:
            return None
        parts = [role]
        thinking = _read(self.thinking_path(agent))
        if thinking:
            parts.append(thinking)
        return _JOIN.join(part.strip() for part in parts if part.strip())

    def authored_pack(self, agent: str) -> str:
        """``1_role`` + ``3_thinking`` + ``2_emit``. Folder scan, not a payload segment."""
        parts = [self.role_text(agent) or ""]
        emit = _read(self.emit_path(agent))
        if emit:
            parts.append(emit)
        return _JOIN.join(part.strip() for part in parts if part.strip())

    def role_prompt(self, agent: str, policy: "RunPolicy") -> str:
        """Assemble segment 7: role, then seated packs, then standing.

        Scope, creative-freedom, and the job's frame budget are **not**
        shared-prefix material and are not attached to every agent. They seat
        only where :func:`receives_scope` / :func:`receives_freedom` /
        :func:`receives_frame_budget` say so — agent-specific seats, never a
        cache hit for the whole roster.
        """
        role = self.role_text(agent)
        if role is None:
            raise MissingRolePrompt(
                f"segment 7 for {agent} is {self.role_path(agent)}, and that file is "
                "not there. Nothing substitutes for it: a role prompt is the segment "
                "that says what the agent is for."
            )
        parts: list[str] = [role]
        if receives_scope(agent):
            overlay = _read(self.overlay_path(agent, policy))
            if overlay:
                parts.append(overlay)
        if receives_freedom(agent):
            freedom = _read(self.freedom_path(policy))
            if freedom:
                parts.append(freedom)
        if receives_frame_budget(agent):
            budget = policy.frame_budget_block()
            if budget:
                parts.append(budget)
        if receives_story_size(agent):
            size = policy.story_size_block()
            if size:
                parts.append(size)
        parts.append(
            "# THE STANDING INSTRUCTION (identical for every agent in this system)\n\n"
            + STANDING_INSTRUCTION
        )
        return _JOIN.join(part.strip() for part in parts if part.strip())

    def example_document(self, agent: str) -> str | None:
        raw = _example_json(_read(self.emit_path(agent)))
        if raw is None:
            return None
        try:
            json.loads(raw)
        except json.JSONDecodeError as exc:
            raise MalformedExample(
                f"{self.emit_path(agent)} is the worked example embedded in "
                f"{agent}'s output mandate, and it does not parse: {exc}."
            ) from exc
        return raw

    def output_mandate(self, agent: str) -> str:
        """Segment 8: the JSON envelope plus this agent's ``2_emit.md``.

        That file is the emit contract — field tables, mint/patch rules, worked
        example. The generated envelope is the shared shape (one JSON object,
        ``cid``, with no
        continuation flag). What the agent fills is decided above.
        """
        body = _mandate_body(agent)
        emit = _read(self.emit_path(agent))
        if emit:
            return _JOIN.join(part.strip() for part in (body, emit) if part.strip())
        return _with_example(body, agent, self.example_document(agent))


def default_prompts() -> PromptSet:
    return PromptSet(prompts_dir=WORKSPACE_ROOT / "agent_prompts")


def role_prompt(agent: str, policy: "RunPolicy") -> str:
    return default_prompts().role_prompt(agent, policy)


def example_document(agent: str) -> str | None:
    return default_prompts().example_document(agent)


FAILURE_HEADING = "## How you will go wrong"
_JOB_LIMIT = 480
_FAILURE_LIMIT = 620


def role_anchor(agent: str, role_text: str) -> str:
    """Restate this role's job/failure/ownership immediately before the ask."""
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
        lines.extend([f"**What you answer.** {job}", ""])
    if failure:
        lines.extend([f"**How this goes wrong.** {failure}", ""])
    if namespace:
        lines.extend([f"**What is yours.** {namespace}", ""])
    return "\n".join(lines).rstrip()


def _opening_line(role_text: str) -> str:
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
    spec = AGENTS.get(agent)
    if spec is None:
        return ""
    if spec.name in _LAYERED_VIDEO_PATCHERS:
        fields = ", ".join(f"`{name}`" for name in spec.patch_fields)
        return (
            f"You mint nothing and you have no namespace. You patch {fields} exactly "
            "once on the canonical opening `video_` leaf for this complete container, "
            "and no frame/panel, container, sibling `video_` leaf, field, or node. "
            "Your authored value is high-confidence output: later code validates and "
            "serializes it but never repairs it."
        )
    if spec.emits == PATCHES:
        fields = ", ".join(f"`{name}`" for name in spec.patch_fields)
        targets = _patch_target_labels(spec)
        return (
            f"You mint nothing and you have no prefix. You patch {fields} on the "
            f"{targets} nodes listed in your slice, and no other field and no other node."
        )
    minted = ", ".join(f"`{prefix}`" for prefix in spec.namespaces)
    return (
        f"You mint in {minted} and nowhere else. Every id in `{CID_KEY}`, on every "
        "node. An id in another agent's prefix is not corrected."
    )


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text.rfind(". ", 0, limit + 1)
    if cut <= 0:
        end = text.find(". ")
        return text if end < 0 else text[: end + 1]
    return text[: cut + 1] + " …"


def output_mandate(agent: str) -> str:
    """Segment 8 — same document the runner seats: envelope plus ``2_emit.md``."""
    return default_prompts().output_mandate(agent)


def _mandate_body(agent: str) -> str:
    spec = AGENTS.get(agent)
    if spec is None:
        raise ValueError(
            f"{agent!r} is not in the v1.5 roster, so there is no spec to write an "
            "output mandate from."
        )
    if spec.emits == PATCHES:
        return _patch_mandate(spec)
    if agent == 'viewer_agent':
        return '''# OUTPUT — your emit contract
Return exactly one JSON object with format="viewer.inline_delta.v1" and nodes[].
Author semantic strings directly in state edits, disclosures and tension. No text table or text indices.
Do not emit `has_more`. No continuation, prose outside JSON, edges or metadata.
Each event row requires `cid`, spelled exactly that; `vw_id` is not its identity
key. A row without the exact matching CID is not written, and an incomplete
chronology is refused as a whole.
The emit contract below defines a lossless wire encoding: the runtime copies
your exact text and applies your explicit state edits. It derives chr_id and
fixed execution tags; it never invents knowledge, silently truncates prose,
fixes references, or requests another part. All chronology events remain in
one call and every matching vw_ CID must appear in authoritative story order.''' + '\n\n' + _EXISTING_IDENTITY
    return _node_mandate(spec)


_VERBATIM = (
    "Everything you return is stored exactly as you wrote it. No code corrects an "
    "id, coerces a shape, fills a default, dedupes a list or re-asks because an "
    "answer looked wrong. A key nobody named below is kept verbatim; a key that is "
    "missing stays missing. Execution metadata and deterministic relationships "
    "explicitly named as runtime-owned in your emit contract are the exceptions; "
    "do not author or duplicate those fields."
)


_EXISTING_IDENTITY = """## Existing names, CIDs and tags are identity

Everything already declared in an upstream registry is canonical story truth.
Whenever you refer to an existing concept or entity, copy its `cid`, name and
identity tags **exactly, byte-for-byte, as the registry declares them**.

Do not respell, re-slug, normalize, translate, abbreviate or alias an existing
identifier. Do not recreate an identifier from prose or from a display name. If
the source uses another spelling, the registry still wins. For example, an
upstream `cast_aqiao` remains `cast_aqiao`; never turn it into `cast_a_qiao`.

An owned id must preserve its declared owner's complete slug. A state owned by
`cast_ren_harbourmaster` begins `state_ren_harbourmaster_`, and its `cast_id`
remains `cast_ren_harbourmaster`. Copy an existing `age_id`, `mode_id`, `view_id`
or other binding from the registry; never infer a replacement from age words,
story prose, ordering, or preference. If the required upstream identity is not
present, do not invent a near match.

## You own every identity error in your answer

Before emitting, read every `cid` and every outbound id-valued field in your
answer back against the registries in this payload. An upstream id must occur
there exactly. An owned child id must copy its complete owner slug from the
owner's exact `cid`, and its explicit owner field must name that same owner.

Your answer is unfinished while any one of those checks fails. Correct your own
answer before returning it. Do not emit a near match and expect packaging,
Morpheus, a retry, or a later agent to repair it: they preserve what you wrote
and report the unresolved pointer. This is a mandatory completion audit, not a
request for deterministic code to normalize or discard authored data.
"""


def _node_mandate(spec: AgentSpec) -> str:
    minted = ", ".join(f"`{prefix}`" for prefix in spec.namespaces) or "your own prefix"
    wrong = ", ".join(f"`{prefix}id`" for prefix in spec.namespaces) or "`<prefix>_id`"
    envelope_keys = f'  "{NODES_KEY}": [ … ],\n  "{EDGES_KEY}": [ … ]'
    has_more_section = """## Complete response

There is no continuation field. Do not emit `has_more`. The runtime validates
coverage and accepts or rejects this complete response; it never requests a remainder."""
    return f"""# OUTPUT — your emit contract

This segment is the **contract for this call**. It is special to you. The
shared prefix is source, prior-agent registries, and job labels — not a
contract. This is how you must express your answer. What you fill these
fields with is your role plus the freedom and scope packs above.

**This is the only allowed output.** Return **one** JSON object and nothing else:
no markdown fence, no commentary, no preface, no trailer, no second object, no
prose outside the object. Anything that is not that single parseable object is a
failed answer.

```json
{{
{envelope_keys}
}}
```

Emit **only** the fields your emit contract names (plus the envelope keys above).
Do not invent parallel schemas, alternate top-level keys, or free-form reports.

{_VERBATIM}

{_EXISTING_IDENTITY}

## `{CID_KEY}` — the one key that decides whether a node exists

**Every object in `{NODES_KEY}[]` carries `{CID_KEY}`, spelled exactly that.** Not
{wrong}, not `id`, not `name`.

**A node with no `{CID_KEY}` is not written.** Nothing mints one for you, nothing
re-asks you, and nothing repairs it.

## `{NODES_KEY}[]`

| key | |
|---|---|
| `{CID_KEY}` | **required.** The id you mint, in {minted}. |
| `{BODY_KEY}` | optional prose. |
| `{TAGS_KEY}` | optional semantic tags; wave, kind, scope, and authored_by are runtime-owned. |
| `{EDGES_KEY}` | optional edge list. |
| anything else | **yours.** Stored exactly as written. |

Mint only in {minted}.

## `{EDGES_KEY}[]`

```json
{{"from": "<cid>", "to": "<cid>", "type": "cites", "evidence": "why", "span": [412, 428]}}
```

{has_more_section}
{_roster_mandate(spec)}"""


def _roster_mandate(spec: AgentSpec) -> str:
    if spec.roster_emits == NODES:
        return f"""
## Your first call is the roster call, and its rows are nodes

Those rows go in `{NODES_KEY}[]` in the shape above, each with the `{CID_KEY}` you mint.
"""
    if spec.roster_emits != ROSTER_PLAN:
        return ""
    unit = spec.roster_unit or "unit"
    return f"""
## Your first call is the roster call, and it does NOT return nodes

A roster row is planning data, not a graph node. It goes under `{ROSTER_KEY}`:

```json
{{
  "{ROSTER_KEY}": [ {{ "{unit}": 1, … }}, {{ "{unit}": 2, … }} ],
  "{NODES_KEY}": []
}}
```

`{unit}` is an integer and no roster row carries `{CID_KEY}`. The roster is
recorded for fan-out planning and never stored as graph truth.
"""


def _patch_target_prefixes(spec: AgentSpec) -> tuple[str, ...]:
    return spec.patch_targets


def _patch_target_labels(spec: AgentSpec) -> str:
    return ", ".join(f"`{prefix}`" for prefix in _patch_target_prefixes(spec)) or "a node"


def _layered_video_patch_mandate(spec: AgentSpec) -> str:
    fields = ", ".join(f"`{name}`" for name in spec.patch_fields) or "your own field"
    names = list(spec.patch_fields) or ["<your_field>"]
    rows = ",\n".join(
        "    {\n"
        f'      "{CID_KEY}": "video_{{first approved picture cid}}",\n'
        f'      "field": "{name}",\n'
        '      "value": { "...": "the complete authored object required by your emit contract" }\n'
        "    }"
        for name in names
    )
    one_or_each = "one patch" if len(names) == 1 else f"one patch per field ({len(names)} patches)"
    return f"""# OUTPUT — your emit contract

This segment is the **contract for this call**. It is special to you. The
shared prefix is source, prior-agent registries, and job labels — not a
contract. This is how you must express your answer. Layered Video v2:
{one_or_each} on the canonical opening `video_` leaf.

**This is the only allowed output.** Return **one** JSON object and nothing else:
no markdown fence, no commentary, no preface, no trailer, no second object.

You mint nothing. You patch **exactly one `video_` node**: the plan mailbox
for this container, `video_{{first approved picture cid}}`. Clip Planner
authors from the container's frames; that leaf is only where the plan is
stored. Do not patch a `frame_`, `panel_`, scene/page/cut container, or later
sibling `video_` leaf.

```json
{{
  "{PATCHES_KEY}": [
{rows}
  ]
}}
```

Emit **only** this patch envelope and the value fields your emit contract names.

{_VERBATIM}

{_EXISTING_IDENTITY}

`cid` and `field` are required. `field` is one of {fields} and nothing else,
and each of those fields is patched exactly once. The complete container is one
scene-wide directing decision. Author every value yourself. Nothing downstream
fills a missing key, moves a line, invents motion, renumbers a clip, or changes
an authored value.

A structurally invalid response is reported and **none of this layer's patch is
written**; it is never repaired into a plausible answer.
"""


def _patch_mandate(spec: AgentSpec) -> str:
    if spec.name in _LAYERED_VIDEO_PATCHERS:
        return _layered_video_patch_mandate(spec)

    fields = ", ".join(f"`{name}`" for name in spec.patch_fields) or "your own field"
    targets = _patch_target_labels(spec)
    example_target = "xtr_existing_body" if spec.name == "presence_agent" else "frame_scene_0012_0003"
    example_field = spec.patch_fields[0]
    return f"""# OUTPUT — your emit contract

This segment is the **contract for this call**. It is special to you. The
shared prefix is source, prior-agent registries, and job labels — not a
contract. This is how you must express your answer. What you fill these
fields with is your role plus the freedom and scope packs above.

**This is the only allowed output.** Return **one** JSON object and nothing else:
no markdown fence, no commentary, no preface, no trailer, no second object, no
prose outside the object. Anything that is not that single parseable object is a
failed answer.

You patch fields on nodes that already exist. You mint nothing.

```json
{{
  "{PATCHES_KEY}": [
    {{"{CID_KEY}": "{example_target}", "field": "{example_field}", "value": …}}
  ]
}}
```

Emit **only** patches for the fields named below. Do not invent parallel schemas,
alternate top-level keys, or free-form reports.

{_VERBATIM}

{_EXISTING_IDENTITY}

**`{CID_KEY}` and `field` are required on every patch.** `field` is one of {fields}
and the target is one of the {targets} nodes listed in the slice. You own {fields}
and nothing else. A patch outside your field or target is refused and reported.
"""


def _with_example(mandate: str, agent: str, example: str | None) -> str:
    if not example:
        return mandate
    spec = AGENTS.get(agent)
    which = ""
    if spec is not None and spec.roster_emits == ROSTER_PLAN:
        unit = spec.roster_unit or "unit"
        which = (
            f" **It is the answer to one {unit} call**; the roster call uses "
            f"`{ROSTER_KEY}` with `{NODES_KEY}` empty."
        )
    return mandate + f"""
## A worked answer — `{agent}`

Real, and in exactly the shape yours must arrive in.{which} Read the **keys**: the
id on every node is `{CID_KEY}`. Content differs; shape does not.

```json
{example}
```
"""


def _read(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8").strip()


def _without_worked_example(text: str) -> str:
    start = text.find(_WORKED_ANSWER_HEADING)
    if start < 0:
        return text.strip()
    rest = text[start:]
    match = _JSON_FENCE.search(rest)
    if match is None:
        return text[:start].strip()
    return (text[:start] + rest[match.end():]).strip()


def _example_json(text: str | None) -> str | None:
    if not text:
        return None
    start = text.find(_WORKED_ANSWER_HEADING)
    search = text[start:] if start >= 0 else ""
    match = _JSON_FENCE.search(search)
    if match is None:
        return None
    return match.group(1).strip()
