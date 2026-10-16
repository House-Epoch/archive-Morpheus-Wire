import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fixture,gateway,createPayload} from './helpers.js';

// v0.6 Story Atom storage through the SQL gateway (docs/contracts/).
let n=0;const key=p=>(p||'k')+'-'+String(++n).padStart(6,'0');
const write=(db,pr,nodes,extra={})=>gateway(db,'story_write',{project_id:pr.id,idempotency_key:key('write'),nodes,...extra});
const node=async(db,pr,cid,scope)=>gateway(db,'story_get',{project_id:pr.id,cid,...(scope===undefined?{}:{scope})});
const edges=async(db,pr)=>(await gateway(db,'query_graph',{project_id:pr.id,kind:'edges',limit:100})).edges.map(e=>e.data.from_cid+' -'+e.data.type+'-> '+e.data.to_cid+(e.derived?' *':'')).sort();
async function asset(db,pr,name,mime='image/png'){
 const a=await gateway(db,'reserve_media_upload',{project_id:pr.id,filename:name,mime_type:mime,size:10,idempotency_key:key('reserve')});
 await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2)",[a.object_path,JSON.stringify({size:10,mimetype:mime})]);
 await gateway(db,'finalize_media_upload',{project_id:pr.id,asset_id:a.asset_id,idempotency_key:key('final')});
 return a.asset_id;
}
const link=(db,pr,p)=>gateway(db,'node_link',{project_id:pr.id,idempotency_key:key('link'),...p});
// Completes a stage at its current version unless a version is given.
const complete=async(db,pr,stage,version,extra={})=>{
 if(version===undefined)version=(await gateway(db,'project_state',{project_id:pr.id})).stage.stages.find(x=>x.id===stage).version;
 return gateway(db,'stage_complete',{project_id:pr.id,idempotency_key:key('stage'),stage,expected_stage_version:version,approved_by_user:true,...extra});
};
const statuses=env=>Object.fromEntries(env.stages.map(s=>[s.id,s.status]));

test('scoped identity, immutable type, expected_version, locks and history',async()=>{
 const db=await fixture();try{
 const pr=await gateway(db,'create_project',createPayload());
 const first=await write(db,pr,[{cid:'cast_ren',type:'cast',fields:{name:'Ren'}},{cid:'scene_0001',type:'scene',fields:{title:'Feature opening'}},
  {cid:'scene_0001',scope:'comic',type:'scene',fields:{title:'Comic opening'}}]);
 // film projects branch wave-4 nodes into feature-length; the comic twin is its own node.
 assert.deepEqual(first.nodes.map(x=>[x.cid,x.scope,x.version,x.created]),[['cast_ren',null,1,true],['scene_0001','feature-length',1,true],['scene_0001','comic',1,true]]);
 await assert.rejects(write(db,pr,[{cid:'chr_0001',scope:'comic',type:'chr'}]),/invalid_scope/);
 await assert.rejects(write(db,pr,[{cid:'cast_ren',type:'loc'}]),/TYPE_IMMUTABLE/);
 await assert.rejects(write(db,pr,[{cid:'cast_new'}]),/node_type_required/);
 // Revision rejection.
 assert.equal((await write(db,pr,[{cid:'cast_ren',expected_version:1,fields:{age:30}}])).nodes[0].version,2);
 await assert.rejects(write(db,pr,[{cid:'cast_ren',expected_version:1,fields:{age:31}}]),/REVISION_CONFLICT/);
 await assert.rejects(write(db,pr,[{cid:'cast_ren',type:'cast',expected_version:0}]),/REVISION_CONFLICT/);
 await assert.rejects(write(db,pr,[{cid:'cast_ghost',type:'cast',expected_version:3}]),/NODE_NOT_FOUND/);
 await assert.rejects(gateway(db,'story_write',{project_id:pr.id,idempotency_key:key(),nodes:[{cid:'cast_ghost',fields:{a:1}}],require_existing:true}),/NODE_NOT_FOUND/);
 // A write that changes nothing keeps the version.
 const same=await write(db,pr,[{cid:'cast_ren',fields:{age:30}}]);
 assert.deepEqual([same.nodes[0].version,same.nodes[0].changed],[2,false]);
 // Locks need the person's approval to add, and to override.
 await assert.rejects(write(db,pr,[{cid:'cast_ren',lock:['name']}]),/APPROVAL_REQUIRED/);
 await write(db,pr,[{cid:'cast_ren',lock:['name']}],{approved_by_user:true});
 await assert.rejects(write(db,pr,[{cid:'cast_ren',fields:{name:'Wren'}}]),/FIELD_LOCKED/);
 await assert.rejects(write(db,pr,[{cid:'cast_ren',fields:{name:'Wren'}}],{override_locks:true}),/FIELD_LOCKED/);
 assert.equal((await write(db,pr,[{cid:'cast_ren',fields:{name:'Wren',age:null}}],{override_locks:true,approved_by_user:true})).nodes[0].version,4);
 const ren=await node(db,pr,'cast_ren');
 assert.deepEqual([ren.title,ren.fields,ren.locked,ren.versions],['Wren',{name:'Wren'},['name'],4]);
 assert.equal((await gateway(db,'story_get',{project_id:pr.id,cid:'cast_ren',version:1})).fields.name,'Ren');
 await assert.rejects(db.query('delete from public.mwcp_story_node_versions'),/immutable_history/);
 // Reads: a missing scope is ambiguous for twins; a medium falls back to the shared node.
 await assert.rejects(node(db,pr,'scene_0001'),/AMBIGUOUS_SCOPE/);
 assert.equal((await node(db,pr,'scene_0001','film')).fields.title,'Feature opening');
 assert.equal((await node(db,pr,'cast_ren','trailer')).scope,null);
 // A batch is atomic: one conflict rolls everything back.
 await assert.rejects(write(db,pr,[{cid:'thm_hope',type:'thm'},{cid:'cast_ren',expected_version:1}]),/REVISION_CONFLICT/);
 await assert.rejects(node(db,pr,'thm_hope'),/NODE_NOT_FOUND/);
 // The graph document is regenerated from the tables, scope and versions included.
 const doc=JSON.parse((await gateway(db,'read_graph',{project_id:pr.id,limit:64})).content);
 assert.deepEqual(doc.nodes.map(x=>[x.cid,x.scope??null,x.version]),[['cast_ren',null,4],['scene_0001','feature-length',1],['scene_0001','comic',1]]);
 }finally{await db.close();}
});

