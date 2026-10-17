import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync,readFileSync,writeFileSync,readdirSync,unlinkSync} from 'node:fs';
import {tmpdir} from 'node:os';import {join} from 'node:path';
import {SPECIFICATION,TYPES,PAYLOADS,ALL_TYPES,CONFIG,A2_TYPES,makeNode,validateNode,auditSpecification,digest,clone} from '../src/core/laya/v2/schema.js';
import {createExposure,scheduleCheckpoints,microContext,sourceWindow,verifyObservation} from '../src/core/laya/v2/exposure.js';
import {validateGraph,ripple,proposeEdit,proposeIdentityMerge,resolveCueToGraph} from '../src/core/laya/v2/graph.js';
import {continuityScore,coalesceBeats,progressionMetrics,recurringMotifCandidates,spatialTimeline,applyCustodyTransfers,compileSpatialBridge} from '../src/core/laya/v2/dynamics.js';
import {ResearchJournal,ResearchGraphStore} from '../src/core/laya/v2/journal.js';
import {densityMode,trailerLane,packContext,mediaGate} from '../src/core/laya/v2/lenses.js';
import {microQuestions,macroQuestions,createDecisionClient,interpretNoul,validateAnswers} from '../src/core/laya/v2/decisions.js';
import {reconstructLines,attributeLines} from '../src/core/laya/v2/dialogue.js';
import {runPregraph} from '../src/core/laya/v2/pipeline.js';

// Deterministic test tokenizer. Live tests MUST use the pinned tokenizer index.
function fixture(n=53,text=null){
 const source={project_id:'test-project',id:'source',revision:'r1',text:text??Array.from({length:n},(_,i)=>'w'+i).join(' ')};
 const tokens=[...source.text.matchAll(/\S+/g)].map((m,i)=>({id:i,start:m.index,end:m.index+m[0].length}));
 const index={source_sha256:digest(source.text),tokenizer_id:'test-only-word-tokenizer',tokenizer_revision:'fixture-v1',tokenizer_sha256:digest('fixture-tokenizer'),tokens,
  slice_token_costs:Array.from({length:Math.ceil(tokens.length/25)},(_,i)=>Math.min(25,tokens.length-i*25))};
 return {source,index,exposure:createExposure(source,index)};
}
function example(d){
 if(d===null)return null;
 if(d==='string')return 'fixture';if(d==='number'||d==='integer')return 1;if(d==='boolean')return false;if(d==='object')return {};
 if(Array.isArray(d))return [];if(d.enum)return d.enum[0];if('literal'in d)return d.literal;
 if(d.union)return example(d.union[0]);if(d.number)return .5;
 return Object.fromEntries(Object.entries(d).map(([k,v])=>[k,example(v)]));
}
function timeRoot(){return makeNode('time','time',{payload:{slices:[{id:'T1',token_start:0,token_end:1,warmup_start:0,cooldown_end:1,raw_text:'test'}],
 beats:[{id:'B1',time_points:['T1'],continuity_score:1,story_time_id:null}]}});}
function graph(nodes,revision=1){return {project_id:'test-project',revision,nodes:[timeRoot(),...nodes]};}
function node(type,id,payload={},deps=['time']){return makeNode(type,id,{payload,time_points:['T1'],beats:['B1'],depends_on:deps,canonical_name:id});}

