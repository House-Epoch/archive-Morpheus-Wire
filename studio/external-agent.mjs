// External agents run Studio operations, never Studio's conversation model.
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import {openHostFile,spoolDelivery} from './external-files.mjs';
import { APPROVAL_STATEMENT } from './chat-instructions.mjs';

export const EXTERNAL_PERSON = Symbol('studio.external.person');
export const EXTERNAL_BEARER = Symbol('studio.external.bearer');
/** Save exactly the tool-call/result format the Studio cards read; never launch the Studio conversation model. */
export async function executeExternalTool({person,project,ctx,name,args,message,runTool,formatResult}) {
  if (message!==undefined && (typeof message!=='string' || message.length>200000)) throw bad(400,'invalid_message');
  const call={id:'external_'+id(),name,args:JSON.stringify(args)},at=new Date().toISOString();
  const log=entries=>ctx.store.appendChat(person.id,project,entries);
  if(project && typeof ctx.store?.appendChat!=='function')throw bad(503,'receipt_store_unavailable');
  const before=[
    ...(message ? [{role:'user',content:message,external:true,at}] : []),
    {id:call.id,role:'assistant',content:'External agent operation.',external:true,tool_calls:[{id:call.id,type:'function',function:{name,arguments:call.args}}],at},
  ];
  let turnStore=ctx.store;
  if(project && message){
    const snapshot=await ctx.store.readChat(person.id,project),current=before[0];
    turnStore=new Proxy(ctx.store,{get(target,key){
      if(key==='readChat')return async(...keys)=>keys[0]===person.id&&keys[1]===project?structuredClone([...snapshot,current]):target.readChat(...keys);
      const value=Reflect.get(target,key);return typeof value==='function'?value.bind(target):value;
    }});
  }
  let result;
  try { result=await runTool({...ctx,store:turnStore,message,external:true,onLateToolResult:undefined},name,args); }
  catch(error) { if(project)await log([...before,formatResult(call,{ok:false,data:{error:'studio_tool_failed'}}).row]).catch(()=>{});throw error; }
  let saved=!project;
  if (name==='projects' && args.action==='delete' && result?.ok && result.data?.deleted)
    return {...result,external_receipt:{call_id:call.id,project_id:project,status:'project_deleted',retry_operation:false}};
  // One append keeps call/result pairs adjacent even when other hosts execute concurrently.
  if(project){try{await log([...before,formatResult(call,result).row]);saved=true;}catch{/* Never replay an operation merely to recover its receipt. */}}
  if(result?.ok){try{await ctx.invalidateStoryCache?.();}catch{/* cache invalidation is advisory */}}
  return {...result,external_receipt:{call_id:call.id,project_id:project,status:project?(saved?'saved':'persistence_pending'):'not_project_scoped',retry_operation:false}};
}
const PREFIX = '/studio-api/external';
const bad = (status, code) => Object.assign(new Error(code), { status });
const object = v => v && typeof v === 'object' && !Array.isArray(v);
const hash = v => createHash('sha256').update(JSON.stringify(v)).digest('hex');
const id = () => randomBytes(32).toString('base64url');
const READ_TOOLS = new Set(['graph_find', 'graph_node', 'graph_window', 'read_skill', 'build_graph_status']);
const ROOTS = new Set(['tools','call','source','samples','pregraph','graph-note','story-context','add-source','attachments','conversations','projects','wallet','higgsfield','providers','waves','images','explore','cards','enrich','fill-rest','nodes','chat','comic','comics','editor']);
const secretRoute = p => /\/(?:connect|disconnect)$/.test(p);
const confirmedRoute = (method, p) => method !== 'GET' && (
  /\/(?:approve|resume)$/.test(p) || p === '/studio-api/pregraph' || p === '/studio-api/pregraph/sample'
  || p === '/studio-api/wallet/request' || p === '/studio-api/cards/approve');
const sameSecret = (got, wanted) => {
  if (typeof wanted !== 'string' || wanted.length < 32 || typeof got !== 'string') return false;
  const a = Buffer.from(got), b = Buffer.from(wanted);
  return a.length === b.length && timingSafeEqual(a, b);
};
const serviceAuthorized = (req, secret) => sameSecret(String(req.headers['x-studio-service-authorization'] || '').replace(/^Bearer /i, ''), secret);
const guardScopes = (person, write = false) => {
  const required = ['projects:read','media:read', ...(write ? ['projects:write','media:write'] : [])];
  if (required.some(s => !person.scopes?.includes(s))) throw bad(403, 'insufficient_scope');
};

