"""Where the prompt cache breaks, and what the stable blocks behind it cost.

Providers cache on a matching *prefix*. Everything up to the first byte that
differs from an earlier request can be served from cache; everything after it is
billed at the full input rate. That makes prompt **order** a price rather than a
style choice — a block that is byte-identical across forty calls is still paid
for forty times if one call-unique line sits in front of it.

`AgentBase.run_json` already puts the source grid ahead of the per-call slice for
exactly this reason. This script asks whether the rest of the prompt earns the
same treatment, and answers without spending a call:

    python scripts/audit_prompt_cache.py                 # static: the floor every call pays
    python scripts/audit_prompt_cache.py sandboxes/<id>  # measured: a real run's bundles

Static mode reads `agent_prompts/` and prices the **shared system stack** — the
eight blocks `build_system` places in front of every role prompt. That is the
floor: no run can pay less than this per call, whatever its source.

Sandbox mode reads the `prompt_bundle.*.md` artifacts a run leaves behind,
reconstructs what went on the wire, and reports per phase: the real common
prefix, which `##` block first diverges, and how many **stable bytes sit behind
that break** — the recoverable waste, which is the number worth acting on.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from storyatom.agents.base import AgentBase  # noqa: E402
from storyatom.config import load_config  # noqa: E402
from storyatom.policy import resolve_policy  # noqa: E402
from storyatom.usage.pricing import PricingTable  # noqa: E402

# No tokenizer ships with this project and neither provider exposes one, so
# character counts are converted with a ratio. 4.0 is the usual English/JSON
# figure; sandbox mode replaces it with a measured value the moment a run's
# `usage.json` gives it something to calibrate against.
DEFAULT_CHARS_PER_TOKEN = 4.0

SYSTEM_DELIM = "\n## SYSTEM\n\n"
USER_DELIM = "\n## USER\n\n"
BLOCK_RE = re.compile(r"^## .*$", re.M)
OMITTED_RE = re.compile(r"\[\.\.\. ([\d,]+) of ([\d,]+) characters omitted")

# The roles a run can issue, with the prompt file each reads. Kept here rather
# than imported because the pipeline names them at call sites, not in a table.
ROLES = [
    ("world", "world_prompt.md", "world_graph_example.json", "xai"),
    ("story", "story_agent.md", "story_graph_example.json", "xai"),
    ("enrich:cast", "cast_agent.md", "cast_graph_example.json", "xai"),
    ("enrich:location", "location_agent.md", "location_graph_example.json", "xai"),
    ("enrich:prop", "prop_agent.md", "prop_graph_example.json", "xai"),
    ("scenes", "scene_agent.md", "scene_graph_example.json", "xai"),
    ("cut", "cut_agent.md", "cut_graph_example.json", "xai"),
    ("beats", "beat_agent.md", "beat_graph_example.json", "xai"),
    ("pages", "page_agent.md", "pages_graph_example.json", "xai"),
    # The response shape, not the graph shape — this is what the frames call
    # site sends. Auditing the graph example here would price a prompt the
    # pipeline no longer builds, and overstate frames by the difference.
    ("frames", "frame_agent.md", "frames_response_example.json", "deepseek"),
]


def tokens(chars: int, ratio: float = DEFAULT_CHARS_PER_TOKEN) -> int:
    return int(round(chars / ratio))


def usd(tok: int, per_1m: float) -> float:
    return tok * per_1m / 1_000_000.0


def offline_agent() -> AgentBase:
    """An AgentBase that can build prompts but cannot call anything.

    `__init__` constructs provider clients and raises on a missing key, which
    would make this script demand credentials to read files off disk. Only
    `config` and `prompts_dir` are touched by the prompt builders, so those are
    the only two set — an instance that physically cannot reach a provider is
    also the honest shape for an offline audit.
    """
    agent = AgentBase.__new__(AgentBase)
    agent.config = load_config()
    agent.prompts_dir = agent.config.prompts_dir
    return agent


def shared_stack(agent: AgentBase, freedom: str, scope: str) -> str:
    """The exact bytes `build_system` puts in front of every role prompt."""
    policy = resolve_policy(freedom, scope)
    return agent.build_system("", freedom, scope, policy)


def role_system(agent: AgentBase, role_file: str, example: str, freedom: str, scope: str) -> str:
    """The full system message for one role, as `run_json` would assemble it."""
    policy = resolve_policy(freedom, scope)
    role_prompt = agent.read_role_prompt(role_file, policy.scope.key)
    try:
        body = agent.read_schema_example(example)
    except Exception:
        body = ""
    if body:
        role_prompt += (
            "\n\n## SCHEMA EXAMPLE (" + example + ")\n"
            "Shape contract for your JSON output. Match field names, nesting, and pointer "
            "shapes (cast_age_state / prop_state). Do not copy example story content.\n\n"
            "```json\n" + body + "\n```\n"
        )
    return agent.build_system(role_prompt, freedom, scope, policy)


# --------------------------------------------------------------------------- #
# static mode
# --------------------------------------------------------------------------- #


def report_static(freedom: str, scope: str) -> None:
    agent = offline_agent()
    pricing = PricingTable.from_env()
    stack = shared_stack(agent, freedom, scope)
    stack_tok = tokens(len(stack))

    print(f"\n== STATIC — the stack every call re-sends  (freedom={freedom} scope={scope}) ==\n")
    print(f"  shared system stack : {len(stack):>8,} chars  ~{stack_tok:>7,} tok")
    print("  (output_mandate, freedom, scope, RESOLVED RUN POLICY, atmosphere,")
    print("   composition, vocabulary, dialogue, context contracts, excerpt help")
    print("   — identical on every call)\n")

    print(f"  {'role':<18}{'system chars':>14}{'~tok':>9}{'of which shared':>18}")
    print(f"  {'-' * 59}")
    for name, file, example, _provider in ROLES:
        try:
            sys_text = role_system(agent, file, example, freedom, scope)
        except Exception as exc:  # a scope may not ship every role's prompt
            print(f"  {name:<18}{'—':>14}{'':>9}   {type(exc).__name__}")
            continue
        share = stack_tok / max(1, tokens(len(sys_text)))
        print(
            f"  {name:<18}{len(sys_text):>14,}{tokens(len(sys_text)):>9,}"
            f"{share:>17.0%}"
        )

    grok, ds = pricing.grok, pricing.deepseek
    print("\n  Re-sending the shared stack alone, by run size:\n")
    print(f"  {'calls':>7}{'tokens':>12}{'grok uncached':>16}{'grok cached':>14}{'saved':>10}")
    print(f"  {'-' * 59}")
    for n in (20, 50, 100, 200, 400):
        total = stack_tok * n
        full = usd(total, grok.short_input_per_1m)
        cached = usd(total, grok.short_cached_input_per_1m)
        print(f"  {n:>7,}{total:>12,}{full:>15.2f} {cached:>13.2f}{full - cached:>10.2f}")
    print(
        f"\n  grok input ${grok.short_input_per_1m}/1M vs cached "
        f"${grok.short_cached_input_per_1m}/1M ({grok.short_input_per_1m / grok.short_cached_input_per_1m:.1f}x) · "
        f"deepseek miss ${ds.cache_miss_input_per_1m}/1M vs hit ${ds.cache_hit_input_per_1m}/1M "
        f"({ds.cache_miss_input_per_1m / ds.cache_hit_input_per_1m:.0f}x)"
    )
    print(
        "\n  This is the floor, not the bill. It counts no source grid, no graph\n"
        "  context and no schema payload — every one of which is larger, and every\n"
        "  one of which is billed the same way.\n"
    )


# --------------------------------------------------------------------------- #
# sandbox mode
# --------------------------------------------------------------------------- #


@dataclass
class Bundle:
    phase: str
    role: str
    system: str
    user: str
    truncated: int  # chars the artifact dropped; 0 when whole

    @property
    def wire(self) -> str:
        """What the provider sees, for prefix purposes: system then user."""
        return self.system + "\n" + self.user


def phase_of(root: Path, path: Path) -> str:
    """The phase label for a bundle: its directory relative to `agents/`.

    Enrichment writes one level deeper than the rest — `phase_03_enrich/cast`,
    `/locations`, `/props` — so the directory *name* alone would both collide
    across phases and lose which role wrote it. The relative path keeps each
    role's calls in their own group, which is the unit a prefix is shared over.
    """
    try:
        rel = path.parent.relative_to(root / "agents")
    except ValueError:
        return path.parent.name
    # `as_posix`, not `str`: this is a phase key that gets compared, grouped and
    # printed, not a path that gets opened. On Windows `str` yields
    # `phase_03_enrich\cast`, which is a different key from the one every other
    # platform produces and from the one the tests assert.
    return rel.as_posix()


def load_bundles(root: Path) -> list[Bundle]:
    out: list[Bundle] = []
    # Recursive: a one-level glob silently dropped every enrichment bundle,
    # which is a whole phase missing from the call count, the prompt total and
    # the recoverable figure — an audit that reports less than it measured.
    for path in sorted(root.glob("agents/**/prompt_bundle.*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        i = text.find(SYSTEM_DELIM)
        j = text.find(USER_DELIM, i + 1 if i >= 0 else 0)
        if i < 0 or j < 0:
            continue
        # The writer separates the two sections with `\n\n` and the delimiter
        # claims only the second newline, so the first stays glued to the system
        # text. Constant across every bundle and therefore harmless to the prefix
        # arithmetic, but it makes `system` not the bytes that were sent.
        system = text[i + len(SYSTEM_DELIM) : j]
        if system.endswith("\n"):
            system = system[:-1]
        user = text[j + len(USER_DELIM) :]
        cut = 0
        hit = OMITTED_RE.search(user)
        if hit:
            cut = int(hit.group(1).replace(",", ""))
            user = user[: hit.start()]
        role = text.split("\n", 1)[0].lstrip("# ").strip()
        out.append(Bundle(phase_of(root, path), role, system, user, cut))
    return out


def calibrate(root: Path) -> tuple[float, str]:
    """Chars per token, measured against what the provider actually billed.

    A ratio guessed at 4.0 and a ratio measured at 3.1 differ by a quarter of
    every number below, so the guess is only used when a run has left nothing to
    check it against.
    """
    usage = root / "usage.json"
    if not usage.is_file():
        return DEFAULT_CHARS_PER_TOKEN, "assumed (no usage.json)"
    try:
        calls = json.loads(usage.read_text(encoding="utf-8")).get("calls") or []
    except Exception:
        return DEFAULT_CHARS_PER_TOKEN, "assumed (unreadable usage.json)"

    by_slug: dict[str, int] = {}
    for call in calls:
        role = str(call.get("role") or "")
        slug = re.sub(r"[^a-z0-9]+", "_", role.lower()).strip("_")
        prompt_tok = call.get("input_tokens")
        if slug and isinstance(prompt_tok, int) and prompt_tok > 0:
            by_slug[slug] = prompt_tok

    chars = toks = 0
    for path in sorted(root.glob("agents/**/prompt_bundle.*.md")):
        slug = path.name[len("prompt_bundle.") : -len(".md")]
        if slug not in by_slug:
            continue
        head = path.read_text(encoding="utf-8", errors="replace")
        i, j = head.find(SYSTEM_DELIM), head.find(USER_DELIM)
        if i < 0 or j < 0 or OMITTED_RE.search(head):
            continue  # a clipped artifact would understate the ratio
        chars += len(head) - i - len(SYSTEM_DELIM) - len(USER_DELIM)
        toks += by_slug[slug]
    if toks and chars:
        ratio = chars / toks
        # A ratio outside this band is not a language, it is a broken pairing —
        # a usage.json whose calls never matched their bundles, a stubbed token
        # count, or a partially written run. Silently trusting it would scale
        # every figure in the report by the size of the mistake, so the guess is
        # used instead and the report says which it used.
        if 1.5 <= ratio <= 12.0:
            return ratio, f"measured over {len(by_slug)} priced calls"
        return (
            DEFAULT_CHARS_PER_TOKEN,
            f"assumed (measured {ratio:,.1f} is out of range — check usage.json)",
        )
    return DEFAULT_CHARS_PER_TOKEN, "assumed (no matched calls)"


def common_prefix(texts: list[str]) -> int:
    if not texts:
        return 0
    first, shortest = texts[0], min(len(t) for t in texts)
    n = 0
    while n < shortest and all(t[n] == first[n] for t in texts[1:]):
        n += 1
    return n


def blocks(text: str) -> list[tuple[str, str]]:
    """Split a prompt into its `## HEADER` sections, in order."""
    marks = [(m.start(), m.group().strip()) for m in BLOCK_RE.finditer(text)]
    if not marks:
        return [("(unsectioned)", text)]
    out: list[tuple[str, str]] = []
    if marks[0][0] > 0:
        out.append(("(preamble)", text[: marks[0][0]]))
    for k, (start, header) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else len(text)
        out.append((header, text[start:end]))
    return out


@dataclass
class PhaseAudit:
    """What one phase's calls share, and what they needlessly re-pay for."""

    prefix: int  # chars every call of the phase has in common
    broke_in: str  # the block the first divergence falls inside
    stable_behind: int  # chars that never varied yet sit behind the break
    rows: list[tuple[str, int, int, bool]]  # label, distinct bodies, size, recoverable


