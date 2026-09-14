"""Settled clip-owner contract failures remint under a live Story Atom prompt."""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing import intent_authoring as owner
from pipeline.directing.intent_authoring import (
    PreparedStoryOwner,
    restore_story_owner,
    _settled_clip_owner_contract_failure,
)
from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.prompts import AssembledDirector


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _limits():
    return DirectorMediaLimits(
        max_images=5, max_image_bytes=1_000_000, max_total_bytes=4_000_000, max_pixels=1_000_000)


def _owner_record(*, instruction: str, runtime_phase: str = 'clip_performance'):
    owner_request = {
        'format': 'storyatom.clip_authoring/v1',
        'phase': runtime_phase,
        'request_id': 'owner_1',
        'owner': 'video_performance_agent',
        'instruction': instruction,
        'response_schema': {'type': 'object'},
        'request_sha256': _sha(instruction),
        'task': {
            'runtime_context': {
                'project_id': 'p',
                'phase': runtime_phase,
                'source_reference': {'artifact_id': 'src'},
                'graph_reference': {'artifact_id': 'graph'},
            },
            'context_manifest': {'loaded_ids': ['chr_1']},
        },
    }
    task = {
        'CALL': {
            'agent_role': 'story_owner',
            'prompt_release': 'storyatom.production_authoring/v1',
            'context_manifest': owner_request['task']['context_manifest'],
            'execution_mode': 'production',
        },
        'PROJECT': {'project_id': 'p'},
        'OWNER_REQUEST': owner_request,
        'MEDIA': {'artifacts': []},
    }
    task_json = json.dumps(task, sort_keys=True, separators=(',', ':'))
    assembled_instruction = instruction + '\n\n' + json.dumps({'type': 'object'}, separators=(',', ':'))
    return {
        'format': 'morpheus.owner_input/v1',
        'input_digest': 'digest-' + _sha(assembled_instruction)[:8],
        'prompt_release': 'storyatom.production_authoring/v1',
        'instruction': assembled_instruction,
        'task_json': task_json,
        'instruction_sha256': _sha(assembled_instruction),
        'task_sha256': _sha(task_json),
        'required_visual_artifact_ids': [],
        'attachments': [],
    }


def _prepared(record: dict) -> PreparedStoryOwner:
    assembled = AssembledDirector(
        instruction=record['instruction'], task_json=record['task_json'],
        prompt_release=record['prompt_release'], instruction_sha256=record['instruction_sha256'],
        task_sha256=record['task_sha256'])
    return PreparedStoryOwner(assembled, tuple(), record['input_digest'], tuple())


@pytest.mark.parametrize('paid,expected', [
    ({'status': 'needs_input', 'reason': 'storyatom_unknown_source_id',
      'repair_classification': 'contract_repair',
      'upstream_code': 'UNKNOWN_SOURCE_ID',
      'runtime_classification': {'class': 'contract_validation', 'code': 'storyatom_unknown_source_id',
                                 'repairability': 'contract_repair_required'},
      'attempt': {'status': 'complete', 'id': 'a'}}, True),
    ({'status': 'needs_input', 'reason': 'storyatom_unknown_source_id',
      'attempt': {'status': 'reserved', 'id': 'a'}}, False),
    ({'status': 'authoring_ready', 'attempt': {'status': 'complete', 'id': 'a'}}, False),
    ({'status': 'needs_input', 'reason': 'awaiting_provider',
      'attempt': {'status': 'complete', 'id': 'a'}}, False),
])
def test_settled_clip_owner_contract_failure_gate(paid, expected):
    assert _settled_clip_owner_contract_failure(paid) is expected


