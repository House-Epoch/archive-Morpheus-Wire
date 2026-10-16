import express from 'express';
import { randomUUID } from 'node:crypto';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { z } from 'zod';
import { pack, unpack } from './jev.js';
import { LEVELS, validateNode, validateEdge, traverse } from './graph.js';
import { createStorage } from './storage.js';

const storage=createStorage();
const app = express();
app.disable('x-powered-by');
app.use(express.json({limit:'128kb'}));
app.get('/healthz', (_req,res)=>res.json({ok:true,service:'storyatom-cloud-mcp',mode:'graph-core',persistence_configured:storage.configured}));
app.get('/readyz',async(_req,res)=>{try{const status=await storage.call('status');res.json({ready:true,storage:status.storage,schema_version:status.schema_version});}catch{res.status(503).json({ready:false});}});

function createServer() {
 const delegate=async (action,input)=>{try{return {content:[{type:'text',text:JSON.stringify(await storage.call(action,input))}]};}catch(e){return {isError:true,content:[{type:'text',text:JSON.stringify({ok:false,error:/^[A-Z_]+$/.test(e?.message??'')?e.message:'STORAGE_FAILED'})}]};}};
 const server = new McpServer({name:'storyatom-cloud-mcp',version:'0.1.0'});
 server.tool('storyatom_contract', 'Read the canonical six-level ontology and current prototype capabilities.', {}, async()=>({content:[{type:'text',text:JSON.stringify({levels:LEVELS,phase:'prototype',persistence_configured:storage.configured,jev:false})}]}));
 server.tool('validate_story_node','Validate a proposed node without writing it.',{node:z.object({id:z.string(),project_id:z.string(),type:z.string(),level:z.number(),time_ref:z.string().optional(),time_status:z.string().optional()})},async({node})=>({content:[{type:'text',text:JSON.stringify(validateNode(node))}]}));
 server.tool('validate_story_edge','Validate a proposed edge without writing it.',{edge:z.object({source_id:z.string(),target_id:z.string(),type:z.string()})},async({edge})=>({content:[{type:'text',text:JSON.stringify(validateEdge(edge))}]}));
 server.tool('preview_graph_traversal','Read-only bounded traversal of a supplied graph. No persistence or inferred canon.',{graph:z.object({nodes:z.array(z.object({id:z.string()}).passthrough()).max(500),edges:z.array(z.object({source_id:z.string(),target_id:z.string(),type:z.string()}).passthrough()).max(2000)}),start_id:z.string(),depth:z.number().int().min(0).max(12).default(3),limit:z.number().int().min(1).max(1000).default(100)},async({graph,start_id,depth,limit})=>({content:[{type:'text',text:JSON.stringify(traverse(graph,start_id,{depth,limit}))}]}));

 server.tool('list_story_projects','List canonical projects owned by the authenticated development subject.',{},async()=>delegate('list_projects',{}));
 server.tool('create_story_project','Create a scoped canonical project with an idempotency key.',{name:z.string().min(1).max(200),request_key:z.string().min(1).max(128)},async input=>delegate('create_project',input));
 server.tool('propose_story_changes','Propose nodes, time references or edges, without committing.',{project_id:z.string().uuid(),base_revision:z.number().int().min(0),request_key:z.string().min(1).max(128),evidence:z.object({reference:z.string().min(1).max(2000),kind:z.enum(['user','source','fixture']).optional()}),changes:z.object({time_refs:z.array(z.any()).max(50).optional(),nodes:z.array(z.any()).max(100).optional(),edges:z.array(z.any()).max(200).optional()})},async input=>delegate('propose',input));
 server.tool('commit_story_changes','Atomically accept a proposal at the expected revision.',{project_id:z.string().uuid(),proposal_id:z.string().uuid(),expected_revision:z.number().int().min(0),review_note:z.string().max(4000).optional()},async input=>delegate('commit',input));
 server.tool('get_story_revision','Get a canonical project revision.',{project_id:z.string().uuid(),revision:z.number().int().min(0).optional()},async input=>delegate('revision',input));
 server.tool('query_story_graph','Read a revision-pinned canonical graph snapshot.',{project_id:z.string().uuid(),revision:z.number().int().min(0).optional()},async input=>delegate('snapshot',input));
 server.tool('get_story_context','Retrieve bounded, hierarchy-ordered canonical facts connected to a root. Author mode only until time-indexed viewer disclosure is implemented.',{project_id:z.string().uuid(),revision:z.number().int().min(0).optional(),root_id:z.string().uuid(),depth:z.number().int().min(0).max(8).default(3),limit:z.number().int().min(1).max(100).default(50),viewer_mode:z.enum(['author']).default('author')},async input=>{
   try{
    const graph=await storage.call('snapshot',{project_id:input.project_id,revision:input.revision});
    const result=traverse(graph,input.root_id,{depth:input.depth,limit:input.limit});
    const nodes=[...result.nodes].sort((a,b)=>a.level-b.level||String(a.id).localeCompare(String(b.id)));
    return {content:[{type:'text',text:JSON.stringify({project_id:graph.project_id,graph_revision:graph.graph_revision,root_id:input.root_id,viewer_mode:'author',canonical_nodes:nodes,canonical_edges:result.edges,missing:result.missing,complete:result.complete,content_hash:graph.content_hash,provenance:'canonical',notes:'Only linked canonical facts are returned; missing references are not invented.'})}]};
   }catch(e){return {isError:true,content:[{type:'text',text:JSON.stringify({ok:false,error:/^[A-Z_]+$/.test(e?.message??'')?e.message:'CONTEXT_UNAVAILABLE'})}]};}
  });
 server.tool('archive_story_text','Archive immutable original text.',{project_id:z.string().uuid(),graph_revision:z.number().int().min(0),request_key:z.string().min(1).max(128),kind:z.enum(['source','expression']),content:z.string().max(100000),evidence:z.object({reference:z.string().min(1).max(2000)})},async input=>delegate('archive_write',input));
 server.tool('get_story_archive','Recover archived original text.',{project_id:z.string().uuid(),archive_id:z.string().uuid()},async input=>delegate('archive_read',input));
 const decisionInput={state:z.string().min(1).max(12000)};
 server.tool('pack_story_context','JEV advisory context routing and sensitivity. Does not read or modify canonical graph.',decisionInput,async({state})=>{const result=await pack({state});return {isError:!result.ok,content:[{type:'text',text:JSON.stringify(result)}]};});
 server.tool('unpack_story_output','JEV advisory change classification and ripple risk. Never commits canonical writes.',decisionInput,async({state})=>{const result=await unpack({state});return {isError:!result.ok,content:[{type:'text',text:JSON.stringify(result)}]};});
 return server;
}
app.post('/mcp',async(req,res)=>{
 const token=process.env.DEV_MCP_TOKEN;
 if (!token || req.get('authorization')!==`Bearer ${token}`) return res.status(401).json({error:'UNAUTHORIZED'});
 const server=createServer();
 const transport=new StreamableHTTPServerTransport({sessionIdGenerator:undefined});
 res.on('close',()=>{void transport.close();void server.close();});
 try {await server.connect(transport);await transport.handleRequest(req,res,req.body);}catch(e){if(!res.headersSent)res.status(500).json({error:'MCP_REQUEST_FAILED',request_id:randomUUID()});}
});
app.all('/mcp',(_req,res)=>res.status(405).json({error:'METHOD_NOT_ALLOWED'}));
const port=Number(process.env.PORT||3000);
app.listen(port,'0.0.0.0',async()=>{
 console.log(JSON.stringify({event:'storyatom_started',port,persistence_configured:storage.configured}));
 try{
  const status=await storage.call('status');
  console.log(JSON.stringify({event:'storyatom_storage_probe',ok:true,storage:status.storage,schema_version:status.schema_version,effective_role:status.effective_role}));
 }catch(e){console.error(JSON.stringify({event:'storyatom_storage_probe',ok:false,error:/^[A-Z_]+$/.test(e?.message??'')?e.message:'PROBE_FAILED'}));}
 try{
  if(!process.env.DEV_MCP_TOKEN)throw new Error('MCP_TOKEN_UNAVAILABLE');
  const headers={'content-type':'application/json','accept':'application/json, text/event-stream','authorization':'Bearer '+process.env.DEV_MCP_TOKEN};
  const call=async(method,id,params)=>{const r=await fetch('http://127.0.0.1:'+port+'/mcp',{method:'POST',headers,body:JSON.stringify({jsonrpc:'2.0',id,method,params}),signal:AbortSignal.timeout(8000)});const body=await r.text();if(!r.ok||!body.includes('"result"'))throw new Error('MCP_'+method.replace('/','_').toUpperCase()+'_FAILED');return body;};
  await call('initialize',1,{protocolVersion:'2025-03-26',capabilities:{},clientInfo:{name:'storyatom-selfcheck',version:'1.0'}});
  const response=await call('tools/list',2,{});
  const hasTools=response.includes('create_story_project')&&response.includes('query_story_graph');
  const projectResponse=await call('tools/call',3,{name:'list_story_projects',arguments:{}});
  const canList=projectResponse.includes('Verification Sample: The Memory Light');
  const graphResponse=await call('tools/call',4,{name:'query_story_graph',arguments:{project_id:'273b43c7-1da5-4f23-935c-5f03b83846ed',revision:1}});
  const graphRead=graphResponse.includes('Memories fuel the light')&&graphResponse.includes('Mara, the lighthouse keeper')&&graphResponse.includes('graph_revision');
  const contextResponse=await call('tools/call',5,{name:'get_story_context',arguments:{project_id:'273b43c7-1da5-4f23-935c-5f03b83846ed',revision:1,root_id:'aaaaaaaa-0000-4000-8000-000000000005',depth:2,limit:10,viewer_mode:'author'}});
  const contextRead=contextResponse.includes('canonical_nodes')&&contextResponse.includes('Memories fuel the light')&&contextResponse.includes('Mara, the lighthouse keeper');
  console.log(JSON.stringify({event:'storyatom_mcp_probe',ok:hasTools&&canList&&graphRead&&contextRead,discovery:hasTools,list_projects:canList,pinned_graph_read:graphRead,linked_context_read:contextRead}));
 }catch(e){console.error(JSON.stringify({event:'storyatom_mcp_probe',ok:false,error:/^[A-Z_]+$/.test(e?.message??'')?e.message:'PROBE_FAILED'}));}
});
