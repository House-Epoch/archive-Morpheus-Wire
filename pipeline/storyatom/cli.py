"""Thin CLI for the Story Atom execution spine.

Runs one wire stage against a project directory and leaves Story Atom's
``graph/project_graph*.json`` package as the authored graph. Morpheus render
state is deliberately separate in ``graph/production_state.json``::

    py -3 -m pipeline.storyatom --project-dir <dir> --stage 1
    py -3 -m pipeline.storyatom --project-dir <dir> --stage 3 --package-wiki
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from pipeline.project_runtime_config import read_onboarding_config
from pipeline.storyatom.adapter import (
    DEFAULT_TIMEOUT_SECONDS,
    StoryAtomEngine,
    StoryAtomError,
    StoryAtomStageError,
    SubprocessStoryAtomEngine,
    execution_frontier_plan_waves,
    execution_frontier_waves,
    package_wiki,
    run_stage1,
    run_stage3,
    run_stage4,
    run_stage_video,
    sandbox_root,
    storyatom_project_id,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pipeline.storyatom",
        description="Run the vendored story-atom stages against one wire project",
    )
    parser.add_argument("--project-dir", required=True, type=Path)
    parser.add_argument("--stage", required=True, type=int, choices=(1, 3, 4, 5))
    parser.add_argument(
        "--engine",
        choices=("subprocess", "fixture"),
        default="subprocess",
        help="subprocess spawns the vendored CLI; fixture copies the deterministic sandbox",
    )
    parser.add_argument("--package-wiki", action="store_true")
    parser.add_argument(
        "--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS,
        help="subprocess timeout in seconds",
    )
    return parser.parse_args(argv)


def _build_engine(args: argparse.Namespace) -> StoryAtomEngine:
    if args.engine == "fixture":
        from pipeline.storyatom.testing import FixtureStoryAtomEngine

        return FixtureStoryAtomEngine()
    return SubprocessStoryAtomEngine(timeout_seconds=args.timeout)


def current_failure_detail(result, started_at: datetime) -> str:
    """Forward the current vendor failure, never a stale prior status or usage log."""
    try:
        status = json.loads((result.sandbox_dir / 'status.json').read_text(encoding='utf-8'))
        if not isinstance(status, dict):
            return ''
        updated = datetime.fromisoformat(str(status.get('updated_at', '')).replace('Z', '+00:00'))
        if (status.get('status') == 'failed' and status.get('project_id') == result.project_id
                and status.get('waves') == list(result.phases) and updated >= started_at):
            return str(status.get('error') or '').strip()
    except (OSError, ValueError, TypeError):
        pass
    return ''


def main(argv: list[str] | None = None) -> int:
    started_at = datetime.now(timezone.utc)
    args = parse_args(argv)
    project_dir = args.project_dir.resolve()
    engine = _build_engine(args)
    payload: dict[str, object] = {
        "ok": False,
        "stage": args.stage,
        "engine": args.engine,
        "projectDir": str(project_dir),
    }
    project_id = ""
    usage_before: set[str] = set()
    video_migration_armed = False
    try:
        config = read_onboarding_config(project_dir)
        project_id = storyatom_project_id(project_dir, config)
        from pipeline.storyatom.observability import usage_call_identities

        usage_before = usage_call_identities(project_dir, project_id=project_id)
        payload["projectId"] = project_id
        payload["sandboxDir"] = str(sandbox_root(project_dir) / project_id)

        if args.stage == 1:
            result = run_stage1(project_dir, engine)
        elif args.stage == 3:
            result = run_stage3(project_dir, engine)
        elif args.stage == 4:
            result = run_stage4(project_dir, engine)
        else:
            # The opt-in legacy video-plan migration is deliberately executed
            # inside the ordinary video_generation worker, never the web request.
            # Durable migration state, rather than "how many leaves changed in
            # this attempt", decides whether a failed run still owes a retry.
            from pipeline.storyatom.video_plan_migration import (
                complete_video_plan_update_for_worker,
                ensure_native_video_planning_contract,
                prepare_video_plan_update_for_worker,
                video_plan_update_status,
            )

            ensure_native_video_planning_contract(project_dir)
            video_migration_armed = bool(
                video_plan_update_status(project_dir).get("inProgress")
            )
            try:
                reset_count = prepare_video_plan_update_for_worker(project_dir)
            except RuntimeError as exc:
                # The migration marker remains durable, so the outer error path
                # can correctly advertise PendingRetry even when Wave 9 was
                # already cleared on a previous attempt and reset_count is zero.
                video_migration_armed = bool(
                    video_plan_update_status(project_dir).get("inProgress")
                )
                raise StoryAtomStageError(str(exc)) from exc
            payload["videoPlanMigrationResetLeaves"] = reset_count
            result = run_stage_video(project_dir, engine)
            if result.ok:
                migrated = complete_video_plan_update_for_worker(project_dir)
                payload["videoPlanMigrationCompleted"] = migrated
                video_migration_armed = bool(
                    video_plan_update_status(project_dir).get("inProgress")
                )
            elif video_migration_armed:
                payload["videoPlanMigrationPendingRetry"] = True
        payload.update(
            {
                "returncode": result.returncode,
                "phases": list(result.phases),
                "stdoutTail": result.stdout_tail,
                "stderrTail": result.stderr_tail,
            }
        )
        if not result.ok:
            print(json.dumps(payload, indent=2))
            detail = current_failure_detail(result, started_at)
            if detail:
                print('ERROR: ' + detail, file=sys.stderr)
            # Preserve the vendor's terminal-class contract across this wrapper.
            # Collapsing authoring (2), revision (75), or watchdog (124) into 1
            # made the worker report an unknown failure and lose recovery intent.
            return result.returncode if result.returncode in {2, 75, 124} else 1

        sandbox_dir = result.sandbox_dir
        graph_candidates = [
            sandbox_dir / "graph" / "project_graph.json",
            *sorted((sandbox_dir / "graph").glob("project_graph.*.json")),
        ]
        graph_path = next((path for path in graph_candidates if path.is_file()), None)
        if graph_path is None:
            raise StoryAtomStageError(
                f"Story Atom stage {args.stage} completed without a packaged project graph "
                f"under {sandbox_dir / 'graph'}"
            )
        payload["graphPath"] = str(graph_path)
        payload["graphAuthority"] = "story_atom"

        if args.package_wiki:
            wiki_result = package_wiki(project_dir, engine)
            payload["wikiPdf"] = str(wiki_result.wiki_pdf) if wiki_result.wiki_pdf else ""
            if not wiki_result.ok:
                payload["error"] = "story-atom package failed"
                print(json.dumps(payload, indent=2))
                return 1
        payload["ok"] = True
        print(json.dumps(payload, indent=2))
        return 0
    except StoryAtomError as exc:
        payload["error"] = str(exc)
        if video_migration_armed:
            payload["videoPlanMigrationPendingRetry"] = True
        print(json.dumps(payload, indent=2), file=sys.stderr)
        return 2
    finally:
        # Native worker operations bypass EnsemblePipeline, so its historical
        # Story Atom observability hook never runs. Harvest the cumulative
        # usage file's invocation-local delta here on both success and failure:
        # a provider charge must not disappear merely because the authored
        # output contract rejected the call.
        if project_id:
            try:
                from pipeline.storyatom.observability import (
                    harvest_storyatom_usage,
                    usage_call_identities,
                )

                allowed_waves = None
                if args.stage == 1:
                    requested_waves = execution_frontier_waves(
                        sandbox_root(project_dir) / project_id,
                        expected_project_id=project_id,
                    )
                    allowed_waves = execution_frontier_plan_waves(
                        sandbox_root(project_dir) / project_id,
                        expected_project_id=project_id,
                    )
                    usage_after = usage_call_identities(
                        project_dir, project_id=project_id
                    )
                    has_new_provider_calls = bool(usage_after - usage_before)
                    if (requested_waves is None or allowed_waves is None) and has_new_provider_calls:
                        raise StoryAtomStageError(
                            "Story Atom stage 1 usage cannot be settled without a valid "
                            "execution-frontier receipt"
                        )
                    if requested_waves is None or allowed_waves is None:
                        # Intake can fail before paid wave dispatch and before a
                        # frontier exists. With no new provider calls there is
                        # nothing to authorize or settle.
                        allowed_waves = ()

                _calls, usage_summary = harvest_storyatom_usage(
                    project_dir,
                    stage=f"stage{args.stage}",
                    next_sequence=0,
                    project_id=project_id,
                    already_response_ids=usage_before,
                    allowed_waves=allowed_waves,
                )
                frontier_violations = usage_summary.get("frontierViolations") or []
                if frontier_violations:
                    raise StoryAtomStageError(
                        "Story Atom stage 1 produced provider calls outside its "
                        f"execution frontier ({len(frontier_violations)} violation(s))"
                    )
            except Exception as exc:  # noqa: BLE001, bare-except-ok - preserve result
                print(
                    f"{'error' if args.stage == 1 else 'warning'}: Story Atom usage "
                    f"settlement failed: {type(exc).__name__}: {exc}",
                    file=sys.stderr,
                )
                # A return from ``finally`` intentionally overrides any pending
                # success/failure return above. Settlement integrity is part of
                # the stage contract: the worker must never advance a gate when
                # its paid-call receipt is missing, malformed, or violated.
                if args.stage == 1:
                    return 2


__all__ = ["main", "parse_args"]
