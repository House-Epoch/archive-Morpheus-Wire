import { PGlite } from '@electric-sql/pglite';
import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import Fastify from 'fastify';
import type postgres from 'postgres';
import { afterAll,beforeAll,describe,expect,it } from 'vitest';
import { createMutationService,DomainError } from './core.js';
import { mcpOrigin,pkceChallenge,registerMcpRoutes } from './mcp.js';

// Real SQL semantics in an isolated embedded database. Auth identities here are test doubles,
// not Supabase sessions or live integration evidence. No live grants or provider calls.
const embedded=new PGlite();
function sqlAdapter(client:any):postgres.Sql {
 const sql:any=(parts:string|TemplateStringsArray,...values:any[])=>{
  if(typeof parts==='string')return {identifier:`"${parts.replaceAll('"','""')}"`};
  const params:any[]=[];let query=parts[0]??'';
  values.forEach((value,index)=>{if(value&&typeof value==='object'&&'identifier'in value)query+=value.identifier;else{params.push(value);query+=`$${params.length}`;}query+=parts[index+1]??'';});
  return client.query(query,params).then((r:any)=>r.rows);
 };
 sql.json=(value:any)=>JSON.stringify(value);
 sql.begin=(run:any)=>client.transaction((tx:any)=>run(sqlAdapter(tx)));
 return sql as postgres.Sql;
}
const db=sqlAdapter(embedded),app=Fastify({genReqId:()=>randomUUID()});
const user='30000000-0000-4000-8000-000000000001';let accountId:string,projectId:string,projectRevision:string,otherProjectId:string;
const origin='https://studio.example.test',redirect='http://127.0.0.1:8765/callback';
const verifier='a'.repeat(43);
let clientId:string,accessToken:string,grantId:string;
async function one(query:string,params:unknown[]=[]) {return (await embedded.query<Record<string,any>>(query,params)).rows[0]!;}
async function authorize(scopes='account:read projects:read bible:read sources:read sources:write productions:write') {
 const q=new URLSearchParams({response_type:'code',client_id:clientId,redirect_uri:redirect,resource:`${origin}/mcp`,scope:scopes,state:'unit-state',code_challenge:pkceChallenge(verifier),code_challenge_method:'S256'});
 const start=await app.inject({url:`/oauth/authorize?${q}`});expect(start.statusCode).toBe(302);
 const requestId=start.headers.location!.split('/').at(-1)!;
 const consent=await app.inject({method:'POST',url:'/api/account/connections/authorize',payload:{request_id:requestId,decision:'approve',scopes:scopes.split(' '),project_ids:[projectId]}});
 expect(consent.statusCode).toBe(200);const next=new URL(consent.json().redirect_url);expect(next.searchParams.get('state')).toBe('unit-state');
 return {code:next.searchParams.get('code')!,grantId:consent.json().grant_id as string};
}
async function token(code:string,extra:Record<string,string>={}) {
 return app.inject({method:'POST',url:'/oauth/token',headers:{'content-type':'application/x-www-form-urlencoded'},payload:new URLSearchParams({grant_type:'authorization_code',code,client_id:clientId,redirect_uri:redirect,resource:`${origin}/mcp`,code_verifier:verifier,...extra}).toString()});
}
async function call(name:string,args:object={},tokenValue=accessToken) {
 return app.inject({method:'POST',url:'/mcp',headers:{authorization:`Bearer ${tokenValue}`,accept:'application/json, text/event-stream','mcp-protocol-version':'2025-11-25'},payload:{jsonrpc:'2.0',id:1,method:'tools/call',params:{name,arguments:args}}});
}
beforeAll(async()=>{
 await embedded.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);
 create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;
 grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 for(const name of ['20260919173250_mw2_foundation.sql','20260919174538_secure_function_search_paths.sql','20260919183122_knowledge_and_worker.sql','20260919192133_platform_accounts_library_governance.sql','20260919193409_scoped_remote_mcp_oauth.sql','20260920223000_mcp_ops_observe_scope.sql'])await embedded.exec(await readFile(new URL(`../../../supabase/migrations/${name}`,import.meta.url),'utf8'));
 await embedded.query('insert into auth.users values($1)',[user]);
 accountId=(await one("insert into accounts(user_id,display_name) values($1,'Isolated MCP tests') returning id",[user])).id;
 const project=await one("insert into projects(account_id,name) values($1,'Allowed story') returning id,revision_id",[accountId]);projectId=project.id;projectRevision=project.revision_id;
 otherProjectId=(await one("insert into projects(account_id,name) values($1,'Outside grant') returning id",[accountId])).id;
 app.setErrorHandler((error,_req,reply)=>reply.code(error instanceof DomainError?error.status:500).send({error:error instanceof DomainError?error.code:'unexpected_test_error'}));
 app.register(async secured=>{
  registerMcpRoutes(app,secured,{db,actor:()=>user,account:async()=>({id:accountId,display_name:'Isolated MCP tests',status:'active'}),mutate:createMutationService(db)},{publicOrigin:origin});
 },{prefix:'/api'});
 await app.ready();
 const registration=await app.inject({method:'POST',url:'/oauth/register',payload:{client_name:'Unit external client',redirect_uris:[redirect]}});
 expect(registration.statusCode).toBe(201);clientId=registration.json().client_id;
});
afterAll(async()=>{await app.close();await embedded.close();});