for(const type of ALL_TYPES)test(`v2 exact envelope/payload accepts listed ${TYPES[type].number}: ${type}`,()=>{
 const n=makeNode(type,'node_'+type,{payload:example(PAYLOADS[type])});assert.equal(validateNode(n).node_type,type);
 assert.throws(()=>validateNode({...clone(n),level:'BAD'}));
 assert.throws(()=>validateNode({...clone(n),payload:{...clone(n.payload),invented_field:'bad'}}),/INVALID_PAYLOAD/);
});
test('the exact authoritative Markdown snapshot matches the generated registry hash',()=>{
 const text=readFileSync(new URL('../docs/specifications/story-atom-master-specification-v2.authoritative.md',import.meta.url),'utf8');
 assert.equal(digest(text),SPECIFICATION.source_sha256);
 assert.equal(ALL_TYPES.length,39);assert.equal(SPECIFICATION.declared_type_count,35);assert.equal(A2_TYPES.length,7);
 assert.equal(CONFIG.coreTokens,25);assert.equal(CONFIG.warmupTokens,10);assert.equal(CONFIG.cooldownTokens,10);
 assert.equal(CONFIG.horizontalCombinedTokens,750);assert.equal(CONFIG.macroSourceTokens,1000);
});
test('spec contradictions are surfaced, not silently repaired',()=>{
 const a=auditSpecification();assert.equal(a.fully_consistent,false);
 assert.deepEqual(a.by_level,{L1:4,L2:6,L3:5,L4:6,L5:9,L6:9});
 assert.ok(a.issues.some(i=>i.code==='DEPENDENCY_CYCLE'&&i.path.includes('motifs')&&i.path.includes('color')));
 assert.ok(a.issues.some(i=>i.code==='NOT_STRICTLY_DOWNWARD'&&i.from==='space'&&i.to==='time'));
});
test('legacy singular kinds and invalid ladders cannot silently enter v2',()=>{
 assert.throws(()=>makeNode('character','old'),/UNKNOWN_NODE_TYPE/);
 assert.throws(()=>makeNode('dialogue','d',{payload:{ladder_stage:'dialogue',speaker_character_id:null}}),/DIALOGUE_REQUIRES_SPEAKER/);
 assert.throws(()=>makeNode('dialogue','d',{payload:{ladder_stage:'sentence'}}),/INVALID_PAYLOAD/);
});

for(const count of [0,1,24,25,26,53,375,376,750,1001])test(`uniform 25-token exposure and 10+10 overfill preserve ${count} tokens`,()=>{
 const {source,index,exposure}=fixture(count);assert.equal(exposure.slices.length,Math.ceil(count/25));
 let position=0;for(const s of exposure.slices){assert.equal(s.token_start,position);assert.equal(s.token_end,Math.min(position+25,count));
 assert.equal(s.warmup_start,Math.max(0,position-10));assert.equal(s.cooldown_end,Math.min(count,s.token_end+10));
 assert.equal(s.raw_text,source.text.slice(index.tokens[s.token_start].start,index.tokens[s.token_end-1].end));position=s.token_end;}
 assert.equal(position,count);assert.equal(createExposure(source,index).fingerprint,exposure.fingerprint);
});
test('combined clock triggers at source plus emitted slices, not 750 source words',()=>{
 const {source,index,exposure}=fixture(1001),events=scheduleCheckpoints(exposure,index);
 assert.equal(events.find(e=>e.id==='B@750').through_token,375);assert.equal(events.find(e=>e.id==='B@1500').through_token,750);
 assert.equal(events.find(e=>e.id==='C@1000').through_token,1000);assert.equal(events.at(-1).through_token,1001);
 assert.throws(()=>scheduleCheckpoints(exposure,{...index,slice_token_costs:null}),/EXACT_SLICE_COSTS_REQUIRED/);
});
test('source/tokenizer changes invalidate run identity; no overlap evidence leakage',()=>{
 const {source,index,exposure}=fixture(100),s=exposure.slices[1],ctx=microContext(source,index,s);
 assert.equal(ctx.target,s.raw_text);assert.ok(ctx.before&&ctx.after);
 assert.throws(()=>createExposure({...source,text:source.text+' changed'},index),/TOKEN_SOURCE_MISMATCH/);
 assert.notEqual(createExposure({...source,revision:'r2'},index).fingerprint,exposure.fingerprint);
 const o={id:'o',node_type:'props',source_id:source.id,source_revision:source.revision,point_id:s.id,token_start:15,token_end:16,text:'w15'};
 assert.throws(()=>verifyObservation(o,source,index,exposure),/OBSERVATION_OUTSIDE_CORE/);
});
test('context preserves complete requested evidence and never silently truncates',()=>{
 const {source,index}=fixture(1000),w=sourceWindow(source,index,400,420,250);
 assert.equal(w.token_end-w.token_start,250);assert.equal(w.evidence.text,source.text.slice(index.tokens[400].start,index.tokens[419].end));
 assert.throws(()=>sourceWindow(source,index,0,300,250),/WINDOW_CANNOT_CONTAIN_EVIDENCE/);
});