test('derived edges (participants, lanes, dialogue speakers, owners) and staleness verdicts',async()=>{
 const db=await fixture();try{
 const pr=await gateway(db,'create_project',createPayload());
 await write(db,pr,[
  {cid:'cast_ren',type:'cast',fields:{name:'Ren'}},{cid:'loc_market',type:'loc',fields:{name:'Market'}},{cid:'lane_1',type:'lane'},
  {cid:'chr_0001',type:'chr',fields:{participants:['cast_ren','loc_market'],lane:'lane_1',dialogue:['dlg_0001'],line:'Ren arrives'}},
  {cid:'dlg_0001',type:'dlg',fields:{speaker:'cast_ren',chr_id:'chr_0001',text:'Hello'}},
  {cid:'scene_0001',type:'scene',fields:{events:['chr_0001']}},{cid:'age_ren_young',type:'age',fields:{cast_id:'cast_ren'}},
  {cid:'chr_0002',type:'chr',fields:{participants:['cast_late']}}]);
 assert.deepEqual(await edges(db,pr),['age_ren_young -belongs_to-> cast_ren *','cast_ren -participates_in-> chr_0001 *','chr_0001 -belongs_to-> lane_1 *',
  'chr_0001 -delivers-> dlg_0001 *','dlg_0001 -belongs_to-> chr_0001 *','dlg_0001 -spoken_by-> cast_ren *','loc_market -participates_in-> chr_0001 *','scene_0001 -cites-> chr_0001 *']);
 // A field naming a node that does not exist yet derives its edge once that node is written.
 await write(db,pr,[{cid:'cast_late',type:'cast'}]);
 assert.ok((await edges(db,pr)).includes('cast_late -participates_in-> chr_0002 *'));
 // Changing the moment: what cites it is stale, what belongs to it possibly wrong, its participants untouched.
 await write(db,pr,[{cid:'chr_0001',fields:{line:'Ren arrives at dusk'}}]);
 const state=async cid=>{const x=await node(db,pr,cid);return [x.is_stale,x.stale_reason];};
 assert.deepEqual(await state('scene_0001'),[true,'stale: chr_0001 changed to v2']);
 assert.deepEqual(await state('dlg_0001'),[true,'possibly_wrong: chr_0001 changed to v2']);
 assert.deepEqual(await state('cast_ren'),[false,null]);
 assert.deepEqual(await state('lane_1'),[false,null]);
 // Each edge end names its type and label, so a node card can show its neighbours without another read.
 const moment=await node(db,pr,'chr_0001');
 assert.deepEqual(moment.edges_in.find(e=>e.from.cid==='cast_ren').from,{cid:'cast_ren',scope:null,type:'cast',label:'Ren'});
 assert.deepEqual(moment.edges_out.find(e=>e.type==='belongs_to').to,{cid:'lane_1',scope:null,type:'lane',label:'lane_1'});
 // Changing the character: its age variant may be wrong. Who speaks or appears in a moment is participation, so neither
 // the line it speaks nor the moment is marked; nor is a place it shares the moment with.
 await write(db,pr,[{cid:'cast_ren',fields:{name:'Wren'}}]);
 assert.deepEqual(await state('age_ren_young'),[true,'possibly_wrong: cast_ren changed to v2']);
 assert.deepEqual(await state('dlg_0001'),[true,'possibly_wrong: chr_0001 changed to v2']);
 assert.deepEqual(await state('chr_0001'),[false,null]);
 assert.deepEqual(await state('loc_market'),[false,null]);
 // A new version clears the flag; rewriting a line makes the moment that delivers it stale.
 await write(db,pr,[{cid:'scene_0001',fields:{title:'Opening'}}]);
 assert.deepEqual(await state('scene_0001'),[false,null]);
 await write(db,pr,[{cid:'dlg_0001',fields:{text:'Hello again'}}]);
 assert.deepEqual([await state('dlg_0001'),await state('chr_0001')],[[false,null],[true,'stale: dlg_0001 changed to v2']]);
 // Authored edges resolve scope like a read and reject unknown targets.
 await assert.rejects(write(db,pr,[{cid:'cast_ren',edges:[{to_cid:'cast_missing'}]}]),/dangling_edge/);
 await write(db,pr,[{cid:'scene_0001',edges:[{to_cid:'loc_market',type:'set_in'}]}]);
 assert.ok((await edges(db,pr)).includes('scene_0001 -set_in-> loc_market'));
 }finally{await db.close();}
});

