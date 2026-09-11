"""Recognize the retired one-frame compatibility allocation, never arbitrary author failures."""


def legacy_coverage_rejection(plan, request, response):
    runtime = request.get('task', {}).get('runtime_context', {})
    errors = response.get('errors')
    scenes = plan.get('scene_ids')
    return (plan.get('format') == 'ms.spend_authorization/v1'
        and request.get('phase') == 'coverage'
        and runtime.get('coverage_policy') is None
        and runtime.get('spend_authorization') == plan
        and runtime.get('assignment', {}).get('scene_allocations') == [
            {'scene_id': scene, 'minimum': 1, 'target': 1, 'maximum': 1} for scene in (scenes or [])]
        and bool(scenes) and response.get('request_id') == request.get('request_id')
        and response.get('status') == 'needs_replan' and response.get('result') is None
        and isinstance(errors, list) and bool(errors)
        and any(isinstance(error, dict) and error.get('code') in {'FrameBudgetTooSmall', 'allocation_max_below_story_need'}
                for error in errors)
        and all(isinstance(error, dict) and error.get('code') in {
                    'FrameBudgetTooSmall', 'ChronologyExceedsExactFrameCap', 'allocation_max_below_story_need',
                    'chronology_cannot_pack', 'beats_require_distinct_stills'}
                and error.get('severity') == 'blocking' for error in errors))
