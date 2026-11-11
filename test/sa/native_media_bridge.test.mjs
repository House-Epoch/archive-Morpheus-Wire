import test from 'node:test';
import assert from 'node:assert/strict';
import {createNativeMediaBridge} from '../../service/sdk/native-media.mjs';
import {createSdkBridge} from '../../service/sdk/bridge.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createUser,createProject} from '../../service/sa/projects.mjs';
import {createWorkspace} from '../../service/sa/workspaces.mjs';
import {issueToken} from '../../service/sa/auth.mjs';
const all=['projects:read','projects:write','media:read','media:write'];

test('generic media delivery preserves native inline content and model-visible original link',async()=>{
  const x=await fixture(),image={type:'image',mimeType:'image/webp',data:'cHJldmlldw=='};
  const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async(_url,init)=>{
    const body=JSON.parse(init.body);
    if(body.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:[descriptor('get_media_delivery')]});
    assert.equal(body.name,'get_media_delivery');
    return Response.json({data:{project_id:x.p.id,media_id:body.arguments.media_id,url:'https://storage.example/original.png',mime_type:'image/png'},content:[image]});
  }}});
  const token=(await issueToken(x.store,{user_id:x.u.id,scopes:all})).access_token;
  const out=(await bridge({authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token},{id:1,method:'tools/call',params:{name:'get_media_delivery',arguments:{project_id:x.p.id,asset_id:'media_'+'1'.repeat(32)}}})).body.result;
  assert.equal(out.isError,undefined);assert.equal(out.structuredContent.url,'https://storage.example/original.png');
  assert.deepEqual(out.content.find(c=>c.type==='image'),image);
  assert.deepEqual(out._meta['morpheus/media_delivery'].preview,image);
  const catalog=(await bridge({authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token},{id:2,method:'tools/list'})).body.result;
  const uri=catalog.tools.find(t=>t.name==='get_media_delivery')._meta.ui.resourceUri;
  const resource=(await bridge({authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token},{id:3,method:'resources/read',params:{uri}})).body.result.contents[0];
  assert.equal(resource.mimeType,'text/html;profile=mcp-app');
  assert.match(resource.text,/morpheus\/media_delivery/);
  assert.equal(out.structuredContent.display.markdown,'![Saved project image](https://storage.example/original.png)');
  assert.equal(out.structuredContent.display.link_markdown,'[Open saved project image](https://storage.example/original.png)');
  const videoBridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async(_url,init)=>{
    const body=JSON.parse(init.body);
    if(body.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:[descriptor('get_media_delivery')]});
    return Response.json({data:{project_id:x.p.id,media_id:body.arguments.media_id,url:'https://storage.example/clip.mp4',mime_type:'video/mp4'},content:[image,{type:'resource',resource:{uri:'https://storage.example/clip.mp4',mimeType:'video/mp4',blob:'bXA0'}}]});
  }}});
  const vidOut=(await videoBridge({authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token},{id:4,method:'tools/call',params:{name:'get_media_delivery',arguments:{project_id:x.p.id,asset_id:'media_'+'2'.repeat(32)}}})).body.result;
  assert.equal(vidOut.structuredContent.display.link_markdown,'[Open saved project video (MP4)](https://storage.example/clip.mp4)');
  assert.equal(vidOut._meta['morpheus/media_delivery'].mime_type,'video/mp4');
  assert.deepEqual(vidOut._meta['morpheus/media_delivery'].preview,image);
  assert.equal(vidOut._meta['morpheus/media_delivery'].video_data,'bXA0');
});
test('music tools preserve schemas and lost assembly responses return the saved receipt reader',async()=>{
  const x=await fixture();
  const names=['import_audio','get_workspace_audio','set_master_audio','set_clip_audio','start_assembly','read_assembly'];
  const bridge=createNativeMediaBridge({...x,fetchImpl:async(_url,init)=>{
    const p=JSON.parse(init.body);
    if(p.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:names.map(n=>({...descriptor(n,!n.startsWith('get_')&&!n.startsWith('read_')),
      ...(n==='import_audio'?{_meta:{'openai/fileParams':['file']}}:{})}))});
    throw Error('response lost');
  }});
  const tools=await bridge.catalog(x.who);
  for(const name of names)assert.ok(tools.some(t=>t.name==='morpheus_'+name));
  assert.deepEqual(tools.find(t=>t.name==='morpheus_import_audio')._meta['openai/fileParams'],['file']);
  await assert.rejects(bridge.invoke(x.who,'morpheus_start_assembly',{project_id:x.q.id,workspace_id:x.otherW.id,idempotency_key:'same-render-key'}),/NO_SUCH_PROJECT/);
  await assert.rejects(bridge.invoke(x.who,'morpheus_start_assembly',{project_id:x.p.id,workspace_id:x.w.id,idempotency_key:'same-render-key'}),error=>{
    assert.equal(error.media_resume.outcome,'unknown');
    assert.deepEqual(error.media_resume.next_action.arguments,{project_id:x.p.id,workspace_id:x.w.id,idempotency_key:'same-render-key'});
    assert.equal(error.media_resume.next_action.tool,'morpheus_read_assembly');return true;
  });
});
const descriptor=(name,write=false)=>({name,title:name,description:'Native '+name,inputSchema:{type:'object',properties:{project_id:{type:'string'},workspace_id:{type:'string'}}},
  annotations:{readOnlyHint:!write},securitySchemes:[{type:'oauth2',scopes:write?['projects:write','media:write']:['projects:read','media:read']}]});
