import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from workers import director_result as result


@pytest.mark.asyncio
async def test_parked_stop_worker_never_starts_usage_sdk_scratch_or_render(monkeypatch):
    from workers import supabase_pipeline_worker as worker
    db=SimpleNamespace()
    job={'id':'cleanup','job_key':'production_stop','project_id':'project','owner_user_id':'owner',
        'project_fence_token':'token','project_fence_version':9,'payload':{'ms_director_stop':{
            'format':'ms.director_stop/v1','run_id':'run','original_job_id':'original','original_job_key':'frame_generation',
            'original_usage_job_id':'original-usage'}}}
    cleanup=AsyncMock(return_value={'canceled_attempt_ids':['attempt'],'unresolved_attempts':0})
    reconcile=AsyncMock(return_value={'original-usage'})
    finish=AsyncMock()
    transition=AsyncMock(return_value=True)
    paid=AsyncMock(side_effect=AssertionError('cleanup must not enter generation'))
    monkeypatch.setattr(worker,'get_persistence_client',lambda:db)
    monkeypatch.setattr(worker,'_run_claimed_job_with_usage',paid)
    monkeypatch.setattr(worker,'_transition_claimed_job',transition)
    monkeypatch.setattr(result,'stop_unsubmitted_director',cleanup)
    monkeypatch.setattr(result,'reconcile_director_usage',reconcile)
    monkeypatch.setattr(result,'finish_director_usage',finish)
    await worker.run_claimed_job(job)
    paid.assert_not_awaited()
    assert cleanup.await_args.kwargs['job']['project_fence_version']==9
    assert reconcile.await_args.kwargs['current_usage_id']=='original-usage'
    assert transition.await_args.kwargs['status']=='complete'
    assert transition.await_args.kwargs['payload']['ms_director_terminal_claim']['job_id']=='cleanup'
    assert finish.await_args.kwargs['usage_ids']=={'original-usage'}


