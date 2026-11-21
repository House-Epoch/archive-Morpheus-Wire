import test from 'node:test';
import assert from 'node:assert/strict';
import {createSdkBridge} from '../../service/sdk/bridge.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createSupabaseStore} from '../../service/sa/store/supabase.mjs';
import {createUser,createProject} from '../../service/sa/projects.mjs';
import {issueToken} from '../../service/sa/auth.mjs';
import {createWorkspace} from '../../service/sa/workspaces.mjs';
import {verifyPress,payloadHash} from '../../service/sa/presses.mjs';

async function fixture(){
  const store=createMemoryStore(),u=await createUser(store,{name:'Owner'}),other=await createUser(store,{name:'Other'});
  const p=await createProject(store,{owner_id:u.id,name:'Any new story'});
  const q=await createProject(store,{owner_id:other.id,name:'Private'});
  const token=(await issueToken(store,{user_id:u.id})).access_token;
  const env={SERVICE_TOKEN:'service_secret_1234567890',SDK_RESOURCE:'https://sdk.example/mcp',MW_INTERNAL_URL:'http://media.internal',RAILWAY_GIT_COMMIT_SHA:'test-sha'};
  const bridge=createSdkBridge({store,env,morpheus:{},deps:{widgetHtml:'<html>navigator</html>',fetchImpl:async(url)=>Response.json(url.endsWith('/internal/project_media')?{media:[],links:[],previews:{}}:{status:'ok'})}});
  const headers={authorization:'Bearer '+env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token};
  const call=async(name,args={})=>(await bridge(headers,{jsonrpc:'2.0',id:1,method:'tools/call',params:{name,arguments:args}})).body.result;
  return {store,u,p,q,env,bridge,headers,call};
}
test('adapter preserves canonical project ids, checks ownership, and retires old graph writes',async()=>{
  const x=await fixture();
  const state=await x.call('get_project_state',{project_id:x.p.id});
  assert.equal(state.isError,undefined); assert.equal(state.structuredContent.project_id,x.p.id);
  assert.equal(state.structuredContent.workflow.stage,'waiting_for_source');
  const denied=await x.call('get_project_state',{project_id:x.q.id});
  assert.equal(denied.structuredContent.code,'NO_SUCH_PROJECT');
  const retired=await x.call('save_graph',{project_id:x.p.id,content:'ignored'});
  assert.equal(retired.structuredContent.code,'RETIRED_OR_UNKNOWN_TOOL');
  const singleton=await x.call('open_workspace',{});
  assert.equal(singleton.isError,undefined);
  assert.equal(singleton.structuredContent.project_id,null);
  assert.equal(singleton.structuredContent.selection_required,true);
  assert.equal(singleton._meta.graph,undefined);
  assert.deepEqual(singleton._meta.project_picker.projects.map(p=>p.project_id),[x.p.id]);
  assert.equal((await x.store.list('sa_projects',{})).length,2,'opening the picker never creates a project');
  const newProject=await createProject(x.store,{owner_id:x.u.id,name:'Another project'});
  const library=await x.call('open_workspace',{});
  assert.equal(library.structuredContent.selection_required,true);
  assert.deepEqual(library.structuredContent.projects.map(p=>p.project_id),[x.p.id,newProject.id]);
  const ws=await x.call('open_workspace',{project_id:x.p.id});
  assert.equal(ws._meta.graph.project.id,x.p.id);
  const legacy=await x.call('open_workspace',{project_id:x.p.legacy_id});
  assert.equal(legacy._meta.graph.project.id,x.p.id,'legacy project aliases resolve to the canonical opaque ID');
  assert.equal(ws.structuredContent._meta,undefined);
  const reopened=await x.call('open_workspace',{project_id:x.p.id});
  assert.equal(typeof ws._meta['story_atom/view_id'],'string');
  assert.notEqual(ws._meta['story_atom/view_id'],reopened._meta['story_atom/view_id'],'a fresh explicit selection differs from repeated host globals');
  assert.equal(ws.structuredContent['story_atom/view_id'],undefined);
  assert.equal(typeof singleton._meta['story_atom/view_id'],'string');
});
test('SDK accepts a migrated project UUID but returns and reads through its preserved storage project id',async()=>{
  const x=await fixture();
  const uuid='project_'+'c'.repeat(32),legacy='project_the_orchids_gambit';
  await x.store.insert('sa_projects',{id:legacy,identity_id:uuid,legacy_id:legacy,owner_id:x.u.id,name:'The Orchids Gambit'});
  await x.store.insert('sa_nodes',{id:'character_mara',project_id:legacy,kind:'characters',level:1,name:'Mara',fields:{},time_points:[]});

  const byUuid=await x.call('open_workspace',{project_id:uuid});
  assert.equal(byUuid.isError,undefined);
  assert.equal(byUuid.structuredContent.project_id,legacy);
  assert.equal(byUuid.structuredContent.identity_id,uuid);
  assert.equal(byUuid._meta.graph.project.id,legacy);
  assert.deepEqual(byUuid._meta.graph.nodes.map(node=>node.id),['character_mara'],
    'the UUID resolves to the original graph namespace rather than an empty UUID namespace');

  const picker=await x.call('open_workspace',{});
  const listed=picker.structuredContent.projects.find(project=>project.identity_id===uuid);
  assert.equal(listed.project_id,legacy);
  assert.equal(listed.identity_id,uuid);
  assert.equal((await x.call('open_workspace',{project_id:legacy})).structuredContent.project_id,legacy);
});
test('project recommendations preserve an unselected, owner-scoped picker',async()=>{
  const x=await fixture();
  const existing=await createProject(x.store,{owner_id:x.u.id,name:'Inter/Knotted Episode One: The Last Fall'});
  const result=await x.call('open_workspace',{source_name:'InterKnotted_Episode_1_The_Last_Fall(1)(1).docx'});
  assert.equal(result.structuredContent.project_id,null);
  assert.equal(result._meta.graph,undefined);
  assert.deepEqual(result.structuredContent.recommendations.map(p=>p.project_id),[existing.id]);
  const privateMatch=await x.call('open_workspace',{query:'Private'});
  assert.deepEqual(privateMatch.structuredContent.recommendations,[]);
  assert.ok(!privateMatch.structuredContent.projects.some(p=>p.project_id===x.q.id));
});
test('bridge requires BOTH the adapter secret and a user credential; no identity header bypass',async()=>{
  const x=await fixture(),m={id:1,method:'tools/call',params:{name:'list_projects'}};
  assert.equal((await x.bridge({'x-user-id':x.u.id},m)).status,403);
  assert.equal((await x.bridge({authorization:x.headers.authorization,'x-user-id':x.u.id},m)).status,401);
  assert.equal((await x.bridge({...x.headers,authorization:'Bearer forged_service_1234567'},m)).status,403);
  const ro=(await issueToken(x.store,{user_id:x.u.id,scopes:['projects:read']})).access_token;
  const r=await x.bridge({...x.headers,'x-storyatom-authorization':'Bearer '+ro},{id:1,method:'tools/call',params:{name:'story_atom_projects',arguments:{action:'create',name:'No'}}});
  assert.equal(r.body.result.structuredContent.code,'FORBIDDEN_SCOPE');
});
test('verification receipt is durable, scoped and honest about untested generation',async()=>{
  const x=await fixture(),r=await x.call('verify_workspace',{project_id:x.p.id}),v=r.structuredContent;
  assert.equal(v.status,'connected');assert.equal(v.workflow_verified,false);
  assert.equal(v.checks.media_generation.status,'untested');
  assert.equal(v.git_sha,'test-sha');
  assert.equal((await x.store.get('sa_connection_checks',{id:v.id})).project_id,x.p.id);
  assert.equal((await x.call('get_connection_status',{project_id:x.q.id,verification_id:v.id})).structuredContent.code,'NO_SUCH_PROJECT');
  assert.equal((await x.call('get_connection_status',{project_id:x.p.id,verification_id:v.id})).structuredContent.id,v.id);
});
test('only canonical tools and explicit read aliases are listed',async()=>{
  const x=await fixture();
  const r=await x.bridge(x.headers,{id:1,method:'tools/list'});
  const names=r.body.result.tools.map(t=>t.name);
  assert.ok(!names.includes('story_atom_submit')&&!names.includes('story_atom_next'),'the SDK bridge serves outside hosts: no window loop');assert.ok(names.includes('story_atom_pregraph_start'));assert.ok(names.includes('get_connection_status'));assert.ok(!names.includes('save_graph'));
  assert.ok(names.includes('story_atom_states'),'CONFIRM STATES is served through the SDK');
  assert.ok(names.includes('story_atom_workspace'),'the workspace aspect action is served through the SDK');
  const widget=r.body.result.tools.find(t=>t.name==='open_workspace');
  for(const name of ['story_atom_start','story_atom_add_source'])assert.deepEqual(r.body.result.tools.find(t=>t.name===name)._meta['openai/fileParams'],['file'],'SDK preserves host upload wiring for '+name);
  assert.ok(!widget.inputSchema.required?.includes('project_id'));
  assert.match(widget._meta['openai/outputTemplate'],/^ui:\/\/morpheus-wire\/workspace-[a-f0-9]+\.html$/);
});
test('SDK workflow discovery and native guidance consistently expose guarded approval delivery retries',async()=>{
  const x=await fixture(),nativeCalls=[];
  const native={name:'get_workflow_contract',description:'Native workflow contract',inputSchema:{type:'object',properties:{}},annotations:{readOnlyHint:true},securitySchemes:[]};
  const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async(_url,init)=>{
    const body=JSON.parse(init.body);
    if(body.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:[native]});
    nativeCalls.push(body.name);
    return Response.json({data:{contract:'native-fixture'},summary:'Native workflow'});
  }}});
  const call=async name=>(await bridge(x.headers,{id:1,method:'tools/call',params:{name,arguments:{}}})).body.result;
  const catalog=(await bridge(x.headers,{id:2,method:'tools/list'})).body.result.tools;
  const descriptor=catalog.find(t=>t.name==='story_atom_approval');
  const result=await call('get_workflow_contract');
  assert.equal(result.isError,undefined);
  const workflow=result.structuredContent,approval=workflow.approval_confirmation;
  assert.equal(approval.tool,descriptor.name);
  assert.ok(descriptor.inputSchema.properties.action.enum.includes('retry_delivery'));
  assert.deepEqual(approval.actions,descriptor.inputSchema.properties.action.enum,'served workflow actions must match the served tool schema');
  const nativeResult=await call('morpheus_get_workflow_contract');
  assert.equal(nativeResult.isError,undefined);
  for(const [surface,guidance] of Object.entries({workflow:approval.recovery_guidance,namespace:workflow.media_operations.guidance,native_result:nativeResult.structuredContent.media_operation.guidance})){
    assert.match(guidance,/status with the same presentation_id/,surface+' must reuse the saved presentation');
    assert.match(guidance,/Only when current status returns retry_allowed:true after a definitive unused-grant rejection may retry_delivery/,surface+' must state the retry eligibility guard');
    assert.match(guidance,/unchanged saved decision/,surface+' must preserve the existing decision');
    assert.match(guidance,/Ambiguous delivery and consumed grants cannot be retried/,surface+' must exclude unsafe retries');
    assert.match(guidance,/never records new person evidence or submits provider work/,surface+' must not expand recovery into approval or generation');
  }
  assert.deepEqual(nativeCalls,['get_workflow_contract'],'discovery uses only the read-only native contract');
  assert.deepEqual(await x.store.list('sa_presses',{}),[],'discovery grants no paid approval');
});
test('Supabase legacy verification enforces resource binding, account mapping, and hashes bearer',async()=>{
  const token='a'.repeat(43),calls=[];
  const make=(resource,users=[{id:'user_owner'}])=>createSupabaseStore({url:'https://db.example',key:'sb_secret_test',fetchImpl:async(url,init)=>{
    calls.push({url,init});
    return Response.json(url.includes('/rpc/')?{resource,sa_user_id:'user_owner',owner:'account',scopes:['projects:read']}:users);
  }});
  assert.equal((await make('https://wrong/mcp').verifyLegacySdkToken(token,'https://right/mcp')).active,false);
  assert.equal((await make('https://right/mcp',[]).verifyLegacySdkToken(token,'https://right/mcp')).active,false);
  assert.equal((await make('https://right/mcp').verifyLegacySdkToken(token,'https://right/mcp')).user_id,'user_owner');
  assert.ok(!JSON.stringify(calls).includes(token));
});
test('Supabase pagination handles a server cap smaller than the requested page and explicit limits',async()=>{
  const rows=Array.from({length:1203},(_,i)=>({id:String(i).padStart(6,'0'),project_id:'project_generic'})),calls=[];
  const s=createSupabaseStore({url:'https://db.example',key:'sb_secret_test',fetchImpl:async url=>{
    const u=new URL(url);calls.push(u);const offset=Number(u.searchParams.get('offset')||0);
    return Response.json(rows.slice(offset,offset+Math.min(137,Number(u.searchParams.get('limit')))));
  }});
  assert.equal((await s.list('sa_nodes',{project_id:'project_generic'})).length,1203);
  assert.equal((await s.list('sa_nodes',{}, {limit:250})).length,250);
  assert.deepEqual(await s.list('sa_nodes',{}, {limit:0}),[]);
  assert.ok(calls.every(u=>u.searchParams.get('order')==='project_id.asc,id.asc'));
});

