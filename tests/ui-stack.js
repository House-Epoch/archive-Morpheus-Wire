import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {build} from 'esbuild';
import {stack} from './stack.js';
export async function uiStack(){
 const s=await stack();
 const bundle=await build({entryPoints:['tests/host.js'],bundle:true,write:false,format:'esm',platform:'browser'});
 const script=bundle.outputFiles[0].text;
 const server=createServer(async(req,res)=>{
  if(req.url==='/host.js'){res.setHeader('content-type','text/javascript');return res.end(script);}
  if(req.url==='/widget/widget.html'){res.setHeader('content-type','text/html');return res.end(await readFile('dist/widget.html'));}
  if(req.url==='/fixture/rpc'&&req.method==='POST'){
   let text='';for await(const chunk of req){text+=chunk;if(text.length>2200000){res.writeHead(413);return res.end();}}
   const r=await fetch(s.url+'/mcp',{method:'POST',headers:{'content-type':'application/json',accept:'application/json, text/event-stream',authorization:'Bearer '+s.token},
    body:JSON.stringify({jsonrpc:'2.0',id:1,method:'tools/call',params:JSON.parse(text)})});
   const data=await r.json();res.setHeader('content-type','application/json');return res.end(JSON.stringify(data.result));
  }
  if(req.url==='/favicon.ico'){res.writeHead(204);return res.end();}
  res.setHeader('content-type','text/html');res.end('<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"></head><body style="margin:0;background:#060b12;color:#f3bf74;font:12px system-ui"><p style="padding:8px">LOCAL VERIFICATION FIXTURE · real local PGlite backend · mocked host/Supabase identity · no cloud connection</p><iframe title="Morpheus Wire" style="width:100%;border:0;height:800px"></iframe><script type="module" src="/host.js"></script></body></html>');
 }).listen(0,'127.0.0.1');
 await new Promise(r=>server.on('listening',r));
 return {...s,url:'http://127.0.0.1:'+server.address().port,close:async()=>{await new Promise(r=>server.close(r));await s.close();}};
}
