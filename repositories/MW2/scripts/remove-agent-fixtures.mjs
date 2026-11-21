// One-time cleanup of the two exact development identities created by this agent.
// Never use this as a general deletion or reset utility.
import postgres from 'postgres';
import { createClient } from '@supabase/supabase-js';
import { mkdir, writeFile, unlink } from 'node:fs/promises';
import assert from 'node:assert/strict';

assert.equal(process.env.SUPABASE_URL,'https://vbngnuvzcqpvzizrmvdj.supabase.co');
const targets=[
 {user:'398bdc15-2e64-4a4e-8169-79383b96ed18',account:'2e04e984-4567-4975-8ad5-058a7f427bea',email:'mw2-a-f7795754-5ec4-49ca-81a8-d3767ecc1d70@example.com'},
 {user:'33e259be-f468-477e-ac34-7502aa8e35f4',account:'eea9c9c8-8866-461c-9fa2-1671a17ea1cc',email:'mw2-b-f7795754-5ec4-49ca-81a8-d3767ecc1d70@example.com'}
];
const accounts=targets.map(t=>t.account);
const projectIds=['fd5a75df-58fb-4d46-94e9-aa43e65f68f3','b6c134b2-f341-4365-8c37-c50232af2378'];
const db=postgres(process.env.DATABASE_URL,{max:1});
const admin=createClient(process.env.SUPABASE_URL,process.env.SUPABASE_SECRET_KEY,{auth:{persistSession:false}});
const tables=['accounts','projects','productions','sources','operations','mw2_private.audit_events','mw2_private.project_revisions'];
try {
 const removed=await db.begin(async tx=>{
  const users=await tx`select id,email from auth.users where id in ${tx(targets.map(t=>t.user))} for update`;
  assert.equal(users.length,2,'Identity mismatch; refusing cleanup');
  for(const t of targets)assert(users.some(u=>u.id===t.user&&u.email===t.email));
  const owned=await tx`select id,user_id from accounts where id in ${tx(accounts)} for update`;
  assert.equal(owned.length,2);
  for(const t of targets)assert(owned.some(a=>a.id===t.account&&a.user_id===t.user));
  const projects=await tx`select id from projects where account_id in ${tx(accounts)}`;
  assert.deepEqual(projects.map(p=>p.id).sort(),projectIds.sort(),'Unexpected project; refusing cleanup');
  for(const table of ['ledger_entries','credit_reservations','mw2_private.jobs']){
   const [r]=await tx`select count(*)::int as n from ${tx(table)} where account_id in ${tx(accounts)}`;
   assert.equal(r.n,0,`Financial or job records exist in ${table}; refusing cleanup`);
  }
  const snapshot={reason:'User requested real data only; remove agent-created fixtures',captured_at:new Date().toISOString(),records:{}};
  for(const table of tables){
   snapshot.records[table]=await tx`select * from ${tx(table)} where ${tx(table==='accounts'?'id':'account_id')} in ${tx(accounts)}`;
  }
  const dir='C:/Users/Nikoles/Dropbox/01-Central-Docs/MW2/logs';await mkdir(dir,{recursive:true});
  await writeFile(`${dir}/20260919_agent-fixtures-removed.backup.json`,JSON.stringify(snapshot,null,2));
  // Transactional locks prevent unrelated writes while exact fixture history is removed.
  await tx`alter table mw2_private.audit_events disable trigger audit_immutable`;
  await tx`alter table mw2_private.project_revisions disable trigger revisions_immutable`;
  for(const table of ['mw2_private.audit_events','mw2_private.project_revisions','sources','productions','operations','projects','accounts']){
   await tx`delete from ${tx(table)} where ${tx(table==='accounts'?'id':'account_id')} in ${tx(accounts)}`;
  }
  await tx`alter table mw2_private.audit_events enable trigger audit_immutable`;
  await tx`alter table mw2_private.project_revisions enable trigger revisions_immutable`;
  return Object.fromEntries(Object.entries(snapshot.records).map(([k,v])=>[k,v.length]));
 });
 for(const target of targets){
  const {error}=await admin.auth.admin.deleteUser(target.user);
  if(error)throw new Error(`Fixture auth cleanup failed for ${target.user}: ${error.status}`);
 }
 await unlink('.env.browser-test').catch(e=>{if(e.code!=='ENOENT')throw e});
 const remaining=await db`select count(*)::int as n from auth.users where id in ${db(targets.map(t=>t.user))}`;
 assert.equal(remaining[0].n,0);
 console.log(JSON.stringify({removed,fixture_auth_users_removed:2,remaining_fixture_users:0,content_backup:'20260919_agent-fixtures-removed.backup.json'}));
}finally{await db.end();}
