// Actual installed budget, Stop, usage and new allocation migrations on PGlite.
// Synthetic rows, one PostgreSQL engine; no hosted concurrency, wallet debit or provider proof.
import {before, after, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID,createHash} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {uuid_ossp} from '@electric-sql/pglite/contrib/uuid_ossp';

let db,legacyDefinitions;
const owner=randomUUID(), other=randomUUID(), sha='a'.repeat(64);
const revision={story_revision:'story-v1',coverage_revision:'coverage-v1',look_revision:'look-v1',
  catalog_revision:'catalog-v1',board_revision:'board-v1',capability_revision:'cap-v1',budget_revision:'budget-v1',branch_id:'main'};
const plan={budget_revision:'budget-v1',tariff_revision:'tariff-v1',authorized_micro_usd:1000000,repair_hold_micro_usd:0,
  image_attempt_cap:20,video_attempt_cap:4,agent_call_cap:60,generated_video_ms_cap:10000,delivered_video_ms_cap:6000,
  per_image_attempt_cap:3,per_clip_attempt_cap:2,contract_repair_call_cap:2,semantic_replan_cap:1,upper_frames:6};
async function rpc(name,args) {
  return (await db.query(`select public.morpheuswire_${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) as result`,args)).rows[0].result;
}
async function migration(file) {
  await db.exec(await readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8'));
}
before(async()=>{
  db=await PGlite.create({extensions:{uuid_ossp}});
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema extensions; create extension "uuid-ossp" with schema extensions; create schema auth; create table auth.users(id uuid primary key);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_pipeline_jobs(id uuid primary key,project_id text,owner_user_id uuid,job_key text,status text,payload jsonb,cancel_requested boolean default false,unique(project_id,job_key));
    create table morpheuswire_usage_jobs(id uuid primary key,project_id text,user_id uuid,team_id uuid,pipeline_job_id uuid,
      status text,run_id text,created_at timestamptz default now(),job_type text default 'pipeline_run',
      started_at timestamptz default now()-interval '2 hours',completed_at timestamptz default now()+interval '1 hour');
    create table morpheuswire_token_usage(id uuid primary key,usage_job_id uuid,project_id text,team_id uuid,user_id uuid,
      provider text,model text,request_kind text,request_id text,input_tokens integer,output_tokens integer,
      cached_input_tokens integer,reasoning_tokens integer,provider_cost_ticks bigint,provider_reported_cost_usd numeric(16,10),metadata jsonb,
      billing_item_id uuid,estimated_cost_usd numeric,rate_card_estimate_usd numeric);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
      byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb,created_at timestamptz default now());
    create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
    create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_media_execution_authorizations(id uuid primary key, actor_id uuid,project_id text,stage text,status text,authoring_revision text,metadata jsonb);
    create table morpheuswire_media_item_charges(id uuid primary key,authorization_id uuid,user_id uuid,project_id text,item_id text,
      input_hash text,provider text,model text,stage text,status text,lease_token uuid,max_cost_usd numeric,actual_cost_usd numeric,reserved_credits numeric default 0,settled_credits numeric default 0,
      metadata jsonb,provider_request_id text,artifact_content_hash text,usage_job_id uuid,updated_at timestamptz default now());
    create table morpheuswire_credit_transactions(id uuid primary key,user_id uuid,reference_id uuid,credits integer,metadata jsonb);
    create table morpheuswire_wallets(user_id uuid primary key,balance_credits integer);
    grant usage on schema public,auth,extensions to service_role;
    grant select,insert,update on all tables in schema public,auth to service_role;
    -- Model the hosted default-ACL trap, rather than relying on clean defaults.
    alter default privileges in schema public grant all on tables to service_role;
    alter default privileges in schema public grant execute on functions to service_role;`);
  await db.query('insert into auth.users values ($1),($2)',[owner,other]);
  await db.query('insert into morpheuswire_wallets values ($1,999)',[owner]);
  for(const file of ['20260905120000_ms_production_budget.sql','20260905140000_ms_frame_acceptance.sql',
    '20260905150000_ms_attempt_manifests.sql','20260905151000_ms_director_usage.sql',
    '20260905151500_ms_attempt_diagnostics.sql','20260905160000_ms_clip_acceptance.sql',
    '20260905170000_ms_production_runs.sql','20260905181000_ms_media_wallet_bindings.sql','20260905183000_ms_paid_recovery_claim.sql',
    '20260905190000_ms_media_contract_acceptance.sql','20260907040000_ms_media_usage_attribution.sql']) await migration(file);
  for(const file of ['20260905184000_ms_owner_stop.sql','20260905200000_ms_reasoning_request_families.sql',
    '20260906220000_ms_reasoning_replacements.sql','20260906221000_ms_reasoning_replacement_reservation.sql',
    '20260906233000_ms_run_reasoning_purpose_caps.sql','20260907041000_ms_original_media_usage_lineage.sql',
    '20260907042000_ms_media_creation_usage.sql','20260907043000_ms_observer_affordability.sql','20260906230000_ms_av_observation_usage.sql','20260907010000_ms_av_worker.sql','20260907045000_ms_automatic_production_policy.sql','20260907050000_ms_multivideo_av_observation.sql']) await migration(file);
  legacyDefinitions=(await db.query(`select oid::regprocedure::text as signature,pg_get_functiondef(oid) as body,prosecdef,proacl::text as acl
    from pg_proc where pronamespace='public'::regnamespace and proname like 'morpheuswire_%'
      and proname not in ('morpheuswire_ensure_observer_commitment','morpheuswire_guard_observer_commitment','morpheuswire_stop_unsubmitted_production')
    order by oid::regprocedure::text`)).rows;
  await migration('20260907051000_ms_machine_av_affordability.sql');
  await db.exec('set role service_role');
});
after(async()=>{await db.close();});

const tariff={revision:'tariff-v1',provider:'xai',model:'grok-test',operation:'responses',recorded_at:'2026-09-06T00:00:00Z',
  fixed_micro_usd:0,surcharge_basis_points:0,fees_and_taxes_included:false,additional_max_micro_usd:1000,
  maximum_micro_usd:10000,meters:[{name:'input_tokens',maximum_quantity:2000,micro_usd_per_unit:4,units_per_price:1},
    {name:'output_tokens',maximum_quantity:100,micro_usd_per_unit:10,units_per_price:1}]};
async function asset(project) {
  const id=randomUUID(),key=project+'/ms/production/manifest/'+id+'/'+sha;
  await db.query(`insert into morpheuswire_project_assets(id,project_id,asset_kind,checksum_sha256,byte_size,storage_bucket,
    storage_object_path,content_type,metadata) values($1,$2,'ms_artifact',$3,10,'assets',$4,'application/json',$5)`,
    [id,project,sha,key,{role:'manifest',namespace:'production'}]);
  return {artifact_id:id,sha256:sha,media_type:'application/json',durable_uri:'supabase://assets/'+key};
}
async function fresh({category='image',overrides={},slot=true,repair=false,purpose='normal'}={}) {
  const f={run:randomUUID(),director:randomUUID(),media:randomUUID(),observer:randomUUID(),job:randomUUID(),usage:randomUUID(),
    fence:randomUUID(),category,repair,purpose,target:'target-1'};
  f.project='observation-'+f.run;f.stage=category==='image'?'frames':'clips';
  const job=category==='image'?'frame_generation':'video_generation';
  await db.query('insert into user_projects values($1,$2)',[f.project,owner]);
  await db.query(`insert into morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status,payload)
    values($1,$2,$3,$4,'running',$5)`,[f.job,f.project,owner,job,{ms_director:{mode:'ms.director',run_id:f.run},ms_director_usage_job_id:f.usage}]);
  await db.query(`insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,status,run_id,created_at,started_at,completed_at)
    values($1,$2,$3,$4,'running',$5,now()-interval '1 minute',now()-interval '1 minute',null)`,[f.usage,f.project,owner,f.job,job]);
  await db.query(`insert into morpheuswire_project_execution_fences values($1,'held',$2,1,$3,now()+interval '1 hour')`,[f.project,f.fence,f.job]);
  await rpc('create_production_budget',[f.run,f.project,owner,{...plan,...overrides},revision]);
  f.input=await asset(f.project);
  if(slot) await addSlot(f);
  f.ensure=[f.run,owner,f.stage,f.target,f.director,f.media,f.observer,revision,tariff,repair,purpose,f.job,f.fence,1,repair,purpose];
  return f;
}
async function addSlot(f) {
  if(f.stage==='frames') {
    await db.query('insert into morpheuswire_production_frame_lanes values($1,$2,$3,$4)',[f.run,f.input,revision,'human_every_frame']);
    await db.query('insert into morpheuswire_production_frame_slots values($1,$2,1,$3,$4,null)',[f.run,f.target,'scene-1',sha]);
  } else {
    await db.query('insert into morpheuswire_production_clip_lanes values($1,$2,$3,$4)',[f.run,f.input,revision,'human_every_clip']);
    await db.query('insert into morpheuswire_production_clip_slots values($1,$2,1,$3,$4,$5,null)',[f.run,f.target,'scene-1',sha,[]]);
  }
}
function reasoning(f,kind='director') {return [f.run,owner,f[kind],f.target+':'+kind,'agent',f.repair,sha,tariff,revision,10000,0,f.purpose,f.input,f.usage];}
function media(f) {return [f.run,owner,f.media,f.target,f.category,f.repair,sha,
  {revision:'tariff-v1',provider:'replicate',model:'synthetic',operation:f.category,maximum_micro_usd:15000,
    meters:[{name:'output',maximum_quantity:1,micro_usd_per_unit:15000,units_per_price:1}]},
  revision,15000,f.category==='video'?1000:0,'normal',f.input,f.usage,f.job,f.fence,1];}
async function facts(f) {
  return (await db.query(`select to_jsonb(b) budget,
    (select coalesce(jsonb_agg(to_jsonb(a) order by a.id),'[]') from morpheuswire_production_attempts a where a.run_id=b.id) attempts,
    (select coalesce(jsonb_agg(to_jsonb(c) order by c.id),'[]') from morpheuswire_observer_commitments c where c.run_id=b.id) allocations
    from morpheuswire_production_budgets b where b.id=$1`,[f.run])).rows[0];
}
async function stop(f) {
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=$1',[f.job]);
  return rpc('stop_unsubmitted_production',[f.run,owner,f.job,f.fence,1]);
}
async function beginDirector(f) {return rpc('begin_director_request',[f.run,owner,f.director,f.job,f.fence,1,sha]);}
async function walletFor(f) {
  const authorization=randomUUID(),wallet=randomUUID(),token=randomUUID();
  await db.query(`insert into morpheuswire_media_execution_authorizations values($1,$2,$3,$4,'authorized','story-v1',$5)`,
    [authorization,owner,f.project,f.stage,{mode:'ms.director',production_run_id:f.run,budget_revision:revision.budget_revision}]);
  await db.query(`insert into morpheuswire_media_item_charges(id,authorization_id,user_id,project_id,item_id,input_hash,
    provider,model,stage,status,lease_token,max_cost_usd,metadata,usage_job_id)
    values($1,$2,$3,$4,$5,$6,'replicate','synthetic',$7,'reserved',$8,0.015,$9,$10)`,
    [wallet,authorization,owner,f.project,f.target,sha,f.stage,token,{mode:'ms.director',production_attempt_id:f.media,
      production_run_id:f.run,budget_revision:revision.budget_revision,authoring_revision:'story-v1'},f.usage]);
  await rpc('bind_production_media_wallet',[f.run,owner,f.media,wallet,token]);
}


const AV='gemini31_machine_av_24fps_three_sources_v1', AUDIO='whisper_machine_current_pcm_120s_v1';
const evidenceSha='dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8';
async function tariffFor(profile) {
  await db.exec('reset role');
  const result=await rpc('machine_av_tariff',[profile,'tariff-v1','2026-09-06T00:00:00Z']);
  await db.exec('set role service_role'); return result;
}
async function automatic(overrides={}) {
  const f=await fresh({category:'video',overrides:{authorized_micro_usd:40000000,repair_hold_micro_usd:10000000,agent_call_cap:100,...overrides}});
  f.av=randomUUID(); f.audio=randomUUID();
  f.group=(await db.query("select extensions.uuid_generate_v5($1,'ms.machine_av_commitment/v1:'||$2) as id",[f.media,f.director])).rows[0].id;
  f.evidence=await asset(f.project);
  const key=f.project+'/ms/production/manifest/'+f.evidence.artifact_id+'/'+evidenceSha;
  await db.query('update morpheuswire_project_assets set checksum_sha256=$1,storage_object_path=$2 where id=$3',[evidenceSha,key,f.evidence.artifact_id]);
  f.evidence.sha256=evidenceSha;f.evidence.durable_uri='supabase://assets/'+key;
  await db.query("insert into morpheuswire_production_runs(run_id,project_id,owner_user_id,status,context_reference,context,version) values($1,$2,$3,'ready',$4,$5,1)",
    [f.run,f.project,owner,f.input,{mode:'ms.director',review_policy:'automatic_clear'}]);
  f.specs=[{attempt_id:f.av,request_profile_id:AV,tariff_snapshot:await tariffFor(AV),repair:false,purpose:'normal'},
    {attempt_id:f.audio,request_profile_id:AUDIO,tariff_snapshot:await tariffFor(AUDIO),repair:false,purpose:'normal'}];
  f.groupArgs=[f.run,owner,f.group,f.target,f.director,f.media,revision,tariff,false,'normal',f.specs,f.evidence,f.job,f.fence,1];
  return f;
}
async function allFacts(f) {
  return {...await facts(f),groups:(await db.query('select * from morpheuswire_machine_av_groups where run_id=$1 order by id',[f.run])).rows,
    slots:(await db.query('select s.* from morpheuswire_machine_av_slots s join morpheuswire_machine_av_groups g on g.id=s.group_id where g.run_id=$1 order by s.attempt_id',[f.run])).rows};
}
for(const [name,overrides,pattern] of [
  ['money',{authorized_micro_usd:6009999,repair_hold_micro_usd:0},/observer_funding_required/],
  ['normal partition',{authorized_micro_usd:10000000,repair_hold_micro_usd:3990001},/observer_funding_required/],
  ['two observer and director slots',{agent_call_cap:2},/observer_call_capacity_required/],
]) test('automatic pair refuses insufficient '+name+' atomically',async()=>{
  const f=await automatic(overrides),before=await allFacts(f);
  await assert.rejects(rpc('ensure_machine_av_commitment',f.groupArgs),pattern);assert.deepEqual(await allFacts(f),before);
});
test('one original budget gets exactly two allocations, no attempts/usage/wallet; cold replay is exact',async()=>{
  const f=await automatic(),original=await allFacts(f),g=await rpc('ensure_machine_av_commitment',f.groupArgs),after=await allFacts(f);
  assert.equal(g.slots.length,2);assert.equal(after.budget.held_micro_usd,6000000);assert.equal(after.budget.counters.agent_call_cap,2);
  assert.deepEqual(after.attempts,original.attempts);assert.deepEqual(await rpc('ensure_machine_av_commitment',structuredClone(f.groupArgs)),g);
  assert.deepEqual(await allFacts(f),after);
});
test('automatic director/media cannot use a lone Grok allocation',async()=>{
  const f=await automatic();await rpc('ensure_observer_commitment',f.ensure);const before=await allFacts(f);
  for(const [name,args] of [['reserve_director_request',reasoning(f)],['reserve_media_request',media(f)]]) {
    await assert.rejects(rpc(name,args),/machine_av_group_required/);assert.deepEqual(await allFacts(f),before);
  }
  await assert.rejects(rpc('ensure_machine_av_commitment',f.groupArgs),/legacy_commitment_conflict/);
});
test('funded pair permits director and media reservations while retaining full observer money',async()=>{
  const f=await automatic();await rpc('ensure_machine_av_commitment',f.groupArgs);
  await rpc('reserve_director_request',reasoning(f));await rpc('reserve_media_request',media(f));
  const after=await allFacts(f);assert.equal(after.budget.held_micro_usd,6025000);assert.equal(after.budget.counters.agent_call_cap,3);
});
test('Stop before rendering releases both allocations once and preserves no invented observation',async()=>{
  const f=await automatic();await rpc('ensure_machine_av_commitment',f.groupArgs);await rpc('reserve_director_request',reasoning(f));
  const result=await stop(f),after=await allFacts(f);assert.equal(result.released_machine_av_slot_ids.length,2);
  assert.equal(after.budget.held_micro_usd,0);assert.equal(after.budget.counters.agent_call_cap,0);
  assert.equal(after.slots.filter(s=>s.state==='canceled').length,2);await stop(f);assert.deepEqual(await allFacts(f),after);
});
for(const [label,index,value] of [['owner',1,other],['group',2,randomUUID()],['media',5,randomUUID()],['target',3,'wrong'],
  ['revision',6,{...revision,board_revision:'wrong'}],['fence',13,randomUUID()],['fence version',14,99]]) test('group binds '+label,async()=>{
  const f=await automatic(),args=structuredClone(f.groupArgs),before=await allFacts(f);args[index]=value;
  await assert.rejects(rpc('ensure_machine_av_commitment',args),/production_|machine_av_/);assert.deepEqual(await allFacts(f),before);
});
for(const mutate of [s=>s[0].tariff_snapshot.maximum_micro_usd--,s=>s[1].tariff_snapshot.additional_max_micro_usd=0,
  s=>s[0].request_profile_id='gemini31_av_24fps_v1',s=>s.reverse(),s=>s.push({...s[0]}),s=>s[0].attempt_id=s[1].attempt_id])
  test('fixed ordered profile pair and full maximum fees cannot be altered',async()=>{
    const f=await automatic(),args=structuredClone(f.groupArgs);mutate(args[10]);const before=await allFacts(f);
    await assert.rejects(rpc('ensure_machine_av_commitment',args),/machine_av_/);assert.deepEqual(await allFacts(f),before);
  });

const hash=value=>createHash('sha256').update(value).digest('hex');
async function exactAsset(f,value,role='manifest',mime='application/json') {
  const raw=typeof value==='string'?value:JSON.stringify(value),id=randomUUID(),checksum=hash(raw),bytes=Buffer.byteLength(raw);
  const key=f.project+'/ms/production/'+role+'/'+id+'/'+checksum;
  await db.query(`insert into morpheuswire_project_assets(id,project_id,asset_kind,checksum_sha256,byte_size,storage_bucket,
    storage_object_path,content_type,metadata) values($1,$2,'ms_artifact',$3,$4,'assets',$5,$6,$7)`,
    [id,f.project,checksum,bytes,key,mime,{role,namespace:'production'}]);
  return {reference:{artifact_id:id,sha256:checksum,media_type:mime,durable_uri:'supabase://assets/'+key},raw,role,bytes};
}
const rowJSON=async(table,clause,arg)=>(await db.query(`select to_jsonb(t) as row from ${table} t where ${clause}=$1`,[arg])).rows[0].row;
async function paidSource(f,{predecessor=false,rejected=null}={}) {
  await rpc('ensure_machine_av_commitment',f.groupArgs);
  const entries=[],add=async(value,role,mime)=>{const e=await exactAsset(f,value,role,mime);entries.push(e);return e;};
  const image=await add('original full pixels','identity','image/png');
  const attachment={...image.reference,source_ids:['cast:full'],annotated:false,allowed_reference_roles:['identity']};
  const temporal=[],extraAttachments=[];
  let prior=null,rejectedRow=null,rejectedCandidate=null;
  // These are explicitly synthetic prior acceptance/rejection rows, read back
  // through PostgreSQL. They test source association, not creation of a verdict.
  for(const role of [...(predecessor?['accepted_predecessor']:[]),...(rejected?['rejected_target']:[])]) {
    const clip=role==='accepted_predecessor'?'prior-clip':f.target;
    let fullSource;
    if(role==='accepted_predecessor') {
      await db.query('update morpheuswire_production_clip_slots set position=2 where run_id=$1 and clip_id=$2',[f.run,f.target]);
      await db.query('insert into morpheuswire_production_clip_slots values($1,$2,1,$3,$4,$5,null)',[f.run,clip,'scene-1',sha,[]]);
      const pf={...f,target:clip,director:randomUUID(),media:randomUUID(),av:randomUUID(),audio:randomUUID()};
      pf.group=(await db.query("select extensions.uuid_generate_v5($1,'ms.machine_av_commitment/v1:'||$2) as id",[pf.media,pf.director])).rows[0].id;
      pf.specs=f.specs.map((s,n)=>({...s,attempt_id:n===0?pf.av:pf.audio}));
      pf.groupArgs=[pf.run,owner,pf.group,clip,pf.director,pf.media,revision,tariff,false,'normal',pf.specs,pf.evidence,pf.job,pf.fence,1];
      await paidSource(pf);await finishObserver(pf);await finishObserver(pf,0);
      fullSource={reference:pf.archiveBody.source_reference,role:'clip',bytes:Buffer.byteLength('complete synthetic MP4 original')};entries.push(fullSource);
      const id=randomUUID();
      await db.query(`insert into morpheuswire_production_clip_acceptances(id,run_id,clip_id,previous_revision_stamp,board_revision,
        record,invalidated_clip_ids,job_id,fence_token,fence_version) values($1,$2,$3,$4,'prior-board',$5,'[]',$6,$7,1)`,
        [id,f.run,clip,revision,{format:'morpheus.clip_acceptance/v1',artifact:fullSource.reference,video_attempt_id:pf.media},f.job,f.fence]);
      await db.query('update morpheuswire_production_clip_slots set accepted_take_id=$1 where run_id=$2 and clip_id=$3',[id,f.run,clip]);
      prior=await rowJSON('morpheuswire_production_clip_acceptances','id',id);
    } else fullSource=await add('complete '+role+' MP4','clip','video/mp4');
    const sample=await add('exact sampled '+role+' pixels','observation','image/png');
    const original={...sample.reference,source_ids:[clip],annotated:false,allowed_reference_roles:[]};
    const full={source_sha256:fullSource.reference.sha256,all_packets_decoded:true,requested_video_fps:24,measured_media:{duration_ms:1000}};
    const proof={sample_reference:sample.reference,decoded_pixels_equal:true,timestamp_ms:500};
    const video={video_index:temporal.length+2,role,clip_id:clip,reference:fullSource.reference,full_media_evidence:full,
      sample_proof:{source_sha256:fullSource.reference.sha256,full_media_evidence:full,samples:[proof]}};
    temporal.push(video);extraAttachments.push(original);
    if(role==='rejected_target') {
      const id=randomUUID(),candidate={format:'ms.director_review/v1',stage:'clips',target_id:f.target,revision_stamp:revision,
        artifact_reference:fullSource.reference,acceptance:{artifact_reference:fullSource.reference}};
      rejectedCandidate=await add(candidate);
      if(rejected==='owner_review') {
        await db.query(`insert into morpheuswire_production_reviews(id,run_id,stage,target_id,revision_stamp,candidate_reference,
          job_id,decision,reviewer_user_id,reason) values($1,$2,'clips',$3,$4,$5,$6,'rejected',$7,'exact source repair')`,
          [id,f.run,f.target,revision,rejectedCandidate.reference,f.job,owner]);
        rejectedRow=await rowJSON('morpheuswire_production_reviews','id',id);
      } else {
        const report=await add({synthetic:'settled report'},'observation'),verdict=await add({format:'ms.machine_take_verdict/v1',actor:'machine',decision:'repair'});
        await db.exec('reset role');
        await db.query(`insert into morpheuswire_machine_take_verdicts(id,run_id,project_id,owner_user_id,stage,target_id,
          revision_stamp,candidate_reference,candidate,observation_reference,observation,verdict_reference,verdict,job_id,fence_token,fence_version)
          values($1,$2,$3,$4,'clips',$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,1)`,
          [id,f.run,f.project,owner,f.target,revision,rejectedCandidate.reference,candidate,report.reference,JSON.parse(report.raw),
            verdict.reference,JSON.parse(verdict.raw),f.job,f.fence]);
        await db.exec('set role service_role');rejectedRow=await rowJSON('morpheuswire_machine_take_verdicts','id',id);
      }
    }
  }
  const director={format:'morpheus.video_director_input/v2',attachments:[attachment,...extraAttachments],task_json:'FULL SOURCE EXACT',instruction:'FULL INSTRUCTION'};
  const prepared=await add(director),directionBody={envelope:{result:{full:'Exact direction and dialogue'}}},direction=await add(directionBody,'observation');
  const compiled=await add({format:'ms.synthetic_compiled/v1',prompt:'complete original renderer words'});
  const source=await add('complete synthetic MP4 original','clip','video/mp4');
  const pcm=await exactAsset(f,'synthetic complete PCM bytes','observation','audio/wav');
  const paidDirector=await add({format:'ms.paid_director/v1',input_reference:prepared.reference});f.input=paidDirector.reference;
  await rpc('reserve_director_request',reasoning(f));await beginDirector(f);
  const dirProvider=randomUUID(),dirResponse=await add({id:dirProvider,status:'succeeded'},'observation');
  await rpc('record_production_receipt',[f.run,owner,f.director,sha,dirProvider,{request_id:dirProvider,provider:'xai',response_digest:sha}]);
  await rpc('record_production_response',[f.run,owner,f.director,sha,dirProvider,dirResponse.reference]);
  await rpc('settle_director_request',[f.run,owner,f.director,1,0,'delivered',direction.reference.artifact_id,
    {request_id:dirProvider,status:'succeeded',response_digest:dirResponse.reference.sha256,actual_micro_usd:1,actual_generated_ms:0},
    {cost_in_usd_ticks:10000,input_tokens:1,output_tokens:1}]);
  const m=media(f);m[12]=compiled.reference;await rpc('reserve_media_request',m);await walletFor(f);
  await rpc('begin_media_request',[f.run,owner,f.media,f.job,f.fence,1,sha]);
  const mediaProvider=randomUUID(),response=await add({id:mediaProvider,status:'succeeded'},'observation');
  await rpc('record_production_receipt',[f.run,owner,f.media,sha,mediaProvider,{request_id:mediaProvider,provider:'replicate',response_digest:sha}]);
  await rpc('record_production_response',[f.run,owner,f.media,sha,mediaProvider,response.reference]);
  // Synthetic settled wallet fixture. The actual media settle RPC below checks its exact binding.
  await db.query(`update morpheuswire_media_item_charges set status='settled',actual_cost_usd=0.0001,
    provider_request_id=$1,artifact_content_hash=$2,metadata=metadata||$3 where metadata->>'production_attempt_id'=$4`,
    [mediaProvider,source.reference.sha256,{cloud_artifact:source.reference},f.media]);
  await rpc('settle_media_request',[f.run,owner,f.media,100,1000,source.reference.artifact_id,
    {request_id:mediaProvider,status:'succeeded',response_digest:response.reference.sha256,actual_micro_usd:100,actual_generated_ms:1000},
    'observed_units_at_authorized_fee_inclusive_tariff',null]);
  const diagnostic=await add({format:'synthetic.media_contract',warnings:[]},'observation');
  await rpc('record_production_diagnostic',[f.run,owner,f.media,sha,diagnostic.reference]);
  await rpc('record_media_contract',[f.run,owner,f.media,sha,source.reference,diagnostic.reference,[]]);
  const candidateBody={format:'ms.director_review/v1',stage:'clips',target_id:f.target,revision_stamp:revision,artifact_reference:source.reference,
    acceptance:{artifact_reference:source.reference,input_reference:prepared.reference,direction_reference:direction.reference,
      request_reference:compiled.reference,video_attempt_id:f.media,predecessor_take_id:prior?.id??null}};
  const candidate=await add(candidateBody),all=await facts(f);
  const attempt=all.attempts.find(a=>a.id===f.media),wallet=(await db.query("select * from morpheuswire_media_item_charges where metadata->>'production_attempt_id'=$1",[f.media])).rows[0];
  const check=(await db.query('select * from morpheuswire_media_contract_checks where attempt_id=$1',[f.media])).rows[0];
  // REST to_jsonb uses ISO timestamptz strings; round-trip through SQL produces the exact row representation.
  const audioPCM={sample_rate:48000,channels:1,sample_count:48000,sample_width_bytes:2};
  const full={source_sha256:source.reference.sha256,all_packets_decoded:true,requested_video_fps:24,measured_media:{duration_ms:1000},
    audio_pcm:audioPCM,pcm_timeline_origin_seconds:'0.000000'};
  const selected={project_id:f.project,user_id:owner,run_id:f.run,clip_id:f.target,source_reference:source.reference,
    candidate_reference:candidate.reference,director_input_reference:prepared.reference,direction_reference:direction.reference,compiled_request_reference:compiled.reference};
  const projection={format:'ms.machine_multivideo_projection/v1',requested_video_fps:24,selection:selected,
    videos:[{video_index:1,role:'current',clip_id:f.target,reference:source.reference,full_media_evidence:full},...temporal],images:[image.reference],
    archive_index:entries.map(e=>({reference:e.reference,role:e.role,byte_size:e.bytes})),
    attachment_partition:[{original_image_index:1,original_attachment:attachment,representation:'original_still',provider_image_index:1},
      ...temporal.map((v,n)=>({original_image_index:n+2,original_attachment:extraAttachments[n],representation:'verified_full_video_source',
        bindings:[{video_index:v.video_index,video_reference:v.reference,video_role:v.role,sample:v.sample_proof.samples[0]}]}))],
    source_rows:{current_candidate_original_json:candidate.raw,director_input_original_json:prepared.raw,direction_original_json:direction.raw,paid_director_request_original_json:paidDirector.raw,
      predecessor:prior,rejected_authority:rejectedRow?{kind:rejected,row:rejectedRow}:null,
      ...(rejectedCandidate?{rejected_candidate_original_json:rejectedCandidate.raw}:{})},
    semantic_context:{director_input:director,direction:directionBody,current_historical_observation:null},
    independent_audio_scope:{video_index:1,source_reference:source.reference}};
  const body={format:'ms.machine_av_archive/v1',project_id:f.project,owner_user_id:owner,run_id:f.run,group_id:f.group,
    clip_id:f.target,director_attempt_id:f.director,media_attempt_id:f.media,revision_stamp:revision,
    candidate_reference:candidate.reference,director_input_reference:prepared.reference,direction_reference:direction.reference,
    request_reference:compiled.reference,source_reference:source.reference,projection,
    copies:entries.map(e=>({source_reference:e.reference,copied_reference:e.reference,role:e.role,byte_size:e.bytes})),
    source_authentication:{run:await rowJSON('morpheuswire_production_runs','run_id',f.run),attempt:await rowJSON('morpheuswire_production_attempts','id',attempt.id),
      wallet:await rowJSON('morpheuswire_media_item_charges','id',wallet.id),media_contract:await rowJSON('morpheuswire_media_contract_checks','attempt_id',check.attempt_id)},
    video_references:[source.reference,...temporal.map(v=>v.reference)],image_references:[image.reference],audio_reference:pcm.reference,
    audio_pcm:audioPCM,pcm_timeline_origin_seconds:'0.000000'};
  const archived=await exactAsset(f,body);f.archive=archived;f.archiveBody=body;
  f.observerInputs=[await exactAsset(f,{profile:AV,archive:archived.reference}),await exactAsset(f,{profile:AUDIO,archive:archived.reference})];
  return f;
}
function reserveObserver(f,index=1){const spec=f.specs[index];return [f.run,owner,spec.attempt_id,f.target+(index===0?':full_av_observer':':full_audio_observer'),
  sha,spec.tariff_snapshot,revision,f.observerInputs[index].reference,f.usage,f.group,f.archive.reference,f.archive.raw,f.job,f.fence,1];}
async function finishObserver(f,index=1,{inputs=10,outputs=5,seconds=1.25}={}) {
  const args=reserveObserver(f,index);await rpc('reserve_machine_av_observation',args);
  const attempt=args[2];assert.equal((await rpc('begin_machine_av_observation',[f.run,owner,attempt,f.job,f.fence,1,sha])).may_submit,true);
  const id=randomUUID(),response=await exactAsset(f,{id,status:'succeeded'},'observation'),output=await exactAsset(f,{full:'Exact inspection report'},'observation');
  await rpc('record_production_receipt',[f.run,owner,attempt,sha,id,{provider:'replicate',request_id:id,response_digest:sha}]);
  await rpc('record_production_response',[f.run,owner,attempt,sha,id,response.reference]);
  const usage={basis:'provider_metrics_at_authorized_tariff',request_profile_id:f.specs[index].request_profile_id,evidence_sha256:evidenceSha};
  if(index===0){const ir=inputs<=200000?2:4,or=inputs<=200000?12:18;Object.assign(usage,{metrics:{token_input_count:inputs,token_output_count:outputs},
    input_tokens:inputs,output_tokens:outputs,input_micro_usd_per_token:ir,output_micro_usd_per_token:or,actual_micro_usd:inputs*ir+outputs*or});}
  else Object.assign(usage,{metrics:{predict_time:seconds},compute_seconds:String(seconds),hardware:'gpu-l40s',micro_usd_per_second:975,actual_micro_usd:Math.ceil(seconds*975)});
  const settle=[f.run,owner,attempt,usage.actual_micro_usd,0,'delivered',output.reference.artifact_id,
    {request_id:id,status:'succeeded',response_digest:response.reference.sha256,actual_micro_usd:usage.actual_micro_usd,actual_generated_ms:0},usage];
  const completed=await rpc('settle_machine_av_observation',settle);return {args,settle,completed};
}
test('redemption needs actual complete media/source, then transfers one hold without counting twice',async()=>{
  const f=await paidSource(await automatic()),before=await allFacts(f),args=reserveObserver(f);
  const attempt=await rpc('reserve_machine_av_observation',args),after=await allFacts(f);
  assert.equal(attempt.usage_job_id,f.usage);assert.equal(after.budget.held_micro_usd,before.budget.held_micro_usd);
  assert.deepEqual(after.budget.counters,before.budget.counters);assert.deepEqual(await rpc('reserve_machine_av_observation',args),attempt);
});
test('Gemini cannot spend before the exact blind transcript settles',async()=>{
  const f=await paidSource(await automatic()),before=await allFacts(f);
  await assert.rejects(rpc('reserve_machine_av_observation',reserveObserver(f,0)),/settled_blind_transcript_required/);assert.deepEqual(await allFacts(f),before);
  await finishObserver(f);await rpc('reserve_machine_av_observation',reserveObserver(f,0));
});
test('both measured observer costs settle once with exact replay and original usage attribution',async()=>{
  const f=await paidSource(await automatic()),audio=await finishObserver(f),av=await finishObserver(f,0);
  const after=await allFacts(f);assert.equal(after.budget.held_micro_usd,0);
  assert.equal(after.budget.committed_micro_usd,101+1219+80);assert.equal(after.budget.counters.agent_call_cap,3);
  assert.deepEqual(await rpc('settle_machine_av_observation',audio.settle),audio.completed);
  assert.deepEqual(await rpc('settle_machine_av_observation',av.settle),av.completed);assert.deepEqual(await allFacts(f),after);
});

async function replaceCanceled(f,index) {
  const old=f.specs[index].attempt_id;
  f.observerRoots??={};const root=f.observerRoots[index]??old;f.observerRoots[index]=root;
  const next=(await db.query("select extensions.uuid_generate_v5($1,'resume-after-owner-stop:'||$2) as id",[root,old])).rows[0].id;
  f.specs[index]={...f.specs[index],attempt_id:next};f.groupArgs[10]=f.specs;
  f.observerInputs[index]=await exactAsset(f,{profile:f.specs[index].request_profile_id,archive:f.archive.reference,attempt_id:next});
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=false where id=$1',[f.job]);
  return {old,next};
}
test('Stop after bought media retains both untouched future observer allocations',async()=>{
  const f=await paidSource(await automatic()),before=await allFacts(f);await stop(f);const after=await allFacts(f);
  assert.equal(after.budget.held_micro_usd,6000000);assert.equal(after.budget.committed_micro_usd,before.budget.committed_micro_usd);
  assert.equal(after.slots.filter(s=>s.state==='held').length,2);
});
test('Stop after complete Whisper only cancels unsubmitted Gemini; successor redeems once without rebuying audio',async()=>{
  const f=await paidSource(await automatic()),audio=await finishObserver(f);await rpc('reserve_machine_av_observation',reserveObserver(f,0));
  await stop(f);const stopped=await allFacts(f);assert.equal(stopped.budget.held_micro_usd,0);
  const {old,next}=await replaceCanceled(f,0);const group=await rpc('ensure_machine_av_commitment',f.groupArgs);
  assert.equal(group.slots[0].attempt_id,next);assert.equal(group.slots[0].previous_attempt_id,old);
  assert.equal(group.slots[1].attempt_id,audio.args[2]);assert.equal(group.slots[1].state,'redeemed');
  await finishObserver(f,0);const after=await allFacts(f);
  assert.equal(after.budget.held_micro_usd,0);assert.equal(after.budget.committed_micro_usd,1400);
  assert.equal(after.attempts.filter(a=>a.target_id.endsWith(':full_audio_observer')).length,1);
  assert.equal(after.slots.length,3);assert.equal(after.budget.counters.agent_call_cap,3);
});
test('unknown Whisper submission retains pair money and cannot acquire a replacement identity',async()=>{
  const f=await paidSource(await automatic()),args=reserveObserver(f);await rpc('reserve_machine_av_observation',args);
  const binding=[f.run,owner,args[2],f.job,f.fence,1,sha];assert.equal((await rpc('begin_machine_av_observation',binding)).may_submit,true);
  await stop(f);const before=await allFacts(f);assert.equal(before.budget.held_micro_usd,6000000);
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=false where id=$1',[f.job]);
  const changed=structuredClone(f.groupArgs);changed[10][1].attempt_id=randomUUID();
  await assert.rejects(rpc('ensure_machine_av_commitment',changed),/slot_conflict/);assert.deepEqual(await allFacts(f),before);
  assert.equal((await rpc('begin_machine_av_observation',binding)).may_submit,false);
  assert.equal((await rpc('reserve_machine_av_observation',args)).id,args[2]);
});
for(const [name,mutate,pattern] of [
  ['archive bytes',f=>f.archive.raw+=' ',/exact_archive_bytes_required/],
  ['owned source wallet',f=>f.archiveBody.source_authentication.wallet.actual_cost_usd=0,/actual_source_wallet_required/],
  ['source attempt',f=>f.archiveBody.source_authentication.attempt.provider_request_id='altered',/actual_source_attempt_required/],
  ['omit original image',f=>{f.archiveBody.projection.attachment_partition=[];},/archive_bound/],
  ['sample relabel',f=>{f.archiveBody.projection.attachment_partition[0].representation='verified_full_video_source';},/sample_only_partition_required/],
  ['full source bound',f=>f.archiveBody.projection.videos[0].full_media_evidence.measured_media.duration_ms=16000,/source_duration_bound/],
  ['director input',f=>f.archiveBody.projection.semantic_context.director_input.task_json='omitted source',/exact_director_context_required/],
  ['direction',f=>f.archiveBody.projection.semantic_context.direction.envelope.result.full='changed dialogue',/exact_director_context_required/],
  ['audio scope',f=>f.archiveBody.projection.independent_audio_scope.video_index=2,/combined_or_audio_scope/],
  ['PCM transform',f=>f.archiveBody.audio_pcm={...f.archiveBody.audio_pcm,sample_count:1},/exact_current_pcm_required/],
]) test('first observer reserve refuses changed '+name+' without consuming earmarks',async()=>{
  const f=await paidSource(await automatic());mutate(f);
  if(name!=='archive bytes')f.archive=await exactAsset(f,f.archiveBody);
  const before=await allFacts(f);await assert.rejects(rpc('reserve_machine_av_observation',reserveObserver(f)),pattern);
  assert.deepEqual(await allFacts(f),before);
});
test('cold registered archive survives later source row changes; second slot cannot change archive',async()=>{
  const f=await paidSource(await automatic());await finishObserver(f);
  await db.query("update morpheuswire_production_attempts set updated_at=updated_at+interval '1 second' where id=$1",[f.media]);
  await rpc('reserve_machine_av_observation',reserveObserver(f,0));
  const alternate=await exactAsset(f,{...f.archiveBody,extra:'different'}),args=reserveObserver(f,0);args[10]=alternate.reference;args[11]=alternate.raw;
  await assert.rejects(rpc('reserve_machine_av_observation',args),/request_binding_conflict/);
});
for(const [name,index,value] of [['usage',8,randomUUID()],['owner',1,other],['fence',13,randomUUID()],['group',9,randomUUID()],['tariff',5,tariff]])
 test('redemption '+name+' refusal rolls back both ledgers',async()=>{
  const f=await paidSource(await automatic()),args=reserveObserver(f),before=await allFacts(f);args[index]=value;
  await assert.rejects(rpc('reserve_machine_av_observation',args),/production_|machine_av_/);assert.deepEqual(await allFacts(f),before);
 });
test('direct generic AV reservations cannot bypass grouped redemption',async()=>{
  const f=await paidSource(await automatic()),before=await allFacts(f),spec=f.specs[1];
  await assert.rejects(rpc('reserve_production_request',[f.run,owner,spec.attempt_id,f.target+':full_audio_observer','agent',false,sha,
    spec.tariff_snapshot,revision,200000,0,'normal',f.input]),/bound_slot_required/);assert.deepEqual(await allFacts(f),before);
});
test('additional held purposes count against generic and legacy Grok reservations',async()=>{
  const f=await automatic({contract_repair_call_cap:2});f.groupArgs[10].forEach(s=>{s.repair=true;s.purpose='contract_repair';});
  await rpc('ensure_machine_av_commitment',f.groupArgs);const before=await allFacts(f),id=randomUUID();
  await assert.rejects(rpc('reserve_director_request',[f.run,owner,id,'other:director','agent',true,sha,tariff,revision,10000,0,'contract_repair',f.input,f.usage]),/purpose_capacity_required/);
  assert.deepEqual(await allFacts(f),before);
});
for(const [name,mutate] of [['cost',v=>v[3]++],['invoice',v=>v[8].metrics.invoice_total=1],['other profile',v=>v[8].request_profile_id=AV],
  ['usage shape',v=>v[8].extra=0],['receipt',v=>v[7].response_digest='b'.repeat(64)]])
 test('settled replay rejects altered '+name+' without changing original costs',async()=>{
  const f=await paidSource(await automatic()),paid=await finishObserver(f),args=structuredClone(paid.settle),before=await allFacts(f);mutate(args);
  await assert.rejects(rpc('settle_machine_av_observation',args),/av_|production_/);assert.deepEqual(await allFacts(f),before);
 });
test('service cannot mutate groups/slots or call private validation and legacy renamed helpers',async()=>{
  for(const name of ['morpheuswire_machine_av_groups','morpheuswire_machine_av_slots']){
    const row=(await db.query("select has_table_privilege('service_role',$1,'INSERT') i,has_table_privilege('service_role',$1,'UPDATE') u,has_table_privilege('service_role',$1,'DELETE') d",[name])).rows[0];
    assert.deepEqual(row,{i:false,u:false,d:false});
  }
  const rows=(await db.query(`select proname,has_function_privilege('service_role',oid,'EXECUTE') allowed from pg_proc where proname in
    ('morpheuswire_machine_av_tariff','morpheuswire_machine_av_group_result','morpheuswire_require_machine_av_archive','morpheuswire_stop_before_machine_av')`)).rows;
  assert.equal(rows.length,4);assert.ok(rows.every(r=>r.allowed===false));
});

test('Stop before any observer request can re-earmark the same logical IDs with append-only allocation history',async()=>{
  const f=await automatic();await rpc('ensure_machine_av_commitment',f.groupArgs);await stop(f);
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=false where id=$1',[f.job]);
  const g=await rpc('ensure_machine_av_commitment',f.groupArgs),all=await allFacts(f);
  assert.equal(g.slots.length,2);assert.equal(all.slots.length,4);assert.equal(all.attempts.length,0);
  assert.equal(all.slots.filter(s=>s.state==='canceled').length,2);assert.equal(all.budget.held_micro_usd,6000000);
  assert.deepEqual(g.slots.map(s=>s.attempt_id),[f.av,f.audio]);
});

for(const options of [{predecessor:true},{rejected:'owner_review'},{rejected:'machine_verdict'},
  {predecessor:true,rejected:'owner_review'},{predecessor:true,rejected:'machine_verdict'}])
 test('exact current/prior/rejected source association '+JSON.stringify(options),async()=>{
  const f=await paidSource(await automatic(),options);await finishObserver(f);await finishObserver(f,0);
  const after=await allFacts(f);assert.equal(after.budget.held_micro_usd,0);assert.equal(after.budget.committed_micro_usd,1400*(options.predecessor?2:1));
  assert.equal(f.archiveBody.projection.attachment_partition.length,f.archiveBody.projection.semantic_context.director_input.attachments.length);
  assert.equal(f.archiveBody.video_references.length,1+Number(Boolean(options.predecessor))+Number(Boolean(options.rejected)));
 });

for(const [name,mutate,pattern] of [
  ['prior video',f=>f.archiveBody.projection.source_rows.predecessor.record.artifact=f.archiveBody.source_reference,/predecessor_video_identity_required/],
  ['prior row',f=>f.archiveBody.projection.source_rows.predecessor.board_revision='invented',/actual_predecessor_required/],
  ['prior slot',async f=>db.query('update morpheuswire_production_clip_slots set accepted_take_id=null where run_id=$1 and clip_id=$2',[f.run,'prior-clip']),/current_predecessor_required/],
  ['rejected candidate',f=>f.archiveBody.projection.source_rows.rejected_candidate_original_json+=' ',/rejected_video_candidate_hash_required/],
  ['rejected authority',f=>f.archiveBody.projection.source_rows.rejected_authority.row.id=randomUUID(),/actual_rejected_authority_required/],
  ['sample video binding',f=>f.archiveBody.projection.attachment_partition[1].bindings[0].video_index=3,/exact_sample_provenance_required/],
  ['sample pixels',f=>f.archiveBody.projection.attachment_partition[1].bindings[0].sample.decoded_pixels_equal=false,/exact_sample_provenance_required/],
  ['absent sample proof',f=>delete f.archiveBody.projection.videos[1].sample_proof.samples,/exact_sample_provenance_required/],
  ['paid director bytes',f=>f.archiveBody.projection.source_rows.paid_director_request_original_json+=' ',/exact_paid_director_input_required/],
]) test('complete three-source archive refuses changed '+name,async()=>{
  const f=await paidSource(await automatic(),{predecessor:true,rejected:'machine_verdict'});await mutate(f);
  f.archive=await exactAsset(f,f.archiveBody);const before=await allFacts(f);
  await assert.rejects(rpc('reserve_machine_av_observation',reserveObserver(f)),pattern);assert.deepEqual(await allFacts(f),before);
});

test('two successive canceled Gemini requests retain the original deterministic namespace and completed transcript',async()=>{
  const f=await paidSource(await automatic());await finishObserver(f);const original=f.av;
  for(let generation=1;generation<=2;generation++) {
    await rpc('reserve_machine_av_observation',reserveObserver(f,0));await stop(f);
    const {old,next}=await replaceCanceled(f,0);
    const expected=(await db.query("select extensions.uuid_generate_v5($1,'resume-after-owner-stop:'||$2) as id",[original,old])).rows[0].id;
    assert.equal(next,expected);const g=await rpc('ensure_machine_av_commitment',f.groupArgs);
    assert.equal(g.slots[0].attempt_id,next);assert.equal(g.slots[1].attempt_id,f.audio);
  }
  await finishObserver(f,0);const after=await allFacts(f);assert.equal(after.slots.length,4);
  assert.equal(after.budget.committed_micro_usd,1400);assert.equal(after.budget.held_micro_usd,0);
});

test('all other installed function bodies, security modes and ACLs are unchanged after composition',async()=>{
  assert.ok(legacyDefinitions.length>70);
  for(const prior of legacyDefinitions) {
    const actual=(await db.query('select oid::regprocedure::text as signature,pg_get_functiondef(oid) as body,prosecdef,proacl::text as acl from pg_proc where oid=$1::regprocedure',[prior.signature])).rows[0];
    assert.deepEqual(actual,prior,prior.signature);
  }
});

for(const category of ['image','video']) test('legacy '+category+' single Grok allocation still redeems on the complete composed schema',async()=>{
  const f=await fresh({category});await rpc('ensure_observer_commitment',f.ensure);
  await rpc('reserve_director_request',reasoning(f));await rpc('reserve_media_request',media(f));
  const before=await allFacts(f),result=await rpc('reserve_director_request',reasoning(f,'observer')),after=await allFacts(f);
  assert.equal(after.allocations[0].state,'redeemed');assert.equal(after.groups.length,0);
  assert.equal(after.budget.held_micro_usd,before.budget.held_micro_usd);assert.deepEqual(after.budget.counters,before.budget.counters);
  assert.deepEqual(await rpc('reserve_director_request',reasoning(f,'observer')),result);
});

test('unknown director submission retains both untouched observer earmarks on Stop',async()=>{
  const f=await automatic();await rpc('ensure_machine_av_commitment',f.groupArgs);
  await rpc('reserve_director_request',reasoning(f));await beginDirector(f);await stop(f);
  const after=await allFacts(f);assert.equal(after.budget.held_micro_usd,6010000);
  assert.equal(after.slots.filter(s=>s.state==='held').length,2);
});

test('canceled-before-POST director keeps the uncreated media ID and appends exact pair generations',async()=>{
  const f=await automatic(),original=f.director;let priorGroup=null;
  for(let generation=0;generation<3;generation++) {
    const g=await rpc('ensure_machine_av_commitment',f.groupArgs);assert.equal(g.previous_group_id,priorGroup);
    assert.equal(g.media_attempt_id,f.media);await rpc('reserve_director_request',reasoning(f));await stop(f);
    assert.equal((await allFacts(f)).budget.held_micro_usd,0);priorGroup=g.id;
    f.director=(await db.query("select extensions.uuid_generate_v5($1,'resume-after-owner-stop:'||$2) as id",[original,f.director])).rows[0].id;
    f.group=(await db.query("select extensions.uuid_generate_v5($1,'ms.machine_av_commitment/v1:'||$2) as id",[f.media,f.director])).rows[0].id;
    f.groupArgs[2]=f.group;f.groupArgs[4]=f.director;
    await db.query('update morpheuswire_pipeline_jobs set cancel_requested=false where id=$1',[f.job]);
  }
  const g=await rpc('ensure_machine_av_commitment',f.groupArgs),after=await allFacts(f);
  assert.equal(g.previous_group_id,priorGroup);assert.equal(after.groups.length,4);assert.equal(after.slots.length,8);
  assert.equal(after.attempts.length,3);assert.equal(after.budget.held_micro_usd,6000000);
});

test('a different director cannot abandon an existing held pair under the same media identity',async()=>{
  const f=await automatic();await rpc('ensure_machine_av_commitment',f.groupArgs);const args=structuredClone(f.groupArgs);
  args[4]=randomUUID();args[2]=(await db.query("select extensions.uuid_generate_v5($1,'ms.machine_av_commitment/v1:'||$2) as id",[f.media,args[4]])).rows[0].id;
  const before=await allFacts(f);await assert.rejects(rpc('ensure_machine_av_commitment',args),/machine_av_/);assert.deepEqual(await allFacts(f),before);
});

test('first AV POST rechecks settled audio accounting through both machine and generic begin paths',async()=>{
  const f=await paidSource(await automatic());await finishObserver(f);await rpc('reserve_machine_av_observation',reserveObserver(f,0));
  // Simulate unavailable accounting evidence after reserve; no provider call
  // may start while the required settled transcript proof cannot be read.
  await db.exec('reset role');await db.query('delete from morpheuswire_token_usage where id=$1',[f.audio]);await db.exec('set role service_role');
  const before=await allFacts(f),args=[f.run,owner,f.av,f.job,f.fence,1,sha];
  for(const name of ['begin_machine_av_observation','begin_director_request']) {
    await assert.rejects(rpc(name,args),/settled_blind_transcript_required/);assert.deepEqual(await allFacts(f),before);
  }
});

test('completed director facts survive release of untouched observations after a canceled media reservation',async()=>{
  const f=await automatic();await rpc('ensure_machine_av_commitment',f.groupArgs);await rpc('reserve_director_request',reasoning(f));await beginDirector(f);
  const provider=randomUUID(),response=await exactAsset(f,{id:provider,status:'succeeded'},'observation'),output=await exactAsset(f,{full:'purchased planning'},'observation');
  await rpc('record_production_receipt',[f.run,owner,f.director,sha,provider,{request_id:provider,provider:'xai',response_digest:sha}]);
  await rpc('record_production_response',[f.run,owner,f.director,sha,provider,response.reference]);
  await rpc('settle_director_request',[f.run,owner,f.director,1,0,'delivered',output.reference.artifact_id,
    {request_id:provider,status:'succeeded',response_digest:response.reference.sha256,actual_micro_usd:1,actual_generated_ms:0},
    {cost_in_usd_ticks:10000,input_tokens:1,output_tokens:1}]);
  const original=await rowJSON('morpheuswire_production_attempts','id',f.director);await rpc('reserve_media_request',media(f));await stop(f);
  const oldMedia=f.media;
  assert.deepEqual(await rowJSON('morpheuswire_production_attempts','id',f.director),original);
  assert.equal((await allFacts(f)).budget.held_micro_usd,0);
  f.media=(await db.query("select extensions.uuid_generate_v5($1::uuid,'resume-after-owner-stop:'||$1::uuid::text) as id",[oldMedia])).rows[0].id;
  f.group=(await db.query("select extensions.uuid_generate_v5($1,'ms.machine_av_commitment/v1:'||$2) as id",[f.media,f.director])).rows[0].id;
  f.groupArgs[2]=f.group;f.groupArgs[5]=f.media;
  await db.query('update morpheuswire_pipeline_jobs set cancel_requested=false where id=$1',[f.job]);
  await rpc('ensure_machine_av_commitment',f.groupArgs);await rpc('reserve_media_request',media(f));
  const after=await allFacts(f);assert.equal(after.budget.committed_micro_usd,1);assert.equal(after.budget.held_micro_usd,6015000);
  assert.equal(after.groups.length,2);assert.deepEqual(await rowJSON('morpheuswire_production_attempts','id',f.director),original);
});

test('a canceled media row without an exact owner-Stop marker cannot release the paired earmarks',async()=>{
  const f=await automatic();await rpc('ensure_machine_av_commitment',f.groupArgs);await rpc('reserve_media_request',media(f));
  await rpc('cancel_production_attempt',[f.run,owner,f.media]);
  const mediaRow=await rowJSON('morpheuswire_production_attempts','id',f.media);
  assert.equal(mediaRow.status,'canceled');assert.equal(mediaRow.stopped_before_submission,null);
  const before=await allFacts(f);await stop(f);const after=await allFacts(f);
  assert.equal(after.budget.held_micro_usd,6000000);assert.deepEqual(after.slots,before.slots);
  assert.deepEqual(after.budget.counters,before.budget.counters);
});
