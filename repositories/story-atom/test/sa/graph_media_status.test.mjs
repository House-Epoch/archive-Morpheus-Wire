// The graph's pictures on first open: a slow media read still lands inside the budget, a read with previews still being made
// says 'partial' and the live view reads again until they are in, and a failed read says 'unavailable' and is logged.
import test from 'node:test';
import assert from 'node:assert/strict';
import {EventEmitter} from 'node:events';
import {createSdkBridge,GRAPH_MEDIA_BUDGET_MS} from '../../service/sdk/bridge.mjs';
import {createGraphStream,streamTicket,MEDIA_RETRY_MS} from '../../service/sdk/graph-stream.mjs';
import {decorateGraphMedia,decorateCastIdentities,plainLabel} from '../../service/sdk/graph-media.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createUser,createProject} from '../../service/sa/projects.mjs';
import {issueToken} from '../../service/sa/auth.mjs';

const PNG={status:'ready',mime_type:'image/png',width:512,height:512};
async function fixture(fetchImpl){
  const store=createMemoryStore(),u=await createUser(store,{name:'Owner'});
  const p=await createProject(store,{owner_id:u.id,name:'Her Gravity'});
  await store.insert('sa_nodes',{project_id:p.id,id:'character_dre',name:'Dre',kind:'characters',level:4,fields:{},time_points:[]});
  const token=(await issueToken(store,{user_id:u.id})).access_token;
  const env={SERVICE_TOKEN:'service_secret_1234567890',SDK_RESOURCE:'https://sdk.example/mcp',MW_INTERNAL_URL:'http://media.internal'};
  const logs=[];
  const bridge=createSdkBridge({store,env,morpheus:{},log:rec=>logs.push(rec),deps:{widgetHtml:'<html/>',fetchImpl}});
  const headers={authorization:'Bearer '+env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token};
  const open=async()=>(await bridge(headers,{id:1,method:'tools/call',params:{name:'open_workspace',arguments:{project_id:p.id}}})).body.result;
  return {p,open,logs};
}
const answer=(extra={})=>({media:[{media_id:'media_icon',...PNG}],links:[{node:'character_dre',media_id:'media_icon',role:'icon'}],
  previews:{media_icon:'https://storage.example/icon.webp'},...extra});

test('a media read slower than the old 2 s budget still puts the pictures on the first graph',async()=>{
  assert.ok(GRAPH_MEDIA_BUDGET_MS>=8000);
  const {open}=await fixture((url,init)=>new Promise((resolve,reject)=>{
    const t=setTimeout(()=>resolve(Response.json(answer())),2500);
    init.signal.addEventListener('abort',()=>{clearTimeout(t);reject(init.signal.reason);});
  }));
  const r=await open();
  assert.equal(r._meta.graph.nodes[0].thumbnail_url,'https://storage.example/icon.webp');
  assert.deepEqual(r._meta.graph.project.media,{status:'ready',pending:0});
});

test('previews still being made: the graph says partial with a count, and no id reaches the person',async()=>{
  const {open}=await fixture(async()=>Response.json(answer({previews_pending:['media_sheet','media_crop']})));
  const r=await open();
  assert.deepEqual(r._meta.graph.project.media,{status:'partial',pending:2});
  assert.equal(r._meta.graph.nodes[0].thumbnail_url,'https://storage.example/icon.webp','the pictures that are ready still show');
  const text=JSON.stringify([r.content,r.structuredContent]);
  assert.ok(!text.includes('media_sheet')&&!text.includes('media_crop'));
});

test('a failed media read is logged with a stable event and the graph says unavailable instead of nothing',async()=>{
  const {open,logs}=await fixture(async()=>{throw new Error('media down');});
  const r=await open();
  assert.deepEqual(r._meta.graph.project.media,{status:'unavailable',pending:0});
  assert.equal(r._meta.graph.nodes[0].thumbnail_url,undefined);
  assert.deepEqual(logs.map(l=>[l.event,l.code]),[['graph_media_unavailable','MORPHEUS_UNAVAILABLE']]);
});

