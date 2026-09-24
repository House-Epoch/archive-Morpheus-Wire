from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from pipeline.directing.executor_config import DIRECTOR_MODEL, ENV, agent_route, director_route, server_config, validate_config
from pipeline.directing.image_compile import MODEL, PROFILE_ID, SCHEMA_SHA256
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_routes import video_operation_options
from pipeline.production.board import digest


def config_fixture():
    # Fictional test prices. This never installs a server record or calls a provider.
    def price(provider, model, operation, meters):
        return {'revision': 'test-prices', 'provider': provider, 'model': model, 'operation': operation,
            'recorded_at': '2020-01-01T00:00:00Z', 'meters': [{'name': name, 'micro_usd_per_unit': 1,
            'units_per_price': 1} for name in meters], 'fees_and_taxes_included': True}
    proof = {'account_access': True, 'capability_verified': True, 'transport_canary_passed': True}
    return {'format': 'ms.executor_config/v1', 'revision': 'test-executor', 'capability_revision': 'test-capability',
        'tariff_revision': 'test-prices', 'recorded_at': '2020-01-01T00:00:00Z', 'expires_at': '2099-01-01T00:00:00Z',
        'director': {**proof, 'model': 'grok-4.6', 'context_window_tokens': 500_000, 'max_output_tokens': 8192,
            'tariff': price('xai', 'grok-4.6', 'responses', ['input_tokens', 'output_tokens'])},
        'image': {**proof, 'request_profile_id': PROFILE_ID, 'schema_sha256': SCHEMA_SHA256,
            'tariff': price('replicate', MODEL, 'image', ['output_images'])},
        'videos': [{**proof, 'request_profile_id': 'xai_i2v_480p_native_v2',
            'tariff': price('xai', 'grok-imagine-video-1.5', 'image_to_video', ['generated_ms', 'input_images'])}],
        'limits': {'images': {'max_images': 32, 'max_image_bytes': 20_000_000, 'max_total_bytes': 100_000_000,
            'max_pixels': 40_000_000}, 'max_video_bytes': 100_000_000, 'max_duration_ms': 60_000,
            'max_samples': 16, 'decoder_timeout_seconds': 45},
        'evidence_references': [{'artifact_id': 'test-evidence'}]}


def test_new_agent_calls_use_grok_4_7_without_rewriting_the_stored_config():
    value = config_fixture()
    assert validate_config(value)['director']['model'] == 'grok-4.6'
    stored = director_route(value)
    live = agent_route(value)
    assert stored.model == 'grok-4.6'
    assert stored.reasoning_effort is None
    assert live.model == DIRECTOR_MODEL == 'grok-4.7'
    assert live.reasoning_effort == 'medium'
    assert live.tariff.model == 'grok-4.7'
    assert [(meter.name, meter.micro_usd_per_unit) for meter in live.tariff.meters] == [
        (meter.name, meter.micro_usd_per_unit) for meter in stored.tariff.meters]
    assert value['director']['model'] == 'grok-4.6'


def test_executor_rejects_missing_proof_expired_evidence_and_unimplemented_profile():
    value = config_fixture()
    assert validate_config(value) == value
    changed = deepcopy(value)
    changed['image']['transport_canary_passed'] = False
    with pytest.raises(DirectorInputError, match='Unverified provider'):
        validate_config(changed)
    changed = deepcopy(value)
    changed['expires_at'] = '2021-01-01T00:00:00Z'
    with pytest.raises(DirectorInputError, match='expired'):
        validate_config(changed)
    changed = deepcopy(value)
    changed['videos'][0]['request_profile_id'] = 'uninstalled-provider'
    with pytest.raises(DirectorInputError, match='uninstalled-provider.*profile_not_installed'):
        validate_config(changed)


def test_seedance_executor_expires_when_installed_schema_hash_changes():
    value = config_fixture()
    row = value['videos'][0]
    row['request_profile_id'] = 'seedance_i2v_adaptive_480p_v3'
    row['tariff'].update(provider='replicate', model='bytedance/seedance-2.5')
    with pytest.raises(DirectorInputError, match='seedance_i2v_adaptive_480p_v3.*provider_schema_revision_unverified'):
        validate_config(value)
    option = next(item for item in video_operation_options() if item['request_profile_id'] == row['request_profile_id'])
    row['schema_sha256'] = option['evidence']['official_schema_sha256']
    assert validate_config(value) == value
    row['schema_sha256'] = '0' * 64
    with pytest.raises(DirectorInputError, match='seedance_i2v_adaptive_480p_v3.*provider_schema_revision_unverified'):
        validate_config(value)


def test_image_executor_requires_current_exact_schema_evidence():
    value = config_fixture()
    value['image'].pop('schema_sha256')
    with pytest.raises(DirectorInputError, match='Image executor schema'):
        validate_config(value)
    value['image']['schema_sha256'] = '0' * 64
    with pytest.raises(DirectorInputError, match='Image executor schema'):
        validate_config(value)


@pytest.mark.asyncio
async def test_executor_requires_exact_active_supabase_record_not_browser_flags(monkeypatch):
    value = config_fixture()
    client = type('Client', (), {'select_rows': AsyncMock(return_value=[{'config': value, 'sha256': digest(value)}])})()
    monkeypatch.delenv(ENV, raising=False)
    assert await server_config(client) is None
    client.select_rows.assert_not_awaited()
    monkeypatch.setenv(ENV, value['revision'])
    assert await server_config(client) == value
    assert client.select_rows.await_args.kwargs['filters']['active'] == 'eq.true'
    client.select_rows.return_value = [{'config': value, 'sha256': '0' * 64}]
    with pytest.raises(DirectorInputError, match='stored configuration'):
        await server_config(client)


def test_executor_rejects_uninstalled_higher_resolution_adapters():
    value = config_fixture()
    proof = value['videos'][0]
    value['videos'] = [
        {**proof, 'request_profile_id': 'xai_i2v_480p_native_v2',
         'tariff': proof['tariff']},
        {**proof, 'request_profile_id': 'xai_i2v_1080p_native_v3',
         'tariff': {**proof['tariff'], 'operation': 'image_to_video'}},
        {**proof, 'request_profile_id': 'xai_r2v_480p_native_v2',
         'tariff': {**proof['tariff'], 'operation': 'reference_to_video'}},
        {**proof, 'request_profile_id': 'xai_r2v_720p_native_v3',
         'tariff': {**proof['tariff'], 'operation': 'reference_to_video'}},
    ]
    with pytest.raises(DirectorInputError, match='xai_i2v_1080p_native_v3.*profile_not_installed'):
        validate_config(value)
    value['videos'] = [row for row in value['videos']
        if row['request_profile_id'] in {'xai_i2v_480p_native_v2', 'xai_r2v_480p_native_v2'}]
    assert validate_config(value) == value
    evidence = {row['request_profile_id']: {
        'account_access': True, 'budget_authorized': True, 'transport_canary_passed': True,
        'capability_revision': value['capability_revision'], 'tariff_revision': value['tariff_revision']}
        for row in value['videos']}
    enabled = [o['request_profile_id'] for o in video_operation_options(evidence=evidence) if o['enabled']]
    assert enabled == ['xai_i2v_480p_native_v2', 'xai_r2v_480p_native_v2']