test('source filename recommendations request metadata without downloading story bodies',async()=>{
  const calls=[];
  const s=createSupabaseStore({url:'https://db.example',key:'sb_secret_test',fetchImpl:async url=>{
    const u=new URL(url);calls.push(u);
    return Response.json(u.searchParams.get('offset')==='0'?[{project_id:'project_owned',file_name:'Episode One.docx'}]:[]);
  }});
  assert.deepEqual(await s.list('sa_sources',{project_id:['project_owned']},{columns:['project_id','file_name']}),[{project_id:'project_owned',file_name:'Episode One.docx'}]);
  assert.ok(calls.every(u=>u.searchParams.get('select')==='project_id,file_name'));
  assert.ok(calls.every(u=>u.searchParams.get('project_id')==='in.("project_owned")'));
  await assert.rejects(s.list('sa_nodes',{}, {columns:['id']}),/STORE_INVALID_COLUMNS/,'projection cannot bypass retired-node filtering');
  await assert.rejects(s.list('sa_sources',{}, {columns:['*']}),/STORE_INVALID_COLUMNS/);
});

test('Graph Navigator receives clean signed thumbnails from owner-scoped Morpheus handoff',async()=>{
 const x=await fixture();
 await x.store.insert('sa_nodes',{project_id:x.p.id,id:'character_test',name:'Test',kind:'characters',level:4,fields:{},time_points:[]});
 const requests=[];
 const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async(url,init)=>{
   requests.push({url,init});
   return Response.json({media:[{media_id:'media_clean',status:'ready',mime_type:'image/png'}],links:[{node:'character_test',time_point:'time_point_0001',media_id:'media_clean',role:'reference'}],previews:{media_clean:'https://storage.example/clean.png'}});
 }}});
 const r=await bridge(x.headers,{id:1,method:'tools/call',params:{name:'open_workspace',arguments:{project_id:x.p.id}}});
 assert.equal(r.body.result._meta.graph.nodes[0].thumbnail_url,'https://storage.example/clean.png');
 const reopened=await bridge(x.headers,{id:2,method:'tools/call',params:{name:'open_workspace',arguments:{project_id:x.p.id}}});
 assert.equal(reopened.body.result._meta.graph.nodes[0].thumbnail_url,'https://storage.example/clean.png','reopened project reads the same owner-scoped image association');
 assert.ok(!JSON.stringify(r.body.result.structuredContent).includes('clean.png'));
 assert.equal(requests[0].init.headers['x-user-id'],x.u.id);
 assert.equal(JSON.parse(requests[0].init.body).project_id,x.p.id);
});