@pytest.mark.asyncio
async def test_finish_owner_remints_settled_unknown_source_when_prompt_drifts(monkeypatch):
    recorded = _owner_record(instruction='RECORDED CLIP AUTHORING PROMPT')
    live = _owner_record(instruction='LIVE CLIP AUTHORING PROMPT AFTER SA PIN')
    attempt = {
        'id': str(uuid4()), 'status': 'complete', 'outcome': 'delivered',
        'input_manifest': {'artifact_id': 'paid-input'},
        'response_manifest': {'artifact_id': 'resp'},
        'artifact_id': 'out',
    }
    paid = {
        'status': 'needs_input',
        'reason': 'storyatom_unknown_source_id',
        'repair_classification': 'contract_repair',
        'upstream_code': 'UNKNOWN_SOURCE_ID',
        'source_error': {'system': 'story_atom', 'code': 'UNKNOWN_SOURCE_ID', 'pointer': '/locks'},
        'runtime_classification': {
            'class': 'contract_validation', 'code': 'storyatom_unknown_source_id',
            'repairability': 'contract_repair_required', 'requires_user_input': False,
        },
        'attempt': attempt,
        'output_reference': {'artifact_id': 'out'},
    }
    original = deepcopy(paid)
    runtime = SimpleNamespace(
        context={'refs': {'clip_plan': {'artifact_id': 'plan'}}, 'plan': {}},
        identity={'project_id': 'project', 'user_id': 'owner'},
        cloud=object(),
        limits=SimpleNamespace(images=_limits()),
        _pending=AsyncMock(return_value={'status': 'needs_input'}),
    )
    paid_owner = SimpleNamespace(_restore=AsyncMock(return_value=(_prepared(recorded), None)))

    async def fake_prepare(**kwargs):
        return _prepared(live)

    next_step = AsyncMock(return_value={'status': 'complete', 'reminted': True})
    monkeypatch.setattr(owner, 'prepare_story_owner', fake_prepare)
    monkeypatch.setattr(owner, 'prepare_claimed_production', next_step)

    result = await owner._finish_owner(
        runtime, paid_owner, paid, 'clip_performance', 'authoring_clip_performance_output_v1')
    assert result == {'status': 'complete', 'reminted': True}
    assert paid == original
    remint = next_step.await_args.kwargs['owner_prompt_remint']
    assert remint['original_attempt_id'] == attempt['id']
    assert remint['live_instruction_sha256'] == live['instruction_sha256']
    runtime._pending.assert_not_awaited()


@pytest.mark.asyncio
async def test_finish_owner_does_not_remint_when_live_prompt_matches(monkeypatch):
    same = _owner_record(instruction='SAME PROMPT')
    attempt = {'id': str(uuid4()), 'status': 'complete', 'outcome': 'delivered'}
    paid = {
        'status': 'needs_input',
        'reason': 'storyatom_unknown_source_id',
        'repair_classification': 'contract_repair',
        'upstream_code': 'UNKNOWN_SOURCE_ID',
        'runtime_classification': {'class': 'contract_validation'},
        'attempt': attempt,
    }
    runtime = SimpleNamespace(
        context={'refs': {}, 'plan': {}},
        identity={'project_id': 'project', 'user_id': 'owner'},
        cloud=object(),
        limits=SimpleNamespace(images=_limits()),
        _pending=AsyncMock(return_value={'status': 'needs_input'}),
    )
    paid_owner = SimpleNamespace(_restore=AsyncMock(return_value=(_prepared(same), None)))
    monkeypatch.setattr(owner, 'prepare_story_owner', AsyncMock(return_value=_prepared(same)))
    next_step = AsyncMock()
    monkeypatch.setattr(owner, 'prepare_claimed_production', next_step)

    assert await owner._finish_owner(
        runtime, paid_owner, paid, 'clip_performance', 'authoring_clip_performance') == {'status': 'needs_input'}
    next_step.assert_not_awaited()
    runtime._pending.assert_awaited_once()


@pytest.mark.asyncio
async def test_finish_owner_does_not_remint_in_flight_attempt(monkeypatch):
    """In-flight restores must keep #822 keep-recorded — remint is settled-only."""
    paid = {
        'status': 'needs_input',
        'reason': 'storyatom_unknown_source_id',
        'repair_classification': 'contract_repair',
        'attempt': {'id': str(uuid4()), 'status': 'reserved'},
    }
    runtime = SimpleNamespace(
        context={'refs': {}, 'plan': {}},
        identity={'project_id': 'project', 'user_id': 'owner'},
        _pending=AsyncMock(return_value={'status': 'needs_input'}),
    )
    next_step = AsyncMock()
    monkeypatch.setattr(owner, 'prepare_claimed_production', next_step)
    assert await owner._finish_owner(
        runtime, SimpleNamespace(), paid, 'clip_performance', 'authoring_clip_performance') == {
        'status': 'needs_input'}
    next_step.assert_not_awaited()


