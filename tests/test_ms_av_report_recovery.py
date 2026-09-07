"""Recover formatting from the exact paid receipt; no provider invocation."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing.av_profiles import AV
from pipeline.directing.av_report import report_for
from pipeline.production.av_report_recovery import recover


def fixture():
    source = {'artifact_id': 'source', 'sha256': 'a' * 64}
    request = {'request_profile_id': AV, 'request_digest': 'b' * 64, 'source_reference': source,
        'input_reference': {}, 'source_evidence': {'measured_media': {'duration_ms': 3042}}}
    findings = {'source_sha256': source['sha256'], 'automatic_acceptance': False,
        'visual_findings': [{'start_ms': 0, 'end_ms': 3000, 'observation': 'Slight bobbing; intact blue hull.'}],
        'dialogue': [], 'speaker_matches': [], 'uncertainties': ['Bobbing differs from perfect stillness.']}
    response = {'id': 'provider', 'output': ['```json\n', json.dumps(findings), '\n```']}
    return request, response, findings


def test_exact_json_fence_preserves_all_findings_and_uncertainties():
    request, response, findings = fixture()
    result = report_for(request, response, {})
    assert result['contract_warnings'] == []
    assert result['findings'] == findings


@pytest.mark.parametrize('text', ['Prose\n```json\n{}\n```', '```json\n{}\n```\nMore prose',
    '```json\n{}\n```\n```json\n{}\n```', '```json\n{"source_sha256":"wrong"}\n```'])
def test_normalization_never_extracts_or_invents_findings(text):
    request, response, _ = fixture()
    response['output'] = [text]
    assert report_for(request, response, {})['contract_warnings']


@pytest.mark.asyncio
async def test_paid_report_recovery_records_lineage_without_reserving_or_settling():
    request, response, findings = fixture()
    original_ref, response_ref, new_ref = ({'artifact_id': value} for value in ['original', 'response', 'normalized'])
    normal = report_for(request, response, response_ref)
    original = {**normal, 'findings': None, 'contract_warnings': ['Expected JSON']}
    service = SimpleNamespace(cloud=SimpleNamespace(read=AsyncMock(return_value=(
        SimpleNamespace(reference=lambda: response_ref), json.dumps(response).encode()))),
        _put=AsyncMock(return_value=SimpleNamespace(reference=lambda: new_ref)),
        client=SimpleNamespace(rpc=AsyncMock()))
    identity = {'project_id': 'project', 'user_id': 'owner', 'run_id': 'run'}
    fence = {'job_id': 'job', 'fence_token': 'fence', 'fence_version': 1}
    result = await recover(service, identity, fence,
        {'id': 'attempt', 'response_manifest': response_ref}, request, original, original_ref)
    assert result == (new_ref, normal)
    name, payload = service.client.rpc.call_args.args
    assert name == 'morpheuswire_record_av_report_normalization'
    assert payload['p_original_reference'] == original_ref
    assert json.loads(payload['p_report_canonical'])['findings'] == findings
    assert payload['p_fence_token'] == 'fence'
    assert original['findings'] is None
