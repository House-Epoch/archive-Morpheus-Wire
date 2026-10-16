import test from 'node:test';
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import express from 'express';
import { fixture, gateway, createPayload, resource, users } from './helpers.js';
import { stack } from './stack.js';
import { hash } from '../src/core/db.js';
import { sealer } from '../src/core/providers.js';
import { MEDIA_STYLE_PREFIX, resolveMediaStylePrefix, defaultMediaStyleForScope, composeGenerationPrompt, leadWithMediaStylePrefix } from '../src/core/execution/media-style.js';

const rpc = async (db, action, p, token = 'token0', audience = resource) =>
  (await db.query('select public.mwcp_execution($1,$2,$3,$4::jsonb) result', [token,audience,action,JSON.stringify(p)])).rows[0].result;
const approve = async (db, j, owner = users[0]) => (await db.query('select public.mwcp_execution_approve($1,$2,$3,$4) result', [owner,j.id,j.manifest_hash,j.version])).rows[0].result;
async function project(db, key='execution-project', token='token0') {
  const p = await gateway(db,'create_project',createPayload(key),token);
  const owner = token==='token1' ? users[1] : users[0];
  // Fixture-only prerequisite completion, not part of the production execution API.
  for (const stage of ['brief','story']) await db.query("insert into public.mwcp_stage_state(project_id,owner_user_id,stage_id,status,completed_story_revision) values($1,$2,$3,'completed',0)",[p.id,owner,stage]);
  return p;
}
const spec = p => ({ provider:'higgsfield',stage:'moodboard',tool:'generate_image',arguments:{prompt:'live action. Test'},schema_hash:'a'.repeat(64),source_commit:'b'.repeat(40),story_revision:0,project_revision:p.revision });
const prepared = (db,p,key='execution-key-0001') => rpc(db,'prepare',{project_id:p.id,idempotency_key:key,spec:spec(p)});

test('media style port retains eleven prefixes, overrides, fallback and canonical composition', () => {
  assert.equal(Object.keys(MEDIA_STYLE_PREFIX).length,11);
  assert.equal(defaultMediaStyleForScope('COMIC'),'western_comic');
  assert.equal(defaultMediaStyleForScope('film'),'live_clear');
  for (const [slug,prefix] of Object.entries(MEDIA_STYLE_PREFIX)) assert.equal(resolveMediaStylePrefix(null,slug),prefix.trim());
  assert.equal(resolveMediaStylePrefix(' custom look ','live_clear'),'custom look');
  assert.equal(resolveMediaStylePrefix(null,'typo_slug'),MEDIA_STYLE_PREFIX.live_clear.trim());
  assert.equal(resolveMediaStylePrefix(null,'ink and pencil'),'ink and pencil');
  assert.equal(composeGenerationPrompt('Style','STYLE preset','style details'),'Style\npreset\ndetails');
  assert.equal(leadWithMediaStylePrefix('Style subject','style'),'Style subject');
});

test('execution SQL: approval is separate, claims are single-use, source-bound receipts are not completion', async t => {
  const db=await fixture(); t.after(()=>db.close()); const p=await project(db); const j=await prepared(db,p);
  assert.equal(j.state,'prepared'); assert.equal(j.lease_id,undefined);
  assert.equal((await prepared(db,p)).id,j.id);
  await assert.rejects(prepared(db,{...p,revision:p.revision+1}),/idempotency_conflict/);
  await assert.rejects(rpc(db,'approve',{project_id:p.id,job_id:j.id}),/unknown_action/);
  await assert.rejects(rpc(db,'claim',{project_id:p.id,job_id:j.id,expected_version:1}),/APPROVAL_REQUIRED/);
  await assert.rejects(approve(db,j,users[1]),/not_found/);
  const a=await approve(db,j); assert.equal(a.version,2);
  assert.equal((await approve(db,j)).version,2); // duplicate browser approval does not extend the grant
  const c=await rpc(db,'claim',{project_id:p.id,job_id:j.id,expected_version:a.version});
  assert.equal(c.state,'dispatching'); assert.ok(c.lease_id);
  await assert.rejects(rpc(db,'claim',{project_id:p.id,job_id:j.id,expected_version:a.version}),/APPROVAL_REQUIRED/);
  await assert.rejects(rpc(db,'response',{project_id:p.id,job_id:j.id,lease_id:'00000000-0000-4000-8000-000000000000',response:{}}),/invalid_state/);
  const r=await rpc(db,'response',{project_id:p.id,job_id:j.id,lease_id:c.lease_id,response:{content:[{type:'text',text:'queued'}]}});
  assert.equal(r.state,'response_received'); assert.equal(r.version,4);
  assert.equal((await db.query("select count(*)::int n from public.mwcp_media where project_id=$1",[p.id])).rows[0].n,0);
  assert.equal((await db.query("select count(*)::int n from public.mwcp_stage_state where project_id=$1 and stage_id='moodboard'",[p.id])).rows[0].n,0);
  const events=await rpc(db,'events',{project_id:p.id,after_seq:0,limit:2});
  assert.equal(events.events.length,2); assert.equal(events.has_more,true); assert.equal(events.events[0].owner_user_id,undefined);
  const next=await rpc(db,'events',{project_id:p.id,after_seq:events.next_seq,limit:2}); assert.equal(next.events.length,2); assert.equal(next.has_more,false);
  const replay=await rpc(db,'events',{project_id:p.id,after_seq:events.next_seq,limit:2}); assert.deepEqual(replay,next);
});

