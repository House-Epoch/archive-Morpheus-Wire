import test from 'node:test';
import assert from 'node:assert/strict';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createUser,createProject} from '../../service/sa/projects.mjs';
import {createWorkspace} from '../../service/sa/workspaces.mjs';
import {morpheusClient} from '../../service/sa/morpheus.mjs';
import {conversationApproval,verifyApprovalConfirmation,PRESENTATION_TTL_MS} from '../../service/sa/approval-confirmation.mjs';

// All person text, waves and HTTP responses below are isolated synthetic fixtures.
// Use the real SA adapter so network/5xx failures cannot masquerade as definitive 4xx.
async function fixture(){
  const store=createMemoryStore(),user=await createUser(store,{name:'Recovery test owner'});
  const project=await createProject(store,{owner_id:user.id,name:'Approval recovery test'});
  const ws=await createWorkspace(store,{project_id:project.id,name:'Reference test',output:'film'});
  const base={project_id:project.id,workspace_id:ws.id,wave_id:'wave_'+'a'.repeat(32)};
  const state={mode:'normal',rejectionStatus:409,forwards:[],verifications:[],reads:0,failReconcile:false,
    wave:{...base,wave:'references',state:'pending_approval',version:1,manifest_hash:'b'.repeat(64),
      estimate_credits:32,items:[{node:'character_test',slot:'cast_turnaround',credits:32}],jobs:[],
      expires_at:new Date(Date.now()+86400000).toISOString()}};
  const morpheus=morpheusClient({url:'https://morpheus.invalid',serviceToken:'synthetic-test-secret',fetchImpl:async(url,request)=>{
    assert.equal(request.headers['x-user-id'],user.id);
    const p=JSON.parse(request.body);
    if(url.endsWith('/review_wave')){
      state.reads++;
      if(state.failReconcile&&state.forwards.length)throw Error('synthetic read outage');
      return Response.json(structuredClone(state.wave));
    }
    assert.ok(url.endsWith('/confirm_wave'));
    state.forwards.push(p);
    if(state.mode==='network')throw Error('synthetic timeout');
    if(state.mode==='reject_before')return Response.json({error:'synthetic_pre_verification_rejection'},{status:state.rejectionStatus});
    await state.beforeVerify?.();
    const grant=await verifyApprovalConfirmation(store,user.id,p);
    state.verifications.push(grant);
    if(!grant.valid)return Response.json({error:'approval_confirmation_required'},{status:403});
    if(state.mode==='reject_after')return Response.json({error:'synthetic_post_verification_rejection'},{status:409});
    state.wave={...state.wave,state:'approved',version:state.wave.version+1,expires_at:new Date(Date.now()+86400000).toISOString()};
    if(state.mode==='lose_after')throw Error('synthetic lost commit response');
    return Response.json(structuredClone(state.wave));
  }});
  const ctx={store,morpheus,scopes:['projects:read','projects:write','media:read','media:write']};
  const call=(action,p,extra={})=>conversationApproval(ctx,user.id,{...base,action,...(p?{presentation_id:p.presentation_id}:{}),...extra});
  const present=()=>call('present');
  const confirm=(p,extra={})=>call('confirm',p,{channel:'chat',person_quote:'Yes, please',in_reply_to_presented_estimate:true,...extra});
  const read=p=>store.get('sa_runs',{id:p.presentation_id.split('.')[0]});
  return {store,user,base,state,ctx,call,present,confirm,read};
}