async function fixture(){
  const store=createMemoryStore(),u=await createUser(store,{name:'Owner'}),v=await createUser(store,{name:'Other'});
  const p=await createProject(store,{owner_id:u.id,name:'Media project'}),q=await createProject(store,{owner_id:v.id,name:'Other'});
  const w=await createWorkspace(store,{project_id:p.id,name:'Film',output:'film'});
  const otherW=await createWorkspace(store,{project_id:q.id,name:'Other',output:'film'});
  const calls=[],who={user_id:u.id,scopes:all},env={MW_INTERNAL_URL:'http://mw.internal',SERVICE_TOKEN:'test_service_token_0123456789'};
  const nativeTools=[descriptor('plan_boards'),descriptor('request_wave_approval',true),descriptor('execute_provider_job',true),descriptor('save_graph',true)];
  const fetchImpl=async(url,init)=>{
    const body=JSON.parse(init.body||'{}');calls.push({url,init,body});
    if(url.endsWith('/internal/native_media')){
      if(body.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:nativeTools});
      return Response.json({data:{project_id:body.arguments.project_id,state:'pending_approval',approve:{project_id:p.id,workspace_id:w.id,wave_id:'wave_'+'a'.repeat(32),manifest_hash:'b'.repeat(64),expected_version:1}},summary:'Waiting for APPROVE.'});
    }
    return Response.json({media:[],links:[],previews:{}});
  };
  return {store,u,v,p,q,w,otherW,calls,who,env,fetchImpl};
}
test('media descriptors retain native schema/scopes under a distinct namespace; no graph or approval operation',async()=>{
  const x=await fixture(),bridge=createNativeMediaBridge(x);
  const tools=await bridge.catalog(x.who);
  assert.ok(tools.some(t=>t.name==='morpheus_request_wave_approval'&&t.annotations.readOnlyHint===false));
  assert.ok(!tools.some(t=>t.name==='morpheus_save_graph'));
  assert.equal(tools[0].inputSchema.properties.project_id.type,'string');
  await assert.rejects(bridge.invoke(x.who,'morpheus_approve',{}),/RETIRED_OR_UNKNOWN_TOOL/);
  const readOnly={...x.who,scopes:['projects:read','media:read']};
  assert.ok(!(await bridge.catalog(readOnly)).some(t=>t.name==='morpheus_execute_provider_job'));
  await assert.rejects(bridge.invoke(readOnly,'morpheus_execute_provider_job',{project_id:x.p.id}),/FORBIDDEN_SCOPE/);
});
test('trailer tools cross the bridge: plan_trailer outlasts its planner model, a foreign project is refused before any call',async()=>{
  const x=await fixture(),bridge=createNativeMediaBridge({...x,fetchImpl:async(url,init)=>{
    if(JSON.parse(init.body||'{}').action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:[descriptor('plan_trailer'),descriptor('import_workspace_media',true)]});
    return x.fetchImpl(url,init);
  }});
  const names=(await bridge.catalog(x.who)).map(t=>t.name);
  assert.ok(names.includes('morpheus_plan_trailer'));assert.ok(names.includes('morpheus_import_workspace_media'));
  const scope={project_id:x.p.id,workspace_id:x.w.id};
  await bridge.invoke(x.who,'morpheus_plan_trailer',scope);
  assert.equal(bridge.status().last_request.timeout_ms,300000);
  await bridge.invoke(x.who,'morpheus_import_workspace_media',scope);
  assert.equal(bridge.status().last_request.timeout_ms,20000);
  x.calls.length=0;
  await assert.rejects(bridge.invoke(x.who,'morpheus_import_workspace_media',{project_id:x.q.id,workspace_id:x.otherW.id}),/NO_SUCH_PROJECT/);
  assert.equal(x.calls.length,0);
});
test('verified project/workspace ownership is checked before native invocation',async()=>{
  const x=await fixture(),bridge=createNativeMediaBridge(x);
  await bridge.catalog(x.who);x.calls.length=0;
  await assert.rejects(bridge.invoke(x.who,'morpheus_plan_boards',{project_id:x.q.id,workspace_id:x.otherW.id}),/NO_SUCH_PROJECT/);
  await assert.rejects(bridge.invoke(x.who,'morpheus_plan_boards',{project_id:x.p.id,workspace_id:x.otherW.id}),/NO_SUCH_WORKSPACE/);
  assert.equal(x.calls.length,0);
  const {result}=await bridge.invoke(x.who,'morpheus_request_wave_approval',{project_id:x.p.id,workspace_id:x.w.id,scopes:['forged'],user_id:x.v.id});
  assert.equal(x.calls[0].init.headers['x-user-id'],x.u.id);
  assert.deepEqual(x.calls[0].body.scopes,all);
  assert.equal(x.calls[0].body.name,'request_wave_approval');
  // owner decision 2026-11-09: no price approval: the next step starts the frozen wave
  assert.equal(result.next_action.kind,'start_wave');
  assert.equal(result.next_action.tool,'story_atom_approval');
  assert.equal(result.next_action.arguments.action,'approve');
  assert.equal(result.next_action.alternative_widget.tool,'story_atom_approve');
  assert.equal(result.media_operation.exposed_tool,'morpheus_request_wave_approval');
  assert.match(result.media_operation.guidance,/keep provider tool names inside arguments unchanged/);
  assert.equal(result.next_action.arguments.wave_id,'wave_'+'a'.repeat(32));
  assert.ok(!x.calls.some(c=>c.url.endsWith('/internal/approve')));
});
test('wrong workspace binding and native errors fail closed without fabricated receipts',async()=>{
  const x=await fixture(),bridge=createNativeMediaBridge(x);
  await assert.rejects(bridge.invoke(x.who,'morpheus_request_wave_approval',{project_id:x.p.id,workspace_id:x.w.id,association:{workspace_id:'workspace_different'}}),/WORKSPACE_MISMATCH/);
  const denied=createNativeMediaBridge({...x,fetchImpl:async(url,init)=>JSON.parse(init.body).action==='catalog'
    ?Response.json({contract:'morpheus.native-media/v1',tools:[descriptor('execute_provider_job',true)]})
    :Response.json({error:'APPROVAL_REQUIRED'},{status:403})});
  await assert.rejects(denied.invoke(x.who,'morpheus_execute_provider_job',{project_id:x.p.id}),/APPROVAL_REQUIRED/);
});
test('SDK lists namespaced production tools and exposes canonical state to Navigator without hiding graph tools during outage',async()=>{
  const x=await fixture(),token=(await issueToken(x.store,{user_id:x.u.id})).access_token;
  const headers={authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token};
  const mk=fetchImpl=>createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl}});
  const bridge=mk(x.fetchImpl),r=(await bridge(headers,{id:1,method:'tools/list'})).body.result;
  assert.ok(r.tools.some(t=>t.name==='morpheus_plan_boards'));
  assert.ok(r.tools.some(t=>t.name==='story_atom_pregraph_start'));
  const contract=(await bridge(headers,{id:5,method:'tools/call',params:{name:'get_workflow_contract'}})).body.result.structuredContent;
  assert.equal(contract.media_operations.tool_name_map.plan_boards,'morpheus_plan_boards');
  assert.equal(contract.media_operations.tool_name_map.prepare_provider_job,undefined); // this fixture does not expose that operation
  assert.match(contract.media_operations.guidance,/Start a wave or job with story_atom_approval approve/);
  assert.equal(r.tools.find(t=>t.name==='get_project_state')._meta['openai/widgetAccessible'],true);
  const graph=(await bridge(headers,{id:2,method:'tools/call',params:{name:'open_workspace',arguments:{project_id:x.p.id}}})).body.result;
  assert.equal(graph._meta.graph.project.id,x.p.id);
  const state=(await bridge(headers,{id:4,method:'tools/call',params:{name:'get_project_state',arguments:{project_id:x.p.id}}})).body.result;
  assert.equal(state.structuredContent.workflow.stage,'waiting_for_source');
  const down=mk(async()=>{throw Error('offline');});
  const fallback=(await down(headers,{id:3,method:'tools/list'})).body.result.tools;
  assert.ok(fallback.some(t=>t.name==='story_atom_pregraph_start'));
  assert.ok(!fallback.some(t=>t.name==='morpheus_plan_boards'));
});

