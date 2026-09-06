// Actual 233000 migration against isolated PGlite PostgreSQL. No cloud/provider calls,
// public schema changes, or concurrent multi-connection proof.
import {after, before, test} from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID, createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';

let db;
let installedFunctionsBefore, installedFunctionsAfter;
const owner=randomUUID(),other=randomUUID(),project='test-project';
const revision={story_revision:'story-v1',coverage_revision:'coverage-v1',look_revision:'look-v1',catalog_revision:'catalog-v1',
  board_revision:'board-v1',capability_revision:'cap-v1',budget_revision:'budget-v1',branch_id:'main'};
const plan={budget_revision:'budget-v1',tariff_revision:'tariff-v1',authorized_micro_usd:40000000,repair_hold_micro_usd:10000000,
  image_attempt_cap:18,video_attempt_cap:18,agent_call_cap:100,generated_video_ms_cap:240000,delivered_video_ms_cap:60000,
  per_image_attempt_cap:3,per_clip_attempt_cap:3,contract_repair_call_cap:3,semantic_replan_cap:2,upper_frames:6};
const message='Response is too large to store. You can avoid this error by setting `store` to false in your request.';
const sha=value=>createHash('sha256').update(value).digest('hex');
const canonical=value=>JSON.stringify(value);
async function rpc(args) {
  return (await db.query(`select morpheuswire_authorize_reasoning_replacement(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;
}
async function asset(value,role='manifest',ownedProject=project) {
  const id=randomUUID(),text=typeof value==='string'?value:canonical(value),key=ownedProject+'/'+id;
  await db.query('insert into morpheuswire_project_assets values($1,$2,$3,$4,$5,$6,$7,$8,$9)',
    [id,ownedProject,'ms_artifact',sha(text),Buffer.byteLength(text),'assets',key,'application/json',{role}]);
  return {artifact_id:id,sha256:sha(text),media_type:'application/json',durable_uri:'supabase://assets/'+key};
}
async function setup(family='owner',originalId=randomUUID()) {
  await db.exec("reset role; update morpheuswire_production_runs set status='closed'; delete from morpheuswire_project_execution_fences; update morpheuswire_pipeline_jobs set status='complete';");
  const run=randomUUID(),attempt=originalId,usage=randomUUID(),job=randomUUID(),provider='response-'+randomUUID(),target='target:'+family;
  const context={format:'ms.director_runtime/v1',mode:'ms.director',run_id:run,project_id:project,authoring_revision:'authoring-v1',
    revision_stamp:revision,review_policy:'human_every_frame',refs:{},prerequisites:['looks']};
  const contextRef=await asset(context);
  await db.query('select morpheuswire_create_production_run($1,$2,$3,$4,$5,$6)',[run,project,owner,plan,context,contextRef]);
  await db.query("insert into morpheuswire_usage_jobs(id,status,project_id,user_id,pipeline_job_id) values($1,'running',$2,$3,$4)",[usage,project,owner,job]);
  await db.query("insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,status,job_key,payload) values($1,$2,$3,'error',$4,$5)",[job,project,owner,'prepare-'+job,{ms_director:{mode:'ms.director',run_id:run}}]);
  const body=[{type:'response.created',response:{id:provider,status:'in_progress'}},
    {type:'response.output_text.delta',delta:'partial draft must never be accepted'},
    {type:'error',code:null,param:null,message}].map(e=>'data: '+canonical(e)+'\r\n\r\n').join('');
  const diagnostic={format:'morpheus.provider_http_failure/v1',status_code:200,body_sha256:sha(body),body_truncated:false,
    body_base64:Buffer.from(body).toString('base64'),request_digest:'d'.repeat(64),provider_request_id:provider};
  const diagnosticRef=await asset(diagnostic,'observation');
  await db.query(`insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,purpose,request_digest,
    tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,status,job_id,provider_request_id,receipt,usage_job_id,diagnostic_manifests)
    values($1,$2,$3,'agent',false,'normal',$4,$5,$6,2598304,0,'submitted',$7,$8,$9,$10,$11)`,
    [attempt,run,target,'d'.repeat(64),{provider:'xai',model:'grok-test',operation:'responses'},revision,job,provider,
      {provider:'xai',model:'grok-test',operation:'responses',request_id:provider},usage,[diagnosticRef]]);
  await db.query("update morpheuswire_production_budgets set held_micro_usd=2598304,normal_held_micro_usd=2598304,counters=jsonb_set(counters,'{agent_call_cap}','1') where id=$1",[run]);
  const proof={format:'ms.reasoning_replacement_authorization/v1',authorization_id:randomUUID(),replacement_attempt_id:randomUUID(),
    original_attempt_id:attempt,run_id:run,project_id:project,owner_user_id:owner,context_version:1,revision_stamp:revision,
    reason:'Authorize a separate repair while keeping the original unknown charge.',diagnostic_reference:diagnosticRef,
    original_request_digest:'d'.repeat(64),original_provider_request_id:provider,original_usage_job_id:usage,
    original_maximum_micro_usd:2598304,target_id:target};
  const proofRef=await asset(proof);
  const args=[project,owner,run,1,attempt,canonical(proof),proofRef,canonical(diagnostic)];
  await db.exec('set role service_role');
  return {run,attempt,usage,job,proof,diagnostic,args};
}
before(async()=>{
  db=await PGlite.create({extensions:{uuid_ossp}});
  await db.exec(`create role anon;create role authenticated;create role service_role;
    create schema extensions;create extension "uuid-ossp" with schema extensions;
    create schema auth;create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key default gen_random_uuid(),project_id text references user_projects(id),owner_user_id uuid,status text,
      job_key text,cancel_requested boolean default false,payload jsonb default '{}',target_phase int,active_phase int,progress int,message text,
      result jsonb default '{}',attempt_count int,next_eligible_at timestamptz,completed_at timestamptz,updated_at timestamptz,unique(project_id,job_key));
    create table morpheuswire_media_item_charges(id uuid primary key,project_id text,status text,user_id uuid,metadata jsonb,
      item_id text,input_hash text,provider text,model text,lease_token uuid,provider_request_id text,artifact_content_hash text,
      reserved_credits numeric,settled_credits numeric,updated_at timestamptz);
    create table morpheuswire_credit_holds(id uuid primary key,user_id uuid,pipeline_job_id text,status text);
    create table morpheuswire_usage_jobs(id uuid primary key,status text,project_id text,user_id uuid,pipeline_job_id uuid,team_id uuid);
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text,request_id text,input_tokens integer,output_tokens integer,
      cached_input_tokens integer,reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric,metadata jsonb);
    create table morpheuswire_media_execution_authorizations(id uuid primary key,project_id text,actor_id uuid,status text,metadata jsonb,updated_at timestamptz);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    grant usage on schema public,auth,extensions to service_role;grant select,insert,update on all tables in schema public,auth to service_role;`);
  await db.query('insert into auth.users values($1),($2)',[owner,other]);
  await db.query('insert into user_projects values($1,$2)',[project,owner]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql','20260905151500_ms_attempt_diagnostics.sql',
    '20260905170000_ms_production_runs.sql','20260905184000_ms_owner_stop.sql','20260905200000_ms_reasoning_request_families.sql',
    '20260906220000_ms_reasoning_replacements.sql','20260906221000_ms_reasoning_replacement_reservation.sql']){
    await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
    if(file.startsWith('20260905150000'))await db.exec('alter table morpheuswire_production_attempts add column media_wallet jsonb');
  }
  installedFunctionsBefore=await definitions();
  await db.exec(await readFile(new URL('../../supabase/migrations/20260906233000_ms_run_reasoning_purpose_caps.sql',import.meta.url),'utf8'));
  installedFunctionsAfter=await definitions();
});
after(async()=>db.close());

async function call(name,args) {
  return (await db.query(`select morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;
}
async function replacementArgs(f) {
  const usage=randomUUID();
  await db.query("insert into morpheuswire_usage_jobs(id,status,project_id,user_id,pipeline_job_id) values($1,'running',$2,$3,$4)",[usage,project,owner,f.job]);
  const tariff={provider:'xai',model:'grok-test',operation:'responses',revision:'tariff-v1',maximum_micro_usd:2598304,
    meters:[{name:'input_tokens',maximum_quantity:500000,micro_usd_per_unit:4,units_per_price:1},
      {name:'output_tokens',maximum_quantity:8192,micro_usd_per_unit:12,units_per_price:1}],additional_max_micro_usd:500000};
  return [f.run,owner,f.proof.replacement_attempt_id,f.proof.target_id,'agent',true,'e'.repeat(64),tariff,revision,2598304,0,
    'contract_repair',await asset({format:'morpheus.paid_story_owner/v1',request_digest:'e'.repeat(64)}),usage];
}
async function originalFacts(f) {
  return (await db.query('select to_jsonb(a) attempt,to_jsonb(u) usage from morpheuswire_production_attempts a join morpheuswire_usage_jobs u on u.id=a.usage_job_id where a.id=$1',[f.attempt])).rows;
}

