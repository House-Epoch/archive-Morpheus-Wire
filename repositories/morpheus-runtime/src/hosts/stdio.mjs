#!/usr/bin/env node
import {createInterface} from 'node:readline';
import {createConnectedDispatcher} from './connected-host.mjs';
import {createMcpHost} from './mcp.mjs';

const dispatcher=createConnectedDispatcher({baseUrl:process.env.MORPHEUS_RUNTIME_URL,token:process.env.MORPHEUS_BEARER_TOKEN});
const projectId=process.env.MORPHEUS_PROJECT_ID;
const jobScopedTools=process.env.MORPHEUS_SCOPED_TOOLS?.split(',').map(s=>s.trim()).filter(Boolean);
const host=createMcpHost({dispatcher,authContext:{projectId,jobScopedTools}});
const send=(body)=>process.stdout.write(JSON.stringify(body)+'\n');
const lines=createInterface({input:process.stdin,crlfDelay:Infinity});
for await(const line of lines) {
  let request;
  try {request=JSON.parse(line);} catch {send({jsonrpc:'2.0',id:null,error:{code:-32700,message:'Invalid JSON'}});continue;}
  if (!request || request.jsonrpc!=='2.0' || typeof request.method!=='string') {
    send({jsonrpc:'2.0',id:null,error:{code:-32600,message:'Invalid JSON-RPC request'}});continue;
  }
  if (request.id===undefined) continue;
  if (request.method==='ping') {send({jsonrpc:'2.0',id:request.id,result:{}});continue;}
  if (request.method==='tools/call' && projectId && request.params?.arguments?.projectId!==projectId) {
    send({jsonrpc:'2.0',id:request.id,error:{code:-32602,message:'This session is bound to another project'}});continue;
  }
  send(await host.handleRpcMessage(request));
}
