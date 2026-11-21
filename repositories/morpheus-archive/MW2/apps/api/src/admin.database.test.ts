import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import Fastify from 'fastify';
import type postgres from 'postgres';
import {beforeAll,afterAll,describe,it,expect} from 'vitest';
import {z} from 'zod';
import {createMutationService,DomainError} from './core.js';
import {registerAdminRoutes} from './admin.js';
// Isolated embedded PostgreSQL. No application data.
const embedded=new PGlite();
function adapter(client:any):postgres.Sql{const sql:any=(parts:string|TemplateStringsArray|unknown[],...values:any[])=>{if(typeof parts==='string')return {identifier:`"${parts}"`};if(!('raw'in parts))return {list:parts};const params:any[]=[];let query=parts[0]??'';values.forEach((value,index)=>{if(value&&typeof value==='object'&&'identifier'in value)query+=value.identifier;else if(value&&typeof value==='object'&&'list'in value)query+='('+value.list.map((v:unknown)=>{params.push(v);return '$'+params.length;}).join(',')+')';else{params.push(value);query+='$'+params.length;}query+=parts[index+1]??'';});return client.query(query,params).then((r:any)=>r.rows);};sql.json=JSON.stringify;sql.begin=(run:any)=>client.transaction((tx:any)=>run(adapter(tx)));return sql;}
const db=adapter(embedded),app=Fastify({genReqId:()=>randomUUID()});
const users={superAdmin:randomUUID(),admin:randomUUID(),member:randomUUID()};const accounts:Record<string,string>={};
async function one(query:string,params:unknown[]=[]){return(await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
beforeAll(async()=>{await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);const directory=new URL('../../../supabase/migrations/',import.meta.url);for(const name of(await readdir(directory)).filter(n=>n.endsWith('.sql')).sort())await embedded.exec(await readFile(new URL(name,directory),'utf8'));
 for(const [key,user] of Object.entries(users)){await embedded.query('insert into auth.users values($1)',[user]);accounts[key]=(await one("insert into accounts(user_id,display_name) values($1,$2) returning id",[user,`Embedded ${key}`])).id;}
 await embedded.query("insert into account_roles(account_id,role) values($1,'super_admin'),($2,'admin')",[accounts.superAdmin,accounts.admin]);
 app.setErrorHandler((e,_req,reply)=>reply.code(e instanceof DomainError?e.status:e instanceof z.ZodError?422:500).send({error:e instanceof DomainError?e.code:e instanceof z.ZodError?'validation_failed':(e as Error).message}));
 registerAdminRoutes(app,{db,actor:req=>String(req.headers['x-unit-actor']),account:async userId=>({id:Object.entries(users).find(([,u])=>u===userId)?accounts[Object.entries(users).find(([,u])=>u===userId)![0]]!:'',display_name:'Unit',status:'active'}),mutate:createMutationService(db)});await app.ready();});
afterAll(async()=>{await app.close();await embedded.close();});
const call=(actor:string,method:'GET'|'POST',url:string,payload?:object)=>app.inject({method,url,headers:{'idempotency-key':randomUUID(),'x-unit-actor':actor},...(payload?{payload}:{})});
describe('admin console: members, roles and ledger grants',()=>{
 it('hides the member list from members and shows roles, stories and balances to admins',async()=>{
  expect((await call(users.member,'GET','/admin/members')).statusCode).toBe(403);
  const list=(await call(users.admin,'GET','/admin/members')).json();
  expect(list.members.map((m:any)=>m.display_name).sort()).toEqual(['Embedded admin','Embedded member','Embedded superAdmin']);
  expect(list.members.find((m:any)=>m.id===accounts.superAdmin).roles).toEqual(['super_admin']);expect(list.visibility.roles_are_not_plans).toBe(true);
 });
 it('lets admins grant staff roles but reserves admin-level roles for a super admin and protects the last super admin',async()=>{
  expect((await call(users.admin,'POST',`/admin/members/${accounts.member}/roles`,{role:'beta',action:'grant',reason:'Beta cohort'})).json().roles).toEqual(['member','beta']);
  expect((await call(users.admin,'POST',`/admin/members/${accounts.member}/roles`,{role:'admin',action:'grant',reason:'Escalation'})).json().error).toBe('super_admin_required');
  expect((await call(users.superAdmin,'POST',`/admin/members/${accounts.member}/roles`,{role:'admin',action:'grant',reason:'New operations admin'})).json().roles.sort()).toEqual(['admin','beta','member']);
  expect((await call(users.superAdmin,'POST',`/admin/members/${accounts.superAdmin}/roles`,{role:'super_admin',action:'revoke',reason:'Mistake'})).json().error).toBe('last_super_admin_protected');
  // Revoke again so the member is an ordinary member for the ledger checks below.
  expect((await call(users.superAdmin,'POST',`/admin/members/${accounts.member}/roles`,{role:'admin',action:'revoke',reason:'Temporary'})).json().roles.sort()).toEqual(['beta','member']);
  expect((await call(users.member,'POST',`/admin/members/${accounts.admin}/roles`,{role:'beta',action:'grant',reason:'x'})).statusCode).toBe(403);
  expect((await one("select count(*)::int n from mw2_private.audit_events where action in ('admin.role.grant','admin.role.revoke')")).n).toBe(3);
 });
 it('records credit grants as new ledger entries and never overdraws',async()=>{
  const grant=await call(users.admin,'POST',`/admin/members/${accounts.member}/credits`,{amount_credits:250,basis:'promotion',reason:'Welcome promotion'});
  expect(grant.statusCode,grant.body).toBe(200);expect(grant.json().entry.amount_millicredits).toBe('250000');expect(grant.json().entry.basis).toBe('promotion');
  expect((await call(users.admin,'POST',`/admin/members/${accounts.member}/credits`,{amount_credits:-300,basis:'correction',reason:'Too much'})).json().error).toBe('grant_would_overdraw_balance');
  expect((await call(users.admin,'POST',`/admin/members/${accounts.member}/credits`,{amount_credits:-50,basis:'correction',reason:'Adjust'})).statusCode).toBe(200);
  expect((await one('select sum(amount_millicredits)::text s from ledger_entries where account_id=$1',[accounts.member])).s).toBe('200000');
  expect((await call(users.member,'POST',`/admin/members/${accounts.member}/credits`,{amount_credits:5,basis:'promotion',reason:'self'})).statusCode).toBe(403);
  expect((await call(users.admin,'POST',`/admin/members/${accounts.member}/credits`,{amount_credits:0,basis:'promotion',reason:'zero'})).statusCode).toBe(422);
 });
});