describe('MCP OAuth and durable authority',()=>{
 it('publishes discovery and rejects forged authorization or hostile origins',async()=>{
  const metadata=await app.inject({url:'/.well-known/oauth-protected-resource/mcp'});
  expect(metadata.json().resource).toBe(`${origin}/mcp`);
  const missing=await app.inject({method:'POST',url:'/mcp',payload:{}});
  expect(missing.statusCode).toBe(401);expect(missing.headers['www-authenticate']).toContain('resource_metadata=');
  const forged=await app.inject({method:'POST',url:'/mcp',headers:{authorization:'Bearer unrelated-supabase-token'},payload:{}});
  expect(forged.statusCode).toBe(401);
  const hostile=await app.inject({method:'POST',url:'/mcp',headers:{origin:'https://attacker.example'},payload:{}});
  expect(hostile.statusCode).toBe(403);
 });
 it('requires exact redirects, S256 and explicit resource binding',async()=>{
  for(const redirectUri of ['http://public.example/cb','https://user:pass@example.com/cb','https://example.com/cb#token']){
   const response=await app.inject({method:'POST',url:'/oauth/register',payload:{client_name:'Bad redirect',redirect_uris:[redirectUri]}});expect(response.statusCode).toBe(400);
  }
  const grant=await authorize();grantId=grant.grantId;
  expect((await token(grant.code,{resource:'https://other.example/mcp'})).statusCode).toBe(400);
  expect((await token(grant.code,{redirect_uri:'http://127.0.0.1:8765/another'})).statusCode).toBe(400);
  expect((await token(grant.code,{code_verifier:'b'.repeat(43)})).statusCode).toBe(400);
  const exchange=await token(grant.code);expect(exchange.statusCode).toBe(200);accessToken=exchange.json().access_token;
  expect(exchange.json().expires_in).toBeGreaterThan(3500);
  const stored=await one('select token_hash from mw2_private.mcp_tokens where grant_id=$1',[grantId]);expect(stored.token_hash).not.toBe(accessToken);expect(stored.token_hash).toHaveLength(64);
 });
 it('negotiates stateless HTTP and discovers only scoped tools',async()=>{
  const init=await app.inject({method:'POST',url:'/mcp',headers:{authorization:`Bearer ${accessToken}`,accept:'application/json, text/event-stream'},payload:{jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2025-11-25',capabilities:{},clientInfo:{name:'unit',version:'1'}}}});
  expect(init.statusCode).toBe(200);expect(init.json().result.protocolVersion).toBe('2025-11-25');
  const tools=await app.inject({method:'POST',url:'/mcp',headers:{authorization:`Bearer ${accessToken}`,accept:'application/json, text/event-stream'},payload:{jsonrpc:'2.0',id:2,method:'tools/list'}});
  expect(tools.json().result.tools.some((t:any)=>t.name==='mw2_source_create')).toBe(true);
  expect(tools.json().result.tools.some((t:any)=>t.name==='mw2_wallet_get')).toBe(false);
  const notification=await app.inject({method:'POST',url:'/mcp',headers:{authorization:`Bearer ${accessToken}`,accept:'application/json, text/event-stream'},payload:{jsonrpc:'2.0',method:'notifications/initialized'}});
  expect(notification.statusCode).toBe(202);expect(notification.body).toBe('');
 });
 it('cannot widen story access, financial authority or paid capabilities',async()=>{
  const projects=await call('mw2_projects_list');expect(projects.json().result.structuredContent.projects.map((p:any)=>p.id)).toEqual([projectId]);
  const forbidden=await call('mw2_sources_list',{project_id:otherProjectId});expect(forbidden.json().result.isError).toBe(true);
  expect((await call('mw2_wallet_get')).statusCode).toBe(403);
  expect((await call('generate_video',{})).json().error.code).toBe(-32602);
 });
 it('runs shared source and production mutations once with revision and audit evidence',async()=>{
  const args={project_id:projectId,expected_project_revision_id:projectRevision,idempotency_key:'mcp-source-unit',title:'Unit source',authored_text:'Creative text in an isolated SQL test.'};
  const first=await call('mw2_source_create',args);expect(first.json().result.isError).toBe(false);
  const second=await call('mw2_source_create',args);expect(second.json().result.structuredContent.source.id).toBe(first.json().result.structuredContent.source.id);
  expect((await call('mw2_source_create',{...args,authored_text:'Different text'})).json().result.isError).toBe(true);
  expect((await call('mw2_source_create',{...args,idempotency_key:'stale-source-unit',expected_project_revision_id:randomUUID()})).json().result.isError).toBe(true);
  expect((await one('select count(*)::int as count from public.sources')).count).toBe(1);
  const operation=await one("select id,project_id,input_snapshot from public.operations where operation_type='source.create'");expect(operation.project_id).toBe(projectId);expect(operation.input_snapshot.title).toBe('Unit source');
  expect((await one('select count(*)::int as count from mw2_private.audit_events where operation_id=$1',[operation.id])).count).toBe(1);
  const production=await call('mw2_production_create',{project_id:projectId,expected_project_revision_id:projectRevision,idempotency_key:'mcp-production-unit',name:'Unit comic',output_mode:'comic'});expect(production.json().result.isError).toBe(false);
 });
 it('revocation fences subsequent calls and prior idempotency results',async()=>{
  const revoked=await app.inject({method:'POST',url:`/api/account/connections/${grantId}/revoke`,headers:{'idempotency-key':'revoke-grant-unit'},payload:{}});expect(revoked.statusCode).toBe(200);
  expect((await call('mw2_account_get')).statusCode).toBe(401);
  expect((await call('mw2_source_create',{project_id:projectId,expected_project_revision_id:projectRevision,idempotency_key:'mcp-source-unit',title:'Unit source',authored_text:'Creative text in an isolated SQL test.'})).statusCode).toBe(401);
 });
 it('detects authorization-code replay and revokes its issued token',async()=>{
  const grant=await authorize('account:read');const exchange=await token(grant.code);expect(exchange.statusCode).toBe(200);
  expect((await token(grant.code)).statusCode).toBe(400);
  expect((await call('mw2_account_get',{},exchange.json().access_token)).statusCode).toBe(401);
 });
 it('checks transaction authority before returning an idempotent result',async()=>{
  const mutate=createMutationService(db);let ran=false;
  await expect(mutate(user,randomUUID(),'source.create','mcp-source-unit',{id:projectId,title:'Unit source',authored_text:'Creative text in an isolated SQL test.',origin:'authored',expected_project_revision_id:projectRevision},async()=>{ran=true;return {targetId:projectId,result:{}};},async()=>{throw new DomainError(403,'grant_revoked');})).rejects.toThrow('grant_revoked');
  expect(ran).toBe(false);
 });
 it('keeps credential digests inaccessible to authenticated Data API users',async()=>{
  await embedded.exec('set role authenticated');
  try{await expect(embedded.query('select * from mw2_private.mcp_tokens')).rejects.toThrow(/permission denied/);await expect(embedded.query('update public.mcp_grants set revoked_at=null')).rejects.toThrow(/permission denied/);}finally{await embedded.exec('reset role');}
 });
 it('fences active tokens when the account is suspended',async()=>{
  const grant=await authorize('account:read');const exchange=await token(grant.code);expect(exchange.statusCode).toBe(200);
  await embedded.query("update public.accounts set status='suspended' where id=$1",[accountId]);
  expect((await call('mw2_account_get',{},exchange.json().access_token)).statusCode).toBe(401);
  await embedded.query("update public.accounts set status='active' where id=$1",[accountId]);
 });
 it('uses a configured canonical origin and never trusts a request Host',()=>{
  expect(mcpOrigin('https://studio.example.test')).toBe(origin);
  expect(mcpOrigin('http://public.example')).toBeNull();
  expect(mcpOrigin('https://studio.example.test/elsewhere')).toBeNull();
  expect(mcpOrigin('http://127.0.0.1:3000')).toBe('http://127.0.0.1:3000');
 });
 it('keeps ops:observe account-scoped for members and platform-wide for admin',async()=>{
  const otherUser=randomUUID();
  await embedded.query('insert into auth.users values($1)',[otherUser]);
  const otherAccount=(await one("insert into accounts(user_id,display_name) values($1,'Other ops account') returning id",[otherUser])).id;
  const ownOp=(await one("insert into operations(account_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,'scene.pose.resolve',$2,repeat('c',64),'succeeded',gen_random_uuid()) returning id",[accountId,randomUUID()])).id;
  const foreignOp=(await one("insert into operations(account_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,'scene.pose.resolve',$2,repeat('d',64),'succeeded',gen_random_uuid()) returning id",[otherAccount,randomUUID()])).id;
  const grant=await authorize('ops:observe account:read');
  const exchange=await token(grant.code);expect(exchange.statusCode).toBe(200);
  const memberToken=exchange.json().access_token as string;
  const hidden=await call('mw2_ops_observe_operation',{operation_id:foreignOp},memberToken);
  expect(hidden.json().result.isError).toBe(true);
  expect(hidden.json().result.content[0].text).toBe('operation_not_found');
  const own=await call('mw2_ops_observe_operation',{operation_id:ownOp},memberToken);
  expect(own.json().result.isError).toBe(false);
  expect(own.json().result.structuredContent.observe_scope).toBe('grant_account');
  expect(own.json().result.structuredContent.role_gate).toBe('account');
  const propose=await call('mw2_ops_propose_only',{operation_id:ownOp},memberToken);
  expect(propose.json().result.structuredContent.executable).toBe(false);
  await embedded.query("insert into account_roles(account_id,role) values($1,'admin')",[accountId]);
  const staff=await call('mw2_ops_observe_operation',{operation_id:foreignOp},memberToken);
  expect(staff.json().result.isError).toBe(false);
  expect(staff.json().result.structuredContent.observe_scope).toBe('platform');
  expect(staff.json().result.structuredContent.role_gate).toBe('it_or_admin');
  expect(staff.json().result.structuredContent.operation.account_id).toBe(otherAccount);
 });
});
