import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {makeNode} from '../src/core/laya/v2/schema.js';
import {investigateIdentity,investigateSpeechJoin,scoreBeatLevel} from '../src/core/laya/v2/investigators.js';
import {createDecisionClient} from '../src/core/laya/v2/decisions.js';
const text='Ben Waters enters the bar. His father, Mr. Waters, remains outside. Ben says hello. Julie says goodbye.';
const source={project_id:'p',id:'s',revision:'1',text};
const words=[...text.matchAll(/\S+/g)];
const index={source_sha256:createHash('sha256').update(text).digest('hex'),tokens:words.map((m,i)=>({id:i,start:m.index,end:m.index+m[0].length}))};
const char=(id,label)=>makeNode('characters',id,{canonical_name:label,time_points:['T1']});
const graph={project_id:'p',revision:7,nodes:[char('ben','Ben Waters'),char('father','Mr. Waters')]};
const obs={id:'obs1',node_type:'characters',token_start:0,token_end:2,text:'Ben Waters',source_id:'s',source_revision:'1'};

test('identity specialist uses exact source scope and versioned existing candidates only',async()=>{
 const seen=[];
 const r=await investigateIdentity({observation:obs,candidates:graph.nodes,source,index,graph,decide:async(req)=>{seen.push(req);return {same_identity:{noul:req.state.candidate.id==='ben'?.94:.05}};}});
 assert.equal(r.proposals.length,2);assert.equal(r.proposals[0].decision.proposed,'yes');assert.equal(r.proposals[1].decision.proposed,'no');
 assert.equal(r.proposals[0].graph_revision,7);assert.equal(r.proposals[0].canonical_write_eligible,false);
 assert.ok(seen.every(x=>x.state.source.includes('His father')));
 await assert.rejects(investigateIdentity({observation:obs,candidates:[char('invented','Other')],source,index,graph,decide:async()=>{throw Error('must not call')}}),/IDENTITY_CANDIDATE_NOT_IN_SNAPSHOT/);
});

test('speech specialist returns uncertain decisions and refuses words from another source revision',async()=>{
 const f=(a,b)=>({node_type:'dialogue',source_id:'s',source_revision:'1',token_start:a,token_end:b,text:text.slice(index.tokens[a].start,index.tokens[b-1].end)});
 const from=f(12,14),to=f(14,17);
 const result=await investigateSpeechJoin({source,index,from,to,decide:async()=>({same_line:{noul:.5}})});
 assert.equal(result.same_utterance,null);assert.equal(result.canonical_write_eligible,false);
 await assert.rejects(investigateSpeechJoin({source,index,from,to:{...to,source_revision:'2'},decide:async()=>({})}),/SPEECH_JOIN_SCOPE_INVALID/);
 await assert.rejects(investigateSpeechJoin({source,index,from:{...from,text:'invented'},to,decide:async()=>({})}),/SPEECH_JOIN_TEXT_MISMATCH/);
});

test('score-mode ordinal is explicitly converted to 0..1; missing evidence remains null',async()=>{
 const req=[];const decide=async r=>{req.push(r);return {continuity:{score:3.2}};};
 const got=await scoreBeatLevel({level:'L6',before:'walks',after:'keeps walking',decide});
 assert.equal(got.score,.8);assert.equal(got.calibrated,false);assert.equal(req[0].questions.continuity.criteria.length,5);
 const unknown=await scoreBeatLevel({level:'L5',before:null,after:'want',decide});assert.equal(unknown.score,null);assert.equal(req.length,1);
});

test('provider retry records failure and respects advertised wait without logging credentials',async()=>{
 const receipts=[],sleeps=[];let calls=0;
 const client=createDecisionClient({apiKey:'fixture-not-a-secret',minIntervalMs:0,sleep:async ms=>sleeps.push(ms),onAttempt:r=>receipts.push(r),fetchImpl:async()=>{
  if(calls++===0)return {ok:false,status:429,headers:{get:name=>name==='retry-after'?'2':name==='ratelimit'?'requests;r=0;t=2':null}};
  return {ok:true,status:200,headers:{get:()=>null},json:async()=>({answers:{yes:{noul:.9}},usage:{input_tokens:99}})};
 }});
 const x=await client.decide({state:'data',questions:{yes:{type:'noul',instructions:'yes?'}},max_len:1024});
 assert.equal(x.yes.noul,.9);assert.ok(sleeps.includes(2000));assert.equal(receipts[0].status,429);assert.equal(receipts[1].status,200);
 assert.ok(!JSON.stringify(receipts).includes('fixture-not-a-secret'));
});


test('identity source revision and candidate content cannot be substituted under matching IDs',async()=>{
 const args={source,index,graph,candidates:graph.nodes,decide:async()=>({same_identity:{noul:.5}})};
 await assert.rejects(investigateIdentity({...args,observation:{...obs,source_revision:'foreign'}}),/IDENTITY_SOURCE_MISMATCH/);
 await assert.rejects(investigateIdentity({...args,observation:{...obs,text:'another person'}}),/IDENTITY_TEXT_MISMATCH/);
 await assert.rejects(investigateIdentity({...args,observation:obs,candidates:[{...graph.nodes[0],canonical_name:'Substituted entity'}]}),/IDENTITY_CANDIDATE_NOT_IN_SNAPSHOT/);
});

test('changing an adapter revision rejects old derived checkpoint results instead of silently replaying them',async()=>{
 const {mkdtempSync,rmSync}=await import('node:fs');const {tmpdir}=await import('node:os');const {join}=await import('node:path');
 const {runPregraph}=await import('../src/core/laya/v2/pipeline.js');const {ResearchJournal}=await import('../src/core/laya/v2/journal.js');
 const directory=mkdtempSync(join(tmpdir(),'sa-v2-producer-'));
 const fullIndex={...index,tokenizer_id:'test-fixture',tokenizer_revision:'1',tokenizer_sha256:'fixture',slice_token_costs:[index.tokens.length]};
 const journal=new ResearchJournal(directory,{run_id:'test',project_id:'p',source_sha256:index.source_sha256,config_sha256:'mock-config'});
 const adapterRevisions={recognizer:'1',investigator:'1',beat:'1',semantic:'none'};
 const args={source,index:fullIndex,journal,adapterRevisions,
  decide:async({questions})=>Object.fromEntries(Object.entries(questions).map(([k,q])=>[k,q.type==='noul'?{noul:.5}:{choice:'unresolved',probabilities:{unresolved:1}}])),
  recognizer:async()=>[],getGraph:async()=>graph,investigate:async()=>({proposals:[],unresolved_ids:[],acknowledged_ids:[]}),compareNeighbors:async()=>({scores:{}})};
 try{
  await runPregraph(args);
  await assert.rejects(runPregraph({...args,adapterRevisions:{...adapterRevisions,recognizer:'2'}}),/IDEMPOTENCY_INPUT_CONFLICT/);
  await assert.rejects(runPregraph({...args,adapterRevisions:null}),/ADAPTER_REVISIONS_REQUIRED/);
 }finally{rmSync(directory,{recursive:true,force:true});}
});