test('only explicit native follow-up tool names are translated; provider arguments stay native',async()=>{
  const x=await fixture();
  const bridge=createNativeMediaBridge({...x,fetchImpl:async(_url,init)=>{
    const p=JSON.parse(init.body);
    return Response.json(p.action==='catalog'?{contract:'morpheus.native-media/v1',tools:[descriptor('plan_boards')]}
      :{data:{project_id:x.p.id,provider_tool:'generate_image',next_action:{kind:'read',tool:'read_wave',arguments:{project_id:x.p.id,workspace_id:x.w.id}}},summary:'Read saved wave.'});
  }});
  const {result}=await bridge.invoke(x.who,'morpheus_plan_boards',{project_id:x.p.id,workspace_id:x.w.id});
  assert.equal(result.next_action.tool,'morpheus_read_wave');
  assert.equal(result.provider_tool,'generate_image');
});

test('lost or invalid native job response returns read-receipt continuation; never redispatches',async t=>{
 for(const failure of ['fetch','body','json','envelope'])await t.test(failure,async()=>{
  const x=await fixture(),token=(await issueToken(x.store,{user_id:x.u.id})).access_token,requests=[];
  const headers={authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token};
  const fetchImpl=async(url,init)=>{
    const p=JSON.parse(init.body||'{}');requests.push(p);
    if(p.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:[{...descriptor('execute_provider_job',true),outputSchema:{type:'object',properties:{state:{const:'accepted'}},required:['state'],additionalProperties:false}},descriptor('read_provider_job')]});
    if(failure==='fetch')throw Error('response lost after acceptance');
    if(failure==='body')return {ok:true,text:async()=>{throw Error('body reset after headers');}};
    if(failure==='json')return new Response('{broken',{status:200});
    return Response.json({unrecognized:'envelope'});
  };
  const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl}});
  const job_id='job_'+'c'.repeat(32);
  const result=(await bridge(headers,{id:1,method:'tools/call',params:{name:'morpheus_execute_provider_job',arguments:{project_id:x.p.id,job_id,expected_version:1}}})).body.result;
  assert.equal(result.isError,true);
  assert.equal(result.structuredContent.code,['fetch','body'].includes(failure)?'MORPHEUS_UNAVAILABLE':'INVALID_MEDIA_RESPONSE');
  assert.equal(result.structuredContent.outcome,'unknown');
  assert.equal(result.structuredContent.next_action.kind,'poll');
  assert.equal(result.structuredContent.next_action.tool,'morpheus_read_provider_job');
  assert.deepEqual(result.structuredContent.next_action.arguments,{project_id:x.p.id,job_id});
  assert.equal(requests.filter(r=>r.action==='call').length,1);
  assert.match(result.structuredContent.next_action.reason,/Do not redispatch/);
  assert.deepEqual(JSON.parse(result.content[0].text).next_action,result.structuredContent.next_action,'unknown outcome recovery stays model-visible even for strict-schema tools');
 });
});
test('connection receipt proves native catalog discovery separately from untested execution',async()=>{
  const x=await fixture(),token=(await issueToken(x.store,{user_id:x.u.id})).access_token;
  const headers={authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token};
  const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async(url,init)=>{
    if(url.endsWith('/internal/native_media'))return x.fetchImpl(url,init);
    return Response.json(url.endsWith('/internal/health')?{status:'ok'}:{media:[],links:[],previews:{}});
  }}});
  const result=(await bridge(headers,{id:1,method:'tools/call',params:{name:'get_connection_status',arguments:{project_id:x.p.id}}})).body.result.structuredContent;
  assert.equal(result.checks.native_media_catalog.status,'passed');
  assert.equal(result.checks.native_media_catalog.execution,'untested');
  assert.equal(result.checks.media_generation.status,'untested');
  assert.equal(result.workflow_verified,false);
});

