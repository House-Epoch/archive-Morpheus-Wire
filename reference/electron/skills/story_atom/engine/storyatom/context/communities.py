"""Communities over a context pack's graph: the units an agent reads instead of a whole namespace.

Graphify clusters its graph (Leiden) and writes one article per community so an agent
can read "the part about X" instead of everything. Story Atom's graph is small (one
story: hundreds to a few thousand nodes), so a deterministic, dependency-free label
propagation is enough: weighted edges (declared 1.0, mentioned 0.5), hub nodes held
out so they do not glue every community into one (Graphify's `--exclude-hubs`), tiny
groups folded into their strongest neighbour, labels made from members' own names.

Everything here is a pure function of the nodes and edges it is given, so the same
graph always yields the same communities and the same file names.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

__all__ = ["Community", "detect", "render_article"]

DECLARED_WEIGHT = 1.0
MENTION_WEIGHT = 0.5
MAX_ROUNDS = 40
MIN_SIZE = 3
HUB_FLOOR = 25  # a node is a hub only above this degree, and above the 98th percentile


@dataclass
class Community:
    id: str
    members: list[str]
    label: str
    cohesion: float
    bridges: dict[str, int] = field(default_factory=dict)  # other community id -> edge count
    hubs: list[str] = field(default_factory=list)          # held-out hubs whose majority sits here


def detect(labels: dict[str, str], edges: list[tuple[str, str, str]]) -> tuple[list[Community], list[str]]:
    """(communities, hubs). `labels` maps cid -> display label; edges are (from, to, kind)."""
    weight: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for a, b, kind in edges:
        if a == b or a not in labels or b not in labels:
            continue
        w = MENTION_WEIGHT if kind == "mentions" else DECLARED_WEIGHT
        weight[a][b] += w
        weight[b][a] += w
    degree = {cid: len(weight[cid]) for cid in labels}
    hubs = _hubs(degree)
    nodes = sorted((c for c in labels if c not in hubs), key=lambda c: (-degree[c], c))
    label = {c: c for c in nodes}
    for _ in range(MAX_ROUNDS):
        changed = 0
        for cid in nodes:
            votes: Counter[str] = Counter()
            for other, w in weight[cid].items():
                if other in label:
                    votes[label[other]] += w
            if not votes:
                continue
            best = max(votes.items(), key=lambda kv: (kv[1], _neg(kv[0])))[0]
            if best != label[cid] and votes[best] > votes.get(label[cid], 0):
                label[cid] = best
                changed += 1
        if not changed:
            break
    groups: dict[str, list[str]] = defaultdict(list)
    for cid, lab in label.items():
        groups[lab].append(cid)
    groups = _fold_small(groups, weight, label)
    ordered = sorted(groups.values(), key=lambda m: (-len(m), sorted(m)[0]))
    comms: list[Community] = []
    owner: dict[str, str] = {}
    for i, members in enumerate(ordered, 1):
        cid = f"c{i:02d}"
        members = sorted(members, key=lambda c: (-degree[c], c))
        for m in members:
            owner[m] = cid
        comms.append(Community(cid, members, _name(members, labels), _cohesion(members, weight)))
    by_id = {c.id: c for c in comms}
    for a in owner:
        for b in weight[a]:
            if b in owner and owner[a] != owner[b] and a < b:
                by_id[owner[a]].bridges[owner[b]] = by_id[owner[a]].bridges.get(owner[b], 0) + 1
                by_id[owner[b]].bridges[owner[a]] = by_id[owner[b]].bridges.get(owner[a], 0) + 1
    for hub in sorted(hubs):
        votes = Counter(owner[n] for n in weight[hub] if n in owner)
        if votes:
            by_id[max(votes.items(), key=lambda kv: (kv[1], _neg(kv[0])))[0]].hubs.append(hub)
    return comms, sorted(hubs, key=lambda c: (-degree[c], c))


def _neg(text: str) -> tuple:
    """Tie-break toward the lexically smallest label, inside `max`."""
    return tuple(-ord(ch) for ch in text)


def _hubs(degree: dict[str, int]) -> set[str]:
    if not degree:
        return set()
    ranked = sorted(degree.values())
    # The 98th percentile of everyone below the top 2%, so a lone hub cannot set its own bar.
    cut = max(HUB_FLOOR, ranked[max(0, min(len(ranked) - 1, int(len(ranked) * 0.98) - 1))])
    return {c for c, d in degree.items() if d > cut}


def _fold_small(groups: dict[str, list[str]], weight, label: dict[str, str]) -> dict[str, list[str]]:
    """Fold groups smaller than MIN_SIZE into the group they link to most; isolated ones pool together."""
    big = {k: v for k, v in groups.items() if len(v) >= MIN_SIZE}
    loose: list[str] = []
    for key, members in sorted(groups.items()):
        if len(members) >= MIN_SIZE:
            continue
        votes: Counter[str] = Counter()
        for m in members:
            for other, w in weight[m].items():
                if label.get(other) in big:
                    votes[label[other]] += w
        if votes:
            target = max(votes.items(), key=lambda kv: (kv[1], _neg(kv[0])))[0]
            big[target].extend(members)
        else:
            loose.extend(members)
    if loose:
        big["~loose"] = loose
    return big


def _cohesion(members: list[str], weight) -> float:
    n = len(members)
    if n < 2:
        return 1.0
    inside = set(members)
    links = sum(1 for a in members for b in weight[a] if b in inside) / 2
    return round(links / (n * (n - 1) / 2), 3)


def _name(members: list[str], labels: dict[str, str]) -> str:
    """LLM-free: the three best-connected members' own names, people and places first."""
    order = ("cast_", "loc_", "subloc_", "prop_", "fac_", "nar_", "chr_")
    def rank(cid: str) -> int:
        return next((i for i, p in enumerate(order) if cid.startswith(p)), len(order))
    picked = sorted(members[:12], key=lambda c: (rank(c), members.index(c)))[:3]
    return " · ".join((labels.get(c) or c)[:40] for c in picked)