test('beat weights and threshold exactly match v2; missing values do not become perfect matches',()=>{
 assert.deepEqual(CONFIG.weights,{L6:.40,L5:.22,L4:.20,L3:.10,L2:.05,L1:.03});
 assert.equal(continuityScore({L6:1,L5:1,L4:1,L3:0,L2:0,L1:0}).decision,'merge');
 assert.equal(continuityScore({L6:0,L5:0,L4:0,L3:0,L2:0,L1:0}).decision,'split');
 assert.equal(continuityScore({}).decision,'unresolved');
 assert.equal(continuityScore({L6:1,L5:1,L4:1,L3:1,L2:1,L1:1},{hardBoundary:true}).decision,'split');
 assert.throws(()=>continuityScore({L6:NaN}),/INVALID_CONTINUITY_SCORE/);
});
test('beat membership, temporal lane break and original point IDs survive',()=>{
 const {exposure}=fixture(80),s=exposure.slices,scores=Object.fromEntries(Object.keys(CONFIG.weights).map(k=>[k,1]));
 const pairs=s.slice(1).map((p,i)=>({from:s[i].id,to:p.id,scores}));
 const b=coalesceBeats(s,pairs,{laneByPoint:{T3:'flashback',T4:'flashback'}});
 assert.deepEqual(b.beats.map(x=>x.time_points),[['T1','T2'],['T3','T4']]);assert.equal(s[2].id,'T3');
});
test('progression handles no dialogue without Infinity; recurring evidence requires three different beats',()=>{
 const {exposure}=fixture(75);const beats=exposure.slices.map((s,i)=>({id:'B'+(i+1),time_points:[s.id]}));
 const obs=beats.map((b,i)=>({node_type:'props',text:'key',point_id:b.time_points[0],token_start:i*25,token_end:i*25+1}));
 assert.equal(recurringMotifCandidates(obs,beats).length,1);assert.equal(recurringMotifCandidates([...obs.slice(0,2),obs[0]],beats).length,0);
 const m=progressionMetrics(exposure.slices,beats,[]);assert.equal(m.action_to_dialogue_ratio,null);assert.ok(m.pending.length);
});

