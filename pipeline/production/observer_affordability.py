"""Reserve mandatory observation capacity without inventing a provider request."""

from __future__ import annotations

from uuid import UUID

from core.production_outcomes import exception_fields
from persistence.client import SupabaseRequestError
from pipeline.directing.executor_config import director_route
from pipeline.directing.prompts import DirectorInputError

MESSAGES = {
    "production_observer_funding_required": (
        "The remaining approved budget cannot fund this take's required reasoning and observation. "
        "Review the budget before starting another render; existing paid results remain recoverable."
    ),
    "production_observer_call_capacity_required": (
        "This take needs another observer call, but the approved reasoning call limit has no room. "
        "Review the call limit before rendering; existing paid results remain recoverable."
    ),
    "production_observer_purpose_capacity_required": (
        "The approved repair or replan call allowance cannot cover the mandatory observation. "
        "Review that allowance before starting another render; existing paid results remain recoverable."
    ),
}


async def ensure_observer_affordability(
    runtime,
    *,
    stage: str,
    target: str,
    revision: dict,
    director_id: str,
    media_id: str,
    observer_id: str,
) -> dict:
    """Only call before new/never-submitted work, never to retrieve bought output."""
    if stage not in {"frames", "clips"}:
        raise DirectorInputError("Observation funding requires an authored media stage")
    route = director_route(runtime.config)
    price = route.tariff.reservation_snapshot(route.maximum_quantities())
    options = runtime.reasoning_reservation_options(observer_id)
    director_options = runtime.reasoning_reservation_options(director_id)
    expected = {
        "run_id": str(UUID(runtime.identity["run_id"])),
        "owner_user_id": str(UUID(runtime.identity["user_id"])),
        "project_id": runtime.identity["project_id"],
        "stage": stage,
        "target_id": target,
        "director_attempt_id": str(UUID(director_id)),
        "media_attempt_id": str(UUID(media_id)),
        "observer_attempt_id": str(UUID(observer_id)),
        "revision_stamp": revision,
        "tariff_snapshot": price,
        "maximum_micro_usd": price["maximum_micro_usd"],
        "director_repair": director_options["repair"],
        "director_purpose": director_options.get("purpose", "normal"),
        "repair": options["repair"],
        "purpose": options.get("purpose", "normal"),
    }
    payload = {
        "p_" + key: value
        for key, value in expected.items()
        if key not in {"project_id", "maximum_micro_usd"}
    }
    payload.update({"p_" + key: value for key, value in runtime.fence.items()})
    try:
        result = await runtime.client.rpc(
            "morpheuswire_ensure_observer_commitment", payload
        )
    except SupabaseRequestError as exc:
        code = exception_fields(exc)["error_code"]
        if code in MESSAGES:
            raise DirectorInputError(MESSAGES[code]) from exc
        raise
    if (
        not isinstance(result, dict)
        or any(result.get(key) != value for key, value in expected.items())
        or not isinstance(result.get("state"), str)
        or result.get("state") not in {"held", "redeemed"}
    ):
        raise DirectorInputError(
            "Observation funding differs from its exact run, target, or frozen tariff"
        )
    try:
        UUID(result["id"])
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise DirectorInputError("Observation funding has no durable identity") from exc
    return result