test('strict native output schemas govern unchanged data; SDK approval guidance stays model-visible',async()=>{
  const x=await fixture(),token=(await issueToken(x.store,{user_id:x.u.id})).access_token;
  const headers={authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token};
  const outputSchema={type:'object',additionalProperties:false,
    properties:{project_id:{type:'string'},state:{const:'pending_approval'},summary:{const:'Native domain summary'},
      next_action:{$ref:'#/$defs/nativeAction'},approve:{$ref:'#/$defs/approval'}},
    required:['project_id','state','summary','next_action','approve'],
    $defs:{nativeAction:{type:'object',additionalProperties:false,properties:{kind:{const:'read'},tool:{const:'read_wave'}},required:['kind','tool']},
      approval:{type:'object',additionalProperties:false,properties:{project_id:{type:'string'},workspace_id:{type:'string'},wave_id:{type:'string'},manifest_hash:{type:'string'},expected_version:{type:'integer'}},required:['project_id','workspace_id','wave_id','manifest_hash','expected_version']}}};
  const nativeData={project_id:x.p.id,state:'pending_approval',summary:'Native domain summary',
    next_action:{kind:'read',tool:'read_wave'},approve:{project_id:x.p.id,workspace_id:x.w.id,wave_id:'wave_'+'d'.repeat(32),manifest_hash:'e'.repeat(64),expected_version:7}};
  const nativeTool={...descriptor('request_wave_approval',true),outputSchema};
  const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async(_url,init)=>{
    const p=JSON.parse(init.body);
    return Response.json(p.action==='catalog'?{contract:'morpheus.native-media/v1',tools:[nativeTool]}
      :{data:nativeData,summary:'SDK operation summary',meta:{preview:'widget-only'}});
  }}});
  const catalog=(await bridge(headers,{id:1,method:'tools/list'})).body.result;
  const advertised=catalog.tools.find(t=>t.name==='morpheus_request_wave_approval').outputSchema;
  assert.deepEqual(advertised,outputSchema); // Including native $refs and strictness, without schema rewriting.
  const result=(await bridge(headers,{id:2,method:'tools/call',params:{name:'morpheus_request_wave_approval',arguments:{project_id:x.p.id,workspace_id:x.w.id}}})).body.result;
  assert.equal(result.isError,undefined);
  assert.deepEqual(result.structuredContent,nativeData); // Native reserved fields are not clobbered by SDK fields.
  assert.deepEqual(Object.keys(result.structuredContent).sort(),outputSchema.required.slice().sort());
  for(const key of Object.keys(result.structuredContent))assert.ok(key in outputSchema.properties,'strict output contains no SDK-only field');
  assert.equal(result.structuredContent.next_action.tool,'read_wave');
  assert.equal(result.structuredContent.summary,'Native domain summary');
  const visible=JSON.parse(result.content[0].text);
  assert.deepEqual(visible.native_result,nativeData,'content-only hosts keep all native IDs and domain fields');
  const guide=visible.sdk_continuation;
  assert.equal(guide.summary,'SDK operation summary');
  assert.equal(guide.media_operation.exposed_tool,'morpheus_request_wave_approval');
  assert.equal(guide.next_action.kind,'start_wave');
  assert.equal(guide.next_action.tool,'story_atom_approval');
  assert.deepEqual(guide.next_action.arguments,{action:'approve',project_id:x.p.id,workspace_id:x.w.id,wave_id:nativeData.approve.wave_id});
  assert.deepEqual(guide.next_action.alternative_widget,{tool:'story_atom_approve',arguments:nativeData.approve});
  assert.deepEqual(result._meta,{preview:'widget-only'});
  assert.ok(!result._meta.sdk_continuation,'SDK guidance must not be UI-only');
});