test('save_graph keeps its document, diffs into scoped versions and never drops a twin it cannot see',async()=>{
 const db=await fixture();try{
 const pr=await gateway(db,'create_project',createPayload());
 await write(db,pr,[{cid:'cast_ren',type:'cast',fields:{name:'Ren'}},{cid:'chr_0001',type:'chr',fields:{participants:['cast_ren']}},
  {cid:'scene_0001',type:'scene'},{cid:'scene_0001',scope:'comic',type:'scene'},{cid:'thm_loss',type:'thm'}]);
 const read=async()=>{const d=await gateway(db,'read_graph',{project_id:pr.id,limit:64});return {doc:JSON.parse(d.content),revision:d.revision,project:(await gateway(db,'open_project',{project_id:pr.id})).revision};};
 // An older client keeps the keys it does not know (scope, version), edits a field, removes thm_loss and saves the whole document.
 let {doc,revision,project}=await read();
 doc.nodes=doc.nodes.filter(x=>x.cid!=='thm_loss').map(x=>x.cid==='cast_ren'?{...x,fields:{...x.fields,name:'Wren'}}:x);
 await gateway(db,'save_graph',{project_id:pr.id,graph:doc,expected_project_revision:project,expected_document_revision:revision,idempotency_key:key('save')});
 assert.equal((await node(db,pr,'cast_ren')).version,2);
 assert.equal((await node(db,pr,'scene_0001','comic')).version,1);
 await assert.rejects(node(db,pr,'thm_loss'),/NODE_NOT_FOUND/);
 // A document that never saw the comic twin (no scope keys, one scene_0001) updates the project-scope scene and keeps the twin.
 ({doc,revision,project}=await read());
 doc.nodes=doc.nodes.filter(x=>x.scope!=='comic').map(({scope,version,node_id,revision_id,...x})=>x.cid==='scene_0001'?{...x,fields:{title:'Opening'}}:x);
 await gateway(db,'save_graph',{project_id:pr.id,graph:doc,expected_project_revision:project,expected_document_revision:revision,idempotency_key:key('save')});
 assert.deepEqual([(await node(db,pr,'scene_0001','feature-length')).fields,(await node(db,pr,'scene_0001','comic')).version],[{title:'Opening'},1]);
 // Derived edges in the document stay derived; they are not turned into authored ones.
 assert.deepEqual(await edges(db,pr),['cast_ren -participates_in-> chr_0001 *']);
 // A type change is rejected even through a whole-document save.
 ({doc,revision,project}=await read());
 doc.nodes=doc.nodes.map(x=>x.cid==='cast_ren'?{...x,type:'loc'}:x);
 await assert.rejects(gateway(db,'save_graph',{project_id:pr.id,graph:doc,expected_project_revision:project,expected_document_revision:revision,idempotency_key:key('save')}),/TYPE_IMMUTABLE/);
 }finally{await db.close();}
});

