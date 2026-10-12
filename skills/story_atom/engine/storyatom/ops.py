"""Interactive terminal ops: production vs test, then run the full pipeline.

The first screen is the product fork:

* **production** — source → scope → freedom → budget → wiki.pdf (plus graph/map/report)
* **test** — same inputs and package outputs, and also a per-wave raw log of every
  agent ``*.output.json`` under ``wave_logs/``

Both modes run waves 1–8 with **no gates** so a complete cut finishes in one
pass. Advanced CLI commands stay available via ``python -m storyatom <cmd>``.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TextIO

from storyatom.config import Config, load_config
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxError, SandboxProject

FREEDOM_CHOICES = ("strict", "balanced", "creative")
SCOPE_CHOICES = ("full-feature", "feature-length", "short-film", "comic", "trailer")

MODES = ("production", "test")

WAVE_LOGS_DIR = P.WAVE_LOGS_DIR
WAVE_LOGS_INDEX = P.WAVE_LOGS_INDEX
WAVE_LOGS_LIVE = P.WAVE_LOGS_LIVE


@dataclass(frozen=True)
class OpsPlan:
    """Answers collected on the interactive screens before any paid call."""

    mode: str  # production | test
    source: Path
    name: str
    scope: str
    freedom: str
    frame_budget: int


def cmd_start(cfg: Config | None = None, args: Any = None) -> int:
    """Entry for ``python -m storyatom start`` and bare ``python -m storyatom``."""
    cfg = cfg or load_config()
    mode_flag = getattr(args, "mode", None) if args is not None else None
    try:
        plan = collect_plan(
            mode=mode_flag,
            source=getattr(args, "source", None) if args is not None else None,
            name=getattr(args, "name", None) if args is not None else None,
            scope=getattr(args, "scope", None) if args is not None else None,
            freedom=getattr(args, "freedom", None) if args is not None else None,
            frame_budget=getattr(args, "frame_budget", None) if args is not None else None,
            non_interactive=bool(getattr(args, "yes", False)) if args is not None else False,
        )
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        return 130
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    return execute_plan(cfg, plan)


def collect_plan(
    *,
    mode: str | None = None,
    source: str | Path | None = None,
    name: str | None = None,
    scope: str | None = None,
    freedom: str | None = None,
    frame_budget: int | None = None,
    non_interactive: bool = False,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> OpsPlan:
    """Drive (or accept) the four product questions. Pure of API keys and cost."""
    out = stdout or sys.stdout
    inp = stdin or sys.stdin

    def ask(prompt: str, default: str = "") -> str:
        if non_interactive:
            return default
        suffix = f" [{default}]" if default else ""
        out.write(f"  {prompt}{suffix}: ")
        out.flush()
        line = inp.readline()
        if line == "":
            # EOF with a default is "accept default"; bare EOF cancels.
            if default:
                return default
            raise EOFError
        line = line.strip()
        if not line:
            return default
        # Drag-and-drop paths often arrive quoted.
        if len(line) >= 2 and line[0] == line[-1] and line[0] in "\"'":
            line = line[1:-1]
        return line

    _banner(out)

    resolved_mode = (mode or "").strip().lower()
    if resolved_mode not in MODES:
        if non_interactive:
            raise ValueError("mode is required: production or test")
        out.write("\n  First screen — what kind of run?\n\n")
        out.write("    [1] Production   source → scope → freedom → budget → wiki.pdf\n")
        out.write("    [2] Test         same, plus each wave's raw agent output logged\n")
        out.write("    [q] Quit\n\n")
        out.flush()
        while True:
            choice = ask("Choose", "1").lower()
            if choice in ("q", "quit", "exit"):
                raise KeyboardInterrupt
            if choice in ("1", "p", "prod", "production"):
                resolved_mode = "production"
                break
            if choice in ("2", "t", "test"):
                resolved_mode = "test"
                break
            out.write("  Pick 1 (production), 2 (test), or q.\n")

    out.write(f"\n  Mode: {resolved_mode}\n")
    if resolved_mode == "production":
        out.write("  Deliverable: wiki PDF (+ graph, map, report). No gates.\n")
    else:
        out.write(
            "  Deliverable: wiki PDF + graph/map/report, and wave_logs/ with every\n"
            "  call's raw JSON. No gates. Verbose per-call progress.\n"
        )
    out.write("\n")

    # --- source -------------------------------------------------------------
    from storyatom.intake.multi import SUPPORTED_FORMATS_HELP, SUPPORTED_SUFFIXES

    source_path: Path | None = Path(source).expanduser() if source else None
    while source_path is None or not source_path.is_file():
        if non_interactive:
            raise ValueError(f"source file not found: {source}")
        if source_path is not None:
            out.write(f"  Not a file: {source_path}\n")
        out.write(f"  Accepted: {SUPPORTED_FORMATS_HELP}\n")
        raw = ask("Source file (drag it here, or a path)")
        if not raw:
            out.write("  A source file is required.\n")
            continue
        source_path = Path(raw).expanduser()

    source_path = source_path.resolve()
    suffix = source_path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(
            f"Unsupported source type {suffix or '(none)'}; "
            f"accepted: {SUPPORTED_FORMATS_HELP}"
        )

    # --- name ---------------------------------------------------------------
    default_name = _default_name(source_path)
    resolved_name = (name or "").strip() or default_name
    if not non_interactive and name is None:
        resolved_name = ask("Project name", default_name) or default_name

    # --- scope --------------------------------------------------------------
    resolved_scope = (scope or "").strip().lower()
    if resolved_scope not in SCOPE_CHOICES:
        if non_interactive:
            raise ValueError(
                f"scope must be one of: {', '.join(SCOPE_CHOICES)}"
            )
        out.write("\n  Scope:\n")
        for i, label in enumerate(SCOPE_CHOICES, 1):
            out.write(f"    [{i}] {label}\n")
        out.write("\n")
        while True:
            raw = ask("Scope (number or name)", "3")  # short-film is a sensible default
            resolved_scope = _pick(raw, SCOPE_CHOICES, default_index=2)
            if resolved_scope:
                break
            out.write(f"  Choose 1–{len(SCOPE_CHOICES)} or a scope name.\n")

    # --- freedom ------------------------------------------------------------
    resolved_freedom = (freedom or "").strip().lower()
    if resolved_freedom not in FREEDOM_CHOICES:
        if non_interactive:
            raise ValueError(
                f"freedom must be one of: {', '.join(FREEDOM_CHOICES)}"
            )
        out.write("\n  Creative freedom:\n")
        for i, label in enumerate(FREEDOM_CHOICES, 1):
            out.write(f"    [{i}] {label}\n")
        out.write("\n")
        while True:
            raw = ask("Freedom (number or name)", "2")  # balanced
            resolved_freedom = _pick(raw, FREEDOM_CHOICES, default_index=1)
            if resolved_freedom:
                break
            out.write(f"  Choose 1–{len(FREEDOM_CHOICES)} or a freedom name.\n")

    # --- budget -------------------------------------------------------------
    if frame_budget is None:
        if non_interactive:
            raise ValueError("frame_budget is required (integer; 0 = no budget)")
        while True:
            raw = ask("Frame budget (integer; 0 = none)", "40")
            try:
                frame_budget = int(raw)
            except ValueError:
                out.write("  Enter a whole number (e.g. 40, 120, 0).\n")
                continue
            if frame_budget < 0:
                out.write("  Budget cannot be negative.\n")
                continue
            break
    else:
        frame_budget = int(frame_budget)
        if frame_budget < 0:
            raise ValueError("frame_budget cannot be negative")

    plan = OpsPlan(
        mode=resolved_mode,
        source=source_path,
        name=resolved_name,
        scope=resolved_scope,
        freedom=resolved_freedom,
        frame_budget=frame_budget,
    )
    _print_summary(out, plan)
    if not non_interactive:
        out.write("\n  *** This makes live API calls and costs money. ***\n")
        ok = ask("Type y to run", "n").lower()
        if ok not in ("y", "yes"):
            raise KeyboardInterrupt
    return plan


def execute_plan(cfg: Config, plan: OpsPlan) -> int:
    """Intake → run waves 1–8 (gate none) → package is automatic on wave 8.

    Test mode also writes ``wave_logs/`` with every call's raw JSON and a live
    index refreshed after each wave.
    """
    from storyatom.cli import _event_printer, _print_run_report, run_waves
    from storyatom.intake.multi import intake_files
    from storyatom.policy import resolve_frame_budget
    from storyatom.waves.spec import WAVE_ORDER

    budget = resolve_frame_budget(plan.frame_budget)
    print()
    print(f"  Intake · {plan.source.name}")
    try:
        project = SandboxProject.create(
            cfg.sandbox_root,
            plan.name,
            creative_freedom=plan.freedom,
            scope=plan.scope,
            frame_budget=budget,
        )
    except SandboxError as exc:
        print(exc, file=sys.stderr)
        return 1

    result = intake_files(project, [plan.source], max_bytes=cfg.max_upload_bytes)
    manifest = result["manifest"]
    print(f"  Project:  {project.project_id}")
    print(f"  Sandbox:  {project.root}")
    print(f"  Rows:     {manifest.get('row_count', 0):,}")
    print(f"  Freedom:  {plan.freedom}    Scope: {plan.scope}")
    print(f"  Budget:   {budget if budget > 0 else 'none'}")
    print()

    if plan.mode == "test":
        _prepare_wave_logs(project)
        on_event = _test_event_printer(project)
    else:
        on_event = _event_printer(verbose=False)

    waves = list(WAVE_ORDER)
    print(
        f"  Run · waves {' '.join(waves)} · gates (none) · mode {plan.mode} · "
        f"concurrency {cfg.max_concurrency}"
    )
    print(
        "  Container fan-outs (beats/frames/wave-7 per scene) run in parallel "
        f"up to {cfg.max_concurrency} in-flight calls."
    )
    print()
    try:
        report = asyncio.run(
            run_waves(
                cfg,
                project,
                waves=waves,
                gate_waves=(),
                freedom=plan.freedom,
                scope=plan.scope,
                frame_budget=budget,
                on_event=on_event,
            )
        )
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    except Exception:
        from storyatom.cli import _print_persisted_report

        _print_persisted_report(project)
        raise

    _print_run_report(report)

    if plan.mode == "test":
        log_root = write_wave_raw_logs(project)
        print()
        print(f"  Wave raw logs: {log_root}")
        print(f"  Index:         {project.resolve(WAVE_LOGS_INDEX)}")

    return _print_deliverables(project, mode=plan.mode)


def write_wave_raw_logs(project: SandboxProject) -> Path:
    """Copy every ``*.output.json`` under ``agents/`` into ``wave_logs/``.

    Mechanical only: paths and bytes as written. Nothing is judged, merged, or
    repaired. Overwrites a previous materialisation of the same run.
    """
    agents_root = project.resolve(P.AGENTS_DIR)
    log_root = project.resolve(WAVE_LOGS_DIR)
    if log_root.exists():
        # Keep LIVE.md if present; rebuild the rest from agents/.
        for child in list(log_root.iterdir()):
            if child.name == Path(WAVE_LOGS_LIVE).name:
                continue
            if child.is_dir():
                shutil.rmtree(child)
            elif child.name != Path(WAVE_LOGS_LIVE).name:
                child.unlink()
    log_root.mkdir(parents=True, exist_ok=True)

    index: list[str] = [
        f"# Wave raw outputs — {project.project_id}",
        "",
        "Every agent call's response bytes, as stored under `agents/`.",
        "Copied here so a test run has one place to read the form of each wave.",
        "",
    ]
    count = 0
    if agents_root.is_dir():
        for wave_dir in sorted(
            p for p in agents_root.iterdir() if p.is_dir() and p.name.startswith("wave_")
        ):
            wave_name = wave_dir.name  # wave_1, wave_3.5, …
            index.append(f"## {wave_name}")
            index.append("")
            outputs = sorted(wave_dir.rglob("*.output.json"))
            if not outputs:
                index.append("_(no output files)_")
                index.append("")
                continue
            for output in outputs:
                rel = output.relative_to(wave_dir).as_posix()
                dest = log_root / wave_name / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(output, dest)
                count += 1
                # Short preview for the index — not a judgment, just a handle.
                preview = _preview_json(output)
                index.append(f"- `{wave_name}/{rel}`")
                if preview:
                    index.append(f"  - {preview}")
            index.append("")

    index.append(f"_Total raw outputs: {count}_")
    index.append("")
    project.resolve(WAVE_LOGS_INDEX).write_text("\n".join(index), encoding="utf-8")
    return log_root


def _prepare_wave_logs(project: SandboxProject) -> None:
    log_root = project.resolve(WAVE_LOGS_DIR)
    log_root.mkdir(parents=True, exist_ok=True)
    live = project.resolve(WAVE_LOGS_LIVE)
    live.write_text(
        f"# Live wave log — {project.project_id}\n\n"
        "Appended as each wave finishes. Full JSON copies land in subfolders "
        "and in INDEX.md at the end of the run.\n\n",
        encoding="utf-8",
    )


def _test_event_printer(project: SandboxProject) -> Callable[[dict], None]:
    """Progress lines + append raw-output inventory after each wave."""
    base = __import__("storyatom.cli", fromlist=["_event_printer"])._event_printer(
        verbose=True
    )
    live = project.resolve(WAVE_LOGS_LIVE)

    def on_event(event: dict) -> None:
        base(event)
        kind = event.get("event")
        if kind != "wave.done":
            return
        wave = str(event.get("wave") or "")
        wave_dir = project.resolve(f"{P.AGENTS_DIR}/wave_{wave}")
        lines = [
            f"## wave {wave}",
            f"writes={event.get('writes', 0)}  problems={event.get('problems', 0)}",
            "",
        ]
        if wave_dir.is_dir():
            for output in sorted(wave_dir.rglob("*.output.json")):
                rel = output.relative_to(wave_dir).as_posix()
                lines.append(f"- agents/wave_{wave}/{rel}")
                preview = _preview_json(output)
                if preview:
                    lines.append(f"  {preview}")
                # Materialise immediately so a crash mid-run still leaves logs.
                dest = project.resolve(f"{WAVE_LOGS_DIR}/wave_{wave}/{rel}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(output, dest)
        else:
            lines.append("_(no agent directory for this wave)_")
        lines.append("")
        with live.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        print(f"  wave {wave}: raw outputs → {WAVE_LOGS_DIR}/wave_{wave}/")

    return on_event


def _preview_json(path: Path, *, limit: int = 120) -> str:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return ""
    if not isinstance(data, dict):
        return type(data).__name__
    nodes = data.get("nodes")
    patches = data.get("patches")
    bits: list[str] = []
    if isinstance(nodes, list):
        bits.append(f"{len(nodes)} nodes")
    if isinstance(patches, list):
        bits.append(f"{len(patches)} patches")
    keys = [k for k in data if k not in ("nodes", "patches", "has_more")]
    if keys:
        shown = ", ".join(keys[:6])
        if len(keys) > 6:
            shown += ", …"
        bits.append(f"keys: {shown}")
    text = " · ".join(bits) if bits else "object"
    return text[:limit]


def _print_deliverables(project: SandboxProject, *, mode: str) -> int:
    """Print the product paths. Primary deliverable is the wiki PDF."""
    wiki = project.resolve(P.PROJECT_WIKI_PDF)
    graph = project.resolve(P.PROJECT_GRAPH)
    report = project.resolve(P.REPORT)
    map_dir = project.resolve(P.MAP_DIR)

    print()
    print("  ────────────────────────────────────────")
    print(f"  Done · {project.project_id} · {mode}")
    print("  ────────────────────────────────────────")
    if wiki.is_file():
        print(f"  Wiki PDF:  {wiki}")
    else:
        print(f"  Wiki PDF:  (not written yet — see package / reportlab)")
    print(f"  Graph:     {graph if graph.is_file() else '(missing)'}")
    print(f"  Map:       {map_dir}")
    print(f"  Report:    {report if report.is_file() else '(missing)'}")
    if mode == "test":
        print(f"  Wave logs: {project.resolve(WAVE_LOGS_DIR)}")
        print(f"  Live log:  {project.resolve(WAVE_LOGS_LIVE)}")
    print(f"  Sandbox:   {project.root}")
    print()
    return 0


def _banner(out: TextIO) -> None:
    out.write("\n")
    out.write("  ==========================================================\n")
    out.write("   Story Atom v1.5 — local ops\n")
    out.write("  ==========================================================\n")
    out.flush()


def _print_summary(out: TextIO, plan: OpsPlan) -> None:
    out.write("\n  Plan\n")
    out.write(f"    mode:     {plan.mode}\n")
    out.write(f"    source:   {plan.source}\n")
    out.write(f"    name:     {plan.name}\n")
    out.write(f"    scope:    {plan.scope}\n")
    out.write(f"    freedom:  {plan.freedom}\n")
    budget = "none" if plan.frame_budget <= 0 else str(plan.frame_budget)
    out.write(f"    budget:   {budget}\n")
    out.flush()


def _default_name(source: Path) -> str:
    stem = source.stem.strip() or "untitled"
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", stem).strip("-")
    return stem[:48] or "untitled"


def _pick(raw: str, choices: tuple[str, ...], *, default_index: int) -> str | None:
    """Accept 1-based index or exact choice name."""
    text = (raw or "").strip().lower()
    if not text:
        return choices[default_index]
    if text.isdigit():
        idx = int(text) - 1
        if 0 <= idx < len(choices):
            return choices[idx]
        return None
    if text in choices:
        return text
    # Prefix match when unambiguous.
    hits = [c for c in choices if c.startswith(text)]
    if len(hits) == 1:
        return hits[0]
    return None


def main(argv: list[str] | None = None) -> int:
    """``python -m storyatom.ops`` — same as ``storyatom start``."""
    return cmd_start(load_config(), None)


if __name__ == "__main__":
    raise SystemExit(main())
