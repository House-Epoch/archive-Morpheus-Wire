import test from 'node:test';
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import express from 'express';
import { fixture, users, PROJECT } from './helpers.js';
import { stack } from './stack.js';
import { sealer } from '../src/core/providers.js';

const rpc = async (db, action, p, owner = users[0]) =>
  (await db.query('select public.mwcp_execution($1,$2,$3::jsonb) result', [owner,action,JSON.stringify(p)])).rows[0].result;
const approve = async (db, j, owner = users[0]) => (await db.query('select public.mwcp_execution_approve($1,$2,$3,$4) result', [owner,j.job_id,j.manifest_hash,j.version])).rows[0].result;
const spec = (extra = {}) => ({ provider:'higgsfield',route:'cast_turnaround',tool:'generate_image',arguments:{prompt:'Test'},schema_hash:'a'.repeat(64),...extra });
const prepared = (db,key='execution-key-0001',extra={}) => rpc(db,'prepare',{project_id:PROJECT,idempotency_key:key,spec:spec(),...extra});

test('execution SQL: approval is separate, claims are single-use, receipts are not media', async t => {
  const db=await fixture(); t.after(()=>db.close()); const j=await prepared(db);
  assert.match(j.job_id,/^job_[0-9a-f]{32}$/);
  assert.equal(j.state,'prepared'); assert.equal(j.lease_id,undefined);
  assert.equal((await prepared(db)).job_id,j.job_id);
  await assert.rejects(rpc(db,'prepare',{project_id:PROJECT,idempotency_key:'execution-key-0001',spec:spec({tool:'other'})}),/idempotency_conflict/);
  await assert.rejects(rpc(db,'prepare',{project_id:PROJECT,idempotency_key:'execution-key-0009',spec:spec({route:'Cast Turnaround'})}),/invalid_request/);
  await assert.rejects(rpc(db,'approve',{project_id:PROJECT,job_id:j.job_id}),/unknown_action/);
  await assert.rejects(rpc(db,'claim',{project_id:PROJECT,job_id:j.job_id,expected_version:1}),/APPROVAL_REQUIRED/);
  await assert.rejects(approve(db,j,users[1]),/not_found/);
  const a=await approve(db,j); assert.equal(a.version,2);
  assert.equal((await approve(db,j)).version,2); // a duplicate approval does not extend the grant
  const c=await rpc(db,'claim',{project_id:PROJECT,job_id:j.job_id,expected_version:a.version});
  assert.equal(c.state,'dispatching'); assert.ok(c.lease_id);
  await assert.rejects(rpc(db,'claim',{project_id:PROJECT,job_id:j.job_id,expected_version:a.version}),/APPROVAL_REQUIRED/);
  await assert.rejects(rpc(db,'response',{project_id:PROJECT,job_id:j.job_id,lease_id:'00000000-0000-4000-8000-000000000000',response:{}}),/invalid_state/);
  const r=await rpc(db,'response',{project_id:PROJECT,job_id:j.job_id,lease_id:c.lease_id,response:{content:[{type:'text',text:'queued'}]}});
  assert.equal(r.state,'response_received'); assert.equal(r.version,4);
  assert.equal((await db.query("select count(*)::int n from public.mwcp_media where project_id=$1",[PROJECT])).rows[0].n,0);
  const events=await rpc(db,'events',{project_id:PROJECT,after_seq:0,limit:2});
  assert.equal(events.events.length,2); assert.equal(events.has_more,true); assert.equal(events.events[0].owner_user_id,undefined);
  const next=await rpc(db,'events',{project_id:PROJECT,after_seq:events.next_seq,limit:2}); assert.equal(next.events.length,2); assert.equal(next.has_more,false);
  const replay=await rpc(db,'events',{project_id:PROJECT,after_seq:events.next_seq,limit:2}); assert.deepEqual(replay,next);
});

test('manual image retry SQL: only a confirmed failure gets one exact, approval-gated retry', async t => {
  const db = await fixture(); t.after(() => db.close());
  const original = await prepared(db, 'manual-image-original');
  const approved = await approve(db, original);
  const claimed = await rpc(db, 'claim', { project_id: PROJECT, job_id: original.job_id, expected_version: approved.version });
  await rpc(db, 'response', { project_id: PROJECT, job_id: original.job_id, lease_id: claimed.lease_id, response: { isError: true } });
  await rpc(db, 'ingest_fail', { project_id: PROJECT, job_id: original.job_id, error_code: 'provider_job_failed' });

  const retry = await db.query('select public.mwcp_execution_manual_retry($1,$2::jsonb) result',
    [users[0], JSON.stringify({ project_id: PROJECT, job_id: original.job_id })]);
  const job = retry.rows[0].result;
  assert.equal(job.state, 'prepared');
  assert.equal(job.spec.manual_retry_of, original.job_id);
  assert.deepEqual(job.spec.arguments, original.spec.arguments);
  assert.equal(job.spec.provider, original.spec.provider);
  assert.equal(job.spec.tool, original.spec.tool);
  assert.equal((await db.query('select state from public.mwcp_execution_jobs where job_id=$1', [job.job_id])).rows[0].state, 'prepared');

  const duplicate = (await db.query('select public.mwcp_execution_manual_retry($1,$2::jsonb) result',
    [users[0], JSON.stringify({ project_id: PROJECT, job_id: original.job_id })])).rows[0].result;
  assert.equal(duplicate.job_id, job.job_id, 'repeating the manual action is idempotent');
  await assert.rejects(db.query('select public.mwcp_execution_manual_retry($1,$2::jsonb)',
    [users[0], JSON.stringify({ project_id: PROJECT, job_id: job.job_id })]), /manual_retry_unavailable/);
});