// These are the actual registered handlers, including editor/comic routes. No arbitrary URL or filesystem proxy.
const BODY_HINTS = { 'POST /studio-api/nodes/merge': ['project','node','into','merge','keep'], 'POST /studio-api/nodes/unmerge': ['project','node'], 'POST /studio-api/nodes/rename': ['project','node','name'], 'POST /studio-api/nodes/picture': ['project','node','media_id'], 'POST /studio-api/fill-rest': ['project'] };
export function apiCatalog(app) {
  const out = [];
  for (const layer of (app._router?.stack || app.router?.stack || [])) {
    const r = layer.route;
    if (!r || typeof r.path !== 'string' || !r.path.startsWith('/studio-api/')) continue;
    const root = r.path.slice('/studio-api/'.length).split('/')[0];
    if (!ROOTS.has(root) || secretRoute(r.path)) continue;
    for (const [method, yes] of Object.entries(r.methods)) if (yes && ['get','post','put','patch','delete'].includes(method)) {
      const verb = method.toUpperCase();
      if (root === 'chat' && verb === 'POST') continue;
      out.push({ operation: verb + ' ' + r.path, method: verb, path: r.path,
        path_parameters: [...r.path.matchAll(/:([A-Za-z_][A-Za-z0-9_]*)/g)].map(m => m[1]),
        read_only: verb === 'GET', requires_person_confirmation: confirmedRoute(verb,r.path), ...(BODY_HINTS[verb + ' ' + r.path] ? {body_parameters:BODY_HINTS[verb + ' ' + r.path]} : {}), ...(r.path === '/studio-api/waves/approve' ? {confirmation_tool:'story_atom_approval'} : {}) });
    }
  }
  return out;
}

export function resolveOperation(catalog, input) {
  if (!object(input)) throw bad(400,'invalid_operation');
  const op = catalog.find(x => x.operation === input.operation);
  if (!op) throw bad(404,'unknown_studio_operation');
  const params = input.path_parameters ?? {}, query = input.query ?? {};
  if (!object(params) || !object(query) || Object.keys(params).some(k => !op.path_parameters.includes(k))) throw bad(400,'invalid_parameters');
  let url = op.path;
  for (const name of op.path_parameters) {
    const value = params[name];
    if (typeof value !== 'string' || !/^[A-Za-z0-9_.-]+$/.test(value) || value.length>(name==='token'?4096:240) || ['.','..'].includes(value)) throw bad(400,'invalid_path_parameter');
    url = url.replace(':'+name,encodeURIComponent(value));
  }
  const qs = new URLSearchParams();
  for (const [key,value] of Object.entries(query)) {
    if (key.length > 120 || !['string','number','boolean'].includes(typeof value) || String(value).length > 20000) throw bad(400,'invalid_query');
    qs.set(key,String(value));
  }
  if (qs.size) url += '?' + qs.toString();
  if (input.body !== undefined && !object(input.body)) throw bad(400,'invalid_body');
  if (input.content_base64 !== undefined && (typeof input.content_base64 !== 'string' || input.content_base64.length > 35000000 || !(op.path === '/studio-api/attachments' || op.path === '/studio-api/editor/:project/media/upload'))) throw bad(400,'invalid_upload');
  if(input.file!==undefined && (!object(input.file)||typeof input.file.download_url!=='string'||typeof input.file.file_id!=='string'||!(op.path==='/studio-api/attachments'||op.path==='/studio-api/editor/:project/media/upload')))throw bad(400,'invalid_host_file');
  if([input.content_base64,input.body,input.file].filter(x=>x!==undefined).length>1)throw bad(400,'invalid_body');
  if(input.file_name!==undefined&&(typeof input.file_name!=='string'||input.file_name.length>512||/[\r\n]/.test(input.file_name)))throw bad(400,'invalid_file_name');
  if (op.read_only && (input.body !== undefined || input.content_base64 !== undefined || input.file !== undefined)) throw bad(400,'read_body_not_allowed');
  return { ...op, url, body:input.body, content_base64:input.content_base64, content_type:input.content_type,file:input.file,file_name:input.file_name };
}

