import {registerFourTools} from './four-tools.js';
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
 registerFourTools(server,{storage});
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
  const hasTools=response.includes('storyatom_contract')&&response.includes('storyatom_pack')&&response.includes('storyatom_unpack_commit')&&response.includes('storyatom_advance_time');
  const projectResponse=await call('tools/call',3,{name:'list_story_projects',arguments:{}});
  const canList=projectResponse.includes('Verification Sample: The Memory Light');
  const graphResponse=await call('tools/call',4,{name:'query_story_graph',arguments:{project_id:'273b43c7-1da5-4f23-935c-5f03b83846ed',revision:1}});
  const graphRead=graphResponse.includes('Memories fuel the light')&&graphResponse.includes('Mara, the lighthouse keeper')&&graphResponse.includes('graph_revision');
  const contextResponse=await call('tools/call',5,{name:'get_story_context',arguments:{project_id:'273b43c7-1da5-4f23-935c-5f03b83846ed',revision:1,root_id:'aaaaaaaa-0000-4000-8000-000000000005',depth:2,limit:10,viewer_mode:'author'}});
  const contextRead=contextResponse.includes('canonical_nodes')&&contextResponse.includes('Memories fuel the light')&&contextResponse.includes('Mara, the lighthouse keeper');
  console.log(JSON.stringify({event:'storyatom_mcp_probe',ok:hasTools&&canList&&graphRead&&contextRead,discovery:hasTools,list_projects:canList,pinned_graph_read:graphRead,linked_context_read:contextRead}));
 }catch(e){console.error(JSON.stringify({event:'storyatom_mcp_probe',ok:false,error:/^[A-Z_]+$/.test(e?.message??'')?e.message:'PROBE_FAILED'}));}
});