test('graph read with media unavailable still carries cast identities (decorated once, outside the media try)',async()=>{
 const x=await fixture();
 await x.store.insert('sa_nodes',{project_id:x.p.id,id:'character_test',name:'Test',kind:'characters',level:4,fields:{},time_points:[]});
 const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async()=>{throw new Error('media down');}}});
 const r=await bridge(x.headers,{id:1,method:'tools/call',params:{name:'open_workspace',arguments:{project_id:x.p.id}}});
 const graph=r.body.result._meta.graph;
 const cast=graph.nodes.find(n=>n.id==='character_test');
 assert.equal(cast.props.identities.length,1);
 assert.deepEqual([cast.props.identities[0].id,cast.props.identities[0].is_base],['character_test',true]);
 assert.equal(cast.thumbnail_url,undefined);
});

test('navigator stream ticket stays widget-only and CSP allows only its configured origin',async()=>{
 const x=await fixture();
 const bridge=createSdkBridge({store:x.store,env:{...x.env,SA_PUBLIC_URL:'https://sa.example'},morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async()=>Response.json({media:[],links:[],previews:{}})}});
 const result=(await bridge(x.headers,{id:1,method:'tools/call',params:{name:'open_workspace',arguments:{project_id:x.p.id}}})).body.result;
 assert.equal(result._meta.stream.url,'https://sa.example/sdk/graph-stream');
 assert.equal(result._meta.stream.project_id,x.p.id);
 assert.ok(!JSON.stringify(result.structuredContent).includes(result._meta.stream.token));
 assert.ok(!JSON.stringify(result.content).includes(result._meta.stream.token));
 const catalog=(await bridge(x.headers,{id:2,method:'resources/list'})).body.result;
 const resource=(await bridge(x.headers,{id:3,method:'resources/read',params:{uri:catalog.resources[0].uri}})).body.result;
 assert.deepEqual(resource.contents[0]._meta['openai/widgetCSP'].connect_domains,['https://sa.example']);
 assert.equal(resource.contents[0].mimeType,'text/html;profile=mcp-app');
 assert.deepEqual(resource.contents[0]._meta.ui.csp.connectDomains,['https://sa.example']);
});