function resumeId(root,stopped) {
  const hash=createHash('sha1').update(Buffer.from(root.replaceAll('-',''),'hex')).update('resume-after-owner-stop:'+stopped).digest();
  hash[6]=(hash[6]&15)|80;hash[8]=(hash[8]&63)|128;
  const hex=hash.subarray(0,16).toString('hex');
  return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
}
async function ownerStop(f) {
  const fence=randomUUID();
  await db.query("update morpheuswire_pipeline_jobs set status='running',cancel_requested=true where id=$1",[f.job]);
  await db.query(`insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 minute')
    on conflict(project_id) do update set status='held',lease_token=excluded.lease_token,owner_job_id=excluded.owner_job_id,expires_at=excluded.expires_at`,[project,fence,f.job]);
  return call('stop_unsubmitted_production',[f.run,owner,f.job,fence,1]);
}

async function definitions() {
  return (await db.query(`select p.proname,pg_get_function_identity_arguments(p.oid) arguments,
    pg_get_functiondef(p.oid) definition,p.prosrc source from pg_proc p
    join pg_namespace n on n.oid=p.pronamespace where n.nspname='public'
    and p.proname like 'morpheuswire_%' order by p.proname,arguments`)).rows;
}
async function newRun(overrides={},actor=owner) {
  await db.exec('reset role;set role service_role');
  const run=randomUUID(),ownedProject=actor===owner?project:'other-owner-project';
  await db.query('insert into user_projects values($1,$2) on conflict(id) do nothing',[ownedProject,actor]);
  await call('create_production_budget',[run,ownedProject,actor,{...plan,...overrides},revision]);
  return {run,owner:actor,project:ownedProject};
}
async function request(f,{path='generic',purpose='contract_repair',target=randomUUID(),category='agent',repair=purpose!=='normal',cost=100,...options}={}) {
  const args=[f.run,f.owner,randomUUID(),target,category,repair,'b'.repeat(64),
    {provider:'xai',model:'grok-test',operation:'responses',revision:'tariff-v1',maximum_micro_usd:cost,
      meters:[{name:'request',maximum_quantity:1,micro_usd_per_unit:cost,units_per_price:1}]},
    revision,cost,category==='video'?1000:0,purpose];
  let name='reserve_production_attempt';
  if(path!=='generic') {
    name='reserve_production_request';
    args.push(await asset({format:'synthetic-request/v1',target,args},'manifest',f.project));
  }
  if(['owner','director','observer'].includes(path)) {
    name='reserve_director_request';args[3]+=':'+path;
    const usage=randomUUID();
    await db.query("insert into morpheuswire_usage_jobs(id,status,project_id,user_id) values($1,'running',$2,$3)",[usage,f.project,f.owner]);
    args.push(usage);
  }
  assert.deepEqual(options,{},'unknown request fixture option');
  return {name,args,send:()=>call(name,args)};
}
async function facts(run) {
  return (await db.query(`select to_jsonb(b) budget,
    (select coalesce(jsonb_agg(to_jsonb(a) order by a.id),'[]') from morpheuswire_production_attempts a where a.run_id=b.id) attempts,
    (select coalesce(jsonb_agg(to_jsonb(e) order by e.id),'[]') from morpheuswire_outbox_events e where e.run_id=b.id) outbox
    from morpheuswire_production_budgets b where b.id=$1`,[run])).rows[0];
}