def audit_wires(wires: list[str]) -> PhaseAudit:
    """The finding, separated from the printing so it can be tested directly.

    This lived inline in `report_sandbox`, which meant the only way to check it
    was to restate it — and a test that restates the logic it is checking agrees
    with every bug the logic has.
    """
    pre = common_prefix(wires)

    # Where the break lands, named by the block it falls inside.
    broke_in = "(start)"
    cursor = 0
    for header, body in blocks(wires[0] if wires else ""):
        if cursor + len(body) > pre:
            broke_in = header
            break
        cursor += len(body)

    # Blocks that never vary across this phase's calls. Any of them lying
    # behind the break is paid at full rate for no reason other than where it
    # sits in the string.
    #
    # Keyed by (header, nth occurrence), not by header alone. Markdown allows a
    # heading to repeat — the excerpt grid and the embedded source both emit
    # `##` lines this splitter cannot tell apart from a prompt section. Merging
    # the occurrences corrupts the answer in both directions: two
    # stable-but-different bodies read as one variable block, and `position`
    # taking whichever came first can place a block in front of a break it
    # actually sits behind.
    seen: dict[tuple[str, int], set[str]] = defaultdict(set)
    size: dict[tuple[str, int], int] = defaultdict(int)
    position: dict[tuple[str, int], int] = {}
    # How many of this phase's calls actually carried the block. One distinct
    # body is not the same claim as *always sent*: several blocks here are
    # conditional — `## NARRATIVES FOR THIS EVENT` is emitted only for events
    # that have them, `## BEAT STAGING` only when the beat staged anyone — so a
    # block present in one call of ten has exactly one body and is not stable at
    # all. Counting it as recoverable multiplied a single occurrence by every
    # other call in the phase and inflated the one number this whole audit
    # exists to report.
    occurrences: dict[tuple[str, int], int] = defaultdict(int)
    for wire in wires:
        at = 0
        nth: dict[str, int] = defaultdict(int)
        for header, body in blocks(wire):
            nth[header] += 1
            key = (header, nth[header])
            seen[key].add(body)
            occurrences[key] += 1
            size[key] = max(size[key], len(body))
            position.setdefault(key, at)
            at += len(body)

    # A cache is written by the first request that misses it, so the first call
    # of a phase cannot be a hit however the prompt is ordered — it is what
    # populates the prefix. Only the other `len(wires) - 1` copies can move from
    # miss pricing to hit pricing, and counting the warming call among them
    # overstates every byte and dollar reported as recoverable. This is the same
    # rule the staged frames dispatch is built on.
    billable = max(0, len(wires) - 1)

    stable_behind = 0
    rows: list[tuple[str, int, int, bool]] = []
    for (header, occurrence), values in seen.items():
        behind = position.get((header, occurrence), 0) >= pre
        # Stable means *every* call sent it and they all sent the same bytes.
        # Either half alone is not enough to price it as a hit.
        stable = len(values) == 1 and occurrences[(header, occurrence)] == len(wires)
        if stable and behind:
            stable_behind += size[(header, occurrence)] * billable
        label = header if occurrence == 1 else f"{header}  (#{occurrence})"
        rows.append((label, len(values), size[(header, occurrence)], stable and behind))

    return PhaseAudit(prefix=pre, broke_in=broke_in, stable_behind=stable_behind, rows=rows)


