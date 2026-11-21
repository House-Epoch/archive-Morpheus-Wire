import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import {createHash} from 'node:crypto';
import {mcpService,stack} from './stack.js';
import {users,PROJECT} from './helpers.js';
import {canonicalJson} from '../src/core/press.js';
import {confirmConversationWave} from '../src/core/execution/conversation-approval.js';

const WS='workspace_trailer',TOKEN='test-conversation-service-0123456789abcdef0123456789';
const PROVENANCE='agent_attested_person_response';
const digest=items=>createHash('sha256').update(canonicalJson(items)).digest('hex');
const payload=r=>{assert.equal(r.isError,undefined,r.content?.[0]?.text);return r._meta['mw/payload'];};
async function wired(t){
  const state={tokens:new Map(),calls:[],grants:new Map(),mode:'normal'};
  const app=express();app.use(express.json());
  app.use((req,res,next)=>{
    if(req.get('authorization')!=='Bearer '+TOKEN)return res.status(401).json({error:'unauthorized'});
    state.calls.push({path:req.path,user:req.get('x-user-id'),body:req.body});next();
  });
  app.get('/internal/health',(_q,res)=>res.json({status:'ok'}));
  app.post('/internal/verify_token',(req,res)=>{
    const user=state.tokens.get(req.body.token);res.json(user?{active:true,user_id:user}:{active:false});
  });
  app.post('/internal/required_media',(_q,res)=>res.json({items:[{node:'character_julie',slot:'cast_turnaround',kind:'cast'}]}));
  app.post('/internal/workspace_nodes',(_q,res)=>res.json({nodes:[],time_points:[]}));
  app.post('/internal/stale_set',(_q,res)=>res.json({items:[]}));
  // A references wave needs a confirmed style reference (MEDIA_LOCKED §2, row 2.0).
  app.post('/internal/graph_fields',(_q,res)=>res.json({style_ref:'media_style_0001',story_confirmed:true}));
  app.post('/internal/raise_flag',(_q,res)=>res.json({ok:true}));
  app.post('/internal/verify_approval_confirmation',(req,res)=>{
    if(state.mode==='unavailable')return res.status(503).json({error:'unavailable'});
    if(state.mode==='denied'||state.mode==='used')return res.json({valid:false,reason:state.mode});
    const grant=state.grants.get(req.body.presentation_id);
    if(!grant||grant.user!==req.get('x-user-id')||canonicalJson(grant.body)!==canonicalJson(req.body))return res.json({valid:false,reason:'mismatch'});
    if(grant.used)return res.json({valid:false,reason:'used'});
    grant.used=true;
    res.json({valid:true,provenance:state.mode==='widget'?'widget_press':PROVENANCE,
      channel:state.mode==='bad_channel'?'unknown':'voice',
      presentation_id:state.mode==='wrong_presentation'?'approval_'+'f'.repeat(64)+'.'+'f'.repeat(24):req.body.presentation_id});
  });
  const server=app.listen(0,'127.0.0.1');await new Promise(r=>server.on('listening',r));
  const saUrl='http://127.0.0.1:'+server.address().port;t.after(()=>new Promise(r=>server.close(r)));
  const s=await stack({service:{...mcpService,ui:'<!doctype html><title>media</title>'},env:{SA_INTERNAL_URL:saUrl,SERVICE_TOKEN:TOKEN}});
  t.after(s.close);state.tokens.set(s.token,users[0]);
  let sequence=0;
  const call=(name,args)=>s.call(name,args,{client:'chatgpt'});
  const pending=async()=>payload(await call('request_wave_approval',{project_id:PROJECT,workspace_id:WS,wave:'references',idempotency_key:'conversation-wave-'+String(++sequence).padStart(4,'0')}));
  const binding=w=>({project_id:PROJECT,workspace_id:WS,wave_id:w.wave_id,manifest_hash:w.manifest_hash,expected_version:w.version,
    estimate_credits:Number(w.estimate_credits),items_hash:digest(w.items),
    presentation_id:'approval_'+createHash('sha256').update(w.wave_id).digest('hex')+'.'+'a'.repeat(24)});
  const grant=(body,user=users[0])=>state.grants.set(body.presentation_id,{body:structuredClone(body),user,used:false});
  const post=(path,body,{user=users[0],auth=TOKEN}={})=>fetch(s.url+path,{method:'POST',
    headers:{'content-type':'application/json',...(auth?{authorization:'Bearer '+auth}:{}),...(user?{'x-user-id':user}:{})},body:JSON.stringify(body)});
  const verifies=()=>state.calls.filter(c=>c.path==='/internal/verify_approval_confirmation');
  const read=wave_id=>s.repo.wave(users[0],'read',{project_id:PROJECT,wave_id});
  const emptyEffects=async()=>{
    assert.equal((await s.db.query('select count(*)::int n from public.mwcp_execution_jobs')).rows[0].n,0,'confirmation never creates provider jobs');
    assert.equal((await s.db.query('select count(*)::int n from public.mwcp_presses')).rows[0].n,0,'conversation never fabricates widget presses');
    assert.equal(state.calls.filter(c=>c.path==='/internal/verify_press').length,0);
  };
  return {s,state,pending,binding,grant,post,verifies,read,emptyEffects};
}

