"""Generate the vault's `Graph.md` — every namespace, every edge, and the tree.

Read out of `canon.NAMESPACES` (35 prefixes), `graph.derive.POINTERS` (61 declared
pointers) and `waves.spec.AGENTS` (30 lenses), so the note cannot drift from the
code. Re-run it whenever a namespace, a pointer or an agent's wave changes.

The vault is the plan of execution; a hand-typed diagram of a 35-node graph is a
diagram that is wrong within a week.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from storyatom import canon
from storyatom.graph import derive
from storyatom.waves import spec as S

VAULT = Path(
    r"C:\Users\thriv\Documents\Project Box\0.creation engine"
    r"\Creation Engine\06_planning\Story Atom v1.5"
)
OUT = VAULT / "Graph.md"

#: Which wave-4 container each medium builds under, and what hangs beneath it.
#: Read off ScopePolicy rather than asserted here where possible.
from storyatom.policy import SCOPES  # noqa: E402


def head() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def authored_by(prefix: str) -> tuple[str, str, bool]:
    """(agent, wave, scope_sensitive) for whoever mints this namespace."""
    ns = canon.NAMESPACES[prefix]
    agent = ns.agent or ""
    spec = S.AGENTS.get(agent)
    return agent, (ns.wave or ""), bool(spec and spec.scope_sensitive)


def wave_key(w: str) -> float:
    try:
        return float(w)
    except (TypeError, ValueError):
        return 99.0


def section_tree() -> str:
    """The container chain per medium, from ScopePolicy."""
    rows = []
    for name in ("full-feature", "feature-length", "short-film", "comic", "trailer"):
        sc = SCOPES[name]
        w4 = sc.wave4_agent
        w5 = sc.wave5_agent or "—"
        rows.append((name, sc.medium, w4, w5, sc.frame_unit))

    out = [
        "## 1 · The tree, per medium",
        "",
        "Every medium builds **one** container chain. The wave-4 container is also the unit",
        "waves 5, 6 and 7 all fan out over — one call per container, not one per event — so a",
        "scene is composed, drawn and lensed by calls that each saw the whole of it.",
        "",
        "| medium | register | wave 4 | wave 5 | frame unit |",
        "|---|---|---|---|---|",
    ]
    for name, medium, w4, w5, unit in rows:
        out.append(f"| `{name}` | {medium} | `{w4}` | `{w5}` | {unit} |")
    out += [
        "",
        "```mermaid",
        "graph TD",
        "  SRC[source · r0001..rNNNN] --> CHR[chr_ · the motion]",
        "  CHR --> SCENE[scene_ · film]",
        "  CHR --> PAGE[page_ · comic]",
        "  CHR --> CUT[cut_ · trailer]",
        "  SCENE --> BEAT[beat_ · the grain, per scene]",
        "  BEAT --> EVT[evt_]",
        "  EVT --> FRAME[frame_ · one picture per beat]",
        "  PAGE --> PANEL[panel_ · the drawn picture]",
        "  CUT --> SHOT[shots]",
        "  FRAME --> W7{{wave 7 · position · light · sound}}",
        "  PANEL --> W7",
        "  SHOT --> W7",
        "```",
        "",
        "**The comic has no `frame_`.** A `panel_` is the picture, and wave 7 lands on it. The",
        "live run built both — 47 panels and 50 frames — and every wave-7 field went to the",
        "frames, so the panels, which *are* the comic, carried none of it. See",
        "[[Plan of Execution]] §1.",
        "",
    ]
    return "\n".join(out)


def section_namespaces() -> str:
    out = [
        "## 2 · Every namespace",
        "",
        f"{len(canon.NAMESPACES)} prefixes. **One lens owns one namespace** — that is what makes",
        "a fully parallel wave safe, and it is what replaced v1's 2,845 lines of id",
        "normalisation. When one lens is the only minter, nothing has to decide afterwards",
        "which of two agents was right about an id.",
        "",
        "`form` is how the id is built: **named** (`loc_high_forest`), **ordinal**",
        "(`chr_0001`), **owned** (`frame_scene_0002_0001` — the owner's id, then a sequence",
        "inside it). Owned sequences exist because parallel fan-out calls each minting from a",
        "local counter destroyed 142 of 212 frames in a live run.",
        "",
        "`scoped` means the authoring lens is scope-sensitive, so a comic and a feature each",
        "hold their own node at that cid. Node identity is `(project, cid, scope)`.",
        "",
        "| prefix | form | owned by | minted by | wave | scoped |",
        "|---|---|---|---|---|---|",
    ]
    for pfx in sorted(canon.NAMESPACES, key=lambda p: (wave_key(canon.NAMESPACES[p].wave), p)):
        ns = canon.NAMESPACES[pfx]
        agent, wave, scoped = authored_by(pfx)
        owner = f"`{ns.owner_prefix}`" if ns.owner_prefix else "—"
        out.append(
            f"| `{pfx}` | {ns.form} | {owner} | "
            f"{agent or '—'} | {wave or '—'} | {'yes' if scoped else 'shared'} |"
        )
    out.append("")
    return "\n".join(out)


def section_edges() -> str:
    by_src: dict[str, list] = {}
    for p in derive.POINTERS:
        by_src.setdefault(p.prefix, []).append(p)

    out = [
        "## 3 · Every edge",
        "",
        f"{len(derive.POINTERS)} declared pointers. An agent writes a field naming another",
        "node; `graph.derive` materialises that as an edge, marked derived, writing only what",
        "is absent — **an agent's own edge always wins, and a second run writes nothing.**",
        "",
        "`reverse` marks the pointers whose sentence runs the other way: `cast_present` on a",
        "scene means *`cast_lyra` appears_in `scene_0005`*, not the reverse. The declaring node",
        "is recorded either way, so a derived edge can always be traced to the field that",
        "claimed it.",
        "",
        "On the live store: **12,314 declared, 11,918 written, 376 already asserted by agents,",
        "20 genuinely dangling and left unwritten.** A pointer at nothing is reported, never",
        "closed.",
        "",
    ]
    for src in sorted(by_src, key=lambda p: (wave_key(canon.NAMESPACES.get(p, canon.NAMESPACES['aes_']).wave), p)):
        out.append(f"**`{src}`**")
        out.append("")
        out.append("| field | edge | points at | |")
        out.append("|---|---|---|---|")
        for p in by_src[src]:
            tgts = " · ".join(f"`{t}`" for t in p.targets)
            direction = "reversed" if p.reverse else ""
            out.append(f"| `{p.field}` | {p.type} | {tgts} | {direction} |")
        out.append("")
    return "\n".join(out)


def section_shared() -> str:
    shared, scoped = [], []
    for pfx in canon.NAMESPACES:
        _, wave, is_scoped = authored_by(pfx)
        (scoped if is_scoped else shared).append((wave_key(wave), pfx))
    shared.sort()
    scoped.sort()
    return "\n".join([
        "## 4 · What is shared and what branches",
        "",
        "Waves 1 and 2 serve every medium: one register, one cast, one set of places. The",
        "piece branches at the first scope-sensitive lens, and `SCOPE_BRANCHING_WAVES` is",
        "derived per wave from the table — *not* \"the first branching wave and everything",
        "after\", which surprised people.",
        "",
        f"**Shared ({len(shared)})** — one node serves all four cuts:",
        "",
        "> " + " · ".join(f"`{p}`" for _, p in shared),
        "",
        f"**Scoped ({len(scoped)})** — each medium holds its own:",
        "",
        "> " + " · ".join(f"`{p}`" for _, p in scoped),
        "",
        "A scoped cid is not unique on its own. `scene_0001` legitimately names three different",
        "nodes in a three-medium project, and reading one by cid alone raises",
        "`AmbiguousScopeError` rather than guessing. See [[Canon and Naming v1.5]].",
        "",
    ])


def section_walking() -> str:
    return "\n".join([
        "## 5 · Walking it",
        "",
        "`storyatom/graph/` is the only thing that knows the shape. It **orders, indexes, links",
        "and reports — it never judges.** No function in it rewrites a field, invents a title or",
        "drops a node.",
        "",
        "| module | what it answers |",
        "|---|---|",
        "| `spine(store, scope=…)` | the piece as a tree, containers → beats → events → frames, in delivery order |",
        "| `derive.materialise` | turns declared pointers into edges; idempotent |",
        "| `report.review` | untitled · title_is_a_line · duplicate_title · sequence_gap · unattached |",
        "| `navigate.around/grouped/walk` | from any node to what it touches, both directions |",
        "| `resolve.NodeIndex` | one scope-aware read; `declares` (this medium) vs `known` (any) |",
        "",
        "Order is read off the **id**, not off `delivery_order` — an owner-scoped id is",
        "zero-padded, so text order *is* delivery order. `delivery_order` is the fallback for",
        "the cases an id cannot answer.",
        "",
        "**A container with no title is reported and never renamed.** A code-invented scene",
        "title would be the mechanical layer judging content, and it would hide the prompt fault",
        "that caused it — on the live store, 18 of 19 feature scene titles are word-for-word a",
        "line the scene delivers, and 10 comic pages have no title at all.",
        "",
    ])


def main() -> None:
    parts = [
        "# Graph",
        "",
        "The whole node graph: what exists, what points at what, and the shape it makes.",
        "",
        f"*Generated from the code by `scripts/vault/build_graph_note.py` at commit `{head()}`.*",
        "*Do not hand-edit — re-run the generator.*",
        "",
        "Related: [[Plan of Execution]] · [[Canon and Naming v1.5]] ·",
        "[[Architecture v1.5]] · [[Agent Roster v1.5]] · [[prompts/Prompts Index|Prompts Index]]",
        "",
        "---",
        "",
        section_tree(),
        "---",
        "",
        section_namespaces(),
        "---",
        "",
        section_shared(),
        "---",
        "",
        section_edges(),
        "---",
        "",
        section_walking(),
    ]
    OUT.write_text("\n".join(parts), encoding="utf-8")
    print("wrote %s (%d chars)" % (OUT, OUT.stat().st_size))
    print("  namespaces: %d" % len(canon.NAMESPACES))
    print("  pointers  : %d" % len(derive.POINTERS))
    print("  agents    : %d" % len(S.AGENTS))


if __name__ == "__main__":
    main()
