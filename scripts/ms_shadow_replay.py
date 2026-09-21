#!/usr/bin/env python3
"""Shadow-replay live cloud state through local writers without mutating them.

Reads the configured Supabase (staging/test in `.env.local`) and the local
gateway with GET/HEAD only. Queue claims, job patches, storage uploads, and
paid providers are intercepted. Local code then replays production-shaped
payloads in memory so Harbor-class recovery bugs surface before a worker
is started.

Never point this at railway-prod origin. Never start a worker from here.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

import httpx

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from pipeline.directing.frame_identity import (  # noqa: E402
    adapt_frame_retry_targets,
    is_story_atom_event_cid,
    sanitize_frame_lane_targets,
)
from pipeline.production.output import apply_production_projection  # noqa: E402

READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
READ_RPCS = frozenset({
    "morpheuswire_production_board_snapshot",
})
BLOCKED_RPC_MARKERS = (
    "claim",
    "commit",
    "enqueue",
    "recover_stale",
    "insert",
    "update",
    "delete",
    "publish",
    "lease",
)


class ShadowWriteBlocked(RuntimeError):
    """Raised when a shadow session would mutate cloud state."""


def classify_shadow_request(method: str, url: str) -> str:
    """Return ``allow`` or ``block`` for one outbound HTTP call."""
    verb = str(method or "").upper()
    path = urlparse(str(url or "")).path
    if verb in READ_METHODS:
        return "allow"
    if verb == "POST" and "/storage/v1/object/sign" in path:
        return "allow"
    if verb == "POST" and "/rest/v1/rpc/" in path:
        rpc = path.rsplit("/rest/v1/rpc/", 1)[-1].strip("/")
        if rpc in READ_RPCS and not any(marker in rpc for marker in BLOCKED_RPC_MARKERS):
            return "allow"
    return "block"


class ShadowAsyncTransport(httpx.AsyncBaseTransport):
    """Default-deny mutating methods; record every decision."""

    def __init__(self, inner: httpx.AsyncBaseTransport | None = None) -> None:
        self.inner = inner or httpx.AsyncHTTPTransport()
        self.calls: list[dict[str, str]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        decision = classify_shadow_request(request.method, str(request.url))
        record = {
            "method": request.method,
            "path": request.url.path,
            "decision": decision,
        }
        self.calls.append(record)
        if decision == "block":
            raise ShadowWriteBlocked(f"{request.method} {request.url.path}")
        return await self.inner.handle_async_request(request)


def load_local_env() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(REPO / ".env")
    load_dotenv(REPO / ".env.local", override=True)


def _host(url: str) -> str:
    return urlparse(url).netloc or ""


def _timed_get(url: str, timeout: float = 15.0) -> dict[str, Any]:
    start = datetime.now(timezone.utc)
    try:
        request = Request(url, method="GET")
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 - loopback/gateway
            body = response.read(4096)
            status = int(response.status)
    except Exception as exc:  # noqa: BLE001 - a dead gateway is a finding
        return {
            "ok": False,
            "status": 0,
            "error": type(exc).__name__,
            "ms": 0,
        }
    elapsed = (datetime.now(timezone.utc) - start).total_seconds() * 1000
    return {
        "ok": 200 <= status < 300,
        "status": status,
        "bytes": len(body),
        "ms": round(elapsed),
    }


def gateway_smoke(base: str) -> dict[str, Any]:
    parsed = urlparse(base)
    if parsed.hostname not in {"127.0.0.1", "localhost"}:
        return {"ok": False, "error": "shadow gateway checks are loopback-only"}
    routes = {}
    ok = True
    for route in ("/healthz", "/ready", "/version", "/auth/config"):
        row = _timed_get(base.rstrip("/") + route)
        routes[route] = row
        ok = ok and bool(row.get("ok"))
    return {"ok": ok, "base": base, "routes": routes}


def event_targets_from_payload(payload: Any) -> list[str]:
    if not isinstance(payload, dict):
        return []
    collected: list[str] = []
    for key in ("retryTargets", "only", "retry_targets"):
        value = payload.get(key)
        if isinstance(value, str):
            collected.append(value)
        elif isinstance(value, (list, tuple)):
            collected.extend(str(item) for item in value if item)
    nested = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    for key in ("retryTargets", "only"):
        value = nested.get(key)
        if isinstance(value, (list, tuple)):
            collected.extend(str(item) for item in value if item)
    return [item for item in collected if item]


def replay_recovery_targets(payload: Any, frame_intents: list[dict] | None = None) -> dict[str, Any]:
    selected = event_targets_from_payload(payload)
    events = [item for item in selected if is_story_atom_event_cid(item)]
    adapted = adapt_frame_retry_targets(selected or None, frame_intents or ())
    mapped = adapted["mapped"] or None
    return {
        "selected": selected,
        "event_cids": events,
        "mapped_only": mapped,
        "unresolved_event_cids": adapted["unresolved"],
        "would_poison_without_remap": bool(events),
    }


def replay_projection(snapshot: dict, projection: dict | None) -> dict[str, Any]:
    result = apply_production_projection(snapshot, projection)
    live = result.get("storyboardFrames") or []
    return {
        "projected_frame_count": len(live) if isinstance(live, list) else 0,
        "legacy_cleared": projection is not None and live == [],
        "keys": sorted(result),
    }


async def _select(
    client: Any,
    table: str,
    *,
    columns: str,
    filters: dict[str, str],
) -> dict[str, Any]:
    try:
        rows = await client.select_rows(table, filters=filters, columns=columns)
        return {"ok": True, "table": table, "count": len(rows), "rows": rows}
    except Exception as exc:  # noqa: BLE001 - census failures are findings
        return {
            "ok": False,
            "table": table,
            "error": f"{type(exc).__name__}: {exc}"[:300],
            "rows": [],
            "count": 0,
        }


def _redact_job(row: dict[str, Any], frame_intents: list[dict] | None = None) -> dict[str, Any]:
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    return {
        "project_id": row.get("project_id"),
        "job_key": row.get("job_key") or row.get("id"),
        "status": row.get("status"),
        "updated_at": row.get("updated_at"),
        "attempt_count": row.get("attempt_count"),
        "origin": payload.get("worker_origin") or row.get("worker_origin"),
        "failure_cause": (payload.get("failure_cause") if isinstance(payload, dict) else None),
        "recovery": replay_recovery_targets(payload, frame_intents),
    }


async def fetch_frame_intents(client: Any, project_id: str) -> dict[str, Any]:
    runs = await _select(
        client,
        "morpheuswire_production_runs",
        columns="run_id,status,context",
        filters={"project_id": f"eq.{project_id}", "order": "updated_at.desc", "limit": "3"},
    )
    if not runs.get("ok"):
        return {"ok": False, "error": runs.get("error"), "frame_intents": []}
    for row in runs.get("rows") or []:
        refs = ((row.get("context") or {}).get("refs") or {}) if isinstance(row.get("context"), dict) else {}
        coverage = refs.get("coverage") if isinstance(refs, dict) else None
        uri = str((coverage or {}).get("durable_uri") or "")
        prefix = "supabase://project-assets/"
        if not uri.startswith(prefix):
            continue
        object_path = quote(uri[len(prefix):], safe="/")
        try:
            response = await client._request(
                "GET",
                f"/storage/v1/object/authenticated/project-assets/{object_path}",
                headers=client._headers(),
            )
            body = json.loads(response.content)
        except Exception as exc:  # noqa: BLE001 - missing coverage is a finding
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300], "frame_intents": []}
        intents = [
            {
                "frame_id": item.get("frame_id"),
                "scene_id": item.get("scene_id"),
                "evt_ids": list(item.get("evt_ids") or ([item["evt_id"]] if item.get("evt_id") else [])),
            }
            for item in (body.get("frame_intents") or [])
            if isinstance(item, dict)
        ]
        return {
            "ok": True,
            "run_id": row.get("run_id"),
            "frame_count": len(intents),
            "frame_intents": intents,
        }
    return {"ok": False, "error": "no coverage durable_uri on production runs", "frame_intents": []}


def pick_project(projects: list[dict[str, Any]], jobs: list[dict[str, Any]]) -> dict[str, Any] | None:
    named = [
        row for row in projects
        if "harbor" in str(row.get("title") or row.get("name") or "").lower()
        or "harbor" in str(row.get("id") or "").lower()
    ]
    if named:
        return named[0]
    by_id = {row.get("id"): row for row in projects if row.get("id")}
    for job in jobs:
        project = by_id.get(job.get("project_id"))
        if project:
            return project
    return projects[0] if projects else None


async def census(client: Any) -> dict[str, Any]:
    projects = await _select(
        client,
        "user_projects",
        columns="id,status,updated_at,name",
        filters={"order": "updated_at.desc", "limit": "40"},
    )
    jobs = await _select(
        client,
        "morpheuswire_pipeline_jobs",
        columns="id,project_id,job_key,status,updated_at,attempt_count,payload",
        filters={"order": "updated_at.desc", "limit": "40"},
    )
    if jobs.get("ok"):
        jobs = {**jobs, "rows": [_redact_job(row) for row in jobs.get("rows") or []]}
    workers = await _select(
        client,
        "worker_health_signals",
        columns="worker_name,version,updated_at,breaker_state",
        filters={"order": "updated_at.desc", "limit": "20"},
    )
    return {"projects": projects, "jobs": jobs, "workers": workers}


async def inspect_project(client: Any, project_id: str) -> dict[str, Any]:
    jobs = await _select(
        client,
        "morpheuswire_pipeline_jobs",
        columns="id,project_id,job_key,status,updated_at,attempt_count,payload",
        filters={
            "project_id": f"eq.{project_id}",
            "order": "updated_at.desc",
            "limit": "25",
        },
    )
    assets = await _select(
        client,
        "morpheuswire_project_assets",
        columns="logical_path,asset_kind,byte_size",
        filters={"project_id": f"eq.{project_id}", "limit": "40"},
    )
    events = await _select(
        client,
        "morpheuswire_pipeline_events",
        columns="event,level,job_key,created_at",
        filters={
            "project_id": f"eq.{project_id}",
            "level": "eq.error",
            "order": "created_at.desc",
            "limit": "20",
        },
    )
    coverage = await fetch_frame_intents(client, project_id)
    intents = coverage.get("frame_intents") or []
    redacted_jobs = [_redact_job(row, intents) for row in jobs.get("rows") or []]
    poisoned = [row for row in redacted_jobs if row["recovery"]["would_poison_without_remap"]]
    return {
        "project_id": project_id,
        "coverage": {
            "ok": coverage.get("ok"),
            "error": coverage.get("error"),
            "frame_count": coverage.get("frame_count"),
            "run_id": coverage.get("run_id"),
        },
        "jobs": {**jobs, "rows": redacted_jobs},
        "assets": {
            "ok": assets.get("ok"),
            "count": assets.get("count"),
            "error": assets.get("error"),
            "paths": [
                row.get("logical_path")
                for row in (assets.get("rows") or [])
                if isinstance(row, dict)
            ][:40],
        },
        "error_events": {
            "ok": events.get("ok"),
            "count": events.get("count"),
            "error": events.get("error"),
            "events": [
                {
                    "event": row.get("event"),
                    "job_key": row.get("job_key"),
                    "created_at": row.get("created_at"),
                }
                for row in (events.get("rows") or [])
                if isinstance(row, dict)
            ],
        },
        "event_cid_retry_jobs": poisoned,
    }


def classify_findings(report: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    origin = report.get("worker_origin")
    if origin == "railway-prod":
        findings.append({
            "class": "environment",
            "detail": "refused: MORPHEUSWIRE_WORKER_ORIGIN is railway-prod",
        })
    gateway = report.get("gateway") or {}
    if not gateway.get("ok"):
        findings.append({
            "class": "local-code",
            "detail": "loopback gateway health/ready failed or is not bound",
        })
    for name in ("projects", "jobs", "workers"):
        block = (report.get("census") or {}).get(name) or {}
        if not block.get("ok"):
            findings.append({
                "class": "production-contract",
                "detail": f"census {name}: {block.get('error') or 'failed'}",
            })
    inspected = report.get("project") or {}
    poisoned = inspected.get("event_cid_retry_jobs") or []
    unresolved = [
        item
        for job in poisoned
        for item in (job.get("recovery") or {}).get("unresolved_event_cids") or []
    ]
    mapped = [
        job for job in poisoned
        if (job.get("recovery") or {}).get("mapped_only")
        and not (job.get("recovery") or {}).get("unresolved_event_cids")
    ]
    if unresolved:
        findings.append({
            "class": "local-code",
            "detail": "job payload has evt_* retryTargets with no authored coverage mapping; paid frames dispatch must stop",
        })
    elif mapped:
        findings.append({
            "class": "local-code",
            "detail": "frame_generation still persisted evt_* retryTargets; adapter maps them to scene_* but the stored payload is the wrong namespace",
        })
    blocked = report.get("blocked_writes") or []
    if blocked:
        findings.append({
            "class": "expected-blocked-write",
            "detail": f"{len(blocked)} mutating calls intercepted",
        })
    return findings


async def run_shadow(base: str) -> dict[str, Any]:
    load_local_env()
    origin = str(os.getenv("MORPHEUSWIRE_WORKER_ORIGIN") or "").strip()
    report: dict[str, Any] = {
        "format": "ms.shadow_replay/v1",
        "ts": datetime.now(timezone.utc).isoformat(),
        "worker_origin": origin,
        "supabase_host": _host(str(os.getenv("SUPABASE_URL") or "")),
        "provider_keys_present": {
            "xai": bool(str(os.getenv("XAI_API_KEY") or "").strip()),
            "replicate": bool(str(os.getenv("REPLICATE_API_TOKEN") or "").strip()),
            "openai": bool(str(os.getenv("OPENAI_API") or "").strip()),
        },
        "gateway": gateway_smoke(base),
        "blocked_writes": [],
        "projection_replay": replay_projection(
            {"storyboardFrames": [{"id": "legacy_frame"}]},
            {
                "project_id": "shadow",
                "run_id": "shadow-run",
                "frames": [],
                "clips": [],
                "clips_complete": False,
            },
        ),
    }
    if origin == "railway-prod":
        report["ok"] = False
        report["findings"] = classify_findings(report)
        return report

    from persistence.client import SupabaseClient, SupabaseSettings

    settings = SupabaseSettings.from_env()
    if settings is None:
        report["ok"] = False
        report["census"] = {"error": "SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY missing"}
        report["findings"] = classify_findings(report)
        return report

    transport = ShadowAsyncTransport()
    http_client = httpx.AsyncClient(transport=transport, timeout=30.0)
    client = SupabaseClient(settings, http_client=http_client)
    try:
        report["census"] = await census(client)
        projects = (report["census"].get("projects") or {}).get("rows") or []
        jobs = (report["census"].get("jobs") or {}).get("rows") or []
        chosen = pick_project(projects, jobs)
        if chosen and chosen.get("id"):
            report["project"] = await inspect_project(client, str(chosen["id"]))
            report["project"]["title"] = chosen.get("title") or chosen.get("name")
            report["project"]["status"] = chosen.get("status")
        else:
            report["project"] = {"error": "no user_projects rows visible"}
    except ShadowWriteBlocked:
        pass
    finally:
        report["blocked_writes"].extend(
            f"{row['method']} {row['path']}"
            for row in transport.calls
            if row["decision"] == "block"
        )
        report["allowed_calls"] = len(
            [row for row in transport.calls if row["decision"] == "allow"]
        )
        await http_client.aclose()

    report["findings"] = classify_findings(report)
    report["ok"] = not any(
        item["class"] in {"environment"} for item in report["findings"]
    ) and origin != "railway-prod"
    return report


def write_report(report: dict[str, Any]) -> Path:
    root = Path(os.getenv("MORPHEUSWIRE_LOCAL_DATA_DIR") or "").expanduser()
    if not root:
        root = Path.home() / ".morpheuswire-local-data"
    folder = root / "validation"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    path = folder / f"{stamp}-shadow-replay.json"
    path.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only shadow replay against live APIs")
    parser.add_argument(
        "--gateway",
        default=os.getenv("VITE_API_URL") or "http://127.0.0.1:3000",
        help="Loopback gateway base URL",
    )
    args = parser.parse_args(argv)
    report = asyncio.run(run_shadow(args.gateway))
    path = write_report(report)
    print(f"shadow replay report: {path}")
    print(f"ok={report.get('ok')} origin={report.get('worker_origin')} host={report.get('supabase_host')}")
    print(f"gateway={report.get('gateway', {}).get('ok')} allowed_calls={report.get('allowed_calls', 0)}")
    for finding in report.get("findings") or []:
        print(f"- {finding['class']}: {finding['detail']}")
    if not report.get("findings"):
        print("- no findings")
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
