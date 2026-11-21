import test from 'node:test';
import assert from 'node:assert/strict';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createUser,createProject} from '../../service/sa/projects.mjs';
import {createWorkspace} from '../../service/sa/workspaces.mjs';
import {conversationApproval} from '../../service/sa/approval-confirmation.mjs';
import {TOOLS,SKILL} from '../../service/sa/tools.mjs';
import {createNativeMediaBridge,mediaTimeoutMs,NATIVE_MEDIA_NAMES} from '../../service/sdk/native-media.mjs';
import {createHostInstructions} from '../../service/sdk/host-instructions.mjs';

const WAVES=['references','cover','storyboards','output','clip','rebuild','all'];
const scopes=['projects:read','projects:write','media:read','media:write'];
async function fixture(kind='references',mode='normal'){
 const store=createMemoryStore(),user=await createUser(store,{name:'Owner'});
 const project=await createProject(store,{owner_id:user.id,name:'Harbour Lantern'});
 const workspace=await createWorkspace(store,{project_id:project.id,name:'Film',output:'film'});
 await store.insert('sa_nodes',{project_id:project.id,id:'character_ren',kind:'characters',name:'Ren',level:4,version:1,fields:{},time_points:[]});
 const state={calls:[],wave:{project_id:project.id,workspace_id:workspace.id,wave_id:'wave_'+'c'.repeat(32),wave:kind,version:3,manifest_hash:'d'.repeat(64),state:'pending_approval',estimate_credits:'48.50',
  items:[{node:'character_ren',slot:'cast_turnaround',credits:20},{node:'character_ren',slot:'clip',credits:28.5}],jobs:[]}};
 const bump=()=>{state.wave={...state.wave,state:'approved',version:state.wave.version+1};};
 const morpheus={
  reviewWave:async()=>structuredClone(state.wave),
  confirmWave:async(_u,p)=>{state.calls.push(['confirm',p]);bump();return structuredClone(state.wave);},
  approveWave:async(_u,p)=>{
   state.calls.push(['approve',p]);
   if(mode==='lose_after'){bump();throw Error('MORPHEUS_UNAVAILABLE');}
   if(mode==='lose_before')throw Error('MORPHEUS_UNAVAILABLE');
   bump();return structuredClone(state.wave);
  },
 };
 const ctx={store,morpheus,scopes};
 const base={project_id:project.id,workspace_id:workspace.id,wave_id:state.wave.wave_id};
 return {store,user,ctx,state,base,run:a=>conversationApproval(ctx,user.id,{...base,...a})};
}
for(const kind of WAVES){
 test('present then confirm works for the '+kind+' wave',async()=>{
  const x=await fixture(kind),p=await x.run({action:'present'});
  assert.equal(p.outcome,'awaiting_person');assert.equal(p.estimate_credits,48.5);assert.equal(p.items.length,2);
  const c=await x.run({action:'confirm',presentation_id:p.presentation_id,channel:'chat',person_quote:'Yes, please',in_reply_to_presented_estimate:true});
  assert.equal(c.outcome,'approved');assert.equal(c.confirmation.provenance,'agent_attested_person_response');
  assert.deepEqual(x.state.calls.map(c=>c[0]),['confirm']);
 });
 test('approve is one call for the '+kind+' wave: frozen price and items returned, nothing stored',async()=>{
  const x=await fixture(kind);
  const r=await x.run({action:'approve',delegated_in_chat:true});
  assert.equal(r.outcome,'approved');assert.equal(r.wave,kind);assert.equal(r.estimate_credits,48.5);assert.equal(r.item_count,2);
  assert.equal(r.items[0].node,'character_ren');assert.equal(r.wave_state,'approved');assert.equal(r.version,4);
  assert.deepEqual(x.state.calls.map(c=>c[0]),['approve']);
  assert.equal(x.state.calls[0][1].expected_version,3);assert.equal(x.state.calls[0][1].estimate_credits,48.5);
  assert.deepEqual(await x.store.list('sa_runs',{project_id:x.base.project_id}),[],'no presentation, evidence or delegation row is stored');
  assert.ok(!JSON.stringify(x.state.calls[0][1]).includes('deleg'));
 });
}
test('owner decision 2026-11-09: approve starts the wave without a delegation flag or price approval; a started wave is reported, not refused; scopes still apply',async()=>{
 const x=await fixture();
 await assert.rejects(conversationApproval({...x.ctx,scopes:['projects:read']},x.user.id,{...x.base,action:'approve'}),/FORBIDDEN_SCOPE/);
 assert.equal(x.state.calls.length,0);
 const r=await x.run({action:'approve'});
 assert.equal(r.outcome,'approved','no delegated_in_chat, no person yes: the wave starts');
 assert.equal(x.state.calls.length,1);
 const again=await x.run({action:'approve'});
 assert.equal(again.outcome,'already_started','a wave that is not waiting is reported as it is');
 assert.equal(x.state.calls.length,1,'nothing is sent twice');
});
test('owner decision 2026-11-09: a wave with no price (estimate missing) still starts; the estimate is null, information only',async()=>{
 const x=await fixture();
 x.state.wave.estimate_credits=null;
 const p=await x.run({action:'present'});
 assert.equal(p.estimate_credits,null);assert.doesNotMatch(p.question,/credits/);
 const r=await x.run({action:'approve'});
 assert.equal(r.outcome,'approved');assert.equal(r.estimate_credits,null);
 assert.equal(x.state.calls[0][0],'approve');assert.equal(x.state.calls[0][1].estimate_credits,null);
});
test('a lost approve response reports the saved wave state instead of repeating',async()=>{
 const after=await fixture('references','lose_after');
 assert.equal((await after.run({action:'approve',delegated_in_chat:true})).outcome,'approved');
 const before=await fixture('references','lose_before');
 assert.equal((await before.run({action:'approve',delegated_in_chat:true})).outcome,'not_approved');
 assert.equal(before.state.calls.length,1);
});
test('story_atom_run is discoverable by status, poll, progress, job and check run words; approval schema offers approve',()=>{
 const run=TOOLS.find(t=>t.name==='story_atom_run');
 const text=(run.title+' '+run.description).toLowerCase();
 for(const w of ['status','poll','progress','job','check','run'])assert.ok(text.includes(w),w);
 assert.match(run.title,/^Check status/);
 assert.ok(TOOLS.find(t=>t.name==='story_atom_approval').inputSchema.properties.action.enum.includes('approve'));
 assert.equal(TOOLS.find(t=>t.name==='story_atom_approval').inputSchema.properties.delegated_in_chat.type,'boolean');
});
test('new media tools and per-item review are bridged with accurate descriptions and passthrough arguments',async()=>{
 const store=createMemoryStore(),u=await createUser(store,{name:'Owner'});
 const p=await createProject(store,{owner_id:u.id,name:'P'}),calls=[];
 const names=['generate_style_reference','generate_all','prepare_provider_job','review_results','submit_review'];
 const d=n=>({name:n,description:'Native '+n,inputSchema:{type:'object',properties:{project_id:{type:'string'}}},annotations:{readOnlyHint:false},securitySchemes:[{type:'oauth2',scopes}]});
 const bridge=createNativeMediaBridge({store,env:{MW_INTERNAL_URL:'http://mw.internal',SERVICE_TOKEN:'test_service_token_0123456789'},fetchImpl:async(_u,init)=>{
  const b=JSON.parse(init.body);calls.push(b);
  if(b.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:[...names.map(d),d('not_allowed')]});
  return Response.json({data:{ok:true},summary:'done'});
 }});
 const who={user_id:u.id,scopes},tools=await bridge.catalog(who);
 assert.deepEqual(tools.map(t=>t.name).sort(),names.map(n=>'morpheus_'+n).sort());
 for(const n of ['generate_style_reference','generate_all','submit_review'])assert.ok(NATIVE_MEDIA_NAMES.includes(n));
 // owner decision D2: the provider is the one selected in the person's account; they may choose a connected provider or the Morpheus Wallet
 for(const n of ['generate_style_reference','generate_all','prepare_provider_job'])assert.match(tools.find(t=>t.name==='morpheus_'+n).description,/selected in the person's account is used; pass one only when the person chooses among their connected providers or the Morpheus Wallet/);
 for(const t of tools)assert.doesNotMatch(t.description,/native routes are the default|one price|frozen price/i,t.name);
 assert.match(tools.find(t=>t.name==='morpheus_prepare_provider_job').description,/provider argument is optional/);
 assert.match(tools.find(t=>t.name==='morpheus_submit_review').description,/keep \(approve\) or redo, with a note/);
 const args={project_id:p.id,decisions:[{item:'x',value:'redo',note:'hands wrong'}]};
 await bridge.invoke(who,'morpheus_submit_review',args);
 const sent=calls.at(-1);assert.equal(sent.name,'submit_review');assert.deepEqual(sent.arguments,args);
});
test('host instructions: skill and media read available once the tools are bound; the skill text carries the flow and the D2/D3 rules',async()=>{
 const tools=['get_studio_skill','list_media','morpheus_link_node_media','morpheus_generate_style_reference','morpheus_generate_all','morpheus_submit_review','story_atom_approval'].map(name=>({name}));
 const r=await createHostInstructions().compose({tools,skill:SKILL()});
 for(const k of ['skill','media','approval']){assert.equal(r.studio_tool_map[k].status,'available',k);assert.equal(r.studio_tool_map[k].limitation,undefined);}
 for(const re of [/story_atom_enrich_start/,/morpheus_generate_style_reference/,/style_ref/,/morpheus_generate_all/,/provider selected in the person's account/,/Morpheus Wallet/,/Nothing waits on a price, a button or a confirmation step/])assert.match(r.text,re);
 for(const re of [/Native routes are the default/i,/Runway is not supported/,/one price/,/priced by/])assert.doesNotMatch(r.text,re);
});
test('custom world and custom scene pass the bridge, wait as long as real work, and bring their pictures',async()=>{
 const store=createMemoryStore(),u=await createUser(store,{name:'Owner'});
 const p=await createProject(store,{owner_id:u.id,name:'P'}),waits=[];
 const names=['custom_world','custom_scene'];
 const d=n=>({name:n,description:'Native '+n,inputSchema:{type:'object',properties:{project_id:{type:'string'}}},annotations:{readOnlyHint:false},securitySchemes:[{type:'oauth2',scopes:['media:write']}]});
 const bridge=createNativeMediaBridge({store,env:{MW_INTERNAL_URL:'http://mw.internal',SERVICE_TOKEN:'test_service_token_0123456789'},fetchImpl:async(_u,init)=>{
  const b=JSON.parse(init.body);
  if(b.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:names.map(d)});
  waits.push(b.name);
  return Response.json({data:{status:'look',session:'s'},summary:'look',content:[{type:'image',data:'QUJD',mimeType:'image/png'},{type:'image',data:'REVG',mimeType:'image/png'}]});
 }});
 const who={user_id:u.id,scopes:['projects:read','projects:write','media:read','media:write']};
 const tools=await bridge.catalog(who);
 for(const n of names)assert.ok(tools.some(t=>t.name==='morpheus_'+n),n);
 for(const n of names)assert.equal(mediaTimeoutMs({action:'call',name:n}),300000,n);
 const out=await bridge.invoke(who,'morpheus_custom_world',{project_id:p.id,reply:'DONE'});
 assert.equal(out.blocks.filter(b=>b.type==='image').length,2);
 assert.equal(out.result.session,'s');
});
test('connector parity: review, storyboard approval, exploration and style-sheet tools pass the bridge catalog and reach Morpheus unchanged; estimate_wave is gone',async()=>{
 const store=createMemoryStore(),u=await createUser(store,{name:'Owner'});
 const p=await createProject(store,{owner_id:u.id,name:'P'}),calls=[];
 const names=['review_results','submit_review','approve_storyboard','explore_image','compose_style_sheet','import_exploration_image'];
 const d=n=>({name:n,description:'Native '+n,inputSchema:{type:'object',properties:{project_id:{type:'string'}}},annotations:{readOnlyHint:false},securitySchemes:[{type:'oauth2',scopes}]});
 const bridge=createNativeMediaBridge({store,env:{MW_INTERNAL_URL:'http://mw.internal',SERVICE_TOKEN:'test_service_token_0123456789'},fetchImpl:async(_u,init)=>{
  const b=JSON.parse(init.body);calls.push(b);
  if(b.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:[...names.map(d),d('estimate_wave')]});
  return Response.json({data:{ok:true},summary:'done'});
 }});
 const who={user_id:u.id,scopes},tools=await bridge.catalog(who);
 assert.deepEqual(tools.map(t=>t.name).sort(),names.map(n=>'morpheus_'+n).sort(),'every one is served; the retired estimate_wave is not');
 assert.ok(!NATIVE_MEDIA_NAMES.includes('estimate_wave'));
 await assert.rejects(bridge.invoke(who,'morpheus_estimate_wave',{project_id:p.id}),/RETIRED_OR_UNKNOWN_TOOL/);
 assert.match(tools.find(t=>t.name==='morpheus_explore_image').description,/no host upload/);
 for(const n of names){
  const args={project_id:p.id,marker:n};
  await bridge.invoke(who,'morpheus_'+n,args);
  const sent=calls.at(-1);assert.equal(sent.name,n);assert.deepEqual(sent.arguments,args);
 }
 const host=await createHostInstructions().compose({tools:[{name:'get_studio_skill'},{name:'story_atom_approval'},...names.map(n=>({name:'morpheus_'+n}))]});
 for(const re of [/morpheus_explore_image/,/morpheus_import_exploration_image/,/morpheus_compose_style_sheet/,/morpheus_approve_storyboard/,/morpheus_review_results/])assert.match(host.text,re);
 assert.doesNotMatch(host.text,/estimate_wave/);
});
