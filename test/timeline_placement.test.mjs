import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { readFile,readdir } from 'node:fs/promises';
import { setTimeout as delay } from 'node:timers/promises';
import { buildTimelineOrder,issueTimelinePlacement,compileTimelinePlacement,createTimelineStorage } from '../service/timeline_placement.mjs';

const ids=Array.from({length:7},(_,index)=>'time_point_'+String(index+1).padStart(4,'0'));
const source=ids.slice(4);
const build=placements=>buildTimelineOrder({expected_time_point_order:ids,source_time_point_ids:source,placements});
test('zero/one placements and end preserve stable IDs',()=>{
 assert.deepEqual(build([]),ids);
 assert.deepEqual(build([{time_point_id:ids[4],before:ids[1]}]),[ids[0],ids[4],ids[1],ids[2],ids[3],ids[5],ids[6]]);
 assert.deepEqual(build([{time_point_id:ids[4]}]),[...ids.slice(0,4),ids[5],ids[6],ids[4]]);
});
test('nonadjacent anchors and same-anchor groups preserve source order, independent of input row order',()=>{
 assert.deepEqual(build([{time_point_id:ids[6],after:ids[1]},{time_point_id:ids[4],after:ids[1]},{time_point_id:ids[5],before:ids[3]}]),[ids[0],ids[1],ids[4],ids[6],ids[2],ids[5],ids[3]]);
 assert.deepEqual(build([{time_point_id:ids[6],before:ids[1]},{time_point_id:ids[5],before:ids[1]},{time_point_id:ids[4],before:ids[1]}]),[ids[0],...source,ids[1],ids[2],ids[3]]);
});
test('placement form accepts text choices and rejects changed targets, source, routing, or unknown anchors',()=>{
 const points=ids.map((id,index)=>({id,timeline_order:index,source_ordinal:index<4?index:index-4,source_id:index<4?'source_original':'source_added',text:'source words '+index}));
 const issued=issueTimelinePlacement({time_points:points,source_id:'source_added'}),filled=structuredClone(issued);
 assert.throws(()=>issueTimelinePlacement({time_points:points,source_id:'source_unknown'}),/UNKNOWN_TIMELINE_SOURCE/);
 filled.rows[0].fields={position:'before',anchor:issued.anchor_choices[1].label};
 assert.deepEqual(compileTimelinePlacement({issued,filled}),{placements:[{time_point_id:ids[4],before:ids[1]}],expected_time_point_order:ids});
 for (const mutate of [form=>form.rows[0].time_point_id=ids[0],form=>form.rows[0].source_text='changed',form=>form.anchor_choices[1].time_point_id=ids[3],form=>form.extra='unknown']) {
  const changed=structuredClone(filled);mutate(changed);assert.throws(()=>compileTimelinePlacement({issued,filled:changed}),/TIMELINE_FORM_CHANGED/);
 }
 filled.rows[0].fields.anchor=ids[1];assert.throws(()=>compileTimelinePlacement({issued,filled}),/INVALID_TIMELINE_ANCHOR/);
 assert.throws(()=>build([{time_point_id:ids[0],before:ids[1]}]),/INVALID_TIMELINE_PLACEMENT/);
 assert.throws(()=>build([{time_point_id:ids[4],before:ids[5]}]),/INVALID_TIMELINE_ANCHOR/);
});

const execute=(command,args,input='')=>new Promise((resolve,reject)=>{
 const child=spawn(command,args,{stdio:['pipe','pipe','pipe'],windowsHide:true});let out='',errors='';
 child.stdout.on('data',value=>out+=value);child.stderr.on('data',value=>errors+=value);child.on('error',reject);
 child.on('close',code=>code===0?resolve(out.trim()):reject(new Error(errors.trim()||out.trim()||'process failed')));
 child.stdin.on('error',()=>{});child.stdin.end(input);
});
const literal=value=>value===null?'null':typeof value==='number'||typeof value==='boolean'?String(value):"'"+(typeof value==='object'?JSON.stringify(value):String(value)).replaceAll("'","''")+"'"+(typeof value==='object'?'::jsonb':'');
const scope={owner_user_id:'user_timeline_owner',project_id:'project_timeline_contract'};
const words=count=>Array.from({length:count},(_,index)=>'word'+index).join('  ').replace('word13','word13\n');