test('backfill: a v0.5 graph document becomes scoped nodes, edges and a thumbnail association',async()=>{
 let pr,asset0,doc;
 const db=await fixture({beforeV06:async db=>{
  pr=await gateway(db,'create_project',createPayload());
  asset0=await asset(db,pr,'ren.png');
  doc={nodes:{cast_ren:{type:'cast',fields:{name:'Ren',media_id:asset0}},scene_open:{type:'scene',fields:{title:'Opening'}},
   chr_0001:{type:'chr',fields:{participants:['cast_ren']}},loc_x:{cid:'loc_x',extra:42}},
   edges:[{from_cid:'scene_open',to_cid:'cast_ren',type:'appears_in',evidence:'line 3'}],custom:{keep:true}};
  await gateway(db,'save_graph',{project_id:pr.id,graph:doc,expected_project_revision:1,expected_document_revision:0,idempotency_key:'legacy-save-0001'});
 }});
 try{
 // A map-form document has no key order of its own (jsonb), so compare by cid.
 const rows=(await db.query('select cid,scope,type,version,fields from public.mwcp_story_nodes order by cid')).rows;
 assert.deepEqual(rows.map(r=>[r.cid,r.scope,r.type,r.version]),[['cast_ren',null,'cast',1],['chr_0001',null,'chr',1],['loc_x',null,'loc',1],['scene_open','feature-length','scene',1]]);
 assert.deepEqual(rows[0].fields,{name:'Ren'});
 const thumb=(await db.query('select role,is_primary_thumbnail from public.mwcp_node_media where asset_id=$1',[asset0])).rows;
 assert.deepEqual(thumb,[{role:'thumbnail',is_primary_thumbnail:true}]);
 // The v0.5 document reads back exactly; the portal and query views derive media_id from the association.
 assert.deepEqual(JSON.parse((await gateway(db,'read_graph',{project_id:pr.id,limit:64})).content),doc);
 const portal=(await db.query('select public.mwcp_portal_snapshot($1,$2) s',['11111111-1111-4111-8111-111111111111',pr.id])).rows[0].s;
 assert.equal(portal.nodes.find(x=>x.cid==='cast_ren').fields.media_id,asset0);
 assert.deepEqual(await edges(db,pr),['cast_ren -participates_in-> chr_0001 *','scene_open -appears_in-> cast_ren']);
 assert.equal((await gateway(db,'query_graph',{project_id:pr.id,kind:'edges',from_cid:'scene_open'})).edges[0].data.evidence,'line 3');
 const state=await gateway(db,'project_state',{project_id:pr.id});
 assert.deepEqual([state.project.story_revision,statuses(state.stage).brief,statuses(state.stage).story],[0,'available','locked']);
 assert.equal((await db.query('select count(*)::int c from public.mwcp_story_node_versions')).rows[0].c,4);
 }finally{await db.close();}
});

