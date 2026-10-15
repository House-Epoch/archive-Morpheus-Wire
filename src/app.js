import express from 'express';
import {cloudRunTool,cloudSchemas} from './cloud-workflows.js';
import {connectorCatalog} from './cloud-catalog.js';
import {randomUUID} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {McpServer} from '@modelcontextprotocol/sdk/server/mcp.js';
import {StreamableHTTPServerTransport} from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import {registerAppTool,registerAppResource,RESOURCE_MIME_TYPE} from '@modelcontextprotocol/ext-apps/server';
import {origin,applicationConfig} from './contracts.js';
import {ListToolsRequestSchema} from '@modelcontextprotocol/sdk/types.js';
import {definitions,descriptorCatalog} from './tool-catalog.js';
import {database,repository,runTool,hash} from './repository.js';
import {oauthRoutes} from './oauth.js';
const uri='ui://morpheus/workspace.html';
export function createApp({env=process.env,repo}={}){
 const config=applicationConfig(env);repo??=repository(database(env));
 const app=express();app.disable('x-powered-by');
 const counters=new Map();
 app.use((req,res,next)=>{
  const id=randomUUID();res.locals.id=id;res.set({'X-Request-Id':id,'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'});
  const start=Date.now();res.on('finish',()=>{if(env.NODE_ENV!=='test')console.log(JSON.stringify({event:'request',id,method:req.method,route:req.route?.path||'unmatched',status:res.statusCode,ms:Date.now()-start}));});
  // No proxy-header trust: deployment ingress must preserve this bound.
  if(req.path.startsWith('/oauth')||req.path==='/mcp'){
   const now=Date.now(),key=req.ip+':'+(req.path==='/mcp'?'tools':'oauth');
   for(const [k,v] of counters)if(v.until<now)counters.delete(k);
   if(counters.size>=10000&&!counters.has(key))return res.status(429).json({error:'rate_limited'});
   const c=counters.get(key)||{n:0,until:now+60000};c.n++;counters.set(key,c);
   if(c.n>(req.path==='/mcp'?120:40))return res.status(429).set('Retry-After','60').json({error:'rate_limited'});
  }next();
 });
 app.use(express.json({limit:'2mb'}));app.use(express.urlencoded({extended:false,limit:'16kb'}));
 const {issuer,resource}=oauthRoutes(app,repo,env,config);
 const authChallenge='Bearer resource_metadata="'+issuer+'/.well-known/oauth-protected-resource", scope="projects:read projects:write media:read media:write", error="invalid_token", error_description="Connect or reconnect: token missing, expired, revoked, wrong resource, or insufficient scope."';
 app.get(['/health','/healthz'],(_q,s)=>s.json({status:'ok',service:'morpheus-cloud-mcp',version:'0.3.0'}));
 app.get('/readyz',async(_q,s)=>{const ready=await repo.ready().catch(()=>false);s.status(ready?200:503).json({status:ready?'ready':'unavailable'});});
 app.get('/',(_q,s)=>s.type('text').send('Morpheus Wire Cloud MCP: authenticated workspace and host-assisted planning. Provider dispatch is not enabled.'));
 app.get('/connection-catalog',(_q,s)=>s.set('Access-Control-Allow-Origin','*').json(connectorCatalog(env,issuer)));
 app.use('/widget',express.static(new URL('../dist',import.meta.url).pathname.replace(/^\/([A-Za-z]:)/,'$1'),{index:false,dotfiles:'deny',fallthrough:false}));
 function serverFor(token,requestId){
  const server=new McpServer({name:'morpheus-cloud-mcp',version:'0.3.0'});
  const domains=[issuer,...(env.SUPABASE_URL?[origin(env.SUPABASE_URL)]:[])];
  const ui={csp:{connectDomains:domains,resourceDomains:domains},prefersBorder:true};
  registerAppResource(server,'Morpheus workspace',uri,{_meta:{ui}},async()=>({
   contents:[{uri,mimeType:RESOURCE_MIME_TYPE,text:await readFile(new URL('../dist/widget.html',import.meta.url),'utf8'),_meta:{ui}}]}));
  for(const {name,...definition} of definitions){
   const callback=async(input)=>{
    if(name==='service_status'){
     const data={status:'online',authenticated:Boolean(token),capabilities:definitions.map(d=>d.name),version:'0.3.0',provider_dispatch:false,native_engine_execution:false,
      note:'Authenticated project workspace and pinned host-assisted workflow planning are available. Provider OAuth, paid dispatch, native Story Atom execution and output-quality parity are not implemented or verified.'};
     return {content:[{type:'text',text:JSON.stringify(data)}],structuredContent:data};
    }
    if(!token)return {isError:true,content:[{type:'text',text:'Connect your Morpheus account.'}],_meta:{'mcp/www_authenticate':[authChallenge]}};
    try{
     const execute=Object.hasOwn(cloudSchemas,name)?cloudRunTool:runTool;
     const {data,meta}=await execute(repo,token,name,input,resource);
     if(env.NODE_ENV!=='test')console.log(JSON.stringify({event:'tool',request_id:requestId,tool:name,outcome:'ok',project_id:data.project_id||(data.manifest?data.id:undefined),asset_id:data.asset_id,revision:data.project_revision||data.revision}));
     return {content:[{type:'text',text:JSON.stringify(data)}],structuredContent:data,_meta:{...meta,request_id:requestId}};
    }catch(error){
     if(env.NODE_ENV!=='test')console.log(JSON.stringify({event:'tool_failed',request_id:requestId,tool:name,outcome:'error',category:error.category||'internal',code:error.code}));
     if(error.status===401||error.code==='28000')return {isError:true,content:[{type:'text',text:'Authorization expired, audience invalid or scope missing.'}],_meta:{'mcp/www_authenticate':[authChallenge]}};
     return {isError:true,content:[{type:'text',text:safeError(error)}],_meta:{request_id:requestId,error_category:error.category||'internal'}};
    }
   };
   if(definition._meta.ui)registerAppTool(server,name,definition,callback);
   else server.registerTool(name,definition,callback);
  }
  server.server.setRequestHandler(ListToolsRequestSchema,async()=>({tools:descriptorCatalog()}));
  return server;
 }
 app.all('/mcp',async(req,res)=>{
  const header=req.get('authorization');const match=/^Bearer ([A-Za-z0-9_-]{43})$/.exec(header||'');const token=match?.[1];
  if(header){try{if(!token)throw Error();await repo.owner(token,null,resource);}catch{return res.status(401).set('WWW-Authenticate',authChallenge).json({error:'invalid_token'});}}
  // Missing auth may discover the server; private handlers always challenge.
  if(!header&&req.body?.method==='tools/call'&&req.body?.params?.name!=='service_status')
   return res.status(401).set('WWW-Authenticate',authChallenge).json({error:'authorization_required'});
  if(token){
   const now=Date.now(),key='user:'+hash(token),c=counters.get(key)||{n:0,until:now+60000};
   if(c.until<now){c.n=0;c.until=now+60000;}
   c.n++;counters.set(key,c);if(c.n>90)return res.status(429).set('Retry-After','60').json({error:'rate_limited'});
  }
  const server=serverFor(token,res.locals.id);const transport=new StreamableHTTPServerTransport({sessionIdGenerator:undefined,enableJsonResponse:true});
  let closed=false;const close=()=>{if(closed)return;closed=true;void transport.close().catch(()=>{});void server.close().catch(()=>{});};
  res.on('close',close);
  try{await server.connect(transport);await transport.handleRequest(req,res,req.body);}
  catch{if(!res.headersSent)res.status(500).json({jsonrpc:'2.0',error:{code:-32603,message:'Internal server error'},id:req.body?.id??null});close();}
 });
 app.use((error,_q,res,_next)=>{
  const status=error.name==='ZodError'?400:error.status||400;
  if(!res.headersSent)res.status(status).json({error:safeError(error)});
 });
 return app;
}
export function safeError(error){
 if(error.name==='ZodError')return 'invalid_request';
 const m=String(error.message||'');
 return publicErrors.has(m)?m:'Operation failed; retry or reconnect. Reference: request ID.';
}
const publicErrors=new Set(['unauthorized','invalid_request','invalid_client','invalid_grant','invalid_scope','invalid_target','invalid_offset','invalid_idempotency_key','invalid_onboarding','invalid_path','invalid_graph','invalid_cid','invalid_filename','not_found','idempotency_conflict','project_revision_conflict','document_revision_conflict','selection_revision_conflict','dangling_edge','storage_object_mismatch','media_not_ready','onboarding_immutable_v02','cid_key_mismatch','graph_too_large','unknown_action']);
