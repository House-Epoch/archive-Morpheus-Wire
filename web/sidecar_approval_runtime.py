"""Runtime adapter for sidecar approval gate persistence wiring."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from web import sidecar_approval_gates as _approval_gates


@dataclass(frozen=True)
class SidecarApprovalRuntime:
    save_workspace_state_file: Callable[[dict[str, Any]], None]
    get_projects_persistence: Callable[[Any], Any | None]
    get_http_client: Callable[[], Any]
    log_exception: Callable[..., None]

    def approval_key(self, gate: str) -> str:
        key = _approval_gates.approval_key(gate)
        if key is None:
            raise HTTPException(status_code=400, detail=f"Unknown approval gate: {gate}")
        return key

    def current_gate_for_approval_gate(self, gate: str) -> str | None:
        return _approval_gates.current_gate_for_approval_gate(gate)

    def implied_approval_keys(self, gate: str) -> tuple[str, ...]:
        return _approval_gates.implied_approval_keys(gate)

    def missing_prior_approval_keys(
        self,
        gate: str,
        approvals: dict[str, Any] | None,
    ) -> tuple[str, ...]:
        return _approval_gates.missing_prior_approval_keys(gate, approvals)

    def approval_keys_to_revoke(self, gate: str) -> tuple[str, ...]:
        keys = _approval_gates.approval_keys_to_revoke(gate)
        if not keys:
            raise HTTPException(status_code=400, detail=f"Unknown approval gate: {gate}")
        return keys

    def target_phase_threshold_for_gate_revoke(self, gate: str) -> int | None:
        return _approval_gates.target_phase_threshold_for_gate_revoke(gate)

    def apply_gate_approval(self, state: dict[str, Any], gate: str) -> dict[str, Any]:
        try:
            return _approval_gates.apply_gate_approval(
                state,
                gate,
                save_workspace_state_file=self.save_workspace_state_file,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    async def refresh_checkpoint_state_from_supabase(
        self,
        project_id: str,
        state: dict[str, Any],
    ) -> dict[str, Any]:
        """Replace the local approval cache with the durable project row.

        Runtime ``logs/`` files are intentionally excluded from Storage, so a
        hydrated web pod can carry historical approvals after a revocation.
        Active Story Atom gates must reconcile from ``user_projects`` before
        validating or applying the next approval, including when the durable
        approval mapping is empty.
        """
        persistence = self.get_projects_persistence(self.get_http_client())
        fetch = getattr(persistence, "fetch_user_project_approvals", None)
        if fetch is None:
            raise HTTPException(
                status_code=503,
                detail="Durable approval state is unavailable; retry shortly.",
            )
        try:
            approvals = await fetch(project_id)
        except Exception as exc:
            self.log_exception(
                "SupabasePersistence",
                "checkpoint_state_refresh_failed",
                exc,
                project_id=project_id,
            )
            raise HTTPException(
                status_code=503,
                detail="Durable approval state is unavailable; retry shortly.",
            ) from exc
        if approvals is None:
            raise HTTPException(
                status_code=503,
                detail="Durable approval state is unavailable; retry shortly.",
            )
        refreshed = dict(state)
        refreshed["approvals"] = dict(approvals)
        self.save_workspace_state_file(refreshed)
        return refreshed

    async def reconcile_checkpoint_state_for_read(
        self,
        project_id: str,
        state: dict[str, Any],
    ) -> dict[str, Any]:
        """Best-effort durable reconcile for workspace *read* paths.

        Same authority as :meth:`refresh_checkpoint_state_from_supabase` — the
        ``user_projects`` row — but a read must degrade instead of failing.
        The write path answers 503 when the durable row is unreachable because
        applying an approval on a stale ladder is unsafe; a read that answers
        503 would just make the project unopenable, so an unavailable row
        leaves the local cache in place here.

        This exists because ``logs/`` is excluded from Storage persistence
        while ``logs/ui_workspace_state.json`` is still in the scaffold
        hydrate set: whatever copy Storage happens to hold can never be
        refreshed, so a replica that did not personally serve the approve
        hydrates a permanently frozen ladder. Without this reconcile the
        sidecar read serves that frozen ladder and Studio offers a gate the
        project already passed.
        """
        persistence = self.get_projects_persistence(self.get_http_client())
        fetch = getattr(persistence, "fetch_user_project_approvals", None)
        if fetch is None:
            return state
        try:
            approvals = await fetch(project_id)
        except Exception as exc:  # noqa: BLE001 - reads degrade to local state
            self.log_exception(
                "SupabasePersistence",
                "checkpoint_state_read_reconcile_failed",
                exc,
                project_id=project_id,
            )
            return state
        if approvals is None:
            return state
        if dict(state.get("approvals") or {}) == dict(approvals):
            return state
        refreshed = dict(state)
        refreshed["approvals"] = dict(approvals)
        self.save_workspace_state_file(refreshed)
        return refreshed

    async def sync_checkpoint_state_to_supabase(
        self,
        project_id: str,
        approvals: dict[str, Any] | None,
        *,
        current_gate: str | None,
    ) -> None:
        try:
            await _approval_gates.sync_checkpoint_state_to_supabase(
                project_id,
                approvals,
                current_gate=current_gate,
                persistence=self.get_projects_persistence(self.get_http_client()),
                log_exception=self.log_exception,
            )
        except _approval_gates.CheckpointStateSyncError as exc:
            # Approvals are durable rows (Reliability Contract rule 9). The
            # local file is written already; the durable row is not, so the
            # paid job this approval unlocks must not start. Retryable.
            raise HTTPException(
                status_code=503,
                detail=(
                    "Could not persist the gate approval; no job was started. "
                    "Retry the approval."
                ),
                headers={"Retry-After": "5"},
            ) from exc