test('definitive unused-grant rejection exposes explicit recovery without changing the first decision',async()=>{
  const x=await fixture(),p=await x.present();x.state.mode='reject_before';
  const rejected=await x.confirm(p),first=await x.read(p);
  assert.equal(rejected.outcome,'delivery_rejected');assert.equal(rejected.retry_allowed,true);
  assert.match(rejected.instructions,/retry_delivery/);assert.equal(first.jobs,0);
  assert.equal(first.result.decision,'yes');assert.equal(first.result.delivery_rejection.status,409);
  assert.equal((await x.call('status',p)).retry_allowed,true);
  assert.equal((await x.present()).presentation_id,p.presentation_id);
  assert.equal((await x.confirm(p,{person_quote:'No, thanks'})).outcome,'delivery_rejected');
  assert.equal(x.state.forwards.length,1,'reads and repeat confirm never forward');
  assert.equal((await verifyApprovalConfirmation(x.store,x.user.id,x.state.forwards[0])).valid,false,'a rejected attempt cannot consume a grant outside explicit retry');
  x.state.mode='normal';
  const recovered=await x.call('retry_delivery',p),last=await x.read(p);
  assert.equal(recovered.outcome,'approved');assert.equal(recovered.retry_allowed,false);
  assert.equal(x.state.forwards.length,2);assert.equal(last.jobs,1);assert.equal(last.job,first.job+1);
  assert.equal(last.result.presentation_id,first.result.presentation_id);
  assert.deepEqual(last.result.binding,first.result.binding);assert.deepEqual(last.result.evidence,first.result.evidence);
  assert.equal(last.result.decision,'yes');
  assert.equal((await verifyApprovalConfirmation(x.store,x.user.id,x.state.forwards[1])).valid,false,'grant remains single use');
  assert.equal((await x.call('retry_delivery',p)).outcome,'approved');assert.equal(x.state.forwards.length,2);
});

test('two explicit recovery callers reserve only one additional forward',async()=>{
  const x=await fixture(),p=await x.present();x.state.mode='reject_before';await x.confirm(p);
  x.state.mode='normal';
  const results=await Promise.allSettled([x.call('retry_delivery',p),x.call('retry_delivery',p)]);
  assert.equal(x.state.forwards.length,2);assert.equal(x.state.verifications.length,1);
  assert.ok(results.some(r=>r.status==='fulfilled'&&r.value.outcome==='approved'));
  assert.equal((await x.read(p)).jobs,1);
});

test('a saved definitive rejection survives a reconciliation-read outage without authorizing a blind retry',async()=>{
  const x=await fixture(),p=await x.present();x.state.mode='reject_before';x.state.failReconcile=true;
  const unavailable=await x.confirm(p);
  assert.equal(unavailable.outcome,'delivery_unknown');assert.equal(unavailable.retry_allowed,false);
  assert.match(unavailable.instructions,/status/);
  assert.equal((await x.read(p)).result.delivery_rejection.status,409);
  x.state.failReconcile=false;
  assert.equal((await x.call('status',p)).retry_allowed,true);assert.equal(x.state.forwards.length,1);
});

test('network errors and 5xx responses remain ambiguous even when the grant appears unused',async t=>{
  for(const mode of ['network','reject_before'])await t.test(mode,async()=>{
    const x=await fixture(),p=await x.present();x.state.mode=mode;x.state.rejectionStatus=503;
    const out=await x.confirm(p);assert.equal(out.outcome,'delivery_unknown');assert.equal(out.retry_allowed,false);
    assert.equal((await x.read(p)).jobs,0);
    await assert.rejects(x.call('retry_delivery',p),/APPROVAL_DELIVERY_NOT_RETRYABLE/);
    await x.confirm(p);assert.equal(x.state.forwards.length,1);
  });
});

test('MORPHEUS_REJECTED must carry a real 4xx status before recovery can be offered',async t=>{
  for(const status of [undefined,200,408,499,503,'409'])await t.test(String(status),async()=>{
    const x=await fixture(),p=await x.present();
    x.ctx.morpheus.confirmWave=async()=>{throw Object.assign(Error('MORPHEUS_REJECTED'),{status});};
    const out=await x.confirm(p);assert.equal(out.outcome,'delivery_unknown');assert.equal(out.retry_allowed,false);
    await assert.rejects(x.call('retry_delivery',p),/APPROVAL_DELIVERY_NOT_RETRYABLE/);
  });
});

test('a 4xx after grant consumption never resets or replays that grant',async()=>{
  const x=await fixture(),p=await x.present();x.state.mode='reject_after';
  const out=await x.confirm(p);assert.equal(out.outcome,'delivery_unknown');assert.equal(out.retry_allowed,false);
  const row=await x.read(p);assert.equal(row.jobs,1);assert.equal(row.result.delivery_rejection,undefined);
  await assert.rejects(x.call('retry_delivery',p),/APPROVAL_DELIVERY_NOT_RETRYABLE/);
  await x.confirm(p);assert.equal(x.state.forwards.length,1);assert.equal((await x.read(p)).jobs,1);
});

