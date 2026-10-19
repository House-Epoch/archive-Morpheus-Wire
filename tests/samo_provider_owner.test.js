// Provider storage regression against disposable PostgreSQL. No hosted credentials or ports.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {spawn} from 'node:child_process';
import {setTimeout as delay} from 'node:timers/promises';

const migration=await readFile(new URL('../supabase/migrations/20261019081452_samo_media_queue.sql',import.meta.url),'utf8');
const startMarker='-- SAMO provider-owner fragment';
const endMarker='create sequence if not exists public.mw_media_identifiers;';
assert.equal(migration.split(startMarker).length,2,'provider fragment start marker must be unique');
assert.equal(migration.split(endMarker).length,2,'provider fragment end marker must be unique');
const start=migration.indexOf(startMarker),end=migration.indexOf(endMarker);
assert.ok(end>start,'provider fragment markers must be ordered');
const fragment=migration.slice(start,end);
const apply=query=>query('begin;\n'+fragment+'\ncommit;');

const execute=(command,args,input='')=>new Promise((resolve,reject)=>{
 const child=spawn(command,args,{stdio:['pipe','pipe','pipe'],windowsHide:true});
 let output='',errors='';
 child.stdout.on('data',chunk=>output+=chunk);
 child.stderr.on('data',chunk=>errors+=chunk);
 child.on('error',reject);
 child.on('close',code=>code===0?resolve(output.trim()):reject(new Error(errors.trim()||output.trim()||'process failed')));
 child.stdin.on('error',()=>{});
 child.stdin.end(input);
});
async function createProviderOwnerFixture() {
 const container='samo_provider_owner_contract_'+process.pid+'_'+Date.now();
 let started=false;
 const query=async(statement,role='postgres')=>{
  assert.ok(['postgres','service_role','anon','authenticated'].includes(role));
  return execute('docker',['exec','-i',container,'psql','-X','-q','-A','-t','-v','ON_ERROR_STOP=1','-U','postgres','-d','postgres'],
   (role==='postgres'?'':'set role '+role+';\n')+statement);
 };
 const close=async()=>{if(started){await execute('docker',['rm','--force',container]);started=false;}};
 try {
  await execute('docker',['run','--detach','--rm','--name',container,'-e','POSTGRES_HOST_AUTH_METHOD=trust','postgres:17-alpine']);
  started=true;
  let ready=false;
  for(let attempt=0;attempt<100;attempt++) {
   // Wait for final TCP startup, not the temporary Unix-socket initialization server.
   try {await execute('docker',['exec',container,'pg_isready','-h','127.0.0.1','-U','postgres']);ready=true;break;}
   catch {await delay(200);}
  }
  assert.ok(ready,'Disposable PostgreSQL must start; no mock fallback');
  // External authority fixture only. Provider DDL comes exclusively from the actual MW migrations.
  await query(`
   create role anon; create role authenticated; create role service_role bypassrls;
   create schema auth;
   create table auth.users(id uuid primary key);
   create table public.sa_users(
    id text primary key check(id ~ '^user_[a-z0-9]+(_[a-z0-9]+)*$'),
    auth_subject uuid not null unique references auth.users(id),
    created_at timestamptz not null default now()
   );
   alter table public.sa_users enable row level security;
   revoke all on public.sa_users from public,anon,authenticated;
   grant select on public.sa_users to service_role;
   insert into auth.users values('11111111-1111-4111-8111-111111111111'),('22222222-2222-4222-8222-222222222222');
   insert into public.sa_users(id,auth_subject) values
    ('user_authentication_owner','11111111-1111-4111-8111-111111111111'),
    ('user_authentication_other','22222222-2222-4222-8222-222222222222');
  `);
  return {query,close};
 } catch(error) {await close();throw error;}
}
const oldOwner='11111111-1111-4111-8111-111111111111';
const extraSubject='33333333-3333-4333-8333-333333333333';
const canonicalOwner='user_authentication_owner';
const extraOwner='user_provider_unmapped';
const canonicalChecks=String.raw`
do $checks$
declare relation_name text; item_action text; candidate jsonb; result jsonb;
begin
 foreach relation_name in array array['mwcp_provider_auth','mwcp_provider_connections'] loop
  if not exists(select 1 from pg_attribute where attrelid=('public.'||relation_name)::regclass
   and attname='owner_user_id' and atttypid='text'::regtype and attnotnull) then
   raise exception 'fixture_owner_column_not_text'; end if;
  if not exists(select 1 from pg_constraint c join pg_attribute a on a.attrelid=c.conrelid and a.attname='owner_user_id'
   where c.conrelid=('public.'||relation_name)::regclass and c.contype='f' and c.conkey=array[a.attnum]
    and c.confrelid='public.sa_users'::regclass and c.convalidated) then
   raise exception 'fixture_story_atom_foreign_key_missing'; end if;
 end loop;
 foreach item_action in array array['auth_put','conn_put','conn_get','conn_list','conn_delete'] loop
  foreach candidate in array array[
   '{"owner":"11111111-1111-4111-8111-111111111111","provider":"higgsfield"}'::jsonb,
   '{"owner":"user_unknown","provider":"higgsfield"}'::jsonb,
   '{"owner":123,"provider":"higgsfield"}'::jsonb,
   '{"provider":"higgsfield"}'::jsonb
  ] loop
   begin
    perform public.mwcp_provider(item_action,candidate);
    raise exception 'fixture_noncanonical_owner_accepted';
   exception when raise_exception then
    if sqlerrm<>'invalid_provider_owner' then raise; end if;
   end;
  end loop;
 end loop;
 foreach relation_name in array array['mwcp_provider_clients','mwcp_provider_auth','mwcp_provider_connections'] loop
  if not (select relrowsecurity from pg_class where oid=('public.'||relation_name)::regclass) then
   raise exception 'fixture_provider_rls_missing'; end if;
  if has_table_privilege('anon','public.'||relation_name,'SELECT') or
   has_table_privilege('authenticated','public.'||relation_name,'SELECT') then
   raise exception 'fixture_provider_table_exposed'; end if;
 end loop;
 if has_function_privilege('anon','public.mwcp_provider(text,jsonb)','EXECUTE') or
  has_function_privilege('authenticated','public.mwcp_provider(text,jsonb)','EXECUTE') or
  not has_function_privilege('service_role','public.mwcp_provider(text,jsonb)','EXECUTE') or
  (select prosecdef from pg_proc where oid='public.mwcp_provider(text,jsonb)'::regprocedure) then
  raise exception 'fixture_provider_function_privileges_changed'; end if;
end
$checks$;
`;
const canonicalActions=String.raw`
do $actions$
declare result jsonb;
begin
 perform public.mwcp_provider('client_put','{"provider":"runway","authorization_server":"https://provider.test","redirect_uri":"https://wire.test/callback","client_id":"fixture_client","client_secret_enc":"fixture_client_ciphertext"}');
 result:=public.mwcp_provider('client_get','{"provider":"runway","authorization_server":"https://provider.test","redirect_uri":"https://wire.test/callback"}');
 if result->>'client_secret_enc' is distinct from 'fixture_client_ciphertext' then raise exception 'fixture_client_catalog_changed'; end if;
 perform public.mwcp_provider('auth_put','{"state_hash":"state_provider_canonical","owner":"user_authentication_owner","provider":"runway","authorization_server":"https://provider.test","client_id":"fixture_client","redirect_uri":"https://wire.test/callback","verifier_enc":"fixture_verifier_ciphertext","return_origin":"https://home.test"}');
 result:=public.mwcp_provider('auth_take','{"state_hash":"state_provider_canonical","provider":"runway"}');
 if result->>'owner_user_id' is distinct from 'user_authentication_owner' or result->>'verifier_enc' is distinct from 'fixture_verifier_ciphertext' or result->>'return_origin' is distinct from 'https://home.test' then raise exception 'fixture_auth_callback_changed'; end if;
 begin
  perform public.mwcp_provider('auth_take','{"state_hash":"state_provider_canonical","provider":"runway"}');
  raise exception 'fixture_auth_state_reused';
 exception when raise_exception then if sqlerrm<>'invalid_state' then raise; end if; end;
 perform public.mwcp_provider('conn_put','{"owner":"user_authentication_owner","provider":"runway","authorization_server":"https://provider.test","client_id":"fixture_client","access_enc":"fixture_access_ciphertext","refresh_enc":"fixture_refresh_ciphertext","expires_at":"2099-01-01T00:00:00Z","scope":"fixture_scope"}');
 perform public.mwcp_provider('conn_put','{"owner":"user_authentication_owner","provider":"runway","authorization_server":"https://provider.test","client_id":"fixture_client","access_enc":"fixture_access_refreshed","refresh_enc":null,"expires_at":"2099-02-01T00:00:00Z","scope":"fixture_scope"}');
 result:=public.mwcp_provider('conn_get','{"owner":"user_authentication_owner","provider":"runway"}');
 if result->>'access_enc' is distinct from 'fixture_access_refreshed' or result->>'refresh_enc' is distinct from 'fixture_refresh_ciphertext' or result->>'owner_user_id' is distinct from 'user_authentication_owner' then raise exception 'fixture_connection_refresh_changed'; end if;
 result:=public.mwcp_provider('conn_list','{"owner":"user_authentication_owner"}');
 if not exists(select 1 from jsonb_array_elements(result->'connections') x where x->>'provider'='runway') then raise exception 'fixture_connection_not_listed'; end if;
 result:=public.mwcp_provider('conn_get','{"owner":"user_authentication_other","provider":"runway"}');
 if result is not null then raise exception 'fixture_cross_owner_connection'; end if;
 result:=public.mwcp_provider('conn_delete','{"owner":"user_authentication_owner","provider":"runway"}');
 if result->>'owner_user_id' is distinct from 'user_authentication_owner' then raise exception 'fixture_connection_not_deleted'; end if;
 if public.mwcp_provider('conn_get','{"owner":"user_authentication_owner","provider":"runway"}') is not null then raise exception 'fixture_deleted_connection_visible'; end if;
 begin
  insert into public.mwcp_provider_auth(state_hash,owner_user_id,provider,authorization_server,client_id,redirect_uri,verifier_enc,expires_at)
   values('state_direct_uuid','11111111-1111-4111-8111-111111111111','runway','https://provider.test','fixture_client','https://wire.test/callback','fixture_verifier_ciphertext',now()+interval '10 minutes');
  raise exception 'fixture_direct_uuid_insert_accepted';
 exception when foreign_key_violation then null; end;
end
$actions$;
`;

