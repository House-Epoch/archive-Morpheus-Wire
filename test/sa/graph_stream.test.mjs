import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {createGraphStream,streamTicket,verifyStreamTicket,graphPatch} from '../../service/sdk/graph-stream.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
const secret='test-stream-secret-only';
test('view tickets are scoped, tamper evident and short lived',()=>{
 const token=streamTicket(secret,'user_a','project_a',1000);
 assert.equal(verifyStreamTicket(secret,token,1001).project,'project_a');
 assert.equal(verifyStreamTicket(secret,token,301000),null);
 assert.equal(verifyStreamTicket(secret,token+'x',1001),null);
 assert.equal(verifyStreamTicket('wrong',token,1001),null);
});
test('a changed node sends a small patch, including removals',()=>{
 const before={project:{id:'project_a'},nodes:Array.from({length:1000},(_,i)=>({id:'node_'+i,label:'Existing '+i})),timepoints:Array.from({length:835},(_,i)=>({id:'tp_'+i,index:i,label:'Moment '+i})),edges:[]};
 const after=structuredClone(before);after.nodes[3].label='Updated';after.nodes.pop();
 const patch=graphPatch(before,after);
 assert.deepEqual(patch.nodes.upsert,[after.nodes[3]]);assert.deepEqual(patch.nodes.remove,['node_999']);
 assert.equal(patch.timepoints.upsert.length,0);
 assert.ok(JSON.stringify(patch).length<JSON.stringify(after).length/100);
});
test('SSE rejects unauthorized viewers, streams revisions shared across replicas, and resnapshots after reconnect',async()=>{
 const store=createMemoryStore();
 await store.insert('sa_users',{id:'user_owner'});
 await store.insert('sa_projects',{id:'project_a',owner_id:'user_owner',name:'Generic'});
 await store.insert('sa_graph_revisions',{project_id:'project_a',revision:0});
 let graph={project:{id:'project_a',name:'Generic'},nodes:[],timepoints:[],edges:[]};
 let reads=0;
 const stream=createGraphStream({store,secret,interval:60000,getGraph:async()=>{reads++;return {_meta:{graph:structuredClone(graph)}};}});
 const server=createServer((req,res)=>stream.handle(req,res));
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const url='http://127.0.0.1:'+server.address().port;
 const controllers=[];
 const open=async(token)=>{
  const c=new AbortController();controllers.push(c);
  const res=await fetch(url,{headers:{Authorization:'Bearer '+token},signal:c.signal});
  return res;
 };
 try{
  assert.equal((await open('invalid')).status,401);
  const denied=await open(streamTicket(secret,'user_other','project_a'));assert.equal(denied.status,403);
  const token=streamTicket(secret,'user_owner','project_a');
  const response=await open(token);
  assert.match(response.headers.get('content-type'),/text\/event-stream/);
  const reader=response.body.getReader();let buffer='';
  const event=async()=>{
   const timeout=setTimeout(()=>controllers.at(-1).abort(),3000);
   try{
    while(!buffer.includes('\n\n')){const {value,done}=await reader.read();assert.equal(done,false);buffer+=new TextDecoder().decode(value);}
    const i=buffer.indexOf('\n\n'),s=buffer.slice(0,i);buffer=buffer.slice(i+2);
    return {kind:s.match(/event: (.+)/)?.[1],data:JSON.parse(s.match(/data: (.+)/)[1])};
   }finally{clearTimeout(timeout);}
  };
  assert.equal((await event()).kind,'snapshot');
  await stream.tick();const before=reads;
  await stream.tick();assert.equal(reads,before,'no snapshot reload for unchanged revisions');
  graph.nodes.push({id:'character_generic',type:'L4.CAST',label:'Generic'});
  await store.update('sa_graph_revisions',{project_id:'project_a'},{revision:1});
  await stream.tick();
  const patch=await event();assert.equal(patch.kind,'patch');assert.equal(patch.data.nodes.upsert[0].id,'character_generic');
  controllers.at(-1).abort();await reader.cancel().catch(()=>{});
  const reopened=await open(token),r=reopened.body.getReader(),first=new TextDecoder().decode((await r.read()).value);
  assert.match(first,/event: snapshot/);assert.match(first,/character_generic/);
  await r.cancel();
 }finally{for(const c of controllers)c.abort();stream.close();server.closeAllConnections();await new Promise(r=>server.close(r));}
});