test('execution SQL: owner isolation, expired consent and crash recovery', async t => {
  const db=await fixture(); t.after(()=>db.close()); let j=await prepared(db);
  await assert.rejects(rpc(db,'read',{project_id:PROJECT,job_id:j.job_id},users[1]),/not_found/);
  assert.equal((await rpc(db,'events',{project_id:PROJECT},users[1])).events.length,0);
  await assert.rejects(rpc(db,'read',{project_id:PROJECT,job_id:j.job_id},null),/unauthorized/);
  await db.exec('set role authenticated'); await assert.rejects(db.query('select * from public.mwcp_execution_jobs'),/permission denied/); await db.exec('reset role');
  await approve(db,j);
  await db.query("update public.mwcp_execution_jobs set approval_expires_at=now()-interval '1 second',version=version+1 where job_id=$1",[j.job_id]);
  await assert.rejects(rpc(db,'claim',{project_id:PROJECT,job_id:j.job_id,expected_version:3}),/APPROVAL_REQUIRED/);
  j=await prepared(db,'other-key-0002'); j=await approve(db,j);
  const c=await rpc(db,'claim',{project_id:PROJECT,job_id:j.job_id,expected_version:j.version});
  await assert.rejects(rpc(db,'recover',{project_id:PROJECT,job_id:j.job_id}),/invalid_state/);
  await db.query("update public.mwcp_execution_jobs set lease_expires_at=now()-interval '1 second',version=version+1 where job_id=$1",[j.job_id]);
  assert.equal((await rpc(db,'read',{project_id:PROJECT,job_id:j.job_id})).reconciliation_due,true);
  const r=await rpc(db,'recover',{project_id:PROJECT,job_id:j.job_id}); assert.equal(r.state,'needs_reconciliation');
  await assert.rejects(rpc(db,'claim',{project_id:PROJECT,job_id:j.job_id,expected_version:r.version}),/APPROVAL_REQUIRED/);
  await assert.rejects(rpc(db,'response',{project_id:PROJECT,job_id:j.job_id,lease_id:c.lease_id,response:{}}),/invalid_state/);
});

