import {after, before, test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createHash, randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

let db, fixture;
const ref = id => ({artifact_id:id,sha256:'a'.repeat(64),media_type:'application/json',durable_uri:'supabase://test/'+id});
const digest = text => createHash('sha256').update(text).digest('hex');
async function saveDocument(document, role='manifest') {
  const canonical=JSON.stringify(document), reference=ref(randomUUID());
  reference.sha256=digest(canonical);
  await db.query(`insert into morpheuswire_project_assets
    (id,project_id,asset_kind,metadata,byte_size,content_type,checksum_sha256,
      storage_bucket,storage_object_path)
    values ($1,'project','ms_artifact',$2,$3,'application/json',$4,'test',$5)`,
    [reference.artifact_id,{namespace:'production',role},Buffer.byteLength(canonical),
      reference.sha256,reference.artifact_id]);
  return {reference,canonical};
}

before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create table morpheuswire_production_budgets(
      id uuid primary key,owner_user_id uuid,project_id text,state text,revision_stamp jsonb,
      committed_micro_usd bigint default 0,held_micro_usd bigint default 0,
      normal_committed_micro_usd bigint default 0,normal_held_micro_usd bigint default 0,
      counters jsonb default '{"agent_call_cap":0}',
      plan jsonb default '{"format":"ms.spend_authorization/v1","authorized_micro_usd":10000,"runaway_request_fuse":10}',
      updated_at timestamptz);
    create table morpheuswire_production_runs(
      run_id uuid primary key,owner_user_id uuid,project_id text,status text,context jsonb);
    create table morpheuswire_production_attempts(
      id uuid primary key,run_id uuid,category text,target_id text,revision_stamp jsonb,
      status text,outcome text,actual_micro_usd bigint,provider_request_id text,
      response_manifest jsonb,terminal_receipt jsonb,artifact_id uuid,
      usage_job_id uuid,input_manifest jsonb,request_digest text,media_wallet jsonb);
    create table morpheuswire_media_item_charges(
      id uuid primary key,status text,user_id uuid,project_id text,item_id text,
      input_hash text,provider_request_id text,artifact_content_hash text);
    create table morpheuswire_token_usage(id uuid,usage_job_id uuid,user_id uuid,
      project_id text,metadata jsonb);
    create table morpheuswire_pipeline_jobs(
      id uuid primary key,project_id text,owner_user_id uuid,
      status text,job_key text,payload jsonb,cancel_requested boolean);
    create table user_projects(id text primary key,owner_user_id uuid);
    create table morpheuswire_production_director_moments(
      id uuid primary key,run_id uuid,position bigint,decision_reference jsonb,generated_media_id uuid);
    create table morpheuswire_production_clip_slots(
      run_id uuid,clip_id text,position int,intent_sha256 text,generated_media_id uuid);
    create table morpheuswire_production_frame_slots(
      run_id uuid,frame_id text,position int,intent_sha256 text,generated_media_id uuid);
    create table morpheuswire_production_generated_media(
      id uuid primary key,run_id uuid,target_kind text,target_id text,
      director_moment_id uuid,predecessor_id uuid,intent_sha256 text,operation text,
      input_reference jsonb,direction_reference jsonb,artifact_reference jsonb,
      provider_receipt jsonb,observation_reference jsonb,record jsonb,
      job_id uuid,fence_token uuid,fence_version bigint);
    create table morpheuswire_production_generated_media_current(
      run_id uuid,target_kind text,target_id text,generated_media_id uuid,
      updated_at timestamptz,primary key(run_id,target_kind,target_id));
    create table morpheuswire_outbox_events(
      run_id uuid,stage_key text,event_type text,payload jsonb);
    create table morpheuswire_project_execution_fences(
      project_id text,status text,lease_token uuid,fence_version bigint,
      owner_job_id uuid,expires_at timestamptz);
    create table morpheuswire_project_assets(id uuid primary key,project_id text,
      asset_kind text,metadata jsonb,byte_size bigint,content_type text,
      checksum_sha256 text,storage_bucket text,storage_object_path text);
    create table morpheuswire_av_report_normalizations(
      attempt_id uuid primary key,run_id uuid,original_reference jsonb,
      report_reference jsonb,response_reference jsonb,actor text);
    create table morpheuswire_av_observation_authorizations(
      attempt_id uuid,run_id uuid,approval jsonb);
    `);
  const claimSource=await readFile(new URL('../../supabase/migrations/20260905183000_ms_paid_recovery_claim.sql',import.meta.url),'utf8');
  const claimGate=claimSource.match(/create function public\.morpheuswire_validate_paid_recovery_claim\([\s\S]*?end; \$\$;/)?.[0];
  assert.ok(claimGate,'canonical paid recovery claim validator found');
  await db.exec(claimGate);
  const frameCommitSource=await readFile(new URL('../../supabase/migrations/20260922190000_ms_frame_director_turn_state.sql',import.meta.url),'utf8');
  const frameCommit=frameCommitSource.match(/create or replace function public\.morpheuswire_commit_selected_moment\([\s\S]*?end; \$\$;/)?.[0];
  assert.ok(frameCommit,'canonical selected moment commit found');
  await db.exec(frameCommit);
  const clipCommitSource=await readFile(new URL('../../supabase/migrations/20260922150000_ms_generated_media_facts.sql',import.meta.url),'utf8');
  const clipCommit=clipCommitSource.match(/create or replace function public\.morpheuswire_commit_generated_media\([\s\S]*?end; \$\$;/)?.[0];
  assert.ok(clipCommit,'canonical generated media commit found');
  await db.exec(clipCommit);
  const productionRuns=await readFile(new URL('../../supabase/migrations/20260905170000_ms_production_runs.sql',import.meta.url),'utf8');
  const assetGate=productionRuns.match(/create function public\.morpheuswire_assert_production_artifact\([\s\S]*?end; \$\$;/)?.[0];
  assert.ok(assetGate,'production asset validator found');
  await db.exec(assetGate);
  const automaticPolicy=await readFile(new URL('../../supabase/migrations/20260907045000_ms_automatic_production_policy.sql',import.meta.url),'utf8');
  const automaticDocument=automaticPolicy.match(/create function public\.morpheuswire_automatic_document\([\s\S]*?end; \$\$;/)?.[0];
  assert.ok(automaticDocument,'production automatic document validator found');
  await db.exec(automaticDocument);
  const planSource=await readFile(new URL('../../supabase/migrations/20260911070000_ms_spend_plan_classification.sql',import.meta.url),'utf8');
  for (const name of ['morpheuswire_plan_runaway_fuse','morpheuswire_plan_repair_hold']) {
    const fn=planSource.match(new RegExp(`create or replace function public\\.${name}\\([\\s\\S]*?\\$\\$;`))?.[0];
    assert.ok(fn,`${name} found`);
    await db.exec(fn);
  }
  const categorySource=await readFile(new URL('../../supabase/migrations/20260915090000_ms_plan_category_fuse.sql',import.meta.url),'utf8');
  const categoryGate=categorySource.match(/create or replace function public\.morpheuswire_plan_category_fuse\([\s\S]*?\$\$;/)?.[0];
  assert.ok(categoryGate,'current category fuse found');
  await db.exec(categoryGate);
  const avNormalization=await readFile(new URL('../../supabase/migrations/20260907062000_ms_av_report_normalization.sql',import.meta.url),'utf8');
  const avGate=avNormalization.match(/CREATE OR REPLACE FUNCTION public\.morpheuswire_require_clip_av_evidence\([\s\S]*?end; \$function\$;/)?.[0];
  assert.ok(avGate,'production full audiovisual settlement validator found');
  await db.exec(avGate);
  await db.exec(await readFile(new URL('../../supabase/migrations/20261004023955_ms_observed_generated_media_gate.sql',import.meta.url),'utf8'));

  const run=randomUUID(), owner=randomUUID(), job=randomUUID(), fence=randomUUID();
  const media=randomUUID(), director=randomUUID(), observer=randomUUID(), wallet=randomUUID();
  const output=randomUUID(), direction=randomUUID(), observed=randomUUID(), paidRequest=randomUUID(), observerInput=randomUUID();
  const generated=randomUUID(), moment=randomUUID(), usage=randomUUID();
  const revision={board_revision:'board-before'};
  const refs={artifact:ref(output),direction:ref(direction),observation:ref(observed),
    request:ref(randomUUID()),directorInput:ref(randomUUID()),paidRequest:ref(paidRequest),
    observerInput:ref(observerInput)};
  refs.artifact.media_type='image/png';
  const observationId=randomUUID();
  const record={format:'morpheus.generated_media/v1',target_id:'decision-1',
    intent_sha256:'b'.repeat(64),operation:'generate',predecessor_id:null,
    artifact:refs.artifact,direction:refs.direction,input:refs.directorInput,
    request_reference:refs.request,observation:refs.observation,
    provider_receipt:{media_attempt_id:media,director_attempt_id:director,observer_attempt_id:observer},
    machine_acceptance:{format:'morpheus.machine_generated_acceptance/v1',decision:'accept',
      actor:'machine',reviewer_user_id:null,observation_id:observationId}};
  const observerInputDocument={format:'morpheus.observer_input/v1',task_json:JSON.stringify({
    director_input_reference:refs.directorInput,
    TARGET:{artifact:refs.artifact,intent_id:'decision-1',observation_id:observationId,
      selected_moment:{decision_id:'decision-1',chronology_context:{}}},
    CALL:{context_manifest:{context_manifest_id:'context-1'}},
    SOURCE_CONTEXT:{TARGET_FRAME:{turn_id:'turn-1'}}})};
  const observerRequestDocument={format:'morpheus.paid_observer/v1',input_reference:refs.observerInput,
    request_digest:'request-hash',target_id:'decision-1:observer',revision_stamp:revision};
  const observationDocument={observation_id:observationId,artifact_id:output,
    intent_id:'decision-1',modality:'still',context_manifest_id:'context-1',
    recommendation:'accept',differences:[],uncertainties:[],
    evidence:[{artifact_id:output,timestamp_ms:null}],
    observed_state:{kind:'frame'}};
  for (const [reference,document] of [[refs.observerInput,observerInputDocument],
      [refs.paidRequest,observerRequestDocument],[refs.observation,observationDocument]]) {
    const canonical=JSON.stringify(document);
    reference.sha256=digest(canonical);
    await db.query(`insert into morpheuswire_project_assets
      (id,project_id,asset_kind,metadata,byte_size,content_type,checksum_sha256,
        storage_bucket,storage_object_path)
      values ($1,'project','ms_artifact',$2,$3,'application/json',$4,'test',$5)`,
      [reference.artifact_id,{namespace:'production',role:
        reference===refs.observation?'observation':'manifest'},
      Buffer.byteLength(canonical),reference.sha256,reference.artifact_id]);
  }
  const proof={observer_attempt_id:observer,
    observer_input_canonical:JSON.stringify(observerInputDocument),
    observer_request_canonical:JSON.stringify(observerRequestDocument),
    observation_canonical:JSON.stringify(observationDocument)};
  await db.query(`insert into morpheuswire_production_budgets
    (id,owner_user_id,project_id,state,revision_stamp) values ($1,$2,'project','authorized',$3)`,
    [run,owner,revision]);
  await db.query(`insert into morpheuswire_production_runs
    (run_id,owner_user_id,project_id,status,context)
    values ($1,$2,'project','ready',$3)`,[run,owner,{format:'ms.director_runtime/v1',mode:'ms.director'}]);
  await db.query(`insert into user_projects(id,owner_user_id) values ('project',$1)`,[owner]);
  await db.query(`insert into morpheuswire_production_director_moments
    (id,run_id,position,decision_reference,generated_media_id)
    values ($1,$2,1,$3,null)`,
    [moment,run,{decision_id:'decision-1',reference:refs.direction,
      input_reference:refs.directorInput}]);
  await db.query(`insert into morpheuswire_production_clip_slots
    (run_id,clip_id,position,intent_sha256,generated_media_id)
    values ($1,'clip-1',1,$2,null)`,[run,'c'.repeat(64)]);
  await db.query(`insert into morpheuswire_project_execution_fences
    (project_id,status,lease_token,fence_version,owner_job_id,expires_at)
    values ('project','held',$1,1,$2,now()+interval '1 day')`,[fence,job]);
  await db.query(`insert into morpheuswire_project_assets
    (id,project_id,asset_kind,metadata,byte_size,content_type,checksum_sha256,
      storage_bucket,storage_object_path)
    values ($1,'project','ms_artifact',$2,123,'image/png',$3,'test',$4)`,
    [output,{namespace:'production',role:'frame'},refs.artifact.sha256,output]);
  await db.query(`insert into morpheuswire_pipeline_jobs
    (id,project_id,owner_user_id,status,job_key,payload,cancel_requested)
    values ($1,'project',$2,'running','frame_generation',$3,false)`,
    [job,owner,{ms_director:{run_id:run,mode:'ms.director'}}]);
  await db.query(`insert into morpheuswire_production_attempts
    (id,run_id,category,target_id,revision_stamp,status,outcome,actual_micro_usd,
      provider_request_id,response_manifest,terminal_receipt,artifact_id,usage_job_id,
      input_manifest,request_digest,media_wallet) values
    ($1,$2,'agent','decision-1:observer',$3,'complete','delivered',1,'provider-observer',$4,$5,$6,$7,$8,'request-hash',null),
    ($9,$2,'image','decision-1',$3,'complete','delivered',1,'provider-media',$4,$5,$10,$7,$11,'media-hash',$12),
    ($13,$2,'agent','turn-1:director',$3,'complete','delivered',1,'provider-director',$4,$5,$14,$7,$11,'director-hash',null)`,
    [observer,run,revision,ref(randomUUID()),{response_digest:'a'.repeat(64)},observed,usage,
      refs.paidRequest,media,output,refs.request,{item_charge_id:wallet},director,direction]);
  await db.query(`insert into morpheuswire_token_usage
    (id,usage_job_id,user_id,project_id,metadata) values ($1,$2,$3,'project',$4)`,
    [observer,usage,owner,{production_attempt_id:observer}]);
  await db.query(`insert into morpheuswire_media_item_charges
    (id,status,user_id,project_id,item_id,input_hash,provider_request_id,artifact_content_hash)
    values ($1,'settled',$2,'project','decision-1','media-hash','provider-media',$3)`,
    [wallet,owner,refs.artifact.sha256]);
  fixture={run,owner,job,fence,generated,moment,revision,record,proof};
});

after(async()=>db?.close());

async function commit() {
  const f=fixture;
  return db.query(`select morpheuswire_commit_observed_generated_media(
    $1,$2,$3,'frames','decision-1',$4,$5,'board-after',null,$6,$7,$8,$9,1) as result`,
    [f.run,f.owner,f.generated,f.moment,f.revision,f.record,f.proof,f.job,f.fence]);
}

test('preflight budgets renderer plus mandatory observer before a new paid frame',async()=>{
  const f=fixture;
  const call=(mediaCost,observerCost,revision=f.revision)=>db.query(`select
    morpheuswire_preflight_generated_observation($1,$2,'frames','decision-1',$3,
      $4,$5,$6,$7,0,$8,$9,1) as result`,
    [f.run,f.owner,revision,randomUUID(),randomUUID(),mediaCost,observerCost,f.job,f.fence]);
  const admitted=await call(100,200);
  assert.equal(admitted.rows[0].result.affordable,true);
  await assert.rejects(call(9900,200),/production_observer_funding_required/);
  await db.query(`update morpheuswire_production_budgets
    set counters='{"agent_call_cap":10}' where id=$1`,[f.run]);
  await assert.rejects(call(100,200),/production_observer_call_capacity_required/);
  await db.query(`update morpheuswire_production_budgets
    set counters='{"agent_call_cap":0}' where id=$1`,[f.run]);
  await assert.rejects(call(100,200,{board_revision:'stale'}),
    /production_observer_revision_or_owner/);
});

test('missing paid observer, blocking findings, foreign owner and stale revision never advance',async()=>{
  const f=fixture;
  const call=(owner,revision,record,proof)=>db.query(`select morpheuswire_commit_observed_generated_media(
    $1,$2,$3,'frames','decision-1',$4,$5,'board-after',null,$6,$7,$8,$9,1)`,
    [f.run,owner,f.generated,f.moment,revision,record,proof,f.job,f.fence]);
  await assert.rejects(call(randomUUID(),f.revision,f.record,f.proof),/production_observer_revision_or_owner/);
  await assert.rejects(call(f.owner,{board_revision:'stale'},f.record,f.proof),/production_observer_revision_or_owner/);
  const missing={...f.record,provider_receipt:{...f.record.provider_receipt,observer_attempt_id:randomUUID()}};
  await assert.rejects(call(f.owner,f.revision,missing,{...f.proof,
    observer_attempt_id:missing.provider_receipt.observer_attempt_id}),/generated_media_settled_observer_required/);
  const forged={...JSON.parse(f.proof.observation_canonical),
    recommendation:'accept',differences:[{severity:'blocking',description:'identity changed'}]};
  await assert.rejects(call(f.owner,f.revision,f.record,{...f.proof,
    observation_canonical:JSON.stringify(forged)}),/automatic_document_hash_mismatch/);
  await db.exec('begin');
  try {
    const review=await saveDocument({...JSON.parse(f.proof.observation_canonical),
      recommendation:'review'},'observation');
    await db.query(`update morpheuswire_production_attempts set artifact_id=$2 where id=$1`,
      [f.proof.observer_attempt_id,review.reference.artifact_id]);
    await assert.rejects(call(f.owner,f.revision,
      {...f.record,observation:review.reference},
      {...f.proof,observation_canonical:review.canonical}),
      /generated_media_frame_observation_mismatch/);
  } finally {
    await db.exec('rollback');
  }
  assert.equal((await db.query('select count(*)::int as n from morpheuswire_production_generated_media')).rows[0].n,0);
});

test('exact settled frame observation commits once and replays after revision moves',async()=>{
  const first=await commit();
  assert.equal(first.rows[0].result.replayed,false);
  const row=await db.query('select record from morpheuswire_production_generated_media where id=$1',[fixture.generated]);
  assert.deepEqual(row.rows[0].record,fixture.record);
  await db.query(`update morpheuswire_production_budgets set revision_stamp='{"board_revision":"board-after"}'
    where id=$1`,[fixture.run]);
  const replay=await commit();
  assert.equal(replay.rows[0].result.replayed,true);
  assert.equal((await db.query('select count(*)::int as n from morpheuswire_production_generated_media')).rows[0].n,1);
  const progress=await db.query(`select morpheuswire_observed_generated_progress($1,$2,'frames') as value`,
    [fixture.run,fixture.owner]);
  assert.deepEqual(progress.rows[0].value,{total:1,accepted:1});
});

test('current proof progress rejects wrong-target and duplicate lane pointers',async()=>{
  const {run,owner,moment,generated}=fixture;
  await db.exec('begin');
  try {
    await db.query(`update morpheuswire_production_director_moments
      set decision_reference='{"decision_id":"other-target"}' where id=$1`,[moment]);
    const wrong=await db.query(`select morpheuswire_observed_generated_progress($1,$2,'frames') as value`,
      [run,owner]);
    assert.deepEqual(wrong.rows[0].value,{total:1,accepted:0});
  } finally {await db.exec('rollback');}
  await db.exec('begin');
  try {
    await db.query(`insert into morpheuswire_production_director_moments
      (id,run_id,position,decision_reference,generated_media_id)
      values ($1,$2,2,$3,$4)`,
      [randomUUID(),run,{decision_id:'decision-1'},generated]);
    const duplicated=await db.query(`select morpheuswire_observed_generated_progress($1,$2,'frames') as value`,
      [run,owner]);
    assert.deepEqual(duplicated.rows[0].value,{total:2,accepted:1});
  } finally {await db.exec('rollback');}
});

test('stale claim cannot replay a committed acceptance',async()=>{
  await db.query(`update morpheuswire_pipeline_jobs set status='error' where id=$1`,[fixture.job]);
  await assert.rejects(commit(),/production_claim_unavailable/);
  await db.query(`update morpheuswire_pipeline_jobs set status='running' where id=$1`,[fixture.job]);
  await db.query(`update morpheuswire_project_execution_fences
    set expires_at=now()-interval '1 second' where owner_job_id=$1`,[fixture.job]);
  await assert.rejects(commit(),/production_stale_fence/);
  await db.query(`update morpheuswire_project_execution_fences
    set expires_at=now()+interval '1 day' where owner_job_id=$1`,[fixture.job]);
});

test('a pre-migration generated fact cannot replay or count without accepted proof',async()=>{
  await db.query(`update morpheuswire_pipeline_jobs set status='running' where id=$1`,[fixture.job]);
  await db.query(`delete from morpheuswire_generated_observation_proofs
    where generated_media_id=$1`,[fixture.generated]);
  await assert.rejects(commit(),/generated_media_observer_acceptance_required/);
  const progress=await db.query(`select morpheuswire_observed_generated_progress($1,$2,'frames') as value`,
    [fixture.run,fixture.owner]);
  assert.deepEqual(progress.rows[0].value,{total:1,accepted:0});
});

test('clip acceptance binds decoded ending samples and full audiovisual receipt',async()=>{
  const {run,owner}=fixture, revision={board_revision:'board-after'};
  const job=randomUUID(), fence=randomUUID(), generated=randomUUID();
  const media=randomUUID(), director=randomUUID(), observer=randomUUID(), av=randomUUID();
  const wallet=randomUUID(), usage=randomUUID(), output=ref(randomUUID());
  output.media_type='video/mp4';
  const direction=ref(randomUUID()), input=ref(randomUUID()), request=ref(randomUUID());
  const sampleRefs=[ref(randomUUID()),ref(randomUUID()),ref(randomUUID())];
  for (const sample of sampleRefs) {
    sample.media_type='image/png';
    await db.query(`insert into morpheuswire_project_assets
      (id,project_id,asset_kind,metadata,byte_size,content_type,checksum_sha256,
        storage_bucket,storage_object_path)
      values ($1,'project','ms_artifact',$2,123,'image/png',$3,'test',$4)`,
      [sample.artifact_id,{namespace:'production',role:'video_sample'},
        sample.sha256,sample.artifact_id]);
  }
  const avResponse=ref(randomUUID());
  const avRequest=await saveDocument({format:'ms.paid_av_observation/v2',
    request_digest:'av-hash',request_profile_id:'gemini31_av_24fps_v1',
    run_id:run,owner_user_id:owner,source_reference:output,input_reference:ref(randomUUID())});
  const avReportDoc={format:'ms.operator_av_report/v1',
    request_profile_id:'gemini31_av_24fps_v1',source_reference:output,
    contract_warnings:[],findings:{source_sha256:output.sha256},request_digest:'av-hash',
    provider_request_id:'provider-av',provider_response_reference:avResponse,
    input_reference:JSON.parse(avRequest.canonical).input_reference};
  const avReport=await saveDocument(avReportDoc,'observation');
  const evidenceDoc={format:'morpheus.video_samples/v1',source:output,clip_id:'clip-1',
    audio_inspected:false,measured_media:{duration_ms:5000},
    samples:sampleRefs.map((artifact,index)=>({artifact,timestamp_ms:[0,2500,4800][index]})),
    av_observation:{attempt_id:av,report_reference:avReport.reference}};
  const evidence=await saveDocument(evidenceDoc);
  const observationId=randomUUID();
  const observerInputDoc={format:'morpheus.observer_input/v1',task_json:JSON.stringify({
    director_input_reference:input,
    TARGET:{artifact:output,intent_id:'clip-1',observation_id:observationId},
    CALL:{context_manifest:{context_manifest_id:'context-clip'}},
    MEDIA:{artifacts:sampleRefs},
    observation_evidence_reference:evidence.reference,
    EVIDENCE:{samples:evidenceDoc.samples,av_observation:evidenceDoc.av_observation,
      full_av_report:avReportDoc}})};
  const observerInput=await saveDocument(observerInputDoc);
  const observerRequest=await saveDocument({format:'morpheus.paid_observer/v1',
    input_reference:observerInput.reference,request_digest:'observer-hash',
    target_id:'clip-1:observer',revision_stamp:revision});
  const observation=await saveDocument({observation_id:observationId,
    artifact_id:output.artifact_id,intent_id:'clip-1',modality:'sampled_video',
    context_manifest_id:'context-clip',recommendation:'review',differences:[],
    uncertainties:[{description:'sparse visual sampling'}],
    evidence:sampleRefs.map((artifact,index)=>({artifact_id:artifact.artifact_id,
      timestamp_ms:[0,2500,4800][index]})),
    observed_state:{kind:'clip_ending',ending_evidence_artifact_ids:[sampleRefs[2].artifact_id]}},
    'observation');
  const record={format:'morpheus.generated_media/v1',target_id:'clip-1',
    intent_sha256:'c'.repeat(64),operation:'image_to_video',predecessor_id:null,
    artifact:output,direction,input,request_reference:request,
    video_samples_reference:evidence.reference,observation:observation.reference,
    provider_receipt:{media_attempt_id:media,director_attempt_id:director,observer_attempt_id:observer},
    machine_acceptance:{format:'morpheus.machine_generated_acceptance/v1',decision:'accept',
      actor:'machine',reviewer_user_id:null,observation_id:observationId}};
  const proof={observer_attempt_id:observer,observer_input_canonical:observerInput.canonical,
    observer_request_canonical:observerRequest.canonical,observation_canonical:observation.canonical,
    evidence_canonical:evidence.canonical,av_report_canonical:avReport.canonical,
    av_request_canonical:avRequest.canonical};
  await db.query(`insert into morpheuswire_pipeline_jobs
    (id,project_id,owner_user_id,status,job_key,payload,cancel_requested)
    values ($1,'project',$2,'running','video_generation',$3,false)`,
    [job,owner,{ms_director:{run_id:run,mode:'ms.director'}}]);
  await db.query(`insert into morpheuswire_project_execution_fences
    (project_id,status,lease_token,fence_version,owner_job_id,expires_at)
    values ('project','held',$1,1,$2,now()+interval '1 day')`,[fence,job]);
  await db.query(`insert into morpheuswire_project_assets
    (id,project_id,asset_kind,metadata,byte_size,content_type,checksum_sha256,
      storage_bucket,storage_object_path)
    values ($1,'project','ms_artifact',$2,123,'video/mp4',$3,'test',$4)`,
    [output.artifact_id,{namespace:'production',role:'clip'},output.sha256,output.artifact_id]);
  await db.query(`insert into morpheuswire_production_attempts
    (id,run_id,category,target_id,revision_stamp,status,outcome,actual_micro_usd,
      provider_request_id,response_manifest,terminal_receipt,artifact_id,usage_job_id,
      input_manifest,request_digest,media_wallet) values
    ($1,$2,'agent','clip-1:observer',$3,'complete','delivered',1,'provider-observer',$4,$5,$6,$7,$8,'observer-hash',null),
    ($9,$2,'video','clip-1',$3,'complete','delivered',1,'provider-media',$4,$5,$10,$7,$11,'media-hash',$12),
    ($13,$2,'agent','clip-1:director',$3,'complete','delivered',1,'provider-director',$4,$5,$14,$7,$11,'director-hash',null),
    ($15,$2,'agent',$16,$3,'complete','delivered',1,'provider-av',$4,$5,$17,$7,$18,'av-hash',null)`,
    [observer,run,revision,ref(randomUUID()),{response_digest:'a'.repeat(64)},
      observation.reference.artifact_id,usage,observerRequest.reference,
      media,output.artifact_id,request,{item_charge_id:wallet},director,
      direction.artifact_id,av,output.artifact_id+':av_audit',
      avReport.reference.artifact_id,avRequest.reference]);
  await db.query(`update morpheuswire_production_attempts set response_manifest=$2
    where id=$1`,[av,avResponse]);
  await db.query(`insert into morpheuswire_token_usage
    (id,usage_job_id,user_id,project_id,metadata) values ($1,$2,$3,'project',$4)`,
    [observer,usage,owner,{production_attempt_id:observer}]);
  await db.query(`insert into morpheuswire_token_usage
    (id,usage_job_id,user_id,project_id,metadata) values ($1,$2,$3,'project',$4)`,
    [av,usage,owner,{production_attempt_id:av}]);
  await db.query(`insert into morpheuswire_av_observation_authorizations
    (attempt_id,run_id,approval) values ($1,$2,$3)`,
    [av,run,{source_reference:output}]);
  await db.query(`insert into morpheuswire_media_item_charges
    (id,status,user_id,project_id,item_id,input_hash,provider_request_id,artifact_content_hash)
    values ($1,'settled',$2,'project','clip-1','media-hash','provider-media',$3)`,
    [wallet,owner,output.sha256]);
  const call=(recordArg=record,proofArg=proof)=>db.query(`select morpheuswire_commit_observed_generated_media(
    $1,$2,$3,'clips','clip-1',null,$4,'board-after-clip',null,$5,$6,$7,$8,1) as result`,
    [run,owner,generated,revision,recordArg,proofArg,job,fence]);
  const badEvidence={...evidenceDoc,samples:evidenceDoc.samples.map((s,i)=>
    i===2?{...s,timestamp_ms:4700}:s)};
  const bad=await saveDocument(badEvidence);
  const badTask={...JSON.parse(observerInputDoc.task_json),
    observation_evidence_reference:bad.reference};
  const badObserverInput=await saveDocument({...observerInputDoc,task_json:JSON.stringify(badTask)});
  const badObserverRequest=await saveDocument({...JSON.parse(observerRequest.canonical),
    input_reference:badObserverInput.reference});
  await db.query(`update morpheuswire_production_attempts set input_manifest=$2 where id=$1`,
    [observer,badObserverRequest.reference]);
  await assert.rejects(call({...record,video_samples_reference:bad.reference},
    {...proof,evidence_canonical:bad.canonical,
      observer_input_canonical:badObserverInput.canonical,
      observer_request_canonical:badObserverRequest.canonical}),
    /generated_media_temporal_evidence_invalid/);
  await db.query(`update morpheuswire_production_attempts set input_manifest=$2 where id=$1`,
    [observer,observerRequest.reference]);
  // Source-video ending evidence is valid only when cited at the last decoded
  // sample time. Roll back this alternative acceptance, then commit the
  // sample-only variant below against the same owned target.
  await db.exec('begin');
  try {
    const sourceObservation=await saveDocument({...JSON.parse(observation.canonical),
      evidence:[...JSON.parse(observation.canonical).evidence,
        {artifact_id:output.artifact_id,timestamp_ms:4800}],
      observed_state:{kind:'clip_ending',ending_evidence_artifact_ids:[output.artifact_id]}},
      'observation');
    await db.query(`update morpheuswire_production_attempts set artifact_id=$2 where id=$1`,
      [observer,sourceObservation.reference.artifact_id]);
    const sourceAccepted=await call({...record,observation:sourceObservation.reference},
      {...proof,observation_canonical:sourceObservation.canonical});
    assert.equal(sourceAccepted.rows[0].result.replayed,false);
  } finally {
    await db.exec('rollback');
  }
  const accepted=await call();
  assert.equal(accepted.rows[0].result.replayed,false);
  const persisted=await db.query(`select target_kind,observation_reference from
    morpheuswire_production_generated_media where id=$1`,[generated]);
  assert.deepEqual(persisted.rows[0],{target_kind:'clip',observation_reference:observation.reference});
  const progress=await db.query(`select morpheuswire_observed_generated_progress($1,$2,'clips') as value`,
    [run,owner]);
  assert.deepEqual(progress.rows[0].value,{total:1,accepted:1});
});
