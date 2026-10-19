// Disposable PostgreSQL only. No deployment credentials and no published network port.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { readFile, readdir } from 'node:fs/promises';
import { setTimeout as delay } from 'node:timers/promises';

const execute = (command,args,input='') => new Promise((resolve,reject) => {
 const child=spawn(command,args,{stdio:['pipe','pipe','pipe'],windowsHide:true});
 let output='',errors='';
 child.stdout.on('data',chunk=>output+=chunk);
 child.stderr.on('data',chunk=>errors+=chunk);
 child.on('error',reject);
 child.on('close',code=>code===0?resolve(output.trim()):reject(new Error(errors.trim()||output.trim()||'process failed')));
 child.stdin.on('error',()=>{});
 child.stdin.end(input);
});
const literal = value => value===null?'null':typeof value==='number'?String(value):
 typeof value==='boolean'?String(value):"'"+(typeof value==='object'?JSON.stringify(value):String(value)).replaceAll("'","''")+"'"+(typeof value==='object'?'::jsonb':'');
export async function createAuthenticationFixture() {
 const container='samo_authentication_contract_'+process.pid+'_'+Date.now();
 let started=false;
 const ids={
  owner_user_id:'user_authentication_owner',other_owner_user_id:'user_authentication_other',
  auth_subject:'11111111-1111-4111-8111-111111111111',other_auth_subject:'22222222-2222-4222-8222-222222222222',
  project_id:'project_authentication_owner',other_project_id:'project_authentication_other'
 };
 const query=async(statement,role='postgres')=>{
  assert.ok(['postgres','service_role','anon','authenticated'].includes(role));
  return execute('docker',['exec','-i',container,'psql','-X','-q','-A','-t','-v','ON_ERROR_STOP=1','-U','postgres','-d','postgres'],
   (role==='postgres'?'':'set role '+role+';\n')+statement);
 };
 const rpc=async(name,args)=>{
  assert.match(name,/^sa_[a-z_]+$/);
  try {
   const result=await query('select public.'+name+'('+Object.entries(args).map(([key,value])=>{
    assert.match(key,/^[a-z_]+$/);return key+'=>'+literal(value);
   }).join(',')+');','service_role');
   return result?JSON.parse(result):null;
  } catch(error) {
   // Match the production RPC's symbolic error code, without changing raw SQL assertions.
   const databaseMessage=error.message.match(/(?:^|\n)ERROR:\s+([^\r\n]+)/)?.[1];
   if(databaseMessage && /^[A-Za-z][A-Za-z0-9_]*$/.test(databaseMessage)) {
    error.code=databaseMessage;
    error.message=databaseMessage;
   }
   throw error;
  }
 };
 const waitReady=async()=>{
  for(let attempt=0;attempt<100;attempt++) {
   // The init-time temporary server listens on a Unix socket only; wait for final TCP readiness.
   try {await execute('docker',['exec',container,'pg_isready','-h','127.0.0.1','-U','postgres']);return;} catch {await delay(200);}
  }
  throw new Error('Disposable PostgreSQL did not become ready');
 };
 const close=async()=>{if(started){await execute('docker',['rm','--force',container]);started=false;}};
 try {
  await execute('docker',['run','--detach','--rm','--name',container,'-e','POSTGRES_HOST_AUTH_METHOD=trust','postgres:17-alpine']);
  started=true;await waitReady();
  await query("create role anon; create role authenticated; create role service_role bypassrls; create schema auth; create table auth.users(id uuid primary key); insert into auth.users values ('11111111-1111-4111-8111-111111111111'),('22222222-2222-4222-8222-222222222222');");
  const folder=new URL('../supabase/migrations/',import.meta.url);
  const names=await readdir(folder);
  for(const suffix of ['_samo_authority.sql','_samo_authentication.sql']) {
   const matching=names.filter(name=>name.endsWith(suffix));assert.equal(matching.length,1);
   const ddl=await readFile(new URL(matching[0],folder),'utf8');
   await query(ddl);await query(ddl);
  }
  await query("insert into public.sa_users(id,auth_subject) values ('"+ids.owner_user_id+"','11111111-1111-4111-8111-111111111111'),('"+ids.other_owner_user_id+"','22222222-2222-4222-8222-222222222222');"+
   "insert into public.sa_projects(id,owner_user_id,title) values ('"+ids.project_id+"','"+ids.owner_user_id+"','authentication_owner'),('"+ids.other_project_id+"','"+ids.other_owner_user_id+"','authentication_other');");
  return {...ids,rpc,query,close,restart:async()=>{await execute('docker',['restart',container]);await waitReady();}};
 } catch(error) {
  await close();throw error;
 }
}
