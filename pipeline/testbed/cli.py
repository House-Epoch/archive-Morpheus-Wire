"""Terminal-only live/default and explicit smoke driver for graph-v5.

Every invocation writes an append-only event stream, command/result JSON,
stage artifact hashes, field inventories, validation checks, and a local PDF.
The driver never uses frontend routes and never relaxes production consent or
media-spend controls.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv


APP_DIR = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[2])).resolve()
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
if not os.getenv("MORPHEUSWIRE_TESTBED_DOTENV_LOADED"):
    # The terminal envelope deliberately reads exactly one dotenv file.  It
    # does not inherit the direct runner's historical .env.local override.
    load_dotenv(APP_DIR / ".env", override=False)
    os.environ["MORPHEUSWIRE_TESTBED_DOTENV_LOADED"] = "1"

from core.vendor_pins import vendor_status
from observability.api_call_logger import full_pipeline_observability_enabled
from pipeline.ensemble.runner import EnsemblePipeline, EnsembleRunResult
from pipeline.testbed.evidence import EvidenceRecorder, default_central_docs_dir, utc_now
from pipeline.testbed.envelope import (
    LeaseHeartbeat,
    LocalEnvelope,
    local_only_environment,
    remote_key_presence,
)
from pipeline.testbed.report import generate_pdf
from pipeline.testbed.progress import TerminalProgress
from pipeline.testbed.smoke import (
    SmokeStructuredClient,
    create_smoke_project,
    smoke_document_id,
)


MEDIA_OPERATIONS = ("references", "frames", "clips", "pages", "export")
PRESENCE_KEYS = (
    "XAI_API_KEY",
    "REPLICATE_API_TOKEN",
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "TEST_ACCOUNT_USER",
    "TEST_USER_PASSWORD",
)

SMOKE_SECRET_ENV_KEYS = (
    "XAI_API_KEY",
    "REPLICATE_API_TOKEN",
    "OPENAI_API_KEY",
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "MORPHEUSWIRE_SUPABASE_URL",
    "MORPHEUSWIRE_SUPABASE_ANON_KEY",
    "MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY",
    "DATABASE_URL",
    "REDIS_URL",
    "VALKEY_URL",
    "R2_ACCESS_KEY_ID",
    "R2_SECRET_ACCESS_KEY",
)


def _run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def _safe_run_id(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip()).strip("-.")
    if not cleaned:
        raise ValueError("run id must contain at least one safe character")
    return cleaned[:96]


def _error_evidence(exc: BaseException) -> dict[str, Any]:
    message = str(exc)
    encoded = message.encode("utf-8")
    return {
        "type": type(exc).__name__,
        "messageBytes": len(encoded),
        "messageSha256": hashlib.sha256(encoded).hexdigest(),
    }


class RecordedEnsemblePipeline(EnsemblePipeline):
    """Production runner with evidence capture around each canonical phase."""

    def __init__(self, *args: Any, recorder: EvidenceRecorder, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.testbed_recorder = recorder

    def _record(self, phase: int, operation: Callable[[], Any]) -> Any:
        context = self.testbed_recorder.start_stage(phase)
        try:
            result = operation()
        except BaseException as exc:
            self.testbed_recorder.fail_stage(context, exc)
            raise
        self.testbed_recorder.finish_stage(context)
        return result

    def phase0_freeze_sources(self):  # type: ignore[override]
        return self._record(0, super().phase0_freeze_sources)

    def phase1_outline(self):  # type: ignore[override]
        return self._record(1, super().phase1_outline)

    def phase2_entities_and_spatial(self):  # type: ignore[override]
        return self._record(2, super().phase2_entities_and_spatial)

    def phase3_beats_and_acts(self):  # type: ignore[override]
        return self._record(3, super().phase3_beats_and_acts)

    def phase4_frames(self, *args: Any, **kwargs: Any):  # type: ignore[override]
        return self._record(4, lambda: super(RecordedEnsemblePipeline, self).phase4_frames(*args, **kwargs))

    def phase5_scope_plan(self, *args: Any, **kwargs: Any):  # type: ignore[override]
        return self._record(5, lambda: super(RecordedEnsemblePipeline, self).phase5_scope_plan(*args, **kwargs))

    def _ensure_project_cover_at_frame_generation_start(self) -> None:
        if self.testbed_recorder.mode != "smoke":
            return super()._ensure_project_cover_at_frame_generation_start()
        from pipeline.project_cover import (
            write_project_cover_fallback,
            write_project_cover_meta,
            write_project_cover_summary,
        )

        payload = {
            "projectName": "Pipeline Testbed Smoke",
            "mediaStyle": "live_clear",
            "summary": "Deterministic terminal testbed cover artifact.",
            "tagline": "",
            "topEntities": [],
        }
        reports_dir = self.project_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        summary_path = write_project_cover_summary(self.project_dir, payload)
        cover_path = reports_dir / "project_cover.png"
        write_project_cover_fallback(self.project_dir, payload, cover_path)
        write_project_cover_meta(
            self.project_dir,
            payload,
            summary_path=summary_path,
            cover_prompt="",
            model="local/testbed-fallback-poster",
            status="fallback",
            error="isolated smoke lane",
        )


@contextlib.contextmanager
def _smoke_network_guard(enabled: bool):
    """Remove live credentials and fail any unexpected outbound socket use."""

    if not enabled:
        yield
        return
    saved = {key: os.environ[key] for key in SMOKE_SECRET_ENV_KEYS if key in os.environ}
    for key in SMOKE_SECRET_ENV_KEYS:
        os.environ.pop(key, None)
    original_connect = socket.socket.connect
    original_create_connection = socket.create_connection

    def blocked_connect(*_args: Any, **_kwargs: Any):
        raise RuntimeError("outbound network is forbidden in testbed smoke mode")

    socket.socket.connect = blocked_connect  # type: ignore[method-assign]
    socket.create_connection = blocked_connect  # type: ignore[assignment]
    try:
        yield
    finally:
        socket.socket.connect = original_connect  # type: ignore[method-assign]
        socket.create_connection = original_create_connection  # type: ignore[assignment]
        os.environ.update(saved)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Terminal-only Morpheus Wire graph-v5 testbed. Live provider execution is the "
            "default; use --smoke (or -smoke) for the isolated deterministic lane."
        )
    )
    parser.add_argument("--project-dir", type=Path, help="Existing local project (required live)")
    command = parser.add_mutually_exclusive_group()
    command.add_argument("--status", action="store_true", help="Show local envelope jobs and writer lease")
    command.add_argument("--doctor", action="store_true", help="Check the local-only CLI envelope")
    command.add_argument(
        "--approve-gate",
        choices=("outline", "entity", "references", "script", "timeline", "video"),
        help="Approve an existing graph checkpoint locally without running a phase",
    )
    parser.add_argument("-smoke", "--smoke", action="store_true", help="Run isolated no-network smoke fixtures")
    parser.add_argument("--from-phase", type=int, choices=range(0, 6), default=0)
    parser.add_argument("--through-phase", type=int, choices=range(0, 6), default=5)
    parser.add_argument("--model", default=os.getenv("MORPHEUSWIRE_GROK_MODEL", "grok-4.3"))
    parser.add_argument("--auto-approve", action="store_true", help="Approve test checkpoints between phases")
    parser.add_argument("--approval-actor", default="")
    parser.add_argument("--single-call-quality-check", action="store_true")
    parser.add_argument("--no-auto-curate", action="store_true")
    parser.add_argument("--multi-frame-r2v-verified", action="store_true")
    parser.add_argument("--confirm-media-spend", action="store_true")
    parser.add_argument(
        "--render",
        action="append",
        choices=MEDIA_OPERATIONS,
        default=[],
        help="Run a separately authorized media operation after authoring; repeat in order",
    )
    parser.add_argument("--run-id", default="")
    parser.add_argument(
        "--artifact-root",
        type=Path,
        help="Override run artifact root (smoke project is created beneath it)",
    )
    parser.add_argument(
        "--central-docs-dir",
        type=Path,
        help="Override CENTRAL_DOCS_DIR for the required content-free process log",
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress progress updates; keep final JSON")
    return parser.parse_args(argv)


def _validate_args(args: argparse.Namespace) -> None:
    if args.doctor:
        return
    if args.status or args.approve_gate:
        if args.project_dir is None:
            raise ValueError("this local envelope operation requires --project-dir")
        if args.smoke:
            raise ValueError("local envelope operations cannot be combined with --smoke")
        if args.approve_gate and not args.approval_actor.strip():
            raise ValueError("--approve-gate requires --approval-actor")
        return
    if args.through_phase < args.from_phase:
        raise ValueError("phase range must satisfy from-phase <= through-phase")
    if args.smoke:
        if args.project_dir is not None:
            raise ValueError("--smoke creates an isolated project; do not pass --project-dir")
        if args.from_phase != 0:
            raise ValueError("--smoke starts at Phase 0")
        if args.render:
            raise ValueError("--smoke never contacts media providers; --render is live-only")
    elif args.project_dir is None:
        raise ValueError("live mode is the default and requires --project-dir; otherwise select --smoke")


def _command_record(args: argparse.Namespace, *, mode: str, run_id: str) -> dict[str, Any]:
    return {
        "schemaVersion": 1,
        "driver": "python -m pipeline.testbed",
        "recordedAt": utc_now(),
        "runId": run_id,
        "mode": mode,
        "arguments": {
            "projectDir": str(args.project_dir.resolve()) if args.project_dir else "",
            "fromPhase": args.from_phase,
            "throughPhase": args.through_phase,
            "model": args.model,
            "autoApprove": bool(args.auto_approve or args.smoke),
            "approvalActor": args.approval_actor or ("terminal-smoke" if args.smoke else ""),
            "singleCallQualityCheck": args.single_call_quality_check,
            "autoCurate": not args.no_auto_curate,
            "multiFrameR2vVerified": args.multi_frame_r2v_verified,
            "confirmMediaSpend": args.confirm_media_spend,
            "renderOperations": list(args.render),
        },
        "environmentPresence": {key: bool(os.getenv(key)) for key in PRESENCE_KEYS},
        "secretValuesRecorded": False,
    }


def _result_record(result: EnsembleRunResult) -> dict[str, Any]:
    return {
        "projectDir": result.project_dir,
        "graphPath": result.graph_path,
        "graphHash": result.graph_hash,
        "ensembleReport": result.report_path,
        "artifactIndex": result.artifact_index_path,
        "completedPhases": list(result.completed_phases),
        "agentCallCount": len(result.agent_calls),
        "continuityIssueCount": len(result.continuity_issues),
        "phase5Blockers": list(result.phase5_blockers),
    }


def run_testbed(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    """Execute one terminal testbed run and return ``(exit_code, output)``."""

    _validate_args(args)
    run_id = _safe_run_id(args.run_id or _run_id())
    mode = "smoke" if args.smoke else "live"
    if args.smoke:
        root = (args.artifact_root or APP_DIR / ".test-artifacts" / "pipeline-testbed" / run_id).resolve()
        if root.exists():
            raise FileExistsError(f"smoke artifact root already exists: {root}")
        root.mkdir(parents=True)
        project_dir = create_smoke_project(root / "project", run_id=run_id).resolve()
        artifact_dir = project_dir / "reports" / "cli_runs" / run_id
        client = SmokeStructuredClient(smoke_document_id())
        include_content = True
    else:
        project_dir = args.project_dir.resolve()
        if not project_dir.is_dir():
            raise FileNotFoundError(f"project directory does not exist: {project_dir}")
        artifact_dir = (
            args.artifact_root.resolve()
            if args.artifact_root
            else project_dir / "reports" / "cli_runs" / run_id
        )
        client = None
        include_content = full_pipeline_observability_enabled()
    central_docs = (args.central_docs_dir or default_central_docs_dir()).resolve()
    progress = TerminalProgress(enabled=not args.quiet)
    command = _command_record(args, mode=mode, run_id=run_id)
    envelope = LocalEnvelope(project_dir)
    actor = args.approval_actor or (f"terminal-smoke:{run_id}" if args.smoke else "terminal-team-member")
    lease = envelope.acquire_writer(owner=actor)
    try:
        job_id = envelope.create_job(run_id=run_id, mode=mode, actor=actor, requested=command)
    except BaseException:
        envelope.release_writer(lease, status="failed")
        raise

    def publish_event(payload: dict[str, Any]) -> None:
        progress.event(payload)
        envelope.record_event(job_id, payload)

    try:
        recorder = EvidenceRecorder(
            project_dir=project_dir,
            artifact_dir=artifact_dir,
            run_id=run_id,
            mode=mode,
            command=command,
            include_content=include_content,
            central_docs_dir=central_docs,
            progress_callback=publish_event,
        )
    except BaseException as exc:
        failed = {"status": "failed", "error": _error_evidence(exc)}
        envelope.finish_job(job_id, status="failed", result=failed)
        envelope.release_writer(lease, status="failed")
        progress.close()
        raise
    pdf_path = artifact_dir / "pipeline_testbed_report.pdf"
    stdout_path = artifact_dir / "stdout.log"
    stderr_path = artifact_dir / "stderr.log"
    result_payload: dict[str, Any] = {
        "status": "running",
        "mode": mode,
        "runId": run_id,
        "projectDir": str(project_dir),
        "artifactDir": str(artifact_dir),
        "pdfReport": str(pdf_path),
        "localEnvelope": str(envelope.path),
        "localJobId": job_id,
        "writerFenceVersion": lease.fence_version,
        "remotePersistence": "disabled",
    }
    exit_code = 1
    runtime_keys = ("MORPHEUSWIRE_GROK_MODEL", "MORPHEUSWIRE_HONOR_PER_CALL_MODEL")
    if args.single_call_quality_check:
        runtime_keys += ("MORPHEUSWIRE_SINGLE_CALL_QC",)
    missing = object()
    saved_runtime_env: dict[str, object] = {
        key: os.environ.get(key, missing) for key in runtime_keys
    }
    heartbeat = LeaseHeartbeat(envelope, lease)
    heartbeat.__enter__()
    try:
        if mode == "live" and args.through_phase >= 1 and not os.getenv("XAI_API_KEY"):
            raise RuntimeError("live authoring requires the XAI_API_KEY environment key")
        os.environ["MORPHEUSWIRE_GROK_MODEL"] = str(args.model)
        os.environ["MORPHEUSWIRE_HONOR_PER_CALL_MODEL"] = "1"
        if args.single_call_quality_check:
            os.environ["MORPHEUSWIRE_SINGLE_CALL_QC"] = "1"
        with local_only_environment(), _smoke_network_guard(args.smoke):
            pipeline = RecordedEnsemblePipeline(
                project_dir,
                client=client,
                model=("deterministic-smoke-v1" if args.smoke else args.model),
                recorder=recorder,
            )
            result = pipeline.run(
                from_phase=args.from_phase,
                through_phase=args.through_phase,
                auto_approve=bool(args.auto_approve or args.smoke),
                approval_actor=args.approval_actor or (f"terminal-smoke:{run_id}" if args.smoke else ""),
                auto_curate_timeline=not args.no_auto_curate,
                multi_frame_r2v_verified=args.multi_frame_r2v_verified,
                confirm_media_spend=args.confirm_media_spend,
            )
        result_payload.update(_result_record(result))
        media_reports: list[dict[str, Any]] = []
        if args.render:
            from pipeline.ensemble.media_runtime import run_render_operation

            for operation in args.render:
                operation_context = recorder.start_media_operation(operation)
                try:
                    media_report = run_render_operation(
                        pipeline,
                        operation,
                        multi_frame_r2v_verified=args.multi_frame_r2v_verified,
                    ).to_dict()
                except BaseException as exc:
                    recorder.fail_media_operation(operation_context, exc)
                    raise
                recorder.finish_media_operation(operation_context, media_report)
                media_reports.append(media_report)
                if not media_report.get("complete"):
                    raise RuntimeError(f"media operation {operation} was incomplete")
        result_payload["mediaOperations"] = media_reports
        failed_stages = [stage.phase for stage in recorder.stages if stage.status != "passed"]
        failed_operations = [
            item["operation"] for item in recorder.operations if item.get("status") != "passed"
        ]
        result_payload["failedStages"] = failed_stages
        result_payload["failedMediaOperations"] = failed_operations
        result_payload["status"] = "passed" if not failed_stages and not failed_operations else "failed"
        exit_code = 0 if result_payload["status"] == "passed" else 1
    except BaseException as exc:  # noqa: bare-except-ok - persisted as content-free run evidence
        result_payload["status"] = "failed"
        result_payload["error"] = _error_evidence(exc)
        stderr_path.write_text(
            json.dumps(result_payload["error"], sort_keys=True) + "\n",
            encoding="utf-8",
        )
        recorder.event("run_failed", **result_payload["error"])
    finally:
        for key, value in saved_runtime_env.items():
            if value is missing:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)
    result_payload["finishedAt"] = utc_now()
    recorder.write_manifest(status=result_payload["status"], result=result_payload)
    try:
        pdf_summary = generate_pdf(recorder.manifest_path, pdf_path)
        result_payload["pdfSummary"] = pdf_summary
    except BaseException as report_exc:  # noqa: bare-except-ok - persisted as report failure evidence
        result_payload["status"] = "failed"
        result_payload["reportError"] = _error_evidence(report_exc)
        exit_code = 1
        recorder.event("report_failed", **result_payload["reportError"])
    recorder.event("run_finished", status=result_payload["status"], exitCode=exit_code)
    if heartbeat.lost:
        result_payload["status"] = "failed"
        result_payload["leaseError"] = "writer lease heartbeat was lost"
        exit_code = 1
    recorder.write_manifest(status=result_payload["status"], result=result_payload)
    stdout_path.write_text(json.dumps(result_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    envelope.finish_job(job_id, status=result_payload["status"], result=result_payload)
    heartbeat.__exit__(None, None, None)
    envelope.release_writer(lease, status="released" if exit_code == 0 else "failed")
    progress.close()
    return exit_code, result_payload


def envelope_status(args: argparse.Namespace) -> dict[str, Any]:
    _validate_args(args)
    project_dir = args.project_dir.resolve()
    if not project_dir.is_dir():
        raise FileNotFoundError(f"project directory does not exist: {project_dir}")
    return {"status": "ok", **LocalEnvelope(project_dir).status()}


def approve_gate(args: argparse.Namespace) -> dict[str, Any]:
    _validate_args(args)
    project_dir = args.project_dir.resolve()
    envelope = LocalEnvelope(project_dir)
    actor = args.approval_actor.strip()
    lease = envelope.acquire_writer(owner=actor)
    run_id = _safe_run_id(args.run_id or _run_id())
    command = _command_record(args, mode="local", run_id=run_id)
    job_id = envelope.create_job(
        run_id=run_id,
        mode="local",
        actor=actor,
        requested=command,
        operation=f"approve_gate:{args.approve_gate}",
    )
    payload: dict[str, Any]
    try:
        with local_only_environment():
            pipeline = EnsemblePipeline(project_dir, model=args.model)
            pipeline.load_existing()
            pipeline.approve_gate(args.approve_gate, actor)
            assert pipeline.graph is not None
            payload = {
                "status": "passed",
                "projectDir": str(project_dir),
                "approvedGate": args.approve_gate,
                "actor": actor,
                "graphHash": pipeline.graph.content_hash,
                "currentGate": pipeline.graph.project.current_gate,
                "localJobId": job_id,
                "remotePersistence": "disabled",
            }
            envelope.record_gate_action(
                gate=args.approve_gate,
                actor=actor,
                graph_hash=str(pipeline.graph.content_hash or ""),
            )
    except BaseException as exc:
        payload = {"status": "failed", "error": _error_evidence(exc), "localJobId": job_id}
        envelope.finish_job(job_id, status="failed", result=payload)
        envelope.release_writer(lease, status="failed")
        raise
    envelope.finish_job(job_id, status="passed", result=payload)
    envelope.release_writer(lease)
    return payload


def doctor(args: argparse.Namespace) -> dict[str, Any]:
    _validate_args(args)
    checks: list[dict[str, Any]] = []

    def check(name: str, passed: bool, detail: str, *, warning: bool = False) -> None:
        status = "passed" if passed else ("warning" if warning else "failed")
        checks.append({"name": name, "status": status, "detail": detail})

    root_env = APP_DIR / ".env"
    check("root_dotenv", root_env.is_file(), str(root_env))
    check("sqlite", sqlite3.sqlite_version_info >= (3, 35, 0), sqlite3.sqlite_version)
    check("python", sys.version_info >= (3, 11), sys.version.split()[0])
    check(
        "ffmpeg",
        shutil.which("ffmpeg") is not None,
        "available" if shutil.which("ffmpeg") else "not found (required for media composition/export)",
        warning=True,
    )
    vendors = vendor_status(APP_DIR)
    spatial_vendor = vendors["spatialLang"]
    if spatial_vendor["initialized"]:
        check(
            "vendor_spatial_pin",
            bool(spatial_vendor["pinMatchesManifest"]),
            "submodule %s vs VENDOR.md %s"
            % (
                str(spatial_vendor["head"] or "?")[:12],
                str(spatial_vendor["manifestCommit"] or "?")[:12],
            ),
        )
    else:
        check(
            "vendor_spatial_pin",
            True,
            f"submodule not initialized at {spatial_vendor['path']} (inline boundary is the runtime)",
            warning=True,
        )
    drifted_artifacts = [item["name"] for item in spatial_vendor["artifacts"] if not item["aligned"]]
    check(
        "vendor_spatial_artifacts",
        spatial_vendor["artifactsAligned"],
        "registry + BUILD/ACTS prompts aligned"
        if spatial_vendor["artifactsAligned"]
        else "drifted: %s (run scripts/sync_spatial_vendor.py)" % ", ".join(drifted_artifacts),
    )
    story_vendor = vendors["storyAtom"]
    if story_vendor["initialized"]:
        check(
            "vendor_story_atom",
            bool(story_vendor["packagePresent"]),
            "submodule %s storyatom package %s"
            % (
                str(story_vendor["head"] or "?")[:12],
                "present" if story_vendor["packagePresent"] else "missing",
            ),
        )
    else:
        check(
            "vendor_story_atom",
            True,
            f"submodule not initialized at {story_vendor['path']}",
            warning=True,
        )
    check(
        "node_runtime",
        shutil.which("node") is not None,
        "available" if shutil.which("node") else "not found (needed only for vendors/spatial_lang tooling)",
        warning=True,
    )
    if args.project_dir is not None:
        project = args.project_dir.resolve()
        check("project_directory", project.is_dir(), str(project))
        if project.is_dir():
            db_path = project / "observability" / "terminal_envelope.sqlite3"
            check(
                "envelope_location",
                db_path.is_file() or os.access(project, os.W_OK),
                str(db_path) if db_path.is_file() else f"will be created at {db_path}",
            )
    presence = remote_key_presence()
    return {
        "status": "passed" if not any(item["status"] == "failed" for item in checks) else "failed",
        "vendors": vendors,
        "localOnly": True,
        "rootEnvOnly": True,
        "remotePersistenceDuringOperations": "credentials stripped and graph source forced local",
        "environmentPresence": presence,
        "secretValuesRecorded": False,
        "providerPresence": {
            "XAI_API_KEY": bool(os.getenv("XAI_API_KEY")),
            "REPLICATE_API_TOKEN": bool(os.getenv("REPLICATE_API_TOKEN")),
            "DEEPSEEK_API": bool(os.getenv("DEEPSEEK_API")),
        },
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.doctor:
            payload = doctor(args)
            exit_code = 0 if payload["status"] == "passed" else 1
        elif args.status:
            payload = envelope_status(args)
            exit_code = 0
        elif args.approve_gate:
            payload = approve_gate(args)
            exit_code = 0
        else:
            exit_code, payload = run_testbed(args)
    except BaseException as exc:  # noqa: bare-except-ok - terminal preflight emits safe JSON evidence
        evidence = _error_evidence(exc)
        print(json.dumps({"status": "failed", "error": evidence}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(payload, indent=2, ensure_ascii=False), flush=True)
    return exit_code


__all__ = [
    "RecordedEnsemblePipeline",
    "approve_gate",
    "doctor",
    "envelope_status",
    "main",
    "parse_args",
    "run_testbed",
]
