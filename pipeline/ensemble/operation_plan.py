"""Local provider-cost estimates and explicit operation approval.

This module has no account, wallet, subscription, payment, or hosted-state
integration. Its estimates come from the repository's provider price table;
approval only records that the local operator accepted this exact plan.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Sequence

from pipeline.media.local_operations import estimate_provider_cost


class OperationApprovalRequired(RuntimeError):
    """The provider operation has no approval for its current exact inputs."""


@dataclass(frozen=True, slots=True)
class ProviderOperationPlan:
    project_id: str
    stage: str
    authoring_hash: str
    authoring_revision: str
    items: tuple[str, ...]
    estimated_provider_cost_usd: float
    plan_hash: str


@dataclass(frozen=True, slots=True)
class ProviderApproval:
    actor_id: str
    max_usd: float
    idempotency_key: str


def finalize_operation_plan(
    *,
    project_id: str,
    stage: str,
    authoring_hash: str,
    authoring_revision: str = "",
    items: Sequence[str],
    clip_seconds: dict[str, float] | None = None,
) -> ProviderOperationPlan:
    item_ids = tuple(str(item) for item in items)
    estimate = estimate_provider_cost(stage)
    unit_cost = estimate.estimated_usd
    if unit_cost is None:
        raise OperationApprovalRequired(f"No local provider estimate is available for stage {stage!r}")
    quantity = sum(
        max(0.0, float((clip_seconds or {}).get(item, 0.0)))
        if stage == "clips"
        else 1.0
        for item in item_ids
    )
    maximum = round(float(unit_cost) * quantity, 6)
    body = {
        "project_id": str(project_id),
        "stage": str(stage),
        "authoring_hash": str(authoring_hash),
        "authoring_revision": str(authoring_revision),
        "items": list(item_ids),
        "clip_seconds": dict(clip_seconds or {}),
        "estimated_provider_cost_usd": maximum,
    }
    plan_hash = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return ProviderOperationPlan(
        project_id=str(project_id),
        stage=str(stage),
        authoring_hash=str(authoring_hash),
        authoring_revision=str(authoring_revision),
        items=item_ids,
        estimated_provider_cost_usd=maximum,
        plan_hash=plan_hash,
    )


def require_operation_approval(
    plan: ProviderOperationPlan,
    *,
    require_approval: bool,
    approval: ProviderApproval | None,
) -> ProviderOperationPlan:
    if not require_approval:
        return plan
    if approval is None:
        raise OperationApprovalRequired("Explicit local approval is required before provider access")
    if not approval.actor_id.strip() or not approval.idempotency_key.strip():
        raise OperationApprovalRequired("Local approval must identify an operator and approval key")
    if float(approval.max_usd) < plan.estimated_provider_cost_usd:
        raise OperationApprovalRequired("Local approval limit is below this operation's provider-cost estimate")
    return plan


__all__ = [
    "OperationApprovalRequired",
    "ProviderApproval",
    "ProviderOperationPlan",
    "finalize_operation_plan",
    "require_operation_approval",
]