test('execution SQL: tenant/scope/RLS isolation, expired consent, stale sources and crash recovery', async t => {
  const db=await fixture(); t.after(()=>db.close()); const p=await project(db); let j=await prepared(db,p);
  await assert.rejects(rpc(db,'read',{project_id:p.id,job_id:j.id},'token1'),/not_found/);
  await assert.rejects(rpc(db,'events',{project_id:p.id},'token1'),/not_found/);
  await assert.rejects(rpc(db,'read',{project_id:p.id,job_id:j.id},'token0','https://another.test/mcp'),/unauthorized/);
  await db.exec('set role authenticated'); await assert.rejects(db.query('select * from public.mwcp_execution_jobs'),/permission denied/); await db.exec('reset role');
  await db.query("update public.mwcp_connections set scopes=array['projects:read','media:read'] where owner_user_id=$1",[users[0]]);
  await assert.rejects(prepared(db,p,'other-key-0001'),/unauthorized/);
  await db.query("update public.mwcp_connections set scopes=array['projects:read','projects:write','media:read','media:write'] where owner_user_id=$1",[users[0]]);
  await approve(db,j);
  await db.query("update public.mwcp_execution_jobs set approval_expires_at=now()-interval '1 second',version=version+1 where id=$1",[j.id]);
  await assert.rejects(rpc(db,'claim',{project_id:p.id,job_id:j.id,expected_version:3}),/APPROVAL_REQUIRED/);
  j=await prepared(db,p,'other-key-0002'); j=await approve(db,j);
  await db.query('update public.mwcp_projects set story_revision=story_revision+1 where id=$1',[p.id]);
  await assert.rejects(rpc(db,'claim',{project_id:p.id,job_id:j.id,expected_version:j.version}),/REVISION_CONFLICT/);
  assert.equal((await rpc(db,'read',{project_id:p.id,job_id:j.id})).source_current,false);
  await db.query('update public.mwcp_projects set story_revision=0 where id=$1',[p.id]);
  const c=await rpc(db,'claim',{project_id:p.id,job_id:j.id,expected_version:j.version});
  await assert.rejects(rpc(db,'recover',{project_id:p.id,job_id:j.id}),/invalid_state/);
  await db.query("update public.mwcp_execution_jobs set lease_expires_at=now()-interval '1 second',version=version+1 where id=$1",[j.id]);
  assert.equal((await rpc(db,'read',{project_id:p.id,job_id:j.id})).reconciliation_due,true);
  const r=await rpc(db,'recover',{project_id:p.id,job_id:j.id}); assert.equal(r.state,'needs_reconciliation');
  await assert.rejects(rpc(db,'claim',{project_id:p.id,job_id:j.id,expected_version:r.version}),/APPROVAL_REQUIRED/);
  await assert.rejects(rpc(db,'response',{project_id:p.id,job_id:j.id,lease_id:c.lease_id,response:{}}),/invalid_state/);
});

async function providerServer() {
  const app=express(); app.use(express.json());
  const state={calls:0, tools:{name:'generate_image',description:'Fixture image generation',inputSchema:{type:'object',properties:{prompt:{type:'string'},model:{type:'string'}},required:['prompt','model'],additionalProperties:false}}, drop:false};
  app.post('/mcp',async(req,res)=>{
    if(req.get('authorization')!=='Bearer provider-test-secret') return res.sendStatus(401);
    if(state.drop && req.body?.method==='tools/call'){state.calls++; req.socket.destroy(); return;}
    const server=new Server({name:'fixture-provider',version:'1.0.0'},{capabilities:{tools:{}}});
    server.setRequestHandler(ListToolsRequestSchema,async()=>({tools:[state.tools]}));
    server.setRequestHandler(CallToolRequestSchema,async()=>{state.calls++;return {content:[{type:'text',text:JSON.stringify({task_id:'upstream-1',status:'queued'})}]};});
    const transport=new StreamableHTTPServerTransport({sessionIdGenerator:undefined,enableJsonResponse:true});
    res.on('close',()=>{void transport.close();void server.close();});
    await server.connect(transport); await transport.handleRequest(req,res,req.body);
  });
  const server=app.listen(0,'127.0.0.1');await new Promise(r=>server.on('listening',r));
  return {state,url:'http://127.0.0.1:'+server.address().port+'/mcp',close:()=>new Promise(r=>server.close(r))};
}
const jobFrom = r => { assert.equal(r.isError,undefined,r.content?.[0]?.text); return r._meta['mw/execution']; };

