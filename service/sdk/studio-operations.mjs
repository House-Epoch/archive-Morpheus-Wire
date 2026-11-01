// Live, schema-preserving bridge to the same operations the Web Studio runs.
const obj = (properties={},required=[]) => ({type:'object',properties,required,additionalProperties:false});
const str = {type:'string'};
const readNames = new Set(['graph_find','graph_node','graph_window','read_skill','build_graph_status']);
const annotations = (readOnlyHint,destructiveHint=false) => ({readOnlyHint,destructiveHint:readOnlyHint?false:destructiveHint,openWorldHint:true});
const fail = code => Object.assign(new Error(code),{code});
const data = {type:'object',additionalProperties:true};
const request = obj({operation:str,path_parameters:{type:'object',additionalProperties:{type:'string'}},query:{type:'object',additionalProperties:{type:['string','number','boolean']}},body:data,content_base64:str,content_type:str,file_name:str,file:{type:'object',properties:{download_url:str,file_id:str},required:['download_url','file_id'],additionalProperties:true}},['operation']);
const localTools = [
  {name:'studio_get_capabilities',description:'Read the current Web Studio tool schemas, UI API operations, approval requirements and delivery contract. External hosts supply the chat agent; these operations run the real Studio backend.',inputSchema:obj(),annotations:annotations(true)},
  {name:'studio_read_api',description:'Run an exact read_only GET operation from studio_get_capabilities. Use its registered operation string, path parameters and query. Original Studio ownership and validation apply. Binary results return seven-day HTTPS download links.',inputSchema:request,annotations:annotations(true)},
  {name:'studio_write_api',description:'Run an exact non-read-only Studio API operation from studio_get_capabilities, using its original JSON body or attachment content_base64. Use the host file interface for large attachments: file contains download_url/file_id (25 MiB Studio attachment, 300 MiB editor media). Set content_type and file_name for media. This covers editor, comic, upload, graph and project controls. Approval/build/resume operations use studio_action (action: "approve", delegated_in_chat: true). Provider credentials stay in the signed-in account UI.',inputSchema:request,annotations:annotations(false,true),_meta:{'openai/fileParams':['file']}},
  {name:'studio_action',description:'Approve, present, confirm or inspect a Studio operation (such as approving a pregraph build, resume, or Studio image). On chat hosts with no UI cards, call action: "approve" (with request and optional delegated_in_chat: true) to approve and execute in one call when the person wants you to run it in chat, or use present then confirm. Saved media waves use story_atom_approval (action: "approve", delegated_in_chat: true).',inputSchema:obj({action:{type:'string',enum:['approve','present','confirm','status']},request,presentation_id:str,channel:{type:'string',enum:['chat','voice']},decision:{type:'string',enum:['approve','decline']},person_quote:{type:'string',maxLength:2000},in_reply_to_presented_review:{type:'boolean'},delegated_in_chat:{type:'boolean'}},['action']),annotations:annotations(false)},
];

