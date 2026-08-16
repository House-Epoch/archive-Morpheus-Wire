"""Wave 8 — the views. Mechanical, no LLM, and it corrects nothing on the way.

Four writers over one store. `write_graph` is the whole store as one document,
`write_map` is the Obsidian-shaped projection, `write_wiki` is the PDF and
`write_report` is the page a person reads first. None of them decides anything:
every id is rehydrated to the text the store holds, every id that resolves to
nothing stays visible, and every disagreement the store can see is printed rather
than repaired.

The PDF is deliberately no longer the deliverable. v1 assembled a graph at the
end and rendered a book out of it; v1.5 has been writing a legible document map
the whole way through, and the PDF is one rendering of it. That is why the wiki
lives behind the same four-line interface as the JSON and the markdown, and why
losing it would cost a view rather than the output.

`out` is the **project sandbox directory** for all four — `sandboxes/<project>/` —
and each writer appends its own path from contract §11. The relative paths are
spelled out here rather than imported from `sandbox/paths.py` because §11 is the
spec they answer to; a package that renders into the layout the contract names
does not want a second opinion about where the layout is.
"""

from __future__ import annotations

import json
from dataclasses import fields as dataclass_fields
from dataclasses import is_dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from storyatom.package.rehydrate import rehydrate_graph
from storyatom.store.db import Store
from storyatom.store.projection import project_all
from storyatom.store.query import dangling, gated_namespace_rows, gated_namespaces, unclaimed_rows
from storyatom.usage.calculator import build_usage_report, format_usage_summary

if TYPE_CHECKING:  # pragma: no cover - assistant/ lands in the same rebuild
    from storyatom.assistant.gate_report import GateReport
    from storyatom.policy import RunPolicy

__all__ = [
    "GRAPH_JSON",
    "GRID_JSON",
    "MAP_DIR",
    "REPORT_MD",
    "STATUS_JSON",
    "USAGE_JSON",
    "WIKI_MODEL_JSON",
    "WIKI_PDF",
    "WikiPdfUnavailable",
    "write_graph",
    "write_map",
    "write_report",
    "write_wiki",
]


class WikiPdfUnavailable(RuntimeError):
    """ReportLab (or a wiki PDF dependency) is not installed.

    Wave 8 still produces graph, map and report. The PDF is a view, not the
    deliverable — missing it must not fail a finished agent run.
    """

# Contract §11, transcribed. Relative to the project sandbox.
GRAPH_JSON = "graph/project_graph.json"
MAP_DIR = "map"
WIKI_PDF = "wiki/project_wiki.pdf"
# Not in §11 and written anyway: the model is the deterministic input the PDF is
# rendered from, so a page that reads wrong can be diffed without a PDF reader.
WIKI_MODEL_JSON = "wiki/wiki_model.json"
REPORT_MD = "REPORT.md"
USAGE_JSON = "usage.json"
GRID_JSON = "source/grid.json"
# The run's own record of itself — `sandbox/paths.STATUS`. Read for the wiki's
# cover, which has to name the tier and the scope the run was made under, and
# neither is in the store: a node records who wrote it, not what was permitted.
STATUS_JSON = "status.json"


def scoped_path(rel: str, scope: str | None) -> str:
    """`wiki/project_wiki.pdf` -> `wiki/project_wiki.comic.pdf`, or a scoped map dir.

    One project holds every medium, so four packages would otherwise write four
    times to the same four filenames and leave whichever ran last. The scope goes
    in the name rather than in a parent directory because these paths are the
    service contract in §11 and an unscoped run must keep hitting them exactly.
    """
    if scope is None:
        return rel
    head, dot, ext = rel.rpartition(".")
    if not dot:                      # a directory, like `map`
        return f"{rel}/{scope}"
    return f"{head}.{scope}.{ext}"


