"""How a payload's context reaches the model: inline, or through files the model reads.

Inline is the original contract — every segment in the prompt, most-stable-first,
so an HTTP provider can cache the prefix. It does not survive a long manuscript on
a local CLI: by wave 3.5 the registries alone pass half a million characters, each
CLI call starts cold (no prefix cache), and Codex refuses any input over 1,048,576
characters. File delivery keeps the same segments and the same order, but writes the
source, the expanded story and the registries into the pooled context store, names
them in a pack (`storyatom.context.pack`), and sends a map in their place: the files,
the ids the agent reads (budgeted), and the query commands. The model pulls the rest.

    STORYATOM_CONTEXT_DELIVERY = auto | files | inline   (default auto)

`auto` delivers through files whenever Story Atom is talking to a local CLI
(`STORYATOM_LOCAL_CLI_PROVIDER` is set) and inline otherwise.

Per-agent profiles: an agent's roster entry names what it reads (`load_bearing`) and
writes (`namespaces`). Those namespaces get their ids listed inline, so the agent can
reuse identities without a lookup; every other namespace is one line — count and file.
"""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterable, Mapping

from storyatom.context.assembly import (
    SEG_CUT,
    SEG_DIALOGUE,
    SEG_EXPAND,
    SEG_LENSES,
    SEG_SLICE,
    SEG_SOURCE,
    SEG_WAVE1,
    SEG_WAVE2,
    Segment,
)
from storyatom.context.pack import Pack, display_path, parse_registry, source_outline, write_pack
from storyatom.context.store import ContextStore, digest_of

__all__ = ["AGENT_MARKER", "CONTEXT_DIR_MARKER", "MODE_ENV", "FileDelivery", "for_sandbox", "resolve_mode"]

MODE_ENV = "STORYATOM_CONTEXT_DELIVERY"
# How the source grid reaches an agent whose job reads the whole source:
#   inline — once, in the prompt (default: measured cheaper — paged reads re-read it 1.5–2.4×)
#   files  — on disk like everything else, read with `rows`
# Agents that do not read the source always get its map only. The graph always goes to disk.
SOURCE_MODE_ENV = "STORYATOM_SOURCE_DELIVERY"
CONTEXT_DIR_MARKER = "STORYATOM-CONTEXT-DIR:"
AGENT_MARKER = "STORYATOM-AGENT:"
TELEMETRY_FILE = "telemetry.jsonl"  # one line per delivery, in <sandbox>/context/
REGISTRY_SEGMENTS = (SEG_WAVE1, SEG_WAVE2, SEG_DIALOGUE, SEG_LENSES, SEG_CUT)
# Ids an agent must not re-mint and most often reuses: listed first within the budget.
IDENTITY_PREFIXES = ("cast_", "age_", "xtr_", "crd_", "spc_", "loc_", "subloc_", "prop_", "mode_", "cul_", "fac_", "lane_")
# Registries stay inline, in full and in their original order, while they are small:
# role prompts describe their segments as "the registries in full", and an agent whose
# inputs do not match that contract (the cast agent, measured) emits nothing rather
# than fetch. A namespace goes to disk only when it is large, or when the call's inline
# registry budget is spent — the bulk that outgrew CLI input limits (chr_, spk_, dlgx_…).
NAMESPACE_INLINE_MAX_CHARS = 20_000
REGISTRY_INLINE_BUDGET_CHARS = 60_000
# Id index for a namespace on disk: per namespace, and for the whole call. Past it, the
# rest is a `registry --brief` page away.
INDEX_CHARS_PER_NAMESPACE = 9_000
INDEX_CHARS_TOTAL = 30_000
# A per-call slice longer than this goes to the store too, with its opening inline.
SLICE_INLINE_CHARS = 40_000
SLICE_HEAD_CHARS = 6_000


