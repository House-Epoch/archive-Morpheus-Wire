import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
import {readFile,mkdir} from 'node:fs/promises';
import {createServer} from 'node:http';
const require=createRequire(resolve(process.env.RUNNER_TEMP,'navigator-check/package.json'));
const {chromium}=require('playwright'),{PNG}=require('pngjs');
const html=await readFile('dist/graph-widget.html','utf8');
let streamedGraph,streamRevision='one',streamClients=new Set(),connections=0;
const streamEvent=(res,event,data)=>res.write('event: '+event+'\ndata: '+JSON.stringify(data)+'\n\n');
const server=createServer((req,res)=>{
 if(req.url==='/stream'){
  if(req.headers.authorization!=='Bearer browser-test-ticket'){res.writeHead(401);res.end();return;}
  connections++;streamClients.add(res);res.on('close',()=>streamClients.delete(res));
  res.writeHead(200,{'content-type':'text/event-stream','cache-control':'no-store'});
  streamEvent(res,'snapshot',{revision:streamRevision,graph:streamedGraph});return;
 }
 if(req.url==='/image.svg'){res.setHeader('Content-Type','image/svg+xml');res.end('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="50"><rect width="200" height="50" fill="#00ffff"/></svg>');}
 else {res.setHeader('Content-Type','text/html');res.end(html);}
});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const origin='http://127.0.0.1:'+server.address().port;
const browser=await chromium.launch({args:['--enable-unsafe-swiftshader','--use-angle=swiftshader']});
try{
 const page=await browser.newPage({viewport:{width:1100,height:700}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(({origin})=>{
  window.openai={toolResponseMetadata:{graph:{project:{id:'project_generic',name:'Generic'},timepoints:[{id:'time_point_0001',index:0,label:'Frame',thumbnail_url:origin+'/image.svg'}],nodes:[],edges:[]}},setWidgetState:s=>window.savedState=s,notifyIntrinsicHeight:()=>{}};
 },{origin});
 await page.goto(origin);
 await page.waitForFunction(()=>document.getElementById('status').hidden);
 const canvas=page.locator('#graph canvas');await canvas.waitFor();
 const count=async()=>{const p=PNG.sync.read(await canvas.screenshot());let n=0;for(let i=0;i<p.data.length;i+=4)if(p.data[i]<65&&p.data[i+1]>155&&p.data[i+2]>155)n++;return n;};
 let visible=false;for(let i=0;i<50;i++){if(await count()>700){visible=true;break;}await page.waitForTimeout(100);}
 assert.equal(visible,true,'the packaged widget hydrates a visible media frame');
 const box=await canvas.boundingBox();
 await page.mouse.click(box.x+box.width/2+20,box.y+box.height-34);
 assert.equal((await page.evaluate(()=>window.savedState)).selected_node,'time_point_0001');
 await page.evaluate(()=>{
  window.openai.toolResponseMetadata={graph:{project:{id:'project_other',name:'Other'},timepoints:[],nodes:[],edges:[]}};
  window.dispatchEvent(new Event('openai:set_globals'));
 });
 await page.waitForTimeout(300);
 assert.equal(await count(),0,'switching projects removes the previous media');

 // The packaged widget consumes incremental SSE without replacing its canvas or selection.
 streamedGraph={project:{id:'project_stream',name:'Stream'},timepoints:[{id:'time_point_0001',index:0,label:'Before',thumbnail_url:origin+'/image.svg'}],nodes:[],edges:[]};
 const live=await browser.newPage({viewport:{width:1100,height:700}});
 live.on('pageerror',e=>errors.push(e.message));
 await live.addInitScript(({origin,graph})=>{
  window.openai={toolResponseMetadata:{graph,stream:{url:origin+'/stream',token:'browser-test-ticket',project_id:'project_stream',expires_at:Date.now()+300000}},setWidgetState:s=>window.savedState=s,notifyIntrinsicHeight:()=>{}};
 },{origin,graph:streamedGraph});
 await live.goto(origin);
 await live.waitForFunction(()=>document.getElementById('status').hidden&&document.querySelector('#graph canvas'));
 for(let i=0;i<50&&!streamClients.size;i++)await live.waitForTimeout(100);
 assert.ok(streamClients.size,'widget connects to stream');
 const liveCanvas=live.locator('#graph canvas');const liveBox=await liveCanvas.boundingBox();
 await live.evaluate(()=>window.originalCanvas=document.querySelector('#graph canvas'));
 await live.mouse.click(liveBox.x+liveBox.width/2+20,liveBox.y+liveBox.height-34);
 await live.waitForFunction(()=>window.savedState?.selected_node==='time_point_0001');
 streamedGraph.timepoints[0].label='Updated by stream';streamRevision='two';
 for(const res of streamClients)streamEvent(res,'patch',{base:'one',revision:'two',project:streamedGraph.project,nodes:{upsert:[],remove:[]},timepoints:{upsert:streamedGraph.timepoints,remove:[]},edges:{upsert:[],remove:[]}});
 await live.waitForFunction(()=>document.querySelector('[data-detail]').textContent.includes('Updated by stream'));
 assert.equal(await live.evaluate(()=>window.originalCanvas===document.querySelector('#graph canvas')),true);
 assert.equal((await live.evaluate(()=>window.savedState)).selected_node,'time_point_0001');
 const previousConnections=connections;
 streamedGraph.timepoints[0].label='Recovered after reconnect';streamRevision='three';
 for(const res of streamClients)res.end();
 await live.waitForFunction(()=>document.querySelector('[data-detail]').textContent.includes('Recovered after reconnect'),{},{timeout:10000});
 assert.ok(connections>previousConnections);
 // Remove a previously visible node via a patch; stale nodes must disappear.
 streamedGraph.nodes=[{id:'character_generic',type:'L4.CAST',label:'Arriving character'}];
 streamedGraph.edges=[{source:'character_generic',target:'time_point_0001',kind:'time_point'}];
 for(const res of streamClients)streamEvent(res,'patch',{base:'three',revision:'four',project:streamedGraph.project,nodes:{upsert:streamedGraph.nodes,remove:[]},timepoints:{upsert:[],remove:[]},edges:{upsert:streamedGraph.edges,remove:[]}});
 await live.waitForFunction(()=>document.querySelector('[data-detail]').textContent.includes('Arriving character'));
 for(const res of streamClients)streamEvent(res,'patch',{base:'four',revision:'five',project:streamedGraph.project,nodes:{upsert:[],remove:['character_generic']},timepoints:{upsert:[],remove:[]},edges:{upsert:[],remove:[JSON.stringify(['character_generic','time_point_0001','time_point'])]}});
 await live.waitForFunction(()=>!document.querySelector('[data-detail]').textContent.includes('Arriving character'));
 await live.close();

 assert.deepEqual(errors,[]);
 await mkdir('artifacts',{recursive:true});await page.screenshot({path:'artifacts/packaged-sdk-widget.png'});
}finally{await browser.close();await new Promise(r=>server.close(r));}
