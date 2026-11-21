import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import Fastify from 'fastify';
import type postgres from 'postgres';
import {beforeAll,afterAll,describe,it,expect} from 'vitest';
import {z} from 'zod';
import {createMutationService,DomainError} from './core.js';
import {registerPromotionRoutes,promotionCode,promoterSignals} from './promotions.js';
import {registerPlatformRoutes} from './platform.js';
// Isolated embedded PostgreSQL. No application data.
const embedded=new PGlite();
function adapter(client:any):postgres.Sql{const sql:any=(parts:string|TemplateStringsArray|unknown[],...values:any[])=>{if(typeof parts==='string')return {identifier:`"${parts}"`};if(!('raw'in parts))return {list:parts};const params:any[]=[];let query=parts[0]??'';values.forEach((value,index)=>{if(value&&typeof value==='object'&&'identifier'in value)query+=value.identifier;else if(value&&typeof value==='object'&&'list'in value)query+='('+value.list.map((v:unknown)=>{params.push(v);return '$'+params.length;}).join(',')+')';else{params.push(value);query+='$'+params.length;}query+=parts[index+1]??'';});return client.query(query,params).then((r:any)=>r.rows);};sql.json=JSON.stringify;sql.begin=(run:any)=>client.transaction((tx:any)=>run(adapter(tx)));return sql;}
const db=adapter(embedded),app=Fastify({genReqId:()=>randomUUID()});
const users={promoter:randomUUID(),member:randomUUID(),admin:randomUUID()};const accounts:Record<string,string>={};let current:'promoter'|'member'|'admin'='promoter';
async function one(query:string,params:unknown[]=[]){return(await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
beforeAll(async()=>{await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);const directory=new URL('../../../supabase/migrations/',import.meta.url);for(const name of(await readdir(directory)).filter(n=>n.endsWith('.sql')).sort())await embedded.exec(await readFile(new URL(name,directory),'utf8'));
 for(const [key,id] of Object.entries(users)){await embedded.query('insert into auth.users values($1)',[id]);accounts[key]=(await one("insert into accounts(user_id,display_name) values($1,$2) returning id",[id,`Embedded ${key}`])).id;}
 await embedded.query("insert into account_roles(account_id,role,granted_by) values($1,'promoter',$2),($3,'admin',$2)",[accounts.promoter,users.admin,accounts.admin]);
 app.setErrorHandler((e,_req,reply)=>reply.code(e instanceof DomainError?e.status:e instanceof z.ZodError?422:500).send({error:e instanceof DomainError?e.code:e instanceof z.ZodError?'validation_failed':(e as Error).message}));
 registerPromotionRoutes(app,{db,actor:()=>users[current],account:async()=>({id:accounts[current]!,display_name:'Unit',status:'active'}),mutate:createMutationService(db)});
 registerPlatformRoutes(app,{db,actor:()=>users[current],account:async()=>({id:accounts[current]!,display_name:'Unit',status:'active'}),mutate:createMutationService(db)});await app.ready();});
afterAll(async()=>{await app.close();await embedded.close();});
const req=(method:'GET'|'POST',url:string,payload?:object)=>app.inject({method,url,headers:{'idempotency-key':randomUUID()},...(payload?{payload}:{})});
describe('promotions: trial links, single redemption per account, admin visibility',()=>{
 it('generates codes from the unambiguous alphabet and flags descriptive signals only',()=>{
  expect(promotionCode(Buffer.from([0,1,2,3,4,5,6,7,8,9]))).toBe('ABCDEFGHJK');expect(promotionCode()).toMatch(/^[A-Z2-9]{10}$/);
  expect(promoterSignals({links_total:12,uses_total:1,links_last_7_days:0})).toEqual(['many_links_few_uses']);
  expect(promoterSignals({links_total:20,uses_total:15,links_last_7_days:16})).toEqual(['link_burst']);
  expect(promoterSignals({links_total:3,uses_total:0,links_last_7_days:3})).toEqual([]);
 });
 it('lets a promoter create and revoke links; members without the role are refused',async()=>{
  current='member';expect((await req('GET','/promotions/links')).json().error).toBe('promotions_permission_required');
  expect((await req('POST','/promotions/links',{label:'Meetup',trial_days:14,max_uses:2})).json().error).toBe('operation_permission_denied');
  current='promoter';const created=await req('POST','/promotions/links',{label:'Meetup',trial_days:14,max_uses:2});expect(created.statusCode,created.body).toBe(200);
  const link=created.json().link;expect(link.code).toMatch(/^[A-Z2-9]{10}$/);expect(link.status).toBe('active');
  const list=(await req('GET','/promotions/links')).json();expect(list.links[0].id).toBe(link.id);expect(list.links[0].uses).toBe(0);expect(list.share_path).toBe('#/trial/');
  const other=(await req('POST','/promotions/links',{label:'Old',trial_days:7,max_uses:1})).json().link;
  expect((await req('POST',`/promotions/links/${other.id}/revoke`,{reason:'Event over'})).json().link.status).toBe('revoked');
  expect((await req('POST',`/promotions/links/${other.id}/revoke`,{reason:'Again'})).json().error).toBe('promotion_link_not_active');
  current='member';expect((await req('POST','/account/trial/redeem',{code:other.code})).json().error).toBe('trial_code_invalid');
 });
 it('redeems once per account, never for the promoter, and stops at the use limit; admin sees it all',async()=>{
  current='promoter';const link=(await req('POST','/promotions/links',{label:'Launch',trial_days:10,max_uses:1})).json().link;
  expect((await req('POST','/account/trial/redeem',{code:link.code})).json().error).toBe('trial_code_is_your_own');
  current='member';expect((await req('GET','/account/trial')).json().trial).toBeNull();
  const redeemed=await req('POST','/account/trial/redeem',{code:link.code.toLowerCase()});expect(redeemed.statusCode,redeemed.body).toBe(200);
  const trial=(await req('GET','/account/trial')).json().trial;expect(trial.active).toBe(true);expect(trial.label).toBe('Launch');
  expect((new Date(trial.trial_ends_at).getTime()-new Date(trial.trial_starts_at).getTime())/86_400_000).toBeCloseTo(10,3);
  expect((await req('POST','/account/trial/redeem',{code:link.code})).json().error).toBe('trial_already_redeemed');
  current='admin';expect((await req('POST','/account/trial/redeem',{code:link.code})).json().error).toBe('trial_code_exhausted');
  const admin=(await req('GET','/admin/promotions')).json();
  const promoter=admin.promoters.find((p:any)=>p.account_id===accounts.promoter);expect(promoter.uses_total).toBe(1);expect(promoter.active_trials).toBe(1);expect(promoter.rewards_pending).toBe(1);
  const redemption=admin.redemptions.find((r:any)=>r.code===link.code);expect(redemption.member).toBe('Embedded member');expect(redemption.reward_status).toBe('pending_policy');
  expect((await req('POST',`/admin/promotions/redemptions/${redemption.id}/reward`,{status:'granted',note:'Unit decision'})).json().redemption.reward_status).toBe('granted');
  expect((await req('POST',`/admin/promotions/redemptions/${redemption.id}/reward`,{status:'withheld',note:'Again'})).json().error).toBe('reward_already_decided');
  await expect(embedded.query("update promotion_redemptions set trial_ends_at=now()+interval '1 year' where id=$1",[redemption.id])).rejects.toThrow();
  current='member';expect((await req('GET','/admin/promotions')).json().error).toBe('admin_permission_required');
 });
 it('lets a promoter read promoter-audience What’s New posts',async()=>{
  const id=randomUUID();
  await embedded.query("insert into product_updates(id,title,body,audience,status,published_at) values($1,'Promoter note','For promoters only.','promoters','published',now())",[id]);
  current='member';expect((await req('GET','/updates')).json().updates.find((u:any)=>u.id===id)).toBeUndefined();
  current='promoter';expect((await req('GET','/updates')).json().updates.find((u:any)=>u.id===id)?.title).toBe('Promoter note');
 });
});