def render_article(comm: Community, labels: dict[str, str], prefix_of: dict[str, str],
                   others: dict[str, Community], edges_by_node: dict[str, list[tuple[str, str, str]]]) -> str:
    """One community as a short article: what is in it, what holds it together, where it connects."""
    by_prefix: dict[str, list[str]] = defaultdict(list)
    for m in comm.members:
        by_prefix[prefix_of.get(m, "?")].append(m)
    lines = [
        f"# Community {comm.id} — {comm.label}",
        "",
        f"{len(comm.members)} nodes · cohesion {comm.cohesion}"
        + (f" · hubs that sit here: {', '.join(comm.hubs)}" if comm.hubs else ""),
        "",
        "## Members by namespace",
    ]
    for prefix in sorted(by_prefix, key=lambda p: (-len(by_prefix[p]), p)):
        ids = by_prefix[prefix]
        lines.append(f"- `{prefix}` ({len(ids)}): " + "; ".join(f"{c} «{(labels.get(c) or '')[:50]}»" for c in ids[:60])
                     + (f"; … {len(ids) - 60} more" if len(ids) > 60 else ""))
    if comm.bridges:
        lines += ["", "## Connects to"]
        for other, count in sorted(comm.bridges.items(), key=lambda kv: (-kv[1], kv[0]))[:10]:
            sample = _bridge_sample(comm, others[other], edges_by_node)
            lines.append(f"- {other} «{others[other].label}» — {count} links" + (f"; e.g. {sample}" if sample else ""))
    return "\n".join(lines) + "\n"


def _bridge_sample(a: Community, b: Community, edges_by_node) -> str:
    inside_b = set(b.members)
    for m in a.members:
        for frm, to, kind in edges_by_node.get(m, ()):
            other = to if frm == m else frm
            if other in inside_b:
                return f"{frm} -[{kind}]-> {to}"
    return ""
