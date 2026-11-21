import test from 'node:test';
import assert from 'node:assert/strict';
import {submitForm} from '../../service/sa/forms.mjs';
import {answerFlag,noticeCounts,openFlags,raiseFlag} from '../../service/sa/flags.mjs';
import {projectWithTimePoints} from '../helpers/project.mjs';

// WP4: an empty optional field is a counted notice (noticeCounts), never a stored flag row.
async function fixture({kind='props',name='Test cup',values={}}={}){
  const x=await projectWithTimePoints(4);
  const first=await submitForm(x.store,{project_id:x.project_id,kind,entries:[{name,time_points:['time_point_0001'],...values}]});
  assert.equal(first.rejected.length,0);const id=first.written[0].node;
  const read=()=>x.store.get('sa_nodes',{project_id:x.project_id,id});
  const change=async patch=>submitForm(x.store,{project_id:x.project_id,kind,entries:[{node:id,expected_version:(await read()).version,...patch}]});
  const notices=()=>x.store.list('sa_flags',{project_id:x.project_id,kind:'empty_optional_field'});
  const counts=()=>noticeCounts(x.store,x.project_id);
  return {...x,kind,id,first,read,change,notices,counts};
}

test('repeated source touches store no notice flag, keep every successful write, and count one node with empty fields',async()=>{
  const x=await fixture({kind:'locations',name:'Test forest',values:{interior_exterior:'exterior'}});
  for(const time_points of [['time_point_0001','time_point_0002'],['time_point_0001','time_point_0002','time_point_0003']]){
    const out=await x.change({time_points});assert.equal(out.rejected.length,0);assert.equal(out.written.length,1);
    assert.deepEqual(out.flags,x.first.flags);
  }
  assert.deepEqual(await x.notices(),[]);assert.equal((await x.counts()).empty_optional_field.nodes,1);assert.equal((await x.read()).version,3);
  assert.deepEqual((await x.read()).time_points,['time_point_0001','time_point_0002','time_point_0003']);
});

test('an empty optional notice is counted, never stored, so it has nothing to dismiss and no later touch adds a flag',async()=>{
  const x=await fixture(),before=(await x.counts()).empty_optional_field;
  assert.equal(before.nodes,1);assert.ok(before.fields>0);
  assert.deepEqual(await x.notices(),[]);
  for(let n=0;n<2;n++){const out=await x.change({time_points:['time_point_0001','time_point_0002']});assert.deepEqual(out.flags,[]);assert.equal(out.rejected.length,0);}
  assert.deepEqual(await x.notices(),[]);assert.deepEqual(await openFlags(x.store,x.project_id),[]);
  assert.deepEqual((await x.counts()).empty_optional_field,before);
});

test('a changed missing-field set changes the counted fields and stores no flag',async()=>{
  const x=await fixture(),before=(await x.counts()).empty_optional_field.fields;
  const out=await x.change({appearance:'A plain ceramic cup.'});assert.deepEqual(out.flags,[]);
  assert.equal((await x.counts()).empty_optional_field.fields,before-1);
  assert.deepEqual(await x.notices(),[]);
  assert.deepEqual((await x.change({time_points:['time_point_0001','time_point_0002']})).flags,[]);
  assert.equal((await x.counts()).empty_optional_field.fields,before-1);
  assert.deepEqual(await x.notices(),[]);
});

test('a filled optional field leaves the count; emptying it again counts it again, still with no stored flag',async()=>{
  const x=await fixture({kind:'action',name:'Test movement',values:{confidence:1}});
  assert.deepEqual(await x.notices(),[]);
  assert.deepEqual((await x.counts()).empty_optional_field,{nodes:1,fields:1});
  assert.deepEqual((await x.change({description:'The test character crosses the room.'})).flags,[]);
  assert.deepEqual((await x.counts()).empty_optional_field,{nodes:0,fields:0});
  const out=await x.change({description:null});assert.deepEqual(out.flags,[]);
  assert.deepEqual((await x.counts()).empty_optional_field,{nodes:1,fields:1});
  assert.deepEqual(await x.notices(),[]);
});

test('a stored flag never hides or revives a counted notice, whatever its project, kind or node',async t=>{
  for(const mismatch of ['project','kind','node'])await t.test(mismatch,async()=>{
    const x=await fixture(),before=(await x.counts()).empty_optional_field;
    const other=await projectWithTimePoints(1,x.store);
    const unrelated=await raiseFlag(x.store,{project_id:mismatch==='project'?other.project_id:x.project_id,
      kind:mismatch==='kind'?'other':'review_finding',node:mismatch==='node'?'prop_other_test_cup':x.id,message:'Check the cup.'});
    await answerFlag(x.store,unrelated.project_id,unrelated.id,'no');
    const out=await x.change({time_points:['time_point_0001','time_point_0002']});
    assert.deepEqual(out.flags,[]);
    assert.deepEqual((await x.counts()).empty_optional_field,before);
    assert.deepEqual(await x.notices(),[]);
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
  const x=await fixture();
  const a=await raiseFlag(x.store,{project_id:x.project_id,kind:'review_finding',node:x.id,message:'Check the cup.'});
  const b=await raiseFlag(x.store,{project_id:x.project_id,kind:'review_finding',node:x.id,message:'Check the cup.'});
  const before=await openFlags(x.store,x.project_id);assert.deepEqual(before.map(f=>f.id),[a.id,b.id]);
  const out=await x.change({time_points:['time_point_0001','time_point_0002']});
  assert.deepEqual(await openFlags(x.store,x.project_id),before);assert.deepEqual(out.flags,[]);
});
