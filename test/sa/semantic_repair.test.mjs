import test from 'node:test';
import assert from 'node:assert/strict';
import {projectWithTimePoints} from '../helpers/project.mjs';
import {createFakePostgrest} from '../helpers/fake_postgrest.mjs';
import {createSupabaseStore} from '../../service/sa/store/supabase.mjs';
import {submitForm,buildForm} from '../../service/sa/forms.mjs';
import {applyForms,issueJob,submitJob} from '../../service/sa/pass.mjs';
import {submitSemanticForm,submitRetireForm} from '../../service/sa/node-repair.mjs';
import {loadGraph,validateProject} from '../../service/sa/validator.mjs';
import {readNode,find} from '../../service/sa/reads.mjs';
import {requiredMedia} from '../../service/sa/media.mjs';
import {createWorkspace} from '../../service/sa/workspaces.mjs';
import {createProject} from '../../service/sa/projects.mjs';
const at=['time_point_0001','time_point_0002'];
async function fixture(store) {
  const f=await projectWithTimePoints(2,store);
  for(const [kind,names] of Object.entries({characters:['Ren','Ivo'],locations:['Lighthouse'],props:['Lantern'],action:['Lights lantern'],dialogue:['They can see us now']}))
    await submitForm(f.store,{project_id:f.project_id,kind,entries:names.map(name=>({name,time_points:at}))});
  return f;
}
test('semantic relations are time-scoped, versioned and separate from born_from; repeated add is idempotent',async()=>{
  const {store,project_id}=await fixture();
  let r=await submitSemanticForm(store,{project_id,entries:[
    {node:'action_lights_lantern',expected_version:1,relation:'done_by',target:'character_ren',time_points:at},
    {node:'action_lights_lantern',expected_version:1,relation:'involves',target:'prop_lantern',time_points:['time_point_0001']},
  ]});
  assert.equal(r.rejected.length,0);assert.ok(r.written.every(x=>x.version===2));
  assert.deepEqual(await store.list('sa_edges',{project_id,child_id:'action_lights_lantern'}),[]);
  r=await submitSemanticForm(store,{project_id,entries:[{node:'action_lights_lantern',expected_version:2,relation:'done_by',target:'character_ren',time_points:at}]});
  assert.equal(r.written[0].unchanged,true);assert.equal(r.written[0].version,2);
  r=await submitSemanticForm(store,{project_id,entries:[{node:'action_lights_lantern',expected_version:2,operation:'remove',relation:'done_by',target:'character_ren',time_points:['time_point_0001']}]});
  assert.equal(r.written[0].version,3);
  const node=await readNode(store,project_id,'action_lights_lantern');
  assert.deepEqual(node.semantic_relations.find(x=>x.relation==='done_by').time_points,['time_point_0002']);
  assert.equal(node.versions,3);assert.equal(node.source.length,2);
});
test('all temporal ownership and blocking roles validate source/target kind, version, scope and evidence',async()=>{
  const {store,project_id}=await fixture();
  const good=[
    {node:'dialogue_they_can_see_us_now',expected_version:1,relation:'spoken_by',target:'character_ren',time_points:at},
    {node:'prop_lantern',expected_version:1,relation:'held_by',target:'character_ren',time_points:['time_point_0001']},
    {node:'character_ren',expected_version:1,relation:'positioned_at',target:'location_lighthouse',time_points:at,position:'beside the lantern'},
  ];
  const r=await submitSemanticForm(store,{project_id,entries:good});
  assert.equal(r.rejected.length,0);assert.equal(r.written.length,3);
  const bad=await submitSemanticForm(store,{project_id,entries:[
    {...good[0],expected_version:2,target:'prop_lantern'},
    {...good[1],expected_version:2,relation:'spoken_by'},
    {...good[2],expected_version:2,time_points:['time_point_9999']},
    {...good[2],expected_version:2,target:'location_foreign'},
    {...good[2],expected_version:1},
    {...good[2],expected_version:2,unknown:'field'},
    {...good[2],expected_version:2,time_points:'time_point_0001'},
  ]});
  assert.equal(bad.written.length,0);assert.equal(bad.rejected.length,7);
  assert.ok(bad.rejected.some(x=>x.problems[0].kind==='write_conflict'));
});
test('cross-project semantic sources/targets and retirement replacements are refused',async()=>{
  const {store,project_id,user}=await fixture();
  const foreign=await createProject(store,{owner_id:user.id,name:'Other'});
  await store.insert('sa_time_points',{project_id:foreign.id,id:at[0],order:1,text:'other source'});
  await submitForm(store,{project_id:foreign.id,kind:'characters',entries:[{name:'Foreign',time_points:[at[0]]}]});
  const r=await submitSemanticForm(store,{project_id,entries:[
    {node:'prop_lantern',expected_version:1,relation:'held_by',target:'character_foreign',time_points:[at[0]]},
    {node:'character_foreign',expected_version:1,relation:'positioned_at',target:'location_lighthouse',time_points:[at[0]]},
  ]});
  assert.equal(r.rejected.length,2);
  const retired=await submitRetireForm(store,{project_id,entries:[{node:'prop_lantern',expected_version:1,reason:'Wrong type',time_points:[at[0]],replacement:'character_foreign'}]});
  assert.equal(retired.written.length,0);
});
test('wrong-kind replacement is refused; plain retirement refuses references; corrected time points then retire through public forms and retain history',async()=>{
  const {store,project_id}=await fixture();
  await submitForm(store,{project_id,kind:'props',entries:[{name:'Lantern room',time_points:at}]});
  await submitForm(store,{project_id,kind:'locations',entries:[{name:'Lantern room',parent:'location_lighthouse',time_points:at}]});
  await applyForms(store,{project_id,stage:'change',forms:{time_point:[{time_point:at[0],location:'location_lighthouse',cast:[],props:['prop_lantern_room'],action:'Ren enters',dialogue:[]}]}});
  const entry={node:'prop_lantern_room',expected_version:1,reason:'Room incorrectly extracted as an object',time_points:at};
  let r=await applyForms(store,{project_id,stage:'change',forms:{node_retire:[{...entry,replacement:'location_lantern_room'}]}});
  assert.equal(r.results.node_retire.written.length,0);
  assert.match(r.results.node_retire.rejected[0].problems[0].message,/same kind/);
  r=await applyForms(store,{project_id,stage:'change',forms:{node_retire:[entry]}});
  assert.equal(r.results.node_retire.written.length,0);
  assert.match(r.results.node_retire.rejected[0].problems[0].message,/Incoming references/);
  r=await applyForms(store,{project_id,stage:'cleanup',forms:{
    time_point:[{time_point:at[0],location:'location_lantern_room',props:[]}],node_retire:[entry],
  }});
  assert.equal(r.results.node_retire.written[0].retired,true);
  assert.equal(await store.get('sa_nodes',{project_id,id:entry.node}),null);
  const audit=await readNode(store,project_id,entry.node);
  assert.equal(audit.node.retired,true);assert.equal(audit.versions,2);
  assert.equal(audit.node.fields._retired.replacement,undefined);
  assert.equal((await find(store,project_id,{query:'lantern room'})).nodes.some(n=>n.node===entry.node),false);
  const graph=await loadGraph(store,project_id);
  assert.equal(graph.nodes.has(entry.node),false);assert.ok(graph.reservedIds.has(entry.node));
  const create=await submitForm(store,{project_id,kind:'props',entries:[{name:'Lantern room',time_points:at}]});
  assert.equal(create.written[0].node,'prop_lantern_room_2','retired ids must never be reused');
  const ws=await createWorkspace(store,{project_id,name:'Test',output:'film',time_points:at});
  assert.equal((await requiredMedia(store,project_id,ws.id)).some(i=>i.node===entry.node),false);
});
test('retirement refuses semantic, DAG, kind-field, workspace and media references plus stale version',async()=>{
  const {store,project_id}=await fixture();
  await submitSemanticForm(store,{project_id,entries:[{node:'action_lights_lantern',expected_version:1,relation:'involves',target:'prop_lantern',time_points:at}]});
  const entry={node:'prop_lantern',expected_version:1,reason:'incorrect object',time_points:at};
  let r=await submitRetireForm(store,{project_id,entries:[entry]});
  assert.equal(r.written.length,0);assert.match(r.rejected[0].problems[0].message,/node:action/);
  r=await submitRetireForm(store,{project_id,entries:[{...entry,expected_version:99}]});
  assert.equal(r.rejected[0].problems[0].kind,'write_conflict');
  await store.update('sa_nodes',{project_id,id:'prop_lantern'},{media:[{media_id:'media_example'}]});
  r=await submitRetireForm(store,{project_id,entries:[entry]});
  assert.ok(r.rejected[0].problems.some(p=>/Linked media/.test(p.message)));
});
test('validator rejects supplied dangling/retired semantic and time-point references, without requiring optional missing location',async()=>{
  const {store,project_id}=await fixture();
  await store.update('sa_nodes',{project_id,id:'character_ivo'},{fields:{_retired:{reason:'test tombstone'}}});
  await store.update('sa_nodes',{project_id,id:'prop_lantern'},{fields:{_semantic_relations:[{relation:'held_by',target:'character_missing',time_points:at},{relation:'held_by',target:'character_ivo',time_points:at}]}});
  await store.update('sa_time_points',{project_id,id:at[0]},{props:['prop_missing'],cast:['character_ivo']});
  const r=await validateProject(store,project_id,{raiseFlags:false});
  assert.ok(r.problems.some(p=>p.node==='prop_lantern'&&/active same-project/.test(p.message)));
  assert.ok(r.problems.some(p=>p.node===at[0]&&/props/.test(p.message)));
  assert.ok(r.problems.some(p=>p.node===at[0]&&/cast/.test(p.message)));
  assert.equal(r.problems.some(p=>p.node===at[1]),false);
});
test('extract defers semantic facts and cleanup issues the actual repair schemas and known versions',async()=>{
  const {store,project_id}=await fixture();
  let j=await issueJob(store,project_id);
  assert.equal(j.forms.semantic_relation,undefined);assert.equal(j.forms.node_retire,undefined);
  assert.match(j.instructions,/semantic_relation in CLEANUP/);
  await store.update('sa_projects',{id:project_id},{graph_pass:{extract_through:2,cleanup_through:0,l5_through:0}});
  j=await issueJob(store,project_id);
  assert.ok(j.forms.semantic_relation&&j.forms.node_retire&&j.forms.time_point);
  assert.ok(j.forms.semantic_relation.relation_rules.done_by);
  assert.ok(j.forms.node_retire.known_nodes.some(n=>n.node==='prop_lantern'&&n.version===1));
});
test('Supabase store hides retired nodes before applying logical limits and supports explicit audit reads',async()=>{
  const fake=createFakePostgrest(),store=createSupabaseStore({url:'https://example.supabase.co',key:'sb_secret_test',fetchImpl:fake.fetchImpl});
  const project_id='project_test';
  await store.insert('sa_nodes',{project_id,id:'prop_a',fields:{_retired:{reason:'wrong'}}});
  await store.insert('sa_nodes',{project_id,id:'prop_b',fields:{}});
  await store.insert('sa_nodes',{project_id,id:'prop_c',fields:{}});
  assert.equal(await store.get('sa_nodes',{project_id,id:'prop_a'}),null);
  assert.ok((await store.get('sa_nodes',{project_id,id:'prop_a'},{includeRetired:true})).fields._retired);
  assert.deepEqual((await store.list('sa_nodes',{project_id},{order:'id.asc',limit:1})).map(n=>n.id),['prop_b']);
  assert.equal((await store.list('sa_nodes',{project_id},{includeRetired:true})).length,3);
});

