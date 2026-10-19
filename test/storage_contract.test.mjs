// Real PostgreSQL contract tests. Never reads deployment credentials or touches hosted Supabase.
// Requires Docker; starts and removes only its own disposable container, with no published port.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { readFile, readdir } from 'node:fs/promises';
import { setTimeout as delay } from 'node:timers/promises';
import { createStorage, createSupabaseRpc, segmentSource, submissionHash } from '../service/storage.mjs';

const execute = (command,args,input='') => new Promise((resolve,reject) => {
 const child=spawn(command,args,{stdio:['pipe','pipe','pipe'],windowsHide:true});
 let output='',errors=''; child.stdout.on('data',chunk=>output+=chunk);child.stderr.on('data',chunk=>errors+=chunk);
 child.on('error',reject);child.on('close',code=>code===0?resolve(output.trim()):reject(new Error(errors.trim()||output.trim()||'process failed')));
 child.stdin.on('error',()=>{});child.stdin.end(input);
});
const literal = value => value===null?'null': typeof value==='number'?String(value):
 typeof value==='boolean'?String(value):"'"+(typeof value==='object'?JSON.stringify(value):String(value)).replaceAll("'","''")+"'"+(typeof value==='object'?'::jsonb':'');
const scope={owner_user_id:'user_test_owner',project_id:'project_storage_contract'};
const other={owner_user_id:'user_other_owner',project_id:'project_other_contract'};
const text=Array.from({length:50},(_,i)=>`word${i+1}`).join('  ').replace('word13','word13\n');
const point='time_point_0001';
const node=(id,expected_version=0,description='first')=>({id,kind:'character',expected_version,fields:{name:id,description},born_from:[],time_points:[point],born_from_pending:true});

test('25-word source slices preserve exact whitespace and stable spans',()=>{
 const points=segmentSource(text);
 assert.equal(points.length,2);assert.equal(points[0].text.split(/\s+/).length,25);
 assert.equal(points[0].text,text.slice(points[0].source_span.start_character,points[0].source_span.end_character));
 assert.match(points[0].text,/word13\n/);assert.equal(points[1].id,'time_point_0002');
 const unicode='\tÉvan 🙂 walks\r\nthrough the doorway  ';
 const slice=segmentSource(unicode)[0];
 assert.equal(slice.text,unicode.slice(slice.source_span.start_character,slice.source_span.end_character));
});

test('transport uses secret API keys only in apikey, and legacy JWTs also as bearer',async()=>{
 for (const secret of ['sb_secret_test_fixture','legacy_service_role_jwt']) {
  let request;
  const rpc=createSupabaseRpc({url:'https://test.supabase.co',secret,fetch:async(url,options)=>{request={url,options};return {ok:true,json:async()=>({ok:true})};}});
  await rpc('sa_read_graph',{});
  assert.equal(request.options.headers.apikey,secret);
  assert.equal(request.options.headers.Authorization,secret.startsWith('sb_secret_')?undefined:'Bearer '+secret);
 }
});