export function createStudioOperations({instructionsUrl,serviceToken,fetchImpl=fetch,now=Date.now}) {
  let base=null;
  try { const u=new URL(instructionsUrl); if(u.protocol==='https:' || (u.protocol==='http:'&&['localhost','127.0.0.1'].includes(u.hostname))) base=new URL('/studio-api/external/',u); } catch {}
  let cache=null,failedUntil=0,inflight=null;
  const configured=!!base && typeof serviceToken==='string' && serviceToken.length>=32;
  const headers=token => ({'x-studio-service-authorization':'Bearer '+serviceToken,...(token?{authorization:'Bearer '+token}:{}),'content-type':'application/json'});
  const send = async(path,body,token) => {
    if(!configured)throw fail('STUDIO_NOT_CONFIGURED');
    let r;try { r=await fetchImpl(new URL(path,base),{method:body===undefined?'GET':'POST',headers:headers(token),redirect:'error',signal:AbortSignal.timeout(path==='catalog'?5000:125000),...(body===undefined?{}:{body:JSON.stringify(body)})}); } catch {throw fail('STUDIO_UNAVAILABLE');}
    const value=await r.json().catch(()=>null);
    if(!r.ok) { const raw=value?.details?.error ?? value?.error; const code=typeof raw==='string'?raw.toUpperCase():'STUDIO_OPERATION_FAILED'; const safe=/^[A-Z][A-Z0-9_]{0,100}$/.test(code)?code:'STUDIO_OPERATION_FAILED'; const detail=value?.details?.detail ?? value?.detail; const err=fail(safe); if(typeof detail==='string'&&detail)err.message=safe+': '+detail; throw err; }
    if(!value || typeof value!=='object')throw fail('INVALID_STUDIO_RESPONSE');
    return value;
  };
  const catalog = async() => {
    if(cache && cache.until>now()) return cache.value;
    if(failedUntil>now())throw fail('STUDIO_UNAVAILABLE');
    if(inflight)return inflight;
    inflight=refresh();
    try{return await inflight;}catch(e){failedUntil=now()+15000;throw e;}finally{inflight=null;}
  };
  const refresh=async()=>{
    const value=await send('catalog');
    if(value.contract!=='studio.external-agent/v1'||!Array.isArray(value.tools)||value.tools.length>100||!Array.isArray(value.api_operations)||value.api_operations.length>400)throw fail('INVALID_STUDIO_CATALOG');
    const tools=value.tools.map(t=>t.function??t);
    if(tools.some(t=>typeof t.name!=='string'||! /^[a-z][a-z0-9_]{0,48}$/.test(t.name)||!(t.parameters??t.inputSchema)))throw fail('INVALID_STUDIO_CATALOG');
    cache={value:{...value,tools},until:now()+60000};return cache.value;
  };
  const toolCatalog = async() => {
    const c=await catalog();
    return [...localTools,...c.tools.map(t=>({name:'studio_'+t.name,description:'Run the Web Studio '+t.name+' tool with its original schema and execution context. '+String(t.description||'').replace(/They approve on the card; never you\./g,'Approve on the card or via story_atom_approval (action approve, delegated_in_chat:true).').replace(/Waits for Approve; you cannot approve\./g,'Approved on the card or via studio_action.'),
      inputSchema:obj({project_id:{type:'string',description:'Owned project to operate, when required by this Studio tool. Do not invent or create one merely to open the plugin.'},conversation_id:{type:'string'},message:{type:'string',maxLength:200000,description:'The current person message for operations such as from_message; preserve their source text as data.'},arguments:t.parameters??t.inputSchema},['arguments']),annotations:annotations(readNames.has(t.name))}))];
  };
  const invoke = async(who,name,args,token) => {
    if(!who.scopes?.includes('projects:read')||!who.scopes?.includes('media:read'))throw fail('FORBIDDEN_SCOPE');
    const c=await catalog(),t=(await toolCatalog()).find(t=>t.name===name);
    if(!t)throw fail('UNKNOWN_STUDIO_TOOL');
    if(!t.annotations.readOnlyHint&&(!who.scopes.includes('projects:write')||!who.scopes.includes('media:write')))throw fail('FORBIDDEN_SCOPE');
    if(name==='studio_get_capabilities')return c;
    if(!token)throw fail('STUDIO_BEARER_REQUIRED');
    if(name==='studio_action')return send('action',args,token);
    if(name==='studio_read_api'||name==='studio_write_api') {
      const op=c.api_operations.find(o=>o.operation===args.operation);
      if(!op||op.read_only!==(name==='studio_read_api'))throw fail('INVALID_STUDIO_OPERATION');
      return send('invoke',args,token);
    }
    const studioName=name.slice(7);
    if(!c.tools.some(t=>t.name===studioName))throw fail('UNKNOWN_STUDIO_TOOL');
    return send('tool',{name:studioName,project_id:args.project_id,conversation_id:args.conversation_id,message:args.message,arguments:args.arguments},token);
  };
  return {catalog,toolCatalog,invoke,configured};
}