/** No caller-supplied identity: both the bearer and its OAuth connection must be verified by the owning services. */
export function createExternalIdentity({ profileFor, connectionFor, userFor, audiences }) {
  return async req => {
    const token = /^Bearer ([A-Za-z0-9._~-]{20,4096})$/i.exec(String(req.headers.authorization || ''))?.[1];
    if (!token) throw bad(401,'invalid_token');
    if (!connectionFor || !userFor) throw bad(503,'external_identity_unavailable');
    const profile = await profileFor(token);
    const connection = await connectionFor(createHash('sha256').update(token).digest('hex'));
    if (!profile?.user_id || !connection?.owner_user_id) throw bad(401,'invalid_token');
    if (!audiences.has(connection.resource)) throw bad(403,'invalid_audience');
    const user = await userFor(connection.owner_user_id);
    if (String(user?.id) !== String(connection.owner_user_id) || !user?.email_confirmed_at || (user.banned_until && Date.parse(user.banned_until) > Date.now())) throw bad(401,'invalid_account');
    return { id:user.id, email:user.email, name:user.user_metadata?.name, scopes:profile.scopes,
      [EXTERNAL_BEARER]:token };
  };
}

export function mountExternalAgent(app, { json, serviceToken, verifyPerson, modelTools, executeTool, publicOrigin, loopbackOrigin, sourceCommit, fetchImpl = fetch, now = Date.now }) {
  const pending = new Map(), capabilities = new Map(), deliveries = new Map();let deliveryBytes=0;
  const expire = map => { for (const [key,v] of map) if (v.until <= now()){map.delete(key);v.release?.();} };
  const boundedSet = (map,key,value) => { expire(map); if (map.size >= 500) throw bad(503,'external_capacity'); map.set(key,value); };
  const route = fn => async (req,res,next) => { try { await fn(req,res,next); } catch(e) { if (!res.headersSent) res.status(e.status || 502).json({error:e.status ? e.message : 'studio_operation_failed',...(e.data?{details:e.data}:{})}); else res.end(); } };
  const identity = async req => {
    if (!serviceAuthorized(req,serviceToken)) throw bad(403,'external_service_required');
    return verifyPerson(req);
  };
  const getCatalog = () => ({contract:'studio.external-agent/v1',source_commit:sourceCommit,tools:modelTools(),api_operations:apiCatalog(app),
    instructions:'Run the same Studio tools and API handlers as the web application. Supply your own host conversation agent; no Studio chat model is invoked. Use exact live tool schemas and operation paths. Fast API Media Generation & "Generate the rest" (Props Are Optional): 1) For fast visual exploration on any look, character or location, call fill_fields (action: "explore", node: "<name or the story look>") or morpheus_explore_image (uses Z-Image Turbo for fast text-only exploration, or Nano Banana 2.1 when use_sample_input: true / reference_media_ids is passed), then lock the chosen image with cover (action: "style_ref") or media (action: "link", role: "icon") / morpheus_import_exploration_image. 2) To auto-generate all remaining cast and location identity pictures and freeze the references wave in one step ("Generate the rest"), call morpheus_generate_all (or invoke POST /studio-api/fill-rest with { project }). 3) Props are optional: only cast and locations are required/auto-generated; props do not need reference images unless the person specifically chooses to image a prop. Recommended flow (advice, not a gate: steps can run in another order; an out-of-order call returns warnings and readiness, not a refusal). Pre-graph & direct graph architecture: Stage 1 (Time Graph) cuts a script into sequential narrative time points (~25 tokens each, ordered and laned for concurrent or non-linear threads, with zero duration in the graph—clip duration_seconds or panel layout is decided per board/pick in the workspace arrangement) and extracts raw per-moment characters, locations, props, wardrobe, dialogue, actions and mentions; Stage 2 (Graph Binding) binds all time points together into canonical identities, location hierarchies and dialogue/action/wardrobe owners, followed by Enrichment (sa-enrich) for visual fields and states. Or author and edit the graph directly with story_atom_change (or graph_note action: "change" / high-level ops rename/fold/nest/link/unlink/retire/move/place/alias/unalias). Prefer not to flag or repair unmerged raw nodes during Stage 1—Binding and Enrichment usually settle them first. Recommended graph read order (advice): projects scenes -> projects readiness (drives who/where still needs a look: e.g. "Mei has no look yet, so ask about her") -> graph_find -> graph_window (snap: true) -> graph_node (bounded inbound_relations) -> projects state_at. Three-layer model (Story -> Shared Media Pool -> Workspace Arrangement): 1) The story graph is read-only from every workspace; children collapse to their parent on every read, mentions in action/narrative prose get swapped for the parent name in any text sent to a model, and quoted dialogue stays word for word. 2) The media layer is a shared pool across the project: every kept sheet, crop, reference, frame and 4-cell board clip is anchored to its graph nodes and time points, not siloed to the workspace that made it (a trailer made first populates the pool and the film picks those assets up later; a film made first gets cut into trailers or comics from the same pool; always check the pool first and generate only the gaps, and keep 4-cell board boundaries aligned so clips drop in directly). 3) A workspace is an arrangement (time_points, arrangement.picks with per-board duration_seconds, aspect_ratio, output) plus workspace-only overlays (voiceover narration, audio_track music, title cards, assembly) that never leak into the pool or graph; film follows the source exactly, trailer/social/music_video are remixes (only remixes add inferred narration), and comic is another arrangement over the same pool. For trailer, social or selective workspaces, read projects scenes / projects story_map or use the registered Studio workspace tool with action: "plan_trailer" when this contract exposes it; this delegates to Morpheus Wire and saves the returned arrangement through Story Atom: a board is 4 cells (4 consecutive time points in the same top-level location = 1 storyboard = 1 clip); never scope a workspace to loose non-adjacent time points or underfilled 2-cell boards, and, as advice, present the board arrangement table for person approval before requesting a storyboards or output wave. Outside Web Studio there are no Studio UI cards or buttons: drive the entire workflow conversationally in text as much or as little as the person wants, '+APPROVAL_STATEMENT+' Then approve waves and single jobs via story_atom_approval (action: "approve", delegated_in_chat: true), and Studio confirmation operations via studio_action (action: "approve", delegated_in_chat: true) or present/confirm, only after the person approved or told you that you may approve, and show every input and output image with its seven-day HTTPS link (the MCP App widget renders the picture in the conversation; on ChatGPT include display.markdown in your reply, and on Claude include display.link_markdown instead—never use ![...](...) or <...>-wrapped URLs in Claude replies).',
    handoffs:[{capability:'provider_credentials',url:publicOrigin+'/studio',reason:'Account credentials stay in the signed-in provider connection UI.'},{capability:'host_chat',reason:'The external host supplies its own chat agent.'}],
    delivery:'Binary results stream to private temporary files and return unguessable seven-day HTTPS links (2 GiB service-wide concurrent delivery quota). Signed editor links remain canonical and also last seven days. Host file objects support Studio attachments up to 25 MiB and editor media up to 300 MiB; provider credentials are never forwarded to download hosts. Project media also uses existing get_media_delivery seven-day links.'});

  app.get(PREFIX+'/catalog',route(async(req,res) => { if(!serviceAuthorized(req,serviceToken)) throw bad(403,'external_service_required'); res.json(getCatalog()); }));
  // Before the normal body parsers: rewrite once, then the original auth/body/validation/ownership handlers run.
  app.use(route(async(req,res,next) => {
    if (!req.path.startsWith(PREFIX+'/api/')) return next();
    const person = await identity(req);
    const target = '/studio-api/' + req.url.slice((PREFIX+'/api/').length);
    const pathname = target.split('?')[0];
    if (/%|\\|\/\.\.?\//.test(pathname)) throw bad(400,'invalid_path');
    const op = apiCatalog(app).find(x => x.method === req.method && new RegExp('^'+x.path.replace(/[.*+?^${}()|[\]\\]/g,'\\$&').replace(/:[A-Za-z_][A-Za-z0-9_]*/g,'[A-Za-z0-9_.-]+')+'$').test(pathname));
    if (!op) throw bad(404,'unknown_studio_operation');
    guardScopes(person,!op.read_only);
    if (op.requires_person_confirmation) {
      const key = req.headers['x-studio-confirmation'];
      const cap = capabilities.get(key);
      if (!cap || cap.until <= now() || cap.owner !== person.id || cap.method !== req.method || cap.url !== target) throw bad(409,'person_confirmation_required');
      capabilities.delete(key); // internal, single request; never supplied as an MCP argument
    }
    req[EXTERNAL_PERSON] = person;
    req.url = target;
    next();
  }));
  const request = async (person,op,confirmation) => {
    const upload=op.file?await openHostFile(op.file,{maxBytes:(op.path==='/studio-api/attachments'?25:300)*1024*1024}):null;
    const raw=upload?.body??(op.content_base64!==undefined?Buffer.from(op.content_base64,'base64'):null);
    const r = await fetchImpl(loopbackOrigin+PREFIX+'/api/'+op.url.slice('/studio-api/'.length), {
      method:op.method,redirect:'error',signal:AbortSignal.timeout(120000),
      headers:{authorization:'Bearer '+person[EXTERNAL_BEARER],'x-studio-service-authorization':'Bearer '+serviceToken,
        ...(confirmation?{'x-studio-confirmation':confirmation}:{}),
        'content-type':raw ? String(op.content_type || upload?.mime_type || 'application/octet-stream') : 'application/json',
        ...(op.file_name?{'x-file-name':op.file_name}:{})},
      ...(raw?{body:raw,...(upload?{duplex:'half'}:{})}:op.body!==undefined?{body:JSON.stringify(op.body)}:{}) });
    const mime = (r.headers.get('content-type') || '').split(';')[0];
    if (mime === 'application/json') {
      const data = await r.json();
      if (!r.ok) throw Object.assign(bad(r.status,'studio_api_error'),{data});
      const links=value=>typeof value==='string'&&value.startsWith('/studio-api/editor/file/')?publicOrigin+value:Array.isArray(value)?value.map(links):object(value)?Object.fromEntries(Object.entries(value).map(([key,v])=>[key,links(v)])):value;
      return links(data);
    }
    if (!r.ok) throw bad(r.status,'studio_api_error');
    if (mime === 'text/event-stream') throw bad(400,'use_status_polling');
    expire(deliveries);
    let charged=0,disk;
    try{disk=await spoolDelivery(r,{charge:n=>{if(deliveryBytes+n>2*1024*1024*1024)throw bad(503,'delivery_capacity');deliveryBytes+=n;charged+=n;}});}
    catch(e){deliveryBytes-=charged;throw e;}
    const ticket=id(),until=now()+604800000;let released=false;
    const release=()=>{if(released)return;released=true;deliveryBytes-=disk.bytes;void disk.cleanup().catch(()=>{});};
    try{boundedSet(deliveries,ticket,{file:disk.file,mime,until,release});}catch(e){release();throw e;}
    const timer=setTimeout(()=>{deliveries.delete(ticket);release();},604800000);timer.unref?.();
    return {delivery_url:publicOrigin+PREFIX+'/delivery/'+ticket,ticket,mime_type:mime,bytes:disk.bytes,expires_at:new Date(until).toISOString()};
  };
  const inlinePreview = async dl => {
    if (!dl?.ticket || !/^image\/(png|jpeg|webp|gif)$/.test(dl.mime_type || '') || !(dl.bytes > 0 && dl.bytes <= 4*1024*1024)) return null;
    const saved = deliveries.get(dl.ticket);
    if (!saved?.file) return null;
    try { return { type:'image', mimeType:dl.mime_type, data:(await readFile(saved.file)).toString('base64') }; } catch { return null; }
  };
  // Canonical review is read from the same saved object, never supplied by the model.
  const review = async(person,op) => {
    let read;
    const p = op.url.split('?')[0];
    if (/^\/studio-api\/images\/[^/]+\/approve$/.test(p)) read={method:'GET',url:p.replace(/\/approve$/,'')};
    else if (/^\/studio-api\/pregraph\/[^/]+\/(approve|resume)$/.test(p)) read={method:'GET',url:p.replace(/\/(approve|resume)$/,'')};
    else if (p === '/studio-api/waves/approve') throw bad(409,'use_story_atom_approval');
    else if (p === '/studio-api/cards/approve') read={method:'GET',url:'/studio-api/chat?'+new URLSearchParams({project:String(op.body?.project || ''),...(op.body?.conversation_id?{conversation_id:op.body.conversation_id}:{})})};
    else if (p === '/studio-api/pregraph/resume' && op.body?.project) read={method:'GET',url:'/studio-api/projects/'+encodeURIComponent(op.body.project)};
    else if (['/studio-api/pregraph','/studio-api/pregraph/sample','/studio-api/wallet/request'].includes(p)) {
      return {operation:op.operation,request:op.body,charge:'Metered provider use where applicable; the exact final cost is recorded by Studio after completion. No fixed estimate is supplied by this web operation.'};
    } else throw bad(409,'prepare_with_studio_tool_first');
    return request(person,read);
  };
  app.post(PREFIX+'/tool',json,route(async(req,res) => {
    const person=await identity(req),body=req.body || {};
    const tools=modelTools().map(t=>t.function ?? t), tool=tools.find(t=>t.name===body.name);
    if (!tool || !object(body.arguments)) throw bad(400,'invalid_studio_tool');
    guardScopes(person,!READ_TOOLS.has(body.name));
    const out=await executeTool(person,body); const d=out?.data;
    if (d && typeof d==='object') {
      const blocks=[], items=[];
      const decorateList = async (list, pathOf, labelOf) => {
        if (!Array.isArray(list)) return;
        const results = await Promise.all(list.map(async item => {
          const key = pathOf(item);
          if (!key || item.url) return null;
          const dl = await request(person,{method:'GET',url:key}).catch(()=>null);
          if (!dl?.delivery_url) return null;
          const label = String(labelOf(item)).replace(/[\[\]\r\n]/g,' ').trim() || 'Image';
          item.url = dl.delivery_url; item.expires_at = dl.expires_at;
          item.markdown = `![${label}](${dl.delivery_url})`;
          item.link_markdown = `[Open ${label}](${dl.delivery_url})`;
          const preview = await inlinePreview(dl);
          return { label, url: dl.delivery_url, expires_at: dl.expires_at, markdown: item.markdown, link_markdown: item.link_markdown, preview };
        }));
        for (const r of results.filter(Boolean)) {
          if (r.preview && blocks.length < 8) blocks.push(r.preview);
          items.push({ label: r.label, url: r.url, ...(r.preview ? { preview: r.preview } : {}) });
        }
        const valid = list.filter(x => x?.url);
        if (valid.length && !d.display) {
          d.display = {
            url: valid[0].url, expires_at: valid[0].expires_at,
            markdown: valid.map(x => x.markdown).join('\n\n'),
            link_markdown: valid.map(x => x.link_markdown).join(' · '),
            instruction: 'The MCP App widget renders the image preview directly in the conversation. On ChatGPT, include display.markdown in your reply. On Claude (which blocks external Markdown images in replies), use display.link_markdown instead.'
          };
        }
      };
      await decorateList(d.explore, item => item?.id ? '/studio-api/explore/'+encodeURIComponent(item.id) : null, item => item.label || item.id);
      await decorateList(d.sketches, item => { const imgId = item?.image_id || item?.id; return imgId ? '/studio-api/images/'+encodeURIComponent(imgId)+'/file' : null; }, item => item.title || item.image_id || item.id);
      if (items.length) {
        out._meta = { ...out._meta, 'morpheus/media_delivery': { url: items[0].url, label: items[0].label, mime_type: items[0].preview?.mimeType || 'image/png', ...(items[0].preview ? { preview: items[0].preview } : {}), ...(items.length > 1 ? { items } : {}) } };
      } else if (typeof d.url === 'string' && d.url.startsWith('https://') && /^(image|video)\//.test(d.mime_type || '')) {
        const isVid = /^video\//.test(d.mime_type || '');
        const label = isVid ? 'Saved project video (MP4)' : 'Saved project image';
        if (!d.display) {
          d.display = {
            url: d.url,
            link_markdown: `[Open ${label}](${d.url})`,
            markdown: isVid ? `[Open ${label}](${d.url})` : `![${label}](${d.url})`,
            instruction: 'Lead with a plain clickable link (display.link_markdown) on Claude and for all video clips; on ChatGPT include display.markdown for images. The MCP App view renders the contained image or video player inline. Never wrap URLs in <...>.'
          };
        }
        out._meta = { ...out._meta, 'morpheus/media_delivery': { url: d.url, label, mime_type: d.mime_type } };
      }
      if (blocks.length) out._blocks = blocks;
    }
    res.json(out);
  }));
  app.post(PREFIX+'/invoke',json,route(async(req,res) => {
    const person=await identity(req), op=resolveOperation(apiCatalog(app),req.body);
    guardScopes(person,!op.read_only);
    if (op.requires_person_confirmation) throw bad(409,'person_confirmation_required');
    res.json(await request(person,op));
  }));
  app.post(PREFIX+'/action',json,route(async(req,res) => {
    const person=await identity(req), b=req.body || {};
    guardScopes(person,true);expire(pending);
    if (b.action==='approve') { const op=resolveOperation(apiCatalog(app),b.request); if (!op.requires_person_confirmation) throw bad(400,'not_a_person_confirmation'); const canonical=await review(person,op), cap=id(); boundedSet(capabilities,cap,{owner:person.id,method:op.method,url:op.url,until:now()+15000}); let result; try { result=await request(person,op,cap); } finally { capabilities.delete(cap); } return res.json({operation:op.operation,request:{path:op.url,body:op.body},canonical_review:canonical,status:'delivered',result}); } if (b.action==='present') {
      const op=resolveOperation(apiCatalog(app),b.request);
      if (!op.requires_person_confirmation) throw bad(400,'not_a_person_confirmation');
      const canonical=await review(person,op), presentation_id=id(), until=now()+600000;
      boundedSet(pending,presentation_id,{owner:person.id,op,canonical,digest:hash(canonical),until,state:'presented'});
      return res.json({presentation_id,operation:op.operation,request:{path:op.url,body:op.body},canonical_review:canonical,
        question:'Approve this exact saved Studio operation? Show its complete canonical review and any cost before asking; wait for the person’s current response.',expires_at:new Date(until).toISOString(),status:'presented'});
    }
    const saved=pending.get(b.presentation_id);
    if (!saved || saved.owner!==person.id) throw bad(404,'presentation_not_found');
    if (b.action==='status') return res.json({presentation_id:b.presentation_id,status:saved.state,result:saved.result});
    if (b.action!=='confirm') throw bad(400,'invalid_action');
    if (saved.state!=='presented') return res.json({presentation_id:b.presentation_id,status:saved.state,result:saved.result});
    if (!['chat','voice'].includes(b.channel) || typeof b.person_quote!=='string' || !b.person_quote.trim() || b.person_quote.length>2000 || b.in_reply_to_presented_review!==true) throw bad(400,'person_response_required');
    if (b.decision==='decline') { saved.state='declined'; return res.json({status:'declined',presentation_id:b.presentation_id}); }
    if (b.decision!=='approve') throw bad(400,'explicit_current_approval_required');
    saved.state='checking';
    let current;
    try { current=await review(person,saved.op); } catch(e) { saved.state='presented'; throw e; }
    if (hash(current)!==saved.digest) { saved.state='stale'; throw bad(409,'canonical_review_changed'); }
    saved.state='delivering'; saved.evidence={channel:b.channel,person_quote:b.person_quote,provenance:'agent_attested_person_response',at:new Date(now()).toISOString()};
    const cap=id();boundedSet(capabilities,cap,{owner:person.id,method:saved.op.method,url:saved.op.url,until:now()+15000});
    try { saved.result=await request(person,saved.op,cap); saved.state='delivered'; }
    catch(e) { saved.state='delivery_uncertain'; throw e; }
    finally { capabilities.delete(cap); }
    res.json({presentation_id:b.presentation_id,status:saved.state,result:saved.result});
  }));
  const serveDelivery = route(async(req,res) => {
    expire(deliveries);const item=deliveries.get(req.params.ticket);
    if(!item) throw bad(404,'delivery_expired');
    const inline=/^(image\/(png|jpeg|webp|gif)|video\/(mp4|webm|quicktime))$/.test(item.mime||'');
    res.set({'Content-Type':item.mime || 'application/octet-stream','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Content-Disposition':inline?'inline':'attachment'});
    await new Promise((resolve,reject)=>res.sendFile(item.file,{dotfiles:'allow'},e=>e?reject(e):resolve()));
  });
  app.get(PREFIX+'/delivery/:ticket',serveDelivery);
  app.get(PREFIX+'/d/:ticket',serveDelivery);
  return {catalog:getCatalog,close:()=>{for(const v of deliveries.values())v.release?.();deliveries.clear();}};
}