test('SAMO storage contracts against disposable PostgreSQL 17',{timeout:180000},async t=>{
 const container='samo_storage_contract_'+Date.now();
 let started=false;
 const sql=async(statement,role='postgres')=>execute('docker',['exec','-i',container,'psql','-X','-q','-A','-t','-v','ON_ERROR_STOP=1','-U','postgres','-d','postgres'],
  (role==='postgres'?'':'set role '+role+';\n')+statement);
 const rpc=async(name,args)=>{
  assert.match(name,/^sa_[a-z_]+$/);
  const result=await sql('select public.'+name+'('+Object.entries(args).map(([key,value])=>{assert.match(key,/^p_[a-z_]+$/);return key+'=>'+literal(value);}).join(',')+');','service_role');
  return result?JSON.parse(result):null;
 };
 const storage=createStorage({rpc});
 const readyRun=async run_id=>{
  await storage.openRun({...scope,run_id,name:'storage_contract_run'});
  return storage.completeSource({...scope,run_id,source_id:'source_'+run_id,text:'another source moment'});
 };
 const submit=(run,nodes,flags=[])=>storage.commitForm({...scope,run_id:run.id,job_index:run.cursor,expected_run_version:run.version,nodes,flags});
 try {
  await execute('docker',['run','--detach','--rm','--name',container,'-e','POSTGRES_HOST_AUTH_METHOD=trust','postgres:17-alpine']);
  started=true;
  let ready=false;
  for(let attempt=0;attempt<100;attempt++) {
   try {await execute('docker',['exec',container,'pg_isready','-h','127.0.0.1','-U','postgres']);ready=true;break;} catch {await delay(200);}
  }
  assert.ok(ready,'PostgreSQL must be ready; no stub fallback');
  await sql("create role anon; create role authenticated; create role service_role bypassrls; create schema auth; create table auth.users(id uuid primary key); insert into auth.users values ('11111111-1111-4111-8111-111111111111'),('22222222-2222-4222-8222-222222222222');");
  const folder=new URL('../supabase/migrations/',import.meta.url);
  const migration=(await readdir(folder)).filter(name=>name.endsWith('_samo_authority.sql'));
  assert.equal(migration.length,1);
  const ddl=await readFile(new URL(migration[0],folder),'utf8');
  await sql(ddl);await sql(ddl); // repeatable migration, same schema remains.
  await storage.createUser({user_id:scope.owner_user_id,auth_subject:'11111111-1111-4111-8111-111111111111'});
  await storage.createUser({user_id:other.owner_user_id,auth_subject:'22222222-2222-4222-8222-222222222222'});
  await storage.createProject({...scope,title:'storage_contract'});
  await storage.createProject({...other,title:'other_contract'});

  await t.test('owner mapping is stable; cross-owner project/run reads fail',async()=>{
   const mapped=await storage.createUser({user_id:'user_unused_alias',auth_subject:'11111111-1111-4111-8111-111111111111'});
   assert.equal(mapped.id,scope.owner_user_id);
   assert.equal((await storage.readUserBySubject({auth_subject:mapped.auth_subject})).id,mapped.id);
   await assert.rejects(storage.readGraph({...scope,owner_user_id:other.owner_user_id}),/PROJECT_NOT_FOUND/);
   assert.equal((await storage.assertProjectOwner(scope)).id,scope.project_id);
   assert.equal((await storage.createProject({...scope,project_id:'project_julie',title:'julie'})).title,'julie');
   await assert.rejects(storage.createProject({...scope,project_id:'project_julie',title:'julie'}),/PROJECT_ALREADY_EXISTS/);
   await storage.openRun({...scope,run_id:'run_julie',name:'julie'});
   await assert.rejects(storage.openRun({...scope,run_id:'run_julie',name:'julie'}),/RUN_ALREADY_EXISTS/);
  });

  let firstRun;
  await t.test('source-ready atomically stores text and all timepoints, with replay',async()=>{
   const args={...scope,run_id:'run_primary',source_id:'source_primary',text};
   await storage.openRun({...args,name:'primary_run'});
   firstRun=await storage.completeSource(args);
   assert.equal(firstRun.source_status,'ready');assert.equal(firstRun.source.text,text);
   assert.equal(firstRun.time_points.length,2);
   assert.deepEqual((await storage.completeSource(args)),firstRun);
   await assert.rejects(storage.completeSource({...args,text:'different'}),/SOURCE_REQUEST_CONFLICT/);
  });

  await t.test('constraint failure rolls back source, partial timepoints and readiness',async()=>{
   await storage.openRun({...scope,run_id:'run_bad_source',name:'bad_source_run'});
   await assert.rejects(rpc('sa_source_ready',{p_owner:scope.owner_user_id,p_project:scope.project_id,p_run:'run_bad_source',p_source:'source_bad',p_text:'one two',p_hash:'a'.repeat(64),p_time_points:[
    {id:'time_point_0090',source_ordinal:0,timeline_order:90,text:'one',source_span:{}},
    {id:'time_point_0090',source_ordinal:1,timeline_order:91,text:'two',source_span:{}}
   ]}),/duplicate key/);
   const run=await storage.readRun({...scope,run_id:'run_bad_source'});
   assert.equal(run.source_status,'preparing');assert.equal(run.source,null);
   assert.equal(await sql("select count(*) from public.sa_sources where id='source_bad';"),'0');
   assert.equal(await sql("select count(*) from public.sa_time_points where id='time_point_0090';"),'0');
  });

  await t.test('pipeline and source become ready together; issued forms are stable and batch receipts replay',async()=>{
   const args={...scope,run_id:'run_pipeline',source_id:'source_pipeline',text:'a separate source',pipeline_kind:'additional_source',name:'pipeline_run'};
   await storage.openRun(args);
   const run=await storage.completeSource({...args,buildPipeline:({kind,time_points})=>({kind,jobs:[{stage:'rehydrate',time_points:time_points.map(point=>point.id)},{stage:'completion_validation',time_points:[]}]})});
   assert.equal(run.pipeline.kind,'additional_source');assert.equal(run.pipeline.jobs[0].stage,'rehydrate');
   const issue={...args,expected_run_version:run.version,job_index:0,form:{stage:'rehydrate',rows:[],control:{done:''}}};
   const issued=await storage.issueForm(issue);
   assert.equal(issued.version,run.version);assert.deepEqual(issued.issued_form,issue.form);
   assert.deepEqual((await storage.issueForm({...issue,form:{different:'ignored'}})).issued_form,issue.form);
   const batch={...args,expected_run_version:run.version,job_index:0,nodes:[],advance:false,submitted_form:{...issue.form,control:{done:'continue'}}};
   const first=await storage.commitForm(batch);assert.equal(first.cursor,0);assert.equal(first.run_version,run.version+1);
   assert.deepEqual(await storage.commitForm(batch),first);
   const receipt=await storage.readSubmission(batch);
   assert.deepEqual(receipt.issued_form,issue.form);assert.equal(receipt.form_hash,submissionHash(batch.submitted_form));
   await assert.rejects(storage.commitForm({...batch,submitted_form:{...batch.submitted_form,control:{done:'done'}}}),/SUBMISSION_CONFLICT/);
   const current=await storage.readRun(args);assert.equal(current.issued_form,null);
   await assert.rejects(storage.issueForm(issue),/RUN_VERSION_CONFLICT/);
   const next=await storage.issueForm({...issue,expected_run_version:current.version});
   const finished=await storage.commitForm({...batch,expected_run_version:next.version,advance:true});
   assert.equal(finished.cursor,1);assert.equal(await sql("select count(*) from public.sa_run_submissions where run_id='run_pipeline';"),'2');
  });

  await t.test('simultaneous sources allocate distinct canonical timepoints under the project transaction',async()=>{
   const runs=['run_concurrent_source_left','run_concurrent_source_right'];
   for (const run_id of runs) await storage.openRun({...scope,run_id,name:'concurrent_source_run'});
   const results=await Promise.all(runs.map(run_id=>storage.completeSource({...scope,run_id,source_id:'source_'+run_id,text:'concurrent source text'})));
   assert.ok(results.every(run=>run.source_status==='ready'));
   const points=(await storage.readGraph(scope)).time_points.filter(point=>runs.some(run=>point.source_id==='source_'+run));
   assert.equal(points.length,2);assert.equal(new Set(points.map(point=>point.id)).size,2);
   assert.equal(new Set(points.map(point=>point.timeline_order)).size,2);
  });

  await t.test('first accepted node and cursor receipt commit together; replay advances nothing',async()=>{
   const changes=[node('character_evan_mercer')];
   const result=await submit(firstRun,changes);
   assert.equal(result.accepted,true);assert.equal(result.cursor,1);
   const replay=await submit(firstRun,changes);assert.deepEqual(replay,result);
   assert.equal(await sql("select count(*) from public.sa_node_versions where node_id='character_evan_mercer';"),'1');
   const next=await storage.readRun({...scope,run_id:firstRun.id});assert.equal(next.cursor,1);
   await assert.rejects(submit(firstRun,[node('character_evan_mercer',0,'changed_payload')]),/SUBMISSION_CONFLICT/);
   assert.equal(await sql("select count(*) from public.sa_flags where kind='submission_conflict' and target='run_primary';"),'1');
  });

  await t.test('concurrent node updates produce one winner, one conflict flag, immutable history',async()=>{
   const left=await readyRun('run_left'),right=await readyRun('run_right');
   const results=await Promise.allSettled([submit(left,[node('character_evan_mercer',1,'left')]),submit(right,[node('character_evan_mercer',1,'right')])]);
   assert.equal(results.filter(result=>result.status==='fulfilled').length,1);
   assert.equal(results.filter(result=>result.status==='rejected'&&result.reason.code==='NODE_VERSION_CONFLICT').length,1);
   assert.equal(await sql("select count(*) from public.sa_flags where kind='node_version_conflict';"),'1');
   assert.equal(await sql("select count(*) from public.sa_node_versions where node_id='character_evan_mercer';"),'2');
   await assert.rejects(sql("update public.sa_node_versions set fields='{}' where node_id='character_evan_mercer';",'service_role'),/NODE_VERSION_IMMUTABLE/);
   assert.equal(await sql("select sum(cursor) from public.sa_runs where id in ('run_left','run_right');"),'1');
  });

  await t.test('invalid cross-project edges reject the whole SQL transaction',async()=>{
   await storage.openRun({...other,run_id:'run_other',name:'other_run'});
   const otherRun=await storage.completeSource({...other,run_id:'run_other',source_id:'source_other',text:'other owner source'});
   await storage.commitForm({...other,run_id:otherRun.id,job_index:0,expected_run_version:otherRun.version,nodes:[{id:'culture_other_project',kind:'culture',expected_version:0,fields:{name:'other_culture'},born_from:[],time_points:[point],born_from_pending:true}]});
   const run=await readyRun('run_bad_edge');
   const graph=await storage.readGraph(scope);
   await assert.rejects(rpc('sa_commit_form',{p_owner:scope.owner_user_id,p_project:scope.project_id,p_run:run.id,p_job:0,p_hash:'b'.repeat(64),p_run_version:run.version,p_graph_revision:graph.revision,p_nodes:[{...node('character_bad_edge'),born_from:['culture_other_project']}],p_flags:[]}),/foreign key/);
   assert.equal(await sql("select count(*) from public.sa_nodes where id='character_bad_edge';"),'0');
   assert.equal((await storage.readRun({...scope,run_id:run.id})).cursor,0);
  });

  await t.test('shared parent map rejects disallowed edge and persists a flag without advancing',async()=>{
   const run=await readyRun('run_disallowed');
   await assert.rejects(submit(run,[{...node('character_disallowed'),born_from:[point]}]),/DISALLOWED_PARENT/);
   assert.equal((await storage.readRun({...scope,run_id:run.id})).cursor,0);
   assert.equal(await sql("select count(*) from public.sa_flags where kind='graph_validation';"),'1');
  });

  await t.test('semantic edges retain moment evidence and never become born_from links',async()=>{
   const run=await readyRun('run_semantic');
   await submit(run,[{id:'location_counter',kind:'location',expected_version:0,fields:{name:'counter'},born_from:[],born_from_pending:true,time_points:[point]},
    {...node('character_at_counter'),relations:[{relation:'positioned_at',target_id:'location_counter',time_points:[point],position:'behind the counter'}]}]);
   const character=(await storage.readGraph(scope)).nodes.find(node=>node.id==='character_at_counter');
   assert.deepEqual(character.born_from,[]);
   assert.deepEqual(character.relations,[{relation:'positioned_at',target_id:'location_counter',time_points:[point],position:'behind the counter'}]);
   assert.equal(await sql("select count(*) from public.sa_edge_time_points where child_id='character_at_counter';"),'1');
  });

  await t.test('merge removals preserve immutable history and require atomic rewrites of active references',async()=>{
   const seed=await readyRun('run_merge_seed');
   await submit(seed,[node('character_full_name'),node('character_alias'),
    {id:'prop_alias_key',kind:'prop',expected_version:0,fields:{name:'alias_key',owner:'character_alias'},born_from:[],born_from_pending:true,time_points:[point],relations:[{relation:'held_by',target_id:'character_alias',time_points:[point]}]}]);
   const removal={id:'character_alias',expected_version:1};
   const invalid=await readyRun('run_merge_dangling');
   await assert.rejects(storage.commitForm({...scope,run_id:invalid.id,job_index:0,expected_run_version:invalid.version,nodes:[],removals:[removal]}));
   assert.notEqual(await sql("select count(*) from public.sa_flags where kind='graph_validation' and target='prop_alias_key';"),'0');
   assert.ok((await storage.readGraph(scope)).nodes.some(node=>node.id==='character_alias'));
   const run=await readyRun('run_merge_commit');
   const changes=[node('character_full_name',1,'merged evidence'),
    {id:'prop_alias_key',kind:'prop',expected_version:1,fields:{name:'alias_key',owner:'character_full_name'},born_from:[],born_from_pending:true,time_points:[point],relations:[{relation:'held_by',target_id:'character_full_name',time_points:[point]}]}];
   const audit=[{operation:'merge',target_id:'character_full_name',members:['character_full_name','character_alias'],time_points:[point],reason:'The source identifies the alias as the same person.'}];
   const args={...scope,run_id:run.id,job_index:0,expected_run_version:run.version,nodes:changes,removals:[removal],audit};
   await assert.rejects(storage.commitForm({...args,removals:[{...removal,expected_version:2}]}),/NODE_VERSION_CONFLICT/);
   assert.ok((await storage.readGraph(scope)).nodes.some(node=>node.id==='character_alias'));
   await storage.commitForm(args);
   const graph=await storage.readGraph(scope);
   assert.ok(!graph.nodes.some(node=>node.id==='character_alias'));
   const prop=graph.nodes.find(node=>node.id==='prop_alias_key');
   assert.equal(prop.fields.owner,'character_full_name');assert.equal(prop.relations[0].target_id,'character_full_name');
   assert.equal(await sql("select count(*) from public.sa_node_versions where node_id='character_alias';"),'2');
   assert.equal(await sql("select removed from public.sa_node_versions where node_id='character_alias' and version=2;"),'t');
   assert.deepEqual((await storage.readSubmission(args)).audit,audit);
   assert.ok(!('merge_evidence' in graph.nodes.find(node=>node.id==='character_full_name').fields));
  });

  await t.test('graph-change runs use existing truth without fake sources, and retain clear audit in the receipt',async()=>{
   const before=(await storage.readGraph(scope)).time_points.length;
   const args={...scope,run_id:'run_graph_change',name:'change',pipeline:{kind:'graph_change',confirmed_kinds:[],jobs:[{stage:'graph_change',time_points:[point]},{stage:'completion_validation',time_points:[point]}]}};
   const run=await storage.openFormRun(args);
   assert.equal(run.source_status,'ready');assert.equal(run.source_id,null);assert.equal(run.source,null);
   assert.equal(run.pipeline_kind,'graph_change');assert.deepEqual(run.pipeline.confirmed_kinds,[]);
   await assert.rejects(storage.openFormRun(args),/RUN_ALREADY_EXISTS/);
   await assert.rejects(storage.openFormRun({...args,run_id:'run_unknown_change_point',pipeline:{kind:'graph_change',jobs:[{stage:'graph_change',time_points:['time_point_9999']}]}}),/UNKNOWN_PIPELINE_TIME_POINT/);
   const audit=[{operation:'clear',target_id:'character_full_name',fields:['description'],reason:'Remove unsupported description.'}];
   const commit={...scope,run_id:run.id,job_index:0,expected_run_version:run.version,nodes:[{...node('character_full_name',2),fields:{name:'character_full_name'}}],audit,validation_context:{stage:'graph_change',confirmed_kinds:[]}};
   await storage.commitForm(commit);
   assert.deepEqual((await storage.readSubmission(commit)).audit,audit);
   const graph=await storage.readGraph(scope);assert.equal(graph.time_points.length,before);
   assert.ok(!('description' in graph.nodes.find(node=>node.id==='character_full_name').fields));
   assert.equal(await sql("select count(*) from public.sa_sources where id='source_run_graph_change';"),'0');
  });

  await t.test('optional-field flags persist alongside an accepted graph write',async()=>{
   const run=await readyRun('run_optional');
   const result=await submit(run,[node('character_optional')],[{id:'flag_optional_appearance',source:'system',kind:'missing_optional_field',target:'character_optional',message:'Appearance needs confirmation.'}]);
   assert.equal(result.accepted,true);
   assert.equal(await sql("select count(*) from public.sa_flags where id='flag_optional_appearance';"),'1');
  });

  await t.test('empty completion validation uses the full graph and persists post-living parent failures',async()=>{
   const gate={owner_user_id:scope.owner_user_id,project_id:'project_living_gate',run_id:'run_living_gate'};
   await storage.createProject({...gate,title:'living_gate'});
   await storage.openRun({...gate,name:'living_gate'});
   const run=await storage.completeSource({...gate,source_id:'source_living_gate',text:'A moment in the story.'});
   await storage.commitForm({...gate,job_index:0,expected_run_version:run.version,nodes:[{id:'space_story_space',kind:'space',expected_version:0,fields:{name:'story_space'},born_from:[],born_from_pending:true,time_points:[point]}]});
   const current=await storage.readRun(gate);
   await assert.rejects(storage.commitForm({...gate,job_index:current.cursor,expected_run_version:current.version,nodes:[],validation_context:{stage:'completion_validation',validate_all:true,living_complete:true}}),/BORN_FROM_REQUIRED/);
   assert.equal((await storage.readRun(gate)).cursor,current.cursor);
   assert.notEqual(await sql("select count(*) from public.sa_flags where project_id='project_living_gate' and target='space_story_space';"),'0');
  });

  await t.test('workspace context fails closed for missing/multiple genre; ordered text is verbatim',async()=>{
   const workspace={...scope,workspace_id:'workspace_trailer',name:'trailer_workspace',output:'trailer',time_points:['time_point_0002',point]};
   await storage.createWorkspace(workspace);
   await assert.rejects(storage.readWorkspaceMediaContext(workspace),/GENRE_MISSING/);
   const run=await readyRun('run_genre');
   await submit(run,[{id:'genre_sea_adventure',kind:'genre',expected_version:0,fields:{name:'sea_adventure',description:'A sea adventure about loyalty.'},born_from:[],time_points:[],born_from_pending:false}]);
   const context=await storage.readWorkspaceMediaContext(workspace);
   assert.deepEqual(context.genre,{name:'sea_adventure',description:'A sea adventure about loyalty.'});
   assert.deepEqual(context.time_points.map(value=>value.id),['time_point_0002',point]);
   assert.equal(context.time_points[1].source_text,firstRun.time_points[0].text);
   await assert.rejects(storage.readWorkspaceMediaContext({...workspace,owner_user_id:other.owner_user_id}),/PROJECT_NOT_FOUND/);
   const next=await readyRun('run_extra_genre');
   await submit(next,[{id:'genre_other_genre',kind:'genre',expected_version:0,fields:{name:'other_genre',description:'Another genre.'},born_from:[],time_points:[],born_from_pending:false}]);
   await assert.rejects(storage.readWorkspaceMediaContext(workspace),/MULTIPLE_GENRES/);
   assert.equal(await sql("select count(*) from public.sa_flags where kind='genre_context';"),'1');
  });

  await t.test('source failure is durable and flags exactly once; ready source cannot regress',async()=>{
   const args={...scope,run_id:'run_source_failed',name:'source_failed_run'};
   await storage.openRun(args);
   await storage.failSource({...args,code:'UNSUPPORTED_SOURCE',message:'Source conversion failed.'});
   await storage.failSource({...args,code:'UNSUPPORTED_SOURCE',message:'Source conversion failed.'});
   assert.equal((await storage.readRun(args)).source_status,'failed');
   assert.equal(await sql("select count(*) from public.sa_flags where target='run_source_failed';"),'1');
   await assert.rejects(storage.failSource({...scope,run_id:firstRun.id,code:'LATE_ERROR',message:'Late error'}),/SOURCE_ALREADY_READY/);
  });

  await t.test('RLS and explicit grants prevent browser SQL/RPC access',async()=>{
   await assert.rejects(sql('select * from public.sa_nodes;','anon'),/permission denied/);
   await assert.rejects(sql("select public.sa_read_graph('user_test_owner','project_storage_contract');",'authenticated'),/permission denied/);
   const disabled=await sql("select count(*) from pg_class where relnamespace='public'::regnamespace and relkind='r' and relname like 'sa_%' and not relrowsecurity;");
   assert.equal(disabled,'0');
  });

  await t.test('host read APIs isolate project lists, run lists, source text and open flags',async()=>{
   const projects=await storage.listProjects({owner_user_id:scope.owner_user_id});
   assert.ok(projects.some(project=>project.id===scope.project_id));assert.ok(!projects.some(project=>project.id===other.project_id));
   const runs=await storage.listRuns(scope);assert.ok(runs.some(run=>run.id==='run_primary'));assert.ok(!runs.some(run=>run.id==='run_other'));
   assert.equal((await storage.readSource({...scope,source_id:'source_primary'})).text,text);
   await storage.raiseFlag({...scope,flag:{id:'flag_user_request',source:'user',kind:'user_request',target:point,message:'Review this moment.'}});
   const flags=await storage.readFlags(scope);assert.equal(flags[0].source,'user');assert.ok(flags.every(flag=>flag.status==='open'));
   for (const read of [args=>storage.listRuns(args),args=>storage.readFlags(args),args=>storage.readSource({...args,source_id:'source_primary'})]) {
    await assert.rejects(read({...scope,owner_user_id:other.owner_user_id}),/PROJECT_NOT_FOUND/);
   }
  });
 } finally {
  if(started) await execute('docker',['rm','--force',container]);
 }
});