test('spatial inertia carries forward evidence, MOVE stops it, arrival restores it, EXIT clears it',()=>{
 const {exposure}=fixture(125);const events=[
 {id:'e1',point_id:'T1',entity_id:'a',relation:'AT_ANCHOR',zone_id:'counter',evidence:['source:T1']},
 {id:'e2',point_id:'T3',entity_id:'a',relation:'MOVE_TOWARD',zone_id:'door',evidence:['source:T3']},
 {id:'e3',point_id:'T4',entity_id:'a',relation:'ENTER',zone_id:'door',evidence:['source:T4']},
 {id:'e4',point_id:'T5',entity_id:'a',relation:'EXIT',zone_id:null,evidence:['source:T5']}];
 const r=spatialTimeline(exposure.slices,events,{zones:[{id:'counter'},{id:'door'}]});
 assert.equal(r.snapshots[0].occupants[0].isInferredByInertia,false);assert.equal(r.snapshots[1].occupants[0].isInferredByInertia,true);
 assert.ok(r.issues.some(x=>x.code==='SPATIAL_EVIDENCE_POINTER'&&x.point_id==='T2'&&x.evidence_point==='T1'));assert.ok('beatId' in r.snapshots[1]);assert.ok('activeLocationId' in r.snapshots[1]);assert.equal(r.snapshots[2].occupants.length,0);
 assert.equal(r.snapshots[3].occupants[0].currentZoneId,'door');assert.equal(r.snapshots[4].occupants.length,0);
});
test('spatial lanes do not borrow future/other-lane positions or invent unknown zones',()=>{
 const {exposure}=fixture(75),events=[{id:'e',point_id:'T1',entity_id:'a',relation:'AT_ANCHOR',zone_id:'room',evidence:['T1']}];
 const r=spatialTimeline(exposure.slices,events,{zones:[{id:'room'}],laneByPoint:{T2:'flashback'}});
 assert.equal(r.snapshots[1].occupants.length,0);assert.equal(r.snapshots[2].occupants[0].currentZoneId,'room');
 assert.throws(()=>spatialTimeline(exposure.slices,events,{zones:[]}),/SPATIAL_ZONE_UNKNOWN/);
});
test('one prop cannot be transferred twice from a stale holder',()=>{
 const a={prop_id:'key',beat_id:'B1',expected_holder_id:'Ben',holder_id:'Julie'};
 const b={prop_id:'key',beat_id:'B2',expected_holder_id:'Ben',holder_id:'Milo'};
 assert.equal(applyCustodyTransfers({key:'Ben'},[a]).owners.key,'Julie');assert.throws(()=>applyCustodyTransfers({key:'Ben'},[a,b]),/CUSTODY_CONFLICT/);
});
test('spatial bridge preserves symbolic anchors and flags native compiler/metric gaps',()=>{
 const s=makeNode('space','space',{payload:{ground_plane_rule:{road_flush_px:1,water_flush_px:0,road_geometry:'right_angle_or_wide_spline'},topology_graph:{zones:[{id:'room'}],portals:[]}}});
 const result=compileSpatialBridge({space:s,locations:[],timeline:{snapshots:[],actions:[]},beats:[]});
 assert.equal(result.status,'compiler_input_only');assert.equal(result.native_stage_dsl_verified,false);assert.equal(result.stage_input.topology_graph.zones[0].id,'room');
 assert.throws(()=>compileSpatialBridge({space:{...clone(s),payload:{...clone(s.payload),ground_plane_rule:{road_flush_px:2}}},locations:[],timeline:{snapshots:[],actions:[]},beats:[]}),/GROUND_RULE_CONFLICT/);
});

