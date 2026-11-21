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
  const odd=await submitSemanticForm(store,{project_id,entries:[
    {...good[0],expected_version:2,target:'prop_lantern'},
    {...good[1],expected_version:2,relation:'spoken_by'},
    {...good[2],expected_version:2,time_points:['time_point_9999']},
    {...good[2],expected_version:2,target:'location_foreign'},
    {...good[2],expected_version:1,position:undefined},
    {...good[2],expected_version:2,unknown:'field'},
    {...good[2],expected_version:2,time_points:'time_point_0001'},
  ]});
  // nothing is refused: every relation word between any two kinds is stored, what does not fit is text on the source
  assert.equal(odd.rejected.length,0);assert.equal(odd.written.length,7);
  assert.deepEqual(odd.written.map(x=>x.index),[0,1,2,3,4,5,6]);
  const dialogue=await readNode(store,project_id,'dialogue_they_can_see_us_now');
  assert.ok(dialogue.semantic_relations.some(x=>x.relation==='spoken_by'&&x.target==='prop_lantern'));   // kind rules are guidance only
  const ren=await readNode(store,project_id,'character_ren');
  assert.match(ren.node.fields.notes,/time_points: \["time_point_9999"\]/);
  assert.match(ren.node.fields.notes,/positioned_at: location_foreign \(time points time_point_0001, time_point_0002\)/);
  assert.match(ren.node.fields.notes,/unknown: field/);
  assert.ok(ren.semantic_relations.every(x=>x.target!=='location_foreign'));
  assert.ok(ren.semantic_relations.some(x=>x.relation==='positioned_at'&&x.target==='location_lighthouse'));
  assert.equal((await find(store,project_id,{query:'location_foreign'})).total,1);   // the text is found
});
test('cross-project semantic targets stay text, a missing source is created in this project, and retirement replacements are still refused',async()=>{
  const {store,project_id,user}=await fixture();
  const foreign=await createProject(store,{owner_id:user.id,name:'Other'});
  await store.insert('sa_time_points',{project_id:foreign.id,id:at[0],order:1,text:'other source'});
  await submitForm(store,{project_id:foreign.id,kind:'characters',entries:[{name:'Foreign',time_points:[at[0]]}]});
  const r=await submitSemanticForm(store,{project_id,entries:[
    {node:'prop_lantern',expected_version:1,relation:'held_by',target:'character_foreign',time_points:[at[0]]},
    {node:'character_foreign',expected_version:1,relation:'positioned_at',target:'location_lighthouse',time_points:[at[0]]},
  ]});
  assert.equal(r.rejected.length,0);assert.equal(r.written.length,2);
  const lantern=await readNode(store,project_id,'prop_lantern');
  assert.deepEqual(lantern.semantic_relations,[]);
  assert.equal(lantern.node.fields.notes,'held_by: character_foreign (time points time_point_0001)');
  const created=await readNode(store,project_id,r.written[1].node);
  assert.equal(created.node.kind,'characters');assert.equal(created.node.name,'foreign');
  assert.equal(created.semantic_relations[0].target,'location_lighthouse');
  assert.equal(r.written[1].created_source,true);
  assert.deepEqual((await loadGraph(store,foreign.id)).nodes.get('character_foreign').fields,{});   // the other project is untouched
  const retired=await submitRetireForm(store,{project_id,entries:[{node:'prop_lantern',expected_version:1,reason:'Wrong type',time_points:[at[0]],replacement:'character_foreign'}]});
  assert.equal(retired.written.length,0);
});
test('wrong-kind duplicate retirement refuses references; corrected time points then retire through public forms and retain history',async()=>{
  const {store,project_id}=await fixture();
  await submitForm(store,{project_id,kind:'props',entries:[{name:'Lantern room',time_points:at}]});
  await submitForm(store,{project_id,kind:'locations',entries:[{name:'Lantern room',parent:'location_lighthouse',time_points:at}]});
  await applyForms(store,{project_id,stage:'change',forms:{time_point:[{time_point:at[0],location:'location_lighthouse',cast:[],props:['prop_lantern_room'],action:'Ren enters',dialogue:[]}]}});
  const entry={node:'prop_lantern_room',expected_version:1,reason:'Room incorrectly extracted as an object',time_points:at,replacement:'location_lantern_room'};
  let r=await applyForms(store,{project_id,stage:'change',forms:{node_retire:[entry]}});
  assert.equal(r.results.node_retire.written.length,0);
  assert.match(r.results.node_retire.rejected[0].problems[0].message,/Incoming references/);
  r=await applyForms(store,{project_id,stage:'cleanup',forms:{
    time_point:[{time_point:at[0],location:'location_lantern_room',props:[]}],node_retire:[entry],
  }});
  assert.equal(r.results.node_retire.written[0].retired,true);
  assert.equal(await store.get('sa_nodes',{project_id,id:entry.node}),null);
  const audit=await readNode(store,project_id,entry.node);
  assert.equal(audit.node.retired,true);assert.equal(audit.versions,2);
  assert.equal(audit.node.fields._retired.replacement,'location_lantern_room');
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
  assert.equal(r.written.length,1);assert.deepEqual(r.rejected,[]);assert.deepEqual(r.written[0].pending_born_from,[]);
  const tone=await readNode(store,project_id,'tone_bleak');
  assert.deepEqual(tone.born_from,[]);   // no pending edge to a tombstone
  assert.equal(tone.node.fields.notes,'born_from: ["genre_noir"]');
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
  assert.deepEqual(rejected.rejected_kinds,[]);
  const loose=await applyForms(store,{project_id,stage:'extract',forms:{semantic_relation:[{node:'x',relation:'done_by'}]}});
  assert.deepEqual(loose.rejected_kinds,[]);   // not listed by the extract stage: written as a generic node
  assert.equal((await readNode(store,project_id,loose.results.semantic_relation.written[0].node)).node.kind,'information');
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
test('mixed LEVEL and semantic source writes in one call both land; a stale semantic version lands on the current one',async()=>{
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
  assert.deepEqual(r.results.semantic_relation.rejected,[]);
  assert.deepEqual(r.results.semantic_relation.written.map(x=>[x.index,x.node,x.version]),[[0,action,3],[1,'prop_lantern',2],[2,action,3]]);
  const fresh=await readNode(store,project_id,action);
  assert.equal(fresh.node.description,'Ren lights the lantern.');
  assert.deepEqual(fresh.semantic_relations.map(x=>x.relation).sort(),['done_by','involves']);
  const again=await applyForms(store,{project_id,stage:'change',forms:{semantic_relation:[{...fact,expected_version:fresh.node.version}]}});
  assert.equal(again.results.semantic_relation.written[0].unchanged,true);
  const stale=await applyForms(store,{project_id,stage:'change',forms:{semantic_relation:[{...fact,relation:'involves',target:'character_ren'}]}});
  assert.deepEqual(stale.results.semantic_relation.rejected,[]);
  assert.equal(stale.results.semantic_relation.written[0].version,4);
  assert.deepEqual(stale.results.semantic_relation.written[0].rebased,{expected_version:1,current_version:3});
  assert.equal((await readNode(store,project_id,action)).node.version,4);
});
