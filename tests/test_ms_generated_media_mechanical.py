"""Mechanical safeguards retained after acceptance/observer retirement."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.runtime import DirectorRuntime, reservation_rule, settled_frame_director_contract_failure
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.autonomous_output import AssemblyIncomplete, EXPORT_KINDS
from pipeline.production.media_contract import MediaContractError, _diagnostic
from pipeline.production.visual_board import build_visual_board


def _delivered_contract_failure(**overrides):
    value = {
        'status': 'needs_input',
        'repair_classification': 'contract_repair',
        'attempt': {'status': 'complete', 'outcome': 'delivered'},
    }
    value.update(overrides)
    return value


@pytest.mark.parametrize(('value', 'expected'), [
    (_delivered_contract_failure(), True),
    (_delivered_contract_failure(repair_classification='provider_execution_repair'), False),
    (_delivered_contract_failure(status='direction_ready'), False),
    (_delivered_contract_failure(attempt={'status': 'reserved', 'outcome': 'delivered'}), False),
])
def test_contract_repair_only_supersedes_a_settled_delivered_reply(value, expected):
    assert settled_frame_director_contract_failure(value) is expected


def test_reservation_rule_preserves_money_safety_codes():
    assert reservation_rule(RuntimeError('production_target_attempt_limit')) == 'production_target_attempt_limit'
    assert reservation_rule(RuntimeError('production_spending_limit')) == 'production_spending_limit'
    assert reservation_rule(RuntimeError('unrelated')) is None


def _prepared_instruction(sha: str):
    return SimpleNamespace(assembled=SimpleNamespace(instruction_sha256=sha),
                           record=lambda: {'instruction_sha256': sha})


@pytest.mark.asyncio
async def test_contract_repair_remint_uses_one_deterministic_attempt(monkeypatch):
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.identity = {'project_id': 'project', 'user_id': str(uuid4()), 'run_id': str(uuid4())}
    runtime.context = {**runtime.identity, 'usage_job_id': str(uuid4())}
    runtime.fence = {'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 1}
    runtime.config = {'director': {'model': 'grok-4.7'}}
    runtime.repair = None
    live = _prepared_instruction('b' * 64)
    runtime._prepare_target = AsyncMock(return_value=live)
    runtime.attempt_id = AsyncMock(return_value='remint-attempt')
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime.put = AsyncMock(return_value={'artifact_id': 'live-input'})
    director = SimpleNamespace(
        reserve=AsyncMock(),
        execute=AsyncMock(return_value={'status': 'direction_ready', 'attempt': {'id': 'remint-attempt'}}),
    )
    runtime.directors = {'frames': director}
    route = SimpleNamespace(tariff=SimpleNamespace(maximum_charge=lambda _quantities: 1),
                            maximum_quantities=lambda: {})
    monkeypatch.setattr('pipeline.directing.runtime.director_route', lambda _config: route)
    paid = _delivered_contract_failure(attempt={'id': str(uuid4()), 'status': 'complete', 'outcome': 'delivered'})

    result = await runtime._frame_prompt_remint(
        paid, restored=_prepared_instruction('a' * 64), target='frame-1', revision={'board_revision': 'b'},
        intent={'frame_id': 'frame-1'}, state={'slots': []}, index=0,
    )

    assert result['attempt_id'] == 'remint-attempt'
    runtime.attempt_id.assert_awaited_once_with('frame-1_prompt_' + 'b' * 16, 'director', {'board_revision': 'b'})
    assert director.reserve.await_args.kwargs['repair'] is True
    assert director.reserve.await_args.kwargs['purpose'] == 'contract_repair'


@pytest.mark.asyncio
async def test_clip_recovery_replays_bound_successor_before_any_new_remint():
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    predecessor, successor = str(uuid4()), str(uuid4())
    runtime.identity = {'project_id': 'project', 'user_id': str(uuid4()), 'run_id': str(uuid4())}
    runtime.fence = {'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 1}
    runtime.client = SimpleNamespace(select_rows=AsyncMock(return_value=[{
        'predecessor_id': predecessor, 'attempt_id': successor,
        'input_reference': {'artifact_id': 'saved-input'}}]))
    runtime._attempt_exists = AsyncMock(return_value=True)
    runtime._stored_request = AsyncMock(return_value={'input_reference': {'artifact_id': 'saved-input'}})
    runtime._prepare_target = AsyncMock(side_effect=AssertionError('new prompt cannot skip saved repair'))
    prepared = _prepared_instruction('b' * 64)
    director = SimpleNamespace(restore_input=AsyncMock(return_value=prepared),
        execute=AsyncMock(return_value={'status': 'direction_ready', 'attempt': {'id': successor}}),
        reserve=AsyncMock())
    runtime.directors = {'clips': director}
    paid = _delivered_contract_failure(attempt={'id': predecessor,
        'status': 'complete', 'outcome': 'delivered'})
    result = await runtime._frame_prompt_remint(paid, restored=_prepared_instruction('a' * 64),
        target='clip_one', revision={'board_revision': 'board-1'}, intent={'clip_id': 'clip_one'},
        state={'slots': []}, index=0, stage='clips')
    assert result['attempt_id'] == successor
    assert result['input_ref'] == {'artifact_id': 'saved-input'}
    director.execute.assert_awaited_once_with(**runtime.identity, **runtime.fence,
        attempt_id=successor)
    director.reserve.assert_not_awaited()


def test_partial_assembly_report_is_durable_and_resumable():
    failure = AssemblyIncomplete(
        'clip export failed', kind='clips', completed_kinds=['images', 'storyboard'],
        completed=12, total=12,
    )
    assert failure.report() == {
        'completed': 12, 'total': 12, 'reason': 'assembly_export_failed',
        'reason_code': 'assembly_export_failed', 'requires_user_input': False,
        'assembly': {
            'failing_kind': 'clips',
            'completed_kinds': ['images', 'storyboard'],
            'remaining_kinds': ['clips', 'film'],
            'resumable': True,
        },
    }
    assert EXPORT_KINDS == ('images', 'storyboard', 'clips', 'film')


@pytest.mark.asyncio
async def test_media_contract_diagnostic_binds_exact_request_and_output():
    reference = {'artifact_id': str(uuid4()), 'sha256': 'a' * 64,
                 'media_type': 'application/json', 'durable_uri': 'supabase://diagnostic'}
    output = {'artifact_id': 'generated-clip', 'sha256': 'b' * 64,
              'media_type': 'video/mp4', 'durable_uri': 'supabase://clip'}
    artifact = SimpleNamespace(reference=lambda: reference, role='observation', media_type='application/json')

    class Cloud:
        async def read(self, **_kwargs):
            import json
            return artifact, json.dumps({
                'format': 'ms.media_contract_diagnostic/v1',
                'request_digest': 'c' * 64,
                'output_reference': output,
                'contract_warnings': [],
            }).encode()

    value = await _diagnostic(Cloud(), project_id='project', user_id='owner',
                              reference=reference, request_digest='c' * 64,
                              output_reference=output)
    assert value['output_reference'] == output
    with pytest.raises(MediaContractError):
        await _diagnostic(Cloud(), project_id='project', user_id='owner',
                          reference=reference, request_digest='d' * 64,
                          output_reference=output)


@pytest.mark.asyncio
async def test_generated_visual_board_enforces_derived_pixel_bound_before_cloud_reads():
    board = SimpleNamespace(limits=SimpleNamespace(max_pixels=100))
    with pytest.raises(DirectorInputError, match='pixel bound'):
        await build_visual_board(
            board=board, project_id='project', user_id=str(uuid4()), run_id=str(uuid4()),
            expected_revision={}, frame_ids=['frame-1', 'frame-2'], catalog_reference={},
            purpose='analysis', columns=2, cell_width=64, cell_height=64,
        )


@pytest.mark.asyncio
async def test_generated_visual_board_rejects_duplicate_frame_ids_before_cloud_reads():
    board = SimpleNamespace(limits=SimpleNamespace(max_pixels=1_000_000))
    with pytest.raises(DirectorInputError, match='unique generated frame IDs'):
        await build_visual_board(
            board=board, project_id='project', user_id=str(uuid4()), run_id=str(uuid4()),
            expected_revision={}, frame_ids=['frame-1', 'frame-1'], catalog_reference={},
            purpose='analysis',
        )