test('233000 changes only the run-wide count guard; every installed wrapper and Stop/lineage helper stays byte-identical',()=>{
  assert.equal(installedFunctionsBefore.length,installedFunctionsAfter.length);
  const changed=installedFunctionsBefore.filter((row,i)=>row.definition!==installedFunctionsAfter[i].definition);
  assert.deepEqual(changed.map(row=>row.proname),['morpheuswire_reserve_production_attempt']);
  const old=changed[0].source,newBody=installedFunctionsAfter.find(row=>row.proname===changed[0].proname).source;
  const start=newBody.indexOf("  -- The plan's response-repair and replan caps apply to the whole run.");
  const end=newBody.indexOf("  cap := (budget.plan->>'authorized_micro_usd')::bigint;",start);
  assert.ok(start>=0&&end>start);
  assert.equal(newBody.slice(0,start)+newBody.slice(end),old);
});

for(const path of ['generic','manifest','owner','director','observer'])
  for(const [purpose,field] of [['contract_repair','contract_repair_call_cap'],['semantic_replan','semantic_replan_cap']])
    test(path+' '+purpose+' shares its cap across different target IDs, with exact replay at capacity',async()=>{
      const f=await newRun({[field]:2}),first=await request(f,{path,purpose,target:'frame-1'}),second=await request(f,{path,purpose,target:'frame-2'});
      const reserved=await first.send();await second.send();
      const before=await facts(f.run);
      assert.deepEqual(await first.send(),reserved);
      assert.deepEqual(await facts(f.run),before);
      const third=await request(f,{path,purpose,target:'frame-3'});
      await assert.rejects(third.send(),/production_run_purpose_limit/);
      assert.deepEqual(await facts(f.run),before,'rejected reservation cannot insert an attempt, hold, counter, manifest or outbox');
      const changed=[...first.args];changed[3]='changed-target'+(path==='owner'?':owner':path==='director'?':director':path==='observer'?':observer':'');
      await assert.rejects(call(first.name,changed),/production_attempt_identity_conflict/);
      assert.deepEqual(await facts(f.run),before);
    });

