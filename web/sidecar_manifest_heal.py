"""Manifest self-heal helpers for sidecar pipeline catch-up."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


REP_HEAL_AUTO_RESOLVED_KIND = "rep_round_cap_bumped"


def atomic_write_manifest(project_dir: Path, manifest: dict[str, Any]) -> None:
    target = project_dir / "project_manifest.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2))
    os.replace(tmp, target)


def has_rep_heal_marker(
    manifest: dict[str, Any],
    to_version: int,
    *,
    marker_kind: str = REP_HEAL_AUTO_RESOLVED_KIND,
) -> bool:
    entries = manifest.get("autoResolved")
    if not isinstance(entries, list):
        return False
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("kind") or "") != marker_kind:
            continue
        try:
            if int(entry.get("to_version") or 0) >= to_version:
                return True
        except (TypeError, ValueError):
            continue
    return False


def heal_manifest_phase_complete_from_artifacts(
    project_id: str,
    project_dir: Path,
    manifest: dict[str, Any],
    phase_number: int,
    next_phase_number: int,
    *,
    reason: str,
    manifest_phase_complete: Callable[[dict[str, Any], int], bool],
    is_phase_artifact_complete: Callable[[Path, dict[str, Any], int], bool],
    log_exception: Callable[..., None],
    log_event: Callable[..., None],
    schedule_manifest_sync: Callable[..., Any],
) -> dict[str, Any]:
    if not isinstance(manifest, dict):
        return {}
    if manifest_phase_complete(manifest, phase_number):
        return manifest
    try:
        artifacts_complete = is_phase_artifact_complete(project_dir, manifest, phase_number)
    except Exception as exc:
        log_exception(
            "PipelineGate",
            "artifact_complete_manifest_heal_check_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            phase_number=phase_number,
        )
        return manifest
    if not artifacts_complete:
        return manifest

    healed = dict(manifest)
    phases = healed.get("phases")
    if not isinstance(phases, dict):
        phases = {}
    else:
        phases = dict(phases)

    timestamp = datetime.now(timezone.utc).isoformat()
    phase_key = f"phase_{int(phase_number)}"
    phase_payload = phases.get(phase_key)
    phase_payload = dict(phase_payload) if isinstance(phase_payload, dict) else {}
    phase_payload["status"] = "complete"
    phase_payload.setdefault("completedAt", timestamp)
    for stale_key in (
        "blockedReason",
        "blockedAt",
        "blockedDetails",
        "invalidatedAt",
        "invalidationReason",
        "invalidationSource",
    ):
        phase_payload.pop(stale_key, None)
    phases[phase_key] = phase_payload

    next_key = f"phase_{int(next_phase_number)}"
    next_payload = phases.get(next_key)
    next_payload = dict(next_payload) if isinstance(next_payload, dict) else {}
    if str(next_payload.get("status") or "").strip().lower() not in {"complete", "blocked"}:
        next_payload["status"] = "ready"
    phases[next_key] = next_payload

    healed["phases"] = phases
    healed["status"] = f"phase_{int(phase_number)}_complete"
    healed["version"] = int(healed.get("version") or 0) + 1
    healed["updatedAt"] = timestamp
    atomic_write_manifest(project_dir, healed)

    try:
        schedule_manifest_sync(project_dir, reason=reason)
    except Exception as exc:  # pragma: no cover - observability only
        log_exception(
            "PipelineGate",
            "artifact_complete_manifest_heal_sync_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            phase_number=phase_number,
        )

    log_event(
        logging.getLogger("PipelineGate"),
        logging.INFO,
        "artifact_complete_manifest_healed",
        project_id=project_id,
        phase_number=phase_number,
        next_phase_number=next_phase_number,
        reason=reason,
    )
    return healed


async def maybe_heal_stale_rep_converge_block(
    project_id: str,
    project_dir: Path,
    manifest: dict[str, Any],
    persistence: Any,
    *,
    current_rep_round_cap_version: int,
    queue_execution_enabled: Callable[[], bool],
    resolve_worker_origin: Callable[[], str],
    log_exception: Callable[..., None],
    log_event: Callable[..., None],
    schedule_manifest_sync: Callable[..., Any],
    force: bool = False,
) -> dict[str, Any] | None:
    phases = manifest.get("phases") if isinstance(manifest, dict) else None
    if not isinstance(phases, dict):
        return None
    phase_2 = phases.get("phase_2") if isinstance(phases.get("phase_2"), dict) else None
    if not isinstance(phase_2, dict):
        return None
    status = str(phase_2.get("status") or "").strip().lower()
    reason = str(phase_2.get("blockedReason") or "").strip().lower()
    if status != "blocked" or reason != "rep_did_not_converge":
        return None

    details = phase_2.get("blockedDetails") if isinstance(phase_2.get("blockedDetails"), dict) else {}
    prior_version_raw = details.get("rep_round_cap_version") if isinstance(details, dict) else None
    try:
        prior_version = int(prior_version_raw) if prior_version_raw is not None else 1
    except (TypeError, ValueError):
        prior_version = 1
    prior_cap = details.get("rep_max_rounds") if isinstance(details, dict) else None

    if not force:
        if prior_version >= current_rep_round_cap_version:
            return None
        if has_rep_heal_marker(manifest, current_rep_round_cap_version):
            return None

    healed_at = datetime.now(timezone.utc).isoformat()

    phase_2.pop("blockedReason", None)
    phase_2.pop("blockedAt", None)
    phase_2.pop("blockedDetails", None)
    phase_2["status"] = "ready"
    phases["phase_2"] = phase_2
    if str(manifest.get("status") or "").strip().lower() == "phase_2_blocked":
        manifest["status"] = "phase_1_complete"

    auto_log = manifest.setdefault("autoResolved", [])
    if not isinstance(auto_log, list):
        auto_log = []
        manifest["autoResolved"] = auto_log
    auto_log.append({
        "phase": 2,
        "at": healed_at,
        "kind": REP_HEAL_AUTO_RESOLVED_KIND,
        "from_version": prior_version,
        "to_version": current_rep_round_cap_version,
        "prior_cap": prior_cap,
        "force": bool(force),
    })

    manifest["version"] = int(manifest.get("version") or 0) + 1
    atomic_write_manifest(project_dir, manifest)

    try:
        schedule_manifest_sync(project_dir, reason="rep_round_cap_heal")
    except Exception as exc:  # pragma: no cover - observability only
        log_event(
            logging.getLogger("PipelineCatchup"),
            logging.WARNING,
            "rep_converge_heal_manifest_sync_failed",
            project_id=project_id,
            error=str(exc)[:300],
        )

    cleared_job_keys: list[str] = []
    if persistence is not None and queue_execution_enabled():
        for job_key in ("preproduction_build",):
            try:
                row = await persistence.get_pipeline_job(project_id, job_key)
            except Exception as exc:
                log_exception(
                    "PipelineCatchup",
                    "rep_converge_heal_job_lookup_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=job_key,
                )
                continue
            if not row:
                continue
            row_status = str(row.get("status") or "").strip().lower()
            payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
            is_dead_lettered = bool(payload.get("dead_lettered"))
            if row_status != "error" and not is_dead_lettered:
                continue

            prior_failure_cause = str(payload.get("failure_cause") or "").strip() or None
            prior_attempt_count = int(payload.get("attempt_count") or row.get("attempt_count") or 0)
            cleared_payload = {
                key: value
                for key, value in payload.items()
                if key not in {
                    "dead_lettered",
                    "dead_lettered_at",
                    "dead_lettered_by",
                    "failure_cause",
                    "attempt_count",
                    "last_claim_at",
                }
            }
            if prior_failure_cause:
                cleared_payload["prior_failure_cause"] = prior_failure_cause
            cleared_payload["failure_cleared_at"] = healed_at
            cleared_payload["failure_cleared_prior_attempts"] = prior_attempt_count
            cleared_payload["rep_round_cap_heal"] = {
                "from_version": prior_version,
                "to_version": current_rep_round_cap_version,
                "prior_cap": prior_cap,
            }
            if not cleared_payload.get("worker_origin"):
                cleared_payload["worker_origin"] = resolve_worker_origin()

            try:
                await persistence.update_pipeline_job(
                    project_id=project_id,
                    job_key=job_key,
                    status="error",
                    progress=int(row.get("progress") or 0),
                    message=(
                        f"Failure auto-cleared by REP round-cap heal "
                        f"(v{prior_version} \u2192 v{current_rep_round_cap_version}). "
                        "Catch-up will re-queue."
                    ),
                    active_phase=int(row.get("active_phase") or 0) or None,
                    target_phase=int(row.get("target_phase") or 0) or None,
                    cancel_requested=False,
                    payload=cleared_payload,
                    result=dict(row.get("result") or {}) if isinstance(row.get("result"), dict) else {},
                    worker_name=str(row.get("worker_name") or ""),
                    attempt_count=0,
                    next_eligible_at=None,
                )
                cleared_job_keys.append(job_key)
            except Exception as exc:
                log_exception(
                    "PipelineCatchup",
                    "rep_converge_heal_job_clear_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=job_key,
                )

    if persistence is not None:
        try:
            await persistence.append_pipeline_event(
                project_id=project_id,
                event="auto_healed_rep_converge_block",
                level="info",
                job_key="preproduction_build",
                message=(
                    f"Phase 2 unblocked: prior REP cap v{prior_version} "
                    f"\u2192 v{current_rep_round_cap_version}. Re-running under new ceiling."
                ),
                details={
                    "from_version": prior_version,
                    "to_version": current_rep_round_cap_version,
                    "prior_cap": prior_cap,
                    "cleared_job_keys": cleared_job_keys,
                    "force": bool(force),
                },
            )
        except Exception as exc:  # pragma: no cover - observability only
            log_exception(
                "PipelineCatchup",
                "rep_converge_heal_event_emit_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
            )

    log_event(
        logging.getLogger("PipelineCatchup"),
        logging.WARNING,
        "auto_healed_rep_converge_block",
        project_id=project_id,
        from_version=prior_version,
        to_version=current_rep_round_cap_version,
        prior_cap=prior_cap,
        cleared_job_keys=cleared_job_keys,
        force=bool(force),
    )

    return {
        "healed": True,
        "from_version": prior_version,
        "to_version": current_rep_round_cap_version,
        "prior_cap": prior_cap,
        "cleared_job_keys": cleared_job_keys,
        "healed_at": healed_at,
    }