test('graph validation refuses orphans, dangling times and non-downward pointers',()=>{
 const c=node('characters','Ben');assert.equal(validateGraph(graph([c])).nodes.length,2);
 assert.throws(()=>validateGraph(graph([{...clone(c),depends_on:[]}])),/ORPHAN_NODE/);
 assert.throws(()=>validateGraph(graph([{...clone(c),time_points:['T99']}])),/DANGLING_TIME_POINT/);
 assert.throws(()=>validateGraph(graph([c,node('characters','Julie',{},['Ben'])])),/DEPENDENCY_NOT_LOWER/);
});
test('sparse bridge is explicit, not silent adaptation, and valid six-node mode is recognized',()=>{
 const genre=makeNode('genre','genre'),theme=makeNode('theme','theme'),tone=node('tone','tone',{},['genre','theme']),c=node('characters','Ben'),move=node('movement','move',{},['Ben']);
 const g=graph([genre,theme,tone,c,move]);assert.equal(densityMode(g).minimum_seed_available,true);assert.equal(densityMode(g).active_type_count,6);
 const bad=node('movement','other',{},['theme']);assert.throws(()=>validateGraph(graph([theme,bad])),/UNDECLARED_INHERITANCE/);
 assert.doesNotThrow(()=>validateGraph(graph([theme,bad]),{sparseBridges:[{child_id:'other',parent_id:'theme',omitted_types:['goals']}]}));
});
test('motif/color dependency cycle remains a real failing contract even under declared-table policy',()=>{
 const motif=node('motifs','m',{},['c']),color=node('color','c',{},['m']);
 assert.throws(()=>validateGraph(graph([motif,color]),{dependencyPolicy:'declared_table'}),/GRAPH_DEPENDENCY_CYCLE/);
});
test('propose/check revision flow flags only reverse dependents and requires principle verification',()=>{
 const c=node('characters','Ben'),movement=node('movement','move',{},['Ben']),other=node('characters','Julie');const g=graph([c,movement,other]);
 const next={...clone(c),summary:'New user-authorized detail',meta:{...clone(c.meta),revision:2}};
 assert.deepEqual(ripple(g,['Ben']),['move']);
 const p=proposeEdit(g,{project_id:g.project_id,expected_revision:1,changes:[next],principleCheck:()=>true});
 assert.equal(p.graph.nodes.find(n=>n.id==='move').meta.ripple_dirty,true);assert.equal(p.graph.nodes.find(n=>n.id==='Julie').meta.ripple_dirty,false);
 assert.throws(()=>proposeEdit(g,{project_id:g.project_id,expected_revision:0,changes:[next],principleCheck:()=>true}),/REVISION_CONFLICT/);
 assert.throws(()=>proposeEdit(g,{project_id:g.project_id,expected_revision:1,changes:[next],principleCheck:()=>null}),/PRINCIPLES_NOT_VERIFIED/);
 assert.equal(g.revision,1);
});
test('coalescence preserves aliases, children and history without replacing prose; occurrences cannot merge',()=>{
 const a=node('characters','Ben'),b=node('characters','MrWaters'),speech=node('dialogue','d',{ladder_stage:'dialogue',speaker_character_id:'MrWaters',verbatim_text:'MrWaters remains these exact words.'},['MrWaters']);
 const g=graph([a,b,speech]);const p=proposeIdentityMerge(g,{project_id:g.project_id,expected_revision:1,from_id:'MrWaters',to_id:'Ben',decision:'same_identity',evidence:['source quote']});
 assert.equal(p.after.nodes.find(n=>n.id==='d').payload.speaker_character_id,'Ben');assert.equal(p.after.nodes.find(n=>n.id==='d').payload.verbatim_text,'MrWaters remains these exact words.');
 assert.ok(p.after.nodes.find(n=>n.id==='Ben').aliases.includes('MrWaters'));assert.deepEqual(p.undo.restore,g);assert.equal(g.nodes.length,4);
 assert.throws(()=>proposeIdentityMerge(graph([speech,{...clone(speech),id:'d2'}]),{project_id:g.project_id,expected_revision:1,from_id:'d',to_id:'d2',decision:'same_identity',evidence:['same words']}),/OCCURRENCES_ARE_NOT_IDENTITIES/);
});
test('ambiguous equal aliases remain unresolved',()=>{
 const a={...clone(node('characters','Ben')),aliases:['Waters']},b={...clone(node('characters','Father')),aliases:['Waters']};
 assert.equal(resolveCueToGraph(graph([a,b]),'Waters').status,'ambiguous');assert.equal(resolveCueToGraph(graph([a,b]),'Ben').character_id,'Ben');
});

