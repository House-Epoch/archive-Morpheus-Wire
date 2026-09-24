"""Closed operational vocabulary; private diagnostics never become log text."""

from __future__ import annotations

from uuid import UUID

SQL_STATES = frozenset({"P0001", "55P03", "40001", "42501", "23503", "23505", "23514",
                        "42703", "42883", "42P01"})
OBSERVER_CAPACITY_CODES = frozenset(
    {
        "production_observer_funding_required",
        "production_observer_call_capacity_required",
        "production_observer_purpose_capacity_required",
        "production_av_observation_funding_required",
        "production_av_observation_call_capacity_required",
    }
)
APPLICATION_CODES = frozenset(
    {
        "production_media_original_usage_interval_not_unique",
        "production_media_original_usage_attempt_required",
        "production_media_original_usage_job_conflict",
        "production_media_original_usage_response_required",
        "production_media_usage_attribution_required",
        "production_media_attribution_usage_interval_conflict",
        "production_media_attribution_wallet_conflict",
        "production_media_attribution_replay_conflict",
        "production_run_purpose_limit",
        "production_observer_funding_required",
        "production_observer_call_capacity_required",
        "production_observer_purpose_capacity_required",
        "production_observer_commitment_required",
        "production_observer_commitment_conflict",
        "production_clip_machine_verdict_required",
        "production_clip_machine_verdict_invalid",
        "production_av_commitment_required",
        "machine_clip_verdict_required",
        "machine_clip_acceptance_mismatch",
        "production_acceptance_attempt_unsettled",
        "production_stale_fence",
        "production_clip_required_frame_unaccepted",
        "production_clip_delivery_invalid",
    }
)
ERROR_TYPES = {
    "SupabaseRequestError": ("cloud_state_operation_failed", "fault"),
    "DirectorInputError": ("authored_input_invalid", "needs_input"),
    "HandoffContractError": ("source_contract_invalid", "needs_input"),
    "VideoProfileError": ("renderer_unavailable", "needs_input"),
    "PaidDirectorError": ("paid_request_failed", "fault"),
}
PAID_STATES = {
    "submission_already_started": ("provider_submission_pending", "controlled_pending"),
    "awaiting_same_response": ("provider_response_pending", "controlled_pending"),
    "awaiting_same_artifact": ("saved_artifact_pending", "controlled_pending"),
    "awaiting_terminal_status": ("provider_response_pending", "controlled_pending"),
    "awaiting_wallet_settlement": ("wallet_settlement_pending", "controlled_pending"),
    "awaiting_actual_cost": ("paid_cost_reconciliation_required", "needs_input"),
    "operator_reconciliation": ("paid_request_reconciliation_required", "needs_input"),
    "replacement_required": ("provider_replacement_required", "needs_input"),
    "awaiting_reconciliation": ("paid_recovery_failed", "fault"),
}
PAID_REASONS = {
    # Closed machine codes only; never copy free-form vendor messages to logs.
    "storyatom_assignment_changed": ("storyatom_assignment_changed", "needs_input"),
    "storyatom_binding_id": ("storyatom_binding_id", "needs_input"),
    "storyatom_reference_authority_expanded": ("storyatom_reference_authority_expanded", "needs_input"),
    "storyatom_invalid_shape": ("storyatom_invalid_shape", "needs_input"),
    "capability_block": ("capability_block", "needs_input"),
    "provider_execution_failed": ("provider_execution_failed", "needs_input"),
    "observation_validation_failed": ("observation_validation_failed", "needs_input"),
    "paid_response_validation_failed": (
        "paid_response_validation_failed",
        "needs_input",
    ),
    "provider_model_mismatch": ("provider_model_mismatch", "fault"),
    "provider_storage_limit": ("provider_response_storage_limit", "needs_input"),
    "provider_response_unavailable": ("provider_response_unavailable", "needs_input"),
    "provider_recovery_window_exhausted": ("provider_recovery_window_exhausted", "needs_input"),
    "provider_recovery_window_active": ("provider_recovery_window_active", "controlled_pending"),
    "database_transaction_retry": ("cloud_transaction_retry", "controlled_pending"),
}
DONE_STATES = frozenset(
    {
        "delivered",
        "paid_response_recovered",
        "provider_failed",
        "operator_replaced_pending_reconciliation",
    }
)


def _allowed(value, choices):
    return isinstance(value, str) and value in choices


def exception_fields(exc: Exception) -> dict:
    """Read only exact known PostgREST codes, never exception text or URLs."""
    import httpx

    from core.cloud_errors import SupabaseRequestError

    code, kind = ERROR_TYPES.get(type(exc).__name__, ("runtime_failed", "fault"))
    state = None
    if type(exc).__name__ == "DirectorInputError" and isinstance(
        exc.__cause__, SupabaseRequestError
    ):
        original = exception_fields(exc.__cause__)
        if original["error_code"] in OBSERVER_CAPACITY_CODES:
            return {**original, "outcome_class": "needs_input"}
    if isinstance(exc, SupabaseRequestError):
        state = getattr(exc, "database_code", None)
        state = state if _allowed(state, SQL_STATES) else None
        cause = exc.__cause__
        if (
            isinstance(cause, httpx.HTTPStatusError)
            and 400 <= cause.response.status_code <= 599
            and len(cause.response.content) <= 65_536
        ):
            try:
                details = cause.response.json()
            except (ValueError, RecursionError):
                details = None
            if isinstance(details, dict) and _allowed(details.get("code"), SQL_STATES):
                state = details["code"]
                if state == "P0001" and _allowed(
                    details.get("message"), APPLICATION_CODES
                ):
                    code = details["message"]
                    if (
                        code == "production_run_purpose_limit"
                        or code in OBSERVER_CAPACITY_CODES
                    ):
                        kind = "needs_input"
        if state in {"55P03", "40001"}:
            code = "cloud_transaction_retry"
    return {"error_code": code, "database_code": state, "outcome_class": kind}