test('conversation handoff uses real owned wave, canonical cost and separate one-use verification without jobs or widget presses',async t=>{
  const w=await wired(t),wave=await w.pending(),body=w.binding(wave);
  const review={project_id:PROJECT,workspace_id:WS,wave_id:wave.wave_id};
  const shown=await w.post('/internal/review_wave',review);assert.equal(shown.status,200);
  const saved=await shown.json();assert.equal(saved.state,'pending_approval');
  assert.equal(Number(saved.estimate_credits),body.estimate_credits);assert.equal(digest(saved.items),body.items_hash);
  assert.equal(w.verifies().length,0);await w.emptyEffects();
  w.grant(body);
  const result=await w.post('/internal/confirm_wave',body);assert.equal(result.status,200);
  const approved=await result.json();assert.equal(approved.state,'approved');assert.equal(approved.version,body.expected_version+1);
  assert.deepEqual(approved.approval_provenance,{kind:PROVENANCE,channel:'voice',presentation_id:body.presentation_id});
  assert.equal(w.verifies().length,1);assert.deepEqual(w.verifies()[0].body,body);assert.equal(w.verifies()[0].user,users[0]);
  assert.equal(w.state.grants.get(body.presentation_id).used,true);
  assert.equal((await w.post('/internal/confirm_wave',body)).status,409,'already approved waves do not consume another grant');
  assert.equal(w.verifies().length,1);await w.emptyEffects();
  const reread=await w.post('/internal/review_wave',review);assert.equal(reread.status,200);assert.equal((await reread.json()).state,'approved');
  assert.equal(w.verifies().length,1,'review is always read-only');
  assert.equal((await w.post('/internal/approve',wave.approve)).status,403,'existing widget path still requires its actual press');
});

test('both new internal routes require service authentication and the owned project/workspace/wave before verification',async t=>{
  const w=await wired(t),wave=await w.pending(),body=w.binding(wave);w.grant(body);
  for(const path of ['/internal/review_wave','/internal/confirm_wave']){
    const args=path.endsWith('review_wave')?{project_id:PROJECT,workspace_id:WS,wave_id:wave.wave_id}:body;
    for(const auth of [null,'wrong-token-012345678901234567890123456789',w.s.token])assert.equal((await w.post(path,args,{auth})).status,401);
    assert.equal((await w.post(path,args,{user:null})).status,400);
    assert.equal((await w.post(path,args,{user:'not-a-user'})).status,400);
    assert.equal((await w.post(path,args,{user:users[1]})).status,404);
    assert.equal((await w.post(path,{...args,workspace_id:'workspace_other'})).status,403);
    assert.equal((await w.post(path,{...args,project_id:'project_other'})).status,404);
  }
  assert.equal(w.verifies().length,0);assert.equal((await w.read(wave.wave_id)).state,'pending_approval');await w.emptyEffects();
});

