"""One call: send the payload, parse the answer, write it down as it arrived.

Contract §7. This module builds nothing — `context.assembly` owns the payload and
`waves.runner` owns which payloads get made — and it decides nothing. It sends,
it parses, it stores, it reports.

Three things it deliberately does not do, and each of them is a thing v1 did.

**It does not repair.** A response that is not JSON is recorded exactly as it
came back and reported as a failure. v1 answered a parse failure with a repair
call, which is the most expensive possible response to the cheapest possible
fault and, worse, a judgment: it re-asks because the answer looked wrong. When
the answer is wrong, `assistant_agent`'s gate report is the thing that says so.

**It does not correct what parsed.** The node object an agent returned is the
node object the store holds — every key, in the order written, including keys
nothing here recognises. Ids are not slugged, shapes are not coerced, missing
fields are not filled, lists are not deduped. A malformed id is stored malformed
and `query.dangling` reports it, which is the whole of v1's deleted
`normalize.py` replaced by two rules: write what you were given, report what does
not line up.

**It does not retry a bad answer.** Retry is `llm.client.chat_json_with_retry`
and it fires on transport faults only — 408, 429, 5xx, and a connection that
never completed. Nothing was decided by any of those, so asking again is asking
the same question.

**And it does not ask again for the rest.** There is no such thing as the rest:
every agent gets one call per target, so an answer that stopped short is an
answer that stopped short. What this module does is say so. A `finish_reason` of
`length` is the provider stating it stopped at a ceiling we set, and it is
reported as a problem and carried on `has_more` — which now means *this call did
not finish* rather than *ask me again*. The truncated text is recorded verbatim
and nothing is parsed out of it.

What it may not write is reported rather than dropped: a node with no `cid`
cannot be a row, and an edge with no type cannot be a row, so both land in
`problems` and stay in `raw` and in the call's `output.json` on disk. Nothing is
invented to make them writable.

**And it refuses one thing, which is not a judgment about content.** A cid this
run has already written *from a different call* is not written a second time.
`store.write_node` reads a re-used cid as a new version of that node, which is
correct — a re-run of the same call must supersede its own earlier answer — and
it is exactly wrong for two calls of one fan-out that have both minted
`frame_0001` off their own local counters. The live run that produced this rule
emitted 212 frames and kept 70; `frame_0001` was written eleven times and every
call reported `problems: []`. Identity uniqueness is a protocol fact, not an
aesthetic one, so refusing the second write enforces the protocol — and the node
is **quarantined, never renamed**: it stays verbatim in the recorded output and
in `output.json` on disk, and a problem naming both calls and the id says what
happened. See `MintLedger` for the record, and `_may_supersede` for what a call
is entitled to write twice: its own subject, and the nodes that subject owns.

**And one thing it reads without ever writing.** `roster[]` is a fan-out plan,
returned by the roster call of an agent whose roster declares units rather than
entities — `dlgx_agent`'s exchanges. Nothing in the graph points at an exchange,
so there is no row to write and none is written: the rows are recorded verbatim
in the call's `output.json` and carried on `AgentResult.roster` for
`waves.runner` to fan out over. That is not a reader recognising a shape and
declining to store it — the spec says which of the two rosters this agent has,
and the mandate asked it for this key. Before the key existed the roster had
`nodes[]` and nowhere else to go, and twelve fan-out units went into the store as
nodes with ids that cannot exist.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from storyatom import canon
from storyatom.agents.roles import (
    BODY_KEY,
    CID_KEY,
    EDGES_KEY,
    HAS_MORE_KEY,
    NODES_KEY,
    PATCHES_KEY,
    ROSTER_KEY,
    TAGS_KEY,
)
from storyatom.context.assembly import Payload
from storyatom.llm.client import DEFAULT_RETRY, RetryPolicy, chat_json_with_retry
from storyatom.store.db import LockedFieldError, Store
from storyatom.waves.spec import PATCH_TARGETS, PATCHES, ROSTER_PLAN, AgentSpec

__all__ = [
    "AgentResult",
    "MAX_TOKENS",
    "MintLedger",
    "TEMPERATURE",
    "TRUNCATED_FINISH_REASON",
    "call_agent",
]

# What an OpenAI-compatible provider says when it stopped because it reached
# `max_tokens` rather than because it was done. Named rather than spelled inline
# because two places read it and both of them have to mean the same thing.
TRUNCATED_FINISH_REASON = "length"

# Fixed for every call in the system, with no way to pass an override. Creative
# freedom is an instruction and these agents follow instructions; turning it into
# sampling randomness would blur the directive rather than sharpen it.
TEMPERATURE = 0.65

# A floor under the ceiling, not the ceiling itself: `call_agent` is called
# without `max_tokens` and the client uses the per-tier value from config, which
# is the one place that knows what each provider allows. It matters more than it
# did, because a truncated answer is now a loss rather than a pass to continue —
# it arrives with `finish_reason: length`, is reported, and is never asked for
# again.
MAX_TOKENS = 32_768

# The three tags every write records about itself. They are facts about the call
# — which agent, at which wave, doing which kind of work — not readings of the
# content, and a tag never filters anything (canon §4). An agent's own `tags`
# override them, because what the agent said is what the graph holds.
_WAVE_TAG = "wave"
_KIND_TAG = "kind"
_AUTHOR_TAG = "authored_by"
_SCOPE_TAG = "scope"
_FREEDOM_TAG = "freedom"


class MintLedger:
    """Which call of this run minted which cid. One per run, shared by its calls.

    The whole of it is one question: *has something other than this call already
    written this id?* A cid is claimed by the label of the call that wrote it,
    and a second claim under the **same** label is allowed — that is a re-run of
    one call, and superseding its own earlier answer is what the store's
    versioning is for and is left working. A claim under a **different** label is
    two blind siblings of one fan-out arriving at the same number, which is not a
    version of anything.

    It holds labels rather than counters, and it mints nothing. Owner-scoped ids
    are what stop the collision; this is what says so when they do not — an agent
    that ignores its id space, or two fan-out units that overlap, land here with
    their names on the sentence instead of silently overwriting each other.
    """

    def __init__(self) -> None:
        self._by_cid: dict[str, str] = {}

    def claim(self, cid: str, call: str) -> str | None:
        """The other call already holding this id, or None where it is free.

        Claims it for `call` when it is free, so the first writer of a cid keeps
        it for the run.
        """
        holder = self._by_cid.get(cid)
        if holder is None:
            self._by_cid[cid] = call
            return None
        return None if holder == call else holder


def _may_supersede(cid: str, subject: str | None) -> bool:
    """Is this id **this call's own**, so a second write of it is a version?

    Two ids are, and the second one is the correction this function carries.

    **The subject itself.** A call handed `loc_high_forest` writing
    `loc_high_forest` is not colliding with anything: that is
    `location_agent`'s shape, where the roster call declares every `loc_` and
    each call behind it writes one of them in full.

    **Anything the subject OWNS.** `subloc_high_forest_sunroot_shelf` under
    `loc_high_forest` is the same arrangement one level down, and refusing it
    made the ledger fire on the design's own shape: a `roster_then_each` agent
    hands the roster call and the per-item call the same unit deliberately, so
    the roster declares the rooms and the per-item call is the one asked to
    write them in full. On the live run that produced this rule, ten
    sub-locations were emitted and five reached the graph — every one of the
    refusals was a per-place call being stopped from detailing the rooms its own
    roster had just declared.

    **Derived from the owner relationship in canon, never from an agent's
    name.** `canon.is_owned_by` reads the parent out of the id against this
    call's subject as the only candidate slug, so the answer is exact for a
    multi-token parent, and a second `roster_then_each` agent is covered the day
    somebody adds one.

    It stays False for another item's nodes, which is the refusal doing its job:
    a call handed `loc_forest_trail` writing `subloc_lyra_home` is writing into
    a unit it cannot see. It is also False for an owned id that lost its owner
    segment — `subloc_sunroot_shelf` names `loc_sunroot`, which is nobody's
    subject — and that is not a hole. Such an id claims a parent no call was
    handed and no ask named, so nothing here can know it was meant to be this
    call's; the refusal reports it and `query.orphan_parents` names the parent
    that is missing.
    """
    if not subject or not isinstance(cid, str):
        return False
    return cid == subject or canon.is_owned_by(cid, subject)


@dataclass
class AgentResult:
    """What one call did, and everything that went wrong while it did it.

    `raw` is the parsed response and `text` is the bytes it was parsed from, kept
    beside each other because a call that did not parse still has to be
    inspectable and a call that did should still be reproducible from what the
    model actually sent.
    """

    cid_writes: list[str]
    raw: dict
    usage: dict
    prefix_hash: str
    # **A report, not a request.** `true` says this call did not finish its job —
    # either the agent said so itself or the provider stopped it at the ceiling.
    # Nothing continues it; `waves.runner` records it against the run.
    has_more: bool
    # Additive to contract §7. A result carrying no problems is the normal case;
    # a result carrying them is still a result, because the run does not stop for
    # an answer it did not like.
    text: str = ""
    parsed: bool = True
    problems: list[str] = field(default_factory=list)
    edge_writes: int = 0
    patch_writes: list[str] = field(default_factory=list)
    # Additive to contract §7. The rows of a roster call whose roster is a plan
    # rather than a registry — `dlgx_agent`'s exchanges. They are NOT nodes and
    # not one of them is written: they are carried here for `waves.runner` to
    # fan out over, and they survive on disk in this call's `output.json`. An
    # exchange has no id because nothing in the graph points at one, so there is
    # nothing here for the store to hold.
    roster: list = field(default_factory=list)
    # The provider said it stopped at the token ceiling we set, rather than
    # because it had finished. A mechanical fact it reported about its own call —
    # not a reading of what came back. It is reported and nothing is done about
    # it: there is no second call to recover it with.
    truncated: bool = False


async def call_agent(
    *,
    spec: AgentSpec,
    payload: Payload,
    client: Any,
    store: Store,
    run: str,
    scope: str | None = None,
    freedom: str | None = None,
    temperature: float = TEMPERATURE,
    max_tokens: int | None = None,
    retry: RetryPolicy = DEFAULT_RETRY,
    ledger: MintLedger | None = None,
    call: str = "",
    subject: str | None = None,
) -> AgentResult:
    """Send one assembled payload and write whatever comes back.

    `scope` is additive to contract §7 and is the value written to the node's
    `scope` column — the run's scope for a scope-sensitive agent, `None` for
    everything else. It is resolved by the caller, which holds the policy;
    deciding it here would mean this module reading a policy to answer a question
    the roster already answers.

    `freedom` is the same arrangement one step further: the run's tier, tagged on
    the nodes of a freedom-gated agent and `None` for every other agent. Also
    resolved by the caller, for the same reason.

    `ledger` and `call` are the run's mint ledger and this call's label in it.
    Both are optional and both are held by the caller, because the run is the
    scope of the question and one call cannot see another. Passing neither
    disables the refusal entirely, which is right for a caller making a single
    call: there is no sibling to collide with.

    `subject` is the cid this call was asked about, where it was asked about one.
    A call writing out **its own subject, or anything that subject owns**, is
    not colliding with anything — that is `location_agent`'s whole shape, where
    the roster call declares every `loc_` and its rooms and each call behind it
    writes one place and its rooms in full — so the ledger does not stand
    between a call and the nodes it was handed. See `_may_supersede`.
    """
    result = await chat_json_with_retry(
        client,
        payload.system,
        payload.user,
        temperature=temperature,
        max_tokens=max_tokens,
        images=payload.images or None,
        retry=retry,
    )

    usage = {
        "agent": spec.name,
        "wave": spec.wave,
        "tier": spec.model,
        "model": result.model,
        "provider": result.provider,
        "finish_reason": result.finish_reason,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "prefix_hash": payload.prefix_hash,
        "raw": dict(result.usage_raw or {}),
    }

    # Read once and carried, because the same fact answers two different
    # questions below: what to call the failure, and whether the pass is over.
    truncated = result.finish_reason == TRUNCATED_FINISH_REASON

    problems: list[str] = []
    try:
        raw = json.loads(result.content)
    except json.JSONDecodeError as exc:
        # Recorded, not repaired and not re-asked. The text is on the result and
        # in the call's output file on disk exactly as it arrived. The two
        # branches below are two different faults and they are named differently,
        # because "not JSON" sends a reader after a parser bug when the provider
        # has already said it ran out of room.
        if truncated:
            problems.append(
                f"{spec.name}: the provider stopped at the output token ceiling — "
                f"finish_reason {TRUNCATED_FINISH_REASON!r} after "
                f"{result.output_tokens} output tokens against a ceiling of "
                f"{max_tokens} — so the text breaks off mid-value rather than "
                f"being malformed. It is recorded verbatim and nothing was "
                f"written; no fragment was parsed out of it and nothing was "
                f"salvaged. The call is unfinished rather than wrong, and there "
                f"is no second call to finish it: raise the tier's output ceiling."
            )
        else:
            problems.append(
                f"{spec.name}: the response is not JSON ({exc}). It is recorded verbatim "
                f"and nothing was written. No repair call was made — re-asking because "
                f"an answer looked wrong is a judgment about content."
            )
        return AgentResult(
            cid_writes=[], raw={}, usage=usage, prefix_hash=payload.prefix_hash,
            has_more=truncated, text=result.content, parsed=False, problems=problems,
            truncated=truncated,
        )

    if not isinstance(raw, dict):
        problems.append(
            f"{spec.name}: the top-level JSON is a {type(raw).__name__}, and the "
            f"output mandate asks for one object. It is recorded verbatim and "
            f"nothing was written."
        )
        return AgentResult(
            cid_writes=[], raw={}, usage=usage, prefix_hash=payload.prefix_hash,
            has_more=truncated, text=result.content, parsed=False, problems=problems,
            truncated=truncated,
        )

    cid_writes: list[str] = []
    patch_writes: list[str] = []
    edge_writes = 0

    # Read before anything is written, because it changes what an absent
    # `nodes` key means. On a roster call whose roster is a plan, `nodes` is
    # empty by instruction and its absence is the shape that was asked for
    # rather than a fault.
    roster = _read_roster(spec, raw, problems=problems)

    if spec.emits == PATCHES:
        patch_writes.extend(
            _write_patches(
                spec,
                raw,
                store=store,
                run=run,
                scope=scope,
                problems=problems,
                subject=subject,
            )
        )
    else:
        written, edges = _write_nodes(
            spec, raw, store=store, run=run, scope=scope, freedom=freedom,
            problems=problems, nodes_optional=roster is not None,
            ledger=ledger, call=call or spec.name, subject=subject,
        )
        cid_writes.extend(written)
        edge_writes += edges

    edge_writes += _write_edges(
        spec, raw.get(EDGES_KEY), store=store, run=run, owner=None, problems=problems
    )

    return AgentResult(
        cid_writes=cid_writes,
        raw=raw,
        usage=usage,
        prefix_hash=payload.prefix_hash,
        has_more=_has_more(spec, raw, problems, truncated=truncated),
        text=result.content,
        parsed=True,
        problems=problems,
        edge_writes=edge_writes,
        patch_writes=patch_writes,
        roster=list(roster or []),
        truncated=truncated,
    )


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #

def _write_nodes(
    spec: AgentSpec,
    raw: dict,
    *,
    store: Store,
    run: str,
    scope: str | None,
    freedom: str | None,
    problems: list[str],
    nodes_optional: bool = False,
    ledger: MintLedger | None = None,
    call: str = "",
    subject: str | None = None,
) -> tuple[list[str], int]:
    """Every node in `nodes[]`, stored as the agent wrote it.

    `nodes_optional` is set for exactly one case: a roster call that answered in
    `{ROSTER_KEY}` and declared no nodes, which is what the mandate asked it for.
    Everywhere else a missing `nodes` key is a fault and is reported as one.

    `ledger` is the run's record of which call minted which id, and it is the one
    thing here that refuses a write. See `MintLedger`.
    """
    nodes = raw.get(NODES_KEY)
    if nodes is None:
        if nodes_optional:
            # The roster call of an agent whose roster is a plan. It mints
            # nothing by design, so there is nothing missing here.
            return ([], 0)
        problems.append(
            f"{spec.name}: the response has no `{NODES_KEY}` key, so nothing was "
            f"written. The keys it does have are: {sorted(raw)}."
        )
        return ([], 0)
    if not isinstance(nodes, list):
        problems.append(
            f"{spec.name}: `{NODES_KEY}` is a {type(nodes).__name__} and the mandate "
            f"asks for a list. Nothing was written from it."
        )
        return ([], 0)

    written: list[str] = []
    edges = 0
    for index, item in enumerate(nodes):
        if not isinstance(item, dict):
            problems.append(
                f"{spec.name}: {NODES_KEY}[{index}] is a {type(item).__name__}, not a "
                f"node object. It is kept in the recorded output and was not written."
            )
            continue
        cid = item.get(CID_KEY)
        if not isinstance(cid, str) or not cid.strip():
            problems.append(
                f"{spec.name}: {NODES_KEY}[{index}] has no usable `{CID_KEY}`, so there "
                f"is no id to store it under. It is kept in the recorded output and "
                f"was not written — nothing here mints an id on an agent's behalf."
            )
            continue

        # A call writing out its own subject — or anything that subject owns —
        # supersedes legitimately: that is `location_agent`, whose roster call
        # declares every `loc_` and its rooms and whose later calls each write
        # one place and its rooms in full. No sibling of that fan-out was handed
        # this id, so there is nothing here to collide with. See
        # `_may_supersede`.
        #
        # The claim is made either way, so the first writer of an id is on
        # record even where this call was entitled to overwrite it: a THIRD call
        # arriving at the same id is still a collision, and it is named against
        # whoever wrote it first.
        holder = None if ledger is None else ledger.claim(cid, call)
        if holder is not None and _may_supersede(cid, subject):
            holder = None
        if holder is not None:
            # Refused, not renamed and not merged. Suffixing it would put an id
            # in the graph nobody authored; writing it would supersede work this
            # call cannot see. The node stays whole in `raw` and in this call's
            # `output.json`, and its edges are held back with it — an edge from a
            # refused node would attach this call's pointers to the other call's
            # node, which is the exact failure the refusal exists to stop.
            problems.append(
                f"{spec.name}: {NODES_KEY}[{index}] mints {cid}, and {holder} already "
                f"wrote that id in this run. Refused — {call} and {holder} are two "
                f"calls of one fan-out and neither can see the other, so this is not a "
                f"newer version of that node, it is a second node wearing its id. "
                f"Nothing was renamed, suffixed or merged: the node is kept verbatim in "
                f"the recorded output and did not reach the graph, and its edges were "
                f"held back with it. Mint inside the id space your ask named."
            )
            continue

        # The node object goes in whole. `cid`, `body`, `tags` and `edges` are
        # *read* out of it to fill the store's own columns; they are not removed,
        # because a field the agent wrote and the store then dropped is the one
        # difference nobody can see afterwards.
        body = item.get(BODY_KEY)
        store.write_node(
            cid=cid,
            type=_type_of(cid),
            wave=spec.wave,
            authored_by=spec.name,
            run=run,
            fields=item,
            body=body if isinstance(body, str) else "",
            scope=scope,
            tags=_tags(spec, item, scope, freedom),
        )
        written.append(cid)
        for problem in canon.validate(cid):
            # Reported beside the write, never instead of it. The malformed id is
            # in the graph exactly as written; this is the sentence that says so.
            problems.append(f"{spec.name}: {cid} — {problem}")
        edges += _write_edges(
            spec, item.get(EDGES_KEY), store=store, run=run, owner=cid, problems=problems
        )
    return (written, edges)


def _write_edges(
    spec: AgentSpec,
    edges: Any,
    *,
    store: Store,
    run: str,
    owner: str | None,
    problems: list[str],
) -> int:
    """Edges, pointing wherever the agent pointed them.

    Neither end is checked against the graph. An edge at an undeclared id is the
    single most informative thing an agent produces — it is one lens naming
    something an earlier wave left out — and `query.dangling` surfaces it.
    """
    if edges is None:
        return 0
    where = f"{NODES_KEY}[{owner}].{EDGES_KEY}" if owner else EDGES_KEY
    if not isinstance(edges, list):
        problems.append(
            f"{spec.name}: `{where}` is a {type(edges).__name__} and the mandate asks "
            f"for a list. Nothing was written from it."
        )
        return 0

    written = 0
    for index, item in enumerate(edges):
        if not isinstance(item, dict):
            problems.append(
                f"{spec.name}: {where}[{index}] is a {type(item).__name__}, not an edge."
            )
            continue
        from_cid = item.get("from", owner)
        to_cid = item.get("to")
        edge_type = item.get("type")
        missing = [
            name
            for name, value in (("from", from_cid), ("to", to_cid), ("type", edge_type))
            if not isinstance(value, str) or not value.strip()
        ]
        if missing:
            problems.append(
                f"{spec.name}: {where}[{index}] is missing {', '.join(missing)}, so "
                f"there is no row to write. It is kept in the recorded output."
            )
            continue
        span, span_problem = _span(item.get("span"))
        if span_problem:
            problems.append(f"{spec.name}: {where}[{index}] {span_problem}")
        evidence = item.get("evidence")
        store.write_edge(
            from_cid=from_cid,
            to_cid=to_cid,
            type=edge_type,
            authored_by=spec.name,
            run=run,
            evidence=evidence if isinstance(evidence, str) else "",
            span=span,
        )
        written += 1
    return written


def _write_patches(
    spec: AgentSpec,
    raw: dict,
    *,
    store: Store,
    run: str,
    scope: str | None,
    problems: list[str],
    subject: str | None = None,
) -> list[str]:
    """Wave 7 (and wave 9 video_prompt). One lens, one field, one node at a time.

    **`scope` is not optional here even though the store's default would accept
    its absence.** Wave 7 patches `frame_` nodes, every medium mints its frames
    off its own counter, and `frame_scene_0001_0001` is therefore a legitimate id
    in the feature cut *and* the short film. A patch that does not say which one
    it means is either a refusal or — before the store learned to refuse — a
    feature's blocking written silently onto a short film's frame.

    The refusal is what a live run hit: comic came through because its frames are
    `frame_page_*`, short-film was the first to mint `frame_scene_*`, and
    feature-length died on its first wave-7 patch having already written 21
    scenes, 689 beats and 497 frames. `_write_nodes` was threaded this argument
    and this function was not.

    Two checks, and neither is a judgment about content.

    **The field** is checked against the lens's own `patches_field`. Four lenses
    pass over the same frames in parallel with no merge step, and the *only*
    thing making that safe is that their fields are disjoint. A lens writing a
    sibling's field is overwriting something it cannot see.

    **The target namespace** is checked against `PATCH_TARGETS` — what wave 6
    minted. Context Assembly §1 carries waves 1 through 5 in segments 3..6 and
    carries `frame_` nowhere, so patching a frame changes nothing any call is
    assembled from, and patching anything else rewrites a registry the sibling
    chunks still in flight are about to hash. That is a `PrefixMismatch` two
    calls later, in a different agent, for a reason nothing in that agent's
    artifacts can show — the live wave-7 run stopped on exactly this, a lens
    patching `scene_0001` because nothing had handed it a frame. Both checks
    refuse and report; neither retargets anything, and the value stays in the
    recorded output either way.
    """
    patches = raw.get(PATCHES_KEY)
    if patches is None:
        problems.append(
            f"{spec.name}: the response has no `{PATCHES_KEY}` key, so nothing was "
            f"patched. The keys it does have are: {sorted(raw)}."
        )
        return []
    if not isinstance(patches, list):
        problems.append(
            f"{spec.name}: `{PATCHES_KEY}` is a {type(patches).__name__} and the "
            f"mandate asks for a list. Nothing was patched."
        )
        return []

    owned = spec.patch_fields
    written: list[str] = []
    # video_prompt_agent: one scene-level string must land on every video_ leaf.
    # Collect the canonical value, then fan it out after the explicit patches.
    video_prompt_value: str | None = None
    video_prompt_container: str | None = None
    for index, item in enumerate(patches):
        if not isinstance(item, dict):
            problems.append(
                f"{spec.name}: {PATCHES_KEY}[{index}] is a {type(item).__name__}, not "
                f"a patch object."
            )
            continue
        cid = item.get(CID_KEY)
        name = item.get("field")
        if not isinstance(cid, str) or not isinstance(name, str) or not name:
            problems.append(
                f"{spec.name}: {PATCHES_KEY}[{index}] needs a `{CID_KEY}` and a "
                f"`field`; it carries {sorted(item)}. Nothing was patched from it."
            )
            continue
        if owned and name not in owned:
            problems.append(
                f"{spec.name}: {PATCHES_KEY}[{index}] patches {cid}.{name}, and this "
                f"lens owns {', '.join(owned)}. Refused — the four wave-7 lenses run "
                f"in parallel over the same nodes and only disjoint fields make that "
                f"safe. The value is kept in the recorded output."
            )
            continue
        # Guarded on the tuple being non-empty, the same way `owned` is above:
        # `"x".startswith(())` is False, so an unguarded check would refuse every
        # patch in the system the day the roster's wave-6 row changed shape.
        # Wave 7 patches picture nodes (frame_/panel_). Wave 9 video_prompt_agent
        # patches video_ leaves assembled at wave 8 — allow that prefix only for it.
        allowed_targets = PATCH_TARGETS
        if spec.name == "video_prompt_agent":
            allowed_targets = ("video_",)
        if allowed_targets and not cid.startswith(allowed_targets):
            problems.append(
                f"{spec.name}: {PATCHES_KEY}[{index}] patches {cid}.{name}, and this "
                f"lens patches {', '.join(allowed_targets)} nodes only. Refused. "
                f"The value is kept in the recorded output."
            )
            continue
        if "value" not in item:
            problems.append(
                f"{spec.name}: {PATCHES_KEY}[{index}] on {cid}.{name} carries no "
                f"`value`. Nothing was patched — an absent value is not an empty one."
            )
            continue
        try:
            store.patch_field(
                cid, name, item["value"], author=spec.name, run=run, kind="write",
                scope=scope,
            )
        except KeyError:
            problems.append(
                f"{spec.name}: {PATCHES_KEY}[{index}] patches {cid}.{name} and no node "
                f"is declared at {cid}. Reported, not created."
            )
            continue
        except LockedFieldError as exc:
            problems.append(f"{spec.name}: {exc}")
            continue
        except TypeError as exc:
            problems.append(f"{spec.name}: {cid}.{name} — {exc}")
            continue
        written.append(f"{cid}.{name}")
        if (
            spec.name == "video_prompt_agent"
            and name == "video_prompt"
            and isinstance(item["value"], str)
            and item["value"].strip()
        ):
            # Prefer the longest prompt if the model emitted several variants.
            if video_prompt_value is None or len(item["value"]) > len(video_prompt_value):
                video_prompt_value = item["value"]
            if video_prompt_container is None:
                video_prompt_container = _container_from_video_cid(cid) or subject

    if (
        spec.name == "video_prompt_agent"
        and video_prompt_value
        and (video_prompt_container or subject)
    ):
        container = video_prompt_container or subject
        assert container is not None
        fan = _fan_video_prompt_to_container(
            store,
            container_id=container,
            prompt=video_prompt_value,
            author=spec.name,
            run=run,
            scope=scope,
            problems=problems,
        )
        for token in fan:
            if token not in written:
                written.append(token)
    return written


def _container_from_video_cid(cid: str) -> str | None:
    """video_frame_scene_0001_0003 → scene_0001; video_panel_page_0009_0001 → page_0009."""
    if not cid.startswith("video_"):
        return None
    picture = cid[len("video_") :]
    for prefix in ("frame_scene_", "frame_page_", "frame_cut_", "panel_page_"):
        if picture.startswith(prefix):
            rest = picture[len(prefix) :]
            # scene_0001_0003 → keep scene ordinal only for frame_scene_
            if prefix == "frame_scene_":
                # picture is frame_scene_0001_0003 → container scene_0001
                parts = rest.split("_")
                if parts:
                    return f"scene_{parts[0]}"
            if prefix == "frame_page_":
                parts = rest.split("_")
                if parts:
                    return f"page_{parts[0]}"
            if prefix == "frame_cut_":
                parts = rest.split("_")
                if parts:
                    return f"cut_{parts[0]}"
            if prefix == "panel_page_":
                parts = rest.split("_")
                if parts:
                    return f"page_{parts[0]}"
    # Fallback: frame_scene_0001_0001 embedded
    if "scene_" in picture:
        i = picture.find("scene_")
        token = picture[i:]
        # scene_0001_0003 → scene_0001
        bits = token.split("_")
        if len(bits) >= 2:
            return f"{bits[0]}_{bits[1]}"
    if "page_" in picture:
        i = picture.find("page_")
        token = picture[i:]
        bits = token.split("_")
        if len(bits) >= 2:
            return f"{bits[0]}_{bits[1]}"
    if "cut_" in picture:
        i = picture.find("cut_")
        token = picture[i:]
        bits = token.split("_")
        if len(bits) >= 2:
            return f"{bits[0]}_{bits[1]}"
    return None


def _fan_video_prompt_to_container(
    store: Store,
    *,
    container_id: str,
    prompt: str,
    author: str,
    run: str,
    scope: str | None,
    problems: list[str],
) -> list[str]:
    """Write the same video_prompt onto every video_{picture} under the container."""
    from storyatom.package.video_prompt import frames_for_container

    written: list[str] = []
    try:
        frames = frames_for_container(store, container_id)
    except Exception as exc:  # noqa: BLE001 — report, do not crash the wave
        problems.append(
            f"video_prompt_agent: could not list frames under {container_id}: {exc}"
        )
        return written
    for frame in frames:
        video_cid = f"video_{frame.cid}"
        if store.node(video_cid, scope=scope) is None and store.node(video_cid) is None:
            continue
        try:
            store.patch_field(
                video_cid,
                "video_prompt",
                prompt,
                author=author,
                run=run,
                kind="write",
                scope=scope,
            )
        except KeyError:
            continue
        except LockedFieldError as exc:
            problems.append(f"video_prompt_agent: {exc}")
            continue
        except TypeError as exc:
            problems.append(f"video_prompt_agent: {video_cid}.video_prompt — {exc}")
            continue
        written.append(f"{video_cid}.video_prompt")
    return written


# --------------------------------------------------------------------------- #
# Reading the envelope
# --------------------------------------------------------------------------- #

def _read_roster(spec: AgentSpec, raw: dict, *, problems: list[str]) -> list | None:
    """`roster[]` — a fan-out plan, and the one thing here that is never stored.

    **Why it is not written.** A roster row of this kind is not a node. Nothing
    in the graph points at one, it belongs to no namespace, and it has no job
    once the calls behind it have run — `dlgx_agent`'s exchanges exist to keep
    one conversation inside one call and nothing else. Writing them as rows
    would put ids in the graph for something that is not an entity, which is
    exactly what happened while the envelope had only `nodes[]` in it.

    Returns `None` where this agent has no plan-shaped roster, which is the
    signal that a missing `nodes` key is still a fault. An empty list is a
    different answer from `None`: it is a roster call that declared nothing.

    Two things are reported and neither is corrected. A row carrying a `cid` is
    a row still being written as a node, and a unit number that is not an
    integer is the id-shaped form the whole design forbids — `exchange_03` has
    the exact `<prefix>_<NNNN>` shape of an ordinal id, so a rehydrator sweep and
    a dangling check would both go looking for a node that must never exist. The
    row is carried on as written either way; this is the sentence that says so.
    """
    given = raw.get(ROSTER_KEY)
    if spec.roster_emits != ROSTER_PLAN:
        if given is not None:
            problems.append(
                f"{spec.name}: the response carries a `{ROSTER_KEY}` key, and this "
                f"agent's roster call declares nodes rather than a plan "
                f"(roster_emits={spec.roster_emits!r}). It is kept in the recorded "
                f"output and nothing was written from it."
            )
        return None
    if given is None:
        return None
    if not isinstance(given, list):
        problems.append(
            f"{spec.name}: `{ROSTER_KEY}` is a {type(given).__name__} and the mandate "
            f"asks for a list. It is kept in the recorded output and nothing fans out "
            f"from it."
        )
        return None

    unit = spec.roster_unit or "unit"
    for index, row in enumerate(given):
        if not isinstance(row, dict):
            problems.append(
                f"{spec.name}: {ROSTER_KEY}[{index}] is a {type(row).__name__}, not a "
                f"{unit} object."
            )
            continue
        if CID_KEY in row:
            problems.append(
                f"{spec.name}: {ROSTER_KEY}[{index}] carries a `{CID_KEY}` of "
                f"{row[CID_KEY]!r}. {unit} is a fan-out unit, not a node — nothing in "
                f"the graph points at one and no id was minted for it. The row is kept "
                f"in the recorded output and nothing was stored."
            )
        number = row.get(unit)
        if not isinstance(number, int) or isinstance(number, bool):
            problems.append(
                f"{spec.name}: {ROSTER_KEY}[{index}] numbers itself "
                f"{unit}={number!r}, and `{unit}` is an integer. Where a pointer has "
                f"no node behind it, it is a number — an id-shaped value here sends "
                f"the rehydrator's longest-match sweep after a node that must never "
                f"exist. It is carried on as written."
            )
    return given


def _has_more(
    spec: AgentSpec, raw: dict, problems: list[str], *, truncated: bool = False
) -> bool:
    """Did this call finish? One answer, from whichever of the two said it did not.

    **It is a report and nothing acts on it.** The flag used to mean *ask me
    again* and there is nothing left to ask: one call per target. What it means
    now is what an agent setting it can only mean once the asking is gone — I did
    not finish the job in my role prompt — and `waves.runner` writes that into
    `problems` with the agent's name on it.

    **Why truncation is the same answer.** `finish_reason: "length"` is a
    MECHANICAL FACT THE PROVIDER REPORTS, not a judgment about content: it is
    stating that it stopped early because it hit a ceiling *we* set. That is the
    same claim the flag makes, arrived at from the provider's side rather than
    the agent's, so it is reported as the same thing. Nothing is repaired,
    salvaged or parsed out of the truncated text — it is recorded verbatim
    exactly as it arrived.

    A truncated response cannot carry the flag, because the model never reached
    it. So the flag is not consulted at all in that case.

    `bool("false")` is `True`, so a string here would be read as the opposite of
    what it says. Anything that is not a JSON boolean is reported and treated as
    absent, because a flag nobody can read is not a claim that the call finished
    and is not a claim that it did not.
    """
    if truncated:
        return True
    if HAS_MORE_KEY not in raw:
        return False
    value = raw[HAS_MORE_KEY]
    if isinstance(value, bool):
        return value
    problems.append(
        f"{spec.name}: `{HAS_MORE_KEY}` is {value!r}, and the mandate asks for a JSON "
        f"boolean. Read as absent — this call is the only one either way, and an "
        f"unreadable flag is not a claim about whether it finished."
    )
    return False


def _tags(
    spec: AgentSpec, item: dict, scope: str | None, freedom: str | None
) -> dict[str, str]:
    """Provenance, then whatever the agent said about itself.

    The first three are facts about the call rather than readings of the source,
    which is what makes recording them mechanical. The agent's own tags are
    applied over the top: if it says `wave/4` at wave 3 it is wrong, and what the
    graph holds is what the agent wrote, with the disagreement legible.
    """
    tags: dict[str, str] = {
        _WAVE_TAG: spec.wave,
        _KIND_TAG: spec.kind,
        _AUTHOR_TAG: spec.name,
    }
    if scope:
        tags[_SCOPE_TAG] = scope
    if freedom:
        # The run's own tier, not a reading of the node. It is recorded only for a
        # freedom-gated agent, because that is the only place code can know the
        # answer: this wave exists *because* the tier permitted it. Whether some
        # other node was invented rather than attested is the agent's claim to
        # make, and inferring it here would be code judging content.
        tags[_FREEDOM_TAG] = freedom
    given = item.get(TAGS_KEY)
    if isinstance(given, dict):
        for key, value in given.items():
            tags[str(key)] = value if isinstance(value, str) else json.dumps(
                value, ensure_ascii=False, sort_keys=False
            )
    return tags


def _span(value: Any) -> tuple[tuple[int, int] | None, str]:
    """`[r_from, r_to]` as the store's span pair, or nothing plus a reason."""
    if value is None:
        return (None, "")
    if isinstance(value, (list, tuple)) and len(value) == 2:
        try:
            return ((int(value[0]), int(value[1])), "")
        except (TypeError, ValueError):
            pass
    return (
        None,
        f"carries a span of {value!r}, which is not a [r_from, r_to] pair; the edge "
        f"is written without one rather than with a guess.",
    )


def _type_of(cid: str) -> str:
    """The `type` column: the namespace prefix without its underscore.

    Read off the id, never used to change it. An id in no namespace canon owns
    still needs a value in a NOT NULL column, so the text before its first
    underscore is used — a reading of what the agent wrote, not a correction of
    it. The malformed id itself is stored exactly as given and `canon.validate`
    reports it beside the write.
    """
    namespace = canon.namespace_for(cid)
    if namespace is not None:
        return namespace.prefix.rstrip("_")
    head, sep, _rest = cid.partition("_")
    return head if sep else cid