def resolve_mode(env: Mapping[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    mode = str(env.get(MODE_ENV, "auto") or "auto").strip().lower()
    if mode == "auto":
        return "files" if str(env.get("STORYATOM_LOCAL_CLI_PROVIDER", "") or "").strip() else "inline"
    return mode if mode in {"files", "inline"} else "inline"


def for_sandbox(sandbox: Path | None, env: Mapping[str, str] | None = None) -> "FileDelivery | None":
    """The delivery a run should use, or None for the inline contract."""
    if sandbox is None or resolve_mode(env) != "files":
        return None
    return FileDelivery(Path(sandbox) / "context")


class FileDelivery:
    """Turns assembled segments into pooled objects, a pack, and the map that replaces them."""

    def __init__(self, base: Path, *, python: str | None = None, source_mode: str | None = None) -> None:
        self.base = Path(base)
        self.store = ContextStore(self.base)
        self.python = python or sys.executable or "python"
        mode = (source_mode or os.environ.get(SOURCE_MODE_ENV, "inline") or "inline").strip().lower()
        self.source_mode = mode if mode in {"inline", "files"} else "inline"
        # The record of the most recent apply(); the runner emits it as an event.
        self.last: dict[str, Any] = {}

    def apply(self, segments: list[Segment], *, agent: str | None = None, wave: str | None = None,
              target: str | None = None, reads: Iterable[str] = (), writes: Iterable[str] = ()) -> list[Segment]:
        """Write the pack and return the segments that replace the inline context.

        `reads`/`writes` are the agent's roster profile; with neither, every namespace
        is treated as read (the conservative choice). The other keywords only label
        the telemetry record appended to `<context>/telemetry.jsonl`.
        """
        started = time.perf_counter()
        by_index = {seg.index: seg for seg in segments}
        source = by_index.get(SEG_SOURCE)
        if source is None:
            return segments
        expanded = by_index.get(SEG_EXPAND)
        registries = [seg for seg in segments if seg.index in REGISTRY_SEGMENTS]
        pack = write_pack(
            self.base,
            source_text=source.text,
            expanded_text=expanded.text if expanded else "",
            registry_texts=[seg.text for seg in registries],
        )
        profile = _profile(reads, writes)
        budget = _Budget(INDEX_CHARS_TOTAL)
        inline = _inline_choice([seg.text for seg in registries], profile)
        source_inline = self.source_mode == "inline" and (profile is None or "source" in profile)
        slice_seg = by_index.get(SEG_SLICE)
        nothing_on_disk = (
            source_inline
            and all(ns.prefix in inline for seg in registries for ns in parse_registry(seg.text))
            and not (slice_seg is not None and len(slice_seg.text) > SLICE_INLINE_CHARS)
        )
        if nothing_on_disk:
            # Everything this call reads fits its message: send the inline contract unchanged.
            # The pack is still written, so later calls and the director can query the graph.
            self.last = self._record(segments, segments, pack, False, started, budget, profile,
                                     {"agent": agent, "wave": wave, "target": target}, inline_only=True)
            return segments
        out: list[Segment] = []
        spilled_slice = False
        for seg in segments:
            if seg.index == SEG_SOURCE:
                out.append(replace(seg, text=self._source(seg.text, pack, agent, wave, profile)))
            elif seg.index == SEG_EXPAND:
                out.append(replace(seg, text=self._expanded(pack)))
            elif seg.index in REGISTRY_SEGMENTS:
                out.append(replace(seg, text=self._registry(seg.text, pack, profile, budget, inline)))
            elif seg.index == SEG_SLICE and len(seg.text) > SLICE_INLINE_CHARS:
                out.append(replace(seg, text=self._slice(seg.text)))
                spilled_slice = True
            else:
                out.append(seg)
        self.last = self._record(segments, out, pack, spilled_slice, started, budget, profile,
                                 {"agent": agent, "wave": wave, "target": target},
                                 spilled=sorted(ns.prefix for seg in registries for ns in parse_registry(seg.text)
                                                if ns.prefix not in inline))
        return out

    # ---- the map that replaces each segment ------------------------------

    def _q(self, pack: Pack) -> str:
        return f'"{display_path(Path(self.python))}" "{display_path(pack.query)}" --pack "{display_path(pack.root)}"'

    def _source(self, text: str, pack: Pack, agent: str | None, wave: str | None, profile: set[str] | None) -> str:
        preamble, grid, rows = source_outline(text)
        index = display_path(pack.root / "INDEX.md")
        q = self._q(pack)
        reads_source = profile is None or "source" in profile
        inline_source = reads_source and self.source_mode == "inline"
        head = [
            "# CONTEXT ON DISK — read it before you answer",
            f"{CONTEXT_DIR_MARKER} {display_path(self.base)}",
        ]
        if agent:
            head.append(f"{AGENT_MARKER} {agent}@{wave}")
        head += [
            ("The source is below, in full. Every graph registry this call may read is a file, not part "
             "of this message." if inline_source else
             "This call's source and every graph registry it may read are files, not part of this message.")
            + " They are complete: nothing was summarised, ranked or left out, and an id that is not in "
            "them was never declared.",
            f"- Map of the pack (files, hub nodes, communities, source outline): `{index}`",
            f"- Source grid, {rows} rows (`r0412| text`): `{display_path(pack.source_path)}`",
            "Ask the graph for what you need — answers are scoped and budgeted:",
            f"    {q} subgraph \"<question>\" [--dfs] [--depth 2] [--budget 2000]",
            f"    {q} node <cid> [<cid> …]",
            f"    {q} neighbors <cid> [--hops 2]",
            f"    {q} community <id>",
            f"    {q} rows r0001-r0400",
            f"    {q} registry <prefix> [--brief] [--from N]",
            "Rules: "
            + ("your job covers the source: it is below — do not read it again from disk. " if inline_source else
               "your job covers the source: read every row of it (`rows`, 400 per call) before you answer. "
               if reads_source else
               "your job reads the graph, not the prose: open source rows only to check evidence. ")
            + "Mint the ids your own mandate gives you as it says; for ids from other namespaces, open "
            "the nodes you cite, reuse or extend. Read only; never write or change these files.",
        ]
        if inline_source:
            return "\n\n".join(part for part in ("\n".join(head), preamble, grid) if part)
        outline = _outline(pack)
        return "\n\n".join(part for part in ("\n".join(head), preamble, outline) if part)

    def _expanded(self, pack: Pack) -> str:
        return (
            "# EXPANDED STORY — authored prose from wave 0.5 (on disk)\n"
            f"Read `{display_path(pack.expanded_path)}`. The source grid remains the addressable "
            "evidence; this is the expanded story later agents should realize."
        )

    def _registry(self, text: str, pack: Pack, profile: set[str] | None, budget: "_Budget",
                  inline: set[str]) -> str:
        spaces = parse_registry(text)
        if all(ns.prefix in inline for ns in spaces):
            return text  # small enough to stay exactly as the inline contract printed it
        title, _, rest = text.partition("\n")
        note = rest.split("\n\n", 1)[0].strip()  # the segment's own completeness note
        q = self._q(pack)
        lines = [title, note,
                 "Namespaces marked ON DISK are too large for this message: each is complete in the file "
                 "named beside it, and every declared id is listed (or one `registry --brief` page away) so "
                 "you never mint one that exists. Open the nodes your job uses before you answer."]
        # Identity namespaces claim the id-index budget first.
        order = sorted((ns for ns in spaces if ns.prefix not in inline),
                       key=lambda ns: (ns.prefix not in IDENTITY_PREFIXES, spaces.index(ns)))
        on_disk: dict[str, list[str]] = {}
        for ns in order:
            path = display_path(pack.namespaces[ns.prefix].path) if ns.prefix in pack.namespaces else ""
            head = f"{ns.heading} — ON DISK ({len(ns.text):,} chars): `{path}`"
            if profile is not None and ns.prefix not in profile:
                on_disk[ns.prefix] = [head, "  (not in your read profile — open it only if your job needs it)"]
            else:
                on_disk[ns.prefix] = [head, *_id_index(ns.nodes, ns.prefix, q, budget)]
        for ns in spaces:
            lines.append("")
            lines.extend(on_disk[ns.prefix] if ns.prefix in on_disk else [ns.text])
        return "\n".join(lines)

    def _slice(self, text: str) -> str:
        path = self.store.put("slices", text + "\n", ".md")
        head = text[:SLICE_HEAD_CHARS].rsplit("\n", 1)[0]
        return (
            f"{head}\n\n"
            f"… YOUR SLICE continues on disk ({len(text):,} characters in all). Read the whole of "
            f"`{display_path(path)}` before you answer; it is part of this call's instructions."
        )

    def _record(self, before: list[Segment], after: list[Segment], pack: Pack, spilled_slice: bool,
                started: float, budget: "_Budget", profile: set[str] | None, meta: dict[str, Any],
                *, inline_only: bool = False, spilled: list[str] | None = None) -> dict[str, Any]:
        """Telemetry for one delivery: what the inline payload would have sent, what was sent."""
        sizes = {f"{a.index:g} {a.name}": [len(b.text), len(a.text)] for b, a in zip(before, after)}
        record = {
            "ts": round(time.time(), 3),
            "event": "context.delivered",
            **{k: v for k, v in meta.items() if v is not None},
            "mode": "inline" if inline_only else "files",
            "spilled": spilled or [],
            "pack": pack.root.name,
            "pack_reused": pack.reused,
            "namespaces": len(pack.namespaces),
            "nodes": sum(len(ns.nodes) for ns in pack.namespaces.values()),
            "communities": pack.communities,
            "profile": sorted(profile) if profile is not None else None,
            "index_chars": budget.used,
            "index_truncated": budget.truncated,
            "source_rows": pack.rows,
            "inline_chars": sum(len(s.text) for s in before),
            "delivered_chars": sum(len(s.text) for s in after),
            "slice_spilled": spilled_slice,
            "segments": sizes,
            "write_ms": round((time.perf_counter() - started) * 1000, 1),
        }
        self.store.append(TELEMETRY_FILE, record)
        return record


class _Budget:
    def __init__(self, total: int) -> None:
        self.total = total
        self.used = 0
        self.truncated = 0  # namespaces whose index was cut

    def room(self) -> int:
        return max(0, self.total - self.used)


def _profile(reads: Iterable[str], writes: Iterable[str]) -> set[str] | None:
    names = {str(p) for p in (*reads, *writes) if p}
    return names or None


def _inline_choice(texts: list[str], profile: set[str] | None) -> set[str]:
    """The namespaces this call keeps inline: small ones, the agent's own reads first, within budget."""
    spaces = [ns for text in texts for ns in parse_registry(text)]
    small = [ns for ns in spaces if len(ns.text) <= NAMESPACE_INLINE_MAX_CHARS]
    ranked = sorted(small, key=lambda ns: (profile is not None and ns.prefix not in profile, len(ns.text), ns.prefix))
    kept: set[str] = set()
    used = 0
    for ns in ranked:
        if used + len(ns.text) > REGISTRY_INLINE_BUDGET_CHARS:
            continue
        kept.add(ns.prefix)
        used += len(ns.text)
    return kept


def _id_index(nodes: list, prefix: str, q: str, budget: _Budget) -> list[str]:
    out: list[str] = []
    cap = min(INDEX_CHARS_PER_NAMESPACE, budget.room())
    used = 0
    for i, node in enumerate(nodes):
        label = node.label if node.label and node.label != node.cid else ""
        entry = f"  {node.cid}" + (f"  «{label[:60]}»" if label else "")
        if used + len(entry) + 1 > cap:
            out.append(f"  … {len(nodes) - i} more ids: {q} registry {prefix} --brief --from {i}")
            budget.truncated += 1
            break
        out.append(entry)
        used += len(entry) + 1
    budget.used += used
    return out


def _outline(pack: Pack) -> str:
    index = (pack.root / "INDEX.md").read_text(encoding="utf-8")
    start = index.find("## Source map")
    if start < 0:
        return ""
    end = index.find("\n## ", start + 3)
    body = index[start:end if end > 0 else None].strip()
    return body.replace("## Source map", "# SOURCE MAP — files and headings in the source", 1)


def describe_latest(context: Path, python: str | None = None) -> str:
    """For readers outside a Story Atom call (the director chat): where the newest pack is and how to ask it."""
    try:
        pointer = json.loads((Path(context) / "latest.json").read_text(encoding="utf-8"))
        root = Path(context) / pointer["pack"]
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        return ""
    py = display_path(Path(python or sys.executable or "python"))
    q = f'"{py}" "{display_path(Path(context) / manifest["query"])}" --pack "{display_path(root)}"'
    return (
        f"Story graph (Story Atom context pack): read `{display_path(root / 'INDEX.md')}` for the map. "
        f"Ask it instead of guessing: {q} subgraph \"<question>\" | node <cid> | community <id> | rows r0001-r0400"
    )


__all__ += ["describe_latest", "digest_of"]
