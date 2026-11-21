"""Whether the shared prefix actually held, and what it cost where it did not.

Providers cache on a matching *prefix*: everything up to the first byte that
differs from an earlier request can be served from cache, everything after it is
billed at the full input rate. That makes prompt **order** a price rather than a
style choice, and v1.5 builds the whole payload around it — segments are emitted
most-stable-first and `context/assembly.py` raises rather than emit them any
other way.

What is new, and what makes this script worth more than it was, is that v1.5
**records the hash**. Every call writes `prefix_hash` (segments 1..8) and every
agent writes `shared_prefix_hash` (segments 1..6) into its artifacts, so the
question "did the cache boundary hold" stopped being an inference from character
counts and became a comparison of two hex strings. This script asks it three
ways:

1. **Did the fan-out hold?** Every call of one agent must report the agent's
   declared `prefix_hash`. The runner asserts this live and stops the run on a
   mismatch; asking again from the artifacts catches the case where the run did
   not stop — an overwritten file, a resumed run, a hand-edited sandbox.
2. **Do the recorded hashes match the recorded bytes?** The segments are on disk
   in `prefix.md`. Re-hashing them with the pipeline's own function answers
   whether the artifact describes the call that was actually made.
3. **Did the wave hold?** Two agents in one wave share segments 1..6 and diverge
   at 7 by construction. `shared_prefix_hash` is that property, and a wave whose
   agents disagree on it is a wave paying for the manuscript once per agent.

    python scripts/audit_prompt_cache.py                 # static: the per-call floor
    python scripts/audit_prompt_cache.py sandboxes/<id>  # measured: a real run

This script reports. It does not repair a hash, rewrite a bundle, or decide that
an answer was worth its price — it counts bytes and compares digests, which is
the whole of what a mechanical layer may do with an agent's output.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from storyatom.agents.roles import MissingRolePrompt, default_prompts  # noqa: E402
from storyatom.context.assembly import (  # noqa: E402
    PREFIX_THROUGH,
    SHARED_THROUGH,
    Segment,
)
# The hash function itself, imported rather than restated. A second copy of the
# rule would agree with itself and not with the pipeline, which is precisely the
# failure this audit exists to catch — an audit that computes its own digest
# reports that the prefix held right up until the two definitions drift.
from storyatom.context.assembly import _hash as hash_segments  # noqa: E402
from storyatom.context.standing import GENERIC_SYSTEM  # noqa: E402
from storyatom.policy import resolve_policy  # noqa: E402
from storyatom.sandbox.artifacts import walk_agent_dirs  # noqa: E402
from storyatom.usage.pricing import PricingTable  # noqa: E402
from storyatom.waves.spec import WAVE_ORDER, agents_for  # noqa: E402

# No tokenizer ships with this project and neither provider exposes one, so
# character counts are converted with a ratio. 4.0 is the usual English/JSON
# figure; sandbox mode replaces it with a measured value the moment a run's
# usage records give it something to calibrate against.
DEFAULT_CHARS_PER_TOKEN = 4.0

SEGMENT_RE = re.compile(
    r"^## segment (?P<index>[0-9.]+) — (?P<name>.*?) \(varies by (?P<varies>[a-z]+)\)$",
    re.M,
)
PREFIX_HASH_RE = re.compile(r"^- prefix_hash: `([0-9a-f]{8,})`", re.M)
SHARED_HASH_RE = re.compile(r"^- shared_prefix_hash[^:]*: `([0-9a-f]{8,})`", re.M)


def tokens(chars: int, ratio: float = DEFAULT_CHARS_PER_TOKEN) -> int:
    return int(round(chars / ratio))


def usd(tok: int, per_1m: float) -> float:
    return tok * per_1m / 1_000_000.0


# --------------------------------------------------------------------------- #
# static mode
# --------------------------------------------------------------------------- #

def report_static(freedom: str, scope: str) -> int:
    """What every call pays before a single row of source is counted.

    Segments 2..6 are the registries and the manuscript, and neither exists
    without a store and a grid — so this mode prices the two ends it can read off
    disk: segment 1, which is one string for every agent in the system, and
    segments 7 and 8, which are per agent and are where the shared prefix ends.
    """
    policy = resolve_policy(freedom, scope)
    prompts = default_prompts()
    pricing = PricingTable.from_env()

    generic = len(GENERIC_SYSTEM)
    print(f"\n== STATIC — the per-call floor  (freedom={freedom} scope={scope}) ==\n")
    print(f"  segment 1 · generic system : {generic:>8,} chars  ~{tokens(generic):>7,} tok")
    print("  (identical for every agent in the system — varies by: never)\n")

    rows: list[tuple[str, str, int, int]] = []
    missing: list[str] = []
    for wave in WAVE_ORDER:
        try:
            specs = agents_for(wave, policy)
        except Exception as exc:  # a scope may not resolve every wave
            print(f"  wave {wave}: {type(exc).__name__}: {exc}")
            continue
        for spec in specs:
            try:
                role = prompts.role_prompt(spec.name, policy)
            except MissingRolePrompt:
                missing.append(spec.name)
                continue
            mandate = prompts.output_mandate(spec.name)
            rows.append((wave, spec.name, len(role), len(mandate)))

    print(f"  {'wave':<6}{'agent':<24}{'segment 7':>12}{'segment 8':>12}{'~tok':>9}")
    print(f"  {'-' * 63}")
    for wave, name, role_chars, mandate_chars in rows:
        total = role_chars + mandate_chars
        print(
            f"  {wave:<6}{name:<24}{role_chars:>12,}{mandate_chars:>12,}"
            f"{tokens(total):>9,}"
        )

    if missing:
        print(
            f"\n  no role prompt on disk for: {', '.join(sorted(missing))}\n"
            f"  (agent_prompts/agents/<agent>/1_role.md — segment 7 has no substitute)"
        )

    if rows:
        per_call = [generic + r[2] + r[3] for r in rows]
        widest = max(per_call)
        narrowest = min(per_call)
        print(
            f"\n  per call, segments 1+7+8 : {narrowest:,} to {widest:,} chars "
            f"(~{tokens(narrowest):,} to {tokens(widest):,} tok)"
        )

    grok = pricing.grok
    print(
        f"\n  grok input ${grok.short_input_per_1m}/1M vs cached "
        f"${grok.short_cached_input_per_1m}/1M "
        f"({grok.short_input_per_1m / grok.short_cached_input_per_1m:.1f}x) · "
        f"deepseek miss ${pricing.deepseek.cache_miss_input_per_1m}/1M vs hit "
        f"${pricing.deepseek.cache_hit_input_per_1m}/1M "
        f"({pricing.deepseek.cache_miss_input_per_1m / pricing.deepseek.cache_hit_input_per_1m:.0f}x)"
    )
    print(
        "\n  This is a floor and a small one. Segment 2 is the whole manuscript and\n"
        "  segments 3..6 are every registry declared so far — both dwarf the numbers\n"
        "  above, both are byte-identical across a wave, and both are the reason the\n"
        "  role prompt sits at segment 7 instead of in a system message. Run this\n"
        "  against a sandbox to see what they actually weighed.\n"
    )
    return 0


# --------------------------------------------------------------------------- #
# sandbox mode — reading the artifacts back
# --------------------------------------------------------------------------- #

@dataclass
class Call:
    """One `*.usage.json`, which is where a call records the hash it assembled."""

    target: str
    pass_no: int
    priming: bool
    prefix_hash: str
    provider: str
    input_tokens: int | None
    tail_chars: int          # segments 9..10, from the call's own prompt file


@dataclass
class Bundle:
    """One agent's directory: the prefix it declared and the calls that cited it."""

    agent: str
    wave: str
    declared_prefix_hash: str
    declared_shared_hash: str
    segments: list[Segment]
    exact: bool              # the parse of prefix.md round-tripped byte for byte
    prefix_chars: int
    calls: list[Call] = field(default_factory=list)
    #: The medium this bundle was assembled for, "" where the run declared none.
    #: A per-scope run makes one bundle per medium at the branching waves, and
    #: they are separate bundles here on purpose: their prefixes differ by design
    #: — that is what the scope directive is — so pooling them would report a
    #: designed difference as a cache break.
    scope: str = ""

    @property
    def label(self) -> str:
        return f"{self.agent} ({self.scope})" if self.scope else self.agent

    @property
    def strays(self) -> list[Call]:
        """Calls citing a hash other than the one this agent declared."""
        return [c for c in self.calls if c.prefix_hash != self.declared_prefix_hash]


