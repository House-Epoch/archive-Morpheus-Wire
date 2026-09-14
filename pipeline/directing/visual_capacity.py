"""Versioned renderer bounds; never edit or approve authored looks.

The full clip compiler still checks facts, dialogue, locks and selected visual
inputs. Passing this preliminary bound does not prove that complete prompt fits.
"""
from __future__ import annotations

from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_compile import _json, renderer_envelope_floor
from pipeline.directing.video_routes import video_operation_options
from pipeline.production.board import digest
from pipeline.production.spend_envelope import scene_ids_from_authorization


def scene_ids_from_plan(plan: dict) -> list[str]:
    return scene_ids_from_authorization(plan)


def video_planned(plan: dict) -> bool:
    from pipeline.production.spend_envelope import SPEND_AUTHORIZATION_FORMAT
    if plan.get('format') == SPEND_AUTHORIZATION_FORMAT:
        return plan.get('video_enabled') is True
    return all(type(plan.get(key)) is int and plan[key] > 0 for key in
        ('video_attempt_cap', 'generated_video_ms_cap', 'delivered_video_ms_cap'))


def renderer_constraints(config: dict | None, reference: dict | None, plan: dict, *,
        evidence_format: str = 'ms.visual_renderer_constraints/v2') -> dict:
    """Read recorded evidence without making expired configs undisplayable.

    Execution still validates the executor's current validity separately. This
    immutable description must also remain identical during owner-input replay.
    """
    if evidence_format not in {'ms.visual_renderer_constraints/v1', 'ms.visual_renderer_constraints/v2'}:
        raise DirectorInputError('Unknown visual renderer constraints evidence version')
    envelope = evidence_format == 'ms.visual_renderer_constraints/v2'
    applicable = video_planned(plan)
    result = {'format': evidence_format, 'applicable': applicable,
        'executor_reference': reference, 'executor_sha256': digest(config) if config is not None else None,
        'authorization_sha256': digest(plan),
        'scene_ids': sorted(scene_ids_from_plan(plan)),
        'length_unit': 'unicode_characters', 'bound_scope': (
            'look_and_compiler_envelope_lower_bound' if envelope else 'look_only_lower_bound'),
        'complete_prompt_check_required': True, 'profiles': []}
    if envelope:
        result['compiler_envelope_version'] = 'ms.video_renderer_envelope/v1'
        result['compiler_envelope_overhead_characters'] = (
            len(_json(renderer_envelope_floor({}))) - len(_json({'approved_look': {}})))
    if not applicable:
        return result
    if not config or not reference:
        return {**result, 'unavailable_reason': 'The video plan has no exact frozen executor reference.'}
    if config.get('format') != 'ms.executor_config/v1':
        raise DirectorInputError('Visual renderer constraints require the exact frozen executor configuration')
    evidence = {entry['request_profile_id']: {
        'account_access': entry.get('account_access') is True and entry.get('capability_verified') is True,
        'budget_authorized': True, 'transport_canary_passed': entry.get('transport_canary_passed'),
        'schema_sha256': entry.get('schema_sha256'), 'capability_revision': config['capability_revision'],
        'tariff_revision': config['tariff_revision'],
        **({'explicit_resolution_authorized': True}
           if entry.get('explicit_resolution_authorized') is True else {})}
        for entry in config['videos']}
    result['executor_revision'] = config['revision']
    result['executor_expires_at'] = config['expires_at']
    result['profiles'] = [{'request_profile_id': option['request_profile_id'],
        'maximum_characters': option['prompt_contract']['maximum']}
        for option in video_operation_options(evidence=evidence)
        if option['request_profile_id'] in evidence and option['eligibility'] == 'eligible']
    if not result['profiles']:
        result['unavailable_reason'] = 'No installed eligible video renderer is present in this frozen executor.'
    return result


async def frozen_renderer_constraints(read, context: dict) -> dict:
    plan = context['plan']
    reference = context['refs'].get('executor_config')
    config = await read(reference, 'manifest') if reference and video_planned(plan) else None
    return renderer_constraints(config, reference if config is not None else None, plan)