test('MCP routes: prepare, exact manifest browser approval, one provider call, no model approval bypass', async t=>{
  const remote=await providerServer();t.after(remote.close); const key=randomBytes(32).toString('base64');
  const s=await stack({env:{PROVIDER_TOKEN_KEY:key,PROVIDER_DISPATCH_ENABLED:'true'},discover:async()=>({resource:remote.url})});t.after(s.close);
  const p=await project(s.db,'route-project',hash(s.token));
  await s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)",[JSON.stringify({owner:users[0],provider:'higgsfield',authorization_server:'https://auth.test',client_id:'test',access_enc:sealer(key).seal('provider-test-secret'),scope:'images'})]);
  const args={project_id:p.id,provider:'higgsfield',stage:'moodboard',tool:'generate_image',details:'A rainy courtyard',arguments:{model:'fixture'},idempotency_key:'route-prepare-0001'};
  const prep=jobFrom(await s.call('prepare_provider_job',args)); assert.equal(prep.state,'prepared');assert.equal(remote.state.calls,0);
  assert.ok(prep.spec.arguments.prompt.startsWith(MEDIA_STYLE_PREFIX.live_clear.trim()));
  const unapproved=await s.call('execute_provider_job',{project_id:p.id,job_id:prep.id,expected_version:prep.version});assert.equal(unapproved.isError,true);assert.equal(remote.state.calls,0);
  const review=await fetch(s.url+'/operations/jobs/'+prep.id,{headers:{origin:'https://home.test',authorization:'Bearer session-0'}});
  assert.equal(review.status,200);const reviewed=await review.json();assert.equal(reviewed.spec.arguments.prompt,prep.spec.arguments.prompt);assert.equal(reviewed.lease_id,undefined);
  const url=s.url+'/operations/jobs/'+prep.id+'/approve';
  const consent={manifest_hash:prep.manifest_hash,expected_version:prep.version,approved_by_user:true,accept_unquoted_cost:true};
  const post=(auth,origin='https://home.test',body=consent)=>fetch(url,{method:'POST',headers:{origin,authorization:'Bearer '+auth,'content-type':'application/json'},body:JSON.stringify(body)});
  assert.equal((await post('session-0','https://evil.test')).status,403);
  assert.equal((await post(s.token)).status,401);
  assert.equal((await post('session-0','https://home.test',{...consent,accept_unquoted_cost:false})).status,400);
  assert.equal((await s.call('approve_provider_job',{...consent,project_id:p.id,job_id:prep.id})).isError,true);
  const approval=await post('session-0'); assert.equal(approval.status,200);const a=await approval.json();
  const submitted=jobFrom(await s.call('execute_provider_job',{project_id:p.id,job_id:prep.id,expected_version:a.version}));
  assert.equal(submitted.state,'response_received');assert.equal(remote.state.calls,1);assert.equal(submitted.lease_id,undefined);
  await s.call('execute_provider_job',{project_id:p.id,job_id:prep.id,expected_version:a.version}); assert.equal(remote.state.calls,1);
  const listing=await s.rpc('tools/list');assert.ok(listing.body.result.tools.some(t=>t.name==='get_execution_updates'));
  assert.ok(!listing.body.result.tools.some(t=>t.name==='approve_provider_job'));
});

test('provider contract drift prevents submission; a disconnected response becomes unknown and never retries',async t=>{
  const remote=await providerServer();t.after(remote.close);const key=randomBytes(32).toString('base64');
  const s=await stack({env:{PROVIDER_TOKEN_KEY:key,PROVIDER_DISPATCH_ENABLED:'true'},discover:async()=>({resource:remote.url})});t.after(s.close);
  const p=await project(s.db,'route-project',hash(s.token));
  await s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)",[JSON.stringify({owner:users[0],provider:'higgsfield',authorization_server:'https://auth.test',client_id:'test',access_enc:sealer(key).seal('provider-test-secret'),scope:'images'})]);
  const j=jobFrom(await s.call('prepare_provider_job',{project_id:p.id,provider:'higgsfield',stage:'moodboard',tool:'generate_image',details:'A garden',arguments:{model:'fixture'},idempotency_key:'drift-prepare-0001'}));
  const a=await approve(s.db,j);
  remote.state.tools.description='Changed tool meaning';
  const args={project_id:p.id,job_id:j.id,expected_version:a.version};
  assert.equal((await s.call('execute_provider_job',args)).isError,true);assert.equal(remote.state.calls,0);
  remote.state.tools.description='Fixture image generation';remote.state.drop=true;
  assert.equal(jobFrom(await s.call('execute_provider_job',args)).state,'needs_reconciliation'); assert.equal(remote.state.calls,1);
  await s.call('execute_provider_job',args); assert.equal(remote.state.calls,1);
});