def _uuid(value):
    try:
        return str(UUID(value)) if isinstance(value, str) and len(value) <= 36 else None
    except ValueError:
        return None


def _failure(value):
    if _allowed(value.get("reason_code"), PAID_REASONS):
        return PAID_REASONS[value["reason_code"]]
    code = value.get("error_code")
    if isinstance(code, str) and code in APPLICATION_CODES:
        return (
            code,
            "needs_input"
            if code == "production_run_purpose_limit" or code in OBSERVER_CAPACITY_CODES
            else "fault",
        )
    if code == "cloud_transaction_retry":
        return code, "fault"
    kind = value.get("error_type") or value.get("reason")
    return (
        ERROR_TYPES.get(kind, ("runtime_failed", "fault"))
        if isinstance(kind, str)
        else ("runtime_failed", "fault")
    )


def worker_outcome(
    binding: dict,
    value: dict | None = None,
    *,
    diagnostic=None,
    verified=False,
    fault_code=None,
) -> dict:
    """Return scalars only, after claim matching and optional cloud verification."""
    stage = binding.get("operation")
    stage = stage if _allowed(stage, {"prepare", "frames", "clips"}) else "unknown"
    run_id = _uuid(binding.get("run_id"))
    result = {
        "run_id": run_id,
        "stage": stage,
        "status": "fault",
        "error_code": "result_protocol_invalid",
        "diagnostic_artifact_id": None,
        "outcome_class": "fault",
        "location": "worker_result_protocol",
        "database_code": None,
    }
    if fault_code:
        if fault_code == "result_verification_failed":
            result.update(error_code=fault_code, location="worker_result_verification")
        return result
    if (
        not isinstance(value, dict)
        or _uuid(value.get("run_id")) != run_id
        or run_id is None
        or value.get("stage") != stage
        or not verified
    ):
        return result
    status = value.get("status")
    defaults = {
        "complete": ("none", "complete"),
        "generated": ("production_lane_progress", "controlled_pending"),
        "pending_review": ("owner_review_required", "controlled_pending"),
        "awaiting_provider": ("provider_response_pending", "controlled_pending"),
        "awaiting_reservation": ("cloud_transaction_retry", "controlled_pending"),
        "needs_input": ("production_input_required", "needs_input"),
    }
    if not _allowed(status, defaults):
        return result
    code, kind = defaults[status]
    location = "director_result"
    ref = value.get("diagnostic_reference")
    artifact_id = _uuid(ref.get("artifact_id")) if isinstance(ref, dict) else None
    state = None
    if (
        isinstance(diagnostic, dict)
        and diagnostic.get("format") == "ms.director_pending/v1"
        and isinstance(value.get("target_id"), str)
        and value["target_id"]
        and diagnostic.get("target_id") == value["target_id"]
    ):
        reason = diagnostic.get("reason")
        code, kind = (
            PAID_STATES.get(
                reason, ("paid_request_reconciliation_required", "needs_input")
            )
            if isinstance(reason, str)
            else ("paid_recovery_failed", "fault")
        )
        if _allowed(diagnostic.get("provider_reason"), PAID_REASONS):
            code, kind = PAID_REASONS[diagnostic["provider_reason"]]
        location = "paid_request"
    if (
        status == "awaiting_reservation"
        and isinstance(diagnostic, dict)
        and diagnostic.get("format") == "ms.media_reservation_retry/v1"
        and diagnostic.get("run_id") == value.get("run_id")
        and diagnostic.get("stage") == stage
    ):
        location = "media_reservation"
        state = diagnostic.get("database_code")
    if isinstance(diagnostic, dict) and diagnostic.get("run_id") == value.get("run_id"):
        if (
            diagnostic.get("format") == "ms.director_runtime_diagnostic/v1"
            and diagnostic.get("stage") == stage
        ):
            code, kind = _failure(diagnostic)
            location = "director_runtime"
            state = diagnostic.get("database_code")
        elif diagnostic.get("format") == "ms.paid_recovery/v1":
            location = "paid_recovery"
            rows = diagnostic.get("results")
            code, kind = "paid_recovery_failed", "fault"
            if isinstance(rows, list) and len(rows) <= 1000:
                failures = []
                for row in rows:
                    paid = row.get("result") if isinstance(row, dict) else None
                    if not isinstance(paid, dict):
                        failures.append(("paid_recovery_failed", "fault", None))
                        continue
                    if _allowed(paid.get("status"), DONE_STATES):
                        continue
                    paid_status = paid.get("status")
                    item = (
                        PAID_STATES.get(paid_status, ("paid_recovery_failed", "fault"))
                        if isinstance(paid_status, str)
                        else ("paid_recovery_failed", "fault")
                    )
                    if paid.get("status") == "awaiting_reconciliation":
                        item = _failure(paid)
                    elif _allowed(paid.get("reason"), PAID_REASONS):
                        item = PAID_REASONS[paid["reason"]]
                    failures.append((*item, paid.get("database_code")))
                if failures:
                    code, kind, state = max(
                        failures,
                        key=lambda item: {
                            "controlled_pending": 0,
                            "needs_input": 1,
                            "fault": 2,
                        }[item[1]],
                    )
                elif rows:
                    code, kind = defaults[status]
    result.update(
        status=status,
        error_code=code,
        diagnostic_artifact_id=artifact_id,
        outcome_class=kind,
        location=location,
        database_code=state if _allowed(state, SQL_STATES) else None,
    )
    return result