test('research journal resumes identical requests and rejects source/config/input confusion',async()=>{
 const dir=mkdtempSync(join(tmpdir(),'sa-v2-'));try{
  const identity={run_id:'r',project_id:'p',source_sha256:'s',config_sha256:'c'};const j=new ResearchJournal(dir,identity);let calls=0;
  const a=await j.once('a',{input:1},async()=>({value:++calls}));const reopened=new ResearchJournal(dir,identity);
  assert.deepEqual(await reopened.once('a',{input:1},async()=>({value:++calls})),a);assert.equal(calls,1);
  assert.throws(()=>reopened.get('a',{input:2}),/IDEMPOTENCY_INPUT_CONFLICT/);
  assert.throws(()=>new ResearchJournal(dir,{...identity,project_id:'other'}),/JOURNAL_SCOPE_CONFLICT/);
 }finally{rmSync(dir,{recursive:true,force:true});}
});
test('isolated persistence proves CAS, retry idempotency, restart, corrupt-read rejection and head/receipt crash recovery',()=>{
 const dir=mkdtempSync(join(tmpdir(),'sa-v2-store-'));try{
  const s=new ResearchGraphStore(dir,'test-project'),g=graph([],1);
  const args={project_id:g.project_id,expected_revision:0,idempotency_key:'write1',graph:g};const receipt=s.commit(args);
  assert.deepEqual(s.commit(args),receipt);assert.deepEqual(new ResearchGraphStore(dir,'test-project').read(),g);
  assert.throws(()=>s.commit({...args,idempotency_key:'stale'}),/REVISION_CONFLICT/);
  const receiptFile=readdirSync(dir).find(f=>f.startsWith('request-'));unlinkSync(join(dir,receiptFile));assert.deepEqual(s.commit(args),receipt);
  writeFileSync(join(dir,'orphan.tmp'),'interrupted write');assert.deepEqual(s.read(),g);
  const head=JSON.parse(readFileSync(join(dir,'head.json'),'utf8'));writeFileSync(join(dir,head.snapshot),'{}');assert.throws(()=>s.read());
 }finally{rmSync(dir,{recursive:true,force:true});}
});

test('spoilers cannot leak through dialogue dependents; insufficient budgets split without truncation',()=>{
 const info=node('information','secret',{secret_or_fact:'hidden truth',holder_ledger:[{beat_id:'B1',known_by_character_ids:['Ben'],viewer_knows:false}]},['time']);
 const speech=node('dialogue','revealer',{ladder_stage:'line',speaker_character_id:null,verbatim_text:'hidden truth'},['secret']);
 const safe=node('characters','safe');const g=graph([info,speech,safe]);
 const p=packContext(g,{lens:'trailer',target_ids:['safe','revealer'],viewer:'audience',knowledge_beat_id:'B1',countTokens:s=>Math.ceil(s.length/4),maxTokens:10000});
 assert.equal(p.status,'ready');assert.ok(!JSON.stringify(p).includes('hidden truth'));assert.ok(!p.payload.hot.some(n=>n.id==='revealer'));
 assert.equal(packContext(g,{lens:'lucid_lines',target_ids:['safe'],countTokens:s=>s.length,maxTokens:1}).status,'split_required');
});
test('a trailer is a view of existing beats, and media gates require target expressions and approval',()=>{
 const g=graph([]);const before=clone(g);assert.deepEqual(trailerLane(g,{id:'cut',beat_ids:['B1']}).beat_ids,['B1']);assert.deepEqual(g,before);
 assert.throws(()=>trailerLane(g,{id:'cut',beat_ids:['B1'],blockedBeatIds:['B1']}),/TRAILER_SPOILER_BLOCK/);
 const r=mediaGate(g,{lens:'morpheus_wire',beat_ids:['B1'],declared_types:[],approved_wave:null,principles_verified:false,graph_revision:0});
 assert.equal(r.allowed,false);assert.equal(r.dispatch_performed,false);assert.ok(r.failures.includes('STALE_GRAPH_REVISION'));
 assert.deepEqual(r.waves,['base_and_state_references','cover_art','director_boards','video_dsl_audio']);
});

