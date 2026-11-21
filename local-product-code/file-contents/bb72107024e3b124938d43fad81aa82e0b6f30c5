import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {EventEmitter} from 'node:events';
import {createGraphStream,streamTicket,verifyStreamTicket,graphPatch} from '../../service/sdk/graph-stream.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createCommitStore} from '../../service/sa/store/commit.mjs';
import {createSupabaseStore} from '../../service/sa/store/supabase.mjs';
import {submitJob,currentJob} from '../../service/sa/pass.mjs';
import {timePointId} from '../../service/sa/ids.mjs';
import {projectWithTimePoints} from '../helpers/project.mjs';
import {createFakePostgrest} from '../helpers/fake_postgrest.mjs';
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
test('an expired viewer is renewed, ended and dropped; later ticks never write to the ended response',async()=>{
 const store=createMemoryStore();
 await store.insert('sa_users',{id:'user_owner'});
 await store.insert('sa_projects',{id:'project_a',owner_id:'user_owner',name:'Generic'});
 await store.insert('sa_graph_revisions',{project_id:'project_a',revision:0});
 const graph={project:{id:'project_a',name:'Generic'},nodes:[],timepoints:[],edges:[]};
 let t=1000000;
 const stream=createGraphStream({store,secret,interval:60000,now:()=>t,getGraph:async()=>({_meta:{graph:structuredClone(graph)}})});
 const fake=()=>{const w=[],res=new EventEmitter();Object.assign(res,{w,destroyed:false,writableEnded:false,writableLength:0,
  writeHead(){},flushHeaders(){},write(x){if(res.writableEnded)throw Object.assign(new Error('write after end'),{code:'ERR_STREAM_WRITE_AFTER_END'});w.push(x);return true;},
  end(){res.writableEnded=true;}});return res;};
 const a=fake(),b=fake();
 await stream.handle({headers:{authorization:'Bearer '+streamTicket(secret,'user_owner','project_a',t)}},a);
 t+=20000;
 await stream.handle({headers:{authorization:'Bearer '+streamTicket(secret,'user_owner','project_a',t)}},b);
 t=1000000+300001;const written=a.w.length;
 await stream.tick();
 assert.ok(a.w.slice(written).join('').includes('event: renew'));assert.ok(a.writableEnded);
 const after=a.w.length;t+=11000;
 await stream.tick();
 assert.equal(a.w.length,after,'no write to the ended response');
 assert.ok(b.w.join('').includes('heartbeat'));
 stream.close();
});

test('a reopened stream refreshes the canonical graph before sending its first snapshot', async () => {
 const store = createMemoryStore();
 await store.insert('sa_users', { id: 'user_owner' });
 await store.insert('sa_projects', { id: 'project_a', owner_id: 'user_owner', name: 'Generic' });
 await store.insert('sa_graph_revisions', { project_id: 'project_a', revision: 0 });
 let graph = { project: { id: 'project_a' }, nodes: [{ id: 'character_old' }], timepoints: [], edges: [] };
 const stream = createGraphStream({ store, secret, getGraph: async () => ({ _meta: { graph: structuredClone(graph) } }), interval: 60000 });
 const first = fakeRes();
 await stream.handle(reqFor('user_owner', 'project_a'), first);
 assert.deepEqual(eventsOf(first), ['snapshot']);

 // Simulate an external canonical update before the hub's periodic revision poll.
 graph = { project: { id: 'project_a' }, nodes: [], timepoints: [], edges: [] };
 const reopened = fakeRes();
 await stream.handle(reqFor('user_owner', 'project_a'), reopened);
 assert.deepEqual(eventsOf(reopened), ['snapshot']);
 const data = JSON.parse(reopened.w.join('').match(/data: (.+)/)[1]);
 assert.deepEqual(data.graph.nodes, [], 'reopened viewers receive current canonical rows, not a stale hub snapshot');
 stream.close();
});

const fakeRes=()=>{const w=[],res=new EventEmitter();Object.assign(res,{w,destroyed:false,writableEnded:false,writableLength:0,
 writeHead(){},flushHeaders(){},write(x){w.push(x);return true;},end(){res.writableEnded=true;}});return res;};
const eventsOf=res=>(res.w.join('').match(/^event: (\w+)/gm)||[]).map(s=>s.slice(7));
const patchesOf=res=>res.w.join('').split('\n\n').filter(s=>s.startsWith('event: patch')).map(s=>JSON.parse(s.match(/data: (.+)/)[1]));
const reqFor=(user,project)=>({headers:{authorization:'Bearer '+streamTicket(secret,user,project)}});
// the same reads the graph endpoint makes (every list, no page cap of its own)
const graphOf=store=>async(u,p)=>({_meta:{graph:{project:{id:p},
  timepoints:(await store.list('sa_time_points',{project_id:p},{order:'order.asc'})).map(t=>({id:t.id,index:t.order,label:t.id})),
  nodes:(await store.list('sa_nodes',{project_id:p},{order:'id.asc'})).map(n=>({id:n.id,label:n.name})),
  edges:(await store.list('sa_edges',{project_id:p})).map(e=>({source:e.child_id,target:e.parent_id,kind:'born_from'}))}}});
