"""Pure helpers for Error Diagnostic Report Links (EDRL).

No router lives here so the module can be imported both by the authenticated
admin endpoints (in ``web.admin_console_api``) and by the public, unauthenticated
fetch route (``web.routes.gateway_diagnostics``) without circular imports.

The flow:
  * staff click "Diagnostic Link" on an error in the Admin Console;
  * we aggregate every recent pipeline event sharing that error's signature into
    a durable ``context`` snapshot and mint a signed token (only its hash is
    stored);
  * an external agent fetches ``/diagnostics/errors/{token}`` and receives a
    clean Markdown (or JSON) diagnostic report — no login required.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import Request

from web.admin_console.content import _request_origin
from web.admin_console.state import _DIAGNOSTIC_TOKEN_PREFIX


def new_diagnostic_token() -> str:
    return f"{_DIAGNOSTIC_TOKEN_PREFIX}{secrets.token_urlsafe(24)}"


def hash_diagnostic_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def diagnostic_link_url(request: Request, token: str) -> str:
    return f"{_request_origin(request)}/diagnostics/errors/{token}"


def error_signature(error_type: Any, event: Any, phase: Any) -> str:
    """Stable cross-project signature for an error.

    Deliberately drops project_id (unlike core.logging._dedup_key) so the same
    failure showing up across many projects collapses into one report.
    """
    raw = "|".join(str(part or "").strip().lower() for part in (error_type, event, phase))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# Common keys that pipeline event `details` payloads use to point at code.
_FILE_KEYS = ("file", "path", "filename", "file_path", "module", "source")
_COMPONENT_KEYS = ("component", "function", "func", "operation", "step", "stage")


def _occurrences(event: dict[str, Any]) -> int:
    try:
        return max(1, int(event.get("repeat_count") or 1))
    except (TypeError, ValueError):
        return 1


def _truncate(value: Any, limit: int = 280) -> str:
    text = str(value or "").strip().replace("\n", " ")
    return text[:limit] + ("…" if len(text) > limit else "")


def _recommended_next_steps(failure_cause: str, sample_message: str, top_phase: str | None) -> list[str]:
    """Deterministic heuristics keyed off the failure cause — no LLM call."""
    haystack = f"{failure_cause} {sample_message}".lower()
    steps: list[str] = []

    if any(k in haystack for k in ("timeout", "timed out", "deadline")):
        steps.append(
            "Investigate upstream latency: confirm the called service is responding within the "
            "expected window and consider raising the timeout or adding bounded retries."
        )
    if any(k in haystack for k in ("rate limit", "ratelimit", "429", "quota", "throttl")):
        steps.append(
            "This looks rate-limit/quota related: add exponential backoff and verify the account "
            "tier or per-minute limits for the upstream provider."
        )
    if any(k in haystack for k in ("auth", "401", "403", "unauthorized", "forbidden", "token", "credential")):
        steps.append(
            "Check authentication: verify the API key/token is present, unexpired, and scoped "
            "correctly for this operation."
        )
    if any(k in haystack for k in ("memory", "oom", "out of memory", "killed")):
        steps.append(
            "Resource pressure suspected: review memory limits for the worker and the size of the "
            "payload being processed."
        )
    if any(k in haystack for k in ("connection", "network", "econn", "refused", "reset", "dns", "socket")):
        steps.append(
            "Connectivity issue suspected: confirm the dependent host is reachable and add retry "
            "with backoff for transient network failures."
        )
    if any(k in haystack for k in ("json", "parse", "decode", "schema", "validation", "unexpected")):
        steps.append(
            "Payload/parse mismatch suspected: validate the upstream response shape against what "
            "the parser expects and log a sample of the offending payload."
        )

    if top_phase:
        steps.append(f"Start in the `{top_phase}` phase code path, where this error occurs most often.")
    steps.append("Reproduce with the sample message below, then walk the recent occurrences for the common trigger.")
    return steps


def build_diagnostic_context(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate a signature's pipeline events into a structured report payload."""
    events = list(events or [])

    failure_cause = ""
    title = ""
    sample_message = ""
    for evt in events:
        if not failure_cause:
            failure_cause = str(evt.get("error_type") or evt.get("event") or "").strip()
        if not sample_message and evt.get("message"):
            sample_message = str(evt.get("message"))
        if failure_cause and sample_message:
            break
    if not title:
        title = failure_cause or "Unclassified error"

    total_occurrences = sum(_occurrences(e) for e in events)
    open_count = sum(1 for e in events if not e.get("resolved_at"))

    project_ids: list[str] = []
    for evt in events:
        pid = evt.get("project_id")
        if pid and str(pid) not in project_ids:
            project_ids.append(str(pid))

    phase_counts: dict[str, int] = {}
    for evt in events:
        phase = str(evt.get("phase") or "unknown")
        phase_counts[phase] = phase_counts.get(phase, 0) + _occurrences(evt)
    affected_phases = sorted(
        ({"phase": k, "count": v} for k, v in phase_counts.items()),
        key=lambda x: x["count"],
        reverse=True,
    )

    timestamps = [str(e.get("created_at")) for e in events if e.get("created_at")]
    last_seen_values = [str(e.get("last_seen_at") or e.get("created_at")) for e in events if e.get("created_at")]
    first_seen = min(timestamps) if timestamps else None
    last_seen = max(last_seen_values) if last_seen_values else None

    files: list[str] = []
    components: list[str] = []
    for evt in events:
        details = evt.get("details")
        if not isinstance(details, dict):
            continue
        for key in _FILE_KEYS:
            val = details.get(key)
            if val and str(val) not in files:
                files.append(str(val))
        for key in _COMPONENT_KEYS:
            val = details.get(key)
            if val and str(val) not in components:
                components.append(str(val))

    recent_sorted = sorted(events, key=lambda e: str(e.get("created_at") or ""), reverse=True)
    recent_occurrences = [
        {
            "created_at": e.get("created_at"),
            "project_id": e.get("project_id"),
            "phase": e.get("phase"),
            "level": e.get("level"),
            "message": _truncate(e.get("message")),
        }
        for e in recent_sorted[:5]
    ]

    top_phase = affected_phases[0]["phase"] if affected_phases else None
    metrics = {
        "total_occurrences": total_occurrences,
        "distinct_events": len(events),
        "unique_projects": len(project_ids),
        "open_count": open_count,
        "first_seen": first_seen,
        "last_seen": last_seen,
    }

    return {
        "title": title,
        "failure_cause": failure_cause or "unknown",
        "sample_message": sample_message,
        "metrics": metrics,
        "affected_phases": affected_phases[:10],
        "affected_projects": project_ids,
        "affected_files": files[:25],
        "affected_components": components[:25],
        "recent_occurrences": recent_occurrences,
        "recommended_next_steps": _recommended_next_steps(failure_cause, sample_message, top_phase),
    }


