"""Integrity analysis and portable reports for the local workflow ledger.

The recorder captures facts; this module asks whether those facts agree with
the manifest, filesystem, telemetry, and native-3D handoff.  It also supports
an inventory-only scan of older projects, so the Studio can expose silent
handoff failures before a new ledger-backed run has occurred.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import statistics
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from observability.pii_redactor import redact_payload
from pipeline.kernel.workflow_ledger import (
    LEDGER_REL_PATH,
    REPORT_JSON_REL_PATH,
    REPORT_MD_REL_PATH,
    STAGE_DEFINITIONS,
)

REPORT_SCHEMA_VERSION = "morpheus.workflow_observability/v2"
_SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}
_JSON_FIELDS = {
    "host_json": "host",
    "config_json": "config",
    "metadata_json": "metadata",
    "issues_json": "issues",
    "result_artifact_ids_json": "resultArtifactIds",
    "diagnostics_json": "diagnostics",
    "details_json": "details",
    "evidence_json": "evidence",
}
_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|secret|password)=([^\s&]+)"
)
_SECRET_PREFIX_RE = re.compile(r"\b(?:sk|pk|whsec|xai|r8)_[A-Za-z0-9_-]{12,}\b")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _camel(name: str) -> str:
    head, *tail = name.split("_")
    return head + "".join(part[:1].upper() + part[1:] for part in tail)


def _deep_redact(value: Any) -> Any:
    if isinstance(value, dict):
        shallow = redact_payload(value)
        return {key: _deep_redact(item) for key, item in shallow.items()}
    if isinstance(value, list):
        return [_deep_redact(item) for item in value]
    if isinstance(value, str):
        masked = _SECRET_ASSIGNMENT_RE.sub(r"\1=[REDACTED]", value)
        return _SECRET_PREFIX_RE.sub("[REDACTED]", masked)
    return value


def _clean_row(row: sqlite3.Row | Mapping[str, Any]) -> dict[str, Any]:
    raw = dict(row)
    cleaned: dict[str, Any] = {}
    for key, value in raw.items():
        if key in _JSON_FIELDS:
            target = _JSON_FIELDS[key]
            try:
                cleaned[target] = json.loads(value or "{}")
            except (TypeError, json.JSONDecodeError):
                cleaned[target] = {} if key != "issues_json" else []
            continue
        if key in {"dry_run", "exists_now"}:
            cleaned[_camel(key)] = bool(value)
            continue
        cleaned[_camel(key)] = value
    return _deep_redact(cleaned)


def _connect(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(str(db_path), timeout=5.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=5000")
    return connection


def _table_exists(connection: sqlite3.Connection, table: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def _read_json(path: Path, fallback: Any = None) -> Any:
    if not path.is_file():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return fallback


def _read_jsonl(path: Path, *, limit: int = 400) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    payload = {"level": "ERROR", "event": "malformed_log_line", "message": line[:500]}
                if isinstance(payload, dict):
                    rows.append(_deep_redact(payload))
    except OSError:
        return []
    return rows[-limit:]


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _kind(rel: str) -> str:
    value = rel.lower()
    if "spatial/constructs/" in value:
        return "location_construct"
    if "spatial/acts/" in value and value.endswith("act_frame.json"):
        return "act_frame"
    if "frames/grounding/" in value:
        return "frame_grounding"
    if value.startswith("frames/prompts/"):
        return "frame_prompt"
    if value.startswith("frames/ref_packs/"):
        return "frame_reference_pack"
    if value.startswith("frames/composed/"):
        return "frame_image"
    if value.startswith("locations/"):
        return "location_asset"
    if value.startswith("cast/"):
        return "cast_asset"
    if value.startswith("props/"):
        return "prop_asset"
    if value.startswith("video/clips/"):
        return "video_clip"
    if value.startswith("video/export/"):
        return "video_export"
    if value.startswith("video/prompts/"):
        return "video_prompt"
    if value.startswith("graph/"):
        return "graph"
    if value.startswith("creative_output/"):
        return "creative_output"
    if value.startswith("reports/"):
        return "report"
    return "project_file"


def _safe_inventory_path(project_dir: Path, path: Path) -> str | None:
    try:
        rel = path.resolve().relative_to(project_dir.resolve()).as_posix()
    except (OSError, ValueError):
        return None
    lower = rel.lower()
    parts = {part.lower() for part in Path(rel).parts}
    name = path.name.lower()
    if parts.intersection({".cache", "__pycache__", ".git"}):
        return None
    if lower.startswith(("logs/", "observability/")):
        return None
    if name.startswith(".env") or name in {"credentials.json", "secrets.json"}:
        return None
    if path.suffix.lower() in {".pem", ".key", ".p12", ".sqlite", ".sqlite3", ".db"}:
        return None
    return rel


def _inventory_artifacts(project_dir: Path, *, limit: int = 10_000) -> list[dict[str, Any]]:
    patterns: set[str] = {"project_manifest.json"}
    for definition in STAGE_DEFINITIONS.values():
        patterns.update(definition.input_patterns)
        patterns.update(definition.output_patterns)
    found: dict[str, Path] = {}
    for pattern in sorted(patterns):
        candidates = project_dir.glob(pattern) if any(ch in pattern for ch in "*?[") else [project_dir / pattern]
        for path in candidates:
            if not path.is_file():
                continue
            rel = _safe_inventory_path(project_dir, path)
            if rel:
                found[rel] = path
            if len(found) >= limit:
                break
        if len(found) >= limit:
            break

    artifacts: list[dict[str, Any]] = []
    text_suffixes = {".json", ".md", ".txt", ".yaml", ".yml", ".srt", ".vtt"}
    for rel, path in sorted(found.items()):
        try:
            stat = path.stat()
        except OSError:
            continue
        content_hash: str | None = None
        hash_state = "deferred_media"
        if path.suffix.lower() in text_suffixes and stat.st_size <= 16 * 1024 * 1024:
            try:
                content_hash = _sha256(path)
                hash_state = "full"
            except OSError:
                hash_state = "unavailable"
        artifacts.append(
            {
                "artifactId": "inventory_" + hashlib.sha256(rel.encode("utf-8")).hexdigest()[:24],
                "stageKey": "inventory",
                "role": "observed",
                "relPath": rel,
                "artifactKind": _kind(rel),
                "contentSha256": content_hash,
                "hashState": hash_state,
                "sizeBytes": int(stat.st_size),
                "modifiedAt": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                "existsNow": True,
            }
        )
    return artifacts


def _manifest_stages(project_dir: Path) -> list[dict[str, Any]]:
    manifest = _read_json(project_dir / "project_manifest.json", {})
    phases = manifest.get("phases") if isinstance(manifest, Mapping) else {}
    phases = phases if isinstance(phases, Mapping) else {}
    rows: list[dict[str, Any]] = []
    for phase_number, definition in STAGE_DEFINITIONS.items():
        state = phases.get(f"phase_{phase_number}")
        state = state if isinstance(state, Mapping) else {}
        rows.append(
            {
                "stageRunId": None,
                "stageKey": definition.key,
                "phaseNumber": phase_number,
                "label": definition.label,
                "status": str(state.get("status") or "not_recorded"),
                "startedAt": state.get("startedAt") or state.get("started_at"),
                "finishedAt": state.get("completedAt") or state.get("completed_at"),
                "durationSeconds": state.get("durationSeconds") or state.get("duration_seconds"),
                "inputArtifactCount": 0,
                "outputArtifactCount": 0,
                "issues": [],
                "source": "manifest",
            }
        )
    return rows


def _enrich_failure_context(project_dir: Path, ledger: dict[str, Any]) -> None:
    """Project manifest block details are more useful than a caught SystemExit.

    Several legacy phase drivers persist a precise blocked reason and then call
    the CLI ``fail()`` helper, which raises ``SystemExit(1)``. The ledger sees
    the terminal exception correctly, but without this reconciliation the UI
    would only show ``SystemExit: 1`` while the actual cause sat next door in
    ``project_manifest.json``.
    """

    manifest = _read_json(project_dir / "project_manifest.json", {})
    phases = manifest.get("phases") if isinstance(manifest, Mapping) else {}
    if not isinstance(phases, Mapping):
        return

    enriched: list[dict[str, Any]] = []
    for stage in list(ledger.get("stages") or []):
        if not isinstance(stage, dict):
            continue
        if str(stage.get("status") or "") not in {"failed", "blocked", "cancelled"}:
            continue
        phase_number = int(stage.get("phaseNumber") or 0)
        state = phases.get(f"phase_{phase_number}")
        if not isinstance(state, Mapping):
            continue
        details = state.get("blockedDetails") or state.get("blocked_details")
        if not isinstance(details, Mapping):
            details = {}
        message = str(details.get("message") or "").strip()
        reason = str(state.get("blockedReason") or state.get("blocked_reason") or "").strip()
        if not message and not reason:
            continue
        if message:
            project_text = str(project_dir)
            escaped_project_text = project_text.replace("\\", "\\\\")
            safe_message = message.replace(escaped_project_text, "<project>").replace(project_text, "<project>")
            safe_message = safe_message.replace("\\\\", "\\")
        else:
            safe_message = reason
        recorded_error = {
            "type": stage.get("errorType"),
            "message": stage.get("errorMessage"),
        }
        stage["errorType"] = str(details.get("errorType") or details.get("error_type") or stage.get("errorType") or "PhaseBlocked")
        stage["errorMessage"] = safe_message
        diagnostics = dict(stage.get("diagnostics") or {})
        diagnostics["manifestBlock"] = {
            "reason": reason,
            "details": {**dict(details), "message": safe_message},
            "recordedError": recorded_error,
        }
        stage["diagnostics"] = diagnostics
        enriched.append(stage)

    run = ledger.get("run")
    if isinstance(run, dict) and str(run.get("status") or "") == "failed" and enriched:
        terminal = enriched[-1]
        run["errorType"] = terminal.get("errorType")
        run["errorMessage"] = terminal.get("errorMessage")
        for historical in list(ledger.get("runs") or []):
            if isinstance(historical, dict) and historical.get("runId") == run.get("runId"):
                historical["errorType"] = run.get("errorType")
                historical["errorMessage"] = run.get("errorMessage")


def _load_ledger(
    project_dir: Path,
    *,
    run_id: str | None,
) -> dict[str, Any]:
    db_path = project_dir / LEDGER_REL_PATH
    if not db_path.is_file():
        return {
            "run": None,
            "runs": [],
            "stages": [],
            "workItems": [],
            "attempts": [],
            "artifacts": [],
            "edges": [],
            "events": [],
            "storedAnomalies": [],
        }
    try:
        with _connect(db_path) as connection:
            if not _table_exists(connection, "pipeline_runs"):
                return {}
            if run_id:
                run_row = connection.execute(
                    "SELECT * FROM pipeline_runs WHERE run_id=?", (run_id,)
                ).fetchone()
            else:
                run_row = connection.execute(
                    "SELECT * FROM pipeline_runs ORDER BY started_at DESC LIMIT 1"
                ).fetchone()
            selected_run_id = str(run_row["run_id"]) if run_row else ""
            runs = connection.execute(
                "SELECT * FROM pipeline_runs ORDER BY started_at DESC LIMIT 25"
            ).fetchall()
            if not selected_run_id:
                return {
                    "run": None,
                    "runs": [_clean_row(row) for row in runs],
                    "stages": [],
                    "workItems": [],
                    "attempts": [],
                    "artifacts": [],
                    "edges": [],
                    "events": [],
                    "storedAnomalies": [],
                }
            stages = connection.execute(
                "SELECT * FROM stage_runs WHERE run_id=? ORDER BY phase_number", (selected_run_id,)
            ).fetchall()
            items = connection.execute(
                "SELECT * FROM work_items WHERE run_id=? ORDER BY stage_key, created_at", (selected_run_id,)
            ).fetchall()
            attempts = connection.execute(
                """
                SELECT a.* FROM work_attempts a
                JOIN work_items i ON i.work_item_id=a.work_item_id
                WHERE i.run_id=? ORDER BY a.started_at
                """,
                (selected_run_id,),
            ).fetchall()
            artifacts = connection.execute(
                "SELECT * FROM artifacts WHERE run_id=? ORDER BY stage_key, role, rel_path",
                (selected_run_id,),
            ).fetchall()
            edges = connection.execute(
                "SELECT * FROM artifact_edges WHERE run_id=? ORDER BY created_at",
                (selected_run_id,),
            ).fetchall()
            events = connection.execute(
                """
                SELECT * FROM workflow_events WHERE run_id=?
                ORDER BY timestamp DESC LIMIT 200
                """,
                (selected_run_id,),
            ).fetchall()
            stored = connection.execute(
                """
                SELECT * FROM anomalies WHERE run_id=?
                ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END,
                         detected_at DESC
                """,
                (selected_run_id,),
            ).fetchall()
    except (OSError, sqlite3.Error):
        return {}
    return {
        "run": _clean_row(run_row) if run_row else None,
        "runs": [_clean_row(row) for row in runs],
        "stages": [_clean_row(row) for row in stages],
        "workItems": [_clean_row(row) for row in items],
        "attempts": [_clean_row(row) for row in attempts],
        "artifacts": [_clean_row(row) for row in artifacts],
        "edges": [_clean_row(row) for row in edges],
        "events": [_clean_row(row) for row in events],
        "storedAnomalies": [_clean_row(row) for row in stored],
    }


def _anomaly(
    severity: str,
    code: str,
    title: str,
    message: str,
    *,
    stage_run_id: str | None = None,
    evidence: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    clean_evidence = _deep_redact(dict(evidence or {}))
    stable = json.dumps([severity, code, stage_run_id, message, clean_evidence], sort_keys=True, default=str)
    return {
        "anomalyId": "anom_" + hashlib.sha256(stable.encode("utf-8")).hexdigest()[:24],
        "detectedAt": _utc_now(),
        "severity": severity,
        "code": code,
        "title": title,
        "message": message,
        "stageRunId": stage_run_id,
        "evidence": clean_evidence,
    }


def _first_text(mapping: Mapping[str, Any], *keys: str) -> str:
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _storyatom_execution_audit(
    project_dir: Path,
    ledger: Mapping[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Read package decision/revision evidence without exposing provider data."""
    production = _read_json(project_dir / "graph" / "production_state.json", {})
    production = production if isinstance(production, Mapping) else {}
    meta = production.get("meta") if isinstance(production.get("meta"), Mapping) else {}
    current_revision = _first_text(
        meta,
        "current_authoring_revision",
        "currentAuthoringRevision",
        "authoring_revision",
        "authoringRevision",
    )

    manifest_revisions: dict[str, str] = {}
    story_root = project_dir / "story_atom"
    manifest_paths = (
        sorted(story_root.glob("**/graph/generation_packages*.json"))
        if story_root.is_dir()
        else []
    )
    for path in manifest_paths[:40]:
        payload = _read_json(path, {})
        if not isinstance(payload, Mapping):
            continue
        revision = _first_text(payload, "authoring_revision", "authoringRevision")
        for package in payload.get("packages") or []:
            if not isinstance(package, Mapping):
                continue
            package_id = _first_text(
                package,
                "package_id",
                "clip_id",
                "frame_id",
                "page_id",
                "cast_id",
            )
            if package_id and revision:
                manifest_revisions[package_id] = revision

    decisions: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    artifacts = production.get("artifacts")
    artifacts = artifacts if isinstance(artifacts, Mapping) else {}
    if not current_revision:
        current_revision = next(
            (
                _first_text(row, "current_authoring_revision", "currentAuthoringRevision")
                for row in artifacts.values()
                if isinstance(row, Mapping)
                and _first_text(row, "current_authoring_revision", "currentAuthoringRevision")
            ),
            "",
        )
    for cid, raw in artifacts.items():
        if not isinstance(raw, Mapping):
            continue
        package_id = _first_text(raw, "package_id", "packageId")
        package_kind = _first_text(raw, "package_kind", "packageKind")
        package_digest = _first_text(raw, "input_package_hash", "inputPackageHash")
        if not (package_id or package_kind or package_digest):
            continue
        item_id = str(cid)
        package_id = package_id or item_id
        status = _first_text(raw, "status").lower() or "unknown"
        input_revision = _first_text(
            raw,
            "input_authoring_revision",
            "inputAuthoringRevision",
        )
        package_revision = manifest_revisions.get(package_id, "") or _first_text(
            raw,
            "package_authoring_revision",
            "packageAuthoringRevision",
        ) or input_revision
        row_current_revision = _first_text(
            raw,
            "current_authoring_revision",
            "currentAuthoringRevision",
        ) or current_revision
        expected_revision = _first_text(
            raw,
            "job_expected_authoring_revision",
            "jobExpectedAuthoringRevision",
            "expected_authoring_revision",
            "expectedAuthoringRevision",
        )
        artifact_revision = _first_text(
            raw,
            "artifact_authoring_revision",
            "artifactAuthoringRevision",
            "authoring_revision",
            "authoringRevision",
        )
        comparison_target = (
            expected_revision or input_revision or package_revision or artifact_revision
        )
        revision_match = (
            row_current_revision == comparison_target
            if row_current_revision and comparison_target
            else None
        )
        alias_of = _first_text(raw, "artifact_alias_of", "artifactAliasOf")
        raw_decision_code = _first_text(
            raw,
            "decision_code",
            "decisionCode",
            "reason_code",
            "reasonCode",
            "stale_reason",
        )
        decision_code = (
            raw_decision_code
            if re.fullmatch(r"[a-z][a-z0-9_]{1,79}", raw_decision_code)
            else "package_stale"
            if raw_decision_code
            else ""
        )
        if revision_match is False and not alias_of:
            decision_code = decision_code or "authoring_revision_mismatch"
        readiness = _first_text(raw, "readiness", "package_readiness", "packageReadiness")
        if not readiness:
            readiness = (
                "stale"
                if status in {"stale", "dirty", "invalidated"} or revision_match is False
                else "complete"
                if status in {"complete", "completed", "success", "succeeded"}
                else "failed"
                if status in {"failed", "error"}
                else status
            )
        display_message = {
            "stale": "Story changes require a refreshed generation plan.",
            "failed": "This package stopped before it finished.",
            "complete": "This package output is current.",
            "queued": "This package is waiting in the queue.",
            "generating": "This package is being generated.",
        }.get(readiness, "This package is waiting for its next decision.")
        decisions.append(
            {
                "itemId": item_id,
                "packageId": package_id,
                "packageKind": package_kind or None,
                "status": status,
                "readiness": readiness,
                "reasonCode": decision_code or None,
                "displayMessage": display_message,
                "selectedLane": _first_text(
                    raw,
                    "selected_execution_lane",
                    "selectedExecutionLane",
                    "execution_lane",
                    "executionLane",
                )
                or None,
                "artifactAliasOf": alias_of or None,
                "authoritative": not bool(alias_of),
                "jobKey": _first_text(raw, "job_key", "jobKey") or None,
                "runId": _first_text(raw, "run_id", "runId") or None,
                "retryId": _first_text(raw, "retry_id", "retryId", "attempt_id", "attemptId")
                or None,
                "revisions": {
                    "current": row_current_revision or None,
                    "package": package_revision or None,
                    "input": input_revision or None,
                    "expected": expected_revision or None,
                    "artifact": artifact_revision or None,
                    "match": revision_match,
                },
                "fingerprints": {
                    "package": package_digest or None,
                    "references": _first_text(
                        raw, "reference_binding_hash", "referenceBindingHash"
                    )
                    or None,
                },
                "timestamps": {
                    "plannedAt": raw.get("planned_at") or raw.get("plannedAt"),
                    "startedAt": raw.get("started_at") or raw.get("startedAt"),
                    "completedAt": raw.get("completed_at") or raw.get("completedAt"),
                    "decidedAt": raw.get("decision_at") or raw.get("decisionAt"),
                },
                "source": "production_state",
            }
        )
        if revision_match is False:
            findings.append(
                _anomaly(
                    "critical",
                    "storyatom_authoring_revision_mismatch",
                    "Package decision used an older story revision",
                    f"{package_id} does not match the current Story Atom authoring revision.",
                    evidence={
                        "packageId": package_id,
                        "currentRevision": row_current_revision,
                        "packageRevision": package_revision or None,
                        "inputRevision": input_revision or None,
                        "expectedRevision": expected_revision or None,
                        "artifactRevision": artifact_revision or None,
                    },
                )
            )
        if alias_of and status in {"complete", "completed", "success", "succeeded"}:
            canonical = artifacts.get(alias_of)
            canonical_status = (
                _first_text(canonical, "status").lower()
                if isinstance(canonical, Mapping)
                else ""
            )
            if canonical_status not in {"complete", "completed", "success", "succeeded"}:
                findings.append(
                    _anomaly(
                        "warning",
                        "storyatom_alias_completion_not_authoritative",
                        "Artifact alias is complete without a current canonical package row",
                        f"{item_id} is a lookup-only alias and cannot certify {alias_of} complete.",
                        evidence={
                            "aliasId": item_id,
                            "canonicalId": alias_of,
                            "canonicalStatus": canonical_status or None,
                        },
                    )
                )
        if (
            not alias_of
            and status in {"complete", "completed", "success", "succeeded"}
            and not package_digest
        ):
            findings.append(
                _anomaly(
                    "warning",
                    "storyatom_package_fingerprint_missing",
                    "Completed package has no input fingerprint",
                    f"{package_id} is marked complete without a package hash.",
                    evidence={"packageId": package_id, "itemId": item_id},
                )
            )

    package_events: list[dict[str, Any]] = []
    for event in ledger.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        event_name = _first_text(event, "eventType", "event", "kind").lower()
        details = event.get("details") if isinstance(event.get("details"), Mapping) else {}
        if "package" not in event_name and not any(
            key in details for key in ("packageId", "package_id", "authoringRevision", "authoring_revision")
        ):
            continue
        package_events.append(_deep_redact(dict(event)))

    aligned = sum(
        1 for item in decisions if (item.get("revisions") or {}).get("match") is True
    )
    mismatched = sum(
        1 for item in decisions if (item.get("revisions") or {}).get("match") is False
    )
    unknown = len(decisions) - aligned - mismatched
    return (
        {
            "currentAuthoringRevision": current_revision or None,
            "summary": {
                "decisions": len(decisions),
                "aligned": aligned,
                "mismatched": mismatched,
                "unknown": unknown,
            },
            "decisions": decisions[:1000],
            "events": package_events[:200],
        },
        findings,
    )


