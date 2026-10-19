import test from 'node:test';
import assert from 'node:assert/strict';
import {createMediaFixture} from './samo_media_fixture.js';
import {createMediaStorage} from '../src/samo/media_storage.js';
import {createMediaQueue} from '../src/samo/media_queue.js';
import {createStoryAtomMediaBridge} from '../src/samo/media_bridge.js';

test('flag retries preserve the private flag_id and exact five-field spec payload',{timeout:60000},async()=>{
 const fixture=await createMediaFixture();const storage=createMediaStorage({rpc:fixture.rpc});
 const {scope}=fixture;const calls=[],effects=new Map();let loseReply=true;
 const storyAtom=createStoryAtomMediaBridge({
  verifyProject:async value=>value,workspaceContext:async()=>{throw new Error('Unexpected workspace lookup');},
  deliverMedia:async()=>{throw new Error('Unexpected media delivery');},
  async deliverFlag(envelope){
   calls.push(envelope);effects.set(envelope.flag_id,envelope.payload);
   if(loseReply){loseReply=false;throw Object.assign(new Error('Lost flag receipt'),{status:503});}
   return {delivery_id:envelope.delivery_id,accepted:true};
  }
 });
 const never=async()=>{throw new Error('No paid or storage work is authorized by this test');};
 const queue=createMediaQueue({storage,storyAtom,provider:{request:never,poll:never},objects:{persist:never}});
 try{
  const run=await storage.prepare({...scope,manifest:{estimate:{amount:2,unit:'credits'},items:[{
   item_key:'media_item_0001',node:'character_evan_mercer',slot:'identity',role:'identity',kind:'image',
   time_points:['time_point_0001'],rebase:false,base_versions:[{node:'character_evan_mercer',version:1}],depends_on:[],
   provider_request:{provider:'higgsfield',tool:'text2image',arguments:{prompt:'Fixture source.'},contract_hash:'a'.repeat(64)}
  }]}});
  const failure={...scope,run_id:run.run_id,job_id:run.jobs[0].job_id,kind:'media_failure',node:'character_evan_mercer',
   message:'Provider fixture failure.',failure_key:'provider_fixture_failure'};
  await storage.flag(failure);await storage.flag(failure);
  assert.equal(await fixture.query("select count(*) from public.mw_media_deliveries where kind='raise_flag'"),'1');
  await queue.tick();
  assert.equal(await fixture.query("select count(*) from public.mw_media_deliveries where delivered_at is null"),'1');
  await queue.tick();await queue.tick();
  assert.equal(calls.length,2);assert.equal(effects.size,1);
  assert.equal(calls[0].flag_id,calls[1].flag_id);assert.match(calls[0].flag_id,/^flag_media_failure_job_media_/);
  assert.equal(calls[0].delivery_id,calls[1].delivery_id);
  assert.deepEqual(Object.keys(calls[0].payload).sort(),['project_id','source','kind','node','message'].sort());
  assert.deepEqual(calls[0].payload,calls[1].payload);
  assert.equal(await fixture.query("select count(*) from public.mw_media_deliveries where delivered_at is not null"),'1');
  await assert.rejects(storyAtom.raiseFlag({...calls[0],payload:{...calls[0].payload,id:calls[0].flag_id}}),/INVALID_FLAG_DELIVERY/);
  await assert.rejects(storyAtom.raiseFlag({...calls[0],flag_id:undefined}),/INVALID_CANONICAL_IDENTIFIER/);
 }finally{await queue.stop();await fixture.close();}
});