def write_graph(store: Store, out: Path, *, scope: str | None = None) -> Path:
    """`graph/project_graph.json` — the whole store as one document. Returns its path.

    Also writes package projections (views, never store writes):

    - `graph/surface_by_chr.json` — lane-aware wardrobe/condition resolve
    - `graph/media_by_frame.json` — each picture → media → image / sound / video
    """
    dest = _resolve(out, scoped_path(GRAPH_JSON, scope))
    dest.write_text(
        json.dumps(rehydrate_graph(store), ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    try:
        from storyatom.package.surface import attach_surface_summary

        surface_rel = "graph/surface_by_chr.json"
        if scope is not None:
            surface_rel = f"graph/surface_by_chr.{scope}.json"
        surface_dest = _resolve(out, surface_rel)
        surface_dest.write_text(
            json.dumps(
                attach_surface_summary(store),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
    except Exception:
        # Surface index is a view; never fail wave 8 if resolve faults.
        pass
    try:
        from storyatom.package.media import assemble, package_all_media

        # Assemble mints media_/image_/sound_/video_ nodes into the store.
        # Then write the same tree as JSON for tools that read files only.
        run = "package"
        status_path = _resolve(out, "status.json", make_parent=False)
        if status_path.is_file():
            try:
                status = json.loads(status_path.read_text(encoding="utf-8"))
                if isinstance(status, dict) and status.get("run"):
                    run = str(status["run"])
            except Exception:
                pass
        try:
            assembled = assemble(store, run=run)
        except Exception:
            assembled = package_all_media(store)
        # Wave 9: render the clips the Video agent authored. A container it has
        # not planned yields a finding and no prompt — this path never invents a
        # partition, because a runtime-authored plan stored as production truth
        # is authored under somebody else's name and nothing downstream can tell.
        try:
            from storyatom.package.video_prompt import attach_container_clip_prompts

            vp = attach_container_clip_prompts(store, run=run, author="package_agent")
            vp_rel = "graph/video_prompts.json"
            if scope is not None:
                vp_rel = f"graph/video_prompts.{scope}.json"
            _resolve(out, vp_rel).write_text(
                json.dumps(vp, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
                encoding="utf-8",
            )
            # Refresh media index so video_prompt fields appear on leaves
            try:
                assembled = package_all_media(store)
                # Merge video_prompt from store nodes into assembled tree
                for pic_id, pack in (assembled.get("by_picture") or {}).items():
                    media = pack.get("media") if isinstance(pack, dict) else None
                    if not isinstance(media, dict):
                        continue
                    video = media.get("video")
                    if not isinstance(video, dict):
                        continue
                    vnode = store.node(f"video_{pic_id}")
                    if vnode is not None and (vnode.fields or {}).get("video_prompt"):
                        fields = dict(video.get("fields") or {})
                        fields["video_prompt"] = (vnode.fields or {}).get("video_prompt")
                        video["fields"] = fields
            except Exception:
                pass
        except Exception:
            pass
        media_rel = "graph/media_by_frame.json"
        if scope is not None:
            media_rel = f"graph/media_by_frame.{scope}.json"
        media_dest = _resolve(out, media_rel)
        media_dest.write_text(
            json.dumps(assembled, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )
        # The generation packages, and the gaps in one artifact beside them. Two
        # files would let a reader take the packages for the whole answer: a run
        # whose frames compiled and whose voices did not renders silent video,
        # and the only place that is visible is next to what did compile.
        #
        # Deliberately outside the wave-9 try above. A container with no authored
        # clip plan is a reported gap, not a reason to withhold the frame and cast
        # packages that compiled perfectly well.
        from storyatom.package.contracts import compile_packages

        packages_rel = "graph/generation_packages.json"
        if scope is not None:
            packages_rel = f"graph/generation_packages.{scope}.json"
        _resolve(out, packages_rel).write_text(
            json.dumps(
                compile_packages(store, scope=scope),
                ensure_ascii=False, indent=2, sort_keys=False,
            ) + "\n",
            encoding="utf-8",
        )
    except Exception:
        # Media packaging must not fail wave 8 if one picture faults.
        pass
    return dest


def write_map(store: Store, out: Path, *, scope: str | None = None) -> int:
    """`map/<type>/<cid>.md` — the document-map projection. Returns the page count.

    Delegates to `store.projection`, which owns the page shape. Two renderings of
    one node from two places would drift, and the store's is the one the SDK and
    the gates already read.
    """
    return project_all(store, Path(out) / scoped_path(MAP_DIR, scope))


def write_wiki(
    store: Store, out: Path, *, scope: str | None = None, policy: "RunPolicy | None" = None
) -> Path:
    """`wiki/project_wiki.pdf` — one view of the map. Returns its path.

    The invoice, the coverage read and the run's own record of itself are handed
    in from the sandbox rather than queried out of the store, because none of the
    three is in the store: `usage.json` is what the run was billed,
    `source/grid.json` is how long the source is, and `status.json` is the tier
    and the scope it was made under. The model and the cover both say so out loud
    when one is missing — a page that silently priced nothing reads exactly like
    a free run, and a cover that silently omitted the freedom tier reads exactly
    like a run that had none.

    The renderer is handed a model and a fact sheet and never the store. That is
    the whole reason `wiki/wiki_model.json` is written beside the PDF: a page
    that reads wrong is a diff against that file, not an argument about what the
    database held at the time.

    **`scope` reaches the model as well as the filename.** It did not before, and
    the consequence was four files holding one document: the store was scoped and
    the model was not told, so a per-medium package wrote the whole project under
    a per-medium name. The document now walks one medium's spine and says on its
    cover which one, so the four files differ from page one.

    `policy` is optional and only the budget's landing reads it. Without one the
    landing prints the counts and the two realised rates and says plainly that no
    budget was submitted — which is the same sentence it prints for a run that
    genuinely had none, and it is the truthful one either way.

    **Missing ReportLab is a soft skip, not a hard crash.** Wave 8 still writes
    graph, map and report; the PDF is optional tooling. A run that spent API
    budget must not die after wave 7 because a PDF library is not installed.
    """
    # Imported here, not at module scope: `wiki.model` reads its resolver out of
    # this package, and a module-level import would close the cycle.
    try:
        from storyatom.wiki.model import build_wiki_model
        from storyatom.wiki.pdf_render import render_wiki_pdf
    except ModuleNotFoundError as exc:
        name = getattr(exc, "name", None) or "dependency"
        raise WikiPdfUnavailable(
            f"wiki PDF skipped — install missing dependency ({name}): "
            f"pip install reportlab  (listed in requirements.txt)"
        ) from exc

    stored = _read_json(_resolve(out, USAGE_JSON, make_parent=False))
    usage = stored if isinstance(stored, dict) else None
    meta = _wiki_meta(store, out, scope)
    model = build_wiki_model(
        store,
        scope=scope,
        usage=usage,
        total_rows=_grid_rows(out),
        policy=policy,
        meta=meta,
    )
    _resolve(out, scoped_path(WIKI_MODEL_JSON, scope)).write_text(
        json.dumps(model, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    return render_wiki_pdf(model, _resolve(out, scoped_path(WIKI_PDF, scope)), meta=meta)


def _wiki_meta(store: Store, out: Path, scope: str | None) -> dict[str, Any]:
    """The cover's fact sheet: what this run was, and under what permissions.

    Every value is read off the run's own record, and a key whose fact this
    sandbox does not hold is simply absent — the cover prints "not recorded" for
    it, which is a different statement from a blank.

    The node census used to be assembled here and it is not any more: the wiki
    counts it itself, by namespace **and by scope**, off the whole project. A
    census computed here could only ever be one number per namespace, and one
    number cannot say that a namespace is entirely one medium's — which is the
    fault the document exists to make visible.

    `scope` is the medium this package is for, and it wins over `status.json`'s
    own `scope`. The status file records what the *run* was configured for —
    `full-feature` on a run that produced three cuts — and the cover has to name
    the cut in front of the reader.

    The only date on the page is the one the run recorded when it started.
    `status.json` also carries `updated_at`, and reading that would put the clock
    into a document whose whole claim is that the same store renders to the same
    bytes.
    """
    status = _read_json(_resolve(out, STATUS_JSON, make_parent=False))
    status = status if isinstance(status, dict) else {}
    meta: dict[str, Any] = {
        "piece": status.get("name") or store.project,
        "project_id": store.project,
        "configured_scope": status.get("scope"),
    }
    if scope:
        meta["scope"] = scope
    for key, source_key in (
        ("scope", "scope"),
        ("freedom", "creative_freedom"),
        ("run", "run"),
        ("date", "created_at"),
        ("frame_budget", "frame_budget"),
    ):
        if key in meta:
            continue
        value = status.get(source_key)
        if isinstance(value, (str, int, float)) and str(value).strip():
            meta[key] = value if key == "frame_budget" else str(value)
    return meta


def write_report(
    store: Store, out: Path, *, gate: "GateReport | None", policy: "RunPolicy",
    scope: str | None = None,
) -> Path:
    """`REPORT.md` — where the artifacts are, what the store holds, what does not line up.

    The middle section is the point of the file. Nothing in this pipeline
    corrects an agent, so the only way a dangling reference or an unclaimed
    stretch of source becomes visible is by being printed, and a run whose report
    lists nothing is making a claim rather than staying silent.

    `gate` is `assistant_agent`'s reading, supplied by whoever opened the gate.
    It is rendered as given — the report never scores, ranks or thresholds a
    finding, per §9's directive that the filter is the directive, not a field.

    `policy` is a **required** keyword and that is the whole reason it has no
    default. `gated_namespace_rows` runs unconditionally here and the count is
    printed, zero included: the entire argument for minting authored dialogue
    into its own namespace is that a STRICT run can be verified by reading
    whether a namespace that should be empty is empty, and a check a run can skip
    by not asking for it is not a check. A signature that let the caller omit the
    policy would let the caller omit the check. The gate report carries the same
    read under its `gated` finding kind — the two are one read at two moments,
    not a primary and a fallback.
    """
    lines: list[str] = [
        f"# Story Atom Report — {store.project}",
        "",
        "Wave 8 is mechanical. Every id below was rehydrated to the text the store",
        "holds, an id that resolved to nothing was left visible, and nothing was",
        "corrected on the way through.",
        "",
        "## Artifacts",
        "",
        f"- Graph: `{GRAPH_JSON}`",
        f"- Surface by story moment: `graph/surface_by_chr.json`",
        f"- Document map: `{MAP_DIR}/<type>/<cid>.md`",
        f"- Wiki PDF: `{WIKI_PDF}`",
        f"- Usage: `{USAGE_JSON}`",
        "",
        *_graph_lines(store),
        "",
        *_surface_lines(store),
        "",
        *_landing_lines(store, policy, out, scope),
        "",
        *_gated_lines(store, policy),
        "",
        *_gate_lines(gate),
        "",
        *_disagreement_lines(store, out),
        "",
        *_usage_lines(out),
        "",
    ]
    dest = _resolve(out, scoped_path(REPORT_MD, scope))
    dest.write_text("\n".join(lines), encoding="utf-8")
    return dest


# --------------------------------------------------------------------------- #
# The report's sections
# --------------------------------------------------------------------------- #

def _surface_lines(store: Store) -> list[str]:
    """Lane-aware wardrobe/condition index — the package walk for appearance.

    Non-technical summary: for each story moment that has dress or surface
    declared, list the wardrobe bases and condition overlays that cover it.
    Empty means no surface was authored, not a silent default.
    """
    try:
        from storyatom.package.surface import attach_surface_summary
    except Exception:
        return [
            "## Surface by story moment",
            "",
            "- _(surface module unavailable)_",
        ]

    summary = attach_surface_summary(store)
    lines = [
        "## Surface by story moment",
        "",
        "What each progress point (`chr_`) is dressed in, resolved by the lane "
        "walk: wardrobe base + condition overlays + mid-event triggers. "
        "Flashbacks keep their own track. Nothing is invented here.",
        "",
        f"- Moments with surface: **{len(summary)}**",
        f"- Full index: `graph/surface_by_chr.json`",
        "",
    ]
    if not summary:
        lines.append(
            "- _(no surface declared — states_agent emitted nothing that applies "
            "to a chr_, or has not run)_"
        )
        return lines

    # Compact table: chr · cast · wardrobe names · conditions · triggers
    lines.append("| story moment | wardrobe | conditions | triggers |")
    lines.append("|---|---|---|---|")
    for chr_id in sorted(summary):
        row = summary[chr_id]
        wardrobe = ", ".join(
            f"{w.get('name') or w.get('cid')} ({w.get('cast_id') or '?'})"
            for w in (row.get("wardrobe") or [])
        ) or "—"
        conditions = ", ".join(
            f"{c.get('name') or c.get('cid')}"
            for c in (row.get("conditions") or [])
        ) or "—"
        triggers = ", ".join(
            t.get("cid") or "?"
            for t in (row.get("triggers") or [])
        ) or "—"
        lines.append(f"| `{chr_id}` | {wardrobe} | {conditions} | {triggers} |")
    lines.append("")
    return lines


def _graph_lines(store: Store) -> list[str]:
    nodes = store.nodes()
    by_type: dict[str, int] = {}
    for node in nodes:
        by_type[node.type] = by_type.get(node.type, 0) + 1
    lines = ["## The graph", "", f"- Nodes: {len(nodes)}"]
    for name in sorted(by_type):
        lines.append(f"  - `{name}`: {by_type[name]}")
    lines.append(f"- Edges: {len(store.edges())}")

    # Stale is the one flag the mechanical layer sets, and it is only worth
    # setting if somebody reads it. The reason travels with the cid because
    # "possibly_wrong, 1 hop from cast_ren via belongs_to" says which re-run
    # answers it and "may be inconsistent" does not.
    stale = [node for node in nodes if node.stale]
    lines.extend(["", f"### Marked stale ({len(stale)})", ""])
    if not stale:
        lines.append("- _(nothing marked)_")
    for node in stale:
        lines.append(f"- `{node.cid}` — {node.stale_reason or 'no reason recorded'}")

    locked = [(node.cid, name) for node in nodes for name in node.locked]
    lines.extend(["", f"### Human-locked fields ({len(locked)})", ""])
    if not locked:
        lines.append("- _(none)_")
    for cid, name in locked:
        lines.append(f"- `{cid}`.{name}")
    return lines


def _landing_lines(
    store: Store, policy: "RunPolicy", out: Path, scope: str | None
) -> list[str]:
    """Where the run came down against the budget it was submitted with.

    Printed on every package, budget or no budget, for the same reason the gated
    namespace count is: a section that appears only when there is something to
    say is a section a reader cannot tell apart from a check that never ran. With
    no budget it prints the counts and the two realised rates and says plainly
    that nothing was asked.

    `scope` is passed straight through. A per-medium package counts that
    medium's nodes; an unscoped one counts every branch, which is the same
    caveat the rest of an unscoped package already carries.

    It reports and it corrects nothing — see `diagnose.landing`.
    """
    from storyatom.diagnose import landing as landing_module

    rows = _grid_rows(out)
    return landing_module.read(
        store, policy=policy, source_rows=rows or 0, scope=scope
    ).lines()


def _gated_lines(store: Store, policy: "RunPolicy") -> list[str]:
    """The gated-namespace count, printed every run, zero included.

    Not conditional on a gate having been opened and not conditional on there
    being anything to say. A count that only appears when it is non-zero is a
    count a reader cannot distinguish from a check that never ran, and the
    emptiness of the gated namespace is the *only* way a STRICT run can be
    verified at all.
    """
    prefixes = gated_namespaces(policy)
    rows = gated_namespace_rows(store, policy)
    lines = [
        "## Gated namespaces",
        "",
        f"- Freedom tier: **{policy.freedom.tier}**",
    ]
    if not prefixes:
        lines.append(
            f"- Nothing is gated at {policy.freedom.tier}: every wave in the roster "
            f"was dispatched, so there is no namespace that should be empty. The "
            f"check ran and had nothing to hold."
        )
        return lines
    lines.append(f"- Gated by this tier: {', '.join(f'`{p}`' for p in prefixes)}")
    lines.append(f"- Nodes minted in a gated namespace: **{len(rows)}**")
    if not rows:
        lines.append(
            "- _(the gate held: no agent was dispatched into these namespaces and "
            "nothing was written into them)_"
        )
        return lines
    lines.append(
        "- A row here is proof that a wave which should never have run, ran. "
        "Nothing was deleted, nothing was marked stale and no line was read — "
        "what to do about them is yours to decide."
    )
    for node in rows:
        lines.append(f"  - `{node.cid}` — written by {node.authored_by} at wave {node.wave}")
    return lines


def _disagreement_lines(store: Store, out: Path) -> list[str]:
    found = dangling(store)
    lines = ["## What does not line up", "", f"### Dangling references ({len(found)})", ""]
    if not found:
        lines.append("- _(every pointer has a node at the other end)_")
    for item in found:
        where = f"{item.where}" + (f" `{item.detail}`" if item.detail else "")
        lines.append(f"- `{item.cid}` — written on `{item.source_cid}` in {where}")

    total_rows = _grid_rows(out)
    lines.extend(["", "### Unclaimed source", ""])
    if total_rows is None:
        # Said out loud rather than reported as zero gaps. A coverage check that
        # silently measures nothing reads exactly like complete coverage.
        lines.append(f"- _(not measured: `{GRID_JSON}` was not found)_")
        return lines
    gaps = unclaimed_rows(store, total_rows)
    claimed = total_rows - sum(hi - lo + 1 for lo, hi in gaps)
    lines.append(f"- {claimed} of {total_rows} rows claimed by an extent-emitting node")
    if not gaps:
        lines.append("- _(no unclaimed stretches)_")
    for lo, hi in gaps:
        lines.append(f"- r{lo:04d}–r{hi:04d} ({hi - lo + 1} rows)")
    return lines


def _usage_lines(out: Path) -> list[str]:
    stored = _read_json(_resolve(out, USAGE_JSON, make_parent=False))
    if not isinstance(stored, dict):
        return ["## Usage & cost", "", f"- _(no `{USAGE_JSON}` in this sandbox)_"]
    if stored.get("totals"):
        # Reported as stored. Re-pricing here would put numbers in the report
        # that the file beside it does not agree with.
        return format_usage_summary(stored)
    return format_usage_summary(build_usage_report(list(stored.get("calls") or [])))


def _gate_lines(gate: Any) -> list[str]:
    """The gate report, rendered as supplied.

    `assistant_agent`'s report is a rendered view rather than stored nodes, and
    its shape is that module's to decide — so this renders whatever it is handed
    and never asks it to be a particular thing. A report that has its own
    markdown wins; a dataclass or a dict is walked; anything else is printed.
    """
    lines = ["## Gate report", ""]
    if gate is None:
        lines.append("- _(no gate report was supplied for this run)_")
        return lines
    if isinstance(gate, str):
        lines.append(gate)
        return lines
    for method in ("to_markdown", "markdown", "render"):
        rendered = getattr(gate, method, None)
        if callable(rendered):
            text = rendered()
            if isinstance(text, str):
                lines.append(text)
                return lines
    lines.extend(_markdown_value(_plain(gate), depth=0))
    return lines


# --------------------------------------------------------------------------- #
# Rendering an unknown shape
# --------------------------------------------------------------------------- #

def _plain(value: Any) -> Any:
    """A dataclass tree as dicts and lists, so one renderer covers both."""
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclass_fields(value)}
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_plain(item) for item in value]
    return value


def _markdown_value(value: Any, *, depth: int) -> list[str]:
    indent = "  " * depth
    if isinstance(value, dict):
        lines: list[str] = []
        for key, item in value.items():
            if isinstance(item, (dict, list)) and item:
                lines.append(f"{indent}- **{key}**:")
                lines.extend(_markdown_value(item, depth=depth + 1))
            else:
                lines.append(f"{indent}- **{key}**: {_scalar(item)}")
        return lines or [f"{indent}- _(empty)_"]
    if isinstance(value, list):
        lines = []
        for item in value:
            if isinstance(item, (dict, list)) and item:
                lines.append(f"{indent}-")
                lines.extend(_markdown_value(item, depth=depth + 1))
            else:
                lines.append(f"{indent}- {_scalar(item)}")
        return lines or [f"{indent}- _(empty)_"]
    return [f"{indent}- {_scalar(value)}"]


def _scalar(value: Any) -> str:
    if value is None:
        return "_(none)_"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float, str)):
        return str(value)
    return json.dumps(_plain(value), ensure_ascii=False, default=str)


# --------------------------------------------------------------------------- #
# Paths and files
# --------------------------------------------------------------------------- #

def _resolve(out: Path, relative: str, *, make_parent: bool = True) -> Path:
    dest = Path(out).joinpath(*relative.split("/"))
    if make_parent:
        dest.parent.mkdir(parents=True, exist_ok=True)
    return dest


def _read_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        # A file a person edited by hand. The report says what it could not read
        # rather than refusing to write at all.
        return None


def _grid_rows(out: Path) -> int | None:
    """How many rows the normalized source has, or None if it is not there.

    Read from the stored grid rather than taken as an argument, because the
    contract's four writers take a store and a path and coverage is a property
    of the sandbox they are rendering.
    """
    data = _read_json(_resolve(out, GRID_JSON, make_parent=False))
    if not isinstance(data, dict):
        return None
    count = data.get("row_count")
    if isinstance(count, int):
        return count
    rows = data.get("rows")
    return len(rows) if isinstance(rows, list) else None
