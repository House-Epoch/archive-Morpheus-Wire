import { ownedProject } from '../sa/projects.mjs';
import { getWorkspace } from '../sa/workspaces.mjs';
import { readStoryMap } from '../sa/reads.mjs';
import { linkToken } from '../sa/dev-link.mjs';

// The separate Morpheus service owns every schema, price, job and provider call.
// This adapter is only a typed namespace and verified-identity handoff.
export const NATIVE_MEDIA_NAMES = Object.freeze([
  "get_agent_policy",
  "get_skill",
  "get_workflow_contract",
  "get_stage_doctrine",
  "list_workflow_instructions",
  "read_workflow_instruction",
  "list_media_providers",
  "list_media",
  "list_node_media",
  "get_media_delivery",
  "link_node_media",
  "unlink_node_media",
  "prepare_wave_item",
  "retry_failed_image_job",
  "link_stored_result",
  "delete_project_media",
  "reserve_media_upload",
  "finalize_media_upload",
  "import_style_reference",
  "import_exploration_image",
  "import_audio",
  "get_workspace_audio",
  "set_master_audio",
  "set_clip_audio",
  "start_assembly",
  "read_assembly",
  "list_provider_tools",
  "get_provider_tool_schema",
  "prepare_provider_job",
  "read_provider_job",
  "execute_provider_job",
  "collect_provider_job",
  "cancel_provider_job",
  "recover_provider_job",
  "get_execution_updates",
  "request_wave_approval",
  "read_wave",
  "plan_boards",
  "plan_trailer",
  "import_workspace_media",
  "compose_board_sheets",
  "compose_director_board",
  "prepare_style_transfer",
  "generate_style_reference",
  "generate_all",
  "request_image_edit",
  "send_graph_note",
  "assemble_workspace",
  "export_comic_bundle",
  "plan_timeline_edit",
  "render_timeline_edit",
  "review_results",
  "submit_review",
  "approve_storyboard",
  "compose_style_sheet",
  "explore_image",
  "custom_world",
  "custom_scene"
]);
// Accuracy notes appended to the native description for tools whose use depends on this SDK's flow. Text only.
export const NATIVE_NOTES=Object.freeze({
  get_media_delivery:' Delivers a saved image or video clip: the MCP App view renders the contained picture or video player inline, and display.link_markdown provides the plain clickable link (use display.link_markdown on Claude and for all videos; use display.markdown on ChatGPT for images; never wrap URLs in <...>).',
  generate_style_reference:' Makes the style reference picture from the confirmed story; show it to the person (on ChatGPT use display.markdown; on Claude use display.link_markdown since the MCP App view renders the picture) and link it as the media_style node role style_ref only after the person confirms. No provider argument is needed: native routes are the default.',
  generate_all:' One call that plans the whole production with a single frozen price and returns a wave handle. Approve that wave_id through story_atom_approval (present then confirm, or approve when the person delegated it in chat). No provider argument is needed.',
  prepare_provider_job:' The provider argument is optional: leave it out and the native route is used (Seedance for clips). Name a provider only when the person asks for one.',
  custom_world:' Optional: regular runs build worlds on their own. Send the newest session back with each reply; the image blocks are the pictures to check.',
  custom_scene:' Optional: regular runs stage scenes on their own. Send the newest session back with each reply; the image blocks are the snapshots to check.',
  explore_image:' Makes one exploration picture from words on the service image route (no host upload, free to the person) and returns a media id. Show it to the person (display.markdown on ChatGPT, display.link_markdown on Claude); the one the person picks goes to morpheus_import_exploration_image or morpheus_link_node_media.',
  approve_storyboard:' Records the approval of one storyboard board once every frame of it is kept in review; spends nothing, and the clip of that board can then start.',
  review_results:' Lists generated pictures and results for per-item review. On ChatGPT include display.markdown in your reply; on Claude include display.link_markdown while the MCP App view renders the media.',
  submit_review:' Per-item decision on a reference image or result: keep (approve) or redo, with a note giving the reason. Text only; one decision per item.',
});
const allow=new Set(NATIVE_MEDIA_NAMES);
const PREFIX='morpheus_';
export const APPROVAL_RECOVERY_GUIDANCE='After uncertain delivery, read status with the same presentation_id. Only when current status returns retry_allowed:true after a definitive unused-grant rejection may retry_delivery forward the unchanged saved decision again. Ambiguous delivery and consumed grants cannot be retried; retry_delivery never records new person evidence or submits provider work.';
const NAMESPACE_GUIDANCE='Native Morpheus skills use native names. In this SDK call the matching morpheus_<native_name> tool from the catalog; keep provider tool names inside arguments unchanged. Approval preview is story_atom_approve (text only: it returns the items and the price). Saved waves support story_atom_approval present/confirm/status/retry_delivery, and approve in one call when the person delegated approval in the chat (delegated_in_chat:true). Use present/confirm for explicit contextual person chat/voice yes/no; a preview or blanket permission grants no approval. '+APPROVAL_RECOVERY_GUIDANCE;
// Non-text MCP content blocks Morpheus Wire returns beside its data (pictures, links) cross unchanged; text stays in data/summary.
const PASS_BLOCKS=new Set(['image','resource_link','resource']);
const blocksOf=content=>Array.isArray(content)?content.filter(b=>b&&typeof b==='object'&&PASS_BLOCKS.has(b.type)&&(b.type!=='image'||(typeof b.data==='string'&&typeof b.mimeType==='string'))):[];
const cleanUrl=url=>String(url||'').replace(/[<>\r\n()]/g,encodeURIComponent);
const cleanLabel=label=>String(label||'Media').replace(/[\[\]\r\n]/g,' ').trim()||'Media';
const toTrailerTp=(t,fb=null)=>{const id=t?.time_point??t?.id??fb?.id,loc=t?.location??t?.place??fb?.place??fb?.location??null,parentLoc=t?.parent_location??fb?.parent_location??null,verbatim=String(t?.verbatim??t?.source??t?.clean_text??t?.text??fb?.clean_text??fb?.text??'').slice(0,2000),action=String(t?.action??t?.resolved_action??fb?.resolved_action??fb?.action??verbatim).slice(0,2000),rawD=Array.isArray(t?.dialogue)&&t.dialogue.length?t.dialogue:(Array.isArray(fb?.dialogue)?fb.dialogue:[]),dialogue=rawD.map(d=>typeof d==='string'?{line:d}:d).filter(d=>d&&typeof d.line==='string'&&d.line.trim()).slice(0,20).map(d=>({...(typeof(d.speaker_name||d.speaker)==='string'&&(d.speaker_name||d.speaker).trim()?{speaker:String(d.speaker_name||d.speaker).trim().slice(0,160)}:{}),line:d.line.trim().slice(0,1000)})),rawC=Array.isArray(t?.cast)&&t.cast.length?t.cast:(Array.isArray(fb?.cast)?fb.cast:[]),cast=rawC.filter(c=>typeof c==='string'&&c).slice(0,30);return{...(id?{time_point:id}:{}),location:loc,...(parentLoc?{parent_location:parentLoc}:{}),...(verbatim?{verbatim}:{}),...(action?{action}:{}),...(dialogue.length?{dialogue}:{}),...(cast.length?{cast}:{})};};
const DISPLAY_INSTRUCTION='Lead with a plain clickable link (display.link_markdown) on Claude and for all video clips; on ChatGPT include display.markdown for images. The MCP App view renders the contained image or video player inline. Never wrap URLs in <...>.';
const MAX_RESPONSE_BYTES=16*1024*1024;   // inline image blocks are base64 in the same JSON body
const fail=code=>{throw Object.assign(Error(code),{code});};
// How long the bridge waits for Morpheus Wire. Planning, composing and approval-request calls do real work (generate_all plans a
// whole production: every cast member, place and board, and its price), so they get minutes; quick reads keep a short wait.
// A wait that runs out is MORPHEUS_TIMEOUT: Morpheus may still be working, so the caller reads the saved outcome before retrying.
export const LONG_MEDIA_OPS=Object.freeze(new Set(['generate_all','plan_boards','plan_trailer','compose_board_sheets','compose_director_board','compose_style_sheet',
  'prepare_style_transfer','generate_style_reference','request_wave_approval','prepare_wave_item','prepare_provider_job','explore_image','custom_world','custom_scene','assemble_workspace','export_comic_bundle','render_timeline_edit']));