def _native_audit(project_dir: Path) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    graph_path = project_dir / "graph" / "narrative_graph.json"
    if not graph_path.is_file():
        return None, []
    try:
        from scripts.audit_native3d_handoff import audit_project

        report = audit_project(project_dir)
        report.pop("project_dir", None)
    except Exception as exc:  # noqa: BLE001 - analysis must remain available
        return None, [
            _anomaly(
                "critical",
                "native3d_audit_failed",
                "Native 3D handoff could not be audited",
                f"The graph exists, but the native handoff audit failed: {type(exc).__name__}: {exc}",
            )
        ]

    findings: list[dict[str, Any]] = []
    frames = report.get("frames") or {}
    total = int(frames.get("total") or 0)
    if int((report.get("camera_facing") or {}).get("mismatch_count") or 0):
        findings.append(
            _anomaly(
                "critical",
                "native3d_camera_facing_mismatch",
                "Authored camera facing was changed downstream",
                f"{(report.get('camera_facing') or {}).get('mismatch_count')} frame(s) disagree with authored camera facing.",
                evidence={"mismatches": (report.get("camera_facing") or {}).get("mismatches", [])[:25]},
            )
        )
    lineage_errors = list(report.get("lineage_errors") or [])
    if lineage_errors:
        findings.append(
            _anomaly(
                "critical",
                "native3d_lineage_invalid",
                "ActFrame lineage is broken",
                f"{len(lineage_errors)} ActFrame lineage error(s) were found.",
                evidence={"errors": lineage_errors[:25]},
            )
        )
    for field, code, label in (
        ("with_act_frame", "native3d_act_frame_missing", "ActFrames"),
        ("with_spatial_grounding", "native3d_grounding_missing", "spatial grounding"),
    ):
        count = int(frames.get(field) or 0)
        if total and count < total:
            findings.append(
                _anomaly(
                    "critical",
                    code,
                    f"Native {label} did not reach every frame",
                    f"Only {count} of {total} frames carry {label}.",
                    evidence={"observed": count, "expected": total},
                )
            )
    locations = report.get("locations") or {}
    missing_constructs = list(locations.get("missing_world_constructs") or [])
    if missing_constructs:
        findings.append(
            _anomaly(
                "critical",
                "native3d_location_construct_missing",
                "Frame locations are missing native constructs",
                f"{len(missing_constructs)} required location construct(s) are absent from the spatial world.",
                evidence={"locationIds": missing_constructs[:50]},
            )
        )
    prompts = report.get("image_prompts") or {}
    found = int(prompts.get("found") or 0)
    attached = int(prompts.get("with_native_previs") or 0)
    if found and attached < found:
        findings.append(
            _anomaly(
                "critical",
                "native3d_previs_not_conditioning_prompt",
                "Frame prompts dropped native previs",
                f"Only {attached} of {found} frame image prompts attach a native camera previs.",
                evidence={"frameIds": list(prompts.get("missing_native_previs") or [])[:50]},
            )
        )
    return report, findings