def visual_renderer_capacity(bible: dict, constraints: dict) -> dict:
    """Exclude replaced fields only from the bound, never from the actual look.

    A scene replacement/clear can shorten a whole base field. Dropping that
    field here is conservative even when semantic preflight rejects the
    override. Append operations cannot reduce the serialized base field.
    """
    evidence_format = constraints.get('format')
    if evidence_format not in {'ms.visual_renderer_constraints/v1', 'ms.visual_renderer_constraints/v2'}:
        raise DirectorInputError('Unknown visual renderer constraints evidence version')
    envelope = evidence_format == 'ms.visual_renderer_constraints/v2'
    profiles = constraints['profiles']
    applicable = constraints['applicable']
    scenes, issues = [], []
    if applicable and not profiles:
        issues.append({'code': 'VISUAL_RENDERER_UNAVAILABLE', 'pointer': '/executor_config',
            'message': constraints.get('unavailable_reason', 'No eligible video renderer is available.')})
    for scene in constraints['scene_ids'] if applicable else []:
        excluded = {item['pointer'].removeprefix('/values/').split('/')[0].replace('~1', '/').replace('~0', '~')
            for item in bible['overrides']
            if item['scope_id'] == scene and item['operation'] in {'replace', 'clear'}
            and item['pointer'].startswith('/values/')}
        if any(item['scope_id'] == scene and item['operation'] in {'replace', 'clear'}
                and item['pointer'] in {'', '/values'} for item in bible['overrides']):
            excluded = set(bible['values'])
        values = {key: value for key, value in bible['values'].items() if key not in excluded}
        count = len(_json({'approved_look': values}))
        floor = len(_json(renderer_envelope_floor(values))) if envelope else count
        fits = [row['request_profile_id'] for row in profiles if floor <= row['maximum_characters']]
        scenes.append({'scene_id': scene, 'look_floor_characters': count,
            'excluded_from_lower_bound_only': sorted(excluded),
            'profiles_fitting_look_floor': [row['request_profile_id'] for row in profiles if count <= row['maximum_characters']]})
        if envelope:
            scenes[-1].update(compiler_envelope_floor_characters=floor,
                compiler_envelope_overhead_characters=floor-count,
                profiles_fitting_compiler_envelope_floor=fits)
        if profiles and not fits:
            issues.append({'code': 'VISUAL_RENDERER_CAPACITY', 'pointer': '/values',
                'scene_id': scene, 'message': f'Scene {scene} requires at least {floor} Unicode characters for '
                + (f'the look and mandatory renderer envelope ({count} for the look alone plus {floor-count} empty structure); '
                    if envelope else 'the look alone; ')
                + 'eligible total prompt limits are ' + ', '.join(
                    f"{row['request_profile_id']}={row['maximum_characters']}" for row in profiles)
                + '. Request concise equivalent visual values preserving every executable constraint. '
                'The complete clip also needs exact facts, dialogue, locks and visual-input guidance; no content was truncated.'})
    return {'format': 'ms.visual_renderer_capacity/v2' if envelope else 'ms.visual_renderer_capacity/v1', 'bible_id': bible['bible_id'],
        'bible_sha256': digest(bible), 'constraints_sha256': digest(constraints),
        'constraints': constraints, 'applicable': applicable, 'available': bool(profiles) if applicable else None,
        'blocked': bool(issues), 'scenes': scenes, 'issues': issues,
        'complete_prompt_check_required': True, 'automatic_acceptance': False}


def require_renderer_capacity(evidence: dict) -> None:
    if evidence['blocked']:
        raise DirectorInputError(' '.join(item['message'] for item in evidence['issues']))


async def check_runtime_look_capacity(runtime) -> dict:
    if not video_planned(runtime.context['plan']):
        return {'applicable': False, 'blocked': False}
    constraints = await frozen_renderer_constraints(runtime.read, runtime.context)
    bible = await runtime.read(runtime.context['refs']['visual_bible'], 'look')
    evidence = visual_renderer_capacity(bible, constraints)
    require_renderer_capacity(evidence)
    return evidence
