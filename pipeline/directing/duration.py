"""Deterministic provider duration selection under frozen Story Atom authority.

No reservation or submission occurs here. Call before those boundaries; persist
this result with the compiled request, keeping semantic and execution time apart.
"""
from copy import deepcopy
import json

from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import digest

CONTRACT_VERSION = 'storyatom.director_semantics/v2'


class DurationBlock(DirectorInputError):
    def __init__(self, reason_code, message, **details):
        self.reason_code = reason_code
        self.details = {'reason_code': reason_code, 'requires_user_input': False, **details}
        super().__init__(message)


def normalize_duration(*, intent: dict, target_duration_ms: int,
                       duration_reason: str | None, provider_supported_ms: list[int]) -> dict:
    """Choose nearest legal value, breaking ties toward the shorter value.

    Input is the already accepted new-version ClipIntent. Local defensive checks
    refuse malformed bounds, unstated dialogue liability and legacy objects; this
    helper never grants or expands narrative authority.
    """
    if intent.get('director_contract_version') != CONTRACT_VERSION:
        raise DurationBlock('duration_contract_mismatch', 'Legacy timing cannot enter new duration normalization.')
    authority = intent.get('duration_authority')
    keys = {'mode', 'fixed_ms', 'minimum_ms', 'maximum_ms', 'locked_dialogue_ms'}
    if (not isinstance(authority, dict) or set(authority) != keys
            or any(type(authority.get(key)) is not int for key in ('minimum_ms', 'maximum_ms', 'locked_dialogue_ms'))):
        raise DurationBlock('duration_authority_conflict', 'Complete typed Story Atom duration authority is required.')
    low, high, locked = (authority[key] for key in ('minimum_ms', 'maximum_ms', 'locked_dialogue_ms'))
    if not 0 < low <= high or not 0 <= locked <= high:
        raise DurationBlock('duration_authority_conflict', 'Story Atom timing bounds or dialogue floor conflict.')
    fixed = authority['mode'] == 'fixed'
    if (fixed and (type(authority['fixed_ms']) is not int or authority['fixed_ms'] != low or low != high)
            or not fixed and (authority['mode'] != 'director_selectable' or authority['fixed_ms'] is not None)):
        raise DurationBlock('duration_authority_conflict', 'Duration mode must retain exact fixed or delegated authority.')
    design = intent.get('base_design', {})
    timing = design.get('dialogue_timing')
    # Align with Story Atom #142 ClipIntent / video-director semantics: locked_dialogue_ms
    # floors provider duration choice; newly authored speech must fit the directed clock.
    if (not isinstance(timing, list) or any(not isinstance(row, dict)
            or type(row.get('start_ms')) is not int or type(row.get('end_ms')) is not int
            or not 0 <= row['start_ms'] < row['end_ms']
            or (type(target_duration_ms) is int and row['end_ms'] > target_duration_ms)
            for row in timing)):
        raise DurationBlock('duration_authority_conflict', 'Duration authority does not cover locked dialogue timing.')
    if not fixed and (not isinstance(duration_reason, str) or not duration_reason.strip()):
        raise DurationBlock('duration_reason_required', 'Delegated visual pacing requires a duration rationale.')
    if type(target_duration_ms) is not int or not max(low, locked) <= target_duration_ms <= high:
        raise DurationBlock('duration_outside_authority', 'Director target is outside Story Atom temporal authority.')
    if not isinstance(provider_supported_ms, list) or any(type(ms) is not int or ms < 1 for ms in provider_supported_ms):
        raise DurationBlock('provider_duration_capability_invalid', 'Provider duration evidence must contain exact positive milliseconds.')
    supported = sorted(set(provider_supported_ms))
    legal = [ms for ms in supported if max(low, locked) <= ms <= high]
    if not legal:
        raise DurationBlock('capability_block', 'No provider duration satisfies Story Atom authority.',
            required_capability='duration_within_authorized_envelope',
            authorized_minimum_ms=low, authorized_maximum_ms=high,
            locked_dialogue_ms=locked, provider_supported_ms=supported)
    chosen = min(legal, key=lambda ms: (abs(ms-target_duration_ms), ms))
    return {'format': 'ms.duration_execution/v1', 'contract_version': CONTRACT_VERSION,
        'intent_sha256': digest(intent), 'duration_authority': deepcopy(authority),
        'director_target_duration_ms': target_duration_ms, 'director_duration_reason': duration_reason,
        'provider_supported_duration_values': supported, 'provider_execution_duration_ms': chosen,
        'normalization_decision': 'exact' if chosen == target_duration_ms else 'nearest_legal_shorter_on_tie'}


def profile_durations(profile) -> list[int]:
    """Use the installed compiler's existing whole-second profile contract.

    This is not another capability registry. video_routes.compile_video_request
    already enforces integer seconds and the same finite profile bounds.
    """
    if profile.exclusion_reasons:
        raise DurationBlock('capability_block', 'Selected provider profile is not enabled for execution.',
                            required_capability='verified_provider_profile')
    start = ((profile.minimum_duration_ms + 999) // 1000) * 1000
    return list(range(start, profile.maximum_duration_ms + 1, 1000))


def preflight_duration_capacity(prepared) -> None:
    """A known impossible envelope must not buy even another Director request."""
    from pipeline.directing.video_routes import get_video_profile
    task = json.loads(prepared.assembled.task_json)
    intent = task['TARGET_CLIP']['intent']
    options = task['EXECUTION']['operation_options']
    blocked = []
    for option in options:
        if not option.get('enabled') or option.get('eligibility') != 'eligible':
            continue
        profile = get_video_profile(option['request_profile_id'])
        try:
            normalize_duration(intent=intent, target_duration_ms=intent['base_design']['target_duration_ms'],
                duration_reason='Capacity check only; no Director timing choice has been made.',
                provider_supported_ms=profile_durations(profile))
        except DurationBlock as exc:
            if exc.reason_code != 'capability_block':
                raise
            blocked.append({'request_profile_id': profile.request_profile_id, **exc.details})
        else:
            return
    raise DurationBlock('capability_block', 'No enabled provider can execute the authorized duration.',
        required_capability='duration_within_authorized_envelope', profiles=blocked)


def validate_duration_execution(record: dict, profile) -> None:
    """Recheck immutable normalization against installed executable capability.

    The accepted intent hash is checked against the actual intent at acceptance;
    this dispatch guard independently rejects altered bounds or selection.
    """
    try:
        synthetic = {'director_contract_version': CONTRACT_VERSION,
            'duration_authority': record['duration_authority'], 'base_design': {'dialogue_timing': []}}
        expected = normalize_duration(intent=synthetic,
            target_duration_ms=record['director_target_duration_ms'],
            duration_reason=record['director_duration_reason'], provider_supported_ms=profile_durations(profile))
        identity = record['intent_sha256']
        if not isinstance(identity, str) or len(identity) != 64 or any(c not in '0123456789abcdef' for c in identity):
            raise ValueError('Invalid intent hash')
        expected['intent_sha256'] = identity
        if expected != record:
            raise ValueError('Normalization changed')
    except (KeyError, TypeError, ValueError) as exc:
        raise DurationBlock('duration_execution_invalid', 'Saved provider duration evidence is invalid.') from exc
