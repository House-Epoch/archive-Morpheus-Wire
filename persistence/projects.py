from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from persistence.client import SupabaseClient
from core.logging import configure_logging, log_event
from core.project_paths import resolve_owner_user_id

LOGGER = configure_logging("morpheuswire-runtime")

MORPHEUSWIRE_PROJECTS_TABLE = "morpheuswire_projects"
USER_PROJECTS_TABLE = "user_projects"

USER_PROJECT_APPROVAL_COLUMNS = {
    "skeletonApprovedAt": "skeleton_approved_at",
    "preAssetsApprovedAt": "pre_assets_approved_at",
    "referencesApprovedAt": "references_approved_at",
    "scriptApprovedAt": "script_approved_at",
    "timelineApprovedAt": "timeline_approved_at",
    "videoApprovedAt": "video_approved_at",
}


def _read_json(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: bare-except-ok
        return fallback


def _project_phase_status(manifest: dict[str, Any]) -> str:
    phases = manifest.get("phases") or {}
    if not isinstance(phases, dict):
        return "draft"
    for phase_number in range(0, 7):
        phase = phases.get(f"phase_{phase_number}") or {}
        status = str(phase.get("status") or "").strip().lower()
        if status != "complete":
            return status or "draft"
    return "complete"


def project_metadata_from_dir(project_dir: Path) -> dict[str, Any]:
    manifest = _read_json(project_dir / "project_manifest.json", {})
    onboarding = _read_json(project_dir / "source_files" / "onboarding_config.json", {})
    name = str(manifest.get("projectName") or onboarding.get("projectName") or project_dir.name)
    slug = str(manifest.get("slug") or project_dir.name)
    owner_user_id = resolve_owner_user_id(
        os.getenv("MORPHEUSWIRE_OWNER_USER_ID"),
        os.getenv("MORPHEUSWIRE_CURRENT_USER_ID"),
        project_dir=project_dir,
    )
    storage_prefix = (
        f"{owner_user_id}/{project_dir.name}" if owner_user_id else project_dir.name
    )
    payload: dict[str, Any] = {
        "id": project_dir.name,
        "slug": slug,
        "name": name,
        "manifest_project_id": str(manifest.get("projectId") or ""),
        "status": _project_phase_status(manifest),
        "storage_prefix": storage_prefix,
        "metadata": {
            "frameBudget": onboarding.get("frameBudget"),
            "mediaStyle": onboarding.get("mediaStyle"),
            "creativeFreedom": onboarding.get("creativeFreedom"),
            "aspectRatio": onboarding.get("aspectRatio"),
            "pipeline": onboarding.get("pipeline"),
            "inputFileInventory": onboarding.get("sourceFiles") or [],
            "inputFileInventoryAuthority": "historical_inventory_only",
        },
    }
    if owner_user_id:
        # Only stamp when known — merge-duplicates upserts must not null out
        # an existing admin-mirror owner for flat-layout / local runs.
        payload["owner_user_id"] = owner_user_id
    return payload


def stable_project_slug(base_slug: str, project_id: str) -> str:
    def _slugify(value: str) -> str:
        normalized = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower())
        normalized = re.sub(r"-+", "-", normalized).strip("-")
        return normalized or "project"

    base = _slugify(base_slug)
    scoped = _slugify(project_id)
    if base == scoped or base.endswith(f"-{scoped}"):
        return base
    if scoped.startswith(f"{base}-"):
        return scoped
    return f"{base}-{scoped}"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_morpheuswire_project_slug_conflict(exc: BaseException) -> bool:
    text = str(exc)
    return "morpheuswire_projects_slug_key" in text or (
        'Key (slug)=' in text and "morpheuswire_projects" in text
    )