test('satisfied projects expose bounded correction schemas without reopening the job loop',async()=>{
  const {store,project_id}=await projectWithTimePoints(1001);
  await store.update('sa_projects',{id:project_id},{graph_pass:{extract_through:1001,cleanup_through:1001,l5_through:1001},living_stage_completed_at:new Date().toISOString()});
  const j=await issueJob(store,project_id);
  assert.equal(j.done,true);assert.equal(j.job,null);
  assert.ok(j.forms.semantic_relation&&j.forms.node_retire);
  assert.match(j.instructions,/story_atom_change/);assert.match(j.validation_scope,/not source completeness/);
  assert.equal(j.forms.node_retire.known_nodes,undefined);assert.equal(j.forms.semantic_relation.fields.time_points.options,undefined);
  assert.ok(JSON.stringify(j).length<10000);assert.match(j.forms.node_retire.discovery,/story_atom_node/);
});

test('retirement blocks each incoming DAG, kind field and workspace pointer, including pointer object keys',async()=>{
  {
    const {store,project_id}=await fixture();
    await applyForms(store,{project_id,stage:'change',forms:{state:[{of_node:'prop_lantern',differences:'cracked',time_points:at}]}});
    const r=await submitRetireForm(store,{project_id,entries:[{node:'prop_lantern',expected_version:1,reason:'wrong entity',time_points:at}]});
    assert.match(r.rejected[0].problems[0].message,/born_from:state_prop_lantern/);
  }
  {
    const {store,project_id}=await fixture();
    await submitForm(store,{project_id,kind:'props',entries:[{node:'prop_lantern',expected_version:1,owner:'character_ren'}]});
    const r=await submitRetireForm(store,{project_id,entries:[{node:'character_ren',expected_version:1,reason:'wrong entity',time_points:at}]});
    assert.match(r.rejected[0].problems[0].message,/node:prop_lantern/);
  }
  {
    const {store,project_id}=await fixture();
    const ws=await createWorkspace(store,{project_id,name:'Pointer',output:'film',time_points:at});
    await store.update('sa_workspaces',{project_id,id:ws.id},{media:{['prop_lantern:reference:'+at[0]]:'media_partial'}});
    const r=await submitRetireForm(store,{project_id,entries:[{node:'prop_lantern',expected_version:1,reason:'wrong entity',time_points:at}]});
    assert.match(r.rejected[0].problems[0].message,/workspace:workspace_pointer/);
  }
});
test('a retired id cannot be treated as a pending parent during extraction or rehydration',async()=>{
  const {store,project_id}=await projectWithTimePoints(1);
  await submitForm(store,{project_id,kind:'genre',entries:[{name:'Noir',time_points:[at[0]]}]});
  assert.equal((await submitRetireForm(store,{project_id,entries:[{node:'genre_noir',expected_version:1,reason:'incorrect reading',time_points:[at[0]]}]})).written.length,1);
  const r=await submitForm(store,{project_id,kind:'tone',entries:[{name:'Bleak',born_from:['genre_noir'],time_points:[at[0]]}]});
  assert.equal(r.written.length,0);assert.equal(r.rejected[0].problems[0].kind,'missing_born_from');
  assert.match(r.rejected[0].problems[0].message,/retired/);
});