test('connection verification probes the public SSE route without exposing its ticket',async()=>{
 const x=await fixture();
 const bridge=createSdkBridge({store:x.store,env:{...x.env,SA_PUBLIC_URL:'https://sa.example'},morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async url=>{
  if(url.endsWith('/sdk/graph-stream'))return new Response('event: snapshot\ndata: '+JSON.stringify({revision:'test',graph:{project:{id:x.p.id}}})+'\n\n',{headers:{'content-type':'text/event-stream'}});
  return Response.json(url.endsWith('/internal/project_media')?{media:[],links:[],previews:{}}:{status:'ok'});
 }}});
 const out=(await bridge(x.headers,{id:1,method:'tools/call',params:{name:'get_connection_status',arguments:{project_id:x.p.id}}})).body.result.structuredContent;
 assert.equal(out.checks.graph_stream.status,'passed');
 assert.equal(out.checks.widget_display.status,'untested');
 assert.equal(out.workflow_verified,false);
});

test('SDK approval has a real UI resource, canonical saved manifest and widget-only ticket; a press uses existing gates',async()=>{
 const x=await fixture(),ws=await createWorkspace(x.store,{project_id:x.p.id,name:'Approval test',output:'film'});
 const wave_id='wave_'+'d'.repeat(32),manifest_hash='e'.repeat(64),calls=[],forwards=[];
 const saved={project_id:x.p.id,workspace_id:ws.id,wave_id,manifest_hash,version:1,state:'pending_approval',wave:'references',estimate_credits:'32',items:[{node:'character_ren',slot:'reference',label:'character_ren · reference',credits:32},{label:'board_0001 · clip',credits:0,video_prompt:{text:'0-8s: Plan.'.padEnd(3000,'x'),basis:'b',model:'m'}},{label:'plain clip',credits:0,video_prompt:{text:7}}],jobs:[]};
 await x.store.insert('sa_nodes',{project_id:x.p.id,id:'character_ren',name:'Ren',kind:'characters',level:4,version:1,fields:{},time_points:[]});
 const native={name:'read_wave',description:'Saved wave',inputSchema:{type:'object',properties:{project_id:{type:'string'},workspace_id:{type:'string'},wave_id:{type:'string'}}},
  annotations:{readOnlyHint:true},securitySchemes:[{type:'oauth2',scopes:['projects:read','media:read']}]};
 const bridge=createSdkBridge({store:x.store,env:x.env,pressSecret:'test-approval-secret',morpheus:{approve:async(user,body)=>{
  forwards.push(body);
  assert.equal(user,x.u.id);
  assert.equal((await verifyPress(x.store,{press_id:body.press_id,user_id:user,project_id:body.project_id,workspace_id:body.workspace_id,action:'approve',payload_hash:payloadHash(body)})).valid,true);
  saved.state='approved';saved.version=2;return {approved:true};
 }},deps:{widgetHtml:'<html>approval</html>',fetchImpl:async(_url,init)=>{
  const p=JSON.parse(init.body||'{}');calls.push(p);
  return Response.json(p.action==='catalog'?{contract:'morpheus.native-media/v1',tools:[native]}:{data:saved,summary:'Saved state'});
 }}});
 const call=async(name,args)=>(await bridge(x.headers,{id:1,method:'tools/call',params:{name,arguments:args}})).body.result;
 const catalog=(await bridge(x.headers,{id:2,method:'tools/list'})).body.result.tools;
 const descriptor=catalog.find(t=>t.name==='story_atom_approve'),reader=catalog.find(t=>t.name==='get_approval_state');
 assert.match(descriptor._meta['openai/outputTemplate'],/^ui:\/\/morpheus-wire\/workspace-[a-f0-9]+\.html$/);
 assert.equal(descriptor._meta.ui.resourceUri,descriptor._meta['openai/outputTemplate']);
 assert.equal(descriptor._meta['openai/widgetAccessible'],true);
 assert.deepEqual(reader._meta.ui.visibility,['app']);assert.equal(reader._meta['openai/visibility'],'private');
 const args={project_id:x.p.id,workspace_id:ws.id,wave_id,manifest_hash,expected_version:1,estimate_credits:999};
 const preview=await call('story_atom_approve',args),ticket=preview._meta['story_atom/press_ticket'];
 assert.ok(ticket);assert.equal(preview.structuredContent.estimate_credits,32);
 assert.equal(preview._meta['story_atom/approval'].canonical.items[0].label,'Ren · reference');
 const items=(await call('get_approval_state',{project_id:x.p.id,workspace_id:ws.id,wave_id})).structuredContent.items;
 assert.equal(items[1].video_prompt.length,2400);assert.ok(items[1].video_prompt.startsWith('0-8s: Plan.'));assert.ok(!JSON.stringify(items).includes('basis'));
 assert.ok(!('video_prompt' in items[0])&&!('video_prompt' in items[2]));
 assert.equal(preview._meta['story_atom/approval'].canonical.project_name,x.p.name);
 assert.equal(preview._meta['story_atom/approval'].canonical.workspace_name,'Approval test');
 assert.equal(preview._meta['story_atom/approval'].canonical.version,1);
 assert.ok(Date.parse(preview._meta['story_atom/approval'].ticket_expires_at)>Date.now());
 assert.ok(!JSON.stringify([preview.content,preview.structuredContent]).includes(ticket));
 assert.equal(forwards.length,0);assert.equal((await x.store.list('sa_presses')).length,0);
 assert.equal((await call('get_approval_state',{project_id:x.p.id,workspace_id:ws.id,wave_id})).structuredContent.state,'pending_approval');
 const before=calls.length;
 assert.equal((await call('get_approval_state',{project_id:x.q.id,workspace_id:ws.id,wave_id})).isError,true);
 assert.equal(calls.length,before);
 const wrong=await createWorkspace(x.store,{project_id:x.p.id,name:'Wrong workspace',output:'film'});
 assert.equal((await call('get_approval_state',{project_id:x.p.id,workspace_id:wrong.id,wave_id})).structuredContent.code,'APPROVAL_CONTEXT_MISMATCH');
 const ro=(await issueToken(x.store,{user_id:x.u.id,scopes:['projects:read']})).access_token;
 const denied=(await bridge({...x.headers,'x-storyatom-authorization':'Bearer '+ro},{id:3,method:'tools/call',params:{name:'get_approval_state',arguments:{project_id:x.p.id,workspace_id:ws.id,wave_id}}})).body.result;
 assert.equal(denied.structuredContent.code,'FORBIDDEN_SCOPE');
 const pressed=await call('story_atom_press',{ticket,payload:{wave_id,manifest_hash,expected_version:1}});
 assert.equal(pressed.structuredContent.pressed,'approve');assert.equal(forwards.length,1);
 assert.deepEqual(Object.keys(forwards[0]).sort(),['expected_version','manifest_hash','press_id','project_id','wave_id','workspace_id']);
 assert.equal((await call('get_approval_state',{project_id:x.p.id,workspace_id:ws.id,wave_id})).structuredContent.state,'approved');
});