test('media associations: roles, primary thumbnail, boards over a block and input-hash staleness',async()=>{
 const db=await fixture();try{
 const pr=await gateway(db,'create_project',createPayload()),other=await gateway(db,'create_project',createPayload('create-0002'));
 await write(db,pr,[{cid:'cast_ren',type:'cast'},{cid:'loc_market',type:'loc'},
  ...['chr_0001','chr_0002','chr_0003'].map(cid=>({cid,type:'chr',fields:{participants:['cast_ren','loc_market']}}))]);
 const [ref,ref2,board,style,thumb,thumb2]=[await asset(db,pr,'ref.png'),await asset(db,pr,'ref2.png'),await asset(db,pr,'board.png'),await asset(db,pr,'style.png'),await asset(db,pr,'t1.png'),await asset(db,pr,'t2.png')];
 await link(db,pr,{cid:'cast_ren',asset_id:ref,role:'reference'});
 const boards=await link(db,pr,{asset_id:board,role:'director_board',targets:['chr_0001','chr_0002','chr_0003'].map((cid,i)=>({cid,association_meta:{board_id:'board_01',clip_start_ms:i*5000,clip_duration_ms:5000}}))});
 assert.deepEqual(boards.associations.map(a=>[a.cid,a.role,a.association_meta.clip_start_ms,a.is_stale]),[['chr_0001','director_board',0,false],['chr_0002','director_board',5000,false],['chr_0003','director_board',10000,false]]);
 const media_state=async()=>(await gateway(db,'chr_window',{project_id:pr.id})).chr_events.map(e=>e.media_state);
 assert.deepEqual(await media_state(),['frame','frame','frame']);
 // Linking media never changes the node.
 assert.equal((await node(db,pr,'chr_0001')).version,1);
 // A new primary reference plate for Ren makes the boards made from the old one stale.
 await link(db,pr,{cid:'cast_ren',asset_id:ref2,role:'reference',sort_order:-1});
 assert.deepEqual(await media_state(),['written','written','written']);
 await link(db,pr,{asset_id:board,role:'director_board',targets:[{cid:'chr_0001'}]});
 assert.deepEqual(await media_state(),['frame','written','written']);
 // So does a new style guide, and so does rewriting the moment.
 await link(db,pr,{cid:'loc_market',asset_id:style,role:'style_guide'});
 assert.deepEqual(await media_state(),['written','written','written']);
 await link(db,pr,{asset_id:board,role:'director_board',targets:[{cid:'chr_0002'}]});
 await write(db,pr,[{cid:'chr_0002',fields:{line:'changed'}}]);
 assert.deepEqual(await media_state(),['written','written','written']);
 // Thumbnails: one primary per node, mirrored as the export's read-only media_id; null clears it.
 await link(db,pr,{cid:'cast_ren',asset_id:thumb});
 await link(db,pr,{cid:'cast_ren',asset_id:thumb2});
 const primary=async()=>JSON.parse((await gateway(db,'read_graph',{project_id:pr.id,limit:64})).content).nodes.find(x=>x.cid==='cast_ren').fields.media_id;
 assert.equal(await primary(),thumb2);
 assert.equal((await db.query("select count(*)::int c from public.mwcp_node_media where is_primary_thumbnail")).rows[0].c,1);
 await link(db,pr,{cid:'cast_ren',asset_id:null,role:'thumbnail'});
 assert.equal(await primary(),undefined);
 // Only ready assets of this project.
 const pending=(await gateway(db,'reserve_media_upload',{project_id:pr.id,filename:'p.png',mime_type:'image/png',size:10,idempotency_key:key('reserve')})).asset_id;
 await assert.rejects(link(db,pr,{cid:'cast_ren',asset_id:pending}),/media_not_ready/);
 const foreign=await asset(db,other,'o.png');
 await assert.rejects(link(db,pr,{cid:'cast_ren',asset_id:foreign}),/not_found/);
 // Unlink one association; the asset stays.
 const listed=await gateway(db,'node_links',{project_id:pr.id,cid:'cast_ren',role:'reference'});
 assert.equal(listed.associations.length,2);
 await gateway(db,'node_unlink',{project_id:pr.id,association_id:listed.associations[0].association_id,idempotency_key:key('unlink')});
 assert.equal((await gateway(db,'node_links',{project_id:pr.id,cid:'cast_ren',role:'reference'})).associations.length,1);
 }finally{await db.close();}
});

