import {test} from 'node:test';
import assert from 'node:assert/strict';
import {agentTaskRunner} from '../src/core/agent-task-runner.js';

test('worker claims and commits completed durable task',async()=>{
 const events=[];
 const worker=agentTaskRunner({workerId:'worker-demo1',
   claim:async()=>({id:'one',progress:0}),
   report:async(...a)=>{events.push(a);},
   execute:async(task,{progress})=>{await progress(50,{stage:'graph'});return {output:{level:1,verified:true}};}});
 const result=await worker.poll();
 assert.deepEqual(result,{id:'one',completed:true});
 assert.equal(events[0][2],'running');assert.equal(events[1][2],'completed');
 assert.equal(events[1][4].verified,true);
});
test('worker does not claim a second task during active poll',async()=>{
 let finish,claims=0;
 const worker=agentTaskRunner({workerId:'worker-demo2',
   claim:async()=>{claims++;return {id:'one'};},
   report:async()=>{},
   execute:async()=>new Promise(resolve=>{finish=resolve;})});
 const pending=worker.poll();
 assert.deepEqual(await worker.poll(),{busy:true});
 finish({output:{ok:true}});
 await pending;assert.equal(claims,1);
});
test('worker records failure instead of inventing success',async()=>{
 const entries=[];
 const worker=agentTaskRunner({workerId:'worker-demo3',claim:async()=>({id:'one',progress:0}),
 report:async(...a)=>entries.push(a),execute:async()=>{throw Object.assign(Error('blocked'),{code:'external_tool_blocked'});}});
 assert.equal((await worker.poll()).failed,true);
 assert.equal(entries[0][2],'failed');
 assert.equal(entries[0][5],'external_tool_blocked');
});
