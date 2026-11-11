// story_atom_graph (whole-graph read), the same_as relation and position on spoken_by.
import test from 'node:test';
import assert from 'node:assert/strict';
import {projectWithTimePoints} from '../helpers/project.mjs';
import {startStoryAtom} from '../helpers/sa_server.mjs';
import {submitForm} from '../../service/sa/forms.mjs';
import {submitSemanticForm} from '../../service/sa/node-repair.mjs';
import {validateProject} from '../../service/sa/validator.mjs';
import {createUser} from '../../service/sa/projects.mjs';
import {callTool,TOOLS} from '../../service/sa/tools.mjs';
const at=['time_point_0001','time_point_0002'];
async function fixture() {
  const f=await projectWithTimePoints(2);
  for(const [kind,names] of Object.entries({characters:['Ren'],locations:['Lighthouse','Light house'],dialogue:['They can see us now'],action:['Lights lantern']}))
    await submitForm(f.store,{project_id:f.project_id,kind,entries:names.map(name=>({name,time_points:at}))});
  return f;
}
test('story_atom_graph returns time points, nodes, parents, semantic facts and counts through the store',async()=>{
  const {store,project_id,user}=await fixture();
  const w=await submitSemanticForm(store,{project_id,entries:[{node:'dialogue_they_can_see_us_now',expected_version:1,relation:'spoken_by',target:'character_ren',time_points:at,position:'off_screen'}]});
  assert.equal(w.rejected.length,0);
  const ctx={store};
  assert.equal(TOOLS.find(t=>t.name==='story_atom_graph').annotations.readOnlyHint,true);
  const g=await callTool(ctx,user.id,'story_atom_graph',{project_id});
  assert.deepEqual(g.time_points,[{id:'time_point_0001',order:1,text:'words of moment 1'},{id:'time_point_0002',order:2,text:'words of moment 2'}]);
  assert.equal(g.counts.nodes,5);assert.equal(g.nodes.length,5);
  assert.deepEqual(g.counts.by_kind,{action:1,characters:1,dialogue:1,locations:2});
  assert.deepEqual(g.semantic,[{node:'dialogue_they_can_see_us_now',relation:'spoken_by',target:'character_ren',time_points:at,position:'off_screen'}]);
  assert.equal(g.counts.semantic,1);
  const d=g.nodes.find(n=>n.id==='dialogue_they_can_see_us_now');
  assert.deepEqual([d.kind,d.version,d.time_points],['dialogue',2,at]);
  assert.ok(d.fields&&'level' in d);
  assert.equal(g.counts.born_from,Object.values(g.parents).flat().length);
  assert.match(g.content_text,/2 time points, 5 nodes/);
  assert.equal(Object.keys(g).includes('content_text'),false);
  // another user's project is refused
  const other=await createUser(store,{name:'Other'});
  await assert.rejects(callTool(ctx,other.id,'story_atom_graph',{project_id}));
});
test('story_atom_graph over HTTP: short text content, payload in structuredContent, listed and read-scoped',async()=>{
  const sa=await startStoryAtom();
  try {
    const nik=await sa.signIn('Nik');
    assert.ok((await sa.mcp(null,'tools/list',{})).tools.some(t=>t.name==='story_atom_graph'));
    const start=await sa.call(nik.token,'story_atom_start',{text:Array.from({length:60},(_,i)=>'w'+i).join(' '),name:'Julie'});
    const r=await sa.tool(nik.token,'story_atom_graph',{project_id:start.project_id});
    assert.match(r.content[0].text,new RegExp(`^Graph ${start.project_id}: \\d+ time points, 0 nodes`));
    assert.ok(r.content[0].text.length<300);
    assert.match(r.content[0].text, /mode "brief" or "cards"/, 'the full dump text points a text-only host at the readable modes');
    assert.deepEqual(Object.keys(r.structuredContent).sort(),['counts','nodes','parents','project_id','semantic','time_points']);
  } finally { await sa.close(); }
});
test('same_as between any two nodes is stored; what does not fit is text; nothing is retired',async()=>{
  const {store,project_id}=await fixture();
  const ok=await submitSemanticForm(store,{project_id,entries:[{node:'location_light_house',expected_version:1,relation:'same_as',target:'location_lighthouse',time_points:at}]});
  assert.equal(ok.rejected.length,0);
  const odd=await submitSemanticForm(store,{project_id,entries:[
    {node:'location_lighthouse',expected_version:1,relation:'same_as',target:'character_ren',time_points:at},
    {node:'location_lighthouse',expected_version:1,relation:'same_as',target:'location_lighthouse',time_points:at},
    {node:'character_ren',expected_version:1,relation:'same_as',target:'character_ren',time_points:at},
    {node:'location_lighthouse',expected_version:1,relation:'same_as',target:'location_light_house',time_points:['time_point_9999']},
  ]});
  assert.equal(odd.rejected.length,0);assert.equal(odd.written.length,4);
  assert.ok((await store.get('sa_nodes',{project_id,id:'location_lighthouse'})));
  const g=await callTool({store},(await store.get('sa_projects',{id:project_id})).owner_id,'story_atom_graph',{project_id});
  assert.equal(g.counts.semantic,5);   // every same_as is stored, between any kinds
  assert.ok(g.semantic.every(s=>s.relation==='same_as'));
  const lighthouse=g.nodes.find(n=>n.id==='location_lighthouse');
  assert.match(lighthouse.fields.notes,/time_points: \["time_point_9999"\]/);   // the unknown time point is text on the source
  assert.ok(g.semantic.some(s=>s.node==='location_lighthouse'&&s.target==='location_light_house'&&s.time_points.length===0));
});
test('same_as problem text and position allowed on spoken_by only besides positioned_at',async()=>{
  const {semanticProblems,buildSemanticForm}=await import('../../service/sa/semantics.mjs');
  const graph={nodes:new Map([['a',{id:'a',kind:'props',time_points:['t']}],['b',{id:'b',kind:'locations'}]]),timePoints:new Set(['t'])};
  assert.ok(semanticProblems(graph.nodes.get('a'),{relation:'same_as',target:'b',time_points:['t']},graph).includes('same_as joins two nodes of the same kind'));
  const form=buildSemanticForm(graph);
  assert.ok(form.fields.relation.enum.includes('same_as')&&form.relation_rules.same_as);
  assert.match(form.fields.position.description,/off_screen for spoken_by/);
  const d={id:'d',kind:'dialogue',time_points:['t']},c={id:'c',kind:'characters'};
  const g2={nodes:new Map([['d',d],['c',c]]),timePoints:new Set(['t'])};
  assert.deepEqual(semanticProblems(d,{relation:'spoken_by',target:'c',time_points:['t'],position:'off_screen'},g2),[]);
  assert.equal(semanticProblems(d,{relation:'done_by',target:'c',time_points:['t'],position:'x'},g2).length>0,true);
});
test('refers_to stores a mention-to-target fact structurally at the cited time points',async()=>{
  const {semanticProblems}=await import('../../service/sa/semantics.mjs');
  const f=await projectWithTimePoints(3),{store,project_id}=f;
  const [tp1,tp2,tp3]=['time_point_0001','time_point_0002','time_point_0003'];
  await submitForm(store,{project_id,kind:'characters',entries:[{name:'he',time_points:[tp1,tp2]},{name:'Lin',time_points:[tp1,tp2,tp3]}]});
  const w=await submitSemanticForm(store,{project_id,entries:[{node:'character_he',expected_version:1,relation:'refers_to',target:'character_lin',time_points:[tp1]}]});
  assert.equal(w.rejected.length,0);assert.equal(w.written.length,1);
  const owner=(await store.get('sa_projects',{id:project_id})).owner_id;
  const g=await callTool({store},owner,'story_atom_graph',{project_id});
  assert.deepEqual(g.semantic,[{node:'character_he',relation:'refers_to',target:'character_lin',time_points:[tp1]}]);   // (a) in the graph read
  const he=g.nodes.find(n=>n.id==='character_he');
  assert.deepEqual(he.fields._semantic_relations.map(r=>[r.relation,r.target,r.time_points]),[['refers_to','character_lin',[tp1]]]);   // (b) structural
  assert.doesNotMatch(he.fields.notes||'',/refers_to/);
  const lin=g.nodes.find(n=>n.id==='character_lin');   // (c) the rule accepts it
  const graph={nodes:new Map([[he.id,he],[lin.id,lin]]),timePoints:new Set([tp1,tp2,tp3])};
  assert.deepEqual(semanticProblems(he,{relation:'refers_to',target:'character_lin',time_points:[tp1]},graph),[]);
});