def parse_prefix(text: str) -> tuple[list[Segment], bool]:
    """Segments 1..8 out of `prefix.md`, and whether the parse is byte-exact.

    `exact` is the whole reason this returns two things. Re-rendering the parsed
    segments and comparing them to the file is cheap, and without it a parser
    that lost a newline would recompute a different digest and this script would
    report a cache break that never happened. An audit is allowed to say it
    could not read something; it is not allowed to invent a fault.
    """
    marks = list(SEGMENT_RE.finditer(text))
    if not marks:
        return ([], False)

    segments: list[Segment] = []
    for n, mark in enumerate(marks):
        # `_render_prefix` writes: header, "", text, "" — joined on "\n". So the
        # body starts two newlines after the header and ends two before the next.
        start = mark.end() + 2
        if n + 1 < len(marks):
            end = marks[n + 1].start() - 2
        else:
            end = len(text) - 1 if text.endswith("\n") else len(text)
        try:
            index = float(mark.group("index"))
        except ValueError:
            return ([], False)
        segments.append(
            Segment(
                index=index,
                name=mark.group("name"),
                text=text[start:end] if end >= start else "",
                varies_by=mark.group("varies"),
            )
        )

    rendered: list[str] = []
    for seg in segments:
        rendered.append(f"## segment {seg.index:g} — {seg.name} (varies by {seg.varies_by})")
        rendered.extend(("", seg.text, ""))
    return (segments, "\n".join(rendered) == text[marks[0].start():])