test('active parent reads exclude retired children while explicit retired-node reads preserve dependency audit',async()=>{
  const {store,project_id}=await projectWithTimePoints(1);
  await submitForm(store,{project_id,kind:'genre',entries:[{name:'Noir',time_points:[at[0]]}]});
  await submitForm(store,{project_id,kind:'tone',entries:[{name:'Bleak',born_from:['genre_noir'],time_points:[at[0]]}]});
  assert.deepEqual((await readNode(store,project_id,'genre_noir')).children,['tone_bleak']);
  const r=await submitRetireForm(store,{project_id,entries:[{node:'tone_bleak',expected_version:1,reason:'Unsupported tone inference',time_points:[at[0]]}]});
  assert.equal(r.written[0].retired,true);
  assert.deepEqual((await readNode(store,project_id,'genre_noir')).children,[]);
  const audit=await readNode(store,project_id,'tone_bleak');
  assert.equal(audit.node.retired,true);assert.equal(audit.born_from[0].node,'genre_noir');assert.equal(audit.versions,2);
});

test('first extraction supplies no premature semantic refs; cleanup discovers assigned ids and writes source facts',async()=>{
  const {store,project_id}=await projectWithTimePoints(1);
  const job=await issueJob(store,project_id);
  assert.equal(job.stage,'extract');assert.equal(job.forms.semantic_relation,undefined);
  const rejected=await applyForms(store,{project_id,stage:'extract',forms:{semantic_relation:[]}});
  assert.equal(rejected.rejected_kinds[0].kind,'semantic_relation');
  const accepted=await submitJob(store,{project_id,job:job.job,forms:{
    characters:[{name:'Ren',time_points:[at[0]]}],
    action:[{name:'Lights lantern',time_points:[at[0]]}],
  }});
  const cleanup=accepted.next;
  assert.equal(cleanup.stage,'cleanup');
  const action=cleanup.forms.semantic_relation.known_nodes.find(n=>n.kind==='action');
  const cast=cleanup.forms.semantic_relation.known_nodes.find(n=>n.kind==='characters');
  assert.ok(cleanup.forms.semantic_relation.fields.node.options.includes(action.node));
  assert.ok(cleanup.forms.semantic_relation.fields.target.options.includes(cast.node));
  const fact=await submitJob(store,{project_id,job:cleanup.job,forms:{semantic_relation:[{
    node:action.node,expected_version:action.version,relation:'done_by',target:cast.node,time_points:[at[0]],
  }]}});
  assert.equal(fact.rejected.length,0);
  assert.equal((await readNode(store,project_id,action.node)).semantic_relations[0].target,cast.node);
});
test('mixed LEVEL and semantic source writes defer only overlapping facts with a precise read recovery; fresh and stale CAS remain strict',async()=>{
  const {store,project_id}=await fixture();
  const action='action_lights_lantern';
  const fact={node:action,expected_version:1,relation:'done_by',target:'character_ren',time_points:at};
  const r=await applyForms(store,{project_id,stage:'change',forms:{
    action:[{node:action,expected_version:1,description:'Ren lights the lantern.'}],
    semantic_relation:[
      fact,
      {node:'prop_lantern',expected_version:1,relation:'held_by',target:'character_ren',time_points:at},
      {...fact,relation:'involves',target:'prop_lantern'},
    ],
  }});
  assert.equal(r.results.action.written[0].version,2);
  assert.deepEqual(r.results.semantic_relation.written.map(x=>x.node),['prop_lantern']);
  const rejected=r.results.semantic_relation.rejected;
  assert.deepEqual(rejected.map(x=>x.index),[0,2]);
  assert.ok(rejected.every(x=>x.problems[0].kind==='invalid_form'&&x.problems[0].code==='semantic_source_update_requires_reread'));
  assert.ok(rejected.every(x=>x.current_version===2));
  assert.deepEqual(rejected[0].recovery.arguments,{project_id,node:action});
  assert.equal(rejected[0].recovery.tool,'story_atom_node');
  assert.equal(rejected[0].recovery.then.tool,'story_atom_change');
  const fresh=await readNode(store,project_id,action);
  assert.equal(fresh.node.description,'Ren lights the lantern.');
  assert.deepEqual(fresh.semantic_relations,[]);
  const retry={...fact,expected_version:fresh.node.version};
  const repaired=await applyForms(store,{project_id,stage:'change',forms:{semantic_relation:[retry]}});
  assert.equal(repaired.results.semantic_relation.rejected.length,0);
  assert.equal(repaired.results.semantic_relation.written[0].version,3);
  const stale=await applyForms(store,{project_id,stage:'change',forms:{semantic_relation:[{...retry,relation:'involves',target:'prop_lantern'}]}});
  assert.equal(stale.results.semantic_relation.written.length,0);
  assert.equal(stale.results.semantic_relation.rejected[0].problems[0].kind,'write_conflict');
  assert.equal((await readNode(store,project_id,action)).node.version,3);
});
test('node_retire with replacement merges: references repoint, time points join, the duplicate is retired',async()=>{
  const {store,project_id}=await fixture();
  // character_ivo is the duplicate (first time point only); character_ren is the fuller name (second time point only)
  const dup='character_ivo',keep='character_ren';
  await store.update('sa_nodes',{project_id,id:dup},{time_points:[at[0]]});
  await store.update('sa_nodes',{project_id,id:keep},{time_points:[at[1]]});
  await applyForms(store,{project_id,stage:'change',forms:{time_point:[{time_point:at[0],location:'location_lighthouse',cast:[dup,'character_ren'],props:[],action:'They talk',dialogue:[]}]}});
  const made=await submitForm(store,{project_id,kind:'goals',entries:[{name:'Keep it lit',born_from:[dup],time_points:[at[0]]}]});
  assert.deepEqual(made.rejected,[]);
  const before=await store.get('sa_nodes',{project_id,id:keep}),child=await store.get('sa_nodes',{project_id,id:'goal_keep_it_lit'});
  const dupNode=await store.get('sa_nodes',{project_id,id:dup});
  const r=await applyForms(store,{project_id,stage:'change',forms:{node_retire:[{node:dup,expected_version:dupNode.version,replacement:keep,reason:'Same person, fuller name',time_points:[at[0]]}]}});
  assert.deepEqual(r.results.node_retire.rejected,[]);
  assert.equal(r.results.node_retire.written[0].retired,true);
  const tp=await store.get('sa_time_points',{project_id,id:at[0]});
  assert.deepEqual(tp.cast,[keep],'cast ref repointed and deduplicated');
  const edges=await store.list('sa_edges',{project_id,child_id:child.id});
  assert.deepEqual(edges.map(e=>[e.parent_id,e.status,e.parent_kind]),[[keep,'resolved','characters']]);
  assert.equal((await store.get('sa_nodes',{project_id,id:child.id})).version,child.version+1);
  const merged=await store.get('sa_nodes',{project_id,id:keep});
  assert.deepEqual([...merged.time_points].sort(),at);assert.equal(merged.version,before.version+1);
  assert.equal(await store.get('sa_nodes',{project_id,id:dup}),null);
  assert.ok((await loadGraph(store,project_id)).reservedIds.has(dup));
  assert.equal((await readNode(store,project_id,dup)).node.fields._retired.replacement,keep);
});

test('a merge may cite any existing project time point as evidence; a plain retire still needs the node own time points',async()=>{
  const {store,project_id}=await fixture();
  const dup='character_ivo',keep='character_ren';
  await store.update('sa_nodes',{project_id,id:dup},{time_points:[at[0]]});
  const dupNode=await store.get('sa_nodes',{project_id,id:dup});
  const r=await applyForms(store,{project_id,stage:'change',forms:{node_retire:[{node:dup,expected_version:dupNode.version,replacement:keep,reason:'Same person',time_points:[at[1]]}]}});
  assert.deepEqual(r.results.node_retire.rejected,[]);
  const plain=await applyForms(store,{project_id,stage:'change',forms:{node_retire:[{node:'prop_lantern',expected_version:1,reason:'x',time_points:['time_point_9999']}]}});
  assert.match(JSON.stringify(plain.results.node_retire.rejected),/source-node evidence/);
});
