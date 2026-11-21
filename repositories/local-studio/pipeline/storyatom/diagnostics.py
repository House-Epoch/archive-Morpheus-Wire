"""Canonical diagnostic record for one Morpheus execution unit.

Studio renders this record. It must not invent a second explanation from
queue prose, purple transport state, or a web-pod filesystem check.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


def _text(value: Any) -> str:
    return str(value or "").strip()


def _texts(value: Any) -> tuple[str, ...]:
    if isinstance(value, (list, tuple, set)):
        return tuple(dict.fromkeys(_text(item) for item in value if _text(item)))
    text = _text(value)
    return (text,) if text else ()


@dataclass
class ExecutionDiagnostic:
    """One operation's durable explanation.

    Unknown provider or subprocess failures keep a bounded, redacted tail in
    ``failure_detail``. Callers must not replace that tail with a generic
    ``error`` label.
    """

    operation: str = ""
    stage: str = ""
    package_id: str = ""
    cid: str = ""
    authoring_revision: str = ""
    status: str = ""
    blocking: bool = False
    retryable: bool = False
    expected_inputs: tuple[str, ...] = ()
    resolved_inputs: tuple[str, ...] = ()
    missing_inputs: tuple[str, ...] = ()
    provider: str = ""
    provider_request_id: str = ""
    provider_status: str = ""
    artifact_status: str = ""
    storage_status: str = ""
    provider_cost: str = ""
    credits_charged: str = ""
    root_error: str = ""
    failure_class: str = ""
    failure_detail: str = ""
    upstream_operation: str = ""
    retry_target: str = ""
    started_at: str = ""
    completed_at: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        extra = payload.pop("extra", {}) or {}
        payload.update({key: value for key, value in extra.items() if value not in (None, "", [], {})})
        return {key: value for key, value in payload.items() if value not in (None, "", [], (), {})}


def diagnostic_from_mapping(payload: dict[str, Any] | None) -> ExecutionDiagnostic:
    """Accept a worker/provider dict without inventing missing fields."""
    row = payload if isinstance(payload, dict) else {}
    return ExecutionDiagnostic(
        operation=_text(row.get("operation") or row.get("job_key") or row.get("jobKey")),
        stage=_text(row.get("stage")),
        package_id=_text(row.get("package_id") or row.get("packageId")),
        cid=_text(row.get("cid") or row.get("item_id") or row.get("itemId")),
        authoring_revision=_text(
            row.get("authoring_revision")
            or row.get("authoringRevision")
            or row.get("expected_authoring_revision")
        ),
        status=_text(row.get("status")),
        blocking=bool(row.get("blocking")),
        retryable=bool(row.get("retryable")),
        expected_inputs=_texts(row.get("expected_inputs") or row.get("expectedInputs")),
        resolved_inputs=_texts(row.get("resolved_inputs") or row.get("resolvedInputs")),
        missing_inputs=_texts(row.get("missing_inputs") or row.get("missingInputs")),
        provider=_text(row.get("provider")),
        provider_request_id=_text(
            row.get("provider_request_id") or row.get("providerRequestId")
        ),
        provider_status=_text(row.get("provider_status") or row.get("providerStatus")),
        artifact_status=_text(row.get("artifact_status") or row.get("artifactStatus")),
        storage_status=_text(row.get("storage_status") or row.get("storageStatus")),
        provider_cost=_text(row.get("provider_cost") or row.get("providerCost")),
        credits_charged=_text(row.get("credits_charged") or row.get("creditsCharged")),
        root_error=_text(row.get("root_error") or row.get("rootError") or row.get("error")),
        failure_class=_text(
            row.get("failure_class") or row.get("failureClass") or row.get("reasonCode")
        ),
        failure_detail=_text(
            row.get("failure_detail") or row.get("failureDetail") or row.get("detail")
        ),
        upstream_operation=_text(
            row.get("upstream_operation") or row.get("upstreamOperation")
        ),
        retry_target=_text(row.get("retry_target") or row.get("retryTarget")),
        started_at=_text(row.get("started_at") or row.get("startedAt")),
        completed_at=_text(row.get("completed_at") or row.get("completedAt")),
    )


__all__ = ["ExecutionDiagnostic", "diagnostic_from_mapping"]
