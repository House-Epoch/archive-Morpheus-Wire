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


async def ensure_generated_observation_commitment(runtime, *, stage, target, revision,
                                                 director_id, media_id, media_maximum,
                                                 request_reference, compiled):
    """Hold mandatory observation before an exact modern renderer reservation.

    SQL validates the current checkpoint, selection, request bytes and worker
    claim. These holds are budget capacity, not charges or provider requests.
    Lost acknowledgements replay the same media and observer identities.
    """
    from pipeline.production.board import canonical
    from pipeline.directing.av_profiles import MAXIMUM_AV_IMAGE_REFERENCES

    if stage == 'clips':
        selected = compiled.get('selected_frame_ids')
        if (not isinstance(selected, list) or not selected or len(selected) > MAXIMUM_AV_IMAGE_REFERENCES
                or any(not isinstance(item, str) or not item for item in selected)
                or len(selected) != len(set(selected))):
            raise DirectorInputError('The full audiovisual profile requires at most ten exact selected moments before rendering')
    projection_canonical = None
    if stage == 'clips':
        decisions = await runtime.client.select_rows('morpheuswire_production_video_decisions', filters={
            'run_id': 'eq.' + runtime.identity['run_id'], 'clip_id': 'eq.' + target,
            'turn_attempt_id': 'eq.' + director_id, 'limit': '2'})
        if len(decisions) != 1:
            raise DirectorInputError('Renderer admission requires one exact current video decision')
        projection = (decisions[0].get('decision_reference') or {}).get('projection_reference')
        if projection is not None:
            projection_canonical = canonical(await runtime.read(projection, 'manifest')).decode('utf-8')
    route = director_route(runtime.config)
    price = route.tariff.reservation_snapshot(route.maximum_quantities())
    observer_id = runtime._observer_id(media_id)
    options = runtime.reasoning_reservation_options(observer_id)
    if options['repair'] != bool(runtime.repair):
        raise DirectorInputError('Observer repair authority differs from the pending renderer before rendering')
    payload = {
        'p_run_id': str(UUID(runtime.identity['run_id'])),
        'p_owner_user_id': str(UUID(runtime.identity['user_id'])),
        'p_stage': stage, 'p_target_id': target,
        'p_director_attempt_id': str(UUID(director_id)),
        'p_media_attempt_id': str(UUID(media_id)),
        'p_observer_attempt_id': str(UUID(observer_id)),
        'p_revision_stamp': revision, 'p_observer_tariff_snapshot': price,
        'p_media_maximum_micro_usd': media_maximum, 'p_repair': bool(runtime.repair),
        'p_observer_purpose': options.get('purpose', 'normal'),
        'p_request_reference': request_reference,
        'p_request_canonical': canonical(compiled).decode('utf-8'),
        'p_projection_canonical': projection_canonical,
        **{'p_' + key: value for key, value in runtime.fence.items()},
    }
    try:
        result = await runtime.client.rpc('morpheuswire_ensure_generated_observation_commitment', payload)
    except SupabaseRequestError as exc:
        code = exception_fields(exc)['error_code']
        if code in MESSAGES:
            raise DirectorInputError(MESSAGES[code]) from exc
        raise
    expected = {
        'run_id': payload['p_run_id'], 'owner_user_id': payload['p_owner_user_id'],
        'project_id': runtime.identity['project_id'], 'stage': stage, 'target_id': target,
        'director_attempt_id': payload['p_director_attempt_id'],
        'media_attempt_id': payload['p_media_attempt_id'], 'observer_attempt_id': observer_id,
        'revision_stamp': revision, 'tariff_snapshot': price,
        'maximum_micro_usd': price['maximum_micro_usd'],
        'media_maximum_micro_usd': media_maximum, 'repair': payload['p_repair'],
        'purpose': payload['p_observer_purpose'],
        'request_reference': request_reference, 'request_digest': compiled['request_digest'],
    }
    if (not isinstance(result, dict) or any(result.get(key) != value for key, value in expected.items())
            or result.get('state') not in {'held', 'redeemed'}):
        raise DirectorInputError('Generated observation commitment differs from its exact request authority')
    try:
        UUID(result['id'])
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise DirectorInputError('Generated observation commitment has no durable identity') from exc
    return result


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
