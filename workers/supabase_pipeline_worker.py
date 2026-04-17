#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import sys
from contextlib import suppress
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

from runtime_logging import configure_logging, log_event, log_exception

APP_DIR = Path(os.getenv("SCREENWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

PROJECTS_DIR = Path(os.getenv("SCREENWIRE_PROJECTS_ROOT", APP_DIR / "projects")).resolve()
POLL_INTERVAL_SECONDS = float(os.getenv("SCREENWIRE_WORKER_POLL_SECONDS", "2"))
WORKER_NAME = os.getenv("SCREENWIRE_WORKER_NAME") or f"{socket.gethostname()}:{os.getpid()}"
LOGGER = configure_logging("screenwire-worker")

from supabase_persistence import get_supabase_persistence
from workspace_api import pipeline_runtime_progress


def _worker_health_enabled() -> bool:
    return str(os.getenv("SCREENWIRE_WORKER_HEALTH_ENABLED") or "1").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _worker_health_host() -> str:
    return str(os.getenv("SCREENWIRE_WORKER_HEALTH_HOST") or "0.0.0.0").strip() or "0.0.0.0"


def _worker_health_port() -> int:
    raw = str(os.getenv("SCREENWIRE_WORKER_HEALTH_PORT") or os.getenv("PORT") or "8080").strip()
    try:
        port = int(raw)
    except ValueError:
        port = 8080
    return max(1, min(port, 65535))


def _worker_health_payload() -> dict[str, Any]:
    return {
        "status": "ok",
        "mode": "worker",
        "workerName": WORKER_NAME,
        "projectsRoot": str(PROJECTS_DIR),
        "pollIntervalSeconds": POLL_INTERVAL_SECONDS,
        "supabaseConfigured": get_supabase_persistence() is not None,
        "replicateConfigured": bool(str(os.getenv("REPLICATE_API_TOKEN") or "").strip()),
        "xaiConfigured": bool(str(os.getenv("XAI_API_KEY") or "").strip()),
    }


async def _write_health_response(
    writer: asyncio.StreamWriter,
    *,
    status_line: str,
    payload: dict[str, Any],
    method: str = "GET",
) -> None:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    header = (
        f"HTTP/1.1 {status_line}\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode("utf-8")
    writer.write(header)
    if method != "HEAD":
        writer.write(body)
    await writer.drain()


async def _handle_health_request(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    method = "GET"
    try:
        request_line = await asyncio.wait_for(reader.readline(), timeout=5)
        if not request_line:
            return
        parts = request_line.decode(errors="ignore").strip().split()
        method = (parts[0].upper() if parts else "GET")
        path = parts[1] if len(parts) > 1 else "/"
        while True:
            line = await asyncio.wait_for(reader.readline(), timeout=5)
            if not line or line in {b"\r\n", b"\n"}:
                break

        normalized_path = path.split("?", 1)[0]
        if method not in {"GET", "HEAD"}:
            await _write_health_response(
                writer,
                status_line="405 Method Not Allowed",
                payload={"status": "error", "detail": "Method not allowed"},
                method=method,
            )
            return
        if normalized_path not in {"/health", "/api/health"}:
            await _write_health_response(
                writer,
                status_line="404 Not Found",
                payload={"status": "error", "detail": "Not found"},
                method=method,
            )
            return
        await _write_health_response(
            writer,
            status_line="200 OK",
            payload=_worker_health_payload(),
            method=method,
        )
    except Exception as exc:
        log_event(
            LOGGER,
            logging.WARNING,
            "worker_health_request_failed",
            worker_name=WORKER_NAME,
            error_type=type(exc).__name__,
            error=str(exc),
        )
    finally:
        writer.close()
        with suppress(Exception):
            await writer.wait_closed()


async def _start_worker_health_server() -> asyncio.AbstractServer | None:
    if not _worker_health_enabled():
        return None
    host = _worker_health_host()
    port = _worker_health_port()
    server = await asyncio.start_server(_handle_health_request, host=host, port=port)
    log_event(
        LOGGER,
        logging.INFO,
        "worker_health_listening",
        worker_name=WORKER_NAME,
        host=host,
        port=port,
    )
    return server


def _project_manifest_progress(project_dir: Path, target_phase: int) -> tuple[int, int, str]:
    manifest_path = project_dir / "project_manifest.json"
    if not manifest_path.exists():
        return target_phase, 5, f"Running pipeline phase {target_phase}"

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return target_phase, 5, f"Running pipeline phase {target_phase}"

    details = pipeline_runtime_progress(project_dir, manifest, target_phase)
    return (
        int(details.get("activePhase") or target_phase),
        int(details.get("progress") or 5),
        str(details.get("message") or f"Running pipeline phase {target_phase}"),
    )


def _build_pipeline_command(project_id: str, target_phase: int) -> list[str]:
    cmd = [sys.executable, str(APP_DIR / "run_pipeline.py"), "--project", project_id]
    if target_phase >= 4:
        cmd.extend(["--phase", str(target_phase)])
    else:
        cmd.extend(["--resume", "--through-phase", str(target_phase)])
    cmd.append("--live")
    return cmd


async def _current_job_row(persistence, project_id: str, job_key: str) -> dict | None:
    return await persistence.get_pipeline_job(project_id, job_key)


async def _stream_subprocess_output(
    stream: asyncio.StreamReader | None,
    *,
    level: int,
    event: str,
    project_id: str,
    job_key: str,
) -> None:
    if stream is None:
        return
    while True:
        line = await stream.readline()
        if not line:
            return
        text = line.decode(errors="ignore").rstrip()
        if not text:
            continue
        log_event(
            LOGGER,
            level,
            event,
            project_id=project_id,
            job_key=job_key,
            line=text,
        )


_SIDECAR_READY_EVENT = "worker_sidecar_ready"
_SIDECAR_UNREACHABLE_EVENT = "worker_sidecar_unreachable"


async def _wait_for_internal_sidecar(
    server_url: str,
    *,
    attempts: int = 40,
    delay_seconds: float = 1.0,
) -> bool:
    """Block until server.py's /health endpoint responds.

    run_pipeline.py fans out to skills that POST to SW_SERVER_URL/internal/*.
    If we enter the pipeline before the sidecar is bound the first skill gets
    ConnectionRefused and the job fails on every asset, leaving Railway logs
    full of red herrings. Poll briefly so the usual case (sidecar ready within
    2-3s of container start) proceeds silently, but surface a structured event
    when it really is down so the ops view makes the cause obvious.
    """
    url = server_url.rstrip("/") + "/health"
    async with httpx.AsyncClient(timeout=2.0) as client:
        for attempt in range(1, attempts + 1):
            try:
                response = await client.get(url)
                if response.is_success:
                    log_event(
                        LOGGER,
                        logging.INFO,
                        _SIDECAR_READY_EVENT,
                        sidecar_url=server_url,
                        attempt=attempt,
                    )
                    return True
            except Exception as exc:
                if attempt == attempts:
                    log_exception(
                        LOGGER,
                        _SIDECAR_UNREACHABLE_EVENT,
                        exc,
                        sidecar_url=server_url,
                        attempts=attempts,
                    )
            await asyncio.sleep(delay_seconds)
    return False


async def run_claimed_job(job: dict) -> None:
    persistence = get_supabase_persistence()
    if persistence is None:
        raise RuntimeError("Supabase persistence is required for the queue worker.")

    project_id = str(job.get("project_id") or "").strip()
    job_key = str(job.get("job_key") or job.get("id") or "").strip()
    target_phase = int(job.get("target_phase") or 0)
    if not project_id or not job_key:
        return

    log_event(LOGGER, logging.INFO, "worker_job_start", project_id=project_id, job_key=job_key, target_phase=target_phase)
    project_dir = await persistence.hydrate_project_tree(project_id, PROJECTS_DIR)
    required_paths = (
        project_dir / "project_manifest.json",
        project_dir / "source_files" / "onboarding_config.json",
    )
    missing_paths = [path.relative_to(project_dir).as_posix() for path in required_paths if not path.exists()]
    if missing_paths:
        raise RuntimeError(
            "Hydrated project tree is incomplete for queued execution; missing "
            + ", ".join(missing_paths)
            + ". Ensure the web runtime syncs the project tree before queueing the job."
        )
    log_event(LOGGER, logging.INFO, "worker_project_hydrated", project_id=project_id, job_key=job_key, project_dir=str(project_dir))
    env = dict(os.environ)
    env["SCREENWIRE_APP_ROOT"] = str(APP_DIR)
    env["SCREENWIRE_PROJECTS_ROOT"] = str(PROJECTS_DIR)
    # The pipeline subprocess (run_pipeline.py) and the skills it spawns
    # (skills/graph_generate_assets, sw_generate_frame, sw_generate_video, ...)
    # POST to SW_SERVER_URL/internal/generate-*. In the worker container that
    # URL must point at the server.py sidecar that bin/start-service.sh launched
    # on SW_PORT, otherwise every Replicate call fails with connection refused
    # and the job ends with "asset_generation_failed" for every entity.
    sidecar_port = str(os.environ.get("SW_PORT") or "8000").strip() or "8000"
    env.setdefault("SW_PORT", sidecar_port)
    env.setdefault("SW_SERVER_URL", f"http://127.0.0.1:{sidecar_port}")
    # Let the pipeline know the owner so media_mirror keys match the bucket RLS.
    try:
        owner_candidate = project_dir.resolve().parent
        if owner_candidate != PROJECTS_DIR.resolve():
            env.setdefault("SCREENWIRE_OWNER_USER_ID", owner_candidate.name)
    except Exception:
        pass
    env.setdefault("PROJECT_DIR", str(project_dir))

    sidecar_url = env["SW_SERVER_URL"]
    if not await _wait_for_internal_sidecar(sidecar_url):
        # Fail fast with a crisp status rather than letting every asset fail
        # with ConnectionRefused over a long pipeline run.
        persistence_client = get_supabase_persistence()
        if persistence_client is not None:
            await persistence_client.update_pipeline_job(
                project_id=project_id,
                job_key=job_key,
                status="error",
                progress=100,
                message=(
                    "Replicate bridge unavailable: server.py sidecar did not respond on "
                    f"{sidecar_url}. Check worker container logs for 'worker_sidecar_spawn'."
                ),
                active_phase=target_phase,
                target_phase=target_phase,
                worker_name=WORKER_NAME,
            )
        raise RuntimeError(
            f"server.py sidecar unreachable at {sidecar_url}; cannot spawn pipeline."
        )

    command = _build_pipeline_command(project_id, target_phase)
    log_event(
        LOGGER,
        logging.INFO,
        "worker_pipeline_spawn",
        project_id=project_id,
        job_key=job_key,
        command=command,
        sidecar_url=sidecar_url,
        replicate_configured=bool(str(env.get("REPLICATE_API_TOKEN") or "").strip()),
        xai_configured=bool(str(env.get("XAI_API_KEY") or "").strip()),
    )
    proc = await asyncio.create_subprocess_exec(
        *command,
        cwd=str(APP_DIR),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    stdout_task = asyncio.create_task(
        _stream_subprocess_output(
            proc.stdout,
            level=logging.INFO,
            event="worker_pipeline_stdout",
            project_id=project_id,
            job_key=job_key,
        )
    )
    stderr_task = asyncio.create_task(
        _stream_subprocess_output(
            proc.stderr,
            level=logging.WARNING,
            event="worker_pipeline_stderr",
            project_id=project_id,
            job_key=job_key,
        )
    )
    wait_task = asyncio.create_task(proc.wait())
    try:
        while not wait_task.done():
            current = await _current_job_row(persistence, project_id, job_key)
            if current and bool(current.get("cancel_requested")):
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=5)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
                await persistence.update_pipeline_job(
                    project_id=project_id,
                    job_key=job_key,
                    status="error",
                    progress=100,
                    message="Stopped by user",
                    active_phase=target_phase,
                    target_phase=target_phase,
                    cancel_requested=True,
                    worker_name=WORKER_NAME,
                )
                log_event(LOGGER, logging.WARNING, "worker_job_cancelled", project_id=project_id, job_key=job_key)
                return

            active_phase, progress, message = _project_manifest_progress(project_dir, target_phase)
            await persistence.update_pipeline_job(
                project_id=project_id,
                job_key=job_key,
                status="running",
                progress=progress,
                message=message,
                active_phase=active_phase,
                target_phase=target_phase,
                payload={
                    "phaseNumbers": [target_phase],
                    "cancelRequested": False,
                },
                worker_name=WORKER_NAME,
            )
            await asyncio.sleep(2)

        await wait_task
        await asyncio.gather(stdout_task, stderr_task)

        if proc.returncode == 0:
            await persistence.sync_project_tree(project_dir)
            await persistence.upsert_graph_snapshot(project_dir, reason="worker_complete")
            await persistence.update_pipeline_job(
                project_id=project_id,
                job_key=job_key,
                status="complete",
                progress=100,
                message="Pipeline job completed",
                active_phase=target_phase,
                target_phase=target_phase,
                worker_name=WORKER_NAME,
            )
            log_event(LOGGER, logging.INFO, "worker_job_complete", project_id=project_id, job_key=job_key, return_code=proc.returncode)
        else:
            await persistence.sync_project_tree(project_dir)
            await persistence.update_pipeline_job(
                project_id=project_id,
                job_key=job_key,
                status="error",
                progress=100,
                message=f"Pipeline job failed with exit {proc.returncode}",
                active_phase=target_phase,
                target_phase=target_phase,
                worker_name=WORKER_NAME,
            )
            log_event(LOGGER, logging.ERROR, "worker_job_failed", project_id=project_id, job_key=job_key, return_code=proc.returncode)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        stdout_task.cancel()
        stderr_task.cancel()


async def main() -> None:
    load_dotenv(APP_DIR / ".env")
    persistence = get_supabase_persistence()
    if persistence is None:
        log_event(
            LOGGER,
            logging.ERROR,
            "worker_start_misconfigured",
            reason="supabase_env_missing",
            message="SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set on the worker service.",
        )
        raise SystemExit("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required.")

    replicate_token = str(os.getenv("REPLICATE_API_TOKEN") or "").strip()
    xai_key = str(os.getenv("XAI_API_KEY") or "").strip()
    if not replicate_token or not xai_key:
        log_event(
            LOGGER,
            logging.ERROR,
            "worker_start_misconfigured",
            reason="generation_credentials_missing",
            replicate_configured=bool(replicate_token),
            xai_configured=bool(xai_key),
            message=(
                "REPLICATE_API_TOKEN and XAI_API_KEY are required on the worker service "
                "so the pipeline can reach Replicate and xAI. Set both in Railway before "
                "claiming jobs."
            ),
        )
        # Don't exit — let the health endpoint stay up so operators can see the
        # misconfiguration from the Railway dashboard. But refuse to claim jobs.

    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    health_server = await _start_worker_health_server()
    log_event(
        LOGGER,
        logging.INFO,
        "worker_start",
        worker_name=WORKER_NAME,
        projects_root=str(PROJECTS_DIR),
        poll_interval_seconds=POLL_INTERVAL_SECONDS,
        health_enabled=health_server is not None,
        health_port=_worker_health_port() if health_server is not None else None,
        replicate_configured=bool(replicate_token),
        xai_configured=bool(xai_key),
        sidecar_url=str(os.getenv("SW_SERVER_URL") or f"http://127.0.0.1:{os.getenv('SW_PORT', '8000')}"),
    )

    try:
        while True:
            if not replicate_token or not xai_key:
                await asyncio.sleep(max(POLL_INTERVAL_SECONDS, 5.0))
                continue
            job = await persistence.claim_pipeline_job(WORKER_NAME)
            if not job:
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
                continue
            log_event(
                LOGGER,
                logging.INFO,
                "worker_job_claimed",
                worker_name=WORKER_NAME,
                job_key=str(job.get("job_key") or ""),
                project_id=str(job.get("project_id") or ""),
                target_phase=int(job.get("target_phase") or 0),
            )
            try:
                await run_claimed_job(job)
            except Exception as exc:
                project_id = str(job.get("project_id") or "")
                job_key = str(job.get("job_key") or job.get("id") or "")
                if project_id and job_key:
                    await persistence.update_pipeline_job(
                        project_id=project_id,
                        job_key=job_key,
                        status="error",
                        progress=100,
                        message=f"Worker error: {exc}",
                        active_phase=int(job.get("target_phase") or 0),
                        target_phase=int(job.get("target_phase") or 0),
                        worker_name=WORKER_NAME,
                    )
                LOGGER.exception(
                    "Queued worker job failed",
                    extra={
                        "event": "worker_job_exception",
                        "project_id": project_id or None,
                        "fields": {
                            "job_key": job_key,
                            "worker_name": WORKER_NAME,
                        },
                    },
                )
    finally:
        if health_server is not None:
            health_server.close()
            await health_server.wait_closed()


if __name__ == "__main__":
    asyncio.run(main())