test('chosen style attachment metadata and schema cross the SDK namespace with ownership and exact file payload',async()=>{
  const x=await fixture(),token=(await issueToken(x.store,{user_id:x.u.id})).access_token;
  const headers={authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token};
  const file={download_url:'https://files.oaiusercontent.com/chosen.png?capability=private',file_id:'chosen-file',mime_type:'image/png',file_name:'chosen.png'};
  const tool={...descriptor('import_style_reference',true),inputSchema:{type:'object',additionalProperties:false,properties:{
    project_id:{type:'string'},workspace_id:{type:'string'},file:{type:'object',additionalProperties:false,properties:{download_url:{type:'string'},file_id:{type:'string'},mime_type:{type:'string'},file_name:{type:'string'}},required:['download_url','file_id']},
    selected_by_person:{const:true},idempotency_key:{type:'string'}},required:['project_id','workspace_id','file','selected_by_person','idempotency_key']},
    _meta:{'openai/fileParams':['file']}};
  const calls=[];
  const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async(_url,init)=>{
    const body=JSON.parse(init.body);calls.push(body);
    return Response.json(body.action==='catalog'?{contract:'morpheus.native-media/v1',tools:[tool]}:{data:{project_id:x.p.id,workspace_id:x.w.id,media_id:'media_'+'1'.repeat(32),status:'ready',paid:false,linked:false,
      next_action:{kind:'link_media',tool:'link_node_media',arguments:{project_id:x.p.id,workspace_id:x.w.id,node:x.w.id,role:'style_ref',slot:'style_reference',media_id:'media_'+'1'.repeat(32),idempotency_key:'import-next-link'}}},summary:'Chosen image stored.'});
  }}});
  const listed=(await bridge(headers,{id:1,method:'tools/list'})).body.result.tools.find(t=>t.name==='morpheus_import_style_reference');
  assert.deepEqual(listed._meta['openai/fileParams'],['file']);
  assert.deepEqual(listed.inputSchema,tool.inputSchema);
  const args={project_id:x.p.id,workspace_id:x.w.id,file,selected_by_person:true,idempotency_key:'import-selected-style'};
  const result=(await bridge(headers,{id:2,method:'tools/call',params:{name:'morpheus_import_style_reference',arguments:args}})).body.result.structuredContent;
  assert.equal(result.next_action.tool,'morpheus_link_node_media');
  assert.equal(result.linked,false);assert.equal(result.paid,false);
  assert.deepEqual(calls.find(c=>c.action==='call').arguments,args);
  const before=calls.length;
  const denied=(await bridge(headers,{id:3,method:'tools/call',params:{name:'morpheus_import_style_reference',arguments:{...args,workspace_id:x.otherW.id}}})).body.result;
  assert.equal(denied.isError,true);assert.equal(calls.length,before);
});