test('mixed owner, generic, manifest, director and observer callers consume one shared run allowance',async()=>{
  const f=await newRun({contract_repair_call_cap:3});
  for(const path of ['owner','generic','manifest'])await (await request(f,{path})).send();
  const before=await facts(f.run);
  for(const path of ['director','observer'])await assert.rejects((await request(f,{path})).send(),/production_run_purpose_limit/);
  assert.deepEqual(await facts(f.run),before);
  assert.equal(before.budget.counters.agent_call_cap,3);
});

test('zero purpose caps reject new calls but never prevent exact existing identity replay',async()=>{
  const f=await newRun({contract_repair_call_cap:0,semantic_replan_cap:0});
  const before=await facts(f.run);
  for(const purpose of ['contract_repair','semantic_replan'])await assert.rejects((await request(f,{purpose})).send(),/production_run_purpose_limit/);
  assert.deepEqual(await facts(f.run),before);
  // Restored historical calls are still readable after a budget revision lowers
  // a purpose allowance. This deliberately models an already durable attempt.
  const historical=await newRun({contract_repair_call_cap:1}),req=await request(historical),reserved=await req.send();
  await db.query("update morpheuswire_production_budgets set plan=jsonb_set(plan,'{contract_repair_call_cap}','0') where id=$1",[historical.run]);
  const unchanged=await facts(historical.run);
  assert.deepEqual(await req.send(),reserved);
  assert.deepEqual(await facts(historical.run),unchanged);
});

