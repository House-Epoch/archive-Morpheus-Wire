// Directive 13d: no mechanical check on semantic output. Empty optional fields are written as given and never flagged;
// structural rejections (invalid form, stale version) still raise their own flags.
import test from 'node:test';
import assert from 'node:assert/strict';
import {submitForm} from '../../service/sa/forms.mjs';
import {openFlags} from '../../service/sa/flags.mjs';
import {projectWithTimePoints} from '../helpers/project.mjs';

async function fixture({kind='props',name='Test cup',values={}}={}){
  const x=await projectWithTimePoints(4);
  const first=await submitForm(x.store,{project_id:x.project_id,kind,entries:[{name,time_points:['time_point_0001'],...values}]});
  assert.equal(first.rejected.length,0);const id=first.written[0].node;
  const read=()=>x.store.get('sa_nodes',{project_id:x.project_id,id});
  const change=async patch=>submitForm(x.store,{project_id:x.project_id,kind,entries:[{node:id,expected_version:(await read()).version,...patch}]});
  return {...x,kind,id,first,read,change};
}

test('empty optional fields are written as given and raise no flag on create or update',async()=>{
  const x=await fixture({kind:'locations',name:'Test forest',values:{interior_exterior:'exterior'}});
  assert.deepEqual(x.first.flags,[]);
  for(const time_points of [['time_point_0001','time_point_0002'],['time_point_0001','time_point_0002','time_point_0003']]){
    const out=await x.change({time_points});assert.equal(out.rejected.length,0);assert.equal(out.written.length,1);assert.deepEqual(out.flags,[]);
  }
  assert.equal((await x.read()).version,3);
  assert.deepEqual(await openFlags(x.store,x.project_id),[]);
});

test('invalid forms and stale writes remain separate rejection flags for every failed attempt',async()=>{
  const x=await fixture();await x.change({time_points:['time_point_0001','time_point_0002']});
  for(let n=0;n<2;n++){
    const invalid=await submitForm(x.store,{project_id:x.project_id,kind:x.kind,entries:[{node:x.id,expected_version:2,unknown_field:'invalid'}]});
    assert.equal(invalid.rejected[0].problems[0].kind,'invalid_form');
    const conflict=await submitForm(x.store,{project_id:x.project_id,kind:x.kind,entries:[{node:x.id,expected_version:1,appearance:'A valid value against a stale version.'}]});
    assert.equal(conflict.rejected[0].problems[0].kind,'write_conflict');
  }
  const flags=await openFlags(x.store,x.project_id);
  assert.equal(flags.filter(f=>f.kind==='invalid_form').length,2);assert.equal(flags.filter(f=>f.kind==='write_conflict').length,2);
  assert.equal((await x.read()).version,2);
});