test('connection diagnostics distinguish timeout and report bounded metadata without request data',async()=>{
  const x=await fixture();let time=1000,timeout=false;
  const bridge=createNativeMediaBridge({...x,now:()=>time,fetchImpl:async(...args)=>{
    time+=35;if(timeout)throw new DOMException('private diagnostic','TimeoutError');return x.fetchImpl(...args);
  }});
  await bridge.catalog(x.who);
  const read=bridge.status().last_request;
  assert.equal(read.outcome,'ok');assert.equal(read.duration_ms,35);assert.ok(read.response_bytes>0);
  timeout=true;
  // a timeout is named for what it is (Morpheus may still be working), never "unreachable"; planning gets minutes, not 20 s
  await assert.rejects(bridge.invoke(x.who,'morpheus_plan_boards',{project_id:x.p.id,workspace_id:x.w.id}),/MORPHEUS_TIMEOUT/);
  const failure=bridge.status().last_request;
  assert.equal(failure.outcome,'timeout');assert.equal(failure.operation,'plan_boards');assert.equal(failure.timeout_ms,300000);
  const wire=JSON.stringify(failure);
  for(const secret of [x.p.id,x.w.id,x.who.user_id,x.env.SERVICE_TOKEN,'private diagnostic'])assert.ok(!wire.includes(secret));
});
test('a Morpheus Wire 409 refusal passes its code, sentence and details (missing, item, checks) through unchanged',async()=>{
  const x=await fixture(),tool=descriptor('link_node_media',true);
  const sentence='Every row needs keep or redo. Missing: job_a, job_b.';
  let body={error:'review_incomplete',code:'review_incomplete',message:sentence,details:{missing:['job_a','job_b']}};
  const bridge=createNativeMediaBridge({...x,fetchImpl:async(_url,init)=>{
    const b=JSON.parse(init.body);
    if(b.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:[tool]});
    return Response.json(body,{status:409});
  }});
  await assert.rejects(bridge.invoke(x.who,'morpheus_link_node_media',{project_id:x.p.id,workspace_id:x.w.id}),e=>{
    assert.equal(e.code,'REVIEW_INCOMPLETE');
    assert.equal(e.detail.http_status,409);
    assert.equal(e.detail.reason,sentence);
    assert.equal(e.detail.message,sentence);
    assert.equal(e.detail.code,'review_incomplete');
    assert.deepEqual(e.detail.details,{missing:['job_a','job_b']});return true;
  });
  body={error:'not_keepable',code:'not_keepable',message:'job_c did not pass its checks (failed), so it can only be redone.',details:{item:'job_c',checks:'failed'}};
  await assert.rejects(bridge.invoke(x.who,'morpheus_link_node_media',{project_id:x.p.id,workspace_id:x.w.id}),e=>{
    assert.deepEqual(e.detail.details,{item:'job_c',checks:'failed'});return true;
  });
  // a refusal with no details carries none
  body={error:'wave_not_finished',message:'still running'};
  await assert.rejects(bridge.invoke(x.who,'morpheus_link_node_media',{project_id:x.p.id,workspace_id:x.w.id}),e=>{
    assert.equal('details' in e.detail,false);return true;
  });
});
test('a Morpheus Wire refusal keeps its code, reason, field and problems; a confirm step names its link call with the morpheus_ prefix',async()=>{
  const x=await fixture(),link=descriptor('link_node_media',true),gen=descriptor('generate_style_reference',true);
  let refusal={status:400,body:{error:'no_style_node',message:'no_style_node: the workspace has no media style',problems:['link the picture on the media style node']}};
  const bridge=createNativeMediaBridge({...x,fetchImpl:async(_url,init)=>{
    const b=JSON.parse(init.body);
    if(b.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:[link,gen]});
    if(b.name==='generate_style_reference')return Response.json({data:{project_id:b.arguments.project_id,media_id:'media_'+'a'.repeat(32),
      next_action:{kind:'show_then_confirm',instruction:'Ask the person.',link:{kind:'link_media',tool:'link_node_media',arguments:{node:b.arguments.workspace_id}}}}});
    return Response.json(refusal.body,{status:refusal.status});
  }});
  const made=await bridge.invoke(x.who,'morpheus_generate_style_reference',{project_id:x.p.id,workspace_id:x.w.id});
  assert.equal(made.result.next_action.link.tool,'morpheus_link_node_media');
  await assert.rejects(bridge.invoke(x.who,'morpheus_link_node_media',{project_id:x.p.id,workspace_id:x.w.id}),e=>{
    assert.equal(e.code,'NO_STYLE_NODE');
    assert.equal(e.detail.reason,'no_style_node: the workspace has no media style');
    assert.deepEqual(e.detail.problems,['link the picture on the media style node']);
    assert.equal(e.detail.http_status,400);return true;
  });
  // a malformed argument: the code is the token before ':', the field is named
  refusal={status:400,body:{error:'invalid_request: media_id Invalid',code:'invalid_request',message:'invalid_request: media_id Invalid',field:'media_id'}};
  await assert.rejects(bridge.invoke(x.who,'morpheus_link_node_media',{project_id:x.p.id,workspace_id:x.w.id}),e=>{
    assert.equal(e.code,'INVALID_REQUEST');assert.equal(e.detail.field,'media_id');return true;
  });
  // nothing usable sent: only then the generic code
  refusal={status:400,body:{error:'Operation failed; retry or reconnect.'}};
  await assert.rejects(bridge.invoke(x.who,'morpheus_link_node_media',{project_id:x.p.id,workspace_id:x.w.id}),e=>{
    assert.equal(e.code,'MORPHEUS_OPERATION_FAILED');return true;
  });
});
test('image and link blocks from Morpheus Wire reach the client after the text block, unchanged, with and without an output schema',async()=>{
  const x=await fixture(),token=(await issueToken(x.store,{user_id:x.u.id})).access_token;
  const headers={authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token};
  const image={type:'image',data:'iVBORw0KGgo=',mimeType:'image/png'},link={type:'resource_link',uri:'https://example.test/board.png',name:'director_board'};
  const nativeData={project_id:x.p.id,state:'ready',boards:[{slot:'director_board',role:'board'}]};
  const call=async tool=>{
    const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async(_url,init)=>{
      const p=JSON.parse(init.body);
      return Response.json(p.action==='catalog'?{contract:'morpheus.native-media/v1',tools:[tool]}
        :{data:nativeData,summary:'Boards ready',content:[{type:'text',text:'dropped: text is data/summary'},image,{type:'bogus',x:1},{type:'image',data:5},link]});
    }}});
    return (await bridge(headers,{id:1,method:'tools/call',params:{name:'morpheus_plan_boards',arguments:{project_id:x.p.id}}})).body.result;
  };
  const plain=await call(descriptor('plan_boards'));
  assert.equal(plain.content[0].type,'text');
  assert.deepEqual(plain.content.slice(1),[image,link]);
  assert.equal(plain.structuredContent.boards[0].slot,'director_board','boards are not filtered');
  const schema=await call({...descriptor('plan_boards'),outputSchema:{type:'object'}});
  assert.deepEqual(schema.content.slice(1),[image,link]);
  assert.deepEqual(schema.structuredContent,nativeData);
  const explore=createNativeMediaBridge({...x,fetchImpl:async(_url,init)=>{
    const p=JSON.parse(init.body);
    return Response.json(p.action==='catalog'?{contract:'morpheus.native-media/v1',tools:[descriptor('explore_image',true)]}
      :{data:{project_id:x.p.id,media_id:'media_'+'9'.repeat(32)},summary:'Exploration image ready',content:[image,{type:'resource_link',uri:'https://storage.example/explore.png',name:'media_'+'9'.repeat(32),title:'Explore image',mimeType:'image/png'}]});
  }});
  const expOut=await explore.invoke(x.who,'morpheus_explore_image',{project_id:x.p.id});
  assert.equal(expOut.result.display.markdown,'![Explore image](https://storage.example/explore.png)');
  assert.equal(expOut.result.display.link_markdown,'[Open Explore image](https://storage.example/explore.png)');
  const img2={type:'image',data:'c2Vjb25k',mimeType:'image/webp'};
  const review=createNativeMediaBridge({...x,fetchImpl:async(_url,init)=>{
    const p=JSON.parse(init.body);
    return Response.json(p.action==='catalog'?{contract:'morpheus.native-media/v1',tools:[descriptor('review_results')]}
      :{data:{project_id:x.p.id,rows:[{item:'job_1',node:'marcus_cole',preview:{media_id:'media_'+'1'.repeat(32)}},{item:'job_2',node:'bus_depot',preview:{media_id:'media_'+'2'.repeat(32)}}]},
        summary:'Review wave',content:[image,img2],deliveries:[
          {media_id:'media_'+'1'.repeat(32),mime_type:'image/png',label:'icon',url:'https://storage.example/marcus.png'},
          {media_id:'media_'+'2'.repeat(32),mime_type:'image/png',label:'icon',url:'https://storage.example/depot.png'}]});
  }});
  const revOut=await review.invoke(x.who,'morpheus_review_results',{project_id:x.p.id});
  assert.equal(revOut.result._meta['morpheus/media_delivery'].items.length,2);
  assert.equal(revOut.result._meta['morpheus/media_delivery'].items[0].label,'marcus_cole');
  assert.equal(revOut.result._meta['morpheus/media_delivery'].items[0].url,'https://storage.example/marcus.png');
  assert.equal(revOut.result._meta['morpheus/media_delivery'].items[1].label,'bus_depot');
  assert.match(revOut.result.display.link_markdown,/\[Open marcus_cole\]\(https:\/\/storage\.example\/marcus\.png\)/);
});