test('decision contracts cover all 5+7+8 micro heads and bounded macro enums',()=>{
 assert.equal(Object.keys(microQuestions()).length,20);assert.equal(Object.keys(macroQuestions()).length,8);
 assert.throws(()=>validateAnswers({x:{noul:1.1}},{x:{type:'noul'}}),/NOUL_OUT_OF_RANGE/);
 assert.throws(()=>validateAnswers({x:{choice:'invented',probabilities:{invented:1}}},{x:{type:'choice',criteria:{valid:'yes'}}}),/CHOICE_OUTSIDE_ENUM/);
 assert.equal(interpretNoul(.5).proposed,'null');assert.equal(interpretNoul(.99).canonical_write_eligible,false);
});
test('provider mock proves explicit max_len, no truncation, safe retry and token accounting',async()=>{
 let count=0;const requests=[];
 const fetchImpl=async(url,options)=>{requests.push(JSON.parse(options.body));assert.equal(url,'https://api.inference.boundless.network/v1/systemone');
  if(count++===0)return {ok:false,status:429,headers:{get:()=> '0'}};
  return {ok:true,status:200,headers:{get:()=> 'request-fixture'},json:async()=>({model:'convaiinnovations/laya',answers:{x:{noul:.9}},usage:{input_tokens:77,output_tokens:0}})};};
 const c=createDecisionClient({apiKey:'unit-test-not-a-secret',fetchImpl,sleep:async()=>{}});
 assert.equal((await c.decide({state:'test',questions:{x:{type:'noul',instructions:'x?'}},max_len:2048})).x.noul,.9);
 assert.equal(requests[0].max_len,2048);assert.equal(c.statistics.attempts,2);assert.equal(c.statistics.input_tokens,77);
 const fail=createDecisionClient({apiKey:'fixture',fetchImpl:async()=>({ok:false,status:422}),sleep:async()=>{}});
 await assert.rejects(fail.decide({state:'long',questions:{x:{type:'noul',instructions:'x'}}}),/BOUNDLESS_HTTP_422/);assert.equal(fail.statistics.attempts,1);
});

test('dialogue fragments become exact lines; repeated words at another time do not coalesce',async()=>{
 const {source,index,exposure}=fixture(80);const f=(id,start,end)=>({id,point_id:'T'+(Math.floor(start/25)+1),source_id:source.id,source_revision:source.revision,token_start:start,token_end:end});
 const r=await reconstructLines({source,index,exposure,utterances:[f('u1',24,25),f('u2',25,27),f('u3',70,72)],judge:async()=>({same_utterance:true,evidence:['contiguous source']})});
 assert.equal(r.lines.length,2);assert.deepEqual(r.lines[0].time_points,['T1','T2']);assert.equal(r.lines[0].verbatim_text,'w24 w25 w26');assert.equal(r.lines[0].speaker_character_id,null);
});
test('speaker checks are one per present character, never a forced winner',async()=>{
 const {source,index}=fixture(80);const line={id:'l',source_id:source.id,source_revision:source.revision,token_start:1,token_end:3,time_points:['T1'],verbatim_text:'w1 w2',ladder_stage:'line'};
 let calls=[];const g=graph([node('characters','Ben'),node('characters','Julie')]);
 const r=await attributeLines({source,index,lines:[line],getGraph:async()=>g,judgeSpeaker:async({character})=>{calls.push(character.id);return{said_it:null};}});
 assert.deepEqual(calls,['Ben','Julie']);assert.equal(r[0].status,'floating_line');
 const a=await attributeLines({source,index,lines:[line],getGraph:async()=>g,judgeSpeaker:async()=>({said_it:true})});assert.equal(a[0].status,'ambiguous_speakers');
});

