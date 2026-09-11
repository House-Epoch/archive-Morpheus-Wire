from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from web.frame_context_recovery import saved_frame_context

@pytest.mark.asyncio
@pytest.mark.parametrize('fault',[None,'unknown_source','look_wrong_pointer','paid_frame','closed_budget','stale'])
async def test_frame_context_recovery_is_bound_to_saved_look_and_no_purchase(fault):
    stamp={'coverage_revision':'coverage','look_revision':'look'}
    refs={key:{'artifact_id':key} for key in ('coverage','graph')}; refs['looks']={'scene':{'artifact_id':'look'}}
    run={'run_id':'run','status':'ready','context':{'revision_stamp':stamp,'refs':refs}}
    detail={'format':'ms.director_runtime_diagnostic/v1','run_id':'run','stage':'frames',
        'error_type':'HandoffContractError','message':'UNKNOWN_SOURCE_ID at /locks','revision_stamp':stamp,
        'failure_details':{'call_sites':[{'function':'_prepare_target','path':'pipeline/directing/runtime.py'}]}}
    locks=[{'source_id':'snapshot','pointer':'/look_snapshot_id'},{'source_id':'chr_1','pointer':'/base_shot/action'}]
    if fault=='unknown_source': locks[-1]['source_id']='chr_absent'
    if fault=='look_wrong_pointer': locks[0]['pointer']='/base_shot/action'
    if fault=='stale': detail['revision_stamp']={'coverage_revision':'old'}
    attempts=[{'category':'image','target_id':'frame'}] if fault=='paid_frame' else [{'category':'agent','target_id':'planning:owner'}]
    runs=SimpleNamespace(client=SimpleNamespace(select_rows=AsyncMock(return_value=attempts)),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={'state':'closed' if fault=='closed_budget' else 'authorized','revision_stamp':stamp})),
        _json=AsyncMock(side_effect=[{'coverage_revision':'coverage','frame_intents':[{'scene_id':'scene','look_snapshot_id':'snapshot','locks':locks}]},
            {'nodes':[{'cid':'chr_1'}]}, {'snapshot_id':'snapshot','look_revision':'look'}]))
    result=await saved_frame_context(runs,project_id='project',user_id='owner',run=run,
        job={'job_key':'frame_generation','status':'error'},result={'run_id':'run','stage':'frames'},detail=detail)
    assert (result is None)==(fault is not None)
    if result: assert result['resolution']=={'action':'resume_verified_frame_context','stage':'frames'}
