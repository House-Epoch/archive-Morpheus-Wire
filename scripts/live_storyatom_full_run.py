#!/usr/bin/env python3
"""Drive an uninterrupted full ladder on the live website and score readiness.

Uses an owner session against https://app.morpheuswire.io. After each durable
stage it downloads the live Story Atom graph and measures it with
``pipeline.storyatom.readiness`` without rewriting nodes.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.storyatom.readiness import inspect_graph  # noqa: E402

DEFAULT_GATEWAY = "https://app.morpheuswire.io"
DEFAULT_SESSION = Path("/tmp/morpheus_live_session.json")
SEED = """Two people share a rainy dusk bus stop. A florist in a green coat holds one white orchid. A courier in a yellow jacket checks a cracked phone. Beat one: they wait under the same shelter. Beat two: the courier leaves and the florist stays with the orchid."""

SEQUENCE = [
    ("atom_outline", "skeleton", "outline_authored"),
    ("preproduction_build", "pre_assets", None),
    ("reference_build", "references", None),
    ("script_generation", "script", "script_authored"),
    ("frame_generation", "timeline", "pictures_packaged"),
    ("video_generation", "video", None),
    ("export", None, None),
]

STATUS_TO_GATE = {
    "skeleton_review": "skeleton",
    "entity_review": "pre_assets",
    "reference_review": "references",
    "script_review": "script",
    "timeline_review": "timeline",
    "video_review": "video",
}

RETRYABLE_JOB_MARKERS = (
    "authoring_revision_mismatch",
    "replan and retry against the current revision",
    "Transient Supabase 5xx",
    "No master graph",
    "could not find a required project file",
    "FileNotFoundError",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(data: Any) -> bytes:
    return json.dumps(data).encode("utf-8")


class LiveSession:
    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text(encoding="utf-8"))
        self.gateway_url = str(self.data.get("gateway_url") or DEFAULT_GATEWAY).rstrip("/")
        self.supabase = str(self.data["supabase_url"]).rstrip("/")
        self.anon = str(self.data["anon_key"])

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data), encoding="utf-8")

    def refresh_if_needed(self, *, min_ttl: int = 300) -> None:
        expires_at = int(self.data.get("expires_at") or 0)
        if expires_at and expires_at - int(time.time()) > min_ttl:
            return
        status, payload = self._request(
            "POST",
            f"{self.supabase}/auth/v1/token?grant_type=refresh_token",
            headers={"apikey": self.anon, "Content-Type": "application/json"},
            body={"refresh_token": self.data["refresh_token"]},
            timeout=30,
        )
        if status >= 400 or not isinstance(payload, dict) or not payload.get("access_token"):
            raise RuntimeError(f"session refresh failed: {status} {payload}")
        self.data["access_token"] = payload["access_token"]
        if payload.get("refresh_token"):
            self.data["refresh_token"] = payload["refresh_token"]
        self.data["expires_at"] = payload.get("expires_at")
        self.data["expires_in"] = payload.get("expires_in")
        self.save()

    def auth_headers(self) -> dict[str, str]:
        self.refresh_if_needed()
        return {
            "Authorization": f"Bearer {self.data['access_token']}",
            "Content-Type": "application/json",
        }

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        body: Any | None = None,
        timeout: float = 60,
    ) -> tuple[int, Any]:
        raw = _json(body) if body is not None else None
        req = urllib.request.Request(url, data=raw, headers=headers or {}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                parsed = _parse(resp.read(), resp.headers.get("content-type", ""))
                return int(resp.status), parsed
        except urllib.error.HTTPError as exc:
            parsed = _parse(exc.read(), exc.headers.get("content-type", ""))
            return int(exc.code), parsed

    def api(self, method: str, path: str, body: Any | None = None, timeout: float = 180) -> tuple[int, Any]:
        url = f"{self.gateway_url}{path}" if path.startswith("/") else f"{self.gateway_url}/{path}"
        return self._request(method, url, headers=self.auth_headers(), body=body, timeout=timeout)

    def rest(self, table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        self.refresh_if_needed()
        query = urllib.parse.urlencode(params)
        url = f"{self.supabase}/rest/v1/{table}?{query}"
        headers = {
            "apikey": self.anon,
            "Authorization": f"Bearer {self.data['access_token']}",
        }
        status, payload = self._request("GET", url, headers=headers, timeout=45)
        if status >= 400 or not isinstance(payload, list):
            return []
        return [row for row in payload if isinstance(row, dict)]


def _parse(raw: bytes, content_type: str) -> Any:
    if not raw:
        return None
    text = raw.decode("utf-8", errors="replace")
    if "json" in (content_type or "").lower():
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text[:1000]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text[:1000]


def _packet_summary(packet: Any) -> dict[str, Any] | None:
    if not isinstance(packet, dict):
        return None
    containers = [row for row in (packet.get("containers") or []) if isinstance(row, dict)]
    events = [row for row in (packet.get("events") or []) if isinstance(row, dict)]
    frames = 0
    for container in containers:
        frames += len([row for row in (container.get("frames") or []) if isinstance(row, dict)])
    return {
        "available": bool(packet.get("available")),
        "format": packet.get("format"),
        "wave": packet.get("wave"),
        "events": len(events),
        "containers": len(containers),
        "frames": frames,
        "text_len": len(str(packet.get("text") or "")),
        "gaps": len(packet.get("gaps") or []) if isinstance(packet.get("gaps"), list) else 0,
    }


def workspace_status(session: LiveSession, project_id: str) -> dict[str, Any]:
    status, payload = session.api("GET", f"/bridge/projects/{project_id}/workspace", timeout=120)
    if not isinstance(payload, dict):
        return {
            "http": status,
            "status": "",
            "progress": None,
            "workers": [],
            "progression": {},
            "entities": {},
            "keys": [],
            "error_shape": type(payload).__name__,
        }
    project = payload.get("project") if isinstance(payload.get("project"), dict) else {}
    workers = payload.get("workers") if isinstance(payload.get("workers"), list) else []
    progression = payload.get("progression") if isinstance(payload.get("progression"), dict) else {}
    return {
        "http": status,
        "status": str(project.get("status") or payload.get("status") or ""),
        "progress": project.get("progress", payload.get("progress")),
        "workers": workers,
        "progression": progression,
        "entities": payload.get("entities") if isinstance(payload.get("entities"), dict) else {},
        "keys": sorted(str(k) for k in payload.keys()),
        "outline_package": _packet_summary(payload.get("outlinePackage")),
        "scripts_package": _packet_summary(payload.get("scriptsPackage")),
        "next_operation": (progression or {}).get("nextOperation"),
        "machine_state": (progression or {}).get("machineState"),
    }


def job_rows(session: LiveSession, project_id: str) -> list[dict[str, Any]]:
    rows = session.rest(
        "morpheuswire_pipeline_jobs",
        {
            "select": "job_key,status,message,progress,worker_name,updated_at,created_at,payload",
            "project_id": f"eq.{project_id}",
            "order": "created_at.desc",
            "limit": "40",
        },
    )
    if rows:
        return rows
    return session.rest(
        "morpheuswire_pipeline_jobs",
        {
            "select": "job_key,status,message,progress,worker_name,updated_at,created_at",
            "project_id": f"eq.{project_id}",
            "order": "created_at.desc",
            "limit": "40",
        },
    )


def job_media_only(job: dict[str, Any] | None) -> bool | None:
    if not isinstance(job, dict):
        return None
    payload = job.get("payload")
    if not isinstance(payload, dict):
        return None
    if "mediaOnly" in payload:
        return bool(payload.get("mediaOnly"))
    if "media_only" in payload:
        return bool(payload.get("media_only"))
    return None


def fetch_packet_file(session: LiveSession, project_id: str, filename: str) -> dict[str, Any]:
    candidates = [
        f"story_atom/sw_lg_{project_id}/graph/{filename}",
        f"story_atom/{project_id}/graph/{filename}",
        f"graph/{filename}",
    ]
    for rel in candidates:
        status, payload = session.api(
            "GET",
            f"/api/projects/{project_id}/file/{urllib.parse.quote(rel, safe='/')}",
            timeout=60,
        )
        if status == 200 and isinstance(payload, dict) and payload.get("format"):
            return {"http": status, "path": rel, "summary": _packet_summary({**payload, "available": True})}
        if status in {301, 302, 303, 307, 308}:
            continue
    return {"http": 404, "path": None, "summary": None}


def latest_job(rows: list[dict[str, Any]], job_key: str) -> dict[str, Any] | None:
    for row in rows:
        if str(row.get("job_key") or "") == job_key:
            return row
    return None


def download_graph(session: LiveSession, project_id: str) -> dict[str, Any] | None:
    assets = session.rest(
        "morpheuswire_project_assets",
        {
            "select": "logical_path,storage_bucket,storage_object_path",
            "project_id": f"eq.{project_id}",
            "logical_path": "like.*project_graph.json",
            "limit": "5",
        },
    )
    paths = [str(row.get("logical_path") or "") for row in assets if row.get("logical_path")]
    if not paths:
        paths = [
            f"story_atom/sw_lg_{project_id}/graph/project_graph.json",
            f"story_atom/{project_id}/graph/project_graph.json",
        ]
    for rel in paths:
        status, payload = session.api(
            "GET",
            f"/api/projects/{project_id}/file/{urllib.parse.quote(rel, safe='/')}",
            timeout=60,
        )
        if status == 200 and isinstance(payload, dict) and payload.get("nodes"):
            return payload
        if status in {301, 302, 303, 307, 308}:
            continue
    return None


def score_graph(graph: dict[str, Any] | None, scope: str) -> dict[str, Any]:
    readiness = inspect_graph(graph, scope=scope)
    return readiness.as_dict()


def approve(session: LiveSession, project_id: str, gate: str) -> dict[str, Any]:
    status, payload = session.api(
        "POST",
        f"/api/projects/{project_id}/approve",
        body={"gate": gate},
        timeout=180,
    )
    return {"http": status, "gate": gate, "ok": 200 <= status < 300, "payload": payload}


def create_project(session: LiveSession, name: str, *, scope: str, frame_budget: int) -> dict[str, Any]:
    status, payload = session.api(
        "POST",
        "/bridge/projects",
        body={
            "name": name,
            "description": SEED,
            "creativityLevel": "strict",
            "projectScope": scope,
            "beatBudget": 2,
            "frameBudget": frame_budget,
            "mediaStyle": "live_clear",
        },
        timeout=180,
    )
    if status >= 400 or not isinstance(payload, dict):
        raise RuntimeError(f"create failed: {status} {payload}")
    project_id = str(payload.get("id") or payload.get("projectId") or "")
    if not project_id:
        raise RuntimeError(f"create returned no project id: {payload}")
    session.api("POST", f"/bridge/projects/{project_id}/select", timeout=120)
    concept_status, concept_payload = session.api(
        "POST",
        f"/api/projects/{project_id}/concept",
        body={
            "sourceText": SEED,
            "mediaStyle": "live_clear",
            "projectScope": scope,
            "projectScopes": [scope],
            "frameBudget": frame_budget,
            "creativityLevel": "strict",
        },
        timeout=180,
    )
    if concept_status >= 400:
        raise RuntimeError(f"concept submit failed: {concept_status} {concept_payload}")
    gen_status, gen_payload = session.api(
        "POST",
        f"/api/projects/{project_id}/skeleton/generate",
        timeout=180,
    )
    if gen_status >= 400:
        raise RuntimeError(f"outline generate failed: {gen_status} {gen_payload}")
    return {
        "project_id": project_id,
        "create": payload,
        "concept_http": concept_status,
        "generate_http": gen_status,
        "generate": gen_payload,
    }


def retry_job(session: LiveSession, project_id: str, job_key: str) -> dict[str, Any]:
    status, payload = session.api(
        "POST",
        f"/api/projects/{project_id}/workers/{job_key}/retry",
        timeout=180,
    )
    return {"http": status, "ok": 200 <= status < 300, "payload": payload}


def _retryable_failure(message: str) -> bool:
    text = str(message or "")
    return any(marker.lower() in text.lower() for marker in RETRYABLE_JOB_MARKERS)


def wait_for_job(
    session: LiveSession,
    project_id: str,
    job_key: str,
    *,
    timeout: int,
    poll: float,
    log: list[dict[str, Any]],
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    retries = 0
    while time.monotonic() < deadline:
        session.refresh_if_needed()
        rows = job_rows(session, project_id)
        ws = workspace_status(session, project_id)
        job = latest_job(rows, job_key) or {}
        last = {
            "at": _now(),
            "job_key": job_key,
            "job_status": job.get("status") or "absent",
            "job_message": str(job.get("message") or "")[:240],
            "workspace_status": ws.get("status"),
            "progress": ws.get("progress"),
            "worker": job.get("worker_name") or "",
        }
        print(
            f"[{job_key}] job={last['job_status']} workspace={last['workspace_status']} "
            f"progress={last['progress']} worker={last['worker']}",
            flush=True,
        )
        log.append(last)
        status = str(last["job_status"]).lower()
        if status in {"complete", "completed", "success", "succeeded"}:
            return last
        if status in {"error", "failed", "dead_letter"}:
            if retries < 4 and _retryable_failure(last["job_message"]):
                retries += 1
                print(f"retrying {job_key} ({retries}/4): {last['job_message']}", flush=True)
                clear_status, _ = session.api(
                    "POST",
                    f"/api/projects/{project_id}/workers/{job_key}/clear-failure",
                    timeout=120,
                )
                last["clear_failure_http"] = clear_status
                last["retry"] = retry_job(session, project_id, job_key)
                time.sleep(min(poll, 5.0))
                continue
            return last
        time.sleep(poll)
    last["job_status"] = f"timeout:{last.get('job_status')}"
    return last


def maybe_approve_from_workspace(session: LiveSession, project_id: str, expected_gate: str | None) -> dict[str, Any] | None:
    if not expected_gate:
        return None
    ws = workspace_status(session, project_id)
    status = str(ws.get("status") or "")
    gate = STATUS_TO_GATE.get(status) or expected_gate
    if gate != expected_gate and status not in STATUS_TO_GATE:
        # Approve the planned gate once the job is complete even if status lags.
        gate = expected_gate
    print(f"approving gate={gate} from workspace={status}", flush=True)
    return approve(session, project_id, gate)


def main() -> int:
    parser = argparse.ArgumentParser(description="Uninterrupted live-site Story Atom full run")
    parser.add_argument("--session", type=Path, default=DEFAULT_SESSION)
    parser.add_argument("--existing-project-id", default="")
    parser.add_argument("--from-job", default="", help="Resume the ladder at this job key")
    parser.add_argument("--scope", default="short_story", choices=["short_story", "trailer", "film", "comic"])
    parser.add_argument("--frame-budget", type=int, default=2)
    parser.add_argument("--poll", type=float, default=20.0)
    parser.add_argument("--per-phase-timeout", type=int, default=2400)
    parser.add_argument("--out", type=Path, default=Path("/tmp/live_storyatom_full_run.json"))
    args = parser.parse_args()

    session = LiveSession(args.session)
    session.refresh_if_needed(min_ttl=0)
    health_status, health = session._request("GET", f"{session.gateway_url}/ready", timeout=20)
    report: dict[str, Any] = {
        "started_at": _now(),
        "gateway": session.gateway_url,
        "health_http": health_status,
        "health": health if isinstance(health, dict) else {"raw": str(health)[:300]},
        "scope": args.scope,
        "frame_budget": args.frame_budget,
        "stages": [],
        "poll_log": [],
    }
    if health_status >= 400:
        raise SystemExit(f"live site not ready: {health_status} {health}")

    if args.existing_project_id:
        project_id = args.existing_project_id
        report["project_created"] = False
    else:
        name = f"Readiness Live {datetime.now(timezone.utc).strftime('%m%d %H%M')}"
        created = create_project(session, name, scope=args.scope, frame_budget=args.frame_budget)
        project_id = created["project_id"]
        report["project_created"] = True
        report["create"] = {
            "name": name,
            "project_id": project_id,
            "generate_http": created["generate_http"],
        }
    report["project_id"] = project_id
    report["studio_url"] = f"{session.gateway_url}/?project={project_id}"
    print(f"driving {project_id} on {session.gateway_url}", flush=True)

    failed = False
    started = not args.from_job
    for job_key, gate, readiness_fact in SEQUENCE:
        if not started:
            if job_key != args.from_job:
                continue
            started = True
        waited = wait_for_job(
            session,
            project_id,
            job_key,
            timeout=args.per_phase_timeout,
            poll=args.poll,
            log=report["poll_log"],
        )
        graph = download_graph(session, project_id)
        scored = score_graph(graph, args.scope)
        facts = scored.get("facts") or {}
        ws = workspace_status(session, project_id)
        jobs = job_rows(session, project_id)
        current_job = latest_job(jobs, job_key)
        stage_row = {
            "job_key": job_key,
            "job_status": waited.get("job_status"),
            "workspace_status": waited.get("workspace_status"),
            "readiness_fact": readiness_fact,
            "readiness_true": bool(facts.get(readiness_fact)) if readiness_fact else None,
            "readiness": {
                "available": scored.get("available"),
                "counts": scored.get("counts"),
                "outline": scored.get("outline"),
                "script": scored.get("script"),
                "pictures": scored.get("pictures"),
                "facts": facts,
            },
            "graph_present": bool(graph),
            "outline_package": ws.get("outline_package"),
            "scripts_package": ws.get("scripts_package"),
            "next_operation": ws.get("next_operation"),
            "machine_state": ws.get("machine_state"),
            "media_only": job_media_only(current_job),
        }
        if job_key == "atom_outline":
            stage_row["outline_package_file"] = fetch_packet_file(session, project_id, "outline_package.json")
        if job_key == "script_generation":
            stage_row["scripts_package_file"] = fetch_packet_file(session, project_id, "scripts_package.json")
        if gate and str(waited.get("job_status") or "").lower() in {"complete", "completed", "success", "succeeded"}:
            stage_row["approve"] = maybe_approve_from_workspace(session, project_id, gate)
            after = workspace_status(session, project_id)
            after_jobs = job_rows(session, project_id)
            stage_row["after_approve"] = {
                "workspace_status": after.get("status"),
                "next_operation": after.get("next_operation"),
                "machine_state": after.get("machine_state"),
                "outline_package": after.get("outline_package"),
                "scripts_package": after.get("scripts_package"),
                "started_jobs": [
                    {
                        "job_key": row.get("job_key"),
                        "status": row.get("status"),
                        "media_only": job_media_only(row),
                    }
                    for row in after_jobs
                    if str(row.get("job_key") or "") in {
                        "frame_generation",
                        "video_generation",
                        "export",
                        "script_generation",
                        "reference_build",
                    }
                ],
            }
        report["stages"].append(stage_row)
        print(json.dumps({"stage": stage_row["job_key"], "job": stage_row["job_status"], "fact": readiness_fact, "true": stage_row["readiness_true"], "counts": scored.get("counts")}, indent=2), flush=True)
        if str(waited.get("job_status") or "").lower() not in {"complete", "completed", "success", "succeeded"}:
            failed = True
            break
        if readiness_fact and not stage_row["readiness_true"]:
            failed = True
            break

    final_ws = workspace_status(session, project_id)
    report["final_workspace"] = {
        "status": final_ws.get("status"),
        "progress": final_ws.get("progress"),
        "http": final_ws.get("http"),
        "outline_package": final_ws.get("outline_package"),
        "scripts_package": final_ws.get("scripts_package"),
    }
    script_stage = next((row for row in report["stages"] if row.get("job_key") == "script_generation"), None)
    frame_stage = next((row for row in report["stages"] if row.get("job_key") == "frame_generation"), None)
    outline_stage = next((row for row in report["stages"] if row.get("job_key") == "atom_outline"), None)
    after_script = (script_stage or {}).get("after_approve") or {}
    started_after_script = {
        str(row.get("job_key")): row
        for row in (after_script.get("started_jobs") or [])
        if isinstance(row, dict)
    }
    outline_pkg = (outline_stage or {}).get("outline_package") or {}
    outline_file = ((outline_stage or {}).get("outline_package_file") or {}).get("summary") or {}
    scripts_pkg = (script_stage or {}).get("scripts_package") or {}
    scripts_file = ((script_stage or {}).get("scripts_package_file") or {}).get("summary") or {}
    report["proof"] = {
        "outline_package_available": bool(outline_pkg.get("available") or outline_file.get("available")),
        "scripts_package_available": bool(scripts_pkg.get("available") or scripts_file.get("available")),
        "script_gate_starts_frame_generation": "frame_generation" in started_after_script
        or str(after_script.get("next_operation") or "") == "frame_generation"
        or str(after_script.get("workspace_status") or "") in {"generating_frames", "timeline_review"},
        "frame_generation_media_only": (frame_stage or {}).get("media_only")
        if (frame_stage or {}).get("media_only") is not None
        else (started_after_script.get("frame_generation") or {}).get("media_only"),
    }
    report["completed_at"] = _now()
    packets_ok = bool(report["proof"]["outline_package_available"] and report["proof"]["scripts_package_available"])
    gate_ok = bool(report["proof"]["script_gate_starts_frame_generation"])
    report["ok"] = (
        (not failed)
        and str(final_ws.get("status") or "") in {"complete", "video_review"}
        and packets_ok
        and gate_ok
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"ok": report["ok"], "project_id": project_id, "studio_url": report["studio_url"], "report": str(args.out), "final": report["final_workspace"]}, indent=2), flush=True)
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