def render_diagnostic_markdown(report_row: dict[str, Any]) -> str:
    """Render a stored diagnostic report row into an AI-ready Markdown report."""
    context = report_row.get("context")
    if not isinstance(context, dict):
        context = {}
    metrics = context.get("metrics") if isinstance(context.get("metrics"), dict) else {}

    title = str(context.get("title") or report_row.get("title") or "Diagnostic report")
    failure_cause = str(context.get("failure_cause") or report_row.get("failure_cause") or "unknown")

    lines: list[str] = []
    lines.append(f"# Diagnostic Report: {title}")
    lines.append("")
    lines.append("## Summary")
    lines.append(
        f"Failure cause **`{failure_cause}`** observed "
        f"{metrics.get('total_occurrences', 0)} time(s) across "
        f"{metrics.get('unique_projects', 0)} project(s), "
        f"{metrics.get('open_count', 0)} still unresolved. "
        f"First seen {metrics.get('first_seen') or 'n/a'}; "
        f"last seen {metrics.get('last_seen') or 'n/a'}."
    )
    sample_message = str(context.get("sample_message") or "").strip()
    if sample_message:
        lines.append("")
        lines.append("> " + sample_message.replace("\n", "\n> "))

    lines.append("")
    lines.append("## Occurrence Metrics")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("| --- | --- |")
    lines.append(f"| Total occurrences | {metrics.get('total_occurrences', 0)} |")
    lines.append(f"| Distinct events | {metrics.get('distinct_events', 0)} |")
    lines.append(f"| Unique projects | {metrics.get('unique_projects', 0)} |")
    lines.append(f"| Open (unresolved) | {metrics.get('open_count', 0)} |")
    lines.append(f"| First seen | {metrics.get('first_seen') or 'n/a'} |")
    lines.append(f"| Last seen | {metrics.get('last_seen') or 'n/a'} |")

    lines.append("")
    lines.append("## Top Affected Operations")
    phases = context.get("affected_phases") or []
    if phases:
        lines.append("")
        lines.append("| Phase | Occurrences |")
        lines.append("| --- | --- |")
        for item in phases:
            if isinstance(item, dict):
                lines.append(f"| {item.get('phase', 'unknown')} | {item.get('count', 0)} |")
    else:
        lines.append("")
        lines.append("_No phase attribution available._")

    lines.append("")
    lines.append("## Affected Files & Components")
    files = context.get("affected_files") or []
    components = context.get("affected_components") or []
    if files or components:
        for path in files:
            lines.append(f"- `{path}`")
        for comp in components:
            lines.append(f"- {comp}")
    else:
        lines.append("_No file or component metadata captured in the error details._")

    lines.append("")
    lines.append("## Recent Occurrences")
    recent = context.get("recent_occurrences") or []
    if recent:
        lines.append("")
        lines.append("| Time | Project | Phase | Level | Message |")
        lines.append("| --- | --- | --- | --- | --- |")
        for item in recent:
            if not isinstance(item, dict):
                continue
            safe_message = str(item.get("message") or "").replace("|", "\\|")
            lines.append(
                f"| {item.get('created_at') or ''} | {item.get('project_id') or ''} | "
                f"{item.get('phase') or ''} | {item.get('level') or ''} | "
                f"{safe_message} |"
            )
    else:
        lines.append("")
        lines.append("_No recent occurrences recorded._")

    lines.append("")
    lines.append("## Diagnostic Context (JSON)")
    lines.append("")
    lines.append("```json")
    lines.append(json.dumps(context, indent=2, default=str, ensure_ascii=False))
    lines.append("```")

    lines.append("")
    lines.append("## Recommended Next Steps")
    steps = context.get("recommended_next_steps") or []
    if steps:
        for idx, step in enumerate(steps, start=1):
            lines.append(f"{idx}. {step}")
    else:
        lines.append("_No automated recommendations available._")

    generated = report_row.get("created_at") or datetime.now(timezone.utc).isoformat()
    lines.append("")
    lines.append("---")
    lines.append(f"_Report generated {generated}. This link works without login._")

    return "\n".join(lines)
