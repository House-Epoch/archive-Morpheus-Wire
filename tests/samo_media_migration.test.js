// Full legacy-to-SAMO migration proof in disposable PostgreSQL; never touches hosted Supabase.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createMediaFixture} from './samo_media_fixture.js';

const retainedProviderTables=['mwcp_provider_auth','mwcp_provider_clients','mwcp_provider_connections'];
test('full legacy closure is replaced, provider storage and private bucket guard survive, and credit tracking is absent',
 {timeout:180000},async()=>{
 const fixture=await createMediaFixture({legacy:true});
 try {
  const before=fixture.legacySnapshot;
  assert.equal(before.migrations.length,13);
  assert.equal(before.legacy_projects,1,'Removal must run over an existing legacy project');
  assert.equal(before.tables.length,26,'All legacy tables except the two already pruned by v10 must exist first');
  for(const name of ['mwcp_projects','mwcp_documents','mwcp_story_nodes','mwcp_story_node_versions','mwcp_node_media',
   'mwcp_execution_jobs','mwcp_execution_inputs','mwcp_waves','mwcp_receipts','mwcp_agent_tasks'])assert.ok(before.tables.includes(name),name);
  for(const name of ['mwcp_gateway','mwcp_oauth','mwcp_token_context','mwcp_node_link','mwcp_execution',
   'mwcp_waves_gateway','mwcp_agent_task_gateway','mwcp_agent_task_claim'])assert.ok(before.functions.includes(name),name);
  assert.ok(before.credit_columns.includes('mwcp_waves.ceiling_credits'));
  assert.ok(before.credit_columns.includes('mwcp_execution_jobs.reserved_credits'));

  // The fixture applies the actual SA authority, then the actual replacement twice.
  const after=JSON.parse(await fixture.query(`
   select jsonb_build_object(
    'tables',(select coalesce(jsonb_agg(tablename order by tablename),'[]') from pg_tables where schemaname='public' and tablename ~ '^mwcp_'),
    'functions',(select coalesce(jsonb_agg(p.proname order by p.proname),'[]') from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public' and p.proname ~ '^mwcp_'),
    'credit_columns',(select coalesce(jsonb_agg(table_name||'.'||column_name order by table_name,column_name),'[]') from information_schema.columns where table_schema='public' and table_name ~ '^mw_media_' and column_name ~ '(credit|ceiling|budget|saving)'),
    'new_tables',(select count(*) from pg_tables where schemaname='public' and tablename ~ '^mw_media_'),
    'auth_users',(select count(*) from auth.users),
    'beta_terms_retained',to_regclass('public.beta_terms_acceptances') is not null,
    'private_bucket',(select not public from storage.buckets where id='mwcp-media')
   );
  `));
  assert.deepEqual(after.tables,retainedProviderTables);
  assert.deepEqual(after.functions,['mwcp_provider']);
  for(const name of before.tables.filter(name=>!retainedProviderTables.includes(name)))assert.ok(!after.tables.includes(name),name);
  assert.ok(after.new_tables>0);
  assert.deepEqual(after.credit_columns,[]);
  assert.equal(after.auth_users,2);
  assert.equal(after.beta_terms_retained,true);
  assert.equal(after.private_bucket,true);

  const guard=JSON.parse(await fixture.query("select row_to_json(p) from (select permissive,roles,cmd,qual,with_check from pg_policies where schemaname='storage' and tablename='objects' and policyname='mwcp_media_capability_only') p;"));
  assert.equal(guard.permissive,'RESTRICTIVE');
  assert.deepEqual([...guard.roles].sort(),['anon','authenticated']);
  assert.equal(guard.cmd,'ALL');
  assert.match(guard.qual,/bucket_id.*<>.*mwcp-media/);
  assert.match(guard.with_check,/bucket_id.*<>.*mwcp-media/);
  // A permissive policy for another application must not open Morpheus's private bucket.
  await fixture.query(`
   grant select,insert on storage.objects to anon;
   create policy fixture_other_application_access on storage.objects for all to anon using(true) with check(true);
   insert into storage.objects(bucket_id,name,metadata) values
    ('mwcp-media','fixture_private_object','{}'),('fixture_other_bucket','fixture_other_object','{}');
  `);
  assert.equal(await fixture.query('select name from storage.objects order by name','anon'),'fixture_other_object');
  await assert.rejects(()=>fixture.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media','fixture_blocked_object','{}')",'anon'),/row-level security policy/);
 } finally {await fixture.close();}
});