test('job queue: the newest request for the same output wins; an older queued one is cancelled, a running one is kept', async t => {
  const db=await fixture(); t.after(()=>db.close());
  const out={output_key:'workspace_trailer:character_julie_cast_turnaround'};
  // An older request already running keeps running.
  let running=await approve(db,await prepared(db,'usurp-run-0001',out));
  running=await rpc(db,'claim',{project_id:PROJECT,job_id:running.job_id,expected_version:running.version});
  const queued=await approve(db,await prepared(db,'usurp-old-0001',out));
  const pending=await prepared(db,'usurp-old-0002',out);
  const newest=await prepared(db,'usurp-new-0001',out);
  const read=id=>rpc(db,'read',{project_id:PROJECT,job_id:id});
  assert.equal((await read(running.job_id)).state,'dispatching');
  // Each newer request replaces the one queued before it.
  for (const [id,by] of [[queued.job_id,pending.job_id],[pending.job_id,newest.job_id]]) {
    const j=await read(id); assert.equal(j.state,'cancelled'); assert.equal(j.error_code,'superseded'); assert.equal(j.superseded_by,by);
  }
  assert.equal((await read(newest.job_id)).state,'prepared');
  // Other outputs and other people are untouched.
  const other=await prepared(db,'usurp-other-001',{output_key:'workspace_trailer:character_evan_cast_turnaround'});
  const theirs=await rpc(db,'prepare',{project_id:PROJECT,idempotency_key:'usurp-them-0001',spec:spec(),...out},users[1]);
  assert.equal((await read(other.job_id)).state,'prepared'); assert.equal((await read(newest.job_id)).state,'prepared'); assert.equal(theirs.state,'prepared');
  // The queue scan sees only approved, unexpired, not yet submitted jobs.
  assert.deepEqual((await db.query('select public.mwcp_queue_scan(10) r')).rows[0].r.queued.map(q=>q.job_id),[]);
  await approve(db,newest);
  assert.deepEqual((await db.query('select public.mwcp_queue_scan(10) r')).rows[0].r.queued.map(q=>q.job_id),[newest.job_id]);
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
const connect = (s, key) => s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)",[JSON.stringify({owner:users[0],provider:'higgsfield',authorization_server:'https://auth.test',client_id:'test',access_enc:sealer(key).seal('provider-test-secret'),scope:'images'})]);

test('MCP routes: prepare on a route, exact manifest approval, one provider call, no model approval bypass', async t=>{
  const remote=await providerServer();t.after(remote.close); const key=randomBytes(32).toString('base64');
  const s=await stack({env:{PROVIDER_TOKEN_KEY:key,PROVIDER_DISPATCH_ENABLED:'true'},discover:async()=>({resource:remote.url})});t.after(s.close);
  await connect(s,key);
  const args={project_id:PROJECT,provider:'higgsfield',route:'person_age',tool:'generate_image',prompt:'A rainy courtyard',prompt_field:'prompt',arguments:{model:'fixture'},idempotency_key:'route-prepare-0001'};
  assert.equal((await s.call('prepare_provider_job',{...args,route:'media_style_sample'})).isError,true);
  const prep=jobFrom(await s.call('prepare_provider_job',args)); assert.equal(prep.state,'prepared');assert.equal(remote.state.calls,0);
  assert.equal(prep.spec.arguments.prompt,'A rainy courtyard'); assert.equal(prep.spec.route,'person_age');
  const unapproved=await s.call('execute_provider_job',{project_id:PROJECT,job_id:prep.job_id,expected_version:prep.version});assert.equal(unapproved.isError,true);assert.equal(remote.state.calls,0);
  const review=await fetch(s.url+'/operations/jobs/'+prep.job_id,{headers:{origin:'https://home.test',authorization:'Bearer session-0'}});
  assert.equal(review.status,200);const reviewed=await review.json();assert.equal(reviewed.spec.arguments.prompt,prep.spec.arguments.prompt);assert.equal(reviewed.lease_id,undefined);
  const url=s.url+'/operations/jobs/'+prep.job_id+'/approve';
  const consent={manifest_hash:prep.manifest_hash,expected_version:prep.version,approved_by_user:true,accept_unquoted_cost:true};
  const post=(auth,origin='https://home.test',body=consent)=>fetch(url,{method:'POST',headers:{origin,authorization:'Bearer '+auth,'content-type':'application/json'},body:JSON.stringify(body)});
  // A browser session cannot approve either: a paid job is approved only by a verified widget press (press contract).
  assert.equal((await post('session-0')).status,404);
  assert.equal((await s.call('approve_provider_job',{...consent,project_id:PROJECT,job_id:prep.job_id})).isError,true);
  assert.equal((await s.repo.execution(users[0],'read',{project_id:PROJECT,job_id:prep.job_id})).state,'prepared');
  const a=await approve(s.db,prep);
  const submitted=jobFrom(await s.call('execute_provider_job',{project_id:PROJECT,job_id:prep.job_id,expected_version:a.version}));
  assert.equal(submitted.state,'response_received');assert.equal(remote.state.calls,1);assert.equal(submitted.lease_id,undefined);
  await s.call('execute_provider_job',{project_id:PROJECT,job_id:prep.job_id,expected_version:a.version}); assert.equal(remote.state.calls,1);
  const listing=await s.rpc('tools/list');assert.ok(listing.body.result.tools.some(t=>t.name==='get_execution_updates'));
  assert.ok(!listing.body.result.tools.some(t=>t.name==='approve_provider_job'));
});

test('provider contract drift prevents submission; a disconnected response becomes unknown and never retries',async t=>{
  const remote=await providerServer();t.after(remote.close);const key=randomBytes(32).toString('base64');
  const s=await stack({env:{PROVIDER_TOKEN_KEY:key,PROVIDER_DISPATCH_ENABLED:'true'},discover:async()=>({resource:remote.url})});t.after(s.close);
  await connect(s,key);
  const j=jobFrom(await s.call('prepare_provider_job',{project_id:PROJECT,provider:'higgsfield',route:'person_age',tool:'generate_image',prompt:'A garden',prompt_field:'prompt',arguments:{model:'fixture'},idempotency_key:'drift-prepare-0001'}));
  const a=await approve(s.db,j);
  remote.state.tools.description='Changed tool meaning';
  const args={project_id:PROJECT,job_id:j.job_id,expected_version:a.version};
  assert.equal((await s.call('execute_provider_job',args)).isError,true);assert.equal(remote.state.calls,0);
  remote.state.tools.description='Fixture image generation';remote.state.drop=true;
  assert.equal(jobFrom(await s.call('execute_provider_job',args)).state,'needs_reconciliation'); assert.equal(remote.state.calls,1);
  await s.call('execute_provider_job',args); assert.equal(remote.state.calls,1);
});
