"""The command line: intake, run, check, eval, outline, scripts, gate, ask, apply, map, package, status, usage, serve.

The surface is organised around **waves**, because that is what a v1.5 run is. A
phase was a stage of a cascade and you resumed it by naming where to start; a
wave is a set of agents that share one cached payload, and you resume it by
releasing the gate that stopped it. `--from-phase` had no meaning here and is
gone with the cascade.

Four commands are worth explaining, because they are where the design shows.

**`run` stops at gates and says so.** A gated wave writes `gates/<wave>.json`
and the run ends there with a zero exit code — stopping to be looked at is the
feature, not a failure. `gate --resume` releases it and the next `run` walks
through. Nothing here decides that output was good enough to continue.

**`ask` applies nothing.** It prints the patch set, every other honest reading of
the same sentence, and what a write there would reach, then writes the proposal
to `asks/<id>.json` and stops. `apply --patchset <id>` is the separate act of a
person approving one. Two commands rather than one because a proposal that
applies itself is a proposal nobody reads.

**`ask` will not read a value out of your sentence.** `--value` and `--value-json`
supply it explicitly; without one, the proposal resolves the node and the field
and leaves the value unresolved, and `apply` refuses it. Deciding what "make her
colder" means numerically is the mechanical layer judging content.

**`check` is a recording instrument and always exits zero.** It reads what the
agents actually wrote and prints how it deviated from their own contracts. It
gates nothing, and the reason it must never start is written at `cmd_check`.

**`eval` scores each wave.** Protocol accuracy and grain slope, one row per
wave, compared to the previous scorecard when `--compare` is set. It exits
zero unless `--assert` is passed and a wave drifted. The runner already
writes these scorecards after every wave; this command is how a person
reads them, and how CI fails a live sandbox.

**`package` makes no calls.** Wave 8 is four writers over the store.

`usage` is carried over from v1 unchanged in behaviour. Cost accounting is
mechanical and judges nothing, and the invoice it prints is the one artifact in
the repo nobody has had to argue with.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any

from storyatom.config import Config, load_config
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxError, SandboxProject

FREEDOM_CHOICES = ("strict", "balanced", "creative")
SCOPE_CHOICES = ("full-feature", "feature-length", "short-film", "comic", "trailer")

#: What `--frame-budget` says on every command that takes it. One string, because
#: the flag means one thing and four different helps for one flag is four chances
#: to describe it differently.
FRAME_BUDGET_HELP = (
    "Rendered-frame pacing guide for a film cut, not a mandatory landing spot. "
    "scene_agent finds natural story seams, preserves every chr_ in the full partition, "
    "and authors the strongest showcase moments; downstream picture-grain agents open "
    "that selection at truthful grain. Program code does not select, distribute, trim, "
    "pad, or repair the authored result. Omit for auto, which showcases every chr_"
)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # Bare `python -m storyatom` opens the local ops wizard (production | test).
    # Explicit subcommands keep the scripted surface unchanged.
    argv_list = list(sys.argv[1:] if argv is None else argv)
    if not argv_list:
        from storyatom.ops import cmd_start

        return cmd_start(load_config(), None)

    parser = _parser()
    args = parser.parse_args(argv_list)
    cfg = load_config()

    handlers = {
        "start": cmd_start_ops,
        "intake": cmd_intake,
        "run": cmd_run,
        "check": cmd_check,
        "eval": cmd_eval,
        "outline": cmd_outline,
        "scripts": cmd_scripts,
        "gate": cmd_gate,
        "ask": cmd_ask,
        "apply": cmd_apply,
        "map": cmd_map,
        "package": cmd_package,
        "revision": cmd_revision,
        "status": cmd_status,
        "usage": cmd_usage,
        "serve": cmd_serve,
    }
    handler = handlers.get(args.cmd)
    if handler is None:
        parser.print_help()
        return 1
    try:
        return handler(cfg, args)
    except SandboxError as e:
        print(e, file=sys.stderr)
        return 1


def cmd_start_ops(cfg: Config, args: Any) -> int:
    """Interactive production/test flow — see ``storyatom.ops``."""
    from storyatom.ops import cmd_start

    return cmd_start(cfg, args)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="storyatom", description="Story Atom v1.5 — the wave pipeline"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_start = sub.add_parser(
        "start",
        help="Interactive ops: production or test → source → scope → freedom → budget",
    )
    p_start.add_argument(
        "--mode",
        choices=["production", "test"],
        default=None,
        help="Skip the first screen",
    )
    p_start.add_argument(
        "--source",
        type=Path,
        default=None,
        help="Source file path (skips the drop-in prompt when set with --yes)",
    )
    p_start.add_argument("--name", default=None, help="Project display name")
    p_start.add_argument("--scope", default=None, choices=list(SCOPE_CHOICES))
    p_start.add_argument("--freedom", default=None, choices=list(FREEDOM_CHOICES))
    p_start.add_argument(
        "--frame-budget", type=int, default=None, metavar="N", help=FRAME_BUDGET_HELP
    )
    p_start.add_argument(
        "--yes",
        action="store_true",
        help="Non-interactive: require --mode, --source, --scope, --freedom, --frame-budget",
    )

    p_intake = sub.add_parser("intake", help="Wave 0 — copy sources in and coordinate them. No LLM")
    p_intake.add_argument("files", nargs="+", type=Path, help="Source files")
    p_intake.add_argument("--name", required=True, help="Project display name")
    p_intake.add_argument("--freedom", default=None, choices=list(FREEDOM_CHOICES))
    p_intake.add_argument("--scope", default=None, choices=list(SCOPE_CHOICES))
    # Recorded at intake as this project's DEFAULT, exactly like --scope: the
    # project keeps it in status.json and every later `run` uses it unless that
    # invocation names its own. The run's flag is the answer, because one project
    # is cut at four sizes over one shared spine.
    p_intake.add_argument(
        "--frame-budget", type=int, default=None, metavar="N", help=FRAME_BUDGET_HELP
    )
    p_intake.add_argument("--project-id", default=None, help="Reuse a stable id (re-intake)")
    p_intake.add_argument('--story-profile', choices=['storyatom.semantic_only/v1'], default=None)
    p_intake.add_argument(
        "--expand-prompt",
        action="store_true",
        help="Run expand_prompt_agent (wave 0.5) before Wave 1. Implied for CREATIVE film scopes. Bypassed under STRICT.",
    )

    p_run = sub.add_parser("run", help="Run waves against an intaken project")
    p_run.add_argument("--resume-incomplete", action="store_true",
                       help="Preserve proven complete independent subjects at an incomplete Chrono frontier")
    p_run.add_argument("--consumer", choices=("storyatom", "morpheus"), default="storyatom",
                       help="Execution profile; Morpheus excludes Viewer from its outline contract")
    _project_arg(p_run)
    p_run.add_argument(
        "--waves",
        nargs="+",
        default=None,
        metavar="W",
        help="Waves to run, in the order given. Default: every wave, 1 through 8",
    )
    p_run.add_argument("--freedom", default=None, choices=list(FREEDOM_CHOICES))
    p_run.add_argument("--scope", default=None, choices=list(SCOPE_CHOICES))
    p_run.add_argument(
        "--frame-budget", type=int, default=None, metavar="N", help=FRAME_BUDGET_HELP
    )
    p_run.add_argument(
        "--gate",
        nargs="+",
        default=None,
        metavar="W",
        help="Waves that stop for a person. `none` for an ungated run. Default: 3.5",
    )
    p_run.add_argument("--verbose", action="store_true", help="One line per call")

    p_check = sub.add_parser(
        "check",
        help="Read what the agents wrote and how it deviated from their contracts. "
             "No LLM, no cost, never fails",
    )
    _project_arg(p_check)
    p_check.add_argument(
        "--agent",
        default=None,
        metavar="NAME",
        help="Narrow the page to one agent, e.g. frame_agent",
    )
    p_check.add_argument(
        "--wave",
        default=None,
        metavar="W",
        help="Narrow the page to one wave, e.g. 3",
    )
    p_check.add_argument(
        "--compare",
        action="store_true",
        help="Also print this observation against the one before it — what is "
             "gone, what is new, and what a prompt edit moved",
    )
    p_check.add_argument(
        "--history",
        action="store_true",
        help="Every observation of this project, one line each. Records nothing new",
    )
    p_check.add_argument("--json", action="store_true", help="Print the record as JSON")

    p_eval = sub.add_parser(
        "eval",
        help="Score each wave's protocol accuracy and grain slope. No LLM",
    )
    _project_arg(p_eval)
    p_eval.add_argument(
        "--wave",
        default=None,
        metavar="W",
        help="Score one wave, e.g. 3",
    )
    p_eval.add_argument(
        "--compare",
        action="store_true",
        help="Print this scorecard against the previous rollup — what drifted",
    )
    p_eval.add_argument(
        "--assert",
        dest="assert_drift",
        action="store_true",
        help="Exit 1 if any scored wave drifted from the previous rollup",
    )
    p_eval.add_argument("--json", action="store_true", help="Print the scorecards as JSON")

    p_outline = sub.add_parser(
        "outline",
        help="Compile the wave-3.5 outline packet. No LLM",
    )
    _project_arg(p_outline)
    p_outline.add_argument("--json", action="store_true", help="Print the packet as JSON")

    p_scripts = sub.add_parser(
        "scripts",
        help="Compile the wave-7 scripts packet. No LLM",
    )
    _project_arg(p_scripts)
    p_scripts.add_argument("--json", action="store_true", help="Print the packet as JSON")

    p_gate = sub.add_parser("gate", help="Show a gate payload and its report, or release it")
    _project_arg(p_gate)
    p_gate.add_argument("--wave", required=True, help="The gated wave, e.g. 3.5")
    p_gate.add_argument(
        "--resume",
        action="store_true",
        help="Release this gate so the next run walks through it",
    )
    p_gate.add_argument(
        "--refresh",
        action="store_true",
        help="Re-read the store instead of showing the gate as it was written",
    )
    p_gate.add_argument("--json", action="store_true", help="Print the payload as JSON")

    p_ask = sub.add_parser("ask", help="Propose an edit in plain language. Applies nothing")
    _project_arg(p_ask)
    p_ask.add_argument("request", help="What you want changed, in a sentence")
    p_ask.add_argument("--field", default=None, help="Narrow the proposal to one field name")
    p_ask.add_argument("--value", default=None, help="The new value, as a literal string")
    p_ask.add_argument(
        "--value-json",
        default=None,
        help="The new value, as JSON — for a number, a list or an object",
    )
    p_ask.add_argument("--hops", type=int, default=4, help="Blast radius depth. Default 4")

    p_apply = sub.add_parser("apply", help="Apply a patch set a person has read and approved")
    _project_arg(p_apply)
    p_apply.add_argument("--patchset", required=True, help="The id `ask` printed, e.g. ask_0001")
    p_apply.add_argument(
        "--by", default=None, help="Who approved it. Defaults to the OS user"
    )

    p_map = sub.add_parser("map", help="Render the document-map projection. No LLM")
    _project_arg(p_map)

    p_pkg = sub.add_parser("package", help="Wave 8 — graph, map, wiki PDF, report. No LLM")
    _project_arg(p_pkg)
    p_pkg.add_argument(
        "--scope",
        default=None,
        choices=list(SCOPE_CHOICES),
        help="Package one medium. One project holds every branch over the same "
             "shared nodes, so without this every medium renders into one document",
    )
    # `package` takes it so REPORT.md can say what the run was asked for. It
    # spends nothing and calls nothing; without it a package of a budgeted run
    # would print a landing section with no budget in it.
    p_pkg.add_argument(
        "--frame-budget", type=int, default=None, metavar="N", help=FRAME_BUDGET_HELP
    )

    p_revision = sub.add_parser(
        "revision",
        help="Print the current deterministic generation-package fingerprint. No writes",
    )
    _project_arg(p_revision)
    p_revision.add_argument("--scope", default=None, choices=list(SCOPE_CHOICES))
    p_revision.add_argument("--json", action="store_true", help="Print the wire contract as JSON")

    p_status = sub.add_parser("status", help="Print project status, store counts and open gates")
    _project_arg(p_status)

    p_usage = sub.add_parser("usage", help="Print / recompute token usage and USD cost")
    _project_arg(p_usage)
    p_usage.add_argument(
        "--recompute",
        action="store_true",
        help="Rebuild cost totals from stored provider token counts",
    )
    p_usage.add_argument(
        "--by-wave",
        action="store_true",
        help="Print only the per-wave / per-agent table",
    )
    p_usage.add_argument(
        "--json",
        action="store_true",
        help="Also print full usage.json report after the human summary",
    )

    p_serve = sub.add_parser("serve", help="Start the web service")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=None)
    return parser


def _project_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", "--project-id", dest="project_id", required=True)


# --------------------------------------------------------------------------- #
# Wave 0
# --------------------------------------------------------------------------- #

def cmd_intake(cfg: Config, args: Any) -> int:
    """Copy the sources in, reflow them to fixed width, write the grid."""
    from storyatom.intake.multi import intake_files
    from storyatom.policy import resolve_frame_budget

    freedom = args.freedom or cfg.creative_freedom
    scope = args.scope or cfg.scope
    profile = getattr(args, 'story_profile', None)
    if profile is not None:
        from storyatom.contracts.semantic_profile import semantic_profile
        semantic_profile(profile=profile, freedom=freedom, scope=scope,
                         expand_prompt=bool(getattr(args, 'expand_prompt', False)))
    # This project's default budget, for every later invocation that names none.
    # `is not None` so `--frame-budget 0` records "no budget" rather than falling
    # through to the environment's.
    budget = resolve_frame_budget(
        args.frame_budget if args.frame_budget is not None else cfg.frame_budget
    )

    # A re-queue passes a stable --project-id and `create` hard-fails on an
    # existing sandbox, so a worker restart would die rather than re-intake.
    project = None
    if args.project_id:
        candidate = (cfg.sandbox_root.resolve() / str(args.project_id)).resolve()
        if candidate.is_dir():
            project = SandboxProject.open(cfg.sandbox_root, args.project_id)
            saved = project.read_json(P.STATUS)
            if profile != saved.get('story_profile') and (profile or saved.get('story_profile')):
                raise ValueError('Saved story profile cannot change during re-intake')
            if profile and (saved.get('creative_freedom') != freedom or saved.get('scope') != scope
                    or saved.get('expand_prompt') != bool(getattr(args, 'expand_prompt', False))
                    or saved.get('frame_budget') != budget):
                raise ValueError('Saved semantic-only policy cannot change during re-intake')
    if project is None:
        project = SandboxProject.create(
            cfg.sandbox_root,
            args.name,
            creative_freedom=freedom,
            scope=scope,
            frame_budget=budget,
            expand_prompt=bool(getattr(args, "expand_prompt", False)),
            project_id=args.project_id,
            story_profile=profile,
        )
    elif args.frame_budget is not None or getattr(args, "expand_prompt", False):
        # A re-intake that names a budget updates the project's default. One that
        # does not leaves whatever was there: a re-queue after a worker restart
        # must not quietly drop the number the first intake was given.
        extra: dict[str, object] = {}
        if args.frame_budget is not None:
            extra["frame_budget"] = budget
        if getattr(args, "expand_prompt", False):
            extra["expand_prompt"] = True
        if extra:
            project.update_status(**extra)

    result = intake_files(project, list(args.files), max_bytes=cfg.max_upload_bytes)
    manifest = result["manifest"]
    print(f"Project:  {project.project_id}")
    print(f"Sandbox:  {project.root}")
    print(f"Files:    {manifest['file_count']} ({manifest['total_bytes']:,} bytes)")
    print(f"Rows:     {manifest['row_count']:,} at {_row_width()} characters")
    print(f"Grid:     {project.resolve(P.SOURCE_GRID_TXT)}")
    print(f"Freedom:  {freedom}    Scope: {scope}")
    print(f"Budget:   {_budget_summary(budget, manifest.get('row_count') or 0)}")
    print()
    print(f"Next:     python -m storyatom run --project {project.project_id}")
    return 0


def _budget_summary(frame_budget: int, rows: int) -> str:
    """One line describing the agent-authored pacing handoff."""
    if frame_budget <= 0:
        return "auto — every chr_ is showcased; nothing is capped"
    return (
        f"{frame_budget}-frame whole-piece guide; scene_agent preserves the complete "
        "partition and authors the strongest showcase moments, while downstream agents "
        "preserve truthful grain and may land above or below the guide"
    )


def _row_width() -> int:
    from storyatom.intake.grid import ROW_WIDTH

    return ROW_WIDTH


# --------------------------------------------------------------------------- #
# Waves 1..7
# --------------------------------------------------------------------------- #

async def run_waves(
    cfg: Config,
    project: SandboxProject,
    *,
    waves: list[str],
    gate_waves: tuple[str, ...],
    freedom: str | None = None,
    scope: str | None = None,
    frame_budget: int | None = None,
    on_event: Any = None,
    resume_incomplete: bool = False,
    consumer: str = "storyatom",
) -> Any:
    """Run these waves against this project and return the `RunReport`.

    Async, and the CLI wraps it in `asyncio.run` rather than the other way
    round, because the web service dispatches it as a background task inside a
    loop that is already running. Two copies of this — one for each surface —
    would be two answers to what a run does, and the one the CLI exercises is
    not the one a queued job takes.

    Everything that happens after the last wave happens here too: the invoice,
    the status, and wave 8 where the run reached it. A caller that only
    dispatched the waves would leave a run whose cost nothing recorded.
    """
    from storyatom.llm.client import ClientPool
    from storyatom.waves.runner import WaveRunner
    from storyatom.waves.spec import WAVE_ORDER

    if not project.exists(P.SOURCE_GRID_JSON):
        raise SandboxError(
            f"{project.project_id} has no normalized source. Run intake first."
        )
    unknown = [wave for wave in waves if wave not in WAVE_ORDER]
    if unknown:
        raise ValueError(
            f"not waves: {', '.join(unknown)}. The order is {' '.join(WAVE_ORDER)}."
        )

    policy, run_id = _resolve_policy(
        cfg,
        project,
        freedom=freedom,
        scope=scope,
        frame_budget=frame_budget,
        consumer=consumer,
    )
    grid = _grid(project)

    # Every model tier the selected waves dispatch, checked before the first
    # call rather than in the middle of wave 5. v1 fell back to the other
    # provider on a missing key, which turned an unset env var into a run that
    # finished, reported success, and had answered every DeepSeek wave on grok.
    missing = _missing_keys(cfg, waves, policy)
    from storyatom.llm.submissions import external_operator_enabled
    if missing and not external_operator_enabled():
        raise ValueError("\n".join(missing))

    store = _store(project)
    def running_event(event):
        if event.get('event') == 'wave.start':
            wave = str(event['wave'])
            project.update_status(status='running', phase=wave,
                progress_pct=int(WAVE_ORDER.index(wave) * 100 / len(WAVE_ORDER)),
                error='', run=run_id, waves=list(waves))
        if on_event is not None:
            on_event(event)
    pool = ClientPool(cfg, conv_id=project.project_id)
    try:
        runner = WaveRunner(
            store=store,
            grid=grid,
            policy=policy,
            # The conversation id is per PROJECT, not per run: every wave of every
            # re-run shares one source segment, so a fresh id per run would throw
            # away the largest cached block in the system on the first call of
            # every wave. `ClientPool` documents this as the failure it prevents,
            # and until now nothing was passing the id it needs to prevent it.
            client_pool=pool,
            prompts=_prompts(cfg),
            on_event=running_event,
            sandbox=project.root,
            gate_waves=gate_waves,
            max_concurrency=cfg.max_concurrency,
            # `scope` and not `policy.scope.name`: this is the medium this
            # INVOCATION asked for, and it is what decides whether the call
            # artifacts get a scope directory of their own. `_resolve_policy`
            # falls back to the project's status and then to the config default,
            # so `policy.scope` is always some medium — passing that would give a
            # run nobody scoped a directory named after an answer nobody gave.
            declared_scope=scope,
            resume_incomplete=resume_incomplete,
        )
        # A retry is a new attempt. Keep the prior failure in durable run/event
        # history, but do not present it as the error of the currently running
        # attempt. Previously status="running" retained status.json.error, so a
        # healthy retry displayed yesterday's traceback until it completed.
        first_wave = waves[0] if waves else ""
        project.update_status(status="running", error="", run=run_id, waves=list(waves),
            phase=first_wave, progress_pct=int(WAVE_ORDER.index(first_wave) * 100 / len(WAVE_ORDER)) if first_wave else 0,
            stopped_at="", problems=0)
        try:
            try:
                report = await runner.run(waves)
            except BaseException as exc:
                # The runner has already flushed `run_report.json` in its own
                # `finally`; this is `status.json` learning the same thing. Without
                # it a crashed run leaves the count from the run *before* it, which
                # is worse than no count — it reads as current and is not.
                from storyatom.llm.submissions import ExternalOperatorPending
                if isinstance(exc, ExternalOperatorPending):
                    project.update_status(status='awaiting_external_operator', error='',
                        run=run_id, waves=list(waves), phase=first_wave)
                else:
                    _update_status_failed(
                        project, runner.report, waves=waves, run_id=run_id, error=exc
                    )
                raise
        finally:
            # The invoice, even for a run that raised. `runner.report` is the
            # same live object `run()` hands back on success — it does not go
            # away when a wave raises, and the calls made before the failure are
            # already on it. Recorded here, ahead of the success-only status
            # update below, so a run that dies at wave 6 still leaves waves
            # 1..5 (and whatever of wave 6 finished) on the ledger instead of
            # losing them until a resume happens to finish clean. `_record_usage`
            # is keyed per call, so the retry that follows does not double-bill
            # what this attempt already recorded.
            _record_usage(project, runner.report)
        _update_status(project, report, waves=waves, run_id=run_id)
        if not report.stopped_at and "8" in waves:
            _package(project, store, policy, grid)
        if not report.stopped_at:
            # Not on a gated stop. A run that halted at wave 3.5 has written no
            # frames at all, and a landing report against a budget it has not
            # begun to spend would read as a piece that came in at nothing.
            _print_landing(store, policy, grid, scope=scope)
        return report
    finally:
        try:
            await pool.aclose()
        except Exception:  # noqa: BLE001 - shutdown must not mask the run
            pass
        store.close()


def cmd_run(cfg: Config, args: Any) -> int:
    """Run the waves, stopping at the first gate that is due."""
    from storyatom.waves.runner import AuthoringWaveFailed
    from storyatom.llm.submissions import ExternalOperatorPending
    from storyatom.waves.spec import WAVE_ORDER

    project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    waves = list(args.waves) if args.waves else list(WAVE_ORDER)
    if not args.waves and project.read_json(P.STATUS).get('story_profile') is not None:
        from storyatom.contracts.semantic_profile import semantic_profile
        saved = project.read_json(P.STATUS)
        waves = semantic_profile(profile=saved['story_profile'], freedom=saved['creative_freedom'],
            scope=saved['scope'], expand_prompt=saved['expand_prompt'])['waves']
    gate_waves = _gate_waves(cfg, args.gate)

    print(
        f"{project.project_id} · waves {' '.join(waves)} · "
        f"gates {' '.join(gate_waves) or '(none)'} · "
        f"concurrency {cfg.max_concurrency}"
    )
    print()
    try:
        report = asyncio.run(
            run_waves(
                cfg,
                project,
                waves=waves,
                gate_waves=gate_waves,
                freedom=args.freedom,
                scope=args.scope,
                frame_budget=args.frame_budget,
                on_event=_event_printer(verbose=args.verbose),
                resume_incomplete=getattr(args, "resume_incomplete", False),
                consumer=getattr(args, "consumer", "storyatom"),
            )
        )
    except (ValueError, AuthoringWaveFailed) as e:
        print(e, file=sys.stderr)
        return 2
    except ExternalOperatorPending as e:
        print(str(e), file=sys.stderr)
        return 76
    except Exception:
        # Everything the run recorded before it died is on disk. Printing it
        # here, then re-raising, is the difference between diagnosing a live
        # failure in one command and re-running a paid pipeline to reproduce it
        # — and the traceback is a diagnostic too, so nothing is swallowed.
        _print_persisted_report(project)
        raise

    _print_run_report(report)
    if report.stopped_at:
        print()
        print(f"Stopped at the wave-{report.stopped_at} gate. Read it, then release it:")
        print(
            f"  python -m storyatom gate --project {project.project_id} "
            f"--wave {report.stopped_at}"
        )
        print(
            f"  python -m storyatom gate --project {project.project_id} "
            f"--wave {report.stopped_at} --resume"
        )
    return 0


def _gate_waves(cfg: Config, requested: list[str] | None) -> tuple[str, ...]:
    """The waves that stop for a person. Recorded as asked, never checked."""
    if requested is None:
        return tuple(cfg.gate_waves)
    if len(requested) == 1 and requested[0].lower() in ("none", "off"):
        return ()
    return tuple(requested)


def _missing_keys(cfg: Config, waves: list[str], policy: Any) -> list[str]:
    """One sentence per unserviceable tier, naming the env var that fixes it."""
    from storyatom.waves.spec import agents_for

    tiers: list[str] = []
    for wave in waves:
        for spec in agents_for(wave, policy):
            if spec.model not in tiers:
                tiers.append(spec.model)

    problems: list[str] = []
    for tier in tiers:
        try:
            settings = cfg.provider_settings(tier)
        except ValueError as exc:
            problems.append(str(exc))
            continue
        if not settings.api_key:
            problems.append(
                f"{settings.api_key_env} is not set, and model tier {tier} routes to "
                f"{settings.provider}. These waves cannot run without it."
            )
    return problems


def _event_printer(*, verbose: bool):
    """Progress, at the granularity a person watching a terminal can use.

    Call events are behind `--verbose` because a fan-out is one call per chunk
    and there are hundreds of chunks, so a line each would bury the wave
    boundaries that are the thing worth watching. When verbose, each line also
    shows how many calls are in flight so container parallel is visible.
    """

    def on_event(event: dict) -> None:
        kind = event.get("event")
        if kind == "wave.start":
            agents = ", ".join(event.get("agents") or []) or "(nothing to dispatch)"
            print(f"wave {event['wave']}: {agents}")
        elif kind == "agent.start" and verbose:
            targets = event.get("targets", 0)
            fanout = event.get("fanout") or "none"
            print(
                f"  {event['agent']:<24} fan-out {fanout} · "
                f"{targets} target(s) · parallel up to concurrency cap"
            )
        elif kind == "agent.done":
            print(
                f"  {event['agent']:<24} {event.get('calls', 0):>4} calls  "
                f"{event.get('writes', 0):>5} writes  "
                f"{event.get('problems', 0):>3} problems"
            )
        elif kind == "gate.open":
            print(
                f"  GATE wave {event['wave']} — {event.get('nodes', 0)} new nodes, "
                f"{event.get('dangling', 0)} dangling, "
                f"{event.get('unclaimed', 0)} unclaimed stretches"
            )
        elif kind == "call.active" and verbose:
            target = event.get("target") or "(whole source)"
            print(
                f"    >> {event['agent']} {target}  "
                f"in_flight={event.get('in_flight', '?')}/"
                f"{event.get('max_concurrency', '?')}"
            )
        elif kind == "call.done" and verbose:
            print(
                f"    {event['agent']} {event.get('target') or '(whole source)'} "
                f"-> {event.get('writes', 0)} writes  "
                f"(peak {event.get('peak_in_flight', '?')}/"
                f"{event.get('max_concurrency', '?')})"
            )

    return on_event


def _print_run_report(report: Any) -> None:
    """Everything the run recorded that a person would otherwise have to grep for."""
    problems = report.all_problems
    print()
    print(f"{len(report.waves)} waves · {sum(len(w.cid_writes) for w in report.waves)} writes")
    for wave in report.waves:
        for agent in wave.agents:
            for note in agent.notes:
                print(f"  note    [{agent.agent}] {note}")
            for problem in agent.problems:
                print(f"  problem [{agent.agent}] {problem}")
        for problem in wave.problems:
            print(f"  problem [wave {wave.wave}] {problem}")
        if wave.gate is not None and wave.gate_path:
            print(f"  gate    [wave {wave.wave}] {wave.gate_path}")
    if not problems:
        print("  no problems recorded")
    else:
        # Named even on a run that finished, because the terminal scrolls and the
        # file does not.
        print(f"  detail  {P.RUN_REPORT}")


def _print_landing(store: Any, policy: Any, grid: Any, *, scope: str | None) -> None:
    """What was asked against what was made, printed where the run ends.

    Only where a budget was submitted. With none there is nothing that was asked,
    and a section saying so on every ungated run would be noise on the surface a
    person watches — the wave-8 REPORT prints it unconditionally instead, where a
    reader is looking for it and where "nothing was asked" is worth recording.

    Wrapped, and never allowed to raise. This runs after the last wave of a paid
    run: a report about a finished run that could end that run by failing to
    render is the defect it was written to find.
    """
    if getattr(policy, "budget", None) is None:
        return
    try:
        from storyatom.diagnose import landing as landing_module

        rows = len(grid.rows) if grid is not None else 0
        report = landing_module.read(
            store, policy=policy, source_rows=rows, scope=scope
        )
        print()
        print("\n".join(report.lines()))
    except Exception as exc:  # noqa: BLE001 - a report never ends a run
        print(f"the budget landing could not be rendered: {exc}", file=sys.stderr)


def _print_persisted_report(project: SandboxProject) -> None:
    """The problems a dead run left on disk, read back out of `run_report.json`.

    Read from the file rather than from an in-memory report, because the run
    that needs this is the one that raised — and what it raised through is the
    same path that would have carried the report back. The file is the only copy
    that survived the process, so the file is what is printed.
    """
    path = project.root / P.RUN_REPORT
    print(file=sys.stderr)
    if not path.is_file():
        print(f"No {P.RUN_REPORT} was written for {project.project_id}.", file=sys.stderr)
        return
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        print(f"{path} could not be read back: {exc}", file=sys.stderr)
        return

    count = document.get("problem_count", 0)
    print(
        f"{count} problems were recorded before the run stopped. Full detail: {path}",
        file=sys.stderr,
    )
    for wave in document.get("waves") or []:
        for agent in wave.get("agents") or []:
            where = f"wave {wave.get('wave')} · {agent.get('agent')}"
            for note in agent.get("notes") or []:
                print(f"  note    [{where}] {note}", file=sys.stderr)
            for problem in agent.get("problems") or []:
                print(f"  problem [{where}] {problem}", file=sys.stderr)
        for problem in wave.get("problems") or []:
            print(f"  problem [wave {wave.get('wave')}] {problem}", file=sys.stderr)


def _record_usage(project: SandboxProject, report: Any) -> None:
    """Append every call this run made to the project's invoice.

    The wave runner writes a usage file per call under `agents/`, which is the
    audit trail; this is the ledger the invoice is built from. Recorded as the
    provider reported it — `role` is the agent name, so `by_role` reads as
    by-agent and a wave's cost is the sum of its lens rows.

    Idempotent per call, keyed by `request_meta.call_key` — the same relative
    path `_write_artifacts` filed that call's `.usage.json` under
    (`call_artifact_key`). This matters because the caller now runs this from a
    `finally`: a wave that fails partway is retried from scratch on resume,
    which reruns every agent in the wave, and without a key the calls that
    already reached the ledger during the failed attempt would be billed again
    when the retry's report is recorded.

    Reads the ledger once up front and writes it once at the end, rather than
    the read-append-write-per-call `project.append_usage` used to do — a run of
    eighty calls no longer re-prices the whole file eighty times over.
    """
    from storyatom.usage.calculator import build_usage_report, compact_usage_summary
    from storyatom.usage.calculator import ledger_call_from_usage
    from storyatom.waves._runner_llm import call_artifact_key

    existing = project.read_json(P.USAGE) if project.exists(P.USAGE) else {}
    calls = list(existing.get("calls") or [])
    seen = {
        meta.get("call_key")
        for c in calls
        if isinstance(c.get("request_meta"), dict)
        for meta in (c["request_meta"],)
        if meta.get("call_key")
    }

    added = False
    for wave in report.waves:
        for agent in wave.agents:
            for call in agent.calls:
                key = call_artifact_key(
                    call.wave, agent.agent, agent.scope or None, call.target
                )
                if key in seen:
                    continue
                usage = dict(call.usage or {})
                usage["agent"] = usage.get("agent") or agent.agent
                usage["wave"] = usage.get("wave") or call.wave
                usage["target"] = call.target
                usage["priming"] = call.priming
                usage["prefix_hash"] = usage.get("prefix_hash") or call.prefix_hash
                entry = ledger_call_from_usage(usage)
                entry["request_meta"]["call_key"] = key
                calls.append(entry)
                seen.add(key)
                added = True

    if not added:
        # Nothing new: either the run made no calls, or every call it made was
        # already on the ledger from an earlier attempt. Either way the file on
        # disk already says everything this call would write.
        return
    doc = build_usage_report(calls)
    project.write_json(P.USAGE, doc)
    project.update_status(usage_summary=compact_usage_summary(doc))


def _update_status(
    project: SandboxProject, report: Any, *, waves: list[str], run_id: str
) -> None:
    from storyatom.waves.spec import WAVE_ORDER

    reached = report.waves[-1].wave if report.waves else ""
    done = WAVE_ORDER.index(reached) + 1 if reached in WAVE_ORDER else 0
    project.update_status(
        status="gated" if report.stopped_at else "completed",
        phase=reached,
        progress_pct=int(done * 100 / len(WAVE_ORDER)),
        # Hydration may restore the prior failed status after the attempt's
        # initial `running` write. A successful terminal transition must be
        # self-contained and clear that stale failure again.
        error="",
        run=run_id,
        waves=list(waves),
        stopped_at=report.stopped_at,
        problems=len(report.all_problems),
        # The count keeps its meaning and gains an address. A count on its own
        # is a number a reader cannot act on: 91 problems and nowhere to read
        # them is how a live failure turns into a second paid run.
        problems_detail=P.RUN_REPORT,
    )


def _update_status_failed(
    project: SandboxProject,
    report: Any,
    *,
    waves: list[str],
    run_id: str,
    error: BaseException,
) -> None:
    """What `_update_status` says about a run that raised.

    `phase` is the wave it died in rather than the last one it finished, because
    that is the wave whose artifacts a reader is about to open. `progress_pct`
    is left alone: a run that stopped part way through a wave has no honest
    percentage, and inventing one would be this layer judging how far it got.
    """
    reached = report.waves[-1].wave if report.waves else ""
    project.update_status(
        status="failed",
        phase=reached,
        error=f"{type(error).__name__}: {error}"[:1000],
        run=run_id,
        waves=list(waves),
        stopped_at="",
        problems=len(report.all_problems),
        problems_detail=P.RUN_REPORT,
    )


# --------------------------------------------------------------------------- #
# Check — what the agents actually wrote
# --------------------------------------------------------------------------- #

def cmd_check(cfg: Config, args: Any) -> int:
    """Observe this project's artifacts, record the observation, and print it.

    **It always returns zero, and it must keep doing so.** This is a recording
    instrument, not a gate. The unit tests prove the modules work; nothing proved
    the agents write correctly, and a live run over a real episode passed 496
    tests while producing a graph two thirds destroyed — 212 frames emitted and
    70 surviving, one agent's entire output silently rejected, every fault a
    shape failure sitting in artifacts nobody was reading.

    The moment this exits non-zero it becomes a thing to route around: a `|| true`
    in a script, a skipped step in CI, an argument about whether a finding counts.
    It is worth exactly as much as it is read, so it costs nothing to run and
    refuses nothing. A run that finished badly is not a run that failed here; it
    is a run with something to read.

    That is also why every failure inside it is caught. A diagnostic that can
    itself fail is the defect it was written to find, and a project with no
    artifacts, an unreadable record or a half-written record file all have the
    same right answer: say so on stderr, print what there is, return zero.
    """
    try:
        return _check(cfg, args)
    except Exception as exc:  # noqa: BLE001 - see the docstring: never a gate
        print(f"check could not complete: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 0


def _check(cfg: Config, args: Any) -> int:
    from storyatom.diagnose import record as diagnose_record
    from storyatom.diagnose import report as diagnose_report

    try:
        project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    except SandboxError as exc:
        print(exc, file=sys.stderr)
        return 0

    # `sandbox` is a path everywhere else in this codebase — `WaveRunner` takes
    # `sandbox=project.root`, and the artifacts `observe` reads sit under it — so
    # that is what it is handed here.
    sandbox = project.root

    if args.history:
        # Records nothing. `--history` is for reading the loop end to end, and an
        # observation written by the act of looking at the previous ones would
        # put a row in the table for having read the table.
        records = list(diagnose_record.history(sandbox))
        if args.json:
            print(
                json.dumps(
                    [diagnose_report.to_json(r) for r in records],
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(diagnose_report.render_history(records), end="")
        return 0

    # Read before writing. `--compare` wants the observation before this one, and
    # saving first would compare the new record against itself.
    earlier = diagnose_record.history(sandbox) if args.compare else []
    previous = earlier[-1] if earlier else None

    current = diagnose_record.observe(sandbox, run=_run_of(project))

    # A narrowed page is a way of LOOKING at the run, not another observation of
    # it. `--history` is the view that makes the tuning loop legible, and filling
    # it with a row per glance at one agent is exactly the noise that stops a
    # record being read — so the whole page records and a narrowed one does not.
    saved = (
        diagnose_record.save(current, sandbox)
        if not (args.agent or args.wave)
        else None
    )

    if args.json:
        print(diagnose_report.dumps(current, agent=args.agent, wave=args.wave))
        return 0

    print(diagnose_report.render(current, agent=args.agent, wave=args.wave), end="")
    if saved:
        print(f"\nrecorded  {saved}")
    else:
        print("\nnot recorded — a narrowed page is a read, not an observation.")

    if args.compare:
        print()
        if previous is None:
            print(
                "Nothing to compare against — this is the first observation of "
                "this project. Edit a role prompt, run again, and --compare will "
                "say what moved."
            )
        else:
            # `record.compare` makes the comparison; the report orders it. The two
            # records go with it because a Delta carries the findings and not the
            # counts, and emitted-against-accepted is the number the loop watches.
            print(
                diagnose_report.render_delta(
                    diagnose_record.compare(previous, current),
                    before=previous,
                    after=current,
                ),
                end="",
            )
    return 0


def cmd_eval(cfg: Config, args: Any) -> int:
    """Score every wave that left artifacts, and optionally fail on drift.

    Without `--assert` this always returns zero: a scorecard nobody reads is
    still worth writing, and a non-zero exit becomes a thing people route
    around. `--assert` is the test surface for a live sandbox.
    """
    from storyatom.eval.wave import (
        compare_scores,
        load_scores,
        render_drift,
        render_scores,
        save_scores,
        score_sandbox,
    )

    try:
        project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    except SandboxError as exc:
        print(exc, file=sys.stderr)
        return 1 if args.assert_drift else 0

    previous = load_scores(project.root)
    try:
        current = score_sandbox(project.root)
    except Exception as exc:  # noqa: BLE001 - recording unless --assert
        print(f"eval could not complete: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1 if args.assert_drift else 0

    if args.wave:
        if args.wave not in current:
            print(f"eval: {args.wave!r} is not a pipeline wave", file=sys.stderr)
            return 1 if args.assert_drift else 0
        current = {args.wave: current[args.wave]}

    if not args.wave:
        save_scores(current, project.root)

    if args.json:
        print(json.dumps(
            {wave: score.to_dict() for wave, score in current.items()},
            ensure_ascii=False,
            indent=2,
        ))
    else:
        print(render_scores(current), end="")

    drifted = False
    if args.compare or args.assert_drift:
        print()
        if not previous:
            print(
                "Nothing to compare against — this is the first scorecard of "
                "this project. Run again after a prompt edit and --compare "
                "will say what moved."
            )
        else:
            rows = [
                compare_scores(previous[wave], score)
                for wave, score in current.items()
                if wave in previous
            ]
            print(render_drift(rows), end="")
            drifted = any(row.drifted for row in rows)

    if args.assert_drift and drifted:
        return 1
    return 0


def cmd_outline(cfg: Config, args: Any) -> int:
    """Serialize the wave-3.5 packet. `dlgx_` is preferred over `dlg_`."""
    from storyatom.package.outline import compile_outline, write_outline

    project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    store = _store(project)
    try:
        payload = compile_outline(store)
        path = write_outline(store, project.root, payload)
    finally:
        store.close()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload.get("text") or "", end="")
    print(f"#wrote\t{path}", file=sys.stderr)
    return 0


def cmd_scripts(cfg: Config, args: Any) -> int:
    """Serialize the wave-7 packet. Frames under scenes; `dlgx_` preferred."""
    from storyatom.package.scripts import compile_scripts, write_scripts

    project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    store = _store(project)
    try:
        payload = compile_scripts(store)
        path = write_scripts(store, project.root, payload)
    finally:
        store.close()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload.get("text") or "", end="")
    print(f"#wrote\t{path}", file=sys.stderr)
    return 0


def _run_of(project: SandboxProject) -> str:
    """The run this sandbox last recorded, so an observation is attributable.

    Read off `status.json` rather than minted here. A `check` invocation is not a
    run and giving it an id of its own would put a run in the history that never
    made a call.
    """
    if not project.exists(P.STATUS):
        return ""
    try:
        return str(project.read_json(P.STATUS).get("run") or "")
    except (OSError, json.JSONDecodeError, ValueError):
        return ""


# --------------------------------------------------------------------------- #
# Gates
# --------------------------------------------------------------------------- #

def cmd_gate(cfg: Config, args: Any) -> int:
    """Show the gate a wave wrote, or release it."""
    from storyatom.waves.gates import gate_path, open_gate, resume

    project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    path = gate_path(project.root, args.wave)

    if args.resume:
        store = _store(project)
        try:
            resume(store, args.wave, sandbox=project.root)
        except FileNotFoundError as e:
            print(e, file=sys.stderr)
            return 1
        finally:
            store.close()
        print(f"Released the wave-{args.wave} gate. The next run walks through it.")
        print(f"  python -m storyatom run --project {project.project_id}")
        return 0

    # The stored gate is what the person was actually shown, so it wins over a
    # fresh reading unless one is asked for. Two readings of a store that has
    # moved since would disagree, and the record is the one that matters.
    if path.is_file() and not args.refresh:
        if args.json:
            print(path.read_text(encoding="utf-8"))
            return 0
        markdown = path.with_suffix(".md")
        print(markdown.read_text(encoding="utf-8") if markdown.is_file()
              else path.read_text(encoding="utf-8"))
        return 0

    policy, _ = _policy(cfg, project, args)
    store = _store(project)
    try:
        payload = open_gate(store, args.wave, policy=policy, grid=_grid(project, required=False))
    finally:
        store.close()
    if args.json:
        print(json.dumps(payload.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(payload.render())
    return 0


# --------------------------------------------------------------------------- #
# Conversational editing
# --------------------------------------------------------------------------- #

def cmd_ask(cfg: Config, args: Any) -> int:
    """Resolve a sentence to a patch set, print it, write it down, apply nothing."""
    from storyatom.assistant import UNRESOLVED, AssistantSDK

    if args.value is not None and args.value_json is not None:
        print("--value and --value-json are two answers to one question", file=sys.stderr)
        return 2
    after: Any = UNRESOLVED
    if args.value is not None:
        # Taken as the literal string it is. Guessing that "3" means the number
        # three is the mechanical layer deciding what somebody typed.
        after = args.value
    elif args.value_json is not None:
        try:
            after = json.loads(args.value_json)
        except json.JSONDecodeError as e:
            print(f"--value-json is not JSON: {e}", file=sys.stderr)
            return 2

    project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    policy, run_id = _policy(cfg, project, args)
    store = _store(project)
    try:
        sdk = AssistantSDK(store, grid=_grid(project, required=False), run=run_id)
        patch_set = sdk.propose(
            args.request, field=args.field, after=after, max_hops=args.hops
        )
        ask_id = _write_ask(project, patch_set)
    finally:
        store.close()

    print(patch_set.render())
    print()
    print(f"Proposed, and nothing was written. Patch set `{ask_id}`.")
    if patch_set.patches:
        print(
            f"  python -m storyatom apply --project {project.project_id} "
            f"--patchset {ask_id}"
        )
    return 0


def cmd_apply(cfg: Config, args: Any) -> int:
    """Write a patch set a person approved, lock what it wrote, mark what it reached."""
    import getpass

    from storyatom.assistant import AssistantSDK

    project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    rel = P.ask(args.patchset)
    if not project.exists(rel):
        print(f"No patch set `{args.patchset}` in {project.resolve(P.ASKS_DIR)}", file=sys.stderr)
        for name in _known_asks(project):
            print(f"  {name}", file=sys.stderr)
        return 1

    approved_by = args.by or getpass.getuser()
    _, run_id = _policy(cfg, project, args)
    store = _store(project)
    try:
        patch_set = _read_ask(project.read_json(rel))
        sdk = AssistantSDK(store, grid=_grid(project, required=False), run=run_id)
        try:
            written = sdk.apply(patch_set, approved_by=approved_by)
        except ValueError as e:
            print(e, file=sys.stderr)
            print(
                "Re-ask with --value or --value-json. A proposal resolves the node and "
                "the field; the value is yours to say.",
                file=sys.stderr,
            )
            return 2
        stale = [node.cid for node in store.nodes() if node.stale]
    finally:
        store.close()

    # The lock rows are printed beside the edits rather than filtered out. A
    # human edit that is not locked does not survive the next run of its wave,
    # so the lock is half of what `apply` did and hiding it would make the
    # audit trail read as shorter than it is.
    print(f"Applied {args.patchset}, approved by {approved_by}.")
    for patch in written:
        print(
            f"  {patch.kind:<7} {patch.node_cid}.{patch.field}  "
            f"{patch.before!r} -> {patch.after!r}"
        )
    print("  every field written is now locked and survives a re-run of its wave")
    print(f"  {len(stale)} node(s) marked stale — marked, not re-run")
    return 0


def _write_ask(project: SandboxProject, patch_set: Any) -> str:
    ask_id = _next_ask_id(project)
    project.write_json(
        P.ask(ask_id),
        {
            "id": ask_id,
            "request": patch_set.request,
            "patches": [_dump_patch(p) for p in patch_set.patches],
            "alternatives": [_dump_patch(p) for p in patch_set.alternatives],
            "blast_radius": [
                {
                    "cid": i.cid,
                    "hops": i.hops,
                    "edge_type": i.edge_type,
                    "verdict": i.verdict,
                }
                for i in patch_set.blast_radius
            ],
            "recommendation": patch_set.recommendation,
        },
    )
    return ask_id


def _next_ask_id(project: SandboxProject) -> str:
    directory = project.resolve(P.ASKS_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    n = 1
    while (directory / f"ask_{n:04d}.json").exists():
        n += 1
    return f"ask_{n:04d}"


def _known_asks(project: SandboxProject) -> list[str]:
    directory = project.resolve(P.ASKS_DIR)
    if not directory.is_dir():
        return []
    return sorted(path.stem for path in directory.glob("*.json"))


def _dump_patch(patch: Any) -> dict:
    """One proposed patch as JSON.

    The two sentinels travel as flags rather than as magic values. `None` cannot
    stand in for either — an agent may legitimately have stored `null`, and a
    proposal whose value was never stated has to stay distinguishable from one
    whose value is null or the whole point of `apply`'s refusal is lost.
    """
    from storyatom.assistant import ABSENT, UNRESOLVED

    out: dict[str, Any] = {
        "cid": patch.cid,
        "field": patch.field,
        "why": patch.why,
        # Identity is (project, cid, scope).  Dropping scope while persisting an
        # ask made the reviewed proposal impossible to apply in multi-medium
        # projects: apply looked for the node at scope=None and failed after the
        # UI had already shown the exact scoped target.
        "scope": patch.scope,
    }
    if patch.before is ABSENT:
        out["before_absent"] = True
    else:
        out["before"] = patch.before
    if patch.after is UNRESOLVED:
        out["after_unresolved"] = True
    else:
        out["after"] = patch.after
    return out


def _read_ask(stored: dict) -> Any:
    from storyatom.assistant import ABSENT, UNRESOLVED, PatchSet, ProposedPatch
    from storyatom.store.query import Impact

    def patch(row: dict) -> Any:
        return ProposedPatch(
            cid=row["cid"],
            field=row["field"],
            before=ABSENT if row.get("before_absent") else row.get("before"),
            after=UNRESOLVED if row.get("after_unresolved") else row.get("after"),
            why=row.get("why", ""),
            scope=row.get("scope"),
        )

    return PatchSet(
        request=stored.get("request", ""),
        patches=[patch(row) for row in stored.get("patches") or []],
        alternatives=[patch(row) for row in stored.get("alternatives") or []],
        blast_radius=[
            Impact(
                cid=row["cid"],
                hops=row["hops"],
                edge_type=row["edge_type"],
                verdict=row["verdict"],
            )
            for row in stored.get("blast_radius") or []
        ],
        recommendation=stored.get("recommendation", ""),
    )


# --------------------------------------------------------------------------- #
# Wave 8 and the projections
# --------------------------------------------------------------------------- #

def cmd_map(cfg: Config, args: Any) -> int:
    """Render the document map. Read-only — editing a page does not flow back."""
    from storyatom.package.render import write_map

    project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    store = _store(project)
    try:
        count = write_map(store, project.root)
    finally:
        store.close()
    print(f"{count} pages -> {project.resolve(P.MAP_DIR)}")
    return 0


def cmd_package(cfg: Config, args: Any) -> int:
    """Wave 8. Four writers over the store, no calls."""
    project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    policy, _ = _policy(cfg, project, args)
    store = _store(project)
    try:
        _package(
            project, store, policy, _grid(project, required=False),
            scope=getattr(args, "scope", None),
        )
        project.update_status(status="completed", phase="8", progress_pct=100)
    finally:
        store.close()
    return 0


def cmd_revision(cfg: Config, args: Any) -> int:
    """Print a read-only fingerprint of the exact compiled package contract."""
    """Read current authored truth and print its generation contract identity."""
    from storyatom.package.handoff import current_authoring_revision

    project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    scope = getattr(args, "scope", None)
    store = _store(project)
    try:
        revision = current_authoring_revision(store, scope=scope)
    finally:
        store.close()
    payload = {
        "format": "storyatom.package_fingerprint.v1",
        "project_id": project.project_id,
        "scope": scope,
        "package_fingerprint": revision,
    }
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        print(revision)
    return 0


def _package(
    project: SandboxProject, store: Any, policy: Any, grid: Any, *, scope: str | None = None
) -> None:
    """Wave 8 writers for the requested scope **and** every medium branch present.

    One project can hold film, comic and trailer containers together (waves 1–2.5
    are shared). Packaging only the run's scope would leave sibling mediums
    without a PDF. So each medium that has containers gets its own
    `project_wiki.{scope}.pdf` with that form's cut layout (scenes / pages /
    trailer cuts). An unscoped package still writes the combined book first.
    """
    from storyatom.graph.spine import scopes_with_containers
    from storyatom.package.render import (
        MAP_DIR,
        WikiPdfUnavailable,
        scoped_path,
        write_graph,
        write_map,
        write_report,
        write_wiki,
    )
    from storyatom.package.media import assemble
    from storyatom.package.scoped import scoped

    targets: list[str | None] = []
    if scope is None:
        targets.append(None)
    else:
        targets.append(scope)
    for medium in scopes_with_containers(store):
        if medium and medium not in targets:
            targets.append(medium)

    for target in targets:
        view = scoped(store, target)
        # Package leaves are deterministic delivery artifacts and the explicit
        # Wave-8 exception to authoring-store writes.  Keep this mutation at the
        # package command boundary; ``write_graph`` itself is a read-only graph
        # projection and must never make a render change authored truth.
        assemble(view)
        graph = write_graph(view, project.root, scope=target)
        pages = write_map(view, project.root, scope=target)
        try:
            wiki: str | None = str(write_wiki(view, project.root, scope=target))
        except WikiPdfUnavailable as exc:
            # PDF is a view; graph/map/report still ship. Do not fail the run.
            wiki = None
            wiki_skip = str(exc)
        else:
            wiki_skip = ""
        report = write_report(
            view,
            project.root,
            gate=_report_for_package(view, grid, policy),
            policy=policy,
            scope=target,
        )
        label = target if target else "all media"
        print(f"Packaged {project.project_id} — {label}")
        print(f"  graph:  {graph}")
        print(f"  map:    {pages} pages under {project.resolve(scoped_path(MAP_DIR, target))}")
        if wiki is None:
            print(f"  wiki:   skipped ({wiki_skip})")
        else:
            print(f"  wiki:   {wiki}")
        print(f"  report: {report}")


def _report_for_package(store: Any, grid: Any, policy: Any) -> Any:
    """The cross-reading, for `REPORT.md`. No LLM — six hunts over the store.

    Degraded rather than fatal, and it says which: a package that refuses to
    write because one section could not be produced costs the other three.
    """
    if grid is None:
        return (
            "_(no cross-reading: the normalized source is not in this sandbox, and "
            "every hunt reads it)_"
        )
    try:
        from storyatom.assistant.gate_report import gate_report

        return gate_report(store, grid, policy=policy)
    except Exception as exc:  # noqa: BLE001 - the other three sections still stand
        return f"_(no cross-reading: it raised {type(exc).__name__}: {exc})_"


# --------------------------------------------------------------------------- #
# Status
# --------------------------------------------------------------------------- #

def cmd_status(cfg: Config, args: Any) -> int:
    project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    status = project.read_json(P.STATUS) if project.exists(P.STATUS) else {}
    print(json.dumps(status, indent=2))

    if project.exists(P.STORE_DB):
        store = _store(project)
        try:
            nodes = store.nodes()
            by_type: dict[str, int] = {}
            for node in nodes:
                by_type[node.type] = by_type.get(node.type, 0) + 1
            print()
            print(f"Store: {len(nodes)} current nodes, {len(store.edges())} edges")
            for name in sorted(by_type):
                print(f"  {name:<12} {by_type[name]:>5}")
            stale = [node for node in nodes if node.stale]
            locked = [(n.cid, f) for n in nodes for f in n.locked]
            print(f"  stale        {len(stale):>5}")
            print(f"  locked       {len(locked):>5} field(s) a person owns")
        finally:
            store.close()
    else:
        print()
        print("Store: not created yet — no wave has written to this project.")

    gates = sorted((project.root / P.GATES_DIR).glob("*.json")) if (
        project.root / P.GATES_DIR
    ).is_dir() else []
    print()
    print(f"Gates: {len(gates)}")
    for path in gates:
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            print(f"  {path.stem:<6} (unreadable)")
            continue
        print(
            f"  {path.stem:<6} {'released' if stored.get('resumed') else 'OPEN'} · "
            f"{len(stored.get('dangling') or [])} dangling · "
            f"{len(stored.get('unclaimed') or [])} unclaimed"
        )

    _print_problem_summary(project)
    return 0


def _print_problem_summary(project: SandboxProject) -> None:
    """Which agents recorded problems, and where the sentences are.

    A count and no address is what `status.json` used to be on its own. This is
    the address, plus enough shape to know whether to open the file: one agent
    with thirty-nine problems and eleven with none is a different run from
    twelve agents with three each.
    """
    path = project.root / P.RUN_REPORT
    print()
    if not path.is_file():
        print(f"Problems: no {P.RUN_REPORT} — no wave has run in this sandbox yet.")
        return
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        print(f"Problems: {P.RUN_REPORT} could not be read back: {exc}")
        return
    print(f"Problems: {document.get('problem_count', 0)} · detail in {P.RUN_REPORT}")
    for wave in document.get("waves") or []:
        for agent in wave.get("agents") or []:
            count = len(agent.get("problems") or [])
            if count:
                print(f"  wave {wave.get('wave'):<4} {agent.get('agent'):<24} {count:>4}")


# --------------------------------------------------------------------------- #
# Usage — carried over from v1, unchanged in behaviour
# --------------------------------------------------------------------------- #

def _rebuild_usage_from_artifacts(project: SandboxProject) -> tuple[dict[str, Any], int]:
    """A usage ledger built from the per-call artifacts a run left on disk.

    `usage.json` is a ledger appended to as a run goes; the per-call
    `<slug>.usage.json` beside each call's prompt and output is the audit trail
    it is built from (`storyatom/waves/_runner_llm.py`'s module docstring,
    behaviour 6), and it is written for every call whether or not the run that
    made it ever reached the point of recording an invoice line — a run that
    raised before this module's fix existed, a `usage.json` deleted or
    hand-edited, a sandbox copied without it. Walked directly rather than
    through a single `SandboxProject` read, because there is no bound on how
    many `agents/wave_*/<agent>[/<scope>]/*.usage.json` files a run can leave.

    Returns the rebuilt report and how many artifacts it was built from, so the
    caller can say so rather than silently presenting a rebuilt number as if it
    had been there all along.
    """
    from storyatom.usage.calculator import build_usage_report, ledger_call_from_usage

    calls: list[dict[str, Any]] = []
    root = project.resolve(P.AGENTS_DIR)
    if root.is_dir():
        for path in sorted(root.glob("wave_*/**/*.usage.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(record, dict):
                continue
            entry = ledger_call_from_usage(record)
            entry["request_meta"]["call_key"] = path.relative_to(project.root).as_posix()
            calls.append(entry)
    return build_usage_report(calls), len(calls)


def cmd_usage(cfg: Config, args: Any) -> int:
    from storyatom.usage.calculator import format_usage_summary, format_wave_agent_table

    project = SandboxProject.open(cfg.sandbox_root, args.project_id)
    if args.recompute or not project.exists(P.USAGE):
        report = project.recompute_usage()
    else:
        report = project.read_json(P.USAGE)
        # ensure invoice-capable report (v4) or rebuild
        if report.get("format") not in (
            "storyatom.usage/v4",
            "storyatom.usage/v3",
            "storyatom.usage/v2",
        ):
            report = project.recompute_usage()
        elif "invoice" not in report or report.get("format") != "storyatom.usage/v4":
            # Older usage.json without invoice lines — rebuild from stored calls
            report = project.recompute_usage()
        elif "by_wave_agent" not in report:
            # A v4 file written before the wave rollups existed. Every call is
            # still on it, so rebuilding costs nothing and reprinting a table
            # with no rows would read as a run that cost nothing per wave.
            report = project.recompute_usage()

    if not (report.get("calls") or []):
        # `recompute_usage` above only ever rebuilds from `usage.json`'s own
        # stored `calls` — so a run that stopped before its calls reached the
        # ledger (see `_record_usage`) still reads as zero after a recompute.
        # The per-call artifacts on disk are the audit trail that survives
        # that; fall back to them rather than reporting a run that cost
        # nothing when the artifacts say otherwise.
        artifact_report, artifact_count = _rebuild_usage_from_artifacts(project)
        if artifact_count:
            from storyatom.usage.calculator import compact_usage_summary

            report = artifact_report
            project.write_json(P.USAGE, report)
            project.update_status(usage_summary=compact_usage_summary(report))
            print(
                f"usage.json had no calls; rebuilt from {artifact_count} "
                "per-call artifacts (agents/wave_*/**/*.usage.json)"
            )
            print()

    if getattr(args, "by_wave", False):
        print("\n".join(format_wave_agent_table(report)))
        return 0

    totals = report.get("totals") or {}
    inv = report.get("invoice") or {}
    cur = totals.get("currency", "USD")
    grand = float(inv.get("grand_total_usd") or totals.get("total_cost_usd") or 0)
    print(f"Project {project.project_id}")
    print(
        f"INVOICE TOTAL  ${grand:.6f} {cur}  ·  "
        f"{int(totals.get('total_tokens') or 0):,} tokens  ·  "
        f"{int(totals.get('calls') or 0)} calls  ·  "
        f"{int(inv.get('line_count') or 0)} line items"
    )
    print(
        f"             input  {int(totals.get('input_tokens') or 0):,} tok "
        f"(${float(totals.get('input_cost_usd') or 0):.6f})  ·  "
        f"output {int(totals.get('output_tokens') or 0):,} tok "
        f"(${float(totals.get('output_cost_usd') or 0):.6f})"
    )
    print()
    print("Invoice items (SKU totals)")
    print(
        f"  {'SKU':<48} {'QTY':>12} {'UNIT':>12} {'AMOUNT_$':>12}"
    )
    sku_rows = inv.get("sku_totals") or list((inv.get("by_sku") or {}).values())
    if not sku_rows:
        print("  (none)")
    else:
        for r in sku_rows:
            unit = str(r.get("unit") or "tokens")
            qty = r.get("quantity") or 0
            qty_s = f"{int(qty):,}" if unit == "tokens" else f"{qty:g}"
            print(
                f"  {str(r.get('sku') or '')[:48]:<48} {qty_s:>12} {unit:>12} "
                f"{float(r.get('amount_usd') or 0):>12.6f}"
            )
        print(f"  {'':<48} {'':>12} {'TOTAL':>12} {grand:>12.6f}")
    print()
    print("By model")
    print(
        f"  {'MODEL':<28} {'CALLS':>5} {'IN_TOK':>10} {'IN_$':>10} "
        f"{'OUT_TOK':>10} {'OUT_$':>10} {'TOTAL_$':>10}"
    )
    for name, b in (report.get("by_model") or {}).items():
        print(
            f"  {name:<28} {int(b.get('calls') or 0):>5} "
            f"{int(b.get('input_tokens') or 0):>10,} "
            f"{float(b.get('input_cost_usd') or 0):>10.6f} "
            f"{int(b.get('output_tokens') or 0):>10,} "
            f"{float(b.get('output_cost_usd') or 0):>10.6f} "
            f"{float(b.get('total_cost_usd') or 0):>10.6f}"
        )
    if not (report.get("by_model") or {}):
        print("  (none)")
    print()
    print("By provider")
    for name, b in (report.get("by_provider") or {}).items():
        print(
            f"  {name:<28} {int(b.get('calls') or 0):>5} "
            f"{int(b.get('input_tokens') or 0):>10,} "
            f"{float(b.get('input_cost_usd') or 0):>10.6f} "
            f"{int(b.get('output_tokens') or 0):>10,} "
            f"{float(b.get('output_cost_usd') or 0):>10.6f} "
            f"{float(b.get('total_cost_usd') or 0):>10.6f}"
        )
    print()
    print("\n".join(format_wave_agent_table(report)))
    print()
    # Markdown-style summary (REPORT parity)
    print("\n".join(format_usage_summary(report)))
    if getattr(args, "json", False):
        print()
        print(json.dumps(report, indent=2))
    return 0


# --------------------------------------------------------------------------- #
# Serve
# --------------------------------------------------------------------------- #

def cmd_serve(cfg: Config, args: Any) -> int:
    import uvicorn

    from storyatom.serve import create_app

    host = args.host or cfg.host
    port = args.port or cfg.port
    uvicorn.run(create_app(cfg), host=host, port=port)
    return 0


# --------------------------------------------------------------------------- #
# Shared plumbing
# --------------------------------------------------------------------------- #

def _resolve_policy(
    cfg: Config,
    project: SandboxProject,
    *,
    freedom: str | None = None,
    scope: str | None = None,
    frame_budget: int | None = None,
    expand_prompt: bool | None = None,
    consumer: str = "storyatom",
) -> tuple[Any, str]:
    """The run's resolved freedom x scope x budget, and the id it writes under.

    Freedom and scope are read off the project's own status first, because they
    were chosen at intake and a run that silently took the config default would
    author a comic as a feature. A flag overrides; config is the last resort.

    **The frame budget walks the same ladder, and it belongs to the RUN.** That
    is the whole reason it is resolved here rather than being read once at
    intake: waves 1–2.5 are scope-independent and a project holds every medium
    over one shared spine, so `scripts/run_scopes.py` cuts one story four ways
    from one intake. A budget declared once for the project would hand the
    trailer the feature's number, and a comic and a feature of the same story
    plainly do not want the same count of pictures. So `--frame-budget` on the
    invocation is the answer; the value recorded at intake is this project's
    default for the invocations that name none; config is the last resort. A run
    that names none of the three has no budget and behaves exactly as it did
    before the knob existed.

    The run id is minted per invocation rather than stored, so two runs over one
    project are two runs in `patches` and in every node's `run` column. Reusing
    one would make a re-run indistinguishable from the run it replaced.
    """
    from storyatom import canon
    from storyatom.policy import resolve_policy

    status = project.read_json(P.STATUS) if project.exists(P.STATUS) else {}
    resolved_freedom = freedom or status.get("creative_freedom") or cfg.creative_freedom
    resolved_scope = scope or status.get("scope") or cfg.scope
    # `is not None` and not truthiness: `--frame-budget 0` is a person saying
    # "run this cut with no budget", and it has to beat the project's default
    # rather than fall through to it.
    if frame_budget is not None:
        resolved_budget: Any = frame_budget
    elif status.get("frame_budget") is not None:
        resolved_budget = status.get("frame_budget")
    else:
        resolved_budget = cfg.frame_budget
    if expand_prompt is None:
        resolved_expand = bool(status.get("expand_prompt"))
    else:
        resolved_expand = bool(expand_prompt)
    run_id = canon.new_guid()
    resolver = resolve_policy
    if status.get('story_profile') is not None:
        from storyatom.contracts.semantic_profile import FORMAT, resolve_semantic_policy
        if status['story_profile'] != FORMAT or status.get('output_contract') != 'single_complete_output':
            raise ValueError('Unsupported saved semantic profile')
        if (resolved_freedom != status.get('creative_freedom') or resolved_scope != status.get('scope')
                or resolved_expand != status.get('expand_prompt') or resolved_budget != status.get('frame_budget')):
            raise ValueError('Saved semantic-only policy cannot be overridden')
        resolver = resolve_semantic_policy
    return (
        resolver(
            resolved_freedom,
            resolved_scope,
            project=project.project_id,
            run=run_id,
            frame_budget=resolved_budget,
            expand_prompt=resolved_expand,
            consumer=consumer,
        ),
        run_id,
    )


def _policy(cfg: Config, project: SandboxProject, args: Any) -> tuple[Any, str]:
    """`_resolve_policy` for a command that carries argparse's namespace."""
    return _resolve_policy(
        cfg,
        project,
        freedom=getattr(args, "freedom", None),
        scope=getattr(args, "scope", None),
        frame_budget=getattr(args, "frame_budget", None),
        expand_prompt=getattr(args, "expand_prompt", None) if hasattr(args, "expand_prompt") and args.expand_prompt else None,
        consumer=getattr(args, "consumer", "storyatom"),
    )


def _store(project: SandboxProject) -> Any:
    from storyatom.store.db import Store

    return Store.open(project.root, project.project_id)


def _grid(project: SandboxProject, *, required: bool = True) -> Any:
    """The normalized source, or None where a command can proceed without it.

    Never fabricated. A command that reads coverage without a grid reports that
    it could not read coverage — an empty answer there is indistinguishable from
    complete coverage, which is the worst shape a missing input can take.
    """
    from storyatom.intake.multi import load_grid

    if not project.exists(P.SOURCE_GRID_JSON):
        if required:
            raise SandboxError(
                f"{project.project_id} has no {P.SOURCE_GRID_JSON}. Run `intake` first."
            )
        return None
    return load_grid(project)


def _prompts(cfg: Config) -> Any:
    from storyatom.agents.roles import PromptSet

    return PromptSet(prompts_dir=cfg.prompts_dir)


if __name__ == "__main__":
    raise SystemExit(main())