test('four-tier runtime processes every pending observation at source+slices checkpoints and survives restart',async()=>{
 const {source,index}=fixture(1001),dir=mkdtempSync(join(tmpdir(),'sa-v2-run-'));let modelCalls=0;const processed=new Set();
 const decide=async({questions})=>{modelCalls++;return Object.fromEntries(Object.entries(questions).map(([key,q])=>[key,q.type==='noul'?{noul:.5}:{choice:'unresolved',probabilities:{unresolved:1}}]));};
 const makeJournal=()=>new ResearchJournal(dir,{run_id:'run',project_id:source.project_id,source_sha256:index.source_sha256,config_sha256:digest(CONFIG)});
 const args={source,index,decide,adapterRevisions:{recognizer:'fixture-1',investigator:'fixture-1',beat:'fixture-1',semantic:'none'},getGraph:async()=>graph([],1),recognizer:async({slice})=>[{
   id:'o'+slice.id,node_type:'props',source_id:source.id,source_revision:source.revision,point_id:slice.id,
   token_start:slice.token_start,token_end:slice.token_start+1,text:source.text.slice(index.tokens[slice.token_start].start,index.tokens[slice.token_start].end)}],
   investigate:async({evidence,event})=>{evidence.forEach(e=>processed.add(e.observation.id));return {proposals:[],unresolved_ids:[],acknowledged_ids:evidence.map(e=>e.observation.id)};},
   compareNeighbors:async()=>({scores:{}})};
 try{
  const r=await runPregraph({...args,journal:makeJournal()});assert.equal(r.exposure.slices.length,41);assert.equal(r.flags.length,41);assert.equal(processed.size,41);
  assert.equal(r.investigations[0].event.through_token,375);assert.equal(r.investigations[0].evidence_count,15);
  assert.equal(r.observations.length,41);assert.equal(r.unresolved_observations.length,0);assert.equal(r.canonical_writes,0);assert.equal(r.semantic.status,'awaiting_host_llm');
  const first=modelCalls;const again=await runPregraph({...args,journal:makeJournal()});assert.deepEqual(again,r);assert.ok(modelCalls-first<=2,'Only macro calls were not journaled by this fixture adapter');
 }finally{rmSync(dir,{recursive:true,force:true});}
});

test('viewer masking also removes hidden text from the Time root, not just information nodes',()=>{
 const t=clone(timeRoot());t.payload.slices[0].raw_text='SECRET REVEAL';
 const g={project_id:'test-project',revision:1,nodes:[t,node('characters','Ben')]};
 const before=clone(g);const p=packContext(g,{lens:'trailer',target_ids:['Ben'],viewer:'audience',knowledge_beat_id:'B1',countTokens:s=>s.length,maxTokens:10000});
 assert.ok(!JSON.stringify(p).includes('SECRET REVEAL'));assert.deepEqual(g,before);assert.equal(p.payload.read_only_context_view,true);
});
test('re-attribution refuses substituted words and foreign source revisions',async()=>{
 const {source,index}=fixture(20),g=graph([node('characters','Ben')]);const args={source,index,getGraph:async()=>g,judgeSpeaker:async()=>({said_it:true})};
 const line={id:'line',source_id:source.id,source_revision:source.revision,token_start:0,token_end:1,time_points:['T1'],verbatim_text:'invented'};
 await assert.rejects(attributeLines({...args,lines:[line]}),/LINE_NOT_VERBATIM/);
 await assert.rejects(attributeLines({...args,lines:[{...line,source_revision:'different'}]}),/ATTRIBUTION_SOURCE_MISMATCH/);
});

test('MCP cannot be enabled by mistaking green mocks for concept validation',async()=>{
 const {readinessGate,prepareMcpIntegration}=await import('../src/core/laya/v2/promotion.js');
 const evidence={specification_sha256:SPECIFICATION.source_sha256,contracts_passed:true,live_pregraph_accuracy_passed:true,
 host_semantic_roundtrip_passed:true,canonical_graph_roundtrip_passed:true,recovery_passed:true,native_spatial_compiler_passed:true};
 assert.equal(readinessGate(evidence).ready,false);assert.equal(prepareMcpIntegration({}).registered,false);
 assert.throws(()=>prepareMcpIntegration({enabled:true,validation:evidence,canonicalWriter:()=>{}}),/MCP_PROMOTION_BLOCKED/);
});