@pytest.mark.asyncio
async def test_finish_owner_does_not_remint_when_clip_lane_attached(monkeypatch):
    paid = {
        'status': 'needs_input',
        'reason': 'storyatom_unknown_source_id',
        'repair_classification': 'contract_repair',
        'attempt': {'id': str(uuid4()), 'status': 'complete'},
    }
    runtime = SimpleNamespace(
        context={'refs': {'clip_lane': {'artifact_id': 'lane'}}, 'plan': {}},
        identity={'project_id': 'project', 'user_id': 'owner'},
        _pending=AsyncMock(return_value={'status': 'needs_input'}),
    )
    next_step = AsyncMock()
    monkeypatch.setattr(owner, 'prepare_claimed_production', next_step)
    assert await owner._finish_owner(
        runtime, SimpleNamespace(), paid, 'clip_performance', 'authoring_clip_performance') == {
        'status': 'needs_input'}
    next_step.assert_not_awaited()


@pytest.mark.asyncio
async def test_prepare_prompt_remint_uses_distinct_target_and_contract_repair(monkeypatch):
    """owner_prompt_remint appends a live-digest target and reserves as contract_repair."""
    live_sha = 'b' * 64
    attempt_targets = []

    async def fake_bootstrap(runtime):
        return None

    class FakePaid:
        def __init__(self, *args, **kwargs):
            self.reserve = AsyncMock()
            self.execute = AsyncMock(return_value={'status': 'awaiting_same_response'})

    paid_holder = {}

    def paid_factory(*args, **kwargs):
        paid_holder['owner'] = FakePaid()
        return paid_holder['owner']

    async def fake_attempt_id(target, purpose, revision):
        attempt_targets.append(target)
        return 'remint-attempt'

    runtime = SimpleNamespace(
        context={
            'refs': {
                'source': {'artifact_id': 'src'}, 'graph': {'artifact_id': 'graph'},
                'catalog': {'artifact_id': 'catalog'}, 'looks': {'s': {'artifact_id': 'look'}},
                'coverage': {'artifact_id': 'coverage'}, 'visual_bible': {'artifact_id': 'bible'},
                'clip_plan': {'artifact_id': 'plan'},
                'authoring_authorization': {'artifact_id': 'auth'},
                'executor_config': {'artifact_id': 'exec'},
            },
            'revision_stamp': {'board_revision': 'b1', 'coverage_revision': 'c1',
                               'capability_revision': 'cap', 'budget_revision': 'bud',
                               'tariff_revision': 'tar'},
            'authorized_revision_stamp': {'board_revision': 'b1', 'coverage_revision': 'c1',
                                          'capability_revision': 'cap', 'budget_revision': 'bud',
                                          'tariff_revision': 'tar'},
            'plan': {'format': 'ms.spend_authorization/v1'},
            'run_id': 'run', 'usage_job_id': 'usage-job',
        },
        identity={'project_id': 'test-project', 'user_id': 'user', 'run_id': 'run'},
        fence={'job_id': 'job'},
        client=object(),
        directors={'frames': SimpleNamespace(transport=object())},
        limits=SimpleNamespace(images=_limits()),
        _attempt_exists=AsyncMock(return_value=False),
        id=lambda *args: 'assigned',
        attempt_id=fake_attempt_id,
        read=AsyncMock(side_effect=[
            {'nodes': [{'scope': 'full-feature'}]},  # graph
            {'format': 'catalog'},  # catalog
            {'format': 'look'},  # look
            {  # authoring authorization
                'format': 'ms.authoring_authorization/v1', 'project_id': 'test-project',
                'owner_user_id': 'user',
                'revision_stamp': {'board_revision': 'b1', 'coverage_revision': 'c1',
                                   'capability_revision': 'cap', 'budget_revision': 'bud',
                                   'tariff_revision': 'tar'},
                'approval': 'approved', 'scope': 'full-feature',
                'frame_policy': deepcopy(owner.FRAME_POLICY),
                'clip_policy': deepcopy(owner.CLIP_POLICY),
                'approved_omission_chr_ids': [], 'permitted_treatments_by_chr': {},
                'reason': 'Authorized production.',
            },
            {'frame_intents': [{'frame_id': 'f1'}]},  # coverage
            {'format': 'morpheus.clip_plan/v1'},  # clip_plan
        ]),
        put=AsyncMock(return_value={'artifact_id': 'owner-input'}),
        board=SimpleNamespace(snapshot=AsyncMock(return_value={
            'revision_stamp': {'board_revision': 'b1', 'coverage_revision': 'c1',
                               'capability_revision': 'cap', 'budget_revision': 'bud',
                               'tariff_revision': 'tar'},
            'slots': [{'frame_id': 'f1', 'accepted_take_id': 'take_1',
                       'acceptance': {'record': {'artifact': {'artifact_id': 'accepted_frame'}}}}],
        })),
        cloud=object(),
        config={'videos': [], 'capability_revision': 'cap', 'tariff_revision': 'tar',
                'models': {}, 'images': []},
        reasoning_reservation_options=lambda *args, **kwargs: {},
    )

    monkeypatch.setattr(owner, '_bootstrap_source', fake_bootstrap)
    monkeypatch.setattr(owner, 'PaidStoryOwner', paid_factory)
    monkeypatch.setattr(owner, 'prepare_story_owner', AsyncMock(return_value=SimpleNamespace(
        record=lambda: {'format': 'test-owner-input', 'instruction': 'LIVE'})))
    monkeypatch.setattr(owner, '_finish_owner', AsyncMock(return_value={'status': 'awaiting_provider'}))
    monkeypatch.setattr('pipeline.directing.authoring_authorization.validate_authoring_authorization',
                        AsyncMock())
    monkeypatch.setattr('pipeline.storyatom.budget_plan_adapter.story_atom_budget_plan',
                        lambda plan: {'scene_allocations': []})
    monkeypatch.setattr('pipeline.directing.renderer_projection.clip_authoring_constraints',
                        lambda *a, **k: {})
    monkeypatch.setattr('pipeline.directing.video_routes.video_operation_options',
                        lambda **k: {})
    monkeypatch.setattr('pipeline.directing.executor_config.director_route',
                        lambda config: SimpleNamespace(max_output_tokens=8192))
    monkeypatch.setattr('pipeline.production.coverage_output.owner_output_route',
                        lambda route: SimpleNamespace(max_output_tokens=32768))
    monkeypatch.setattr('pipeline.directing.contract_version.version_fields', lambda ctx: {})
    monkeypatch.setattr('pipeline.directing.contract_version.version', lambda ctx: False)

    result = await owner.prepare_claimed_production(runtime, owner_prompt_remint={
        'original_attempt_id': str(uuid4()),
        'live_instruction_sha256': live_sha,
        'reason': 'test remint',
    })
    assert result == {'status': 'awaiting_provider'}
    assert attempt_targets == ['authoring_clip_performance_prompt_' + live_sha[:16]]
    reserved = paid_holder['owner'].reserve.await_args.kwargs
    assert reserved['repair'] is True
    assert reserved['purpose'] == 'contract_repair'


@pytest.mark.asyncio
async def test_in_flight_owner_restore_still_keeps_recorded_instruction(monkeypatch):
    """#822 keep-recorded must survive for prompt-only drift on restore."""
    recorded = _owner_record(instruction='RECORDED CLIP AUTHORING PROMPT')
    live_instruction = 'LIVE CLIP AUTHORING PROMPT AFTER SA PIN'
    input_reference = {
        'artifact_id': 'in1', 'sha256': 's', 'media_type': 'application/json', 'durable_uri': 'supabase://x',
    }

    async def fake_prepare(**kwargs):
        return _prepared(_owner_record(instruction=live_instruction))

    monkeypatch.setattr('pipeline.directing.intent_authoring.prepare_story_owner', fake_prepare)
    cloud = SimpleNamespace(read=AsyncMock(return_value=(
        SimpleNamespace(reference=lambda: input_reference, role='manifest', media_type='application/json'),
        json.dumps(recorded).encode(),
    )))
    restored = await restore_story_owner(
        cloud=cloud, project_id='p', user_id='u', input_reference=input_reference, limits=_limits())
    assert restored.assembled.instruction == recorded['instruction']
    assert restored.assembled.task_json == recorded['task_json']
    assert restored.input_digest == recorded['input_digest']
