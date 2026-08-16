"""Send one agent call, store exactly what it authored, and report structural faults.

This module never repairs semantic output. It may refuse structurally unsafe
writes (fan-out cid collisions, wrong patch field/target) and reports every
refusal while preserving the raw response in call artifacts.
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

TRUNCATED_FINISH_REASON = "length"
TEMPERATURE = 0.65
MAX_TOKENS = 32_768

_WAVE_TAG = "wave"
_KIND_TAG = "kind"
_AUTHOR_TAG = "authored_by"
_SCOPE_TAG = "scope"
_FREEDOM_TAG = "freedom"


class MintLedger:
    """Record which call first claimed each cid in one run."""

    def __init__(self) -> None:
        self._by_cid: dict[str, str] = {}

    def claim(self, cid: str, call: str) -> str | None:
        holder = self._by_cid.get(cid)
        if holder is None:
            self._by_cid[cid] = call
            return None
        return None if holder == call else holder


def _may_supersede(cid: str, subject: str | None) -> bool:
    if not subject or not isinstance(cid, str):
        return False
    return cid == subject or canon.is_owned_by(cid, subject)


@dataclass
class AgentResult:
    cid_writes: list[str]
    raw: dict
    usage: dict
    prefix_hash: str
    has_more: bool
    text: str = ""
    parsed: bool = True
    problems: list[str] = field(default_factory=list)
    edge_writes: int = 0
    patch_writes: list[str] = field(default_factory=list)
    roster: list = field(default_factory=list)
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
    truncated = result.finish_reason == TRUNCATED_FINISH_REASON
    problems: list[str] = []
    try:
        raw = json.loads(result.content)
    except json.JSONDecodeError as exc:
        if truncated:
            problems.append(
                f"{spec.name}: provider stopped at the output token ceiling after "
                f"{result.output_tokens} output tokens; the text is recorded verbatim, "
                "nothing was salvaged, and no continuation call was made."
            )
        else:
            problems.append(
                f"{spec.name}: response is not JSON ({exc}). It is recorded verbatim "
                "and nothing was written; no repair call was made."
            )
        return AgentResult(
            cid_writes=[], raw={}, usage=usage, prefix_hash=payload.prefix_hash,
            has_more=truncated, text=result.content, parsed=False,
            problems=problems, truncated=truncated,
        )
    if not isinstance(raw, dict):
        problems.append(
            f"{spec.name}: top-level JSON is {type(raw).__name__}; the output mandate "
            "requires one object. Nothing was written."
        )
        return AgentResult(
            cid_writes=[], raw={}, usage=usage, prefix_hash=payload.prefix_hash,
            has_more=truncated, text=result.content, parsed=False,
            problems=problems, truncated=truncated,
        )

    cid_writes: list[str] = []
    patch_writes: list[str] = []
    edge_writes = 0
    roster = _read_roster(spec, raw, problems=problems)
    if spec.emits == PATCHES:
        patch_writes.extend(
            _write_patches(
                spec, raw, store=store, run=run, scope=scope,
                problems=problems, subject=subject,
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
        spec, raw.get(EDGES_KEY), store=store, run=run, owner=None,
        problems=problems,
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
    nodes = raw.get(NODES_KEY)
    if nodes is None:
        if nodes_optional:
            return ([], 0)
        problems.append(
            f"{spec.name}: response has no `{NODES_KEY}` key; nothing was written."
        )
        return ([], 0)
    if not isinstance(nodes, list):
        problems.append(
            f"{spec.name}: `{NODES_KEY}` is {type(nodes).__name__}, not a list."
        )
        return ([], 0)

    written: list[str] = []
    edges = 0
    for index, item in enumerate(nodes):
        if not isinstance(item, dict):
            problems.append(
                f"{spec.name}: {NODES_KEY}[{index}] is not a node object."
            )
            continue
        cid = item.get(CID_KEY)
        if not isinstance(cid, str) or not cid.strip():
            problems.append(
                f"{spec.name}: {NODES_KEY}[{index}] has no usable `{CID_KEY}`."
            )
            continue
        holder = None if ledger is None else ledger.claim(cid, call)
        if holder is not None and _may_supersede(cid, subject):
            holder = None
        if holder is not None:
            problems.append(
                f"{spec.name}: {cid} was already written by {holder} in this run; "
                "refused rather than renamed or merged."
            )
            continue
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
            problems.append(f"{spec.name}: {cid} — {problem}")
        edges += _write_edges(
            spec, item.get(EDGES_KEY), store=store, run=run, owner=cid,
            problems=problems,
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
    if edges is None:
        return 0
    where = f"{NODES_KEY}[{owner}].{EDGES_KEY}" if owner else EDGES_KEY
    if not isinstance(edges, list):
        problems.append(f"{spec.name}: `{where}` is not a list.")
        return 0
    written = 0
    for index, item in enumerate(edges):
        if not isinstance(item, dict):
            problems.append(f"{spec.name}: {where}[{index}] is not an edge object.")
            continue
        from_cid = item.get("from", owner)
        to_cid = item.get("to")
        edge_type = item.get("type")
        missing = [
            name for name, value in (("from", from_cid), ("to", to_cid), ("type", edge_type))
            if not isinstance(value, str) or not value.strip()
        ]
        if missing:
            problems.append(
                f"{spec.name}: {where}[{index}] is missing {', '.join(missing)}."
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


def _patch_targets(spec: AgentSpec) -> tuple[str, ...]:
    """Mechanical patch namespace ownership for this agent.

    Wave-7 picture lenses remain restricted to frame_/panel_. Presence alone may
    update `applies` on the predeclared non-cast body roster. Video alone patches
    video_ leaves. This prevents a malformed atmosphere/blocking/SFX response
    from mutating shared xtr_/crd_ nodes while sibling calls are in flight.
    """
    if spec.name == "presence_agent":
        return ("xtr_", "crd_")
    if spec.name == "video_prompt_agent":
        return ("video_",)
    return PATCH_TARGETS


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
    patches = raw.get(PATCHES_KEY)
    if patches is None:
        problems.append(
            f"{spec.name}: response has no `{PATCHES_KEY}` key; nothing was patched."
        )
        return []
    if not isinstance(patches, list):
        problems.append(
            f"{spec.name}: `{PATCHES_KEY}` is {type(patches).__name__}, not a list."
        )
        return []

    owned = spec.patch_fields
    allowed_targets = _patch_targets(spec)
    written: list[str] = []
    video_primary_targets: set[str] = set()
    for index, item in enumerate(patches):
        if not isinstance(item, dict):
            problems.append(f"{spec.name}: {PATCHES_KEY}[{index}] is not a patch object.")
            continue
        cid = item.get(CID_KEY)
        name = item.get("field")
        if not isinstance(cid, str) or not isinstance(name, str) or not name:
            problems.append(
                f"{spec.name}: {PATCHES_KEY}[{index}] needs `cid` and `field`."
            )
            continue
        if owned and name not in owned:
            problems.append(
                f"{spec.name}: patch to {cid}.{name} refused; this agent owns "
                f"{', '.join(owned)}."
            )
            continue
        if allowed_targets and not cid.startswith(allowed_targets):
            problems.append(
                f"{spec.name}: patch to {cid}.{name} refused; this agent patches "
                f"{', '.join(allowed_targets)} nodes only."
            )
            continue
        if "value" not in item:
            problems.append(
                f"{spec.name}: patch to {cid}.{name} has no `value`."
            )
            continue
        try:
            store.patch_field(
                cid, name, item["value"], author=spec.name, run=run,
                kind="write", scope=scope,
            )
        except KeyError:
            problems.append(
                f"{spec.name}: patch target {cid}.{name} has no declared node."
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
            video_primary_targets.add(cid)

    if spec.name == "video_prompt_agent" and subject:
        from storyatom.package.video_prompt import frames_for_container
        try:
            expected = {
                f"video_{frame.cid}"
                for frame in frames_for_container(store, subject)
                if store.node(f"video_{frame.cid}", scope=scope) is not None
                or store.node(f"video_{frame.cid}") is not None
            }
        except Exception as exc:  # noqa: BLE001
            problems.append(
                f"video_prompt_agent: could not list video leaves under {subject}: {exc}"
            )
        else:
            missing = sorted(expected - video_primary_targets)
            if missing:
                problems.append(
                    "video_prompt_agent: no distinct `video_prompt` patch was returned "
                    f"for {', '.join(missing)}. No prompt was copied or invented."
                )
    return written


def _read_roster(spec: AgentSpec, raw: dict, *, problems: list[str]) -> list | None:
    given = raw.get(ROSTER_KEY)
    if spec.roster_emits != ROSTER_PLAN:
        if given is not None:
            problems.append(
                f"{spec.name}: response carries `{ROSTER_KEY}` but this agent has no "
                "plan-shaped roster. Nothing was stored from it."
            )
        return None
    if given is None:
        return None
    if not isinstance(given, list):
        problems.append(f"{spec.name}: `{ROSTER_KEY}` is not a list.")
        return None
    unit = spec.roster_unit or "unit"
    for index, row in enumerate(given):
        if not isinstance(row, dict):
            problems.append(f"{spec.name}: {ROSTER_KEY}[{index}] is not an object.")
            continue
        if CID_KEY in row:
            problems.append(
                f"{spec.name}: {ROSTER_KEY}[{index}] carries a cid; {unit} is a "
                "fan-out unit, not a graph node."
            )
        number = row.get(unit)
        if not isinstance(number, int) or isinstance(number, bool):
            problems.append(
                f"{spec.name}: {ROSTER_KEY}[{index}] has {unit}={number!r}; expected int."
            )
    return given


def _has_more(
    spec: AgentSpec, raw: dict, problems: list[str], *, truncated: bool = False
) -> bool:
    if truncated:
        return True
    if HAS_MORE_KEY not in raw:
        return False
    value = raw[HAS_MORE_KEY]
    if isinstance(value, bool):
        return value
    problems.append(
        f"{spec.name}: `{HAS_MORE_KEY}` is {value!r}, not a JSON boolean; read as absent."
    )
    return False


def _tags(
    spec: AgentSpec, item: dict, scope: str | None, freedom: str | None
) -> dict[str, str]:
    tags: dict[str, str] = {
        _WAVE_TAG: spec.wave,
        _KIND_TAG: spec.kind,
        _AUTHOR_TAG: spec.name,
    }
    if scope:
        tags[_SCOPE_TAG] = scope
    if freedom:
        tags[_FREEDOM_TAG] = freedom
    given = item.get(TAGS_KEY)
    if isinstance(given, dict):
        for key, value in given.items():
            tags[str(key)] = value if isinstance(value, str) else json.dumps(
                value, ensure_ascii=False, sort_keys=False
            )
    return tags


def _span(value: Any) -> tuple[tuple[int, int] | None, str]:
    if value is None:
        return (None, "")
    if isinstance(value, (list, tuple)) and len(value) == 2:
        try:
            return ((int(value[0]), int(value[1])), "")
        except (TypeError, ValueError):
            pass
    return (None, f"carries invalid span {value!r}; edge written without a span.")


def _type_of(cid: str) -> str:
    namespace = canon.namespace_for(cid)
    if namespace is not None:
        return namespace.prefix.rstrip("_")
    head, sep, _rest = cid.partition("_")
    return head if sep else cid