for(const status of ['reserved','submitting','submitted','reconcile_required','complete'])test(status+' agent attempts remain in their purpose count',async()=>{
  const f=await newRun({contract_repair_call_cap:1}),req=await request(f);
  const first=await req.send();
  // Status fixtures test the predicate independently of transport; they are
  // never used as provider or settlement proof.
  await db.query('update morpheuswire_production_attempts set status=$1 where id=$2',[status,first.id]);
  const before=await facts(f.run);
  await assert.rejects((await request(f)).send(),/production_run_purpose_limit/);
  assert.deepEqual(await facts(f.run),before);
});

test('cancel refunds one unsubmitted reservation, never resets other agent counters or revives the canceled identity',async()=>{
  const f=await newRun({agent_call_cap:2,contract_repair_call_cap:1});
  await (await request(f,{purpose:'normal'})).send();
  const req=await request(f),first=await req.send();
  assert.equal((await facts(f.run)).budget.counters.agent_call_cap,2);
  const canceled=await call('cancel_production_attempt',[f.run,f.owner,first.id]);
  await call('cancel_production_attempt',[f.run,f.owner,first.id]);
  const afterCancel=await facts(f.run);
  assert.equal(afterCancel.budget.counters.agent_call_cap,1);
  assert.equal(Number(afterCancel.budget.held_micro_usd),100);
  assert.deepEqual(await req.send(),canceled);
  assert.deepEqual(await facts(f.run),afterCancel);
  await (await request(f)).send();
  const full=await facts(f.run);
  assert.equal(full.budget.counters.agent_call_cap,2);
  await assert.rejects((await request(f,{purpose:'normal'})).send(),/production_attempt_or_duration_limit/);
  await assert.rejects((await request(f)).send(),/production_run_purpose_limit/);
  assert.deepEqual(await facts(f.run),full);
});

test('cancel after submission retains the whole purpose allowance, hold and attempt counter',async()=>{
  const f=await newRun({contract_repair_call_cap:1}),req=await request(f),first=await req.send();
  await db.query("update morpheuswire_production_attempts set status='submitting' where id=$1",[first.id]);
  await call('cancel_production_attempt',[f.run,f.owner,first.id]);
  const before=await facts(f.run);
  assert.equal(before.budget.counters.agent_call_cap,1);assert.equal(Number(before.budget.held_micro_usd),100);
  assert.equal(before.attempts[0].status,'submitting');
  await assert.rejects((await request(f)).send(),/production_run_purpose_limit/);
  assert.deepEqual(await facts(f.run),before);
});

test('purpose counters are separate from normal agents and image/video repairs, while whole-run limits still apply',async()=>{
  const f=await newRun({contract_repair_call_cap:1,semantic_replan_cap:1});
  for(const category of ['image','video'])await (await request(f,{category,repair:true,purpose:'normal'})).send();
  for(let i=0;i<3;i++)await (await request(f,{purpose:'normal'})).send();
  await (await request(f)).send();await (await request(f,{purpose:'semantic_replan'})).send();
  const before=await facts(f.run);
  assert.equal(before.budget.counters.agent_call_cap,5);assert.equal(before.budget.counters.image_attempt_cap,1);
  assert.equal(before.budget.counters.video_attempt_cap,1);
  for(const purpose of ['contract_repair','semantic_replan'])await assert.rejects((await request(f,{purpose})).send(),/production_run_purpose_limit/);
  assert.deepEqual(await facts(f.run),before);
});

