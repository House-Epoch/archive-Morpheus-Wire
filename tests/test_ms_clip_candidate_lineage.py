from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.clip_candidate_lineage import recover
from pipeline.directing.prompts import DirectorInputError


def fixture():
    old, new = str(uuid4()), str(uuid4())
    candidate = {'target_id': 'clip', 'revision_stamp': {'board': 'one'}, 'artifact_reference': {'artifact_id': 'video'},
        'observation_reference': {'artifact_id': 'observation'}, 'acceptance': {'director_attempt_id': old,
        'direction_reference': {'artifact_id': 'direction'}, 'input_reference': {'artifact_id': 'input'},
        'acceptance_id': str(uuid4())}}
    row = {'id': str(uuid4()), 'candidate_reference': {'artifact_id': 'original'}}
    paid = {'id': new, 'revision_stamp': candidate['revision_stamp'], 'actual_micro_usd': 193880,
        'provider_request_id': 'paid', 'input_manifest': {'artifact_id': 'request'}}
    link = {'predecessor_id': old, 'input_reference': candidate['acceptance']['input_reference']}
    runtime = SimpleNamespace(identity={'run_id': str(uuid4()), 'project_id': 'project', 'user_id': 'owner'},
        fence={'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 1},
        context={'plan': {'contract_repair_call_cap': 2}},
        client=SimpleNamespace(select_rows=AsyncMock(side_effect=[[paid], [link]])),
        read=AsyncMock(return_value={'input_reference': candidate['acceptance']['input_reference']}),
        put=AsyncMock(return_value={'artifact_id': 'recovered'}),runs=SimpleNamespace(publish_review=AsyncMock()))
    return runtime, row, candidate, paid, link


@pytest.mark.asyncio
@pytest.mark.parametrize('current', [False, True])
async def test_recovery_publishes_new_candidate_without_rewriting_paid_media_or_observations(current):
    runtime, row, candidate, paid, _ = fixture()
    if current:
        runtime.context['plan'] = {'format': 'ms.spend_authorization/v1', 'max_attempts': 4}
    before = deepcopy(candidate)
    new_row, new_candidate = await recover(runtime, row, candidate)
    assert candidate == before
    assert new_candidate['artifact_reference'] == candidate['artifact_reference']
    assert new_candidate['observation_reference'] == candidate['observation_reference']
    assert new_candidate['acceptance']['director_attempt_id'] == paid['id']
    assert new_candidate['lineage_recovery']['prior_candidate_reference'] == row['candidate_reference']
    assert new_row['id'] != row['id']
    assert runtime.runs.publish_review.call_args.kwargs['fence_token'] == runtime.fence['fence_token']


@pytest.mark.asyncio
@pytest.mark.parametrize('problem', ['input', 'lineage', 'unsettled', 'revision'])
async def test_recovery_rejects_unbound_paid_direction(problem):
    runtime, row, candidate, paid, link = fixture()
    if problem == 'input': runtime.read.return_value = {'input_reference': {}}
    elif problem == 'lineage': link['predecessor_id'] = str(uuid4()); runtime.client.select_rows.side_effect = [[paid], [link], []]
    elif problem == 'unsettled': paid['actual_micro_usd'] = None
    else: paid['revision_stamp'] = {}
    with pytest.raises(DirectorInputError): await recover(runtime, row, candidate)
    runtime.put.assert_not_awaited(); runtime.runs.publish_review.assert_not_awaited()