def report_sandbox(root: Path) -> int:
    bundles = load_bundles(root)
    if not bundles:
        print(f"No prompt bundles under {root}/agents/*/ — run a project first.")
        return 1

    ratio, how = calibrate(root)
    pricing = PricingTable.from_env()
    print(f"\n== MEASURED — {root.name} ==")
    print(f"   {len(bundles)} bundled calls · {ratio:.2f} chars/token, {how}\n")

    by_phase: dict[str, list[Bundle]] = defaultdict(list)
    for b in bundles:
        by_phase[b.phase].append(b)

    grand_stable_behind = 0
    grand_prompt = 0

    for phase in sorted(by_phase):
        calls = by_phase[phase]
        wires = [c.wire for c in calls]
        total_chars = sum(len(w) for w in wires)
        grand_prompt += total_chars
        clipped = sum(1 for c in calls if c.truncated)

        print(f"-- {phase}  ({len(calls)} call{'s' if len(calls) != 1 else ''}) " + "-" * 30)
        if clipped:
            print(f"   note: {clipped} artifact(s) clipped by BUNDLE_CHARS; figures are a lower bound")
        if len(calls) == 1:
            print(f"   one call — nothing to share a prefix with. {tokens(len(wires[0]), ratio):,} tok\n")
            continue

        audit = audit_wires(wires)
        pre, broke_in = audit.prefix, audit.broke_in
        stable_behind, rows = audit.stable_behind, audit.rows

        grand_stable_behind += stable_behind
        share = pre * len(calls) / max(1, total_chars)

        print(f"   prompt sent      : {total_chars:>10,} chars  ~{tokens(total_chars, ratio):>8,} tok")
        print(f"   cacheable prefix : {pre:>10,} chars  ~{tokens(pre, ratio):>8,} tok  ({share:.0%} of the phase)")
        print(f"   first divergence : {broke_in}")
        print(
            f"   stable behind it : {stable_behind:>10,} chars  ~{tokens(stable_behind, ratio):>8,} tok"
            "   <- recoverable\n"
        )

        rows.sort(key=lambda r: -r[2])
        print(f"   {'block':<44}{'distinct':>9}{'chars':>9}   recoverable")
        for header, n, chars, recoverable in rows[:14]:
            label = header if len(header) <= 43 else header[:40] + "..."
            kind = f"{n}/{len(calls)}"
            print(f"   {label:<44}{kind:>9}{chars:>9,}   {'yes' if recoverable else ''}")
        print()

    grok, ds = pricing.grok, pricing.deepseek
    tok_recoverable = tokens(grand_stable_behind, ratio)
    print("== TOTAL ==\n")
    print(f"   prompt chars across all phases : {grand_prompt:,}")
    print(f"   stable bytes behind a break    : {grand_stable_behind:,}  (~{tok_recoverable:,} tok)")
    print(
        f"   at grok rates                  : ${usd(tok_recoverable, grok.short_input_per_1m):.2f} full"
        f"  ->  ${usd(tok_recoverable, grok.short_cached_input_per_1m):.2f} cached"
        f"  = ${usd(tok_recoverable, grok.short_input_per_1m) - usd(tok_recoverable, grok.short_cached_input_per_1m):.2f} recoverable"
    )
    print(
        f"   at deepseek rates              : ${usd(tok_recoverable, ds.cache_miss_input_per_1m):.2f} miss"
        f"  ->  ${usd(tok_recoverable, ds.cache_hit_input_per_1m):.2f} hit"
    )
    print(
        "\n   'Recoverable' means the block never changed across the phase's calls\n"
        "   and sat behind the first byte that did. Moving it in front of the\n"
        "   variance is all that stands between the two prices. Counted over\n"
        "   calls 2..N: the first call of a phase writes the cache rather than\n"
        "   reading it, and no ordering can make it a hit.\n"
    )
    return 0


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
    report_static(freedom, scope)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
