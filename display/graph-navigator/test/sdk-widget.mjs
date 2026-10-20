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
  window.openai.toolResponseMetadata={mcp_tool_result:{_meta:{graph:{project:{id:'project_other',name:'Other'},timepoints:[],nodes:[],edges:[]}}}};
  window.dispatchEvent(new Event('openai:set_globals'));
 });
 await page.waitForTimeout(300);
 assert.equal(await count(),0,'switching projects removes the previous media');

 // The packaged widget consumes incremental SSE without replacing its canvas or selection.
 streamedGraph={project:{id:'project_stream',name:'Stream'},timepoints:[{id:'time_point_0001',index:0,label:'Before',thumbnail_url:origin+'/image.svg'}],nodes:[],edges:[]};
 const live=await browser.newPage({viewport:{width:1100,height:700}});
 live.on('pageerror',e=>errors.push(e.message));
 await live.addInitScript(({origin,graph})=>{
  window.openai={toolResponseMetadata:{call_tool_result:{_meta:{graph,stream:{url:origin+'/stream',token:'browser-test-ticket',project_id:'project_stream',expires_at:Date.now()+300000}}}},setWidgetState:s=>window.savedState=s,notifyIntrinsicHeight:()=>{}};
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


 // User-triggered recovery reads canonical state and asks the host once. Stream
 // hydration and ordinary graph refreshes never post a follow-up by themselves.
 const recovery=await browser.newPage({viewport:{width:1100,height:700}});
 recovery.on('pageerror',e=>errors.push(e.message));
 await recovery.addInitScript(()=>{
  window.canonical={project_id:'project_resume',workflow:{done:false,stage:'extract',job:'extract_time_point_0002'}};
  window.stateReads=[];window.followups=[];
  window.openai={
   toolResponseMetadata:{graph:{project:{id:'project_resume',name:'Resume'},timepoints:[],nodes:[],edges:[]}},
   setWidgetState:()=>{},notifyIntrinsicHeight:()=>{},
   callTool:async(name,args)=>{
    window.stateReads.push({name,args});await new Promise(r=>setTimeout(r,100));
    return {structuredContent:window.canonical};
   },
   sendFollowUpMessage:async message=>{window.followups.push(message);},
  };
 });
 await recovery.goto(origin);await recovery.locator('#continuation').waitFor({state:'visible'});
 await recovery.waitForTimeout(150);
 assert.equal(await recovery.evaluate(()=>window.stateReads.length),0);
 assert.equal(await recovery.evaluate(()=>window.followups.length),0);
 await recovery.evaluate(()=>{document.getElementById('resume-project').click();document.getElementById('resume-project').click();});
 await recovery.waitForFunction(()=>document.getElementById('resume-status').textContent.includes('Continuation requested'));
 assert.equal(await recovery.evaluate(()=>window.stateReads.length),1,'in-flight click is ignored');
 assert.equal(await recovery.evaluate(()=>window.followups.length),1);
 const first=await recovery.evaluate(()=>({read:window.stateReads[0],message:window.followups[0]}));
 assert.deepEqual(first.read,{name:'get_project_state',args:{project_id:'project_resume'}});
 assert.match(first.message.prompt,/project_resume/);
 assert.match(first.message.prompt,/extract_time_point_0002/);
 assert.match(first.message.prompt,/do not re-ingest/i);
 assert.equal(first.message.scrollToBottom,false);
 await recovery.locator('#resume-project').click();
 await recovery.waitForFunction(()=>document.getElementById('resume-status').textContent.includes('already requested'));
 assert.equal(await recovery.evaluate(()=>window.followups.length),1,'same saved job is not requested twice');
 await recovery.evaluate(()=>{
  window.canonical.workflow={done:true,stage:'satisfied',job:null};
  window.dispatchEvent(new Event('openai:set_globals'));
 });
 await recovery.locator('#resume-project').click();
 await recovery.waitForFunction(()=>document.getElementById('resume-status').textContent.includes('Graph loop complete'));
 assert.match(await recovery.locator('#resume-status').textContent(),/media readiness/);
 assert.equal(await recovery.evaluate(()=>window.followups.length),1,'complete graph never sends an extraction request');
 await recovery.evaluate(()=>window.canonical.workflow={done:false,stage:'paused',job:'extract_time_point_0003'});
 await recovery.locator('#resume-project').click();
 await recovery.waitForFunction(()=>document.getElementById('resume-status').textContent.includes('paused'));
 assert.equal(await recovery.evaluate(()=>window.followups.length),1,'explicit pause is honored');
 await recovery.evaluate(()=>{
  window.canonical.workflow={done:false,stage:'extract',job:'extract_time_point_0004'};
  delete window.openai.sendFollowUpMessage;
 });
 await recovery.locator('#resume-project').click();
 await recovery.locator('#resume-prompt').waitFor({state:'visible'});
 assert.match(await recovery.locator('#resume-prompt').inputValue(),/extract_time_point_0004/);
 assert.match(await recovery.locator('#resume-status').textContent(),/cannot request/);
 await recovery.evaluate(()=>{
  window.canonical.workflow={done:false,stage:'extract',job:'extract_time_point_0005'};
  window.failedSends=0;
  window.openai.sendFollowUpMessage=async()=>{window.failedSends++;throw new Error('host rejected');};
 });
 await recovery.locator('#resume-project').click();
 await recovery.waitForFunction(()=>document.getElementById('resume-status').textContent.includes('could not complete'));
 assert.equal(await recovery.evaluate(()=>window.failedSends),1);
 await recovery.locator('#resume-project').click();
 await recovery.waitForFunction(()=>document.getElementById('resume-status').textContent.includes('previous continuation request'));
 assert.equal(await recovery.evaluate(()=>window.failedSends),1,'uncertain or rejected delivery is not silently retried');

 // A host may expose a bridge but never settle its promise. Read timeouts
 // release the control; send timeouts remain uncertain and cannot auto-resend.
 await recovery.evaluate(()=>{
  window.openai.callTool=()=>new Promise(()=>{});
 });
 await recovery.locator('#resume-project').click();
 await recovery.waitForFunction(()=>!document.getElementById('resume-project').disabled,{},{timeout:15000});
 assert.match(await recovery.locator('#resume-status').textContent(),/could not complete/);
 assert.equal(await recovery.locator('#resume-prompt').isVisible(),true);
 await recovery.evaluate(()=>{
  window.canonical.workflow={done:false,stage:'extract',job:'extract_time_point_0006'};
  window.hungSends=0;
  window.openai.callTool=async()=>({structuredContent:window.canonical});
  window.openai.sendFollowUpMessage=()=>{window.hungSends++;return new Promise(()=>{});};
 });
 await recovery.locator('#resume-project').click();
 await recovery.waitForFunction(()=>!document.getElementById('resume-project').disabled,{},{timeout:15000});
 assert.equal(await recovery.evaluate(()=>window.hungSends),1);
 assert.equal(await recovery.locator('#resume-prompt').isVisible(),true);
 await recovery.locator('#resume-project').click();
 await recovery.waitForFunction(()=>document.getElementById('resume-status').textContent.includes('previous continuation request'));
 assert.equal(await recovery.evaluate(()=>window.hungSends),1,'timed-out delivery remains uncertain rather than retried');

 // A changed selected project during the state read must not send a stale request.
 await recovery.evaluate(()=>{
  window.canonical.workflow={done:false,stage:'extract',job:'extract_time_point_0007'};
  window.openai.callTool=async()=>{await new Promise(r=>setTimeout(r,100));return {structuredContent:window.canonical};};
  window.openai.sendFollowUpMessage=async message=>window.followups.push(message);
  document.getElementById('resume-project').click();
  window.openai.toolResponseMetadata={graph:{project:{id:'project_changed',name:'Changed'},timepoints:[],nodes:[],edges:[]}};
  window.dispatchEvent(new Event('openai:set_globals'));
 });
 await recovery.waitForTimeout(250);
 assert.equal(await recovery.evaluate(()=>window.followups.length),1,'project changes cancel the old continuation action');
 await recovery.close();

 assert.deepEqual(errors,[]);
 await mkdir('artifacts',{recursive:true});await page.screenshot({path:'artifacts/packaged-sdk-widget.png'});
}finally{await browser.close();await new Promise(r=>server.close(r));}