test('timeline transaction against disposable PostgreSQL 17',{timeout:180000},async t=>{
 const container='samo_timeline_contract_'+Date.now();let started=false;
 const sql=(statement,role='postgres')=>execute('docker',['exec','-i',container,'psql','-X','-q','-A','-t','-v','ON_ERROR_STOP=1','-U','postgres','-d','postgres'],(role==='postgres'?'':'set role '+role+';\n')+statement);
 const rpc=async(name,args)=>{
  assert.match(name,/^sa_[a-z_]+$/);
  const result=await sql('select public.'+name+'('+Object.entries(args).map(([key,value])=>{assert.match(key,/^p_[a-z_]+$/);return key+'=>'+literal(value);}).join(',')+');','service_role');
  return result?JSON.parse(result):null;
 };
 const storage=createTimelineStorage({rpc});
 const newRun=async(run_id,count=25,kind='additional_source')=>{
  await storage.openRun({...scope,run_id,name:'timeline_run',pipeline_kind:kind});
  return storage.completeSource({...scope,run_id,source_id:'source_'+run_id,text:words(count),buildPipeline:({kind,time_points})=>({kind,jobs:[{stage:'rehydrate',time_points:time_points.map(point=>point.id)}]})});
 };
 const snapshot=()=>sql("select jsonb_agg(to_jsonb(t)-'timeline_order' order by id) from public.sa_time_points t where project_id='project_timeline_contract';");
 const order=async()=>(await storage.readGraph(scope)).time_points.map(point=>point.id);
 const character=(id,point)=>({id,kind:'character',expected_version:0,fields:{name:id},born_from:[],born_from_pending:true,time_points:[point]});
 try {
  await execute('docker',['run','--detach','--rm','--name',container,'-e','POSTGRES_HOST_AUTH_METHOD=trust','postgres:17-alpine']);started=true;
  let ready=false;for(let attempt=0;attempt<100;attempt++) {try{await execute('docker',['exec',container,'pg_isready','-h','127.0.0.1','-U','postgres']);ready=true;break;}catch{await delay(200);}}
  assert.ok(ready,'Real PostgreSQL required; no stub fallback');
  await sql("create role anon;create role authenticated;create role service_role bypassrls;create schema auth;create table auth.users(id uuid primary key);insert into auth.users values('11111111-1111-4111-8111-111111111111');");
  const folder=new URL('../supabase/migrations/',import.meta.url),files=await readdir(folder);
  for (const suffix of ['_samo_authority.sql','_samo_timeline_placement.sql']) {
   const matches=files.filter(name=>name.endsWith(suffix));assert.equal(matches.length,1);const ddl=await readFile(new URL(matches[0],folder),'utf8');await sql(ddl);await sql(ddl);
  }
  await storage.createUser({user_id:scope.owner_user_id,auth_subject:'11111111-1111-4111-8111-111111111111'});
  await storage.createProject({...scope,title:'timeline_contract'});
  await newRun('run_original',100,'initial_source');
  const added=await newRun('run_added',75);
  await storage.createWorkspace({...scope,workspace_id:'workspace_original',name:'original',output:'trailer',time_points:[ids[2],ids[0],ids[3]]});
  const sourceBefore=await snapshot(),workspaceBefore=await sql("select jsonb_agg(to_jsonb(w) order by ordinal) from public.sa_workspace_time_points w;");
  const issued=issueTimelinePlacement({time_points:added.time_points,source_id:added.source_id}),filled=structuredClone(issued);
  filled.rows[0].fields={position:'before',anchor:issued.anchor_choices[1].label};
  filled.rows[1].fields={position:'after',anchor:issued.anchor_choices[1].label};
  filled.rows[2].fields={position:'before',anchor:issued.anchor_choices[3].label};
  const form={form_id:'form_run_added_2',timeline_placement:issued};
  await storage.issueForm({...scope,run_id:added.id,job_index:0,expected_run_version:added.version,form});
  const commit={...scope,run_id:added.id,job_index:0,expected_run_version:added.version,nodes:[character('character_timeline_reader',ids[4])],advance:false,submitted_form:{...form,timeline_placement:filled},...compileTimelinePlacement({issued,filled}),validation_context:{stage:'rehydrate'}};
  let accepted;
  await t.test('one atomic form inserts moments, writes graph and receipt; source facts and workspace order stay exact',async()=>{
   accepted=await storage.commitForm(commit);
   assert.equal(accepted.cursor,0);assert.deepEqual(await order(),[ids[0],ids[4],ids[1],ids[5],ids[2],ids[6],ids[3]]);
   assert.equal(await snapshot(),sourceBefore);assert.equal(await sql("select jsonb_agg(to_jsonb(w) order by ordinal) from public.sa_workspace_time_points w;"),workspaceBefore);
   assert.ok((await storage.readGraph(scope)).nodes.some(node=>node.id==='character_timeline_reader'));
   assert.deepEqual((await storage.readSubmission(commit)).result,accepted);
  });
  await t.test('stale issued order persists a flag without nodes, run or order changes',async()=>{
   const run=await storage.readRun({...scope,run_id:added.id}),before=await order();
   const args={...commit,expected_run_version:run.version,nodes:[character('character_stale_placement',ids[4])],submitted_form:undefined,placements:[{time_point_id:ids[4],before:ids[0]}]};
   await assert.rejects(storage.commitForm(args),/TIMELINE_ORDER_CONFLICT/);
   assert.deepEqual(await order(),before);assert.equal((await storage.readRun({...scope,run_id:added.id})).version,run.version);
   assert.ok(!(await storage.readGraph(scope)).nodes.some(node=>node.id==='character_stale_placement'));
   assert.equal(await sql("select count(*) from public.sa_flags where message='TIMELINE_ORDER_CONFLICT';"),'1');
  });
  await t.test('two simultaneous placements against one issued order have one winner and one flagged loser',async()=>{
   const left=await newRun('run_place_left'),right=await newRun('run_place_right'),expected=await order();
   const make=run=>({...scope,run_id:run.id,job_index:0,expected_run_version:run.version,nodes:[],expected_time_point_order:expected,placements:[{time_point_id:run.time_points.find(point=>point.source_id===run.source_id).id,before:ids[0]}]});
   const results=await Promise.allSettled([storage.commitForm(make(left)),storage.commitForm(make(right))]);
   assert.equal(results.filter(result=>result.status==='fulfilled').length,1);
   assert.equal(results.filter(result=>result.status==='rejected' && result.reason.code==='TIMELINE_ORDER_CONFLICT').length,1);
   assert.equal(await sql("select sum(cursor) from public.sa_runs where id in ('run_place_left','run_place_right');"),'1');
  });
  await t.test('exact replay precedes stale checks and cannot revert a later timeline',async()=>{
   const before=await order();assert.deepEqual(await storage.commitForm(commit),accepted);assert.deepEqual(await order(),before);
   await assert.rejects(storage.commitForm({...commit,placements:[{time_point_id:ids[4],after:ids[0]}]}),/SUBMISSION_CONFLICT/);
   assert.deepEqual(await order(),before);
  });
  await t.test('failure after graph commit rolls back node, receipt and cursor as well as order',async()=>{
   const run=await newRun('run_forced_failure'),expected=await order(),target=run.time_points.find(point=>point.source_id===run.source_id).id;
   await sql("create function public.reject_timeline_test() returns trigger language plpgsql as $$begin raise exception 'FORCED_TIMELINE_WRITE_FAILURE';end$$;create trigger reject_timeline_test before update of timeline_order on public.sa_time_points for each row execute function public.reject_timeline_test();");
   try {await assert.rejects(storage.commitForm({...scope,run_id:run.id,job_index:0,expected_run_version:run.version,nodes:[character('character_rollback_probe',target)],expected_time_point_order:expected,placements:[{time_point_id:target,before:ids[0]}]}),/FORCED_TIMELINE_WRITE_FAILURE/);}
   finally {await sql('drop trigger reject_timeline_test on public.sa_time_points;drop function public.reject_timeline_test();');}
   assert.deepEqual(await order(),expected);assert.equal((await storage.readRun({...scope,run_id:run.id})).version,run.version);
   assert.equal(await storage.readSubmission({...scope,run_id:run.id,expected_run_version:run.version}),null);
   assert.ok(!(await storage.readGraph(scope)).nodes.some(node=>node.id==='character_rollback_probe'));
   assert.equal(await sql("select count(*) from public.sa_flags where kind='timeline_failure';"),'1');
  });
  await t.test('only the source-owning rehydrate run and private service role can place moments',async()=>{
   const run=await newRun('run_wrong_stage',25,'initial_source'),target=run.time_points.find(point=>point.source_id===run.source_id).id;
   await assert.rejects(storage.commitForm({...scope,run_id:run.id,job_index:0,expected_run_version:run.version,nodes:[],expected_time_point_order:await order(),placements:[{time_point_id:target,before:ids[0]}]}),/TIMELINE_STAGE_NOT_ALLOWED/);
   await assert.rejects(sql("select public.sa_timeline_rejection('user_timeline_owner','project_timeline_contract','run_added',2,'PROBE');",'authenticated'),/permission denied/);
  });
 } finally {if(started) await execute('docker',['rm','--force',container]);}
});
