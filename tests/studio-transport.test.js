import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {createAdapter} from '../src/sdk-adapter.js';
test('Studio calls and a full bounded upload survive the outer transport with the same caller identity',async t=>{
  const requested=[],old=AbortSignal.timeout;AbortSignal.timeout=ms=>{requested.push(ms);return new AbortController().signal;};t.after(()=>{AbortSignal.timeout=old;});
  const calls=[];
  const adapter=createAdapter({legacy:()=>{throw Error('legacy must not handle MCP');},env:{SA_INTERNAL_URL:'https://sa.test',SERVICE_TOKEN:'server-secret'},log:()=>{},fetchImpl:async(url,init)=>{calls.push({url,init});return {status:200,text:async()=>JSON.stringify({jsonrpc:'2.0',id:1,result:{forwarded:true,bytes:init.body.length}})};}});
  const server=createServer(adapter);server.listen(0,'127.0.0.1');await new Promise(r=>server.once('listening',r));t.after(()=>new Promise(r=>server.close(r)));
  const call=async(name,args={})=>{const r=await fetch('http://127.0.0.1:'+server.address().port+'/mcp',{method:'POST',headers:{authorization:'Bearer '+'c'.repeat(43),'content-type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:1,method:'tools/call',params:{name,arguments:args}})});return {status:r.status,body:await r.json()};};
  assert.equal((await call('get_profile')).status,200);assert.equal(requested.at(-1),30000);
  const upload=await call('studio_write_api',{operation:'POST /studio-api/attachments',content_base64:'a'.repeat(3*1024*1024)});
  assert.equal(upload.status,200);assert.ok(upload.body.result.bytes>2*1024*1024);assert.equal(requested.at(-1),120000);
  assert.equal(calls.at(-1).url,'https://sa.test/internal/sdk/mcp');assert.equal(calls.at(-1).init.headers.authorization,'Bearer server-secret');assert.equal(calls.at(-1).init.headers['x-storyatom-authorization'],'Bearer '+'c'.repeat(43));
});
