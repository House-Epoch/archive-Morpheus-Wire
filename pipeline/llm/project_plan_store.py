"""Durable Morpheus plan previews and commit idempotency.

The local JSON copy supports CLI/testbed use. Configured web services use the
Supabase row as authority and an RPC claim as the concurrency boundary, so a
new request or pod can commit a preview without replaying paid or graph work.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.file_lock import advisory_path_lock
from core.storage_policy import require_cloud_project_storage, supabase_configured


TABLE = "morpheuswire_agent_plans"
CLAIM_RPC = "morpheuswire_claim_agent_plan_commit"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ProjectPlanStore:
    def __init__(self, project_dir: Path, persistence: Any | None) -> None:
        self.project_dir = Path(project_dir).resolve()
        self.project_id = self.project_dir.name
        self.persistence = persistence

    @property
    def cloud_required(self) -> bool:
        return require_cloud_project_storage() and supabase_configured()

    def _require_backend(self) -> None:
        if self.persistence is None and self.cloud_required:
            raise RuntimeError("Supabase persistence is required for Morpheus plans")

    def _path(self, preview_id: str) -> Path:
        safe = str(preview_id or "").strip()
        if not safe.startswith("preview_") or not safe.replace("_", "").isalnum():
            raise ValueError("invalid Morpheus preview id")
        return self.project_dir / "reports" / "morpheus_plans" / f"{safe}.json"

    @staticmethod
    def _write_local(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    @staticmethod
    def _read_local(path: Path) -> dict[str, Any] | None:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, UnicodeError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    @staticmethod
    def _db_row(payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "preview_id": payload["preview_id"],
            "project_id": payload["project_id"],
            "owner_user_id": payload.get("owner_user_id") or None,
            "request": payload.get("request") or "",
            "operations": payload.get("operations") or [],
            "impact": payload.get("impact") or {},
            "cost": payload.get("cost") or {},
            "status": payload.get("status") or "pending",
            "idempotency_key": payload.get("idempotency_key") or None,
            "result": payload.get("result"),
            "created_at": payload.get("created_at") or _utc_now(),
            "updated_at": _utc_now(),
        }

    @staticmethod
    def _from_db(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "preview_id": row.get("preview_id"),
            "project_id": row.get("project_id"),
            "owner_user_id": row.get("owner_user_id") or "",
            "request": row.get("request") or "",
            "operations": row.get("operations") or [],
            "impact": row.get("impact") or {},
            "cost": row.get("cost") or {},
            "requires_confirmation": True,
            "status": row.get("status") or "pending",
            "idempotency_key": row.get("idempotency_key") or "",
            "result": row.get("result"),
            "created_at": row.get("created_at"),
            "updated_at": row.get("updated_at"),
        }

    async def save_preview(self, preview: dict[str, Any]) -> None:
        self._require_backend()
        payload = {
            **preview,
            "project_id": self.project_id,
            "status": "pending",
            "idempotency_key": "",
            "result": None,
        }
        path = self._path(str(payload["preview_id"]))
        with advisory_path_lock(path):
            self._write_local(path, payload)
        if self.persistence is None:
            return
        await self.persistence.upsert_rows(
            TABLE,
            self._db_row(payload),
            on_conflict="preview_id",
        )
        published = await self.persistence.ensure_asset_synced(
            self.project_dir,
            path.relative_to(self.project_dir).as_posix(),
            local_path=path,
        )
        if published is None and self.cloud_required:
            raise RuntimeError("Supabase did not confirm Morpheus preview persistence")

    async def load_preview(self, preview_id: str, *, owner_user_id: str) -> dict[str, Any] | None:
        self._require_backend()
        payload: dict[str, Any] | None = None
        if self.persistence is not None:
            rows = await self.persistence.select_rows(
                TABLE,
                filters={
                    "preview_id": f"eq.{preview_id}",
                    "project_id": f"eq.{self.project_id}",
                    "limit": "1",
                },
            )
            if rows:
                payload = self._from_db(rows[0])
        if payload is None and not self.cloud_required:
            payload = self._read_local(self._path(preview_id))
        if payload is None:
            return None
        stored_owner = str(payload.get("owner_user_id") or "")
        if stored_owner != str(owner_user_id or ""):
            raise PermissionError("Morpheus preview belongs to a different user")
        return payload

    async def claim_commit(
        self,
        preview_id: str,
        *,
        owner_user_id: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self._require_backend()
        if self.persistence is not None:
            result = await self.persistence.rpc(
                CLAIM_RPC,
                {
                    "p_preview_id": preview_id,
                    "p_project_id": self.project_id,
                    "p_owner_user_id": owner_user_id or None,
                    "p_idempotency_key": idempotency_key,
                },
            )
            if not isinstance(result, dict):
                raise RuntimeError("Supabase returned an invalid Morpheus plan claim")
            return result

        path = self._path(preview_id)
        with advisory_path_lock(path):
            payload = self._read_local(path)
            if payload is None:
                return {"status": "missing"}
            if str(payload.get("owner_user_id") or "") != str(owner_user_id or ""):
                return {"status": "forbidden"}
            status = str(payload.get("status") or "pending")
            prior_key = str(payload.get("idempotency_key") or "")
            if status == "complete" and prior_key == idempotency_key:
                return {"status": "replay", "result": payload.get("result")}
            if status == "committing" and prior_key == idempotency_key:
                return {"status": "in_progress"}
            if status != "pending":
                return {"status": "conflict"}
            payload["status"] = "committing"
            payload["idempotency_key"] = idempotency_key
            payload["updated_at"] = _utc_now()
            self._write_local(path, payload)
        return {"status": "claimed"}

    async def complete_commit(
        self,
        preview_id: str,
        *,
        idempotency_key: str,
        result: dict[str, Any],
    ) -> None:
        self._require_backend()
        path = self._path(preview_id)
        with advisory_path_lock(path):
            payload = self._read_local(path) or {
                "preview_id": preview_id,
                "project_id": self.project_id,
            }
            payload.update(
                {
                    "status": "complete",
                    "idempotency_key": idempotency_key,
                    "result": result,
                    "updated_at": _utc_now(),
                }
            )
            self._write_local(path, payload)
        if self.persistence is None:
            return
        rows = await self.persistence.update_rows(
            TABLE,
            payload={
                "status": "complete",
                "result": result,
                "updated_at": _utc_now(),
            },
            filters={
                "preview_id": f"eq.{preview_id}",
                "project_id": f"eq.{self.project_id}",
                "status": "eq.committing",
                "idempotency_key": f"eq.{idempotency_key}",
            },
        )
        if not rows:
            raise RuntimeError("lost Morpheus plan commit claim before completion")
        await self.persistence.ensure_asset_synced(
            self.project_dir,
            path.relative_to(self.project_dir).as_posix(),
            local_path=path,
        )


__all__ = ["ProjectPlanStore"]