test('the 10-CHR window: story order, slicing, scope, speakers, owners, anchor and known_revision',async()=>{
 const db=await fixture();try{
 const pr=await gateway(db,'create_project',createPayload());
 const chrs=Array.from({length:14},(_,i)=>'chr_'+String(i+1).padStart(4,'0'));
 // Written out of order; story order is the cid ordinal, then cids without one.
 await write(db,pr,[{cid:'cast_ren',type:'cast',fields:{name:'Ren'}},{cid:'cast_far',type:'cast'},{cid:'cast_quiet',type:'cast'},{cid:'loc_market',type:'loc'},
  {cid:'subloc_stall',type:'subloc',fields:{loc_id:'loc_market'}}]);
 await write(db,pr,[{cid:'chr_epilogue',type:'chr'},...[...chrs].reverse().map(cid=>({cid,type:'chr',fields:{participants:cid==='chr_0012'?['cast_far']:cid==='chr_0002'?['cast_ren','subloc_stall']:['cast_ren'],line:'Moment '+cid}}))]);
 await write(db,pr,[{cid:'dlg_0003',type:'dlg',fields:{chr_id:'chr_0003',speaker:'cast_quiet'}},
  {cid:'scene_0001',type:'scene',fields:{events:['chr_0001']}},{cid:'scene_0001',scope:'comic',type:'scene',fields:{events:['chr_0001']}}]);
 const w=await gateway(db,'chr_window',{project_id:pr.id});
 assert.deepEqual(w.window,{start_chr_index:0,limit:10,total_chr:15,has_prev:false,has_next:true,chr_cids:chrs.slice(0,10)});
 assert.deepEqual(w.chr_events.map(e=>[e.seq,e.label]).slice(0,2),[[1,'Moment chr_0001'],[2,'Moment chr_0002']]);
 const why=Object.fromEntries(w.nodes.map(x=>[x.cid+(x.scope?'@'+x.scope:''),x.in_window]));
 assert.deepEqual(why,{'cast_ren':'first_degree','subloc_stall':'first_degree','dlg_0003':'first_degree','scene_0001@feature-length':'first_degree','cast_quiet':'speaker','loc_market':'context'});
 assert.deepEqual(w.nodes.find(x=>x.cid==='cast_ren').chr_span,{first_index:0,last_index:13});
 assert.ok(w.edges.every(e=>[...w.window.chr_cids,...Object.keys(why).map(k=>k.split('@')[0])].includes(e.from.cid)));
 // The comic cut of the same moment.
 assert.ok((await gateway(db,'chr_window',{project_id:pr.id,scope:'comic'})).nodes.some(x=>x.cid==='scene_0001'&&x.scope==='comic'));
 // Sliding and anchoring.
 const tail=await gateway(db,'chr_window',{project_id:pr.id,start_chr_index:10});
 assert.deepEqual([tail.window.chr_cids,tail.window.has_prev,tail.window.has_next],[['chr_0011','chr_0012','chr_0013','chr_0014','chr_epilogue'],true,false]);
 assert.ok(tail.nodes.some(x=>x.cid==='cast_far'));
 assert.ok(!w.nodes.some(x=>x.cid==='cast_far'));
 const anchored=await gateway(db,'chr_window',{project_id:pr.id,anchor_cid:'chr_0012'});
 assert.equal(anchored.window.start_chr_index,5);
 await assert.rejects(gateway(db,'chr_window',{project_id:pr.id,anchor_cid:'cast_ren'}),/NODE_NOT_FOUND/);
 await assert.rejects(gateway(db,'chr_window',{project_id:pr.id,limit:11}),/invalid_request/);
 assert.deepEqual(await gateway(db,'chr_window',{project_id:pr.id,known_revision:w.project_revision}),{kind:'morpheus.chr_window/v1',project_id:pr.id,not_modified:true,project_revision:w.project_revision});
 }finally{await db.close();}
});

