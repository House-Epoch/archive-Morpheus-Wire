"""Loop every agent's 2_emit.md: section order, envelope, and example syntax.

Read-only. Prints one line per agent and a summary. Exit 1 if anything failed.
Does not judge content — only whether the document is in the shape the runner
and the mandate actually read.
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

REQUIRED_HEADINGS = (
    "What you emit",
    "Only output",
    "You mint|You patch",
    "Field contract",
    "Fail conditions",
    "A worked answer —",
)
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
    found = headings(text)
    if not found:
        return ["no ## headings"]
    if found[0] != "What you emit":
        faults.append(f"opens with {found[0]!r}, not 'What you emit'")

    lines = text.splitlines()
    if len(lines) < 3 or not _AGENT_LINE.match(lines[2] if len(lines) > 2 else ""):
        # Agent line sits on line 3 after the blank after the first heading.
        agent_lines = [ln for ln in lines[:6] if ln.startswith("Agent:")]
        if not agent_lines:
            faults.append("missing `Agent: \\`name\\`.` line")
        else:
            match = _AGENT_LINE.match(agent_lines[0])
            if match is None:
                faults.append(f"agent line is {agent_lines[0]!r}")
            elif match.group(1) != agent:
                faults.append(f"agent line names {match.group(1)!r}")
    else:
        named = _AGENT_LINE.match(lines[2]).group(1)
        if named != agent:
            faults.append(f"agent line names {named!r}")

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

    sequence = [
        h
        for h in found
        if h
        in {
            "What you emit",
            "Only output",
            "You mint",
            "You patch",
            "Field contract",
            "Fail conditions",
        }
        or h.startswith("A worked answer")
    ]
    expected = [
        "What you emit",
        "Only output",
        "You mint" if want_mint else "You patch",
        "Field contract",
        "Fail conditions",
    ]
    core = [h for h in sequence if not h.startswith("A worked answer")]
    if core[:5] != expected:
        faults.append(f"core order {core} != {expected}")

    if not any(h.startswith("A worked answer") for h in found):
        faults.append("missing worked-answer heading")
    else:
        last = next(h for h in reversed(found) if h.startswith("A worked answer"))
        match = _WORKED.match(f"## {last}")
        if match is None:
            faults.append(f"worked-answer heading is {last!r}")
        elif match.group(1) != agent:
            faults.append(f"worked-answer names {match.group(1)!r}")
        if found[-1] != last and found[-1] not in OPTIONAL_AFTER_CONTRACT:
            # The worked answer must be the last H2; nothing after the example
            # is read into the mandate.
            after = found[found.index(last) + 1 :]
            if after:
                faults.append(f"headings after worked answer: {after}")

    extras = [
        h
        for h in found
        if h
        not in {
            "What you emit",
            "Only output",
            "You mint",
            "You patch",
            "Field contract",
            "Fail conditions",
        }
        and not h.startswith("A worked answer")
    ]
    for extra in extras:
        if extra not in OPTIONAL_AFTER_CONTRACT:
            faults.append(f"unexpected heading {extra!r}")
        else:
            # Optional procedure sits between Field contract and Fail conditions.
            i_contract = found.index("Field contract") if "Field contract" in found else -1
            i_fail = found.index("Fail conditions") if "Fail conditions" in found else -1
            i_extra = found.index(extra)
            if not (i_contract < i_extra < i_fail):
                faults.append(f"{extra!r} is not between Field contract and Fail conditions")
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
    if spec is not None and spec.name == "package_agent":
        doc, faults = _load_example(agent)
        if faults == ["no worked JSON example"]:
            return []
        if doc is not None:
            return ["package_agent is mechanical but carries a worked JSON example"]
        return faults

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

    if doc.get(HAS_MORE_KEY) is not False:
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