def load_bundle(directory: Path, wave: str, agent: str, scope: str = "") -> Bundle | None:
    prefix_file = directory / "prefix.md"
    if not prefix_file.is_file():
        return None
    text = prefix_file.read_text(encoding="utf-8", errors="replace")
    declared = PREFIX_HASH_RE.search(text)
    shared = SHARED_HASH_RE.search(text)
    segments, exact = parse_prefix(text)

    bundle = Bundle(
        agent=agent,
        wave=wave,
        declared_prefix_hash=declared.group(1) if declared else "",
        declared_shared_hash=shared.group(1) if shared else "",
        segments=segments,
        exact=exact,
        prefix_chars=sum(len(s.text) for s in segments),
        scope=scope,
    )

    for usage_file in sorted(directory.glob("*.usage.json")):
        try:
            record = json.loads(usage_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        slug = usage_file.name[: -len(".usage.json")]
        prompt_file = directory / f"{slug}.prompt.md"
        tail = 0
        if prompt_file.is_file():
            tail = len(prompt_file.read_text(encoding="utf-8", errors="replace"))
        bundle.calls.append(
            Call(
                target=str(record.get("target") or ""),
                pass_no=int(record.get("pass") or 1),
                priming=bool(record.get("priming")),
                prefix_hash=str(record.get("prefix_hash") or ""),
                provider=str(record.get("provider") or ""),
                input_tokens=record.get("input_tokens"),
                tail_chars=tail,
            )
        )
    return bundle


def load_bundles(root: Path) -> list[Bundle]:
    """Every agent directory under a sandbox's `agents/`, in wave order.

    `walk_agent_dirs` is what knows there are two layouts — the unscoped
    directory, and the per-medium one a scoped run writes at a branching wave.
    One agent under four scopes is four bundles, which is the point: their
    prefixes are meant to differ.
    """
    out: list[Bundle] = []
    for found in walk_agent_dirs(root):
        bundle = load_bundle(found.path, found.wave, found.agent, found.scope)
        if bundle is not None:
            out.append(bundle)
    order = {w: n for n, w in enumerate(WAVE_ORDER)}
    out.sort(key=lambda b: (order.get(b.wave, len(order)), b.agent, b.scope))
    return out


def calibrate(bundles: list[Bundle]) -> tuple[float, str]:
    """Chars per token, measured against what the provider actually billed.

    Now measurable per call rather than per phase: the prefix is written once and
    each call records the tokens it was billed for, so the sum is
    `prefix + tail` against `input_tokens`. A guess of 4.0 and a measurement of
    3.1 differ by a quarter of every number below, so the guess is used only when
    a run has left nothing to check it against — and the report says which.
    """
    chars = toks = 0
    counted = 0
    for bundle in bundles:
        for call in bundle.calls:
            if not isinstance(call.input_tokens, int) or call.input_tokens <= 0:
                continue
            chars += bundle.prefix_chars + call.tail_chars
            toks += call.input_tokens
            counted += 1
    if not (chars and toks):
        return (DEFAULT_CHARS_PER_TOKEN, "assumed (no priced calls)")
    ratio = chars / toks
    # Outside this band it is not a language, it is a broken pairing — a usage
    # record that never matched its bundle, or a partially written run. Trusting
    # it silently would scale every figure below by the size of the mistake.
    if 1.5 <= ratio <= 12.0:
        return (ratio, f"measured over {counted} priced calls")
    return (
        DEFAULT_CHARS_PER_TOKEN,
        f"assumed (measured {ratio:,.1f} is out of range — check the usage records)",
    )


# --------------------------------------------------------------------------- #
# sandbox mode — the three questions
# --------------------------------------------------------------------------- #

def check_hashes(bundle: Bundle) -> list[str]:
    """Question 2: do the recorded hashes describe the recorded bytes?"""
    problems: list[str] = []
    if not bundle.exact:
        problems.append(
            "prefix.md did not parse back byte-for-byte, so its digest cannot be "
            "recomputed. Reported as unread rather than as a mismatch."
        )
        return problems
    if bundle.declared_prefix_hash:
        again = hash_segments(bundle.segments, PREFIX_THROUGH)
        if again != bundle.declared_prefix_hash:
            problems.append(
                f"segments 1..8 on disk hash to {again[:12]}, and prefix.md declares "
                f"{bundle.declared_prefix_hash[:12]}. The artifact does not describe "
                f"the call that was made."
            )
    if bundle.declared_shared_hash:
        again = hash_segments(bundle.segments, SHARED_THROUGH)
        if again != bundle.declared_shared_hash:
            problems.append(
                f"segments 1..6 on disk hash to {again[:12]}, and prefix.md declares "
                f"{bundle.declared_shared_hash[:12]}."
            )
    return problems


def first_divergence(bundles: list[Bundle]) -> str:
    """The first segment on which a wave's agents stop agreeing.

    Only segments 1..6 are compared: segment 7 is the role prompt and differs
    between two agents by definition, which is where the shared prefix is
    designed to end.
    """
    usable = [b for b in bundles if b.exact]
    if len(usable) < 2:
        return "(cannot tell — prefix.md did not parse for enough agents)"
    reference = usable[0]
    for seg in reference.segments:
        if seg.index > SHARED_THROUGH:
            break
        for other in usable[1:]:
            mate = next((s for s in other.segments if s.index == seg.index), None)
            if mate is None:
                return f"segment {seg.index:g} ({seg.name}) is absent from {other.label}"
            if mate.text != seg.text:
                return (
                    f"segment {seg.index:g} ({seg.name}) — {reference.label} and "
                    f"{other.label} sent different text"
                )
    return "(segments 1..6 agree; the recorded hashes disagree anyway)"


def report_sandbox(root: Path) -> int:
    bundles = load_bundles(root)
    if not bundles:
        print(f"No agent bundles under {root}/agents/ — run a project first.")
        return 1

    ratio, how = calibrate(bundles)
    pricing = PricingTable.from_env()
    calls_total = sum(len(b.calls) for b in bundles)

    print(f"\n== MEASURED — {root.name} ==")
    print(f"   {len(bundles)} agents · {calls_total} calls · {ratio:.2f} chars/token, {how}\n")

    faults = 0
    fanout_recoverable = 0

    print("-- 1 · the fan-out: every call of an agent citing one prefix " + "-" * 12)
    print(f"\n   {'wave':<6}{'agent':<32}{'calls':>7}{'prefix chars':>14}{'held':>8}")
    print(f"   {'-' * 67}")
    for bundle in bundles:
        strays = bundle.strays
        verdict = "yes" if not strays else f"NO ({len(strays)})"
        if strays:
            faults += 1
        # The first call of a fan-out writes the cache rather than reading it, so
        # only the other N-1 copies can move from miss pricing to hit pricing.
        # Counting the warming call among them overstates every byte below.
        fanout_recoverable += bundle.prefix_chars * max(0, len(bundle.calls) - 1)
        print(
            f"   {bundle.wave:<6}{bundle.label:<32}{len(bundle.calls):>7}"
            f"{bundle.prefix_chars:>14,}{verdict:>8}"
        )
    for bundle in bundles:
        for call in bundle.strays:
            print(
                f"\n   {bundle.label}: the call for {call.target or 'the whole source'} "
                f"(pass {call.pass_no}) cites {call.prefix_hash[:12] or '(none)'}, and the "
                f"agent declares {bundle.declared_prefix_hash[:12]}. Segments 1..8 must be "
                f"byte-identical across a fan-out; only 9 and 10 may vary."
            )

    print("\n-- 2 · the artifacts: do the recorded hashes match the recorded bytes " + "-" * 4)
    clean = True
    for bundle in bundles:
        for problem in check_hashes(bundle):
            clean = False
            faults += 1
            print(f"\n   {bundle.label}: {problem}")
    if clean:
        print("\n   every prefix.md re-hashes to the value it declares.")

    print("\n-- 3 · the wave: agents sharing segments 1..6 " + "-" * 27)
    # Keyed by wave AND scope. Segment 2.5 is the resolved run policy and it
    # states the medium, so segments 1..6 differ between two scopes by design —
    # pooling four media into one wave group would report that design as a cache
    # break and hide a real one behind it. One medium's pass over a wave is the
    # unit the provider's cache is actually asked to hold.
    by_wave: dict[tuple[str, str], list[Bundle]] = defaultdict(list)
    for bundle in bundles:
        by_wave[(bundle.wave, bundle.scope)].append(bundle)

    shared_recoverable = 0
    order = {w: n for n, w in enumerate(WAVE_ORDER)}
    print(f"\n   {'wave':<6}{'scope':<16}{'agents':>8}{'shared 1..6':>14}{'one cache unit':>17}")
    print(f"   {'-' * 61}")
    for wave, scope in sorted(
        by_wave, key=lambda key: (order.get(key[0], len(order)), key[1])
    ):
        group = by_wave[(wave, scope)]
        hashes = {b.declared_shared_hash for b in group if b.declared_shared_hash}
        shared_chars = min(
            (sum(len(s.text) for s in b.segments if s.index <= SHARED_THROUGH) for b in group),
            default=0,
        )
        if len(hashes) <= 1:
            verdict = "yes"
            # Agent 2..N of a wave can hit the cache agent 1 wrote, but only on
            # their priming call — every later call of theirs is already counted
            # against their own fan-out above.
            shared_recoverable += shared_chars * max(0, len(group) - 1)
        else:
            verdict = f"NO ({len(hashes)})"
            faults += 1
        print(
            f"   {wave:<6}{scope or '(unscoped)':<16}{len(group):>8}"
            f"{shared_chars:>14,}{verdict:>17}"
        )
        if len(hashes) > 1:
            print(f"          first divergence: {first_divergence(group)}")

    grok, ds = pricing.grok, pricing.deepseek
    recoverable = fanout_recoverable + shared_recoverable
    tok = tokens(recoverable, ratio)
    print("\n== WHAT THE PREFIX IS WORTH ==\n")
    print(f"   re-sent within a fan-out  : {fanout_recoverable:>12,} chars")
    print(f"   re-sent across a wave     : {shared_recoverable:>12,} chars")
    print(f"   total                     : {recoverable:>12,} chars  (~{tok:,} tok)")
    print(
        f"\n   at grok rates    : ${usd(tok, grok.short_input_per_1m):.2f} full"
        f"  ->  ${usd(tok, grok.short_cached_input_per_1m):.2f} cached"
        f"  = ${usd(tok, grok.short_input_per_1m) - usd(tok, grok.short_cached_input_per_1m):.2f}"
    )
    print(
        f"   at deepseek rates: ${usd(tok, ds.cache_miss_input_per_1m):.2f} miss"
        f"  ->  ${usd(tok, ds.cache_hit_input_per_1m):.2f} hit"
        f"  = ${usd(tok, ds.cache_miss_input_per_1m) - usd(tok, ds.cache_hit_input_per_1m):.2f}"
    )
    print(
        "\n   This is what the cache is being asked to carry, not a saving already\n"
        "   banked — a prefix that held is a prefix eligible for hit pricing, and\n"
        "   whether the provider served it is on the bill, not in these files.\n"
    )

    if faults:
        print(f"   {faults} problem(s) above. A moving prefix changes nothing about the")
        print("   answers and multiplies the cost of every call behind it, which is why")
        print("   it has to be read off the artifacts rather than noticed on an invoice.\n")
    return 1 if faults else 0


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    freedom = os.getenv("STORYATOM_CREATIVE_FREEDOM", "balanced")
    scope = os.getenv("STORYATOM_SCOPE", "full-feature")
    if args:
        root = Path(args[0])
        if not root.is_dir():
            print(f"Not a project sandbox: {root}")
            return 1
        return report_sandbox(root)
    return report_static(freedom, scope)


if __name__ == "__main__":
    raise SystemExit(main())