const settle=async(store,p)=>{for(let i=0;i<500&&store.busy?.(p);i++)await new Promise(r=>setTimeout(r,10));};
test('a graph read returns every row of a 2500-node project, though the server pages at 1000 rows',async()=>{
 const fake=createFakePostgrest();
 const capped=async(url,init)=>{const r=await fake.fetchImpl(url,init);if((init?.method||'GET')!=='GET'||!r.ok)return r;
  return new Response(JSON.stringify((await r.json()).slice(0,1000)),{status:200});};
 const store=createSupabaseStore({url:'https://db.example',key:'sb_secret_test_key',fetchImpl:capped});
 await store.bulkUpsert('sa_nodes',Array.from({length:2500},(_,i)=>({project_id:'project_a',id:'characters_'+String(i).padStart(4,'0'),
  kind:'characters',level:3,name:'Node '+i,description:null,fields:{},time_points:[],confidence:null})));
 const nodes=await store.list('sa_nodes',{project_id:'project_a'},{order:'id.asc'});
 assert.equal(nodes.length,2500);
 assert.equal(new Set(nodes.map(n=>n.id)).size,2500);
 assert.ok(fake.calls.filter(c=>c.method==='GET'&&c.url.pathname.endsWith('/sa_nodes')).length>=3,'the read paged past the first 1000 rows');
});
test('a patch built while a save is in flight is not sent; the patch after it carries the save',async()=>{
 const store=createCommitStore({base:createMemoryStore(),log:()=>{}});
 const {user,project_id}=await projectWithTimePoints(3,store);
 const stream=createGraphStream({store,secret,getGraph:graphOf(store),interval:60000});
 const res=fakeRes();
 await stream.handle(reqFor(user.id,project_id),res);
 assert.deepEqual(eventsOf(res),['snapshot']);
 // a batch save that stops just before its last write (the project update), so it is in flight when the viewer ticks
 const realUpdate=store.update.bind(store);let gated=false,release,reached;
 const gate=new Promise(r=>{release=r;}),atGate=new Promise(r=>{reached=r;});
 store.update=async(table,...rest)=>{if(!gated&&table==='sa_projects'){gated=true;reached();await gate;}return realUpdate(table,...rest);};
 const job=await currentJob(store,project_id);
 const tp=i=>timePointId(i);
 const forms={characters:[1,2,3].map(i=>({name:'Person '+i,appearance:'look '+i,time_points:[tp(i)]})),
   action:[1,2,3].map(i=>({name:'beat '+i,time_points:[tp(i)]}))};
 const save=submitJob(store,{project_id,job:job.job,forms,written_by:'test',all_windows:true});
 await atGate;
 await stream.tick();
 assert.deepEqual(eventsOf(res),['snapshot'],'nothing is sent while the save is in flight');
 release();
 const reply=await save;
 assert.equal(reply.accepted,true);
 await settle(store,project_id);
 await stream.tick();
 const [patch]=patchesOf(res);
 assert.ok(patch,'the settled save is sent');
 assert.equal(patch.nodes.upsert.length,6);
 stream.close();
});
test('a patch carries each new time point together with its nodes and edges',async()=>{
 const store=createCommitStore({base:createMemoryStore(),log:()=>{}});
 const {user,project_id}=await projectWithTimePoints(2,store);
 const stream=createGraphStream({store,secret,getGraph:graphOf(store),interval:60000});
 const res=fakeRes();
 await stream.handle(reqFor(user.id,project_id),res);
 await store.transaction(project_id,async()=>{
  await store.insert('sa_time_points',{project_id,id:timePointId(3),order:3,text:'a new moment',source_span:{}});
  await store.insert('sa_nodes',{project_id,id:'locations_new',kind:'locations',level:3,name:'New Place',description:null,fields:{},time_points:[timePointId(3)],confidence:null});
  await store.insert('sa_nodes',{project_id,id:'characters_new',kind:'characters',level:3,name:'New Person',description:null,fields:{},time_points:[timePointId(3)],confidence:null});
  await store.insert('sa_edges',{project_id,child_id:'characters_new',parent_id:'locations_new',status:'resolved'});
 });
 await stream.tick();
 const [patch]=patchesOf(res);
 assert.deepEqual(patch.timepoints.upsert.map(t=>t.id),[timePointId(3)]);
 assert.deepEqual(patch.nodes.upsert.map(n=>n.id).sort(),['characters_new','locations_new']);
 assert.deepEqual(patch.edges.upsert.map(e=>[e.source,e.target]),[['characters_new','locations_new']]);
 stream.close();
});
