import { itemName } from '../sa/approval-confirmation.mjs';
import {createGraphStream,streamTicket} from './graph-stream.mjs';
import {MEDIA_URI,MEDIA_HTML} from './media-widget.mjs';
import {bootstrapUI} from './ui-bootstrap.mjs';
import {createNativeMediaBridge,APPROVAL_RECOVERY_GUIDANCE} from './native-media.mjs';
import {decorateGraphMedia, decorateCastIdentities, applyAspectRatio, previewUrlOk} from './graph-media.mjs';
import {projectPicker} from './project-picker.mjs';
import { randomUUID, createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { TOOLS, callTool, SKILL, hostTools, HOST_HIDDEN } from '../sa/tools.mjs';
import { bearerOf, verifyToken, SCOPES } from '../sa/auth.mjs';
import { serviceTokenMatches } from '../sa/internal.mjs';
import { linkToken } from '../sa/dev-link.mjs';
import { ownedProject, publicizeProjectReferences } from '../sa/projects.mjs';
import { overview } from '../sa/reads.mjs';
import { currentJob } from '../sa/pass.mjs';
import { getWorkspace } from '../sa/workspaces.mjs';
import { TICKET_TTL_MS,readTicket } from '../sa/presses.mjs';
import {frameReviewState} from '../sa/widgets.mjs';
import { CONTRACT, build } from './contract.mjs';
import { createHostInstructions } from './host-instructions.mjs';
import { completeAnnotations } from '../sa/annotations.mjs';
// studio-operations reverse proxy removed: Story Atom and Morpheus Wire are the sole MCP authorities.

const read = { readOnlyHint: true, destructiveHint: false, openWorldHint: false };
const obj = (properties = {}, required = []) => ({ type:'object', properties, required, additionalProperties:false });
const project = { type:'string', description:'The opaque Story Atom project id.' };
const aliases = [
  {name:'get_frame_review_state',description:'Widget-only read of the exact frame review and private clean previews.',inputSchema:obj({ticket:{type:'string'}},['ticket']),
    _meta:{ui:{visibility:['app']},'openai/visibility':'private','openai/widgetAccessible':true}},
  {name:'get_approval_state',description:'Widget-only read of the saved approval manifest and current state.',
    inputSchema:obj({project_id:project,workspace_id:{type:'string'},wave_id:{type:'string'},job_id:{type:'string'}},['project_id','workspace_id']),
    _meta:{ui:{visibility:['app']},'openai/visibility':'private','openai/widgetAccessible':true}},
  {name:'list_media',description:'List clean media for the owned Story Atom project.',inputSchema:obj({project_id:project},['project_id'])},
  {name:'list_node_media',description:'List current clean media linked to a node in the owned project.',inputSchema:obj({project_id:project,node:{type:'string'},cid:{type:'string'}},['project_id'])},
  {name:'get_media_delivery',description:'Deliver a ready clean media item from the owned project, including its inline preview and private original download link.',inputSchema:obj({project_id:project,media_id:{type:'string'},asset_id:{type:'string'}},['project_id'])},
  {name:'list_media_providers',description:'Read the existing signed-in media-provider connections.',inputSchema:obj()},

  { name:'service_status', description:'Deployed build and canonical connection contract. This does not certify a project workflow.', inputSchema:obj() },
  { name:'get_profile', description:'The verified Story Atom identity and scopes for this connection.', inputSchema:obj() },
  { name:'list_projects', description:'List your Story Atom projects.', inputSchema:obj({limit:{type:'integer'},offset:{type:'integer'}}) },
  { name:'open_workspace', description:'Open the unselected Project Picker first when no project_id is provided, even for a single saved project. Optional source_name (attached filename) or query (spoken/typed title) recommends owned projects by title/source metadata without opening or editing them. Supply project_id only after an explicit project choice or authorized conversation context to open its Graph Navigator. Never create a blank project to open the plugin.', inputSchema:obj({project_id:project,tab:{type:'string'},source_name:{type:'string',maxLength:512},query:{type:'string',maxLength:512}}) },
  { name:'open_project', description:'Read an owned Story Atom project.', inputSchema:obj({project_id:project},['project_id']) },
  { name:'get_project_state', description:'Read canonical project counts and the current forms job.', inputSchema:obj({project_id:project},['project_id']) },
  { name:'get_connection_status', description:'Verify authentication, project ownership, database and media-service reachability; persist a dated receipt. Generation and display remain untested until exercised.', inputSchema:obj({project_id:project,verification_id:{type:'string'}},['project_id']) },
  { name:'verify_workspace', description:'Read-only compatibility alias for get_connection_status. No graph or media changes.', inputSchema:obj({project_id:project},['project_id']) },
  { name:'get_skill', description:'Read the active Story Atom skill, a Studio skill (skill="studio:<name>"), or a Morpheus Wire media skill (skill="morpheus_<name>" or skill="morpheus:list").', inputSchema:obj({skill:{type:'string'},name:{type:'string'},offset:{type:'integer'},limit:{type:'integer'},length:{type:'integer'}}) },
  { name:'get_workflow_contract', description:'The canonical connection contract, full current Studio instructions and exact available MCP tool bindings.', inputSchema:obj() },
  { name:'get_studio_skill', description:'Read one current Studio specialist skill without executing it. Use the Studio skill catalog from get_workflow_contract; MCP tool bindings still govern execution.', inputSchema:obj({name:{type:'string'}},['name']) },
  { name:'list_documents', description:'List source documents in the owned Story Atom project.', inputSchema:obj({project_id:project,limit:{type:'integer'},offset:{type:'integer'}},['project_id']) },
].map(t => completeAnnotations({...t,annotations:read}));
const known = new Map([...TOOLS, ...aliases].map(t=>[t.name,t]));
const MEDIA_WIDGET_TOOLS=new Set(['get_media_delivery','morpheus_get_media_delivery','list_media','list_node_media','morpheus_list_media','morpheus_list_node_media','morpheus_generate_style_reference','morpheus_explore_image','morpheus_compose_director_board','morpheus_compose_board_sheets','morpheus_compose_style_sheet','morpheus_review_results','morpheus_collect_provider_job','morpheus_read_assembly','morpheus_export_comic_bundle','morpheus_render_timeline_edit']);
const error = code => Object.assign(new Error(code), { code });
const DEV_WIDGET_PLACEHOLDER='<!doctype html><html><head><meta charset="utf-8"><title>Story Atom Graph Navigator (not built)</title></head>'
  +'<body><p>The Graph Navigator widget is not built in this checkout. Build it with: <code>cd display/graph-navigator &amp;&amp; '
  +'npx vite build --config vite.sdk.config.ts &amp;&amp; node sdk/build-html.mjs</code></p></body></html>';
// Private carrier for already-formed MCP results. It cannot be supplied through JSON arguments.
const DIRECT_RESULT=Symbol('sdk.direct_result');
const jsonResult = out => {
  if(out?.[DIRECT_RESULT])return out[DIRECT_RESULT];
  const {_meta,...body}=out && typeof out==='object'?out:{text:out};
  return { content:[{type:'text',text:typeof out==='string'?out:out?.content_text||JSON.stringify(body)}], structuredContent:body,...(_meta?{_meta}:{}) };
};

// Picture/link blocks from Morpheus Wire ride after the text block, unchanged.
const withBlocks=(direct,blocks)=>blocks.length?{[DIRECT_RESULT]:{...direct[DIRECT_RESULT],content:[...direct[DIRECT_RESULT].content,...blocks]}}:direct;
// How long one graph read waits for Morpheus's media (previews included). Past it the graph is drawn without pictures and says so.
export const GRAPH_MEDIA_BUDGET_MS=8000;

export function createSdkBridge({store,env,morpheus,deps={},pressSecret,log=rec=>console.error(JSON.stringify(rec))}) {
  let widget;
  const nativeMedia=createNativeMediaBridge({store,env,fetchImpl:deps.fetchImpl||fetch});
  const hostInstructions=createHostInstructions({url:env.STUDIO_INSTRUCTIONS_URL,serviceToken:env.SERVICE_TOKEN,fetchImpl:deps.fetchImpl||fetch});
  const studioOperations={configured:false,catalog:async()=>({contract:'removed',tools:[],api_operations:[]}),toolCatalog:async()=>[]};
  async function instructionState(who) {
    let media=[],studio=[],studioState={status:studioOperations.configured?'unavailable':'removed'};
    try{media=await nativeMedia.catalog(who);}catch{/* Media discovery failure stays explicit. */}
    if(studioOperations.configured){
      try{
        const c=await studioOperations.catalog();studio=await studioOperations.toolCatalog();
        studioState={status:c.contract==='removed'?'removed':'available',contract:c.contract,source_commit:c.source_commit,tool_count:studio.length,api_operation_count:c.api_operations.length,handoffs:c.handoffs,verification:'catalog_discovery_only'};
      }catch{/* Original graph/media calls stay available if Studio is down. */}
    }
    const policy=await hostInstructions.compose({skill:SKILL(),tools:[...hostTools(null),...aliases,...media,...studio]});
    // Native media discovery is authoritative even when the optional Studio instruction source is not configured.
    policy.media_tool_name_map=Object.fromEntries(media.filter(t=>t.name.startsWith('morpheus_')).map(t=>[t.name.slice(9),t.name]));
    policy.text=policy.text.replace(/^Native media name map:.*$/m,'Native media name map: '+JSON.stringify(policy.media_tool_name_map));
    if(studio.length){
      const names=new Set(studio.map(t=>t.name));
      for(const name of Object.keys(policy.studio_tool_map)) if(names.has('studio_'+name))policy.studio_tool_map[name]={status:'available',tools:['studio_'+name],authority:'same_studio_handler'};
      policy.text=policy.text.replace(/^Studio operation map:.*$/m,'Studio operation map: '+JSON.stringify(policy.studio_tool_map)).replace(/^Do not substitute ordinary graph writes[^\n]*/m,'Studio operations now use the live studio_<name> tools, each with its original Studio arguments schema and the same backend execution context. Load skills with studio_skill action=load; execute only supported actions from its live schema. Use studio_get_capabilities for exact UI API operations, then studio_read_api or studio_write_api. Graph edits, pictures, field filling, review, editor and comic operations run the existing Studio handlers. Do not invent identifiers, person responses or completed results. Provider credentials remain in the account connection UI.')
        .replace('Single-job and frame/rebase gates retain their own requirements.','Native single-job and frame/rebase gates retain their own requirements. Studio saved-image approvals use studio_action present/confirm/status with the exact canonical review and current person response.');
      policy.text+='\n\nExternal Studio operator: tools prefixed studio_ run Web Studio operations without calling its chat model. The host supplies the conversation agent. studio_get_capabilities returns the current schemas and UI API operation catalog. Use project_id outside arguments to select the owned project, conversation_id for its saved workspace, and arguments for the unchanged Studio tool input. A tool result is not evidence that a later approval or render completed. Binary results include an expiring delivery_url. Approval/build/resume calls never pass through studio_write_api; use a supported frozen studio_action or the canonical Story Atom approval flow. Read status after an uncertain response; never repeat paid submission blindly.';
    }
    return {...policy,studio_operations:studioState};
  }
  // The token Story Atom sends to Morpheus Wire's /internal/*: SERVICE_TOKEN, or the local dev internal token (sa/dev-link.mjs).
  const mwToken=linkToken(env);
  const streamSecret=pressSecret||env.SERVICE_TOKEN||randomUUID();
  // DEV MODE (same rule as app.mjs identify): a local SA_DEV_USER with no SERVICE_TOKEN. Only then may the stream be local http.
  const devMode=Boolean(env.SA_DEV_USER&&!env.SERVICE_TOKEN);
  const localHttp=devMode&&(env.SA_PUBLIC_URL?.startsWith('http://localhost:')||env.SA_PUBLIC_URL?.startsWith('http://127.0.0.1:'));
  const streamUrl=(env.SA_PUBLIC_URL?.startsWith('https://')||localHttp)?new URL('/sdk/graph-stream',env.SA_PUBLIC_URL).href:null;
  const mediaCache=new Map();
  const widgetFile=deps.widgetFile??new URL('../../dist/graph-widget.html',import.meta.url);
  // The served widget is a build artifact (Dockerfile / CI). In dev mode a checkout without it still answers tools/list
  // and resources/read, with a placeholder page; it is not cached, so a widget built while the service runs is served.
  const html = () => {
    if(widget!=null)return widget;
    if(deps.widgetHtml!=null)return widget=bootstrapUI(deps.widgetHtml);
    try{return widget=bootstrapUI(readFileSync(widgetFile,'utf8'));}
    catch(e){if(!devMode||e?.code!=='ENOENT')throw e;return DEV_WIDGET_PLACEHOLDER;}
  };
  const uri = () => 'ui://morpheus-wire/workspace-'+createHash('sha256').update('mcp-app-v1:'+html()).digest('hex').slice(0,12)+'.html';
  const widgetMeta = () => ({
    ui:{prefersBorder:true,csp:{connectDomains:streamUrl?[new URL(streamUrl).origin]:[],resourceDomains:env.SUPABASE_URL?[new URL(env.SUPABASE_URL).origin]:[]}},
    'openai/widgetDescription':'Story Atom Graph Navigator, with linked media frames.',
    'openai/widgetPrefersBorder':true,
    'openai/widgetCSP':{connect_domains:streamUrl?[new URL(streamUrl).origin]:[],resource_domains:env.SUPABASE_URL?[new URL(env.SUPABASE_URL).origin]:[]},
    'openai/ui':{availableDisplayModes:['inline','fullscreen'],preferredDisplayMode:'inline'},
  });
  async function identify(headers) {
    if (!serviceTokenMatches(bearerOf(headers.authorization),env.SERVICE_TOKEN)) {
      if (devMode) return {user_id:env.SA_DEV_USER,scopes:[...SCOPES],dev:true};
      throw error('UNAUTHORIZED_ADAPTER');
    }
    const token=bearerOf(headers['x-storyatom-authorization']);
    if (!token) throw error('UNAUTHORIZED');
    const native=await verifyToken(store,token);
    if(native.active) return native;
    if(!env.SDK_RESOURCE || !/^[A-Za-z0-9_-]{43}$/.test(token) || !store.verifyLegacySdkToken) throw error('UNAUTHORIZED');
    const legacy=await store.verifyLegacySdkToken(token,env.SDK_RESOURCE);
    if(!legacy?.active) throw error('UNAUTHORIZED');
    return legacy;
  }
  async function mediaRead(user,path,body,timeout=10000) {
    if(!env.MW_INTERNAL_URL||!mwToken)throw error('MORPHEUS_NOT_CONFIGURED');
    let r;
    try {r=await (deps.fetchImpl||fetch)(env.MW_INTERNAL_URL.replace(/\/+$/,'')+path,{
      method:body?'POST':'GET',redirect:'error',signal:AbortSignal.timeout(timeout),
      headers:{authorization:'Bearer '+mwToken,'x-user-id':user,'content-type':'application/json'},
      ...(body?{body:JSON.stringify(body)}:{})});}
    catch {throw error('MORPHEUS_UNAVAILABLE');}
    if(!r.ok)throw error('MORPHEUS_READ_FAILED');
    return r.json();
  }
  async function projectMedia(user,project_id,timeout=10000) {
    await ownedProject(store,user,project_id);
    const result=await mediaRead(user,'/internal/project_media',{project_id},timeout);
    if(!Array.isArray(result.media)||!Array.isArray(result.links)||!result.previews)throw error('INVALID_MEDIA_RESPONSE');
    return result;
  }
  async function graph(user,project_id) {
    const project=await ownedProject(store,user,project_id);
    const [nodes,tps,edges,workspaces]=await Promise.all([
      store.list('sa_nodes',{project_id},{order:'id.asc'}),
      store.list('sa_time_points',{project_id},{order:'order.asc'}),
      store.list('sa_edges',{project_id}),
      store.list('sa_workspaces',{project_id}),
    ]);
    const ids=new Set([...nodes,...tps].map(n=>n.id));
    const graph={
      project:{id:project_id,identity_id:project.identity_id??project.id,name:project.name},
      timepoints:tps.map(t=>({id:t.id,index:t.order,label:t.action||t.id,props:{location:t.location,cast:t.cast,props:t.props,action:t.action,dialogue:t.dialogue,time_of_day:t.time_of_day,source_span:t.source_span}})),
      nodes:nodes.map(n=>({id:n.id,type:'L'+n.level+'.'+({characters:'CAST',locations:'LOCATION',props:'PROP',beats:'BEAT'}[n.kind]||n.kind.toUpperCase()),label:n.name||n.id,
        props:{...n.fields,description:n.description,version:n.version,stale:n.stale}})),
      edges:[
        ...edges.filter(e=>ids.has(e.child_id)&&ids.has(e.parent_id)).map(e=>({source:e.child_id,target:e.parent_id,kind:'born_from'})),
        ...nodes.flatMap(n=>(n.time_points||[]).filter(t=>ids.has(t)).map(t=>({source:n.id,target:t,kind:'time_point'}))),
        ...nodes.flatMap(n=>(Array.isArray(n.fields?._semantic_relations)?n.fields._semantic_relations:[])
          .filter(r=>typeof r?.relation==='string'&&r.relation!=='same_as'&&typeof r?.target==='string'&&r.target!==n.id&&ids.has(r.target))
          .map(r=>({source:n.id,target:r.target,kind:r.relation,...(r.position?{position:r.position}:{})}))),
      ],
    };
    // media_status: 'ready' (every picture's preview is in), 'partial' (Morpheus is still making `pending` of them) or
    // 'unavailable' (the media read failed). It also rides in graph.project.media, so a live view shows it and reads again.
    let media_status='unavailable',media_count=0,media_pending=0;
    try {
      const key=user+'|'+project_id;
      let cached=mediaCache.get(key);
      if(!cached||cached.expires<Date.now()){
        const media=await projectMedia(user,project_id,GRAPH_MEDIA_BUDGET_MS);
        if(mediaCache.size>=256)mediaCache.delete(mediaCache.keys().next().value);
        cached={media,expires:Date.now()+1000};mediaCache.set(key,cached);
      }
      const media=cached.media;
      media_pending=Array.isArray(media.previews_pending)?media.previews_pending.length:0;
      media_status=media_pending?'partial':'ready';media_count=media.media.length;
      decorateGraphMedia(graph,media,workspaces,nodes,tps,{localPreviews:devMode});
    }catch(e){log({event:'graph_media_unavailable',project_id,code:e?.code||'MEDIA_READ_FAILED'});}
    graph.project.media={status:media_status,pending:media_pending};
    // the active workspace's shape applies even when media is unavailable (time points with no frame show it)
    // cast identities are graph facts, not media: they apply whether or not the media handoff answered
    decorateCastIdentities(graph,nodes);
    applyAspectRatio(graph,workspaces.find(w=>w.id===project.current_workspace_id));
    return { project_id, identity_id:project.identity_id??project.id, name:project.name, counts:{nodes:nodes.length,time_points:tps.length,edges:graph.edges.length,media:media_count}, media_status, media_pending, _meta:{graph,...(streamUrl?{stream:{url:streamUrl,token:streamTicket(streamSecret,user,project_id),project_id,expires_at:Date.now()+300000}}:{})} };
  }
  const stream=createGraphStream({store,secret:streamSecret,getGraph:graph});
  async function check(who,a) {
    await ownedProject(store,who.user_id,a.project_id);
    if(a.verification_id){
      const row=await store.get('sa_connection_checks',{id:a.verification_id});
      if(!row||row.user_id!==who.user_id||row.project_id!==a.project_id) throw error('NO_SUCH_VERIFICATION');
      return row;
    }
    const checks={authentication:{status:'passed'},project_ownership:{status:'passed'},database:{status:'passed'},
      morpheus:{status:'untested'},media_delivery:{status:'untested'},graph_workflow:{status:'untested'},media_generation:{status:'untested'},widget_display:{status:'untested'}};
    if(env.MW_INTERNAL_URL && mwToken){
      try {
        const r=await (deps.fetchImpl||fetch)(env.MW_INTERNAL_URL.replace(/\/+$/,'')+'/internal/health',{headers:{authorization:'Bearer '+mwToken},signal:AbortSignal.timeout(5000)});
        const data=await r.json();
        checks.morpheus={status:r.ok&&data.status==='ok'?'passed':'failed',...(r.ok?{}:{code:'HANDOFF_REJECTED'})};
      } catch { checks.morpheus={status:'failed',code:'HANDOFF_UNREACHABLE'}; }
    } else checks.morpheus={status:'failed',code:'MORPHEUS_NOT_CONFIGURED'};
    try {
      const media=await projectMedia(who.user_id,a.project_id);
      checks.media_catalog={status:'passed',assets:media.media.length};
      const ready=media.media.filter(m=>m.status==='ready');
      checks.media_delivery=ready.length?{status:'untested',reason:'Signed URLs issued; browser retrieval not yet verified'}:{status:'untested',reason:'No ready media to deliver'};
    }catch {checks.media_catalog={status:'failed',code:'MEDIA_CATALOG_UNAVAILABLE'};}
    try{
      const tools=await nativeMedia.catalog(who);
      checks.native_media_catalog=tools.length?{status:'passed',tools:tools.length,execution:'untested'}:{status:'untested',reason:'Native media handoff not configured or no granted tools'};
    }catch{checks.native_media_catalog={status:'failed',code:nativeMedia.status().code||'MORPHEUS_UNAVAILABLE'};}
    checks.graph_stream={status:'untested',reason:'Stream origin is not configured'};
    if(streamUrl){
      const started=Date.now(),abort=new AbortController(),timeout=setTimeout(()=>abort.abort(),5000);
      let reader;
      try{
        const response=await (deps.fetchImpl||fetch)(streamUrl,{redirect:'error',signal:abort.signal,headers:{Authorization:'Bearer '+streamTicket(streamSecret,who.user_id,a.project_id)}});
        if(!response.ok||!response.headers.get('content-type')?.includes('text/event-stream'))throw new Error('STREAM_UNAVAILABLE');
        reader=response.body.getReader();let buffer='';
        while(!buffer.includes('\n\n')){
          const chunk=await reader.read();if(chunk.done)throw new Error('STREAM_CLOSED');
          buffer+=new TextDecoder().decode(chunk.value);if(buffer.length>8*1024*1024)throw new Error('STREAM_TOO_LARGE');
        }
        const line=buffer.split('\n').find(l=>l.startsWith('data: ')),payload=JSON.parse(line?.slice(6)||'null');
        if(payload?.graph?.project?.id!==a.project_id)throw new Error('STREAM_PROJECT_MISMATCH');
        checks.graph_stream={status:'passed',transport:'sse',snapshot_latency_ms:Date.now()-started,snapshot_bytes:Buffer.byteLength(buffer),revision:payload.revision};
      }catch{checks.graph_stream={status:'failed',code:'STREAM_PROBE_FAILED'};}
      finally{clearTimeout(timeout);abort.abort();await reader?.cancel().catch(()=>{});}
    }
    const row={id:'verification_'+randomUUID().replaceAll('-',''),user_id:who.user_id,project_id:a.project_id,checked_at:new Date().toISOString(),
      contract_version:CONTRACT.version,git_sha:env.RAILWAY_GIT_COMMIT_SHA||null,checks,
      status:checks.morpheus.status==='passed'&&checks.media_catalog.status==='passed'?'connected':'degraded',workflow_verified:false};
    // A receipt is returned only once its durable record exists.
    await store.insert('sa_connection_checks',row);
    return row;
  }
  async function approvalState(who,a) {
    const projectRecord=await ownedProject(store,who.user_id,a.project_id);
    const workspaceRecord=await getWorkspace(store,a.project_id,a.workspace_id);
    if(Boolean(a.wave_id)===Boolean(a.job_id))throw error('INVALID_APPROVAL');
    const wave=Boolean(a.wave_id);
    const {nativeData:saved}=await nativeMedia.invoke(who,wave?'morpheus_read_wave':'morpheus_read_provider_job',
      {project_id:a.project_id,...(wave?{workspace_id:a.workspace_id,wave_id:a.wave_id}:{job_id:a.job_id})});
    if(saved.project_id!==a.project_id||saved.workspace_id!==a.workspace_id
      ||(wave?saved.wave_id!==a.wave_id:saved.job_id!==a.job_id))throw error('APPROVAL_CONTEXT_MISMATCH');
    const savedItems=Array.isArray(saved.items)?saved.items:[];
    // One bounded, project-scoped name read; never one request per approval item.
    const ids=[...new Set(savedItems.map(item=>item.node).filter(id=>typeof id==='string'))].slice(0,25);
    const names=new Map((ids.length?await store.list('sa_nodes',{project_id:a.project_id,id:ids},{limit:25}):[]).map(node=>[node.id,node.name]));
    const estimate=wave&&saved.estimate_credits!==null&&saved.estimate_credits!==undefined&&saved.estimate_credits!==''?Number(saved.estimate_credits):NaN;
    return {project_id:a.project_id,workspace_id:a.workspace_id,project_name:projectRecord.name,workspace_name:workspaceRecord.name,...(wave?{wave_id:saved.wave_id}:{job_id:saved.job_id}),
      manifest_hash:saved.manifest_hash,version:saved.version,state:saved.state,
      estimate_credits:Number.isFinite(estimate)&&estimate>=0?estimate:null,
      title:wave?String(saved.wave||'Media').replaceAll('_',' '):'Media job',
      items:savedItems.map((item,index)=>({label:item.node
        ? itemName(item,names,index)+' · '+String(item.slot||'reference').replaceAll('_',' ')
        : String(item.label||'Media item '+(index+1)),credits:Number(item.credits),
        // The clip's video prompt frozen by Morpheus Wire (Nik 2026-10-31): text only, shown before approval.
        ...(typeof item.video_prompt?.text==='string'?{video_prompt:item.video_prompt.text.slice(0,2400)}:{})})),
      expires_at:saved.expires_at||saved.approval_expires_at||null};
  }
  async function frameView(who,ticket){
    if(!who.scopes.includes('media:read'))throw error('FORBIDDEN_SCOPE');
    const context={store,pressSecret},state=await frameReviewState(context,who.user_id,ticket);
    const t=readTicket(pressSecret,ticket,who.user_id,Date.now(),{allowExpired:true});
    const catalog=await projectMedia(who.user_id,state.project_id);
    const media=new Map(catalog.media.filter(m=>m.status==='ready'&&m.mime_type?.startsWith('image/')&&m.variant!=='tagged'&&!m.metadata?.internal).map(m=>[m.media_id,m]));
    const frames=state.frames.map((f,index)=>{
      const link=catalog.links.find(l=>l.media_id===f.media_id&&l.role==='frame'&&l.variant==='clean'&&l.workspace_id===state.workspace_id&&(l.time_point===f.time_point||l.node===f.time_point)&&l.is_current!==false&&!l.stale&&!l.is_stale);
      const url=link&&media.has(f.media_id)&&!f.stale?catalog.previews[f.media_id]:null;
      const ok=previewUrlOk(url,{localPreviews:devMode});
      return {...f,title:'Frame '+(index+1),ready:ok,...(ok?{url}:{})};
    });
    const view={...state,frames,all_ready:frames.length>0&&frames.every(f=>f.ready),ticket_expires_at:new Date(t.expires_at).toISOString()};
    const publicState={...view,frames:frames.map(({url,...f})=>f)};
    return {...publicState,_meta:{'story_atom/frame_review':view,'story_atom/press_ticket':ticket}};
  }
  async function invoke(who,name,a,token) {
    if(HOST_HIDDEN.has(name)) throw error('WINDOW_FLOW_RETIRED');   // the SDK bridge serves outside hosts only: the graph is built with story_atom_pregraph_start
    if (typeof a?.project_id === 'string') {
      const lifecycle=(name==='story_atom_projects' && String(a.action).startsWith('delete'))
        || (name==='studio_projects' && String(a.arguments?.action).startsWith('delete'))
        || name==='morpheus_delete_project_media';
      const project = await ownedProject(store, who.user_id, a.project_id,{allowDeleting:lifecycle});
      const matchesProject = v => typeof v === 'string' && [a.project_id, project.id, project.identity_id, project.legacy_id].filter(Boolean).includes(v);
      const nextArgs = a.arguments && typeof a.arguments === 'object'
        ? {
            ...a.arguments,
            ...(matchesProject(a.arguments.project_id) ? { project_id: project.id } : {}),
            ...(matchesProject(a.arguments.confirm_project_id) ? { confirm_project_id: project.id } : {}),
          }
        : a.arguments;
      a = {
        ...a,
        project_id: project.id,
        ...(matchesProject(a.confirm_project_id) ? { confirm_project_id: project.id } : {}),
        ...(nextArgs !== undefined ? { arguments: nextArgs } : {}),
      };
    }
    if(name.startsWith('studio_')) throw error('RETIRED_OR_UNKNOWN_TOOL');
    if(name.startsWith('morpheus_')){
      const {result,tool,nativeData,blocks}=await nativeMedia.invoke(who,name,a);
      if(!tool.annotations?.readOnlyHint){mediaCache.clear();stream.notify();}
      if(tool.outputSchema){
        // A native output schema governs only its original data. Keep that data
        // byte-for-byte equivalent as structuredContent, including strict or $ref
        // schemas; SDK receipt/continuation guidance remains model-visible text.
        const guidance={summary:result.summary,media_operation:result.media_operation,...(result.display?{display:result.display}:{}),...(result.next_action?{next_action:result.next_action}:{})};
        return withBlocks({[DIRECT_RESULT]:{structuredContent:nativeData,
          content:[{type:'text',text:JSON.stringify({native_result:nativeData,sdk_continuation:guidance,note:'Use the SDK continuation tool names below; native structuredContent is unchanged.'})}],
          ...(result._meta?{_meta:result._meta}:{})}},blocks);
      }
      return blocks.length?withBlocks({[DIRECT_RESULT]:jsonResult(await publicizeProjectReferences(store,who.user_id,result))},blocks):result;
    }
    const t=known.get(name); if(!t) throw error('RETIRED_OR_UNKNOWN_TOOL');
    if(!who.scopes.includes('projects:read')) throw error('FORBIDDEN_SCOPE');
    if(!t.annotations.readOnlyHint && !who.scopes.includes('projects:write')) throw error('FORBIDDEN_SCOPE');
    if(['list_media','list_node_media','get_media_delivery','list_media_providers'].includes(name)&&!who.scopes.includes('media:read'))throw error('FORBIDDEN_SCOPE');
    if(name==='story_atom_skill'){const policy=await instructionState(who);return {text:policy.text,studio_policy:policy.studio_policy};}
    if(name.startsWith('story_atom_')){
      if(name==='story_atom_frame_review'&&Array.isArray(a.decisions)&&a.decisions.some(d=>d?.job_id!==undefined))throw error('INVALID_FRAME_REVIEW');
      if(name==='story_atom_press'){
        const ticket=readTicket(pressSecret,a.ticket,who.user_id);
        if(ticket.frame_review?.intent_only){
          const state=await frameView(who,a.ticket);
          if(!state.snapshot_matches)throw error('FRAME_REVIEW_STALE');
          if(!state.all_ready)throw error('FRAME_REVIEW_NOT_READY');
        }
      }
      const toolArgs=name==='story_atom_graph'&&!a?.mode?{...a,mode:'cards'}:a;
      const out=await callTool({store,morpheus,deps,readJob:async x=>(await nativeMedia.invoke(who,'morpheus_read_provider_job',{project_id:x.project_id,job_id:x.job_id})).nativeData,pressSecret,scopes:who.scopes,frameIntentOnly:name==='story_atom_frame_review'},who.user_id,name,toolArgs);
      if(name==='story_atom_frame_review'){
        const state=await frameView(who,out._meta['story_atom/press_ticket']);
        return {...out,how:'Review each clean frame and confirm Keep, Edit or Regenerate intent. Regenerate records a request for preparation; no job is approved or paid.',
          _meta:{...out._meta,...state._meta}};
      }
      if(name!=='story_atom_approve')return out;
      const saved=await approvalState(who,a);
      const { _meta,...preview }=out;
      return {...preview,estimate_credits:saved.estimate_credits,_meta:{..._meta,
        'story_atom/approval':{...preview,estimate_credits:saved.estimate_credits,canonical:saved,
          ticket_expires_at:new Date(Date.now()+TICKET_TTL_MS).toISOString()}}};
    }
    switch(name){
      case 'get_approval_state':return approvalState(who,a);
      case 'get_frame_review_state':return frameView(who,a.ticket);
      case 'list_media_providers':return mediaRead(who.user_id,'/internal/providers');
      case 'list_media':{
        const m=await projectMedia(who.user_id,a.project_id);
        const items=m.media.filter(x=>x.status==='ready'&&!x.metadata?.internal&&typeof m.previews[x.media_id]==='string'&&m.previews[x.media_id].startsWith('https://')).slice(0,8).map(x=>({label:x.metadata?.label||x.media_id,url:m.previews[x.media_id],mime_type:x.mime_type||'image/png'}));
        return {project_id:a.project_id,media:m.media,_meta:{previews:m.previews,...(items.length?{'morpheus/media_delivery':{url:items[0].url,label:items[0].label,mime_type:items[0].mime_type,...(items.length>1?{items}:{})}}:{})}};
      }
      case 'list_node_media':{
        const m=await projectMedia(who.user_id,a.project_id);
        const links=m.links.filter(l=>l.node===(a.node||a.cid));
        const byId=new Map(m.media.map(x=>[x.media_id,x]));
        const items=links.filter(l=>l.is_current!==false&&!l.stale&&!l.is_stale&&typeof m.previews[l.media_id]==='string'&&m.previews[l.media_id].startsWith('https://')).slice(0,8).map(l=>({label:(l.node||'')+(l.role?' · '+l.role:'')||l.media_id,url:m.previews[l.media_id],mime_type:byId.get(l.media_id)?.mime_type||'image/png'}));
        return {project_id:a.project_id,links,_meta:{previews:m.previews,...(items.length?{'morpheus/media_delivery':{url:items[0].url,label:items[0].label,mime_type:items[0].mime_type,...(items.length>1?{items}:{})}}:{})}};
      }
      case 'get_media_delivery':{
        return invoke(who,'morpheus_get_media_delivery',{project_id:a.project_id,media_id:a.media_id||a.asset_id},token);
      }
      case 'service_status': return {service:'storyatom-sdk-adapter',...build(env),backend:'story_atom',legacy_graph_handlers:false,media_operations:nativeMedia.status()};
      case 'get_profile': return {user_id:who.user_id,scopes:who.scopes,token_kind:who.token_kind};
      case 'get_skill': { const sk=a.skill||a.name; if(sk==='studio:capabilities')return studioOperations.catalog(); if(sk==='studio:connection-check'){ const checks=[]; for(const operation of ['GET /studio-api/projects','GET /studio-api/providers','GET /studio-api/wallet']){try{const value=await studioOperations.invoke(who,'studio_read_api',{operation},token);checks.push({operation,status:'ok',result:value});}catch(e){checks.push({operation,status:'error',code:e.code||'STUDIO_CHECK_FAILED'});}}return {checks,mutations:false,generation:false};} if(typeof sk==='string'&&sk.startsWith('studio:'))return hostInstructions.readSkill(sk.slice(7)); if(typeof sk==='string'&&(sk==='morpheus'||sk==='morpheus:list'||sk.startsWith('morpheus_')||sk.startsWith('morpheus:'))){const mName=sk==='morpheus'||sk==='morpheus:list'?undefined:sk.startsWith('morpheus:')?(sk.slice(9).startsWith('morpheus_')?sk.slice(9):'morpheus_'+sk.slice(9)):sk; const len=a.length??a.limit; return invoke(who,'morpheus_get_skill',{...(mName?{name:mName}:{}),...(Number.isInteger(a.offset)?{offset:a.offset}:{}),...(Number.isInteger(len)?{length:len}:{})},token);} const policy=await instructionState(who),text=policy.text,offset=Math.max(0,a.offset||0),limit=Math.min(24000,Math.max(1,a.limit||24000));return {skill:'story-atom',text:text.slice(offset,offset+limit),total:text.length,studio_policy:policy.studio_policy};}
      case 'get_studio_skill':return hostInstructions.readSkill(a.name);
      case 'get_workflow_contract':{ const policy=await instructionState(who);return {...build(env),skill:policy.text,studio_policy:policy.studio_policy,studio_skills:policy.studio_skills,available_tools:policy.available_tools,studio_tool_map:policy.studio_tool_map,studio_operations:policy.studio_operations,media_operations:{...nativeMedia.contract(),tool_name_map:policy.media_tool_name_map},approval_confirmation:{tool:'story_atom_approval',actions:['present','confirm','status','retry_delivery','approve'],delegated_approve:'approve = one call that approves the exact frozen wave when the person delegated approval in the chat (delegated_in_chat:true); nothing about the delegation is stored.',channels:['chat','voice'],provenance:'agent_attested_person_response',scope:'frozen_saved_wave',recovery_guidance:APPROVAL_RECOVERY_GUIDANCE},frame_review:{mode:'intent_only',guidance:"SDK frame review records explicit Keep/Edit/Regenerate intent only and rejects prepared job IDs. It starts no generation and grants no paid approval. A replacement requires a separately verified prepared job, canonical cost and its own actual person approval; use a saved wave when single-job canonical pricing is unavailable. Honor the person’s current requested scope, explicit stop-before-video instructions and pauses; this frame review grants no video or output approval."}};}
      case 'list_projects':{const r=await callTool({store},who.user_id,'story_atom_projects',{action:'list'});return {...r,projects:r.projects.slice(Math.max(0,a.offset||0),Math.max(0,a.offset||0)+Math.min(100,Math.max(1,a.limit||50)))};}
      case 'open_workspace':{
        if (!a.project_id) {
          const picker=await projectPicker(store,who.user_id,a);
          return {...picker,_meta:{project_picker:picker,'story_atom/view_id':randomUUID()}};
        }
        const opened=await graph(who.user_id,a.project_id);
        return {...opened,_meta:{...opened._meta,'story_atom/view_id':randomUUID()}};
      }
      case 'get_connection_status': case 'verify_workspace':return check(who,a);
      case 'list_documents':{
        await ownedProject(store,who.user_id,a.project_id);
        const sources=await store.list('sa_sources',{project_id:a.project_id},{order:'created_at.asc'});
        return {project_id:a.project_id,documents:sources.map(s=>({id:s.id,name:s.file_name,format:s.format,word_count:s.word_count,created_at:s.created_at}))};
      }
      case 'open_project':case 'get_project_state':
        await ownedProject(store,who.user_id,a.project_id);
        return {...await overview(store,a.project_id),workflow:await currentJob(store,a.project_id),...build(env)};
      default:throw error('RETIRED_OR_UNKNOWN_TOOL');
    }
  }
  const bridge=async function bridge(headers,message) {
    let who;
    try {who=await identify(headers);}catch(e){return {status:e.code==='UNAUTHORIZED_ADAPTER'?403:401,body:{error:'authorization_required'}};}
    const list=Array.isArray(message)?message:[message],out=[];
    for(const m of list){
      if(!m||m.id===undefined)continue;
      const result=(value)=>out.push({jsonrpc:'2.0',id:m.id,result:value});
      try {
        if(m.method==='initialize')result({protocolVersion:'2025-06-18',capabilities:{tools:{},resources:{}},serverInfo:{name:'storyatom-sdk',version:'0.4.0'},instructions:((await instructionState(who)).connectText ?? (await instructionState(who)).text)+'\n\nProject entry: call open_workspace without project_id to show the unselected Project Picker. Do not restore an earlier conversation project or create an empty project merely to open this plugin. An attached filename may be passed as source_name for read-only recommendations. Open an existing id only after an explicit choice or authorized current conversation context.'});
        else if(m.method==='ping')result({});
        else if(m.method==='tools/list'){
          let media=[],studio=[];try{media=await nativeMedia.catalog(who);}catch{/* Graph tools stay available when media discovery fails. */}
          try{studio=await studioOperations.toolCatalog();}catch{/* Studio outage never hides the graph tools. */}
          const dupMorpheus=new Set(['morpheus_get_agent_policy','morpheus_get_skill','morpheus_get_stage_doctrine','morpheus_list_workflow_instructions','morpheus_read_workflow_instruction','morpheus_list_media_providers','morpheus_list_media','morpheus_list_node_media','morpheus_get_media_delivery']);
          const dupStudio=new Set(['studio_graph_find','studio_graph_node','studio_graph_window','studio_workspace','studio_states','studio_build_graph','studio_build_graph_status','studio_graph_note','studio_graph_edit','studio_add_source','studio_read_skill','studio_suggest_states','studio_make_references','studio_build_storyboard']);
          const cleanMedia=media.filter(t=>!dupMorpheus.has(t.name));
          const cleanStudio=studio.filter(t=>!dupStudio.has(t.name));
          result({tools:[...hostTools(null),...aliases,...cleanMedia,...cleanStudio].map(completeAnnotations).map(t=>MEDIA_WIDGET_TOOLS.has(t.name)?{...t,_meta:{...t._meta,'openai/outputTemplate':MEDIA_URI,'openai/widgetAccessible':true,ui:{...t._meta?.ui,resourceUri:MEDIA_URI}}}:['open_workspace','story_atom_approve','story_atom_frame_review'].includes(t.name)?{...t,...(t.name==='story_atom_frame_review'?{description:"SDK frame review records explicit Keep/Edit/Regenerate intent only and rejects prepared job IDs. It starts no generation and grants no paid approval. A replacement requires a separately verified prepared job, canonical cost and its own actual person approval; use a saved wave when single-job canonical pricing is unavailable. Honor the person’s current requested scope, explicit stop-before-video instructions and pauses; this frame review grants no video or output approval."}:{}),_meta:{...t._meta,'openai/outputTemplate':uri(),'openai/widgetAccessible':true,ui:{...t._meta?.ui,resourceUri:uri()}}}:t.name==='get_project_state'?{...t,_meta:{'openai/widgetAccessible':true}}:t)});
        }
        else if(m.method==='resources/list')result({resources:[{uri:uri(),name:'Story Atom Graph Navigator',mimeType:'text/html;profile=mcp-app'},{uri:MEDIA_URI,name:'Saved project media',mimeType:'text/html;profile=mcp-app'}]});
        else if(m.method==='resources/read'){
          if(m.params?.uri===MEDIA_URI){result({contents:[{uri:MEDIA_URI,mimeType:'text/html;profile=mcp-app',text:MEDIA_HTML,_meta:{...widgetMeta(),'openai/widgetDescription':'The owned saved project image and its private original download link.'}}]});continue;}
          if(!/^ui:\/\/morpheus-wire\/workspace(?:-[a-f0-9]+)?\.html$/.test(m.params?.uri||''))throw error('NO_SUCH_RESOURCE');
          result({contents:[{uri:m.params.uri,mimeType:'text/html;profile=mcp-app',text:html(),_meta:widgetMeta()}]});
        }else if(m.method==='tools/call'){
          const a=m.params?.arguments||{},name=m.params?.name,t0=Date.now();
          try {
            const value=await invoke(who,name,a,bearerOf(headers['x-storyatom-authorization']));
            if(known.get(name)?.annotations?.readOnlyHint===false)stream.notify();
            await store.insert('sh_observations',{service:'storyatom_sdk',tool:name,user_id:who.user_id,project_id:a.project_id??null,ok:true,args_size:Buffer.byteLength(JSON.stringify(a)),latency_ms:Date.now()-t0,canary:false}).catch(()=>{});
            result(jsonResult(value?.[DIRECT_RESULT] ? value : await publicizeProjectReferences(store, who.user_id, value)));
          }catch(e){
            const code=/^[A-Z][A-Z0-9_]*$/.test(e.message)?e.message:'INTERNAL_ERROR';
            const nextSteps={
              NO_SUCH_PROJECT:'Call story_atom_projects {action:"list"} to see owned project IDs.',
              NO_SUCH_NODE:'Call story_atom_find {project_id, query} or story_atom_projects {project_id, action:"story_map"} to look up canonical node IDs.',
              NO_SUCH_SCENE:'Call story_atom_projects {project_id, action:"scenes"} to list valid scene IDs (scene_01, scene_02, ...).',
              NO_SUCH_WORKSPACE:'Call story_atom_workspace {project_id, action:"list"} to list workspaces.',
              GRAPH_NOT_MATURE:'Run story_atom_pregraph_start {project_id} and poll story_atom_run {run} until done before confirming the story.',
              APPROVAL_DELEGATION_REQUIRED:'Pass action:"approve" to start a frozen wave or prepared job (no price approval or delegation flag is needed).',
              WINDOW_FLOW_RETIRED:'Call story_atom_pregraph_start {project_id}, then poll story_atom_run {run}.',
            };
            await store.insert('sh_observations',{service:'storyatom_sdk',tool:name,user_id:who.user_id,project_id:a.project_id??null,ok:false,error_code:code,args_size:Buffer.byteLength(JSON.stringify(a)),latency_ms:Date.now()-t0,canary:false}).catch(()=>{});
            result({isError:true,...jsonResult({code,message:code==='WINDOW_FLOW_RETIRED'?'The window loop is not available to this host. Build the graph with story_atom_pregraph_start {project_id}, then poll story_atom_run {run}.':code==='RETIRED_OR_UNKNOWN_TOOL'?'This retired tool cannot change the graph. Refresh the tool catalog and use the Story Atom forms.':code,...(nextSteps[code]?{next_step:nextSteps[code]}:{}),...(e.detail&&typeof e.detail==='object'?{detail:e.detail}:{}),...(e.media_resume||{})})});
          }
        }else out.push({jsonrpc:'2.0',id:m.id,error:{code:-32601,message:'Method not found'}});
      }catch {out.push({jsonrpc:'2.0',id:m.id,error:{code:-32603,message:'Internal error'}});}
    }
    return {status:out.length?200:202,body:out.length?(Array.isArray(message)?out:out[0]):undefined};
  };
  return Object.assign(bridge,{stream});
}