test('caps and replay cannot be borrowed across run IDs or owners',async()=>{
  const first=await newRun({contract_repair_call_cap:1}),second=await newRun({contract_repair_call_cap:1}),foreign=await newRun({contract_repair_call_cap:1},other);
  const req=await request(first,{path:'owner',target:'same-target'}),reserved=await req.send();
  for(const f of [second,foreign])await (await request(f,{path:'owner',target:'same-target'})).send();
  const all=await Promise.all([first,second,foreign].map(f=>facts(f.run)));
  const wrongOwner=[...req.args];wrongOwner[1]=other;
  await assert.rejects(call(req.name,wrongOwner),/production_run_forbidden/);
  const wrongRun=[...req.args];wrongRun[0]=second.run;
  await assert.rejects(call(req.name,wrongRun),/production_attempt_identity_conflict/);
  assert.deepEqual(await req.send(),reserved);
  assert.deepEqual(await Promise.all([first,second,foreign].map(f=>facts(f.run))),all);
});

test('current revision, unknown target hold, normal spending and total attempt limits remain active',async()=>{
  const f=await newRun({contract_repair_call_cap:2,agent_call_cap:1}),req=await request(f,{target:'same'});
  const stale=[...req.args];stale[8]={...revision,board_revision:'old'};
  await assert.rejects(call(req.name,stale),/production_revision_or_state_conflict/);
  await req.send();
  await assert.rejects((await request(f,{target:'same'})).send(),/production_target_attempt_unresolved/);
  await assert.rejects((await request(f,{target:'different'})).send(),/production_attempt_or_duration_limit/);
  const money=await newRun({authorized_micro_usd:100,repair_hold_micro_usd:20});
  await assert.rejects((await request(money,{purpose:'normal',cost:81})).send(),/production_repair_allowance_reserved/);
  await (await request(money,{cost:100})).send();
  await assert.rejects((await request(money,{cost:1})).send(),/production_spending_limit/);
});

for(const family of ['owner','director','observer'])test(family+' mapped Stop/resume still preserves the original hold and obeys the shared cap',async()=>{
  const f=await setup(family),args=await replacementArgs(f);
  await db.query("update morpheuswire_production_budgets set plan=jsonb_set(plan,'{contract_repair_call_cap}','1') where id=$1",[f.run]);
  await rpc(f.args);
  const original=await originalFacts(f),first=await call('reserve_director_request',args);
  assert.deepEqual(await call('reserve_director_request',args),first);
  await assert.rejects((await request({...f,owner,project},{path:family,target:'unrelated'})).send(),/production_run_purpose_limit/);
  assert.deepEqual((await ownerStop(f)).canceled_attempt_ids,[first.id]);
  assert.deepEqual(await originalFacts(f),original);
  const afterStop=await facts(f.run);
  assert.equal(afterStop.budget.counters.agent_call_cap,1);assert.equal(Number(afterStop.budget.held_micro_usd),2598304);
  const wrong=[...args];wrong[2]=randomUUID();
  await assert.rejects(call('reserve_director_request',wrong),/production_target_attempt_unresolved/);
  const resume=[...args];resume[2]=resumeId(f.attempt,first.id);
  const resumed=await call('reserve_director_request',resume);
  assert.deepEqual(await call('reserve_director_request',resume),resumed);
  const afterResume=await facts(f.run);
  assert.equal(afterResume.budget.counters.agent_call_cap,2);assert.equal(Number(afterResume.budget.held_micro_usd),5196608);
  assert.equal(Number(afterResume.budget.normal_held_micro_usd),2598304);
  assert.deepEqual(await originalFacts(f),original);
  await assert.rejects((await request({...f,owner,project},{path:family,target:'another'})).send(),/production_run_purpose_limit/);
  assert.deepEqual(await facts(f.run),afterResume);
});

test('service-only reservation ACL remains intact',async()=>{
  const f=await newRun(),req=await request(f);
  await db.exec('reset role;set role authenticated');
  try {await assert.rejects(req.send(),/permission denied/);}
  finally {await db.exec('reset role;set role service_role');}
});