test('grant consumption racing rejection persistence defeats the unused-grant CAS',async()=>{
  const x=await fixture(),p=await x.present();x.state.mode='reject_before';
  const update=x.store.update.bind(x.store);let raced=false;
  x.store.update=async(table,key,patch,match)=>{
    if(!raced&&table==='sa_runs'&&patch.result?.outcome==='delivery_rejected'){
      raced=true;
      assert.equal((await verifyApprovalConfirmation(x.store,x.user.id,x.state.forwards[0])).valid,true);
    }
    return update(table,key,patch,match);
  };
  const out=await x.confirm(p);assert.equal(raced,true);assert.equal(out.retry_allowed,false);
  assert.equal((await x.read(p)).jobs,1);
  await assert.rejects(x.call('retry_delivery',p),/APPROVAL_DELIVERY_NOT_RETRYABLE/);
  assert.equal(x.state.forwards.length,1);
});

test('closing a rejected attempt invalidates a verification that read its earlier revision',async()=>{
  const x=await fixture(),p=await x.present(),update=x.store.update.bind(x.store);
  let release,started,verification;
  const paused=new Promise(r=>{release=r;}),ready=new Promise(r=>{started=r;});
  x.store.update=async(table,key,patch,match)=>{
    if(table==='sa_runs'&&patch.jobs===1){started();await paused;}
    return update(table,key,patch,match);
  };
  x.ctx.morpheus.confirmWave=async(_owner,forward)=>{
    x.state.forwards.push(forward);
    verification=verifyApprovalConfirmation(x.store,x.user.id,forward);
    await ready;
    throw Object.assign(Error('MORPHEUS_REJECTED'),{status:409});
  };
  const out=await x.confirm(p);assert.equal(out.retry_allowed,true);
  release();assert.equal((await verification).valid,false,'closed attempt cannot spend the still-unused grant');
  assert.equal((await x.read(p)).jobs,0);
});

test('changed, expired or non-pending canonical waves cannot reuse a rejected delivery',async t=>{
  const edits={
    manifest:w=>w.manifest_hash='c'.repeat(64),cost:w=>w.estimate_credits=33,
    items:w=>w.items[0].node='character_other',version:w=>w.version++,
    cancelled:w=>w.state='cancelled',expiry:w=>w.expires_at=new Date(Date.now()-1).toISOString(),
  };
  for(const [name,edit] of Object.entries(edits))await t.test(name,async()=>{
    const x=await fixture(),p=await x.present();x.state.mode='reject_before';await x.confirm(p);
    edit(x.state.wave);const out=await x.call('status',p);assert.equal(out.retry_allowed,false);
    assert.match(out.instructions,/fresh.*wave|fresh.*presentation/i);
    await assert.rejects(x.call('retry_delivery',p),/APPROVAL_PRESENTATION_STALE/);
    assert.equal(x.state.forwards.length,1);assert.equal((await x.read(p)).jobs,0);
  });
});

test('a new retry that loses its response becomes ambiguous and cannot be retried again',async()=>{
  const x=await fixture(),p=await x.present();x.state.mode='reject_before';await x.confirm(p);
  x.state.mode='network';const out=await x.call('retry_delivery',p);
  assert.equal(out.outcome,'delivery_unknown');assert.equal(out.retry_allowed,false);
  await assert.rejects(x.call('retry_delivery',p),/APPROVAL_DELIVERY_NOT_RETRYABLE/);
  assert.equal(x.state.forwards.length,2);assert.equal((await x.read(p)).jobs,0);
});

test('declined or unanswered presentations cannot enter delivery recovery',async t=>{
  for(const decision of ['unanswered','no'])await t.test(decision,async()=>{
    const x=await fixture(),p=await x.present();if(decision==='no')await x.confirm(p,{person_quote:'No'});
    await assert.rejects(x.call('retry_delivery',p),/APPROVAL_DELIVERY_NOT_RETRYABLE/);
    assert.equal(x.state.forwards.length,0);assert.equal((await x.read(p)).jobs,0);
  });
});

