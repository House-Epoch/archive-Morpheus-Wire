"""Loop every agent's 2_emit.md: JSON-only demand, section order, envelope, example.

Read-only. Prints one line per agent and a summary. Exit 1 if anything failed.
Does not judge content — only whether the document is in the shape the runner
and the mandate actually read.

The shape every emit must have:

    # OUTPUT ONLY
    <the JSON-only demand sentence>
    ## What you emit          -> the line  Agent: `<name>`.
    ## Naming and tags
    ## You mint | ## You patch  (matches the roster's `emits`)
    ## Structure              (### subsections allowed)
    ## A worked answer — `<name>`   last H2; one ```json fence; parses; correct envelope
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from storyatom import canon  # noqa: E402
from storyatom.agents.roles import (  # noqa: E402
    CID_KEY,
    HAS_MORE_KEY,
    NODES_KEY,
    PATCHES_KEY,
    default_prompts,
    example_document,
)
from storyatom.waves.spec import AGENTS, NODES, PATCHES  # noqa: E402

PROMPTS = default_prompts()
AGENTS_DIR = ROOT / "agent_prompts" / "agents"

H1_DEMAND = "# OUTPUT ONLY"
DEMAND_SENTENCE = "Output only correct, syntax-parsable JSON of this demanded output"
REQUIRED_HEADINGS = (
    "What you emit",
    "Naming and tags",
    "You mint|You patch",
    "Structure",
    "A worked answer —",
)
_CORE = ("What you emit", "Naming and tags", "You mint", "You patch", "Structure")
_FENCE = re.compile(r"^```json\s*$", re.MULTILINE)
_HEADING = re.compile(r"^## (.+)$", re.MULTILINE)
_AGENT_LINE = re.compile(r"^Agent: `([^`]+)`\.\s*$")
_WORKED = re.compile(r"^## A worked answer — `([^`]+)`\s*$")
_TOKEN = re.compile(r"`([^`]+)`")
OPEN_TAG_NAMESPACES = frozenset({"grain", "lane", "authored_by", "locked"})


def tag_namespaces_named(names: set[str]) -> set[str]:
    """`chr/<id>` in the emit table names the open tag namespace `chr`."""
    found = set()
    for name in names:
        if "/" in name:
            found.add(name.split("/", 1)[0])
    return found
OPTIONAL_AFTER_CONTRACT = {
    "Capacity procedure",
    "Exact-ledger procedure",
    "Replacement identity",
}


def headings(text: str) -> list[str]:
    return [m.group(1).strip() for m in _HEADING.finditer(text)]


def emit_names(text: str) -> set[str]:
    """Backticked field names in the contract, not in the worked JSON."""
    names: set[str] = set()
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        for token in _TOKEN.findall(line):
            names.add(token.strip().rstrip("[]{}"))
    return names


def check_order(agent: str, text: str, spec) -> list[str]:
    faults: list[str] = []
    lines = text.splitlines()
    nonblank = [ln for ln in lines if ln.strip()]

    # The document opens with the JSON-only demand, before any contract text.
    if not nonblank or nonblank[0].strip() != H1_DEMAND:
        faults.append(f"does not open with `{H1_DEMAND}`")
    if DEMAND_SENTENCE not in "\n".join(lines[:6]):
        faults.append("JSON-only demand sentence missing from the opening")

    found = headings(text)
    if not found:
        faults.append("no ## headings")
        return faults
    if found[0] != "What you emit":
        faults.append(f"first section is {found[0]!r}, not 'What you emit'")

    agent_lines = [ln for ln in lines if ln.startswith("Agent:")]
    if not agent_lines:
        faults.append("missing the `Agent: <name>.` line")
    else:
        match = _AGENT_LINE.match(agent_lines[0])
        if match is None:
            faults.append(f"agent line is {agent_lines[0]!r}")
        elif match.group(1) != agent:
            faults.append(f"agent line names {match.group(1)!r}")

    if spec is None:
        want_mint = "You mint" in found
    else:
        want_mint = spec.emits == NODES
    mint_or_patch = [h for h in found if h in ("You mint", "You patch")]
    if len(mint_or_patch) != 1:
        faults.append(f"mint/patch headings: {mint_or_patch}")
    elif want_mint and mint_or_patch[0] != "You mint":
        faults.append("roster emits nodes but heading is 'You patch'")
    elif spec is not None and spec.emits == PATCHES and mint_or_patch[0] != "You patch":
        faults.append("roster emits patches but heading is 'You mint'")

    core = [h for h in found if h in _CORE]
    expected = ["What you emit", "Naming and tags", "You mint" if want_mint else "You patch", "Structure"]
    if core != expected:
        faults.append(f"core order {core} != {expected}")

    worked = [h for h in found if h.startswith("A worked answer")]
    if not worked:
        faults.append("missing `## A worked answer — `<agent>`` heading")
    else:
        last = worked[-1]
        match = _WORKED.match(f"## {last}")
        if match is None:
            faults.append(f"worked-answer heading is {last!r}")
        elif match.group(1) != agent:
            faults.append(f"worked-answer names {match.group(1)!r}")
        if found[-1] != last:
            # The worked answer must be the last H2; the runner reads the first
            # ```json fence after it as the example.
            faults.append(f"headings after worked answer: {found[found.index(last) + 1:]}")
        tail = text[text.index(f"## {last}"):]
        fences = len(_FENCE.findall(tail))
        if fences == 0:
            faults.append("no ```json fence under the worked answer")
        elif fences > 1:
            faults.append(f"{fences} ```json fences under the worked answer; exactly one is the example")

    extras = [h for h in found if h not in _CORE and not h.startswith("A worked answer")]
    for extra in extras:
        if extra not in OPTIONAL_AFTER_CONTRACT:
            faults.append(f"unexpected heading {extra!r}")
        else:
            # An optional procedure sits between Structure and the worked answer.
            i_struct = found.index("Structure") if "Structure" in found else -1
            i_worked = found.index(worked[-1]) if worked else len(found)
            if not (i_struct < found.index(extra) < i_worked):
                faults.append(f"{extra!r} is not between Structure and the worked answer")
    return faults


def _load_example(agent: str):
    try:
        raw = example_document(agent)
    except Exception as exc:  # noqa: BLE001
        return None, [f"example unreadable: {exc}"]
    if raw is None:
        return None, ["no worked JSON example"]
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, [f"example is not JSON: {exc}"]
    if not isinstance(doc, dict):
        return None, ["example is not one JSON object"]
    return doc, []


def check_example(agent: str, spec, names: set[str]) -> list[str]:
    doc, faults = _load_example(agent)
    if doc is None:
        return faults

    if agent == "assistant_agent":
        required = {"request", "patches", "alternatives", "recommendation"}
        missing = sorted(required - set(doc))
        if missing:
            faults.append(f"assistant envelope missing {missing}")
        rows = doc.get(PATCHES_KEY)
        if not isinstance(rows, list) or not rows:
            faults.append("assistant patches[] missing or empty")
        return faults

    if doc.get(HAS_MORE_KEY) is not False and not (agent == "viewer_agent" and HAS_MORE_KEY not in doc):
        faults.append(f"has_more is {doc.get(HAS_MORE_KEY)!r}, expected false")

    emits_patches = (spec is not None and spec.emits == PATCHES) or (
        spec is None and isinstance(doc.get(PATCHES_KEY), list)
    )
    if emits_patches:
        rows = doc.get(PATCHES_KEY)
        if not isinstance(rows, list) or not rows:
            faults.append("patches[] missing or empty")
        else:
            for index, patch in enumerate(rows):
                if not isinstance(patch, dict):
                    faults.append(f"patches[{index}] is not an object")
                    continue
                if not isinstance(patch.get(CID_KEY), str) or not patch[CID_KEY].strip():
                    faults.append(f"patches[{index}] has no cid")
                else:
                    cid = patch[CID_KEY]
                    errors = canon.validate(cid)
                    if errors:
                        faults.append(f"patches[{index}] cid {cid}: {errors}")
                if not isinstance(patch.get("field"), str) or not patch["field"]:
                    faults.append(f"patches[{index}] has no field")
                elif spec is not None and spec.patch_fields and patch["field"] not in spec.patch_fields:
                    faults.append(
                        f"patches[{index}] field {patch['field']!r} not in {spec.patch_fields}"
                    )
                if "value" not in patch:
                    faults.append(f"patches[{index}] has no value")
                if HAS_MORE_KEY in patch:
                    faults.append(f"patches[{index}] carries has_more")
    else:
        rows = doc.get(NODES_KEY)
        if not isinstance(rows, list) or not rows:
            faults.append("nodes[] missing or empty")
        else:
            allowed = spec.namespaces if spec is not None else ()
            for index, node in enumerate(rows):
                if not isinstance(node, dict):
                    faults.append(f"nodes[{index}] is not an object")
                    continue
                cid = node.get(CID_KEY)
                if not isinstance(cid, str) or not cid.strip():
                    faults.append(f"nodes[{index}] has no cid")
                    continue
                if HAS_MORE_KEY in node:
                    faults.append(f"nodes[{index}] carries has_more")
                if spec is not None:
                    errors = canon.validate(cid)
                    if errors:
                        faults.append(f"{cid}: {errors}")
                    namespace = canon.namespace_for(cid)
                    if namespace is None:
                        faults.append(f"{cid} is not a known namespace")
                    elif allowed and namespace.prefix not in allowed:
                        faults.append(
                            f"{cid} is {namespace.prefix} but {agent} mints {allowed}"
                        )
                    tags = node.get("tags")
                    if isinstance(tags, dict) and tags:
                        if tags.get("wave") != spec.wave:
                            faults.append(
                                f"{cid} tags.wave={tags.get('wave')!r} != {spec.wave}"
                            )
                        if tags.get("authored_by") != agent:
                            faults.append(
                                f"{cid} tags.authored_by={tags.get('authored_by')!r}"
                            )
                        if tags.get("kind") != spec.kind:
                            faults.append(
                                f"{cid} tags.kind={tags.get('kind')!r} != {spec.kind}"
                            )
                        extra_open = OPEN_TAG_NAMESPACES | tag_namespaces_named(names)
                        for ns, value in tags.items():
                            if ns in canon.TAG_VOCABULARY and value not in canon.TAG_VOCABULARY[ns]:
                                faults.append(f"{cid} tag {ns}/{value} is outside vocabulary")
                            elif ns not in canon.TAG_VOCABULARY and ns not in extra_open:
                                faults.append(f"{cid} unknown tag namespace {ns!r}")
                    envelope = {CID_KEY, "tags", "body", "edges"}
                    for key in node:
                        if key in envelope:
                            continue
                        if key not in names:
                            faults.append(
                                f"{cid} writes `{key}` which the emit table never names"
                            )
    extra_top = {
        key
        for key in doc
        if key not in {NODES_KEY, PATCHES_KEY, HAS_MORE_KEY, "edges"}
    }
    for key in extra_top:
        if key not in names:
            faults.append(f"top-level `{key}` is not named in the emit table")
    return faults


def agents_on_disk() -> list[str]:
    names = {p.parent.name for p in AGENTS_DIR.glob("*/2_emit.md")}
    roster = [name for name in AGENTS if name in names]
    extras = sorted(names - set(AGENTS))
    return roster + extras


def main() -> int:
    rows: list[tuple[str, str, list[str]]] = []
    for agent in agents_on_disk():
        spec = AGENTS.get(agent)
        path = AGENTS_DIR / agent / "2_emit.md"
        text = path.read_text(encoding="utf-8")
        faults = check_order(agent, text, spec)
        faults.extend(check_example(agent, spec, emit_names(text)))
        rows.append((agent, spec.wave if spec else "-", faults))

    width = max(len(agent) for agent, _, _ in rows)
    print(f"  {'agent':<{width}}  {'wave':<6}  status")
    failed = 0
    for agent, wave, faults in rows:
        if faults:
            failed += 1
            print(f"  {agent:<{width}}  {wave:<6}  FAIL")
            for fault in faults:
                print(f"    - {fault}")
        else:
            print(f"  {agent:<{width}}  {wave:<6}  ok")
    print()
    print(f"{len(rows)} emit files, {len(rows) - failed} ok, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
