"""Bounded output capacity and exact evidence for a single coverage repair."""
from dataclasses import replace

OUTPUT_TOKENS = 32768


def coverage_route(route):
    # This is a server-owned owner-call ceiling, priced before reservation.
    # Archived requests retain their persisted route, including the old 8192 cap.
    if route.model != 'grok-4.6':
        return route
    result = replace(route, max_output_tokens=max(route.max_output_tokens, OUTPUT_TOKENS))
    result.validate()
    return result


def truncated_coverage(plan, request, attempt, response):
    try:
        runtime = request['task']['runtime_context']
        return (plan['format'] == 'ms.spend_authorization/v1'
            and runtime['spend_authorization'] == plan
            and request['phase'] == 'coverage'
            and runtime['coverage_policy'] == 'ms.sequential_coverage/v1'
            and 'coverage_output_repair' not in runtime
            and attempt['status'] == 'complete' and attempt['outcome'] == 'delivered'
            and response['id'] == attempt['provider_request_id']
            and response['model'] == attempt['tariff_snapshot']['model'] == 'grok-4.6'
            and response['status'] == 'incomplete'
            and response['incomplete_details'] == {'reason': 'max_output_tokens'}
            and type(response['max_output_tokens']) is int
            and 0 < response['max_output_tokens'] < OUTPUT_TOKENS)
    except (KeyError, TypeError):
        return False
