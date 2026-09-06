// Actual PostgreSQL RLS and shipped policy migrations. Storage metadata/users
// are synthetic; this is not a hosted Storage byte or signed-URL assertion.
import {before,after,beforeEach,afterEach,test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

let db, originalPolicies, baseline;
const owner=randomUUID(), member=randomUUID(), stranger=randomUUID();
const migration=name=>readFile(new URL('../../supabase/migrations/'+name,import.meta.url),'utf8');
const protectedName='owned/ms/production/frame/immutable-id/sha';
const buckets=['project-assets','project-exports'];
async function asUser(id=member,appRole='member',dbRole='authenticated') {
  await db.exec('reset role');
  await db.query("select set_config('request.jwt.claim.sub',$1,true),set_config('test.app_role',$2,true)",[id,appRole]);
  await db.exec(`set local role ${dbRole}`);
}
async function policies() {
  return (await db.query("select policyname,permissive,roles,cmd,qual,with_check from pg_policies where schemaname='storage' and tablename='objects' order by policyname")).rows;
}
before(async()=>{
  db=await PGlite.create();
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema auth; create schema storage;
    create table storage.buckets(id text primary key,name text,public boolean);
    create table storage.objects(id uuid primary key default gen_random_uuid(),bucket_id text not null references storage.buckets(id),
      name text not null,metadata jsonb default '{}',unique(bucket_id,name));
    alter table storage.objects enable row level security;
    create table screenwire_projects(id text primary key,owner_user_id uuid);
    create table screenwire_project_memberships(project_id text,user_id uuid);
    create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;
    create function public.current_app_role() returns text language sql stable as $$ select current_setting('test.app_role',true) $$;
    create function storage.foldername(name text) returns text[] language sql immutable as $$ select (string_to_array(name,'/'))[1:array_length(string_to_array(name,'/'),1)-1] $$;
    grant usage on schema public,storage,auth to anon,authenticated,service_role;
    grant select,insert,update,delete on storage.objects to anon,authenticated,service_role;
    grant select on storage.buckets to anon,authenticated,service_role;`);
  await db.query('insert into screenwire_projects values($1,$2)', ['owned',owner]);
  await db.query('insert into screenwire_project_memberships values($1,$2)', ['owned',member]);
  await db.exec(await migration('20260501050000_fix_project_member_recursion.sql'));
  // Exact legacy admin policy section; its auth helper is a test claim fixture.
  const initial=await migration('20260414065223_initial_schema.sql');
  const adminPolicyStart=initial.indexOf('drop policy if exists "admins can upload project assets bucket"');
  assert.ok(adminPolicyStart>0);await db.exec(initial.slice(adminPolicyStart));
  await db.exec(await migration('20260523010000_project_storage_write_policies.sql'));
  originalPolicies=await policies();
  for(const bucket of buckets) {
    await db.query('insert into storage.objects(bucket_id,name) values($1,$2),($1,$3)',[bucket,protectedName,'owned/frames/legacy.jpg']);
  }
  // Reproduce the original member UPDATE/DELETE/INSERT permissions before the
  // additive migration, then roll every synthetic mutation back.
  await db.exec('begin');await asUser();baseline=[];
  for(const bucket of buckets) {
    const updated=await db.query('update storage.objects set metadata=$3 where bucket_id=$1 and name=$2 returning id',[bucket,protectedName,{changed:true}]);
    const deleted=await db.query('delete from storage.objects where bucket_id=$1 and name=$2 returning id',[bucket,protectedName]);
    const inserted=await db.query('insert into storage.objects(bucket_id,name) values($1,$2) returning id',[bucket,protectedName]);
    baseline.push([updated.rows.length,deleted.rows.length,inserted.rows.length]);
  }
  await db.exec('rollback; reset role');
  await db.exec(await migration('20260907044000_ms_production_storage_immutability.sql'));
});
after(async()=>{await db.close();});
beforeEach(async()=>{await db.exec('begin');});
afterEach(async()=>{await db.exec('rollback; reset role');});

test('original shipped policies allow the protected mutations in both private buckets',()=>{
  assert.deepEqual(baseline,[[1,1,1],[1,1,1]]);
});
test('additive policies preserve all existing policies and bucket privacy',async()=>{
  const current=await policies();
  assert.deepEqual(current.filter(row=>!row.policyname.startsWith('ms production')),originalPolicies);
  const guards=current.filter(row=>row.policyname.startsWith('ms production'));
  assert.equal(guards.length,3);assert.ok(guards.every(row=>row.permissive==='RESTRICTIVE'));
  assert.deepEqual(guards.map(row=>row.cmd).sort(),['DELETE','INSERT','UPDATE']);
  assert.ok((await db.query('select public from storage.buckets')).rows.every(row=>row.public===false));
});
for(const bucket of buckets) for(const actor of ['owner','member','admin']) {
  test(`${bucket} ${actor} retains reads but cannot update/delete/rename saved evidence`,async()=>{
    await asUser(actor==='owner'?owner:member,actor==='admin'?'admin':'member');
    assert.equal((await db.query('select id from storage.objects where bucket_id=$1 and name=$2',[bucket,protectedName])).rows.length,1);
    for(const sql of ["update storage.objects set metadata='{}' where bucket_id=$1 and name=$2 returning id",
      "update storage.objects set name='owned/frames/stolen.jpg' where bucket_id=$1 and name=$2 returning id",
      'delete from storage.objects where bucket_id=$1 and name=$2 returning id']) {
      assert.equal((await db.query(sql,[bucket,protectedName])).rows.length,0);
    }
  });
  for(const action of ['insert','rename_into','upsert']) test(`${bucket} ${actor} cannot ${action} a protected key`,async()=>{
    await asUser(actor==='owner'?owner:member,actor==='admin'?'admin':'member');
    const sql=action==='rename_into'?'update storage.objects set name=$2 where bucket_id=$1 and name=\'owned/frames/legacy.jpg\'':
      'insert into storage.objects(bucket_id,name) values($1,$2)'+(action==='upsert'?' on conflict(bucket_id,name) do update set metadata=excluded.metadata':'');
    await assert.rejects(db.query(sql,[bucket,action==='upsert'?protectedName:protectedName+'-new']),/row-level security/);
  });
}
for(const name of ['owned/frames/new.jpg','owned/ms/production-copy/frame/item','owned/ms/test-run/frame/item','owned/ms/productionish',
  'owned/ms/Production/frame/item','owned/other/ms/production/frame/item']) test(`unrelated exact key keeps member CRUD: ${name}`,async()=>{
  await asUser();
  for(const bucket of buckets) {
    await db.query('insert into storage.objects(bucket_id,name) values($1,$2)',[bucket,name]);
    assert.equal((await db.query("update storage.objects set metadata='{}' where bucket_id=$1 and name=$2 returning id",[bucket,name])).rows.length,1);
    assert.equal((await db.query('delete from storage.objects where bucket_id=$1 and name=$2 returning id',[bucket,name])).rows.length,1);
  }
});
for(const name of ['owned/ms/production','owned/ms/production/','owned/ms/production/observation/id/hash']) test(`reserved prefix cannot be precreated: ${name}`,async()=>{
  await asUser();await assert.rejects(db.query('insert into storage.objects(bucket_id,name) values($1,$2)',[buckets[0],name]),/row-level security/);
});
test('an overlapping permissive policy cannot bypass the restrictive boundary',async()=>{
  await db.exec('create policy synthetic_overlap on storage.objects for all to authenticated using(true) with check(true)');
  await asUser(stranger,'admin');
  assert.equal((await db.query('delete from storage.objects where name=$1 returning id',[protectedName])).rows.length,0);
  await assert.rejects(db.query('insert into storage.objects(bucket_id,name) values($1,$2)',[buckets[1],protectedName+'-other']),/row-level security/);
});
test('another bucket retains its own independent write policy',async()=>{
  await db.exec("insert into storage.buckets values('other','other',false); create policy synthetic_other on storage.objects for all to authenticated using(bucket_id='other') with check(bucket_id='other')");
  await asUser();await db.query("insert into storage.objects(bucket_id,name) values('other',$1)",[protectedName]);
  assert.equal((await db.query("delete from storage.objects where bucket_id='other' returning id")).rows.length,1);
});
test('a client cannot move an allowed other-bucket object into the protected bucket prefix',async()=>{
  await db.exec("insert into storage.buckets values('other','other',false); create policy synthetic_other on storage.objects for all to authenticated using(bucket_id='other') with check(bucket_id='other')");
  await asUser();await db.query("insert into storage.objects(bucket_id,name) values('other',$1)",[protectedName+'-move']);
  await assert.rejects(db.query("update storage.objects set bucket_id='project-exports' where bucket_id='other' and name=$1",[protectedName+'-move']),/row-level security/);
});
for(const actor of ['stranger','anon']) test(`unchanged membership policies still refuse unrelated ${actor}`,async()=>{
  await asUser(stranger,'member',actor==='anon'?'anon':'authenticated');
  assert.equal((await db.query('select id from storage.objects')).rows.length,0);
  await assert.rejects(db.query("insert into storage.objects(bucket_id,name) values('project-assets','owned/frames/foreign.jpg')"),/row-level security/);
});
test('the actual service-role BYPASSRLS path still creates and reads worker evidence',async()=>{
  await asUser(owner,'member','service_role');
  for(const bucket of buckets) {
    await db.query('insert into storage.objects(bucket_id,name) values($1,$2)',[bucket,protectedName+'-worker']);
    assert.equal((await db.query('select id from storage.objects where bucket_id=$1 and name=$2',[bucket,protectedName])).rows.length,1);
    assert.equal((await db.query('delete from storage.objects where bucket_id=$1 and name=$2 returning id',[bucket,protectedName+'-worker'])).rows.length,1);
  }
});
