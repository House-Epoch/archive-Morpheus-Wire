// Actual financial/maintenance functions and privilege migration in PostgreSQL.
// Infrastructure tables and realtime.send are synthetic; this is not hosted proof.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

const migration='20260913023502_restrict_backend_financial_and_maintenance_privileges.sql';
const source=file=>readFile(new URL('../../supabase/migrations/'+file,import.meta.url),'utf8');
const signatures=[
  'economy_reserve_media_item(uuid,uuid,text,text,text,text,text,text,numeric,numeric,text,numeric,uuid,jsonb)',
  'economy_settle_media_item(uuid,uuid,numeric,numeric,text,text,jsonb)',
  'economy_release_media_item(uuid,uuid,text,jsonb)',
  'economy_settle_postpaid_meter(uuid,numeric,numeric,boolean,text,jsonb)',
  'morpheuswire_prune_telemetry()', 'morpheuswire_publish_staff_outbox_event(uuid)',
];
async function functionSource(file,name) {
  const sql=await source(file),start=sql.indexOf('create or replace function public.'+name+'(');
  assert.ok(start>=0,name);
  const end=sql.indexOf('$$;',sql.indexOf('as $$',start)+5);
  assert.ok(end>start,name);
  return sql.slice(start,end+3);
}
test('backend privileges deny client execution and preserve financial and maintenance behavior',async t=>{
  const db=await PGlite.create();
  try {
    await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
      create role public_only;
      grant usage on schema public to anon,authenticated,service_role,public_only;
      alter default privileges in schema public grant execute on functions to anon,authenticated,service_role;
      create schema auth; create table auth.users(id uuid primary key);
      create table morpheuswire_usage_jobs(id uuid primary key);
      create table morpheuswire_token_usage(id uuid primary key);
      create table morpheuswire_credit_wallets(user_id uuid primary key,balance_credits numeric,lifetime_spent numeric,updated_at timestamptz);
      create table morpheuswire_credit_transactions(id uuid default gen_random_uuid(),user_id uuid,kind text,credits numeric,
        balance_after numeric,reference_id text,reference_kind text,tier_id text,api_markup_rate numeric,description text,metadata jsonb);
      create table morpheuswire_credit_holds(id uuid primary key,user_id uuid,status text,actual_cost_usd numeric,
        settled_credits numeric,settled_at timestamptz,pipeline_job_id text,tier_id text,api_markup_rate numeric,authoring_revision text);
      create table morpheuswire_client_errors(id uuid default gen_random_uuid(),created_at timestamptz);
      create table morpheuswire_pipeline_events(id uuid default gen_random_uuid(),created_at timestamptz);
      create table morpheuswire_outbox_events(id uuid primary key,run_id uuid,stage_key text,event_type text,created_at timestamptz,published_at timestamptz);
      create table screenwire_pipeline_phase_renumber_backup(id uuid primary key,project_id text,old_target_phase integer);
      create schema realtime; create table realtime.sent(payload jsonb,event text,topic text,private boolean);
      create function realtime.send(payload jsonb,event text,topic text,private boolean) returns void language sql
        as $$insert into realtime.sent values(payload,event,topic,private)$$;
      grant all on all tables in schema public to service_role;
      grant all on screenwire_pipeline_phase_renumber_backup to anon,authenticated;
      insert into screenwire_pipeline_phase_renumber_backup values(gen_random_uuid(),'synthetic-audit',3);`);
    await db.exec(await functionSource('20260811120000_post_paid_economics.sql','morpheuswire_overdraft_floor'));
    for(const file of ['20260821232535_per_item_media_billing.sql',
      '20260819190000_postpaid_pipeline_meters.sql','20260830082000_postpaid_media_no_credit_holds.sql',
      '20260904140000_retention_client_errors_pipeline_events.sql']) await db.exec(await source(file));
    await db.exec(await functionSource('20260717123000_staff_private_pipeline_broadcast.sql','morpheuswire_publish_staff_outbox_event'));
    const owner=randomUUID(),foreign=randomUUID(),auth=randomUUID();
    await db.query('insert into auth.users values($1),($2)',[owner,foreign]);
    await db.query('insert into morpheuswire_credit_wallets values($1,100,0,now()),($2,100,0,now())',[owner,foreign]);
    await db.query(`insert into morpheuswire_media_execution_authorizations(id,project_id,stage,actor_id,authoring_revision,idempotency_key)
      values($1,'privilege-test','frames',$2,'revision-1','fixture')`,[auth,owner]);
    const call=async(name,args)=>(await db.query(`select public.${name}(${args.map((_,i)=>'$'+(i+1)).join(',')}) result`,args)).rows[0].result;
    const reserveArgs=[auth,owner,'privilege-test:frame_generation','frames','frame-1','a'.repeat(64),'synthetic','synthetic',1,5,'test',0,null,{authoring_revision:'revision-1'}];
    const original=await call('economy_reserve_media_item',reserveArgs);
    const tables=['morpheuswire_credit_wallets','morpheuswire_credit_transactions','morpheuswire_credit_holds',
      'morpheuswire_media_item_charges','morpheuswire_media_execution_authorizations','screenwire_pipeline_phase_renumber_backup'];
    const snapshot=async()=>Promise.all(tables.map(async table=>(await db.query(`select * from ${table} order by 1`)).rows));
    const before=await snapshot();
    const defs=async()=>(await db.query(`select oid::regprocedure::text signature,pg_get_functiondef(oid) body from pg_proc
      where oid=any($1::regprocedure[]) order by 1`,[signatures])).rows;
    const beforeDefs=await defs();
    await t.test('reproduces explicit hosted grants, then restricts all overloads without changing bodies or data',async()=>{
      for(const sig of signatures) assert.equal((await db.query("select has_function_privilege('anon',$1,'EXECUTE') allowed",[sig])).rows[0].allowed,true);
      await db.exec(await source(migration));
      await db.exec(await source(migration));
      assert.deepEqual(await snapshot(),before);
      assert.deepEqual(await defs(),beforeDefs);
      for(const sig of signatures) for(const role of ['anon','authenticated','public_only','service_role']) {
        assert.equal((await db.query('select has_function_privilege($1,$2,\'EXECUTE\') allowed',[role,sig])).rows[0].allowed,role==='service_role',role+': '+sig);
      }
    });
    await t.test('actual anonymous and wrong-tenant client calls fail before any function body',async()=>{
      for(const role of ['anon','authenticated','public_only']) {
        await db.exec('set role '+role);
        for(const sig of signatures) {
          const [name,types]=sig.slice(0,-1).split('(');
          const args=types?types.split(',').map(type=>'null::'+type).join(','):'';
          await assert.rejects(db.query(`select ${name}(${args})`),error=>error.code==='42501');
        }
        await assert.rejects(db.query('select * from screenwire_pipeline_phase_renumber_backup'),error=>error.code==='42501');
        await assert.rejects(db.query("insert into screenwire_pipeline_phase_renumber_backup values(gen_random_uuid(),'forged',9)"),error=>error.code==='42501');
        await db.exec('reset role');
      }
      assert.deepEqual(await snapshot(),before);
      assert.equal((await db.query("select relrowsecurity from pg_class where oid='screenwire_pipeline_phase_renumber_backup'::regclass")).rows[0].relrowsecurity,true);
    });
    await t.test('backend reserve/settle/release remain idempotent with owner and lease guards',async()=>{
      await db.exec('set role service_role');
      const wrong=[...reserveArgs];wrong[1]=foreign;
      assert.equal((await call('economy_reserve_media_item',wrong)).reason,'authorization_scope_mismatch');
      assert.equal((await call('economy_reserve_media_item',reserveArgs)).reason,'already_reserved');
      assert.equal((await call('economy_settle_media_item',[original.item_charge_id,randomUUID(),1,3,'request','b'.repeat(64),{}])).reason,'lease_mismatch');
      assert.equal((await call('economy_release_media_item',[original.item_charge_id,randomUUID(),'wrong',{}])).reason,'lease_mismatch');
      const settle=[original.item_charge_id,original.lease_token,1,3,'request','b'.repeat(64),{}];
      assert.equal((await call('economy_settle_media_item',settle)).transitioned,true);
      assert.equal((await call('economy_settle_media_item',settle)).reason,'already_settled');
      const other=[...reserveArgs];other[4]='frame-2';
      const reserved=await call('economy_reserve_media_item',other);
      const release=[reserved.item_charge_id,reserved.lease_token,'before_submission',{}];
      assert.equal((await call('economy_release_media_item',release)).transitioned,true);
      assert.equal((await call('economy_release_media_item',release)).reason,'already_transitioned');
      const wallets=(await db.query('select * from morpheuswire_credit_wallets')).rows;
      assert.equal(Number(wallets.find(v=>v.user_id===owner).balance_credits),97);
      assert.equal(Number(wallets.find(v=>v.user_id===foreign).balance_credits),100);
      await db.exec('reset role');
    });
    await t.test('postpaid metering settles once and rejects legacy prepaid reinterpretation',async()=>{
      const meter=randomUUID(),legacy=randomUUID();
      await db.query(`insert into morpheuswire_credit_holds(id,user_id,status,billing_mode,pipeline_job_id)
        values($1,$3,'held','postpaid_meter','meter'),($2,$3,'held','legacy_prepaid','legacy')`,[meter,legacy,owner]);
      await db.exec('set role service_role');
      const args=[meter,1,2,false,'synthetic',{}];
      assert.equal((await call('economy_settle_postpaid_meter',args)).transitioned,true);
      assert.equal((await call('economy_settle_postpaid_meter',args)).reason,'already_transitioned');
      await assert.rejects(call('economy_settle_postpaid_meter',[legacy,0,0,true,'invalid',{}]),/wrong_billing_mode/);
      assert.equal(Number((await db.query('select balance_credits from morpheuswire_credit_wallets where user_id=$1',[owner])).rows[0].balance_credits),95);
      await db.exec('reset role');
    });
    await t.test('service maintenance still publishes once and prunes only expired telemetry',async()=>{
      const event=randomUUID();
      await db.query('insert into morpheuswire_outbox_events values($1,null,\'test\',\'test\',now(),null)',[event]);
      await db.exec("insert into morpheuswire_client_errors(created_at) values(now()),(now()-interval '31 days'); insert into morpheuswire_pipeline_events(created_at) values(now()),(now()-interval '91 days')");
      await db.exec('set role service_role');
      assert.equal(await call('morpheuswire_publish_staff_outbox_event',[event]),true);
      assert.equal(await call('morpheuswire_publish_staff_outbox_event',[event]),false);
      const pruned=(await db.query('select * from morpheuswire_prune_telemetry()')).rows[0];
      assert.equal(Number(pruned.client_errors_deleted),1);assert.equal(Number(pruned.pipeline_events_deleted),1);
      assert.equal((await db.query('select * from screenwire_pipeline_phase_renumber_backup')).rows.length,1);
      await db.exec('reset role');
      assert.equal((await db.query('select * from realtime.sent')).rows.length,1);
    });
  } finally {await db.close();}
});