def _verify_artifacts(
    project_dir: Path,
    artifacts: list[dict[str, Any]],
    *,
    verify_hashes: bool,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for artifact in artifacts:
        rel = str(artifact.get("relPath") or "")
        if not rel:
            continue
        path = (project_dir / rel).resolve()
        try:
            path.relative_to(project_dir.resolve())
        except ValueError:
            findings.append(
                _anomaly(
                    "critical",
                    "artifact_path_escape",
                    "Artifact path escapes the project",
                    f"The ledger contains a non-project artifact path: {rel}",
                    evidence={"artifactId": artifact.get("artifactId")},
                )
            )
            continue
        if not path.is_file():
            findings.append(
                _anomaly(
                    "critical",
                    "artifact_missing",
                    "Recorded artifact is missing",
                    f"{rel} was recorded as an output but no longer exists.",
                    evidence={"artifactId": artifact.get("artifactId"), "stageKey": artifact.get("stageKey")},
                )
            )
            artifact["existsNow"] = False
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        recorded_size = int(artifact.get("sizeBytes") or 0)
        if recorded_size and size != recorded_size:
            findings.append(
                _anomaly(
                    "critical",
                    "artifact_size_changed",
                    "Artifact changed after it was recorded",
                    f"{rel} is {size} bytes now; the ledger recorded {recorded_size} bytes.",
                    evidence={"artifactId": artifact.get("artifactId")},
                )
            )
        expected_hash = str(artifact.get("contentSha256") or "")
        if verify_hashes and expected_hash and size <= 256 * 1024 * 1024:
            try:
                current_hash = _sha256(path)
            except OSError:
                continue
            if current_hash != expected_hash:
                findings.append(
                    _anomaly(
                        "critical",
                        "artifact_hash_mismatch",
                        "Artifact content hash no longer matches",
                        f"{rel} failed SHA-256 verification.",
                        evidence={"artifactId": artifact.get("artifactId")},
                    )
                )
    return findings


def _quality_gate_issues(project_dir: Path, phase_number: int) -> list[str]:
    try:
        from pipeline.phase_reuse import phase_reuse_status

        reusable, issues = phase_reuse_status(phase_number, project_dir)
        return [] if reusable else [str(item) for item in issues]
    except Exception as exc:  # noqa: BLE001
        return [f"quality gate check failed: {type(exc).__name__}: {exc}"]


def _integrity_anomalies(
    project_dir: Path,
    ledger: dict[str, Any],
    telemetry: list[dict[str, Any]],
    native_findings: list[dict[str, Any]],
    *,
    verify_hashes: bool,
) -> list[dict[str, Any]]:
    run = ledger.get("run") if isinstance(ledger, Mapping) else None
    stages = list(ledger.get("stages") or [])
    artifacts = list(ledger.get("artifacts") or [])
    runs = list(ledger.get("runs") or [])
    findings = list(native_findings)

    if run and str(run.get("configuredMode") or "") == "primary" and str(run.get("claimAuthority")) == "jobs":
        findings.append(
            _anomaly(
                "critical",
                "ledger_primary_not_cut_over",
                "Primary ledger mode is not active",
                "The environment requested primary mode, but pipeline jobs still own claim authority. Use shadow until cutover is implemented.",
            )
        )

    run_status = str((run or {}).get("status") or "")
    terminal_failure_stages = [stage for stage in stages if stage.get("status") in {"failed", "cancelled"}]
    open_stages = [stage for stage in stages if stage.get("status") in {"pending", "running"}]
    if run_status == "completed" and (terminal_failure_stages or open_stages):
        findings.append(
            _anomaly(
                "critical",
                "completed_run_has_nonterminal_stage",
                "Pipeline reported success with an unfinished or failed stage",
                f"The completed run contains {len(terminal_failure_stages)} failed/cancelled and {len(open_stages)} open stage(s).",
                evidence={"stageKeys": [stage.get("stageKey") for stage in terminal_failure_stages + open_stages]},
            )
        )

    manifest = _read_json(project_dir / "project_manifest.json", {})
    manifest_phases = manifest.get("phases") if isinstance(manifest, Mapping) else {}
    manifest_phases = manifest_phases if isinstance(manifest_phases, Mapping) else {}
    for stage in stages:
        status = str(stage.get("status") or "")
        phase_number = int(stage.get("phaseNumber") or 0)
        stage_id = stage.get("stageRunId")
        if status in {"failed", "blocked", "cancelled"}:
            findings.append(
                _anomaly(
                    "critical",
                    "stage_terminal_failure",
                    "Pipeline stage terminated",
                    f"{stage.get('label') or stage.get('stageKey')} ended as {status}: "
                    f"{stage.get('errorMessage') or stage.get('errorType') or 'no error detail recorded'}",
                    stage_run_id=stage_id,
                    evidence={
                        "stageKey": stage.get("stageKey"),
                        "errorType": stage.get("errorType"),
                        "diagnostics": stage.get("diagnostics") or {},
                    },
                )
            )
        if status in {"completed", "skipped"}:
            output_count = int(stage.get("outputArtifactCount") or 0)
            if output_count == 0:
                findings.append(
                    _anomaly(
                        "critical",
                        "stage_success_without_artifacts",
                        "Stage succeeded without output evidence",
                        f"{stage.get('label') or stage.get('stageKey')} has no registered output artifact.",
                        stage_run_id=stage_id,
                    )
                )
            recorded_issues = [str(item) for item in stage.get("issues") or []]
            if recorded_issues:
                findings.append(
                    _anomaly(
                        "critical",
                        "stage_completed_with_quality_issues",
                        "Stage completion disagrees with its quality gate",
                        f"{stage.get('label') or stage.get('stageKey')} completed with {len(recorded_issues)} unresolved issue(s).",
                        stage_run_id=stage_id,
                        evidence={"issues": recorded_issues[:25]},
                    )
                )
            manifest_state = manifest_phases.get(f"phase_{phase_number}")
            manifest_status = str(manifest_state.get("status") or "") if isinstance(manifest_state, Mapping) else ""
            if manifest_status and manifest_status != "complete":
                findings.append(
                    _anomaly(
                        "warning",
                        "ledger_manifest_status_mismatch",
                        "Ledger and manifest stage status disagree",
                        f"{stage.get('stageKey')} is {status} in the ledger but {manifest_status} in the manifest.",
                        stage_run_id=stage_id,
                    )
                )
        if status == "running":
            started = _parse_time(stage.get("startedAt"))
            if started and (datetime.now(timezone.utc) - started).total_seconds() > 15 * 60:
                findings.append(
                    _anomaly(
                        "warning",
                        "stage_heartbeat_stale",
                        "Stage has remained open without a terminal record",
                        f"{stage.get('stageKey')} has been running for more than 15 minutes.",
                        stage_run_id=stage_id,
                    )
                )

    # Independent scan catches a stale/mutated project even when the stage did
    # not record quality issues at its original completion boundary.
    phases_to_check = {
        int(stage.get("phaseNumber") or 0)
        for stage in stages
        if stage.get("status") in {"completed", "skipped"}
    }
    if not stages:
        phases_to_check = {
            number
            for number in range(1, 7)
            if isinstance(manifest_phases.get(f"phase_{number}"), Mapping)
            and str(manifest_phases[f"phase_{number}"].get("status") or "") == "complete"
        }
    for number in sorted(phases_to_check.intersection(set(range(1, 7)))):
        issues = _quality_gate_issues(project_dir, number)
        if issues:
            findings.append(
                _anomaly(
                    "critical",
                    "current_quality_gate_failed",
                    f"Phase {number} artifacts are not reusable",
                    f"The current project tree fails {len(issues)} Phase {number} quality check(s).",
                    evidence={"phaseNumber": number, "issues": issues[:25]},
                )
            )

    findings.extend(_verify_artifacts(project_dir, artifacts, verify_hashes=verify_hashes))

    relevant_telemetry = telemetry
    if run and run.get("runId"):
        matching = [event for event in telemetry if str(event.get("run_id") or event.get("runId") or "") == str(run["runId"])]
        if matching:
            relevant_telemetry = matching
    errors = [event for event in relevant_telemetry if str(event.get("level") or "").upper() in {"ERROR", "CRITICAL"}]
    failure_events = [event for event in relevant_telemetry if "failed" in str(event.get("event") or event.get("eventType") or "").lower()]
    if run_status == "completed" and (errors or failure_events):
        evidence = (errors or failure_events)[-25:]
        findings.append(
            _anomaly(
                "critical",
                "success_after_error_signal",
                "Run succeeded despite error telemetry",
                f"The successful run contains {len(errors)} error-level and {len(failure_events)} failure-named event(s).",
                evidence={"events": evidence},
            )
        )
    if run and stages and not relevant_telemetry:
        findings.append(
            _anomaly(
                "warning",
                "telemetry_gap",
                "Ledger activity has no matching telemetry",
                "Stages were recorded, but the structured telemetry stream contains no events for this run.",
            )
        )

    failures = [entry for entry in runs[:5] if entry.get("status") == "failed"]
    if len(failures) >= 2:
        findings.append(
            _anomaly(
                "warning",
                "repeated_pipeline_failures",
                "Recent pipeline runs are repeatedly failing",
                f"{len(failures)} of the last {min(5, len(runs))} recorded runs failed.",
                evidence={"runIds": [entry.get("runId") for entry in failures]},
            )
        )

    # Historical duration baseline: compare the selected run's stage duration
    # against at least three prior samples of the same stage.
    db_path = project_dir / LEDGER_REL_PATH
    if run and db_path.is_file():
        try:
            with _connect(db_path) as connection:
                for stage in stages:
                    current = float(stage.get("durationSeconds") or 0.0)
                    if current <= 0:
                        continue
                    rows = connection.execute(
                        """
                        SELECT duration_seconds FROM stage_runs
                        WHERE stage_key=? AND status IN ('completed','skipped')
                          AND run_id<>? AND duration_seconds IS NOT NULL
                        ORDER BY finished_at DESC LIMIT 20
                        """,
                        (stage.get("stageKey"), run.get("runId")),
                    ).fetchall()
                    samples = [float(row[0]) for row in rows if float(row[0] or 0) > 0]
                    if len(samples) < 3:
                        continue
                    baseline = statistics.median(samples)
                    if current > max(baseline * 2.5, baseline + 30.0):
                        findings.append(
                            _anomaly(
                                "warning",
                                "stage_duration_regression",
                                "Stage duration is outside its historical range",
                                f"{stage.get('stageKey')} took {current:.1f}s versus a {baseline:.1f}s median.",
                                stage_run_id=stage.get("stageRunId"),
                                evidence={"currentSeconds": current, "medianSeconds": baseline, "sampleCount": len(samples)},
                            )
                        )
        except sqlite3.Error:
            pass

    unique: dict[str, dict[str, Any]] = {}
    for item in findings:
        unique[str(item.get("anomalyId"))] = item
    return sorted(
        unique.values(),
        key=lambda item: (_SEVERITY_ORDER.get(str(item.get("severity")), 9), str(item.get("code")), str(item.get("message"))),
    )


def _store_anomalies(project_dir: Path, run_id: str, anomalies: list[dict[str, Any]]) -> None:
    db_path = project_dir / LEDGER_REL_PATH
    if not run_id or not db_path.is_file():
        return
    try:
        with _connect(db_path) as connection:
            if not _table_exists(connection, "anomalies"):
                return
            connection.execute("DELETE FROM anomalies WHERE run_id=?", (run_id,))
            for item in anomalies:
                connection.execute(
                    """
                    INSERT OR REPLACE INTO anomalies(
                        anomaly_id, run_id, stage_run_id, detected_at, severity,
                        code, title, message, evidence_json
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.get("anomalyId"),
                        run_id,
                        item.get("stageRunId"),
                        item.get("detectedAt"),
                        item.get("severity"),
                        item.get("code"),
                        item.get("title"),
                        item.get("message"),
                        json.dumps(item.get("evidence") or {}, ensure_ascii=False, sort_keys=True, default=str),
                    ),
                )
    except sqlite3.Error:
        return


def _health(anomalies: Sequence[Mapping[str, Any]], run_status: str) -> dict[str, Any]:
    counts = Counter(str(item.get("severity") or "info") for item in anomalies)
    score = max(0, 100 - counts["critical"] * 25 - counts["warning"] * 8 - counts["info"] * 2)
    if run_status == "failed":
        score = min(score, 35)
    label = "healthy" if score >= 90 else "attention" if score >= 65 else "unstable" if score >= 35 else "critical"
    grade = "A" if score >= 90 else "B" if score >= 75 else "C" if score >= 50 else "D" if score >= 25 else "F"
    return {
        "score": score,
        "grade": grade,
        "status": label,
        "critical": counts["critical"],
        "warning": counts["warning"],
        "info": counts["info"],
    }


def _analytics(ledger: Mapping[str, Any], anomalies: Sequence[Mapping[str, Any]], telemetry: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    artifacts = list(ledger.get("artifacts") or [])
    by_kind_count: Counter[str] = Counter()
    by_kind_bytes: Counter[str] = Counter()
    for artifact in artifacts:
        kind = str(artifact.get("artifactKind") or "unknown")
        by_kind_count[kind] += 1
        by_kind_bytes[kind] += int(artifact.get("sizeBytes") or 0)
    duration_by_stage = {
        str(stage.get("stageKey")): float(stage.get("durationSeconds") or 0.0)
        for stage in ledger.get("stages") or []
    }
    event_levels = Counter(str(event.get("level") or "INFO").upper() for event in telemetry)
    anomaly_codes = Counter(str(item.get("code") or "unknown") for item in anomalies)
    return {
        "durationSecondsByStage": duration_by_stage,
        "artifactCountByKind": dict(sorted(by_kind_count.items())),
        "artifactBytesByKind": dict(sorted(by_kind_bytes.items())),
        "eventLevelCounts": dict(sorted(event_levels.items())),
        "anomalyCodeCounts": dict(sorted(anomaly_codes.items())),
        "history": [
            {
                "runId": run.get("runId"),
                "status": run.get("status"),
                "startedAt": run.get("startedAt"),
                "durationSeconds": run.get("durationSeconds"),
                "errorType": run.get("errorType"),
            }
            for run in list(ledger.get("runs") or [])[:20]
        ],
    }


def build_workflow_report(
    project_dir: str | Path,
    *,
    run_id: str | None = None,
    verify_hashes: bool = False,
) -> dict[str, Any]:
    root = Path(project_dir).resolve()
    ledger = _load_ledger(root, run_id=run_id)
    if not ledger:
        ledger = {
            "run": None,
            "runs": [],
            "stages": [],
            "workItems": [],
            "attempts": [],
            "artifacts": [],
            "edges": [],
            "events": [],
        }
    recording = ledger.get("run") is not None
    if not ledger.get("stages"):
        ledger["stages"] = _manifest_stages(root)
    if not ledger.get("artifacts"):
        ledger["artifacts"] = _inventory_artifacts(root)
    _enrich_failure_context(root, ledger)

    telemetry = _read_jsonl(root / "logs" / "telemetry" / "events.jsonl", limit=400)
    native_report, native_findings = _native_audit(root)
    storyatom_execution, storyatom_findings = _storyatom_execution_audit(root, ledger)
    anomalies = _integrity_anomalies(
        root,
        ledger,
        telemetry,
        [*native_findings, *storyatom_findings],
        verify_hashes=verify_hashes,
    )
    selected_run_id = str((ledger.get("run") or {}).get("runId") or "")
    _store_anomalies(root, selected_run_id, anomalies)
    run_status = str((ledger.get("run") or {}).get("status") or "inventory")
    health = _health(anomalies, run_status)

    attempts = list(ledger.get("attempts") or [])
    artifacts = list(ledger.get("artifacts") or [])
    stages = list(ledger.get("stages") or [])
    report = {
        "schemaVersion": REPORT_SCHEMA_VERSION,
        "generatedAt": _utc_now(),
        "projectId": root.name,
        "recording": {
            "enabled": recording,
            "mode": str((ledger.get("run") or {}).get("effectiveMode") or "inventory"),
            "configuredMode": str((ledger.get("run") or {}).get("configuredMode") or "0"),
            "claimAuthority": str((ledger.get("run") or {}).get("claimAuthority") or "jobs"),
            "databasePath": LEDGER_REL_PATH.as_posix(),
            "reportJsonPath": REPORT_JSON_REL_PATH.as_posix(),
            "reportMarkdownPath": REPORT_MD_REL_PATH.as_posix(),
        },
        "health": health,
        "run": ledger.get("run"),
        "counts": {
            "stages": len(stages),
            "completedStages": sum(1 for stage in stages if stage.get("status") in {"completed", "complete", "skipped"}),
            "workItems": len(ledger.get("workItems") or []),
            "attempts": len(attempts),
            "failedAttempts": sum(1 for attempt in attempts if attempt.get("status") == "failed"),
            "artifacts": len(artifacts),
            "artifactsReturned": min(len(artifacts), 1500),
            "artifactBytes": sum(int(artifact.get("sizeBytes") or 0) for artifact in artifacts),
            "edges": len(ledger.get("edges") or []),
            "events": len(telemetry) + len(ledger.get("events") or []),
            "anomalies": len(anomalies),
        },
        "stages": stages,
        "workItems": list(ledger.get("workItems") or [])[:500],
        "attempts": attempts[:500],
        "artifacts": artifacts[:1500],
        "artifactEdges": list(ledger.get("edges") or [])[:1000],
        "anomalies": anomalies,
        "events": {
            "ledger": list(ledger.get("events") or [])[:200],
            "telemetry": telemetry[-200:],
        },
        "native3d": native_report,
        "storyAtomExecution": storyatom_execution,
    }
    report["analytics"] = _analytics(ledger, anomalies, telemetry)
    return _deep_redact(report)


def _format_duration(value: Any) -> str:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return "—"
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{int(minutes)}m {seconds:.0f}s"
    hours, minutes = divmod(minutes, 60)
    return f"{int(hours)}h {int(minutes)}m"


def render_workflow_report_markdown(report: Mapping[str, Any]) -> str:
    health = report.get("health") or {}
    run = report.get("run") or {}
    recording = report.get("recording") or {}
    counts = report.get("counts") or {}
    lines = [
        "# Morpheus Wire workflow integrity report",
        "",
        f"- Project: `{report.get('projectId')}`",
        f"- Generated: {report.get('generatedAt')}",
        f"- Health: **{health.get('score', 0)}/100 ({health.get('grade', 'F')}, {health.get('status', 'unknown')})**",
        f"- Recording: `{recording.get('mode')}`; claim authority: `{recording.get('claimAuthority')}`",
        f"- Run: `{run.get('runId') or 'inventory scan'}` — `{run.get('status') or 'inventory'}`",
        f"- Evidence: {counts.get('artifacts', 0)} artifacts, {counts.get('attempts', 0)} attempts, {counts.get('events', 0)} events",
        "",
        "## Stage timeline",
        "",
        "| Phase | Stage | Status | Duration | Inputs | Outputs |",
        "|---:|---|---|---:|---:|---:|",
    ]
    for stage in report.get("stages") or []:
        lines.append(
            "| {phase} | {label} | {status} | {duration} | {inputs} | {outputs} |".format(
                phase=stage.get("phaseNumber", "—"),
                label=str(stage.get("label") or stage.get("stageKey") or "—").replace("|", "\\|"),
                status=stage.get("status") or "—",
                duration=_format_duration(stage.get("durationSeconds")),
                inputs=stage.get("inputArtifactCount") or 0,
                outputs=stage.get("outputArtifactCount") or 0,
            )
        )
    lines.extend(["", "## Findings", ""])
    anomalies = list(report.get("anomalies") or [])
    if not anomalies:
        lines.append("No integrity anomalies were detected.")
    for item in anomalies:
        lines.append(
            f"- **{str(item.get('severity') or 'info').upper()} — {item.get('title')}** "
            f"(`{item.get('code')}`): {item.get('message')}"
        )
    native = report.get("native3d") or {}
    if native:
        frames = native.get("frames") or {}
        prompts = native.get("image_prompts") or {}
        facing = native.get("camera_facing") or {}
        lines.extend(
            [
                "",
                "## Native 3D handoff",
                "",
                f"- Ready: `{native.get('ready')}`",
                f"- ActFrames: {frames.get('with_act_frame', 0)}/{frames.get('total', 0)}",
                f"- Spatial grounding: {frames.get('with_spatial_grounding', 0)}/{frames.get('total', 0)}",
                f"- Camera-facing mismatches: {facing.get('mismatch_count', 0)}",
                f"- Prompts with native previs: {prompts.get('with_native_previs', 0)}/{prompts.get('found', 0)}",
            ]
        )
    storyatom = report.get("storyAtomExecution") or {}
    storyatom_summary = storyatom.get("summary") or {}
    if storyatom_summary:
        lines.extend(
            [
                "",
                "## Story Atom package decisions",
                "",
                f"- Current authoring revision: `{storyatom.get('currentAuthoringRevision') or 'unknown'}`",
                f"- Decisions: {storyatom_summary.get('decisions', 0)}",
                f"- Revision aligned: {storyatom_summary.get('aligned', 0)}",
                f"- Revision mismatched: {storyatom_summary.get('mismatched', 0)}",
                f"- Revision unknown: {storyatom_summary.get('unknown', 0)}",
            ]
        )
    lines.extend(["", "## Artifact inventory", "", "| Kind | Count | Bytes |", "|---|---:|---:|"])
    count_by_kind = (report.get("analytics") or {}).get("artifactCountByKind") or {}
    bytes_by_kind = (report.get("analytics") or {}).get("artifactBytesByKind") or {}
    for kind in sorted(count_by_kind):
        lines.append(f"| {kind} | {count_by_kind[kind]} | {bytes_by_kind.get(kind, 0)} |")
    lines.append("")
    return "\n".join(lines)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temp_name, path)
    except Exception:
        try:
            Path(temp_name).unlink(missing_ok=True)
        except OSError:
            pass
        raise


def refresh_workflow_report(
    project_dir: str | Path,
    *,
    run_id: str | None = None,
    verify_hashes: bool = False,
) -> dict[str, Any]:
    root = Path(project_dir).resolve()
    report = build_workflow_report(root, run_id=run_id, verify_hashes=verify_hashes)
    _atomic_write(
        root / REPORT_JSON_REL_PATH,
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=False, default=str) + "\n",
    )
    _atomic_write(root / REPORT_MD_REL_PATH, render_workflow_report_markdown(report) + "\n")
    return report


def load_workflow_report(project_dir: str | Path, *, refresh_if_missing: bool = True) -> dict[str, Any]:
    root = Path(project_dir).resolve()
    path = root / REPORT_JSON_REL_PATH
    report = _read_json(path)
    if isinstance(report, dict) and report.get("schemaVersion") == REPORT_SCHEMA_VERSION:
        return report
    if refresh_if_missing:
        return refresh_workflow_report(root)
    return {
        "schemaVersion": REPORT_SCHEMA_VERSION,
        "generatedAt": None,
        "projectId": root.name,
        "recording": {"enabled": False, "mode": "unavailable", "claimAuthority": "jobs"},
        "health": {"score": 0, "grade": "F", "status": "unavailable", "critical": 0, "warning": 0, "info": 0},
        "run": None,
        "counts": {},
        "stages": [],
        "anomalies": [],
        "artifacts": [],
        "events": {"ledger": [], "telemetry": []},
        "native3d": None,
        "storyAtomExecution": {
            "currentAuthoringRevision": None,
            "summary": {"decisions": 0, "aligned": 0, "mismatched": 0, "unknown": 0},
            "decisions": [],
            "events": [],
        },
        "analytics": {},
    }


__all__ = [
    "REPORT_SCHEMA_VERSION",
    "build_workflow_report",
    "load_workflow_report",
    "refresh_workflow_report",
    "render_workflow_report_markdown",
]