export const mediaTimeoutMs=body=>body?.action==='catalog'?5000:body?.name==='import_audio'?45000:LONG_MEDIA_OPS.has(body?.name)?300000:20000;
const scopesOf=who=>Array.isArray(who.scopes)?who.scopes:[];
const permitted=(t,who)=>(t.securitySchemes||[]).filter(s=>s.type==='oauth2').every(s=>(s.scopes||[]).every(x=>scopesOf(who).includes(x)));
export function createNativeMediaBridge({store,env,fetchImpl=fetch,now=Date.now}){
  const base=env.MW_INTERNAL_URL?.replace(/\/+$/,'');
  // SERVICE_TOKEN, or in a local dev-mode run the dev internal token (sa/dev-link.mjs).
  const mwToken=linkToken(env);
  const configured=Boolean(base&&mwToken),cache=new Map();
  const assemblyResume=(native,args)=>native==='start_assembly'&&typeof args.project_id==='string'&&typeof args.workspace_id==='string'&&typeof args.idempotency_key==='string'
    ?{project_id:args.project_id,workspace_id:args.workspace_id,operation:native,outcome:'unknown',
      next_action:{kind:'poll',tool:PREFIX+'read_assembly',arguments:{project_id:args.project_id,workspace_id:args.workspace_id,idempotency_key:args.idempotency_key},
        reason:'Read the saved assembly receipt before retrying. A lost response does not mean the render failed.'}}:null;
  let health={configured,status:configured?'undiscovered':'not_configured'},lastRequest=null;
  // A lost connection is retried once, and only for a read. A write may have landed, so it is reported and never repeated.
  async function request(who,body,{read=false}={}){
    if(!configured)fail('MORPHEUS_NOT_CONFIGURED');
    const started=now(),timeout_ms=mediaTimeoutMs(body);
    const metric={operation:body.action==='catalog'?'catalog':body.name,timeout_ms,outcome:'error',response_bytes:0,http_status:null};
    try{
    let r;
    const send=()=>fetchImpl(base+'/internal/native_media',{method:'POST',redirect:'error',signal:AbortSignal.timeout(timeout_ms),
      headers:{authorization:'Bearer '+mwToken,'x-user-id':who.user_id,'content-type':'application/json'},
      body:JSON.stringify({...body,scopes:scopesOf(who)})});
    const timedOut=error=>['TimeoutError','AbortError'].includes(error?.name);
    try{
      try{r=await send();}
      catch(error){if(timedOut(error)||!(read||body.action==='catalog'))throw error;r=await send();}
    }
    catch(error){metric.outcome=timedOut(error)?'timeout':'transport_error';fail(metric.outcome==='timeout'?'MORPHEUS_TIMEOUT':'MORPHEUS_UNAVAILABLE');}
    metric.http_status=r.status;
    let raw;
    try{raw=await r.text();}catch{fail('MORPHEUS_UNAVAILABLE');}
    metric.response_bytes=Buffer.byteLength(raw);
    if(raw.length>MAX_RESPONSE_BYTES)fail('INVALID_MEDIA_RESPONSE');
    let data;try{data=JSON.parse(raw);}catch{fail('INVALID_MEDIA_RESPONSE');}
    if(!r.ok){
      // Morpheus Wire's refusal reason is passed on: its code (the token before any ':'), a plain message, the field at fault and
      // the problems it named. Only the generic fallback code is used when it sent nothing usable.
      const text=typeof data.error==='string'?data.error:'';
      const token=/^([a-z][a-z0-9_]{0,79})(?::|$)/i.exec(text)?.[1];
      const code=token?token.toUpperCase():'MORPHEUS_OPERATION_FAILED';
      const clip=(v,n)=>typeof v==='string'?v.replace(/[\u0000-\u001f]/g,' ').slice(0,n):null;
      const message=clip(data.message,400)||clip(text,400)||null;
      const field=clip(data.field,120);
      const problems=Array.isArray(data.problems)?data.problems.map(x=>clip(x,240)).filter(Boolean).slice(0,5):[];
      // Media's structured refusal details (for example missing, item, checks, route) go through unchanged so the connector can show them;
      // only a non-object or an oversized value is dropped.
      const details=data.details&&typeof data.details==='object'&&!Array.isArray(data.details)&&JSON.stringify(data.details).length<=4000?data.details:null;
      const mediaCode=clip(data.code,80);
      throw Object.assign(Error(code),{code,http_status:r.status,detail:{...(message?{reason:message}:{}),...(mediaCode?{code:mediaCode}:{}),...(message?{message}:{}),...(field?{field}:{}),...(problems.length?{problems}:{}),...(details?{details}:{}),http_status:r.status}});
    }
    metric.outcome='ok';return data;
    }finally{
      // Process-local diagnostics only: never retain arguments, identities, URLs or tokens.
      lastRequest={...metric,duration_ms:Math.max(0,now()-started),finished_at:new Date(now()).toISOString()};
    }
  }
  async function catalog(who){
    if(!configured)return [];
    const key=who.user_id+'|'+[...scopesOf(who)].sort().join(','),hit=cache.get(key);
    if(hit&&hit.until>now())return hit.tools;
    try{
      const data=await request(who,{action:'catalog'});
      if(data.contract!=='morpheus.native-media/v1'||!Array.isArray(data.tools))fail('INVALID_MEDIA_RESPONSE');
      const tools=data.tools.filter(t=>allow.has(t.name)&&t.inputSchema?.type==='object'&&Array.isArray(t.securitySchemes)&&permitted(t,who)).map(t=>({
        ...t,name:PREFIX+t.name,title:'Morpheus: '+(t.title||t.name),
        description:t.description+(NATIVE_NOTES[t.name]||'')+' Executed by the separate Morpheus Wire service; Story Atom remains the graph authority. Native skill tool names use the morpheus_ prefix in this SDK.',
      }));
      if(cache.size>=256)cache.delete(cache.keys().next().value);
      cache.set(key,{tools,until:now()+30000});
      health={configured:true,status:'available',tools:tools.length,contract:data.contract};
      return tools;
    }catch(e){health={configured:true,status:'unavailable',code:e.code||'MORPHEUS_UNAVAILABLE'};throw e;}
  }
  async function invoke(who,name,args){
    if(!name.startsWith(PREFIX)||!allow.has(name.slice(PREFIX.length)))fail('RETIRED_OR_UNKNOWN_TOOL');
    const tool=(await catalog(who)).find(t=>t.name===name);
    if(!tool)fail('FORBIDDEN_SCOPE');
    if(!permitted(tool,who))fail('FORBIDDEN_SCOPE');
    if(tool.inputSchema.properties?.project_id){
      if(typeof args.project_id!=='string')fail('PROJECT_ID_REQUIRED');
      await ownedProject(store,who.user_id,args.project_id,{allowDeleting:name===PREFIX+'delete_project_media'});
      const ws=[args.workspace_id,args.association?.workspace_id].filter(Boolean);
      if(new Set(ws).size>1)fail('WORKSPACE_MISMATCH');
      for(const id of new Set(ws))await getWorkspace(store,args.project_id,id);
    }
    const native=name.slice(PREFIX.length);
    let out;
    try{
      let callArgs=args;
      if(native==='plan_trailer'&&typeof args.project_id==='string'){
        const map=await readStoryMap(store,args.project_id,{include_details:true}).catch(()=>null);
        if(Array.isArray(map?.time_points)&&map.time_points.length){
          const byId=new Map(map.time_points.map(t=>[t.id,t]));
          const callerTps=Array.isArray(args.time_points)&&args.time_points.length?args.time_points:null;
          const maxTps=Number(tool.inputSchema?.properties?.time_points?.maxItems)||5000;
          const hydratedTps=(callerTps?callerTps.map(t=>typeof t==='string'?toTrailerTp(null,byId.get(t)||{id:t}):toTrailerTp(t,byId.get(t?.time_point??t?.id))):map.time_points.map(t=>toTrailerTp(t))).slice(0,maxTps);
          const hasSpoilerProp=Boolean(tool.inputSchema?.properties?.spoiler_line);
          const hasLateProp=Boolean(tool.inputSchema?.properties?.allow_late_story);
          const autoNodes=!Array.isArray(args.nodes)||!args.nodes.length?[...(Array.isArray(map.location_roster)?map.location_roster.map(l=>({id:l.id,kind:'locations',name:l.name})):[]),...(Array.isArray(map.cast_roster)?map.cast_roster.map(c=>({id:c.id,kind:'characters',name:c.name})):[])].slice(0,5000):args.nodes;
          callArgs={...args,time_points:hydratedTps,...(autoNodes?.length?{nodes:autoNodes}:{}),...(hasSpoilerProp&&args.spoiler_line===undefined&&map.spoiler_line?.before_time_point?{spoiler_line:map.spoiler_line.before_time_point}:{}),...(hasLateProp&&args.allow_late_story===undefined?{allow_late_story:Boolean(callerTps)}:{})};
        }
      }
      out=await request(who,{action:'call',name:native,arguments:callArgs},{read:Boolean(tool.annotations?.readOnlyHint)});
    }
    catch(e){
      // A lost response says nothing about whether an approved job was accepted.
      // Read its durable receipt; never suggest repeating a submission.
      if(['MORPHEUS_UNAVAILABLE','MORPHEUS_TIMEOUT','INVALID_MEDIA_RESPONSE','MORPHEUS_OPERATION_FAILED'].includes(e.code)&&typeof args.project_id==='string'&&/^job_[a-f0-9]{32}$/.test(args.job_id||'')){
        e.media_resume={project_id:args.project_id,job_id:args.job_id,operation:native,outcome:'unknown',
          next_action:{kind:'poll',tool:PREFIX+'read_provider_job',arguments:{project_id:args.project_id,job_id:args.job_id},
            reason:'Read the saved job receipt. Do not redispatch or infer that the provider failed.'}};
      }
      if(!e.media_resume&&['MORPHEUS_UNAVAILABLE','MORPHEUS_TIMEOUT','INVALID_MEDIA_RESPONSE','MORPHEUS_OPERATION_FAILED'].includes(e.code))e.media_resume=assemblyResume(native,args);
      throw e;
    }
    if(!out||typeof out!=='object'||!out.data||typeof out.data!=='object'){
      const e=Object.assign(Error('INVALID_MEDIA_RESPONSE'),{code:'INVALID_MEDIA_RESPONSE'});
      if(typeof args.project_id==='string'&&/^job_[a-f0-9]{32}$/.test(args.job_id||''))e.media_resume={project_id:args.project_id,job_id:args.job_id,operation:native,outcome:'unknown',
        next_action:{kind:'poll',tool:PREFIX+'read_provider_job',arguments:{project_id:args.project_id,job_id:args.job_id},reason:'Read the saved job receipt. Do not redispatch or infer that the provider failed.'}};
      if(!e.media_resume)e.media_resume=assemblyResume(native,args);
      throw e;
    }
    const result={...out.data,summary:out.summary||'',media_operation:{authority:'morpheus_wire',native_tool:native,exposed_tool:name,namespace:PREFIX,guidance:NAMESPACE_GUIDANCE},...(native==='get_skill'?{sdk_tool_prefix_note:'On this Story Atom MCP connection, call Morpheus Wire tools with the morpheus_ prefix (for example morpheus_request_wave_approval, morpheus_generate_all, morpheus_custom_world, morpheus_custom_scene, morpheus_submit_review, morpheus_approve_storyboard).'}:{}),...(out.meta?{_meta:out.meta}:{})};
    const blocks=blocksOf(out.content),images=blocks.filter(b=>b.type==='image');
    const embeddedVideo=blocks.find(b=>b.type==='resource'&&/^video\//.test(b.resource?.mimeType||'')&&typeof b.resource?.blob==='string');
    const deliveries=Array.isArray(out.deliveries)?out.deliveries:[];
    // agent: Roxy. Tool image/video blocks can be hidden or rejected in host activity; provide a sized widget payload and plain-link-first reply embed.
    if(native==='get_media_delivery' && /^(image|video)\//.test(out.data.mime_type||'') && typeof out.data.url==='string' && out.data.url.startsWith('https://')) {
      const preview=images[0],u=cleanUrl(out.data.url),isVideo=/^video\//.test(out.data.mime_type||'');
      result._meta={...result._meta,'morpheus/media_delivery':{url:out.data.url,mime_type:out.data.mime_type,...(preview?{preview}:{}),...(embeddedVideo?{video_data:embeddedVideo.resource.blob}:{})}};
      result.display={
        link_markdown:isVideo?'[Open saved project video (MP4)]('+u+')':'[Open saved project image]('+u+')',
        markdown:isVideo?'[Open saved project video (MP4)]('+u+')':'![Saved project image]('+u+')',
        instruction:DISPLAY_INSTRUCTION,
      };
    } else if(!result.display && (['generate_style_reference','explore_image','compose_director_board','compose_board_sheets','compose_style_sheet','read_wave','review_results','read_provider_job','collect_provider_job','read_assembly','list_media','list_node_media','link_node_media'].includes(native)||images.length||deliveries.length)) {
      const labelByMediaId=new Map();
      const previewRows=Array.isArray(out.data.rows)?out.data.rows.filter(r=>r?.preview?.media_id||r?.preview?.url):[];
      for(const r of previewRows){
        if(r.preview?.media_id)labelByMediaId.set(r.preview.media_id,(r.node||r.item||'Item')+(r.role?' · '+r.role:''));
      }
      const links=blocks.filter(b=>b.type==='resource_link'&&typeof b.uri==='string'&&b.uri.startsWith('https://'));
      const rowUrls=previewRows.filter(r=>typeof r?.preview?.url==='string'&&r.preview.url.startsWith('https://')).map(r=>({label:r.item||r.role||'Review item',url:r.preview.url,mime_type:r.preview.mime_type}));
      const seen=new Set(),urls=[];
      for(const item of [
        ...deliveries.filter(d=>typeof d?.url==='string'&&d.url.startsWith('https://')).map(d=>({label:labelByMediaId.get(d.media_id)||d.label||out.data.role||'Generated media',url:d.url,mime_type:d.mime_type})),
        ...(typeof out.data.url==='string'&&out.data.url.startsWith('https://')?[{label:out.data.role||'Generated media',url:out.data.url,mime_type:out.data.mime_type}]:[]),
        ...links.map(b=>({label:b.title||b.name||'Generated media',url:b.uri,mime_type:b.mimeType})),
        ...rowUrls,
      ]){
        if(!seen.has(item.url)){seen.add(item.url);urls.push(item);}
      }
      const count=Math.max(urls.length,images.length);
      const items=count?Array.from({length:count},(_,i)=>({
        label:cleanLabel(urls[i]?.label||(previewRows[i]?((previewRows[i].node||previewRows[i].item||'Item')+(previewRows[i].role?' · '+previewRows[i].role:'')):null)||deliveries[i]?.label||out.data.rows?.[i]?.item||out.data.role||('Image '+(i+1))),
        ...(urls[i]?.url?{url:urls[i].url}:{}),
        ...(urls[i]?.mime_type||deliveries[i]?.mime_type?{mime_type:urls[i]?.mime_type||deliveries[i]?.mime_type}:{}),
        ...(images[i]?{preview:images[i]}:{}),
      })):[];
      if(items.length){
        const preview=images[0],mime=out.data.mime_type||items[0]?.mime_type||links[0]?.mimeType||preview?.mimeType||'image/webp';
        result._meta={...result._meta,'morpheus/media_delivery':{...(items[0]?.url?{url:items[0].url}:{}),label:items[0].label,mime_type:mime,...(preview?{preview}:{}),...(embeddedVideo?{video_data:embeddedVideo.resource.blob}:{}),...(items.length>1?{items}:{})}};
      }
      if(urls.length){
        result.display={
          link_markdown:urls.map(u=>'[Open '+cleanLabel(u.label)+']('+cleanUrl(u.url)+')').join(' · '),
          markdown:urls.map(u=>/^video\//.test(u.mime_type||'')?'[Open '+cleanLabel(u.label)+']('+cleanUrl(u.url)+')':'!['+cleanLabel(u.label)+']('+cleanUrl(u.url)+')').join('\n\n'),
          instruction:DISPLAY_INSTRUCTION,
        };
      }
    }
    // Only genuine native approval bindings produce an approval-preview action.
    // The preview does not press APPROVE and cannot spend credits.
    if(out.data.next_action&&typeof out.data.next_action==='object'){
      const next={...out.data.next_action};
      if(allow.has(next.tool))next.tool=PREFIX+next.tool;
      // A confirm step carries the call to make after it (generate_style_reference -> link): named in this SDK's tool names too.
      if(next.link&&typeof next.link==='object'&&allow.has(next.link.tool))next.link={...next.link,tool:PREFIX+next.link.tool};
      result.next_action=next;
    }
    if(out.data.approve){
      const b=out.data.approve;
      result.next_action=b.wave_id?{kind:'await_approval',tool:'story_atom_approval',arguments:{action:'present',project_id:b.project_id,workspace_id:b.workspace_id,wave_id:b.wave_id},
        reason:'Present the canonical estimate, then wait for the person’s explicit contextual yes/no. Preview alone does not approve.',
        alternative_widget:{tool:'story_atom_approve',arguments:b}}
        :{kind:'await_approval',tool:'story_atom_approve',arguments:b};
    }
    return {result,tool,nativeData:out.data,blocks};
  }
  return {catalog,invoke,status:()=>({...health,...(lastRequest?{last_request:{...lastRequest}}:{})}),contract:()=>({authority:'morpheus_wire',namespace:PREFIX,guidance:NAMESPACE_GUIDANCE,tool_name_map:Object.fromEntries(NATIVE_MEDIA_NAMES.map(name=>[name,PREFIX+name])),...health})};
}
