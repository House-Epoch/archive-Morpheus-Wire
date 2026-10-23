import test from 'node:test';
import assert from 'node:assert/strict';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createUser,createProject} from '../../service/sa/projects.mjs';
import {createWorkspace} from '../../service/sa/workspaces.mjs';
import {issueToken} from '../../service/sa/auth.mjs';
import {createSdkBridge} from '../../service/sdk/bridge.mjs';
import {createApp} from '../../service/app.mjs';
import {listen} from '../helpers/sa_server.mjs';
import {handleInternal} from '../../service/sa/internal.mjs';
import {personAnswer,approvalItemsHash,conversationApproval,PRESENTATION_TTL_MS} from '../../service/sa/approval-confirmation.mjs';
import {sweepInterruptedRuns} from '../../service/sa/runs.mjs';

async function fixture(){
 const store=createMemoryStore(),user=await createUser(store,{name:'Consent owner'}),other=await createUser(store,{name:'Other owner'});
 const project=await createProject(store,{owner_id:user.id,name:'Harbour Lantern'});
 const workspace=await createWorkspace(store,{project_id:project.id,name:'References',output:'film'});
 const token=(await issueToken(store,{user_id:user.id})).access_token;
 const env={SERVICE_TOKEN:'conversation_test_service_secret',MW_INTERNAL_URL:'http://media.internal'};
 const state={mode:'normal',forwards:[],reads:0,wave:{project_id:project.id,workspace_id:workspace.id,wave_id:'wave_'+'a'.repeat(32),wave:'references',version:1,manifest_hash:'b'.repeat(64),state:'pending_approval',estimate_credits:'32.00',items:[{node:'character_ren',slot:'cast_turnaround',credits:32}],jobs:[]}};
 await store.insert('sa_nodes',{project_id:project.id,id:'character_ren',kind:'characters',name:'Ren',level:4,version:1,fields:{},time_points:[]});
 const morpheus={
  reviewWave:async(owner,p)=>{assert.equal(owner,user.id);assert.equal(p.project_id,project.id);state.reads++;return structuredClone(state.wave);},
  confirmWave:async(owner,p)=>{
   state.forwards.push(structuredClone(p));
   if(state.mode==='lose_before')throw Error('MORPHEUS_UNAVAILABLE');
   if(state.mode==='reject_before')throw Object.assign(Error('MORPHEUS_REJECTED'),{status:409});
   const result=await handleInternal({store,serviceToken:env.SERVICE_TOKEN},{method:'POST',path:'/internal/verify_approval_confirmation',headers:{authorization:'Bearer '+env.SERVICE_TOKEN,'x-user-id':owner},body:p});
   assert.equal(result.body.valid,true);
   assert.equal(result.body.provenance,'agent_attested_person_response');assert.equal(result.body.channel,'voice');
   assert.equal(p.estimate_credits,32);assert.equal(p.items_hash,approvalItemsHash(state.wave.items));assert.ok(!('press_id' in p));
   state.wave={...state.wave,state:'approved',version:state.wave.version+1,expires_at:new Date(Date.now()+86400000).toISOString()};
   if(state.mode==='lose_after')throw Error('MORPHEUS_UNAVAILABLE');
   return structuredClone(state.wave);
  },
  approve:()=>assert.fail('conversation approval must not invent a widget press'),
 };
 const deps={widgetHtml:'<html>widget</html>',fetchImpl:async()=>Response.json({contract:'morpheus.native-media/v1',tools:[]})};
 const bridge=createSdkBridge({store,env,morpheus,deps});
 const headers={authorization:'Bearer '+env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token};
 const call=async(name,args,h=headers)=>(await bridge(h,{id:1,method:'tools/call',params:{name,arguments:args}})).body.result;
 const base={project_id:project.id,workspace_id:workspace.id,wave_id:state.wave.wave_id};
 const present=async()=>(await call('story_atom_approval',{...base,action:'present'})).structuredContent;
 const confirm=(presentation,quote='Yes, please!',extra={})=>call('story_atom_approval',{...base,action:'confirm',presentation_id:presentation.presentation_id,channel:'voice',person_quote:quote,in_reply_to_presented_estimate:true,...extra});
 const status=p=>call('story_atom_approval',{...base,action:'status',presentation_id:p.presentation_id});
 return {store,user,other,project,workspace,token,env,state,morpheus,deps,bridge,headers,call,base,present,confirm,status};
}
const code=r=>r.structuredContent?.code;
test('clear current yes/no supports chat/voice phrasing while unrelated, conditional and empty responses require clarification',()=>{
 for(const q of ['yes','YES!','Yes, please','Yeah','Yep.','yup','Yes, do it','Yes, please go ahead','Sure, go ahead','okay','go ahead','Approve for references','Approve for the references only','I approve reference batch'])assert.equal(personAnswer(q),'yes',q);
 for(const q of ['no','NO!','No, thanks','No, please don’t','Not now','cancel that'])assert.equal(personAnswer(q),'no',q);
 for(const q of ['',null,'yes if it is free','yes but no','yes to the character name','maybe','do whatever','I said yes yesterday','no worries','Approve for references and video','Approve for references if it is free','Approve for storyboards too'])assert.equal(personAnswer(q),null,String(q));
});
test('reference-only wording approves only the exact presented references wave and retains real evidence',async()=>{
 const x=await fixture(),p=await x.present(),quote='Approve for references';
 const result=(await x.confirm(p,quote)).structuredContent;
 assert.equal(result.outcome,'approved');
 assert.equal(result.confirmation.quote,quote);
 assert.equal(result.estimate_credits,32);
 assert.equal(x.state.forwards.length,1);
 assert.equal((await x.store.list('sa_presses')).length,0);
});
test('actual SDK tool presents canonical estimate with stable identity, human names and no widget/approval requirement',async()=>{
 const x=await fixture();
 const catalog=(await x.bridge(x.headers,{id:1,method:'tools/list'})).body.result.tools;
 const t=catalog.find(t=>t.name==='story_atom_approval');assert.ok(t);assert.equal(t._meta?.ui?.visibility,undefined);
 assert.deepEqual(t.inputSchema.properties.action.enum,['present','confirm','status','retry_delivery']);
 const p=await x.present(),again=await x.present();
 assert.equal(p.presentation_id,again.presentation_id);assert.equal(p.estimate_credits,32);assert.match(p.question,/References.*Harbour Lantern.*32 Higgsfield credits/);
 assert.equal(p.items[0].label,'Ren · cast turnaround');assert.equal(p.outcome,'awaiting_person');assert.equal(p.confirmation,null);
 assert.equal(x.state.forwards.length,0);assert.equal((await x.store.list('sa_presses')).length,0);
 const rows=await x.store.list('sa_runs');assert.equal(rows.length,1);assert.equal(rows[0].status,'done');
 assert.deepEqual(await sweepInterruptedRuns(x.store),[],'confirmation contexts never enter the background ingest sweep');
});
test('clear confirmation persists exact private agent-attested evidence, authenticates its one grant and does not use a press',async()=>{
 const x=await fixture(),p=await x.present(),quote='Yeah, please go ahead!';
 const out=await x.confirm(p,quote,{person_message_id:'actual-person-turn-19'}),body=out.structuredContent;
 assert.equal(body.outcome,'approved');assert.equal(body.wave_state,'approved');assert.equal(body.confirmation.quote,quote);
 assert.equal(body.confirmation.provenance,'agent_attested_person_response');assert.equal(body.confirmation.channel,'voice');
 assert.equal(x.state.forwards.length,1);assert.equal((await x.store.list('sa_presses')).length,0);
 const row=(await x.store.list('sa_runs'))[0];assert.equal(row.jobs,1);assert.equal(row.result.evidence.person_message_id,'actual-person-turn-19');
 const verify=await handleInternal({store:x.store,serviceToken:x.env.SERVICE_TOKEN},{method:'POST',path:'/internal/verify_approval_confirmation',headers:{authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-user-id':x.user.id},body:x.state.forwards[0]});
 assert.equal(verify.body.valid,false,'the separate authorization grant is single-use');
 const repeated=await x.confirm(p,'Yes, do it');assert.equal(repeated.structuredContent.outcome,'approved');assert.equal(x.state.forwards.length,1);
});
test('ambiguous or unbound response never reserves and no permanently declines only that presentation',async()=>{
 const x=await fixture(),p=await x.present();
 for(const [quote,extra] of [['yes if cheap',{}],['',{}],['yes',{in_reply_to_presented_estimate:false}],['yes',{channel:'other'}]]){
  const out=await x.confirm(p,quote,extra);assert.equal(code(out),'APPROVAL_CLARIFICATION_REQUIRED');
 }
 assert.equal((await x.store.list('sa_runs'))[0].result.decision,null);
 const declined=await x.confirm(p,'No, thanks');assert.equal(declined.structuredContent.outcome,'declined');assert.equal(declined.structuredContent.wave_state,'pending_approval');
 assert.equal(x.state.forwards.length,0);
 assert.equal((await x.confirm(p,'yes')).structuredContent.outcome,'declined');assert.equal(x.state.forwards.length,0);
 x.state.wave={...x.state.wave,wave_id:'wave_'+'c'.repeat(32),manifest_hash:'d'.repeat(64)};
 const fresh=(await x.call('story_atom_approval',{...x.base,wave_id:x.state.wave.wave_id,action:'present'})).structuredContent;
 assert.notEqual(fresh.presentation_id,p.presentation_id,'explicit reconsideration can present a fresh frozen wave without a button');
});
test('the advertised SDK recovery action forwards only the saved recoverable decision',async()=>{
 const x=await fixture(),p=await x.present();x.state.mode='reject_before';
 const failed=(await x.confirm(p)).structuredContent;assert.equal(failed.outcome,'delivery_rejected');assert.equal(failed.retry_allowed,true);
 const evidence=failed.confirmation;x.state.mode='normal';
 const recovered=await x.call('story_atom_approval',{...x.base,action:'retry_delivery',presentation_id:p.presentation_id});
 assert.equal(recovered.structuredContent.outcome,'approved');assert.equal(recovered.structuredContent.retry_allowed,false);
 assert.deepEqual(recovered.structuredContent.confirmation,evidence);assert.equal(x.state.forwards.length,2);
 assert.equal((await x.store.list('sa_presses')).length,0);
});
test('first simultaneous yes/no wins independent of exact quote and no losing call forwards',async()=>{
 const x=await fixture(),p=await x.present();
 await Promise.all([x.confirm(p,'no'),x.confirm(p,'yes')]);
 const row=(await x.store.list('sa_runs'))[0],winner=row.result.decision;
 assert.ok(['yes','no'].includes(winner));assert.equal(x.state.forwards.length,winner==='yes'?1:0);
 await x.confirm(p,winner==='yes'?'no':'Yes, please');assert.equal((await x.store.get('sa_runs',{id:row.id})).result.decision,winner);
});
test('expired, superseded, wrong-price/items/version and stale pending waves cannot reserve a yes',async()=>{
 for(const kind of ['expiry','superseded','cost','items','version','hash','canonical_expiry']){
  const x=await fixture(),p=await x.present(),row=(await x.store.list('sa_runs'))[0];
  if(kind==='expiry')await x.store.update('sa_runs',{id:row.id},{result:{...row.result,expires_at:new Date(0).toISOString()}});
  if(kind==='superseded')x.state.wave.state='cancelled';
  if(kind==='cost')x.state.wave.estimate_credits=33;
  if(kind==='items')x.state.wave.items[0].credits=33;
  if(kind==='version')x.state.wave.version=2;
  if(kind==='hash')x.state.wave.manifest_hash='c'.repeat(64);
  if(kind==='canonical_expiry')x.state.wave.expires_at=new Date(0).toISOString();
  const out=await x.confirm(p,'yes');assert.equal(code(out),kind==='expiry'?'APPROVAL_PRESENTATION_EXPIRED':'APPROVAL_PRESENTATION_STALE',kind);
  assert.equal(x.state.forwards.length,0);assert.equal((await x.store.get('sa_runs',{id:row.id})).result.decision,null);
 }
 const x=await fixture(),p=await x.present(),row=(await x.store.list('sa_runs'))[0];
 await x.store.update('sa_runs',{id:row.id},{result:{...row.result,expires_at:new Date(Date.now()-PRESENTATION_TTL_MS).toISOString()}});
 const renewed=await x.present();assert.notEqual(renewed.presentation_id,p.presentation_id);
 assert.equal(code(await x.confirm(p,'yes')),'NO_SUCH_APPROVAL_PRESENTATION');
});
test('lost response uses status and matching canonical approval; paraphrased yes never repeats the forward',async()=>{
 for(const mode of ['lose_before','lose_after']){
  const x=await fixture(),p=await x.present();x.state.mode=mode;
  const out=await x.confirm(p,'yes');assert.equal(out.structuredContent.outcome,mode==='lose_after'?'approved':'delivery_unknown');
  assert.equal((await x.confirm(p,'Yes, please go ahead')).structuredContent.outcome,out.structuredContent.outcome);
  assert.equal((await x.status(p)).structuredContent.outcome,out.structuredContent.outcome);
  assert.equal(x.state.forwards.length,1);
  if(mode==='lose_before')assert.equal((await x.present()).presentation_id,p.presentation_id,'unknown outcome cannot mint another presentation');
 }
});
test('owned project/workspace, exact presentation identity and all media scopes are required before confirmation',async()=>{
 const x=await fixture(),p=await x.present();
 const otherToken=(await issueToken(x.store,{user_id:x.other.id})).access_token;
 const other=await x.call('story_atom_approval',{...x.base,action:'status',presentation_id:p.presentation_id},{...x.headers,'x-storyatom-authorization':'Bearer '+otherToken});
 assert.equal(code(other),'NO_SUCH_PROJECT');
 for(const scopes of [['projects:read'],['projects:read','projects:write','media:read']]){
  const token=(await issueToken(x.store,{user_id:x.user.id,scopes})).access_token;
  const r=await x.call('story_atom_approval',{...x.base,action:'confirm',presentation_id:p.presentation_id,person_quote:'yes',channel:'voice',in_reply_to_presented_estimate:true},{...x.headers,'x-storyatom-authorization':'Bearer '+token});
  assert.equal(code(r),'FORBIDDEN_SCOPE');
 }
 assert.equal(code(await x.confirm({...p,presentation_id:p.presentation_id+'x'},'yes')),'NO_SUCH_APPROVAL_PRESENTATION');
 assert.equal(x.state.forwards.length,0);
});
test('native authenticated MCP exposes and operates the same model-visible tool without any widget interaction or transcript logging',async t=>{
 const x=await fixture(),logs=[];
 const srv=await listen(createApp({store:x.store,env:x.env,morpheus:x.morpheus,deps:x.deps,log:r=>logs.push(r)}));t.after(srv.close);
 const rpc=async(method,params={})=>(await (await fetch(srv.url+'/mcp',{method:'POST',headers:{authorization:'Bearer '+x.token,'content-type':'application/json'},body:JSON.stringify({id:1,method,params})})).json()).result;
 assert.ok((await rpc('tools/list')).tools.some(t=>t.name==='story_atom_approval'));
 const p=(await rpc('tools/call',{name:'story_atom_approval',arguments:{...x.base,action:'present'}})).structuredContent;
 assert.equal(x.state.forwards.length,0);
 const confirmed=await rpc('tools/call',{name:'story_atom_approval',arguments:{...x.base,action:'confirm',presentation_id:p.presentation_id,person_quote:'Yep!',channel:'voice',in_reply_to_presented_estimate:true}});
 assert.equal(confirmed.structuredContent.outcome,'approved');
 assert.equal(x.state.forwards.length,1);
 assert.ok(!JSON.stringify(logs).includes('Yep!'));assert.ok(!JSON.stringify(await x.store.list('sh_observations')).includes('Yep!'));
});
test('local mode: chat/voice confirm and retry_delivery are refused, only the widget press can approve; present/status still work',async()=>{
 const x=await fixture();
 const local=createSdkBridge({store:x.store,env:{...x.env,SA_LOCAL_USER:'user_local'},morpheus:x.morpheus,deps:x.deps});
 const lcall=async(name,args)=>(await local(x.headers,{id:1,method:'tools/call',params:{name,arguments:args}})).body.result;
 const p=(await lcall('story_atom_approval',{...x.base,action:'present'})).structuredContent;
 assert.equal(p.outcome,'awaiting_person');
 for(const action of ['confirm','retry_delivery']){
  const out=await lcall('story_atom_approval',{...x.base,action,presentation_id:p.presentation_id,channel:'chat',person_quote:'yes',in_reply_to_presented_estimate:true});
  assert.equal(out.isError,true);assert.equal(out.structuredContent.code,'WIDGET_APPROVAL_ONLY_LOCAL');
 }
 assert.equal(x.state.forwards.length,0,'nothing was delivered to Morpheus Wire');
 assert.equal(x.state.wave.state,'pending_approval');
 const s=(await lcall('story_atom_approval',{...x.base,action:'status',presentation_id:p.presentation_id})).structuredContent;
 assert.equal(s.outcome,'awaiting_person');
 assert.equal((await x.store.list('sa_runs'))[0].result.decision,null,'no decision was recorded');
 // the cloud-mode bridge is unchanged
 assert.equal((await x.confirm(p,'yes')).structuredContent.outcome,'approved');
});