test('fresh canonical provider schema, replay, owner validation, RLS and all existing RPC actions',{timeout:180000},async()=>{
 const fixture=await createProviderOwnerFixture();
 try {
  await apply(fixture.query); await apply(fixture.query);
  await fixture.query(canonicalChecks);
  await fixture.query(canonicalActions,'service_role');
 } finally {await fixture.close();}
});

test('legacy encrypted values survive mapping; unmapped owners refuse atomically; canonical migration replays',{timeout:180000},async()=>{
 const fixture=await createProviderOwnerFixture();
 try {
  for(const file of ['20261015220000_mwcp_v04_providers.sql','20261015230000_mwcp_v05_provider_return.sql']) {
   await fixture.query(await readFile(new URL('../migrations/'+file,import.meta.url),'utf8'));
  }
  await fixture.query(`
   insert into auth.users(id) values('${extraSubject}');
   insert into public.mwcp_provider_clients values('higgsfield','https://provider.test','https://wire.test/callback','legacy_client','fixture_legacy_client_ciphertext','2026-01-02');
   insert into public.mwcp_provider_auth values
    ('state_legacy_owner','${oldOwner}','higgsfield','https://provider.test','legacy_client','https://wire.test/callback','fixture_legacy_verifier','2099-01-01',null,'https://home.test'),
    ('state_legacy_extra','${extraSubject}','higgsfield','https://provider.test','legacy_client','https://wire.test/callback','fixture_legacy_extra_verifier','2099-01-01','2026-01-03','https://home.test');
   insert into public.mwcp_provider_connections values
    ('${oldOwner}','higgsfield','https://provider.test','legacy_client','fixture_legacy_access','fixture_legacy_refresh','2099-01-01','legacy_scope','2026-01-02','2026-01-03'),
    ('${extraSubject}','higgsfield','https://provider.test','legacy_client','fixture_legacy_extra_access',null,'2099-01-01','legacy_scope','2026-01-02','2026-01-03');
   create table public.provider_owner_fixture_snapshots(name text primary key,before_value jsonb,after_value jsonb);
   insert into public.provider_owner_fixture_snapshots select 'clients',jsonb_agg(to_jsonb(c) order by provider),jsonb_agg(to_jsonb(c) order by provider) from public.mwcp_provider_clients c;
   insert into public.provider_owner_fixture_snapshots select 'auth',jsonb_agg(to_jsonb(a) order by state_hash),
    jsonb_agg(to_jsonb(a)||jsonb_build_object('owner_user_id',case when owner_user_id::text='${oldOwner}' then '${canonicalOwner}' else '${extraOwner}' end) order by state_hash) from public.mwcp_provider_auth a;
   insert into public.provider_owner_fixture_snapshots select 'connections',jsonb_agg(to_jsonb(c) order by owner_user_id),
    jsonb_agg(to_jsonb(c)||jsonb_build_object('owner_user_id',case when owner_user_id::text='${oldOwner}' then '${canonicalOwner}' else '${extraOwner}' end) order by owner_user_id) from public.mwcp_provider_connections c;
  `);
  await assert.rejects(()=>apply(fixture.query),/provider_owner_mapping_required/);
  await fixture.query(String.raw`
   do $check$
   begin
    if (select jsonb_agg(to_jsonb(a) order by state_hash) from public.mwcp_provider_auth a) is distinct from (select before_value from public.provider_owner_fixture_snapshots where name='auth') or
     (select jsonb_agg(to_jsonb(c) order by owner_user_id) from public.mwcp_provider_connections c) is distinct from (select before_value from public.provider_owner_fixture_snapshots where name='connections') then raise exception 'fixture_refusal_changed_values'; end if;
    if (select count(*) from pg_attribute where attrelid in ('public.mwcp_provider_auth'::regclass,'public.mwcp_provider_connections'::regclass) and attname='owner_user_id' and atttypid='uuid'::regtype)<>2 then raise exception 'fixture_refusal_changed_types'; end if;
   end $check$;
  `);
  await fixture.query(`insert into public.sa_users(id,auth_subject) values('${extraOwner}','${extraSubject}');`);
  await apply(fixture.query); await apply(fixture.query);
  await fixture.query(String.raw`
   do $check$
   begin
    if (select jsonb_agg(to_jsonb(c) order by provider) from public.mwcp_provider_clients c) is distinct from (select after_value from public.provider_owner_fixture_snapshots where name='clients') or
     (select jsonb_agg(to_jsonb(a) order by state_hash) from public.mwcp_provider_auth a) is distinct from (select after_value from public.provider_owner_fixture_snapshots where name='auth') or
     (select jsonb_agg(to_jsonb(c) order by owner_user_id) from public.mwcp_provider_connections c) is distinct from (select after_value from public.provider_owner_fixture_snapshots where name='connections') then raise exception 'fixture_migration_changed_preserved_values'; end if;
   end $check$;
  `);
  await fixture.query(canonicalChecks);
  await fixture.query(canonicalActions,'service_role');
 } finally {await fixture.close();}
});