test('stages: envelope, gates, the cut with board blocks, staleness and resume',async()=>{
 const db=await fixture();try{
 const pr=await gateway(db,'create_project',createPayload());
 let state=await gateway(db,'project_state',{project_id:pr.id});
 assert.deepEqual(statuses(state.stage),{brief:'available',story:'locked',moodboard:'locked',references:'locked',cut:'locked',frames:'locked',video:'locked',assembly:'locked'});
 await assert.rejects(complete(db,pr,'story'),/STAGE_DEPENDENCY_MISSING/);
 await assert.rejects(complete(db,pr,'brief'),/STAGE_DEPENDENCY_MISSING/);
 await assert.rejects(complete(db,pr,'brief',0,{approved_by_user:false}),/APPROVAL_REQUIRED/);
 await gateway(db,'write_document',{project_id:pr.id,path:'story/questionnaire.json',content:JSON.stringify({premise:'A night market heist.',approved_by_user:true}),
  mime_type:'application/json',expected_project_revision:1,expected_document_revision:0,idempotency_key:key('brief')});
 await assert.rejects(complete(db,pr,'brief',3),/REVISION_CONFLICT/);
 assert.equal(statuses((await complete(db,pr,'brief')).stage).story,'available');
 await assert.rejects(gateway(db,'cut_set',{project_id:pr.id,idempotency_key:key('cut'),moments:['chr_0001']}),/STAGE_DEPENDENCY_MISSING/);
 const lane={lane:'lane_1'};
 await write(db,pr,[{cid:'syn_main',type:'syn'},{cid:'cast_ren',type:'cast'},{cid:'loc_a',type:'loc'},{cid:'loc_b',type:'loc'},{cid:'lane_1',type:'lane'},
  {cid:'chr_0001',type:'chr',fields:{participants:['cast_ren','loc_a'],...lane}},{cid:'chr_0002',type:'chr',fields:{participants:['cast_ren','loc_a'],...lane}},
  {cid:'chr_0003',type:'chr',fields:{participants:['cast_ren','loc_a'],...lane}},{cid:'chr_0004',type:'chr',fields:{participants:['cast_ren','loc_a'],...lane}},
  {cid:'chr_0005',type:'chr',fields:{participants:['cast_ren','loc_b'],...lane}}]);
 const story=await complete(db,pr,'story');
 assert.deepEqual(story.stage.next_allowed_stages,['moodboard','references','cut']);
 // The cut keeps story order; 10 s a moment; a block ends at a new place or at 30 s.
 const cut=await gateway(db,'cut_set',{project_id:pr.id,idempotency_key:key('cut'),moments:['chr_0005','chr_0001','chr_0003','chr_0002','chr_0004'],duration_seconds:50});
 assert.deepEqual(cut.cut.moments,['chr_0001','chr_0002','chr_0003','chr_0004','chr_0005']);
 assert.deepEqual(cut.cut.blocks.map(b=>[b.board_id,b.cids,b.place,b.start_ms,b.duration_ms]),
  [['board_01',['chr_0001','chr_0002','chr_0003'],'loc_a',0,30000],['board_02',['chr_0004'],'loc_a',30000,10000],['board_03',['chr_0005'],'loc_b',40000,10000]]);
 assert.deepEqual(cut.cut.blocks[0].slices.map(x=>x.clip_start_ms),[0,10000,20000]);
 await assert.rejects(gateway(db,'cut_set',{project_id:pr.id,idempotency_key:key('cut'),moments:['chr_9999']}),/NODE_NOT_FOUND/);
 await complete(db,pr,'cut');
 // Frames need references first; references need a current plate for every participant.
 await assert.rejects(complete(db,pr,'frames'),/STAGE_DEPENDENCY_MISSING/);
 const missingRefs=await complete(db,pr,'references').catch(e=>JSON.parse(e.detail));
 assert.deepEqual(missingRefs.missing_dependencies[0].unmet,['cast_ren','loc_a','loc_b']);
 for(const cid of ['cast_ren','loc_a','loc_b'])await link(db,pr,{cid,asset_id:await asset(db,pr,cid+'.png'),role:'reference'});
 await complete(db,pr,'references');
 const missingBoards=await complete(db,pr,'frames').catch(e=>JSON.parse(e.detail));
 assert.deepEqual(missingBoards.missing_dependencies[0].unmet,['board_01','board_02','board_03']);
 for(const b of cut.cut.blocks)await link(db,pr,{asset_id:await asset(db,pr,b.board_id+'.png'),role:'director_board',targets:b.slices.map(x=>({cid:x.cid,association_meta:{board_id:b.board_id,clip_start_ms:x.clip_start_ms,clip_duration_ms:x.clip_duration_ms}}))});
 assert.equal(statuses((await complete(db,pr,'frames')).stage).video,'available');
 // A story edit after the cut: cut and frames go stale and must be confirmed again.
 await write(db,pr,[{cid:'chr_0002',fields:{line:'rewritten'}}]);
 state=await gateway(db,'project_state',{project_id:pr.id});
 assert.deepEqual([statuses(state.stage).cut,statuses(state.stage).frames,statuses(state.stage).video],['stale','stale','locked']);
 assert.ok(state.stage.next_allowed_stages.includes('cut'));
 // Resume in a new chat: one call says where things stand.
 assert.deepEqual([state.counts.chr,state.cut.blocks,state.recent[0].action],[5,3,'story_write']);
 // Reopening a stage turns what depends on it stale.
 const refsVersion=state.stage.stages.find(x=>x.id==='references').version;
 const reopened=await gateway(db,'stage_reopen',{project_id:pr.id,idempotency_key:key('reopen'),stage:'references',expected_stage_version:refsVersion});
 assert.deepEqual([statuses(reopened.stage).references,statuses(reopened.stage).frames],['in_progress','stale']);
 }finally{await db.close();}
});