test('planning calls get minutes, quick reads keep a short wait (generate_all timed out at 20 s on a feature script)', async () => {
  const { mediaTimeoutMs } = await import('../../service/sdk/native-media.mjs');
  assert.equal(mediaTimeoutMs({ action: 'call', name: 'generate_all' }), 300000);
  assert.equal(mediaTimeoutMs({ action: 'call', name: 'plan_boards' }), 300000);
  assert.equal(mediaTimeoutMs({ action: 'call', name: 'request_wave_approval' }), 300000);
  assert.equal(mediaTimeoutMs({ action: 'call', name: 'read_wave' }), 20000);
  assert.equal(mediaTimeoutMs({ action: 'call', name: 'import_audio' }), 45000);
  assert.equal(mediaTimeoutMs({ action: 'catalog' }), 5000);
});

// The media stages say "read it with get_skill": an outside agent does that with the unprefixed get_skill tool this bridge offers
// (skill="morpheus_<name>" or "morpheus:list"), which reaches Morpheus Wire's own get_skill.
test('get_skill reads a Morpheus Wire skill for an outside agent: morpheus_<name> and morpheus:list',async()=>{
  const x=await fixture(),sent=[];
  const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async(_url,init)=>{
    const body=JSON.parse(init.body);
    if(body.action==='catalog')return Response.json({contract:'morpheus.native-media/v1',tools:[{...descriptor('get_skill'),inputSchema:{type:'object',properties:{name:{type:'string'},offset:{type:'integer'},length:{type:'integer'}}}}]}); // as Morpheus serves it: no project
    sent.push(body);
    return Response.json({data:{name:body.arguments.name??null,text:'MEDIA STYLE steps'},summary:'skill'});
  }}});
  const token=(await issueToken(x.store,{user_id:x.u.id,scopes:all})).access_token;
  const call=(id,skill)=>bridge({authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token},{id,method:'tools/call',params:{name:'get_skill',arguments:{skill}}});
  const listed=(await bridge({authorization:'Bearer '+x.env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token},{id:0,method:'tools/list'})).body.result.tools;
  assert.ok(listed.some(t=>t.name==='get_skill'),'get_skill is offered');
  assert.ok(!listed.some(t=>t.name==='morpheus_get_skill'),'one name for it, not two');
  const one=(await call(1,'morpheus_media_style')).body.result;
  assert.equal(one.isError,undefined,JSON.stringify(one.content));
  assert.deepEqual([sent[0].name,sent[0].arguments],['get_skill',{name:'morpheus_media_style'}]);
  await call(2,'morpheus:list');
  assert.deepEqual([sent[1].name,sent[1].arguments],['get_skill',{}]);
});