test('a timely recorded yes remains verifiable after presentation expiry, once only',async t=>{
  let now=Date.parse('2026-10-20T00:00:00.000Z');t.mock.method(Date,'now',()=>now);
  const x=await fixture(),p=await x.present();now+=PRESENTATION_TTL_MS-1;
  x.state.beforeVerify=()=>{now+=2;};
  const out=await x.confirm(p);
  assert.equal(out.outcome,'approved');assert.equal(x.state.verifications[0].valid,true);
  const row=await x.read(p);assert.equal(row.jobs,1);
  assert.equal(Date.parse(row.result.evidence.recorded_at),Date.parse(p.expires_at)-1);
  assert.equal((await verifyApprovalConfirmation(x.store,x.user.id,x.state.forwards[0])).valid,false);
});

test('explicit recovery preserves timely consent even after the presentation answer window closes',async t=>{
  let now=Date.parse('2026-10-20T00:00:00.000Z');t.mock.method(Date,'now',()=>now);
  const x=await fixture(),p=await x.present();now+=PRESENTATION_TTL_MS-1;x.state.mode='reject_before';
  await x.confirm(p);const first=await x.read(p);now+=2;
  assert.equal((await x.call('status',p)).retry_allowed,true);
  x.state.mode='normal';const out=await x.call('retry_delivery',p);
  assert.equal(out.outcome,'approved');assert.deepEqual((await x.read(p)).result.evidence,first.result.evidence);
});

test('an answer at or after expiry is never recorded or forwarded',async t=>{
  for(const delta of [0,1])await t.test(String(delta),async t=>{
    let now=Date.parse('2026-10-20T00:00:00.000Z');t.mock.method(Date,'now',()=>now);
    const x=await fixture(),p=await x.present();now=Date.parse(p.expires_at)+delta;
    await assert.rejects(x.confirm(p),/APPROVAL_PRESENTATION_EXPIRED/);
    assert.equal((await x.read(p)).result.decision,null);assert.equal(x.state.forwards.length,0);
  });
});

test('verification rejects invalid decision timestamps and preserves the unused grant',async t=>{
  for(const which of ['missing','invalid','before_presentation','at_expiry','after_expiry'])await t.test(which,async()=>{
    const x=await fixture(),p=await x.present();x.state.mode='network';await x.confirm(p);
    const row=await x.read(p),r=row.result;
    r.evidence.recorded_at=({missing:undefined,invalid:'not-a-date',before_presentation:new Date(Date.parse(r.presented_at)-1).toISOString(),
      at_expiry:r.expires_at,after_expiry:new Date(Date.parse(r.expires_at)+1).toISOString()})[which];
    await x.store.update('sa_runs',{id:row.id},{result:r});
    const result=await verifyApprovalConfirmation(x.store,x.user.id,x.state.forwards[0]);
    assert.equal(result.valid,false);assert.equal((await x.read(p)).jobs,0);
  });
});

test('decision acceptance and recorded evidence use one captured timestamp at the expiry boundary',async t=>{
  let now=Date.parse('2026-10-20T00:00:00.000Z');t.mock.method(Date,'now',()=>now);
  const x=await fixture(),p=await x.present();let calls=0;
  t.mock.method(Date,'now',()=>Date.parse(p.expires_at)-1+calls++);
  const out=await x.confirm(p);
  assert.equal(out.outcome,'approved');assert.equal(Date.parse(out.confirmation.recorded_at),Date.parse(p.expires_at)-1);
});

test('recovery still checks ownership, the exact nonce and all required scopes before forwarding',async()=>{
  const x=await fixture(),p=await x.present();x.state.mode='reject_before';await x.confirm(p);
  const other=await createUser(x.store,{name:'Other recovery test owner'});
  await assert.rejects(conversationApproval(x.ctx,other.id,{...x.base,action:'retry_delivery',presentation_id:p.presentation_id}),/NO_SUCH_PROJECT/);
  await assert.rejects(x.call('retry_delivery',{presentation_id:p.presentation_id.slice(0,-1)+(p.presentation_id.endsWith('a')?'b':'a')}),/NO_SUCH_APPROVAL_PRESENTATION/);
  for(const missing of x.ctx.scopes)await assert.rejects(conversationApproval({...x.ctx,scopes:x.ctx.scopes.filter(s=>s!==missing)},x.user.id,{...x.base,action:'retry_delivery',presentation_id:p.presentation_id}),/FORBIDDEN_SCOPE/);
  assert.equal(x.state.forwards.length,1);assert.equal((await x.read(p)).jobs,0);
});