test('the live view reads a graph with pictures pending every few seconds until they are in, then every 30 s',async()=>{
  const store=createMemoryStore();
  await store.insert('sa_users',{id:'user_owner'});
  await store.insert('sa_projects',{id:'project_a',owner_id:'user_owner',name:'Her Gravity'});
  await store.insert('sa_graph_revisions',{project_id:'project_a',revision:0});
  let t=1000000,reads=0,status='partial';
  const graphNow=()=>({project:{id:'project_a',name:'Her Gravity',media:{status,pending:status==='ready'?0:3}},
    nodes:[{id:'character_dre',type:'L4.CAST',label:'Dre',...(status==='ready'?{thumbnail_url:'https://storage.example/icon.webp'}:{})}],timepoints:[],edges:[]});
  const stream=createGraphStream({store,secret:'test-stream-secret-only',interval:60000,now:()=>t,getGraph:async()=>{reads++;return {_meta:{graph:graphNow()}};}});
  const res=new EventEmitter(),w=[];
  Object.assign(res,{destroyed:false,writableEnded:false,writableLength:0,writeHead(){},flushHeaders(){},write(x){w.push(x);return true;},end(){res.writableEnded=true;}});
  await stream.handle({headers:{authorization:'Bearer '+streamTicket('test-stream-secret-only','user_owner','project_a',t)}},res);
  assert.ok(w[0].includes('"status":"partial"'));
  const first=reads;
  t+=MEDIA_RETRY_MS;await stream.tick();
  assert.equal(reads,first+1,'pending pictures are read again after '+MEDIA_RETRY_MS+' ms');
  status='ready';t+=MEDIA_RETRY_MS;await stream.tick();
  const patch=w.at(-1);
  assert.match(patch,/^event: patch/);
  assert.ok(patch.includes('icon.webp')&&patch.includes('"status":"ready"'),'the patch carries the pictures and the ready state');
  const settled=reads;
  t+=MEDIA_RETRY_MS;await stream.tick();
  assert.equal(reads,settled,'once ready, no fast re-read');
  t+=30000;await stream.tick();
  assert.equal(reads,settled+1);
  stream.close();
});

test('an outfit opens on its own picture in the details panel; its frame stays plain; the wearer keeps its base icon',()=>{
  const rows=[
    {id:'character_dre',kind:'characters',name:'Dre',fields:{},time_points:[]},
    {id:'wardrobe_dre_flight_suit',kind:'wardrobe',name:'Flight suit',fields:{worn_by:'character_dre'},time_points:[]},
  ];
  const graph={project:{id:'project_a'},timepoints:[],edges:[],nodes:[
    {id:'character_dre',type:'L4.CAST',label:'Dre'},{id:'wardrobe_dre_flight_suit',type:'L4.WARDROBE',label:'Flight suit'}]};
  const ids=['dre_icon','dre_sheet','suit_sheet','suit_torso','suit_icon'];
  const media=ids.map(id=>({media_id:'media_'+id,...PNG}));
  const links=[
    {node:'character_dre',media_id:'media_dre_sheet',role:'sheet',slot:'cast_turnaround'},
    {node:'character_dre',media_id:'media_dre_icon',role:'icon',slot:'base_icon'},
    {node:'wardrobe_dre_flight_suit',media_id:'media_suit_sheet',role:'state',slot:'wardrobe'},
    {node:'wardrobe_dre_flight_suit',media_id:'media_suit_torso',role:'state',slot:'cast_state_torso'},
    {node:'wardrobe_dre_flight_suit',media_id:'media_suit_icon',role:'state',slot:'state_icon'},
  ];
  const previews=Object.fromEntries(ids.map(id=>['media_'+id,'https://storage.example/'+id+'.webp']));
  decorateGraphMedia(graph,{media,links,previews},[],rows,[]);
  decorateCastIdentities(graph,rows);
  const [dre,suit]=graph.nodes;
  assert.equal(suit.thumbnail_url,undefined,'a wardrobe frame shows no picture');
  assert.deepEqual(suit.media.map(m=>m.media_id),['media_suit_icon','media_suit_sheet','media_suit_torso'],'panel: icon crop, then sheet, then crops');
  assert.equal(suit.media[0].section,'profile');
  assert.deepEqual(suit.media.map(m=>m.label),['Outfit','Outfit sheet','Torso'],'captions in plain words, never slot names');
  assert.equal(dre.thumbnail_url,'https://storage.example/dre_icon.webp','the wearer frame is its base icon, never an outfit');
  const appearance=dre.media.filter(m=>m.section==='appearance');
  assert.deepEqual(appearance.map(m=>m.media_id),['media_suit_icon','media_suit_sheet','media_suit_torso']);
  assert.ok(appearance.every(m=>m.label==='Flight suit'),'the wearer panel labels each outfit picture with the outfit name');
});

test('captions are plain words, never slot names',()=>{
  const cases=[[{role:'icon',slot:'base_icon'},'Icon'],[{role:'sheet',slot:'cast_turnaround'},'Turnaround'],[{role:'reference',slot:'cast_face'},'Face'],
    [{role:'reference',slot:'cast_full'},'Full body'],[{role:'state',slot:'state_icon'},'Outfit'],[{role:'state',slot:'wardrobe'},'Outfit sheet'],
    [{role:'state',slot:'cast_state_torso'},'Torso'],[{role:'icon',slot:'location_icon'},'Icon'],[{role:'reference',slot:'location_topdown'},'Top-down view'],
    [{role:'frame',slot:'storyboard_frame'},'Frame'],[{role:'style_ref',slot:'style_reference'},'Style reference'],[{role:'reference',slot:'prop_grid_cell'},'Reference'],[{},'Picture']];
  for(const [link,want] of cases)assert.equal(plainLabel(link),want,JSON.stringify(link));
});