test('retired Studio operations are truthful across MCP initialize, contract, and tools/list',async()=>{
  const x=await fixture(),nativePlanner={name:'plan_trailer',description:'Plan a trailer.',inputSchema:{type:'object',properties:{project_id:{type:'string'}},required:['project_id'],additionalProperties:false},securitySchemes:[]};
  const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async(_url,init)=>{
    const body=JSON.parse(init.body);
    if(body.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:[nativePlanner]});
    return Response.json({data:{}});
  }}});
  const initialize=(await bridge(x.headers,{jsonrpc:'2.0',id:1,method:'initialize'})).body.result;
  const listed=(await bridge(x.headers,{jsonrpc:'2.0',id:2,method:'tools/list'})).body.result.tools;
  const names=new Set(listed.map(t=>t.name));
  assert.ok(names.has('morpheus_plan_trailer'));
  assert.deepEqual(listed.find(t=>t.name==='morpheus_plan_trailer').inputSchema,nativePlanner.inputSchema);
  assert.ok(!listed.some(t=>t.name.startsWith('studio_')));
  assert.doesNotMatch(initialize.instructions,/studio_(?:workspace|write_api|get_capabilities)/);
  assert.ok(initialize.instructions.length < 2048, 'initialize carries the short CONNECT text only; full instructions stay on demand (get_skill), got ' + initialize.instructions.length);
  const contract=(await bridge(x.headers,{jsonrpc:'2.0',id:3,method:'tools/call',params:{name:'get_workflow_contract',arguments:{}}})).body.result.structuredContent;
  assert.equal(contract.studio_operations.status,'removed');
  assert.ok(contract.available_tools.includes('morpheus_plan_trailer'));
  assert.equal(contract.media_operations.tool_name_map.plan_trailer,'morpheus_plan_trailer');
  for(const entry of Object.values(contract.studio_tool_map)) if(entry.status==='available'){
    assert.ok(entry.tools.length>0);
    assert.ok(entry.tools.every(name=>names.has(name)),entry.tools.join(', '));
  }
  for(const retired of ['studio_workspace','studio_write_api','studio_get_capabilities']){
    const result=await x.call(retired,{});
    assert.equal(result.structuredContent.code,'RETIRED_OR_UNKNOWN_TOOL',retired);
  }
});
