from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from pipeline.directing.duration import CONTRACT_VERSION, DurationBlock, normalize_duration, profile_durations
from pipeline.directing.video_routes import get_video_profile


def intent(mode='director_selectable'):
    return {'director_contract_version': CONTRACT_VERSION, 'clip_id': 'clip_1',
        'required_progression': ['Look toward key; do not reach.'],
        'duration_authority': {'mode': mode, 'fixed_ms': 5000 if mode == 'fixed' else None,
            'minimum_ms': 5000 if mode == 'fixed' else 3000, 'maximum_ms': 5000 if mode == 'fixed' else 6000,
            'locked_dialogue_ms': 2800},
        'base_design': {'dialogue_timing': [{'utterance_id': 'dlg_1', 'start_ms': 0, 'end_ms': 2800}]}}


def normalize(value=None, target=4200, supported=None, reason='Let the authorized recognition settle.'):
    return normalize_duration(intent=value if value is not None else intent(), target_duration_ms=target,
        duration_reason=reason, provider_supported_ms=[4000, 6000, 8000] if supported is None else supported)


def test_nearest_legal_duration_keeps_both_times_and_original_intent():
    value = intent()
    original = deepcopy(value)
    result = normalize(value)
    assert result['director_target_duration_ms'] == 4200
    assert result['provider_execution_duration_ms'] == 4000
    assert result['duration_authority'] == value['duration_authority']
    assert value == original


def test_tie_prefers_shorter_legal_candidate():
    assert normalize(target=5000)['provider_execution_duration_ms'] == 4000


def test_dialogue_floor_removes_otherwise_closest_candidate():
    value = intent()
    value['duration_authority']['locked_dialogue_ms'] = 4500
    assert normalize(value, target=4600)['provider_execution_duration_ms'] == 6000


@pytest.mark.parametrize('mode', ['fixed', 'director_selectable'])
def test_no_legal_provider_duration_capability_blocks_without_changing_authority(mode):
    value = intent(mode)
    original = deepcopy(value)
    with pytest.raises(DurationBlock) as blocked:
        normalize(value, target=5000, supported=[8000, 9000])
    assert blocked.value.reason_code == 'capability_block'
    assert value == original
    assert blocked.value.details['requires_user_input'] is False


def test_fixed_exact_supported_duration_is_retained():
    assert normalize(intent('fixed'), target=5000, supported=[4000, 5000, 6000], reason=None)['provider_execution_duration_ms'] == 5000


@pytest.mark.parametrize('target', [2999, 6001, True])
def test_invalid_director_target_is_not_repaired_by_normalization(target):
    with pytest.raises(DurationBlock, match='outside'):
        normalize(target=target)


def test_fixed_target_cannot_be_rewritten():
    with pytest.raises(DurationBlock):
        normalize(intent('fixed'), target=4200, supported=[5000])


def test_legacy_contract_is_never_upgraded():
    value = intent()
    value.pop('director_contract_version')
    with pytest.raises(DurationBlock) as blocked:
        normalize(value)
    assert blocked.value.reason_code == 'duration_contract_mismatch'


@pytest.mark.parametrize('reason', [None, '', ' '])
def test_delegated_duration_requires_reason(reason):
    with pytest.raises(DurationBlock) as blocked:
        normalize(reason=reason)
    assert blocked.value.reason_code == 'duration_reason_required'


def test_provider_values_are_deterministic_and_do_not_escape_authority():
    first = normalize(supported=[8000, 6000, 4000, 4000])
    assert first == normalize(supported=[4000, 6000, 8000])
    value = intent()
    value['duration_authority']['maximum_ms'] = 5000
    with pytest.raises(DurationBlock) as blocked:
        normalize(value, supported=[6000, 8000])
    assert blocked.value.details['authorized_maximum_ms'] == 5000


def test_speech_past_directed_clock_is_rejected():
    value = intent()
    value['duration_authority']['locked_dialogue_ms'] = 0
    value['base_design']['dialogue_timing'] = [{'utterance_id': 'dlg_1', 'start_ms': 0, 'end_ms': 4500}]
    with pytest.raises(DurationBlock) as blocked:
        normalize(value, target=4200)
    assert blocked.value.reason_code == 'duration_authority_conflict'


def test_copied_zero_floor_speech_inside_clock_normalizes():
    value = intent()
    value['duration_authority']['locked_dialogue_ms'] = 0
    value['base_design']['dialogue_timing'] = [{'utterance_id': 'dlg_1', 'start_ms': 0, 'end_ms': 2800}]
    result = normalize(value, target=4200)
    assert result['provider_execution_duration_ms'] == 4000


def test_installed_profile_is_the_duration_source():
    profile = get_video_profile('xai_i2v_480p_native_v2')
    assert profile_durations(profile) == list(range(1000, 15001, 1000))
    with pytest.raises(DurationBlock):
        profile_durations(get_video_profile('xai_edit_inherit_v2'))


@pytest.mark.asyncio
@pytest.mark.skip(reason='Legacy slot-based Video Director runtime is retired; selected-moment coverage is exercised separately.')
async def test_known_incompatibility_stops_real_lane_before_reservation_or_provider_call():
    from tests.test_ms_still_observer_capacity import lane_runtime
    from tests.test_ms_video_media import LIMITS
    value = intent('fixed')
    value['duration_authority'].update(fixed_ms=3500, minimum_ms=3500, maximum_ms=3500)
    value['base_design']['target_duration_ms'] = 3500
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps({
        'TARGET_CLIP': {'intent': value}, 'EXECUTION': {'operation_options': [{
            'enabled': True, 'eligibility': 'eligible', 'request_profile_id': 'xai_i2v_1080p_native_v3'}]}})))
    runtime = lane_runtime(prepared, LIMITS, stage='clips')
    runtime.context['director_contract_version'] = CONTRACT_VERSION
    with pytest.raises(DurationBlock) as blocked:
        await runtime.execute_lane('clips')
    assert blocked.value.reason_code == 'capability_block'
    runtime.directors['clips'].reserve.assert_not_awaited()
    runtime.directors['clips'].execute.assert_not_awaited()
    runtime.renderers['clips'].reserve.assert_not_awaited()
    runtime.renderers['clips'].execute.assert_not_awaited()
    runtime._ensure_observer_affordability.assert_not_awaited()


def test_intersecting_range_with_no_discrete_candidate_blocks():
    value = intent()
    value['duration_authority'].update(minimum_ms=3100, maximum_ms=4900)
    with pytest.raises(DurationBlock) as blocked:
        normalize(value, supported=[2000, 5000, 8000])
    assert blocked.value.reason_code == 'capability_block'


def test_compiled_duration_survives_exact_request_recovery_and_rejects_tampering():
    from tests.test_ms_video_routes import compiled
    from pipeline.directing.video_routes import validate_compiled_video_request
    profile = get_video_profile('xai_i2v_480p_native_v2')
    record = normalize(supported=profile_durations(profile))
    request = compiled(target_duration_ms=4000, duration_execution=record)
    assert request['format'] == 'ms.compiled-video/5.0.0'
    assert request['payload']['duration'] == 4
    assert request['duration_execution']['director_target_duration_ms'] == 4200
    assert validate_compiled_video_request(deepcopy(request)) == request
    corrupted = deepcopy(request)
    corrupted['duration_execution']['provider_execution_duration_ms'] = 5000
    with pytest.raises(DurationBlock):
        validate_compiled_video_request(corrupted)
