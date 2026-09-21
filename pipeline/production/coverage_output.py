"""Bounded output capacity and exact evidence for a single owner repair."""
from dataclasses import replace

OUTPUT_TOKENS = 32768
OWNER_OUTPUT_PHASES = frozenset({'coverage', 'clip_planning', 'clip_performance'})


def owner_output_route(route):
    # This is a server-owned owner-call ceiling, priced before reservation.
    # Archived requests retain their persisted route, including the old 8192 cap.
    if route.model not in {'grok-4.6', 'grok-4.7'}:
        return route
    result = replace(route, max_output_tokens=max(route.max_output_tokens, OUTPUT_TOKENS))
    result.validate()
    return result


def coverage_route(route):
    return owner_output_route(route)


def truncated_owner_output(plan, request, attempt, response):
    try:
        runtime = request['task']['runtime_context']
        phase = request['phase']
        return (plan['format'] == 'ms.spend_authorization/v1'
            and runtime['spend_authorization'] == plan
            and phase in OWNER_OUTPUT_PHASES
            and (phase != 'coverage' or runtime['coverage_policy'] == 'ms.sequential_coverage/v1')
            and 'coverage_output_repair' not in runtime
            and attempt['status'] == 'complete' and attempt['outcome'] == 'delivered'
            and response['id'] == attempt['provider_request_id']
            and response['model'] == attempt['tariff_snapshot']['model']
            and response['model'] in {'grok-4.6', 'grok-4.7'}
            and response['status'] == 'incomplete'
            and response['incomplete_details'] == {'reason': 'max_output_tokens'}
            and type(response['max_output_tokens']) is int
            and 0 < response['max_output_tokens'] < OUTPUT_TOKENS)
    except (KeyError, TypeError):
        return False


def truncated_coverage(plan, request, attempt, response):
    try:
        if request['phase'] != 'coverage':
            return False
    except (KeyError, TypeError):
        return False
    return truncated_owner_output(plan, request, attempt, response)