class Projects(SupabaseClient):
    async def checkpoint_review(self, project_id: str, actor_user_id: str) -> dict[str, Any]:
        return await self.rpc("morpheuswire_checkpoint_review", {
            "p_project_id": project_id, "p_actor_user_id": actor_user_id,
        })

    async def fetch_checkpoint_command(self, project_id: str, command_id: str) -> dict[str, Any] | None:
        rows = await self.select_rows("morpheuswire_checkpoint_commands", filters={
            "project_id": f"eq.{project_id}", "command_id": f"eq.{command_id}", "limit": "1",
        }, columns="command_id")
        return rows[0] if rows else None

    async def checkpoint_dispatch_pending(self, project_id: str, actor_user_id: str) -> list[dict[str, Any]]:
        rows = await self.rpc("morpheuswire_checkpoint_dispatch_pending", {
            "p_project_id": project_id, "p_actor_user_id": actor_user_id,
        })
        if not isinstance(rows, list):
            raise RuntimeError("checkpoint dispatch read returned an invalid result")
        return rows

    async def checkpoint_command(
        self, *, project_id: str, actor_user_id: str, command_id: str,
        action: str, gate: str, expected_revision: int, evidence: dict[str, Any],
    ) -> dict[str, Any]:
        return await self.rpc("morpheuswire_checkpoint_command", {
            "p_project_id": project_id, "p_actor_user_id": actor_user_id,
            "p_command_id": command_id, "p_action": action, "p_gate": gate,
            "p_expected_revision": expected_revision, "p_evidence": evidence,
        })

    async def ensure_project(
        self,
        project_dir: Path,
        *,
        include_graph_snapshot: bool = False,
    ) -> dict[str, Any]:
        payload = project_metadata_from_dir(project_dir)
        existing = await self.fetch_project(payload["id"])
        # Runtime scaffolds capture launch/source context. A later rename is
        # owned by the shared metadata command, never by this stale manifest.
        # The database metadata guard must also protect the read/upsert race.
        if existing is not None:
            for field in ("name", "slug"):
                if field in existing:
                    payload[field] = existing[field]
        try:
            rows = await self.upsert_rows(MORPHEUSWIRE_PROJECTS_TABLE, payload, on_conflict="id")
        except RuntimeError as exc:
            if not is_morpheuswire_project_slug_conflict(exc):
                raise
            fallback_slug = stable_project_slug(
                str(payload.get("slug") or project_dir.name),
                project_dir.name,
            )
            if fallback_slug == str(payload.get("slug") or ""):
                raise
            log_event(
                LOGGER,
                logging.WARNING,
                "ensure_project_slug_conflict_retry",
                project_id=project_dir.name,
                original_slug=payload.get("slug"),
                fallback_slug=fallback_slug,
            )
            payload["slug"] = fallback_slug
            rows = await self.upsert_rows(MORPHEUSWIRE_PROJECTS_TABLE, payload, on_conflict="id")
        from persistence.graph_snapshots import resolve_local_graph_path

        if include_graph_snapshot and resolve_local_graph_path(project_dir) is not None:
            await self.upsert_graph_snapshot(project_dir, reason="project_ensure")
        manifest = _read_json(project_dir / "project_manifest.json", {})
        export_rel = str(manifest.get("exportPath") or "").strip()
        if export_rel:
            export_path = project_dir / export_rel
            if export_path.exists():
                # _skip_ensure_project=True: the upsert_rows() call above
                # already guaranteed this project's row exists, so
                # ensure_asset_synced() doesn't need to re-verify it -- doing
                # so would call back into this exact method (mutual
                # recursion; see the matching comment in
                # persistence/assets/core.py:ensure_asset_synced).
                await self.ensure_asset_synced(
                    project_dir, export_rel, local_path=export_path, _skip_ensure_project=True
                )
        return rows[0] if rows else payload

    async def fetch_project(self, project_id: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            MORPHEUSWIRE_PROJECTS_TABLE,
            filters={"id": f"eq.{project_id}", "limit": "1"},
        )
        if not rows:
            return None
        jobs = await self.select_rows("morpheuswire_pipeline_jobs", filters={
            "project_id": f"eq.{project_id}",
        })
        from core.runtime_consistency import project_runtime_projection
        projected, anomalies = project_runtime_projection(rows[0], jobs)
        for anomaly in anomalies:
            log_event(LOGGER, logging.WARNING, "project_runtime_inconsistency",
                      project_id=project_id, anomaly_type=anomaly, error_type=anomaly)
        return projected

    # ---- gate waiting / reminders (migration 20260811140000) --------------
    # ``gate_waiting_since`` marks when a project started waiting on a human
    # gate; ``gate_last_reminded_at`` when it last nudged. The worker stamps
    # the first when a job lands, clears both when a job starts, and the
    # approval sync clears both when the gate is approved.

    async def mark_gate_waiting(self, project_id: str, *, now: str | None = None) -> None:
        project_id_clean = str(project_id or "").strip()
        if not project_id_clean:
            return
        # Only the first landing sets the clock; a re-run of the same phase
        # must not reset a reminder chain that is already counting.
        await self._request(
            "PATCH",
            f"/rest/v1/{MORPHEUSWIRE_PROJECTS_TABLE}",
            params={"id": f"eq.{project_id_clean}", "gate_waiting_since": "is.null"},
            headers=self._headers({"Prefer": "return=minimal"}),
            json={"gate_waiting_since": now or _utc_now()},
        )

    async def clear_gate_waiting(self, project_id: str) -> None:
        project_id_clean = str(project_id or "").strip()
        if not project_id_clean:
            return
        await self._request(
            "PATCH",
            f"/rest/v1/{MORPHEUSWIRE_PROJECTS_TABLE}",
            params={"id": f"eq.{project_id_clean}", "gate_waiting_since": "not.is.null"},
            headers=self._headers({"Prefer": "return=minimal"}),
            json={"gate_waiting_since": None, "gate_last_reminded_at": None},
        )

    async def mark_gate_reminded(self, project_id: str, *, now: str | None = None) -> None:
        project_id_clean = str(project_id or "").strip()
        if not project_id_clean:
            return
        await self._request(
            "PATCH",
            f"/rest/v1/{MORPHEUSWIRE_PROJECTS_TABLE}",
            params={"id": f"eq.{project_id_clean}"},
            headers=self._headers({"Prefer": "return=minimal"}),
            json={"gate_last_reminded_at": now or _utc_now()},
        )

    async def list_gate_waiting_projects(self, *, limit: int = 500) -> list[dict[str, Any]]:
        """Projects parked at a gate, oldest wait first (uses ix_projects_gate_waiting)."""
        return await self.select_rows(
            MORPHEUSWIRE_PROJECTS_TABLE,
            filters={
                "gate_waiting_since": "not.is.null",
                "order": "gate_waiting_since.asc",
                "limit": str(max(1, int(limit))),
            },
            columns="id,name,owner_user_id,owner_email,gate_notify_opt_in,gate_waiting_since,gate_last_reminded_at",
        )

    async def fetch_user_project_approvals(self, project_id: str) -> dict[str, str] | None:
        project_id_clean = str(project_id or "").strip()
        if not project_id_clean:
            return None
        columns = ",".join(USER_PROJECT_APPROVAL_COLUMNS.values())
        rows = await self.select_rows(
            USER_PROJECTS_TABLE,
            filters={"id": f"eq.{project_id_clean}", "limit": "1"},
            columns=columns,
        )
        if not rows:
            return None
        row = rows[0]
        approvals: dict[str, str] = {}
        for key, column in USER_PROJECT_APPROVAL_COLUMNS.items():
            value = row.get(column)
            if value:
                approvals[key] = str(value)
        return approvals

    async def update_user_project_checkpoint_state(
        self,
        project_id: str,
        approvals: dict[str, Any] | None,
        *,
        current_gate: str | None,
    ) -> None:
        project_id_clean = str(project_id or "").strip()
        if not project_id_clean:
            return
        approvals = approvals if isinstance(approvals, dict) else {}
        row: dict[str, Any] = {
            column: approvals.get(key) or None
            for key, column in USER_PROJECT_APPROVAL_COLUMNS.items()
        }
        row["current_gate"] = (str(current_gate).strip() or None) if current_gate is not None else None
        await self._request(
            "PATCH",
            f"/rest/v1/{USER_PROJECTS_TABLE}",
            params={"id": f"eq.{project_id_clean}"},
            headers=self._headers({"Prefer": "return=minimal"}),
            json=row,
        )

    async def update_user_project_listing_fields(
        self,
        project_id: str,
        fields: dict[str, Any],
    ) -> None:
        """Patch user-facing listing fields without touching the admin mirror.

        ``user_projects`` carries the Studio workflow status/progress, while
        ``morpheuswire_projects`` is the Admin Console mirror and has a
        different schema. Completion reconciliation must therefore update the
        user-owned row directly instead of routing through
        ``update_project_listing_fields`` (which patches both tables).
        """
        project_id_clean = str(project_id or "").strip()
        if not project_id_clean:
            raise ValueError("project_id is required")
        patch = dict(fields or {})
        if {"name", "metadata_revision"}.intersection(patch):
            raise ValueError("Project name and metadata_revision require the shared metadata command.")
        if not patch:
            return
        patch["updated_at"] = _utc_now()
        await self._request(
            "PATCH",
            f"/rest/v1/{USER_PROJECTS_TABLE}",
            params={"id": f"eq.{project_id_clean}"},
            headers=self._headers(
                {"Prefer": "return=minimal", "Content-Type": "application/json"}
            ),
            json=patch,
        )

    async def update_project_listing_fields(
        self,
        project_id: str,
        fields: dict[str, Any],
    ) -> None:
        project_id_clean = str(project_id or "").strip()
        if not project_id_clean:
            raise ValueError("project_id is required")
        patch = dict(fields or {})
        if {"name", "metadata_revision"}.intersection(patch):
            raise ValueError("Project name and metadata_revision require the shared metadata command.")
        if not patch:
            return
        patch["updated_at"] = _utc_now()
        await self._request(
            "PATCH",
            f"/rest/v1/{MORPHEUSWIRE_PROJECTS_TABLE}",
            params={"id": f"eq.{project_id_clean}"},
            headers=self._headers(
                {"Prefer": "return=representation", "Content-Type": "application/json"}
            ),
            json=patch,
        )
        await self._request(
            "PATCH",
            f"/rest/v1/{USER_PROJECTS_TABLE}",
            params={"id": f"eq.{project_id_clean}"},
            headers=self._headers(
                {"Prefer": "return=minimal", "Content-Type": "application/json"}
            ),
            json=patch,
        )


__all__ = [
    "Projects",
    "MORPHEUSWIRE_PROJECTS_TABLE",
    "USER_PROJECTS_TABLE",
    "USER_PROJECT_APPROVAL_COLUMNS",
    "project_metadata_from_dir",
    "stable_project_slug",
    "is_morpheuswire_project_slug_conflict",
]
