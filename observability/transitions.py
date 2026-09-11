"""Reasoned operational transitions within the canonical execution trace."""
from uuid import uuid4

from observability.redaction import redact_observability_payload
from observability.trace import runtime_trace


async def record_transition(runtime, *, entity_type: str, entity_id: str, from_state: str | None,
                            to_state: str, reason_code: str, reason_reference: dict | None = None,
                            transition_id: str | None = None):
    if not all((entity_type, entity_id, to_state, reason_code)):
        raise ValueError('State transitions require an entity, target state and reason')
    context = runtime_trace(runtime)
    return await runtime.client.rpc('morpheuswire_record_execution_transition', {
        'p_owner_user_id': context.owner_user_id,
        'p_transition': redact_observability_payload({
            'id': transition_id or str(uuid4()), 'trace_id': context.trace_id,
            'span_id': context.span_id, 'project_id': context.project_id,
            'production_run_id': context.production_run_id, 'entity_type': entity_type,
            'entity_id': entity_id, 'from_state': from_state, 'to_state': to_state,
            'reason_code': reason_code, 'reason_reference': reason_reference})})