test('changed manifest, item list, version and superseded waves are rejected before SA verification; the estimate is never a condition',async t=>{
  const w=await wired(t),wave=await w.pending(),body=w.binding(wave);w.grant(body);
  for(const mutation of [{manifest_hash:'0'.repeat(64)},{items_hash:'0'.repeat(64)},{expected_version:body.expected_version+1}]){
    assert.equal((await w.post('/internal/confirm_wave',{...body,...mutation})).status,409);
  }
  assert.equal((await w.post('/internal/confirm_wave',{...body,press_id:'press_'+'a'.repeat(32)})).status,400,'no widget proof is accepted here');
  assert.equal((await w.post('/internal/confirm_wave',{...body,estimate_credits:null})).status,400);
  assert.equal((await w.post('/internal/confirm_wave',{...body,presentation_id:'invented'})).status,400);
  assert.equal(w.verifies().length,0);assert.equal((await w.read(wave.wave_id)).state,'pending_approval');
  await w.pending();assert.equal((await w.read(wave.wave_id)).state,'cancelled','real newer frozen wave supersedes the old one');
  assert.equal((await w.post('/internal/confirm_wave',body)).status,409);assert.equal(w.verifies().length,0);await w.emptyEffects();
});

test('expired pending canonical wave cannot consume a conversation grant',async t=>{
  const w=await wired(t),wave=await w.pending(),body=w.binding(wave);w.grant(body);
  await w.s.db.query("update public.mwcp_waves set expires_at=now()-interval '1 second' where wave_id=$1",[wave.wave_id]);
  assert.equal((await w.post('/internal/confirm_wave',body)).status,409);
  assert.equal(w.verifies().length,0);assert.equal(w.state.grants.get(body.presentation_id).used,false);await w.emptyEffects();
});

test('failed, used, unavailable or mismatched conversation verification never approves a wave',async t=>{
  const w=await wired(t),wave=await w.pending(),body=w.binding(wave);
  for(const mode of ['denied','used','unavailable','widget','bad_channel','wrong_presentation']){
    w.state.mode=mode;w.grant(body);
    assert.equal((await w.post('/internal/confirm_wave',body)).status,mode==='unavailable'?503:403,mode);
    assert.equal((await w.read(wave.wave_id)).state,'pending_approval',mode+' grants no approval');
  }
  w.state.mode='normal';w.grant(body,users[1]);
  assert.equal((await w.post('/internal/confirm_wave',body)).status,403,'a different owner cannot supply the grant');
  await w.emptyEffects();
});

test('lost approval response after the atomic commit is recovered only by read and never repeated as another approval',async t=>{
  const w=await wired(t),wave=await w.pending(),body=w.binding(wave);w.grant(body);
  let approvals=0;
  const ctx={owner:users[0],storyAtom:w.s.app.locals.storyAtom,repo:{...w.s.repo,
    approveWave:async(...args)=>{approvals++;await w.s.repo.approveWave(...args);throw Error('response_lost_after_commit');}}};
  await assert.rejects(confirmConversationWave(ctx,body),/response_lost_after_commit/);
  assert.equal(approvals,1);assert.equal(w.verifies().length,1);
  const read=await w.post('/internal/review_wave',{project_id:PROJECT,workspace_id:WS,wave_id:wave.wave_id});
  assert.equal(read.status,200);assert.equal((await read.json()).state,'approved');
  assert.equal(w.verifies().length,1);assert.equal(approvals,1,'read reconciliation never approves');
  await assert.rejects(confirmConversationWave(ctx,body),/approval_presentation_stale/);
  assert.equal(approvals,1);assert.equal(w.verifies().length,1);await w.emptyEffects();
});

test('no price blocking: a confirmation without an estimate, or with a different one, approves the frozen wave the person confirmed',async t=>{
  const w=await wired(t),wave=await w.pending(),body=w.binding(wave);
  const {estimate_credits:_estimate,...noEstimate}=body;w.grant(noEstimate);
  const r=await w.post('/internal/confirm_wave',noEstimate);
  assert.equal(r.status,200,JSON.stringify(r.body??null));
  assert.equal((await w.read(wave.wave_id)).state,'approved');
});
