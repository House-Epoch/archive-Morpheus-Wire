import test from 'node:test';
import assert from 'node:assert/strict';
import {submitForm} from '../../service/sa/forms.mjs';
import {answerFlag,openFlags,raiseFlag} from '../../service/sa/flags.mjs';
import {projectWithTimePoints} from '../helpers/project.mjs';

async function fixture({kind='props',name='Test cup',values={}}={}){
  const x=await projectWithTimePoints(4);
  const first=await submitForm(x.store,{project_id:x.project_id,kind,entries:[{name,time_points:['time_point_0001'],...values}]});
  assert.equal(first.rejected.length,0);const id=first.written[0].node;
  const read=()=>x.store.get('sa_nodes',{project_id:x.project_id,id});
  const change=async patch=>submitForm(x.store,{project_id:x.project_id,kind,entries:[{node:id,expected_version:(await read()).version,...patch}]});
  const notices=()=>x.store.list('sa_flags',{project_id:x.project_id,kind:'empty_optional_field'});
  return {...x,kind,id,first,read,change,notices};
}

test('repeated source touches reuse the same open optional notice while preserving successful writes',async()=>{
  const x=await fixture({kind:'locations',name:'Test forest',values:{interior_exterior:'exterior'}});
  for(const time_points of [['time_point_0001','time_point_0002'],['time_point_0001','time_point_0002','time_point_0003']]){
    const out=await x.change({time_points});assert.equal(out.rejected.length,0);assert.equal(out.written.length,1);
    assert.deepEqual(out.flags,x.first.flags);
  }
  assert.equal((await x.notices()).length,1);assert.equal((await x.read()).version,3);
  assert.deepEqual((await x.read()).time_points,['time_point_0001','time_point_0002','time_point_0003']);
});

test('an exact dismissed optional notice does not return on later touches',async()=>{
  const x=await fixture(),notice=(await x.notices())[0];
  const dismissed=await answerFlag(x.store,x.project_id,notice.id,'no');
  for(let n=0;n<2;n++){const out=await x.change({time_points:['time_point_0001','time_point_0002']});assert.deepEqual(out.flags,[]);assert.equal(out.rejected.length,0);}
  assert.deepEqual(await x.notices(),[dismissed]);assert.deepEqual(await openFlags(x.store,x.project_id),[]);
});

test('a changed missing-field set raises a new notice after an earlier set was dismissed',async()=>{
  const x=await fixture(),old=(await x.notices())[0];await answerFlag(x.store,x.project_id,old.id,'no');
  const out=await x.change({appearance:'A plain ceramic cup.'});assert.equal(out.flags.length,1);assert.notEqual(out.flags[0],old.id);
  const notices=await x.notices();assert.equal(notices.length,2);assert.notEqual(notices[1].message,old.message);
  assert.doesNotMatch(notices[1].message,/appearance/);
  assert.deepEqual((await x.change({time_points:['time_point_0001','time_point_0002']})).flags,out.flags);
  assert.equal((await x.notices()).length,2);
});

test('a previously resolved optional condition is raised once when the field becomes empty again',async()=>{
  const x=await fixture({kind:'action',name:'Test movement',values:{confidence:1}}),old=(await x.notices())[0];
  assert.match(old.message,/optional fields left empty: description$/);
  assert.deepEqual((await x.change({description:'The test character crosses the room.'})).flags,[]);
  await answerFlag(x.store,x.project_id,old.id,'yes');
  const out=await x.change({description:null});assert.equal(out.flags.length,1);assert.notEqual(out.flags[0],old.id);
  assert.deepEqual((await x.change({time_points:['time_point_0001','time_point_0002']})).flags,out.flags);
  const notices=await x.notices();assert.equal(notices.length,2);assert.equal(notices[0].status,'resolved');assert.equal(notices[1].status,'open');
});

test('dismissal suppression is exact to project, kind, node and message',async t=>{
  for(const mismatch of ['project','kind','node'])await t.test(mismatch,async()=>{
    const x=await fixture(),notice=(await x.notices())[0];await answerFlag(x.store,x.project_id,notice.id,'yes');
    const other=await projectWithTimePoints(1,x.store);
    const unrelated=await raiseFlag(x.store,{project_id:mismatch==='project'?other.project_id:x.project_id,
      kind:mismatch==='kind'?'other':'empty_optional_field',node:mismatch==='node'?'prop_other_test_cup':x.id,message:notice.message});
    await answerFlag(x.store,unrelated.project_id,unrelated.id,'no');
    const out=await x.change({time_points:['time_point_0001','time_point_0002']});
    assert.equal(out.flags.length,1);assert.notEqual(out.flags[0],notice.id);
    assert.equal((await openFlags(x.store,x.project_id)).filter(f=>f.kind==='empty_optional_field').length,1);
  });
});

test('invalid forms and stale writes both land: text in notes, current version, no rejection flags',async()=>{
  const x=await fixture();await x.change({time_points:['time_point_0001','time_point_0002']});
  for(let n=0;n<2;n++){
    const invalid=await submitForm(x.store,{project_id:x.project_id,kind:x.kind,entries:[{node:x.id,expected_version:undefined,unknown_field:'invalid'}]});
    assert.deepEqual(invalid.rejected,[]);assert.deepEqual(invalid.written[0].notes_added,['unknown_field: invalid']);
    const conflict=await submitForm(x.store,{project_id:x.project_id,kind:x.kind,entries:[{node:x.id,expected_version:1,appearance:'A valid value against a stale version.'}]});
    assert.deepEqual(conflict.rejected,[]);assert.ok(conflict.written[0].rebased);
  }
  const flags=await openFlags(x.store,x.project_id);
  assert.equal(flags.filter(f=>f.kind==='invalid_form').length,0);assert.equal(flags.filter(f=>f.kind==='write_conflict').length,0);
  const read=await x.read();assert.equal(read.version,6);assert.equal(read.fields.notes,'unknown_field: invalid');
  assert.equal(read.fields.appearance,'A valid value against a stale version.');
});

test('existing duplicate flag history is preserved and another touch adds no further duplicate',async()=>{
  const x=await fixture(),notice=(await x.notices())[0];
  await raiseFlag(x.store,{project_id:x.project_id,kind:notice.kind,node:notice.node,message:notice.message});
  const before=await x.notices();assert.equal(before.length,2);
  const out=await x.change({time_points:['time_point_0001','time_point_0002']});
  assert.deepEqual(await x.notices(),before);assert.equal(out.flags.length,1);assert.ok(before.some(f=>f.id===out.flags[0]));
});