@pytest.mark.asyncio
async def test_unverified_recovery_failure_is_fenced_and_durable_before_verifier_rejects(monkeypatch):
    from workers import supabase_pipeline_worker as worker
    durable = {}
    async def heartbeat(**kwargs):
        durable.update(kwargs['payload'])
        assert kwargs['project_fence_token'] == 'token' and kwargs['project_fence_version'] == 7
        return True
    db=SimpleNamespace(update_pipeline_job_if_owned=AsyncMock(side_effect=heartbeat))
    job={'id': 'job', 'project_fence_token': 'token', 'project_fence_version': 7,
         'payload': {'ms_director': {'run_id': 'run-1', 'operation': 'frames'}}}
    raw=terminal(status='needs_input', completed=0,total=0,error_type='HTTPStatusError',
        phase='paid_recovery', message='signed-url-or-secret', arbitrary={'api_key': 'secret'})
    value=result.parse_director_result([json.dumps(raw)],run_id='run-1',operation='frames',exit_code=75)
    await worker._journal_director_result(db,job,project_id='project',job_key='frame_generation',value=value)
    service=SimpleNamespace(get=AsyncMock(return_value={'context': {'prerequisites': []}}),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': {}})))
    monkeypatch.setattr(result,'ProductionRuns',lambda _:service)
    monkeypatch.setattr(result,'durable_progress',AsyncMock(return_value={'done': 0,'expected': 1}))
    with pytest.raises(ValueError,match='diagnostic'):
        await result.verify_director_result(db,project_id='project',user_id='user',
            binding=job['payload']['ms_director'],value=value)
    assert durable['ms_director_result']['error_type']=='HTTPStatusError'
    assert durable['ms_director_result']['phase']=='paid_recovery'
    assert 'message' not in durable['ms_director_result'] and 'arbitrary' not in durable['ms_director_result']
    assert job['payload']==durable  # Supervisor merges this same already-persisted error journal.
    assert 'error_type' not in result.safe_result_journal({**raw,'error_type':'BadError token=secret'})


@pytest.mark.asyncio
async def test_recovered_usage_reconciles_original_ids_and_defers_live_provider_attribution(monkeypatch):
    db = SimpleNamespace(select_rows=AsyncMock(return_value=[{'usage_job_id': 'original'}, {'usage_job_id': 'original'}]),
        rpc=AsyncMock(return_value={'closed': True}))
    settle = AsyncMock(return_value={'charged': True, 'actual_credits': 7,
        'actual_base_cost_usd': 0.42, 'cost_route': {'basis': 'provider_reported'}})
    monkeypatch.setattr('core.economy_settlement.settle_postpaid_usage_job', settle)
    binding={'run_id': 'run'}
    summary = {}
    ids=await result.reconcile_director_usage(db, binding=binding, user_id='user', project_id='project',
        job_key='video_generation', current_usage_id='current', settlement_summary=summary)
    assert ids == {'original', 'current'} and settle.await_count == 2
    event_calls = [call.args[1] for call in db.rpc.await_args_list
        if call.args[0] == 'morpheuswire_append_progressive_run_event']
    assert {row['p_event_id'] for row in event_calls} == {
        'director_cost_reconciled:original', 'director_cost_reconciled:current'}
    assert all(row['p_kind'] == 'director_cost_settled' for row in event_calls)
    assert sum(row['p_metadata']['settlement']['creditFee'] for row in event_calls) == 14
    assert summary['credit_fee'] == 14 and summary['provider_actual_cost_usd'] == pytest.approx(0.84)
    assert {row['usage_job_id'] for row in summary['settlements']} == {'original', 'current'}
    job={'id': 'job', 'project_fence_token': 'token', 'project_fence_version': 7}
    await result.finish_director_usage(db, binding=binding, user_id='user', job=job, usage_ids=ids,
        status='succeeded', keep_usage_id='current')
    assert db.rpc.await_args.args[1]['p_usage_job_id'] == 'original'
    assert db.rpc.await_args.args[1]['p_fence_version'] == 7
    settle.return_value = None
    with pytest.raises(RuntimeError, match='reconciliation'):
        await result.reconcile_director_usage(db, binding=binding, user_id='user', project_id='project',
            job_key='video_generation', current_usage_id='current')


def terminal(**values):
    return {'format': 'ms.director_runtime_result/v1', 'run_id': 'run-1', 'stage': 'frames',
        'status': 'complete', 'completed': 1, 'total': 1, **values}


def test_only_exact_typed_terminal_result_matches_claim():
    value, code = terminal(), 0
    assert result.parse_director_result([json.dumps(value)], run_id='run-1', operation='frames', exit_code=code) == value
    with pytest.raises(ValueError, match='Unknown director terminal state'):
        result.parse_director_result([json.dumps(terminal(status='unknown_state'))],
            run_id='run-1', operation='frames', exit_code=75)


def test_generated_is_nonterminal_progress_and_requires_retry_exit_code():
    value = terminal(status='generated', completed=1, total=4)
    assert result.parse_director_result([json.dumps(value)], run_id='run-1',
        operation='frames', exit_code=75) == value
    with pytest.raises(ValueError, match='exit status contradicts'):
        result.parse_director_result([json.dumps(value)], run_id='run-1',
            operation='frames', exit_code=0)


@pytest.mark.asyncio
async def test_generated_is_verified_against_partial_durable_progress_without_assembly(monkeypatch):
    service = SimpleNamespace(get=AsyncMock(return_value={'context': {'prerequisites': []}}),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': {}})))
    monkeypatch.setattr(result, 'ProductionRuns', lambda _: service)
    monkeypatch.setattr(result, 'durable_progress', AsyncMock(return_value={
        'done': 2, 'expected': 5, 'finished': False}))
    value = terminal(status='generated', completed=2, total=5)
    db = SimpleNamespace(rpc=AsyncMock(return_value={'total': 2, 'accepted': 2}))
    counts = await result.verify_director_result(db, project_id='project', user_id='user',
        binding={'run_id': 'run-1', 'operation': 'frames'}, value=value)
    assert counts['done'] == 2 and counts['expected'] == 5


@pytest.mark.asyncio
async def test_fresh_film_progress_uses_authorized_guidance_when_plan_ceiling_is_absent(monkeypatch):
    """Live 1/2 frame must survive verification after its paid media commit."""
    service = SimpleNamespace(get=AsyncMock(return_value={'context': {
        'plan': {}, 'production_guidance': {'desired_frame_count': 2},
    }}), budget=SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': {}})))
    monkeypatch.setattr(result, 'ProductionRuns', lambda _: service)
    async def rpc(name, _payload):
        if name == 'morpheuswire_observed_generated_progress':
            return {'total': 1, 'accepted': 1}
        return {'moments': [{'generated_media_id': 'media-1',
                             'generated_media': {'id': 'media-1'}}], 'finished': None}
    db = SimpleNamespace(rpc=AsyncMock(side_effect=rpc))
    progress = await result.durable_progress(db, project_id='film', user_id='owner',
        run_id='run', operation='frames')
    assert progress == {'done': 1, 'expected': 2, 'finished': False,
                        'frame_budget': None}
    verified = await result.verify_director_result(db, project_id='film', user_id='owner',
        binding={'run_id': 'run', 'operation': 'frames'},
        value=terminal(status='generated', run_id='run', completed=1, total=2))
    assert verified == progress
    assert db.rpc.await_count == 3


@pytest.mark.parametrize('lines,code', [([], 0), ([json.dumps(terminal()), json.dumps(terminal())], 0),
    ([json.dumps(terminal())], 75), ([json.dumps(terminal(run_id='other'))], 0)])
def test_legacy_success_and_ambiguous_or_mismatched_results_do_not_authorize_completion(lines, code):
    with pytest.raises(ValueError):
        result.parse_director_result(lines, run_id='run-1', operation='frames', exit_code=code)


@pytest.mark.asyncio
async def test_complete_requires_durable_selected_moment_media_and_finished_decision(monkeypatch):
    service = SimpleNamespace(get=AsyncMock(return_value={'context': {'prerequisites': []}}),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': {'board_revision': 'v1'}})))
    monkeypatch.setattr(result, 'ProductionRuns', lambda _: service)
    monkeypatch.setattr(result, 'durable_progress', AsyncMock(return_value={
        'done': 1, 'expected': 2, 'finished': False}))
    with pytest.raises(ValueError, match='finished decision'):
        await result.verify_director_result(None, project_id='project', user_id='user',
            binding={'run_id': 'run-1', 'operation': 'frames'}, value=terminal())


@pytest.mark.asyncio
async def test_input_wait_requires_durable_prerequisite_or_diagnostic(monkeypatch):
    service = SimpleNamespace(get=AsyncMock(return_value={'context': {'prerequisites': []}}),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': {'board_revision': 'v1'}})),
        )
    monkeypatch.setattr(result, 'ProductionRuns', lambda _: service)
    monkeypatch.setattr(result, 'durable_progress', AsyncMock(return_value={'done': 0, 'expected': 2}))
    with pytest.raises(ValueError, match='durable missing prerequisites or a diagnostic'):
        await result.verify_director_result(None, project_id='project', user_id='user',
            binding={'run_id': 'run-1', 'operation': 'frames'},
            value=terminal(status='needs_input', completed=0, total=2))
