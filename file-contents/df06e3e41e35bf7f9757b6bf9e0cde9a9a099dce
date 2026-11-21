import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
import {readFile,mkdir,writeFile} from 'node:fs/promises';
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
async function waitForSavedDetailScroll(page,expected,context){
 try{await page.waitForFunction(offset=>{
   const detail=document.querySelector('[data-detail]'),image=detail?.querySelector('img[data-preview]');
   return detail?.scrollTop===offset&&window.savedState?.navigator_view.detailScroll===offset&&(!image||(image.complete&&image.naturalWidth>0));
  },expected);}
 catch(error){
  const diagnostic=await page.evaluate(expected=>{
   const detail=document.querySelector('[data-detail]'),preview=detail?.querySelector('img[data-preview]');
   return {expected,actual:detail?.scrollTop,scrollHeight:detail?.scrollHeight,clientHeight:detail?.clientHeight,
    saved:window.savedState?.navigator_view.detailScroll,selected:window.savedState?.selected_node,
    preview:preview?{complete:preview.complete,naturalWidth:preview.naturalWidth,height:preview.getBoundingClientRect().height}:null};
  },expected);
  console.error('DETAIL_SCROLL_DIAGNOSTIC '+JSON.stringify({context,...diagnostic}));
  await mkdir('artifacts',{recursive:true});await writeFile('artifacts/detail-scroll-'+context+'.json',JSON.stringify(diagnostic,null,2));
  await page.screenshot({path:'artifacts/detail-scroll-'+context+'.png',timeout:5000}).catch(()=>{});
  throw error;
 }
}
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
 const measured=await page.evaluate(()=>window.savedState.navigator_view.viewport);
 assert.ok(Math.abs(measured.width-box.width)<1&&Math.abs(measured.height-box.height)<1,'the visible canvas and hit testing use the measured host size');
 await mkdir('artifacts',{recursive:true});await page.screenshot({path:'artifacts/packaged-sdk-widget.png'});

 // The existing packaged graph keeps its canvas controls while the right sidebar collapses.
 const sidebarToggle=page.locator('[data-panel-toggle]');
 assert.equal(await sidebarToggle.getAttribute('aria-expanded'),'false','the graph starts with its sidebar collapsed');
 await page.evaluate(origin=>{
  const timepoints=Array.from({length:12},(_,i)=>({id:'time_point_'+String(i+1).padStart(4,'0'),index:i,label:i===0?'Frame':'Frame '+(i+1),...(i===0?{thumbnail_url:origin+'/image.svg'}:{})}));
  window.sidebarGraph={project:{id:'project_generic',name:'Generic'},timepoints,
   nodes:[{id:'reference_node',type:'L4.CAST',label:'Reference actor',thumbnail_url:origin+'/image.svg'},...Array.from({length:30},(_,i)=>({id:'actor_'+String(i+1).padStart(2,'0'),type:'L4.CAST',label:'Supporting actor '+(i+1)}))],
   edges:[{source:'reference_node',target:'time_point_0001',kind:'time_point'},...Array.from({length:30},(_,i)=>({source:'actor_'+String(i+1).padStart(2,'0'),target:'time_point_0001',kind:'time_point'})),...Array.from({length:30},(_,i)=>({source:'actor_'+String(i+1).padStart(2,'0'),target:'reference_node',kind:'reference'}))]};
  window.openai.toolResponseMetadata={graph:window.sidebarGraph};
  window.dispatchEvent(new Event('openai:set_globals'));
 },origin);
 await page.waitForFunction(()=>document.querySelector('[data-span]')?.max==='12'&&document.querySelector('[data-vis]')?.textContent.includes('Tracks'));
 await page.keyboard.press('Escape');
 await page.waitForFunction(()=>document.querySelector('[data-vis]')?.hidden===false&&document.querySelector('[data-detail]')?.hidden===true);
 await sidebarToggle.focus();await page.keyboard.press('Enter');
 await page.waitForFunction(()=>document.querySelector('[data-panel-toggle]')?.getAttribute('aria-expanded')==='true');
 assert.match(await page.locator('[data-vis]').textContent(),/Tracks/,'no selection shows the existing track selector');
 assert.equal(await page.locator('[data-detail]').isHidden(),true);
 await page.waitForTimeout(300);
 const desktopLayout=await page.evaluate(()=>{
  const box=s=>{const r=document.querySelector(s).getBoundingClientRect();return {left:r.left,right:r.right,width:r.width};};
  const r=document.querySelector('[data-panel-toggle]').parentElement.getBoundingClientRect();
  return {stage:box('[data-stage]'),rail:{left:r.left,right:r.right,width:r.width},sidebar:box('[data-sidebar]')};
 });
 assert.equal(Math.round(desktopLayout.sidebar.width),300,'desktop sidebar keeps its existing width');
 assert.ok(desktopLayout.stage.right<=desktopLayout.rail.left+1&&desktopLayout.rail.right<=desktopLayout.sidebar.left+1,'sidebar and toggle occupy their own layout columns');
 await page.locator('[data-act="fold"][data-key="L4"]').first().click();
 await page.locator('[data-act="fold"][data-key="t:L4.CAST"]').first().click();
 const trackScroll=await page.locator('[data-vis] .max-h-56').evaluate(el=>{const max=el.scrollHeight-el.clientHeight;el.scrollTop=100;return max;});
 assert.ok(trackScroll>0,'long track lists remain vertically scrollable');
 await page.locator('[data-pick="reference_node"]').click();
 await page.waitForFunction(()=>document.querySelector('[data-detail]')?.textContent.includes('Reference actor'));
 assert.equal(await page.locator('[data-vis]').isHidden(),true,'selection switches the same panel from tracks to details');
 assert.equal(await page.locator('[data-detail] img[data-preview]').getAttribute('alt'),'Reference actor preview');
 const detailScroll=await page.locator('[data-detail]').evaluate(el=>({overflow:el.scrollHeight-el.clientHeight,client:el.clientHeight}));
 assert.ok(detailScroll.overflow>0,'long selected details remain vertically scrollable');
 await page.locator('[data-detail]').evaluate(el=>{el.scrollTop=100;});
 assert.ok(await page.locator('[data-detail]').evaluate(el=>el.scrollTop>0),'selected details can be scrolled');
 await page.waitForFunction(()=>{const i=document.querySelector('[data-detail] img[data-preview]');return i?.complete&&i.naturalWidth>0;});
 assert.equal((await page.evaluate(()=>window.savedState)).selected_node,'reference_node');
 await page.keyboard.press('Escape');
 await page.waitForFunction(()=>document.querySelector('[data-vis]')?.hidden===false);
 assert.equal(await sidebarToggle.getAttribute('aria-expanded'),'true','selection changes do not collapse an open panel');

 // Both existing graph axes remain usable with the sidebar closed.
 await sidebarToggle.click();
 await page.waitForFunction(()=>document.querySelector('[data-panel-toggle]')?.getAttribute('aria-expanded')==='false');
 const span=page.locator('[data-span]');
 await span.evaluate(el=>{el.value='3';el.dispatchEvent(new Event('input',{bubbles:true}));});
 assert.equal(await page.locator('[data-spanval]').textContent(),'3','the vertical in-view control still responds while collapsed');
 await page.waitForFunction(()=>window.savedState?.navigator_view?.span===3);
 const timeWindow=page.locator('[data-win]');
 const beforeTimeline=await page.evaluate(()=>structuredClone(window.savedState.navigator_view));
 const windowBox=await timeWindow.boundingBox();
 await page.mouse.move(windowBox.x+windowBox.width/2,windowBox.y+windowBox.height/2);
 await page.mouse.down();
 await page.mouse.move(windowBox.x+windowBox.width/2+70,windowBox.y+windowBox.height/2,{steps:6});
 await page.mouse.up();
 await page.waitForFunction(before=>window.savedState?.navigator_view?.center!==before.center, beforeTimeline);
 const movedTimeline=await page.evaluate(()=>structuredClone(window.savedState.navigator_view));
 assert.notEqual(movedTimeline.center,beforeTimeline.center,'the horizontal time window still moves while collapsed');
 assert.equal(movedTimeline.span,beforeTimeline.span,'moving the time window preserves its span');
 const movedBox=await timeWindow.boundingBox();
 await page.mouse.move(movedBox.x+movedBox.width/2,movedBox.y+movedBox.height/2);
 await page.mouse.down();
 await page.mouse.move(movedBox.x+movedBox.width/2-110,movedBox.y+movedBox.height/2,{steps:8});
 await page.mouse.up();
 await page.waitForFunction(()=>window.savedState?.navigator_view?.center===0);
 const clampedTimeline=await page.evaluate(()=>structuredClone(window.savedState.navigator_view));
 assert.equal(clampedTimeline.windowStart,0,'moving past the left edge clamps the time window to the first time point');
 const spanBeforeResize=movedTimeline.span;
 const rightGrip=page.locator('[data-win-edge="r"]'),gripBox=await rightGrip.boundingBox();
 await page.mouse.move(gripBox.x+gripBox.width/2,gripBox.y+gripBox.height/2);
 await page.mouse.down();
 await page.mouse.move(gripBox.x+gripBox.width/2+55,gripBox.y+gripBox.height/2,{steps:6});
 await page.mouse.up();
 await page.waitForFunction(before=>window.savedState?.navigator_view?.span!==before, spanBeforeResize);
 assert.notEqual(await page.evaluate(()=>window.savedState.navigator_view.span),spanBeforeResize,'the horizontal time window still resizes while collapsed');

 // At a 360px viewport the open panel lies over the graph (Nik 2026-10-30): the graph and the timeline keep the width they have
 // with the panel closed, so nothing resizes or reflows, and the panel toggle stays visible and clickable beside the panel.
 await page.setViewportSize({width:360,height:640});
 await page.waitForFunction(()=>{const r=s=>document.querySelector(s).getBoundingClientRect();return r('[data-stage]').width>=120&&r('[data-bar]').width>=120;});
 const narrowBoxes=()=>page.evaluate(()=>{
  const box=s=>{const r=document.querySelector(s).getBoundingClientRect();return{left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width};};
  const toggle=document.querySelector('[data-panel-toggle]'),t=toggle.getBoundingClientRect();
  const onTop=document.elementFromPoint(t.left+t.width/2,t.top+t.height/2);
  return {stage:box('[data-stage]'),bar:box('[data-bar]'),sidebar:box('[data-sidebar]'),
   toggle:{width:t.width,height:t.height,inViewport:t.left>=0&&t.right<=innerWidth&&t.top>=0&&t.bottom<=innerHeight,onTop:!!onTop&&toggle.contains(onTop)}};
 });
 const closedNarrow=await narrowBoxes();
 await sidebarToggle.click();await page.waitForFunction(()=>document.querySelector('[data-panel-toggle]')?.getAttribute('aria-expanded')==='true');
 await page.waitForFunction(()=>document.querySelector('[data-sidebar]').getBoundingClientRect().width>0);
 await page.waitForTimeout(300);   // past the layout transition, so a resize would have shown
 const narrow=await narrowBoxes();
 assert.ok(closedNarrow.stage.width>=120&&closedNarrow.bar.width>=120,'narrow graph and timeline keep at least 120px');
 assert.equal(narrow.stage.width,closedNarrow.stage.width,'opening the panel never resizes the graph');
 assert.equal(narrow.bar.width,closedNarrow.bar.width,'opening the panel never resizes the timeline');
 assert.equal(narrow.stage.left,closedNarrow.stage.left,'the graph stays where it is');
 assert.ok(narrow.sidebar.width>0&&narrow.sidebar.left<narrow.stage.right-1&&narrow.sidebar.right>narrow.stage.left+1&&narrow.sidebar.top<narrow.stage.bottom,'the open panel lies over the graph');
 assert.ok(narrow.toggle.width>0&&narrow.toggle.height>0&&narrow.toggle.inViewport&&narrow.toggle.onTop,'the panel toggle stays visible and clickable');
 await page.evaluate(()=>{window.openai.toolResponseMetadata={graph:window.sidebarGraph};window.dispatchEvent(new Event('openai:set_globals'));});
 await page.waitForTimeout(150);
 assert.equal(await sidebarToggle.getAttribute('aria-expanded'),'true','resize and graph refresh preserve the user’s open state');
 await page.setViewportSize({width:1100,height:700});
 await sidebarToggle.click();
 await page.waitForFunction(()=>document.querySelector('[data-panel-toggle]')?.getAttribute('aria-expanded')==='false');
 await page.evaluate(()=>{
  window.openai.toolResponseMetadata={mcp_tool_result:{_meta:{graph:{project:{id:'project_other',name:'Other'},timepoints:[],nodes:[],edges:[]}}}};
  window.dispatchEvent(new Event('openai:set_globals'));
 });
 await page.waitForTimeout(300);
 assert.equal(await count(),0,'switching projects removes the previous media');
 await page.close();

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

 // A real packaged widget stays at time point 7 while unchanged snapshots, host
 // metadata, and incremental additions arrive. All fixtures stay in the runner. Time point 7 carries a dialogue script, so its
 // details panel is long enough to scroll (the panel shows its 30 characters as a short run of pills).
 streamedGraph={project:{id:'project_stream',name:'Stable live view'},
  timepoints:Array.from({length:16},(_,i)=>({id:'time_point_'+String(i+1).padStart(4,'0'),index:i,label:'Point '+(i+1),...(i===6?{thumbnail_url:origin+'/image.svg',
   props:{dialogue:Array.from({length:12},(_,k)=>'Line '+(k+1)+' at point seven, long enough to wrap across the script block.')}}:{})})),
  nodes:Array.from({length:30},(_,i)=>({id:'actor_'+i,type:'L4.CAST',label:'Actor '+String(i).padStart(2,'0')})),
  edges:Array.from({length:30},(_,i)=>({source:'actor_'+i,target:'time_point_0007',kind:'time_point'}))};
 streamRevision='stable-one';
 const stable=await browser.newPage({viewport:{width:1100,height:700}});stable.on('pageerror',e=>errors.push(e.message));
 await stable.addInitScript(({origin,graph})=>{
  window.initialGraph=structuredClone(graph);
  window.viewHistory=[];window.frameStats={started:performance.now(),last:performance.now(),frames:0,maxGap:0};
  const frame=now=>{const s=window.frameStats;s.frames++;s.maxGap=Math.max(s.maxGap,now-s.last);s.last=now;requestAnimationFrame(frame);};requestAnimationFrame(frame);
  window.streamSpec={url:origin+'/stream',token:'browser-test-ticket',project_id:graph.project.id,expires_at:Date.now()+300000};
  window.openai={toolResponseMetadata:{graph,stream:window.streamSpec,'story_atom/view_id':'stable-entry'},
   setWidgetState:s=>{window.savedState=s;window.openai.widgetState=s;const v=s.navigator_view;window.viewHistory.push({at:performance.now(),center:v?.center,span:v?.span,windowStart:v?.windowStart,settled:v?.settled});if(window.viewHistory.length>16)window.viewHistory.shift();},notifyIntrinsicHeight:()=>{}};
 },{origin,graph:streamedGraph});
 await stable.goto(origin);await stable.locator('#graph canvas').waitFor({state:'visible'});
 await stable.locator('[data-panel-toggle]').click();
 await stable.waitForFunction(()=>Math.abs(document.querySelector('[data-sidebar]').getBoundingClientRect().width-300)<1);
 await stable.locator('[data-span]').evaluate(el=>{el.value='3';el.dispatchEvent(new Event('input',{bubbles:true}));});
 await stable.locator('#graph canvas').click({position:{x:10,y:100}});
 for(let i=0;i<4;i++)await stable.keyboard.press('ArrowRight');
 // Observe the actual frozen layout; settling may finish before the host receives state.
 try{
  await stable.waitForFunction(()=>{const view=window.savedState?.navigator_view;return view?.center===6&&view.span===3&&view.windowStart===5&&view.settled===true;},{},{timeout:10000});
 }catch(error){
  const before=await stable.evaluate(()=>{const v=window.savedState?.navigator_view;return v?{...v,layout:v.layout.slice(0,8)}:null;});
  // A read-only host show intent captures current presentation without reheating;
  // compare it with the last callback to distinguish motion from stale delivery.
  await stable.evaluate(()=>{window.openai.toolResponseMetadata={graph:window.initialGraph,stream:window.streamSpec,'story_atom/view_id':'settle-diagnostic'};window.dispatchEvent(new Event('openai:set_globals'));});
  await stable.waitForTimeout(150);
  const diagnostic=await stable.evaluate(()=>{
   const v=window.savedState?.navigator_view,box=selector=>{const r=document.querySelector(selector)?.getBoundingClientRect();return r?{x:r.x,y:r.y,width:r.width,height:r.height}:null;};
   const canvas=document.querySelector('#graph canvas');
   return {now:performance.now(),hidden:document.hidden,view:v?{...v,layout:v.layout.slice(0,8)}:null,history:window.viewHistory,frames:window.frameStats,
    graph:box('#graph'),stage:box('[data-stage]'),canvas:box('#graph canvas'),backing:{width:canvas?.width,height:canvas?.height},rootHidden:document.getElementById('graph').hidden,status:document.getElementById('status').textContent};
  });
  const report={before,...diagnostic,pageErrors:errors.slice(-10)};
  console.error('PACKAGED_SETTLE_DIAGNOSTIC '+JSON.stringify(report));
  await mkdir('artifacts',{recursive:true});await writeFile('artifacts/packaged-settle-diagnostic.json',JSON.stringify(report,null,2));
  await stable.screenshot({path:'artifacts/packaged-settle-failure.png',timeout:5000}).catch(()=>{});
  throw error;
 }
 await stable.locator('[data-act="fold"][data-key="L4"]').first().click();
 await stable.locator('[data-act="fold"][data-key="t:L4.CAST"]').first().click();
 await stable.locator('[data-vis] [data-scroll-key]').evaluate(el=>{el.scrollTop=100;});
 await stable.locator('[data-pick="actor_10"]').evaluate(el=>el.focus({preventScroll:true}));
 await stable.evaluate(()=>{
  window.originalCanvas=document.querySelector('#graph canvas');window.originalTracks=document.querySelector('[data-vis]').firstElementChild;
  window.blankFrames=0;
  new MutationObserver(()=>{const graph=document.getElementById('graph');if(graph.hidden||getComputedStyle(graph).visibility==='hidden'||window.originalCanvas!==graph.querySelector('canvas'))window.blankFrames++;}).observe(document.getElementById('graph'),{attributes:true,childList:true});
 });
 for(const res of streamClients)streamEvent(res,'snapshot',{revision:streamRevision,graph:streamedGraph});
 await stable.waitForTimeout(150);
 assert.equal(await stable.evaluate(()=>window.originalTracks===document.querySelector('[data-vis]').firstElementChild),true,'unchanged snapshots keep the existing panel DOM');
 const stableConnections=connections;
 await stable.evaluate(()=>{
  // Deliberately old, unversioned host data must not replace the established SSE base.
  window.openai.toolResponseMetadata={graph:{...structuredClone(window.initialGraph),nodes:[],edges:[]},stream:window.streamSpec,'story_atom/view_id':'fresh-host-show-intent'};
  window.dispatchEvent(new CustomEvent('openai:set_globals',{detail:{globals:{toolResponseMetadata:window.openai.toolResponseMetadata}}}));
 });
 streamedGraph.nodes[0].label='Actor updated';streamRevision='stable-two';
 for(const res of streamClients)streamEvent(res,'patch',{base:'stable-one',revision:streamRevision,project:streamedGraph.project,nodes:{upsert:[streamedGraph.nodes[0]],remove:[]},timepoints:{upsert:[],remove:[]},edges:{upsert:[],remove:[]}});
 await stable.waitForFunction(()=>document.querySelector('[data-pick="actor_0"]')?.textContent.includes('Actor updated'));
 assert.equal(connections,stableConnections,'fresh same-ticket host metadata does not lose the SSE revision or reconnect');
 assert.equal(await stable.locator('[data-vis] [data-scroll-key]').evaluate(el=>el.scrollTop),100,'a changed track list retains its nested scroll');
 assert.equal(await stable.evaluate(()=>document.activeElement?.getAttribute('data-pick')),'actor_10','track refresh preserves keyboard focus');
 const stableCanvas=stable.locator('#graph canvas'),stableBox=await stableCanvas.boundingBox();
 await stable.mouse.click(stableBox.x+stableBox.width/2+20,stableBox.y+stableBox.height-34);
 await stable.waitForFunction(()=>window.savedState?.selected_node==='time_point_0007');
 await stable.mouse.move(1090,690);
 await stable.waitForFunction(()=>{const image=document.querySelector('[data-detail] img[data-preview]');return image?.complete&&image.naturalWidth>0;});
 const scrolledDetail=await stable.locator('[data-detail]').evaluate(el=>{const overflow=el.scrollHeight-el.clientHeight;el.scrollTop=el.scrollHeight;return {scrollHeight:el.scrollHeight,clientHeight:el.clientHeight,overflow,offset:el.scrollTop,savedAfterSetter:window.savedState?.navigator_view.detailScroll};});
 console.log('DETAIL_SCROLL_SETTER '+JSON.stringify(scrolledDetail));
 assert.ok(scrolledDetail.overflow>0&&scrolledDetail.offset>0,'the selected time point has real, positively scrolled details: '+JSON.stringify(scrolledDetail));
 const detailOffset=scrolledDetail.offset;
 await waitForSavedDetailScroll(stable,detailOffset,'initial');
 const beforeLive=await stable.evaluate(()=>structuredClone(window.savedState.navigator_view));
 assert.equal(beforeLive.center,6);assert.equal(beforeLive.span,3);assert.equal(beforeLive.windowStart,5);assert.equal(beforeLive.layout.length,30);
 streamedGraph.timepoints[6].label='Point seven updated';
 streamedGraph.timepoints.push({id:'time_point_0017',index:16,label:'Point 17'});
 const arrival={id:'arrival_live',type:'L4.CAST',label:'Arriving live character'},arrivalEdge={source:arrival.id,target:'time_point_0007',kind:'time_point'};
 streamedGraph.nodes.push(arrival);streamedGraph.edges.push(arrivalEdge);streamRevision='stable-three';
 for(const res of streamClients)streamEvent(res,'patch',{base:'stable-two',revision:streamRevision,project:streamedGraph.project,nodes:{upsert:[arrival],remove:[]},timepoints:{upsert:[streamedGraph.timepoints[6],streamedGraph.timepoints.at(-1)],remove:[]},edges:{upsert:[arrivalEdge],remove:[]}});
 // The details list the first 12 characters as pills; the arrival is counted into "Show all 31".
 await stable.waitForFunction(()=>document.querySelector('[data-detail] [data-mwp-act="toggle"][data-key="lk:Character"]')?.textContent==='Show all 31');
 for(let i=0;i<3;i++)for(const res of streamClients)streamEvent(res,'snapshot',{revision:streamRevision,graph:streamedGraph});
 await stable.waitForTimeout(180);
 await waitForSavedDetailScroll(stable,detailOffset,'live');
 const afterLive=await stable.evaluate(()=>structuredClone(window.savedState.navigator_view));
 assert.equal(afterLive.selected,'time_point_0007');assert.equal(afterLive.center,beforeLive.center);assert.equal(afterLive.span,beforeLive.span);assert.equal(afterLive.windowStart,beforeLive.windowStart);
 assert.deepEqual(afterLive.camera,beforeLive.camera);assert.equal(afterLive.detailScroll,detailOffset);
 assert.equal(afterLive.settled,true,'live additions leave the existing layout settled');
 for(const old of beforeLive.layout){const next=afterLive.layout.find(n=>n.id===old.id);assert.ok(next);assert.equal(next.x,old.x);assert.equal(next.y,old.y);}
 assert.equal(await stable.evaluate(()=>window.originalCanvas===document.querySelector('#graph canvas')),true);
 assert.equal(await stable.evaluate(()=>window.blankFrames),0,'live updates never hide or replace the existing graph canvas');
 assert.equal(connections,stableConnections);

 // The host can recreate the iframe. Restore only a matching explicitly opened project;
 // the separate picker regression below still rejects automatic project restoration.
 const savedView=await stable.evaluate(()=>structuredClone(window.savedState));
 await stable.close();
 const remounted=await browser.newPage({viewport:{width:1100,height:700}});remounted.on('pageerror',e=>errors.push(e.message));
 let releaseRemountPreview,pendingRemountPreview=new Promise(resolve=>{releaseRemountPreview=resolve;});
 await remounted.route('**/image.svg',async route=>{await pendingRemountPreview;await route.continue();});
 await remounted.addInitScript(({state,graph})=>{
  window.openai={widgetState:state,toolResponseMetadata:{graph,'story_atom/view_id':'explicit-remount'},setWidgetState:s=>window.savedState=s,notifyIntrinsicHeight:()=>{}};
 },{state:savedView,graph:streamedGraph});
 await remounted.goto(origin,{waitUntil:'domcontentloaded'});await remounted.locator('#graph canvas').waitFor({state:'visible'});
 await remounted.waitForFunction(()=>window.savedState?.selected_node==='time_point_0007');
 const pendingDetail=await remounted.locator('[data-detail]').evaluate(el=>({available:el.scrollHeight-el.clientHeight,actual:el.scrollTop,saved:window.savedState?.navigator_view.detailScroll,previewComplete:el.querySelector('img[data-preview]')?.complete}));
 releaseRemountPreview();
 console.log('DETAIL_SCROLL_FIXTURE '+JSON.stringify({scrolledDetail,pendingDetail}));
 // The details panel holds its picture's space (a fixed 4:3 frame) before the picture loads, so the saved offset is in range at
 // once and is restored without a jump.
 assert.ok(pendingDetail.previewComplete===false,'the picture is still loading');
 assert.ok(pendingDetail.available>=detailOffset,'the saved offset is in range before the picture loads');
 assert.equal(pendingDetail.actual,detailOffset,'the saved offset is restored at once');
 assert.equal(pendingDetail.saved,detailOffset,'temporary DOM clamping never overwrites the saved scroll intention');
 await waitForSavedDetailScroll(remounted,detailOffset,'remount');
 const restoredView=await remounted.evaluate(()=>window.savedState.navigator_view);
 assert.equal(restoredView.center,afterLive.center);assert.equal(restoredView.windowStart,afterLive.windowStart);assert.equal(restoredView.span,afterLive.span);assert.equal(restoredView.detailScroll,detailOffset);
 assert.deepEqual(restoredView.camera,afterLive.camera);assert.equal(restoredView.panelOpen,true);
 assert.equal(restoredView.settled,true,'restoration is settled before the canvas becomes visible');
 for(const old of afterLive.layout){const next=restoredView.layout.find(n=>n.id===old.id);assert.equal(next.x,old.x);assert.equal(next.y,old.y);}
 const restoredBox=await remounted.locator('#graph canvas').boundingBox();
 assert.ok(Math.abs(restoredBox.width-restoredView.viewport.width)<1&&Math.abs(restoredBox.height-restoredView.viewport.height)<1,'restored sidebar dimensions match the canvas');
 await remounted.keyboard.press('Escape');
 await remounted.mouse.click(restoredBox.x+restoredBox.width/2+20,restoredBox.y+restoredBox.height-34);
 await remounted.waitForFunction(()=>window.savedState?.selected_node==='time_point_0007');
 // A real scroll input while the preview is pending supersedes the old view.
 pendingRemountPreview=new Promise(resolve=>{releaseRemountPreview=resolve;});
 await remounted.reload({waitUntil:'domcontentloaded'});await remounted.locator('#graph canvas').waitFor({state:'visible'});
 await remounted.waitForFunction(()=>window.savedState?.selected_node==='time_point_0007');
 assert.equal(await remounted.evaluate(()=>window.savedState.navigator_view.detailScroll),detailOffset);
 assert.ok(await remounted.locator('[data-detail]').evaluate(el=>el.scrollHeight>el.clientHeight),'pending preview still allows a real user scroll');
 await remounted.locator('[data-detail]').hover({position:{x:20,y:200}});
 await remounted.mouse.wheel(0,-(detailOffset+200));
 await remounted.waitForFunction(()=>document.querySelector('[data-detail]').scrollTop===0&&window.savedState?.navigator_view.detailScroll===0);
 releaseRemountPreview();
 await waitForSavedDetailScroll(remounted,0,'user-scroll');
 await remounted.close();

 // Late host globals restore the matching view too. Deliver newer real graph
 // metadata while Pixi obtains its first context to exercise async load coalescing.
 const delayed=await browser.newPage({viewport:{width:1100,height:700}});delayed.on('pageerror',e=>errors.push(e.message));
 await delayed.addInitScript(()=>{
  window.initializationUpdates=0;window.renderedDetails=[];
  window.openai={setWidgetState:s=>{window.savedState=s;window.renderedDetails.push(document.querySelector('[data-detail]')?.textContent||'');},notifyIntrinsicHeight:()=>{}};
  const context=HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext=function(...args){
   const result=context.apply(this,args);
   if(!window.initializationUpdates&&window.queuedGraphs&&document.querySelector('[data-stage]')){
    window.initializationUpdates++;
    window.queuedGraphs.forEach((graph,i)=>{
     window.openai.toolResponseMetadata={graph,'story_atom/view_id':'during-initialization-'+i};
     window.dispatchEvent(new CustomEvent('openai:set_globals',{detail:{globals:{toolResponseMetadata:window.openai.toolResponseMetadata}}}));
    });
   }
   return result;
  };
 });
 await delayed.goto(origin);await delayed.locator('#project-picker').waitFor({state:'visible'});
 assert.equal(await delayed.locator('#graph canvas').count(),0);
 await delayed.evaluate(({state,graph})=>{
  window.queuedGraphs=['Intermediate while initializing','Latest while initializing'].map(label=>{
   const next=structuredClone(graph);next.timepoints[6].label=label;return next;
  });
  window.openai.widgetState=state;window.openai.toolResponseMetadata={graph,'story_atom/view_id':'late-explicit-project'};
  window.dispatchEvent(new CustomEvent('openai:set_globals',{detail:{globals:{widgetState:state,toolResponseMetadata:window.openai.toolResponseMetadata}}}));
 },{state:savedView,graph:streamedGraph});
 await delayed.locator('#graph canvas').waitFor({state:'visible'});
 await delayed.waitForFunction(()=>window.savedState?.selected_node==='time_point_0007');
 assert.equal(await delayed.evaluate(()=>window.initializationUpdates),1);
 assert.match(await delayed.locator('[data-detail]').textContent(),/Latest while initializing/);
 assert.equal(await delayed.evaluate(()=>window.renderedDetails.some(text=>text.includes('Intermediate while initializing'))),false,'a superseded queued snapshot is never presented');
 assert.equal(await delayed.evaluate(()=>window.savedState.navigator_view.windowStart),savedView.navigator_view.windowStart);
 await waitForSavedDetailScroll(delayed,detailOffset,'late-host');
 assert.equal(await delayed.evaluate(()=>window.savedState.navigator_view.detailScroll),detailOffset);
 await delayed.close();


 // The packaged project picker never restores or opens a saved project implicitly.
 const pickerPage=await browser.newPage({viewport:{width:1100,height:700}});
 pickerPage.on('pageerror',e=>errors.push(e.message));
 await pickerPage.addInitScript(()=>{
  const project={project_id:'project_inter_knotted',name:'Inter/Knotted Episode One: The Last Fall'};
  window.pickerCatalog={project_id:null,selection_required:true,projects:[project],recommendations:[{...project,reason:'project_title_match'}],source_name:'InterKnotted_Episode_1_The_Last_Fall(1)(1).docx'};
  window.pickerCalls=[];window.pickerFollowups=[];
  window.openai={
   widgetState:{project_id:'project_from_an_earlier_conversation'},
   toolResponseMetadata:{mcp_tool_result:{_meta:{project_picker:window.pickerCatalog,'story_atom/view_id':'picker-entry'}}},
   setWidgetState:s=>window.pickerState=s,notifyIntrinsicHeight:()=>{},
   sendFollowUpMessage:async m=>window.pickerFollowups.push(m),
   callTool:async(name,args)=>{
    window.pickerCalls.push({name,args});
    if(name!=='open_workspace')throw new Error('Picker must only read workspaces');
    await new Promise(r=>setTimeout(r,100));
    const meta=args.project_id?{graph:{project:{id:args.project_id,name:'Inter/Knotted'},timepoints:[],nodes:[],edges:[]}}:{project_picker:structuredClone(window.pickerCatalog)};
    meta['story_atom/view_id']='picker-call-'+window.pickerCalls.length;
    window.lastWorkspaceMetadata=meta;return {_meta:meta};
   },
  };
 });
 await pickerPage.goto(origin);await pickerPage.locator('#project-picker').waitFor({state:'visible'});
 assert.equal(await pickerPage.locator('#graph').isHidden(),true);
 assert.equal(await pickerPage.locator('#graph canvas').count(),0);
 assert.equal(await pickerPage.locator('[data-project-id]').count(),1);
 assert.match(await pickerPage.locator('#picker-suggestion').textContent(),/Inter\/Knotted/);
 assert.equal(await pickerPage.evaluate(()=>window.pickerState.project_id),null);
 assert.equal(await pickerPage.evaluate(()=>window.pickerCalls.length),0,'a singleton recommendation is never opened automatically');
 assert.equal(await pickerPage.evaluate(()=>window.pickerFollowups.length),0);
 await pickerPage.locator('#project-search').fill('unrelated');
 assert.match(await pickerPage.locator('#project-list').textContent(),/No projects match/);
 await pickerPage.locator('#project-search').fill('interknotted');
 assert.equal(await pickerPage.locator('[data-project-id]').count(),1);
 await pickerPage.evaluate(()=>{document.querySelector('[data-project-id]').click();document.querySelector('[data-project-id]').click();});
 await pickerPage.locator('#graph canvas').waitFor({state:'visible'});
 assert.equal(await pickerPage.locator('#project-picker').isHidden(),true);
 assert.deepEqual(await pickerPage.evaluate(()=>window.pickerCalls),[{name:'open_workspace',args:{project_id:'project_inter_knotted'}}]);
 assert.equal(await pickerPage.evaluate(()=>window.pickerState.project_id),'project_inter_knotted');
 assert.equal(await pickerPage.locator('#continuation,#resume-project').count(),0,'selected graph has no redundant continuation overlay');
 assert.equal(await pickerPage.evaluate(()=>window.pickerFollowups.length),0);

 await pickerPage.locator('#project-switcher').click();
 await pickerPage.waitForFunction(()=>document.getElementById('picker-status').textContent==='No project selected.');
 assert.equal(await pickerPage.locator('#graph').isHidden(),true);
 assert.equal(await pickerPage.evaluate(()=>window.pickerState.project_id),null);
 assert.deepEqual(await pickerPage.evaluate(()=>window.pickerCalls.at(-1)),{name:'open_workspace',args:{source_name:'InterKnotted_Episode_1_The_Last_Fall(1)(1).docx'}});
 await pickerPage.setViewportSize({width:360,height:640});
 assert.equal(await pickerPage.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true,'picker fits a narrow host');
 await pickerPage.locator('[data-project-id]').focus();await pickerPage.keyboard.press('Enter');
 await pickerPage.waitForFunction(()=>window.pickerState.project_id==='project_inter_knotted');
 assert.equal(await pickerPage.locator('#project-picker').isHidden(),true,'project choice is keyboard accessible');

 // Repeated or copied old host globals cannot reopen a project after choosing Projects.
 await pickerPage.evaluate(()=>{
  window.oldGraphMetadata=structuredClone(window.lastWorkspaceMetadata);
  window.openai.toolResponseMetadata=window.oldGraphMetadata;
  window.dispatchEvent(new Event('openai:set_globals'));
 });
 await pickerPage.locator('#project-switcher').click();
 await pickerPage.waitForFunction(()=>document.getElementById('picker-status').textContent==='No project selected.');
 await pickerPage.evaluate(()=>{
  window.dispatchEvent(new Event('openai:set_globals'));
  window.openai.toolResponseMetadata=structuredClone(window.oldGraphMetadata);
  window.dispatchEvent(new CustomEvent('openai:set_globals',{detail:{globals:{toolResponseMetadata:window.openai.toolResponseMetadata}}}));
  window.dispatchEvent(new CustomEvent('openai:set_globals',{detail:{globals:{widgetState:{project_id:null}}}}));
 });
 await pickerPage.waitForTimeout(150);
 assert.equal(await pickerPage.locator('#project-picker').isVisible(),true);
 assert.equal(await pickerPage.locator('#graph').isHidden(),true);
 assert.equal(await pickerPage.evaluate(()=>window.pickerState.project_id),null);
 // A fresh explicit spoken/typed open may choose the same unchanged graph again.
 await pickerPage.evaluate(()=>{
  window.openai.toolResponseMetadata={...structuredClone(window.oldGraphMetadata),'story_atom/view_id':'explicit-chat-reopen'};
  window.dispatchEvent(new CustomEvent('openai:set_globals',{detail:{globals:{toolResponseMetadata:window.openai.toolResponseMetadata}}}));
 });
 await pickerPage.waitForFunction(()=>window.pickerState.project_id==='project_inter_knotted');
 assert.equal(await pickerPage.locator('#project-picker').isHidden(),true);
 assert.equal(await pickerPage.evaluate(()=>window.pickerFollowups.length),0);

 // A delayed picker read cannot replace a project explicitly selected in chat.
 await pickerPage.evaluate(()=>{
  window.openai.toolResponseMetadata={project_picker:window.pickerCatalog};window.dispatchEvent(new Event('openai:set_globals'));
  window.openai.callTool=()=>new Promise(resolve=>window.finishPickerRead=resolve);
  document.getElementById('picker-refresh').click();
  window.openai.toolResponseMetadata={graph:{project:{id:'project_explicit',name:'Explicit choice'},timepoints:[],nodes:[],edges:[]}};
  window.dispatchEvent(new Event('openai:set_globals'));
  window.finishPickerRead({_meta:{project_picker:window.pickerCatalog}});
 });
 await pickerPage.waitForTimeout(200);
 assert.equal(await pickerPage.evaluate(()=>window.pickerState.project_id),'project_explicit');
 assert.equal(await pickerPage.locator('#project-picker').isHidden(),true);
 assert.equal(await pickerPage.evaluate(()=>window.pickerFollowups.length),0,'an explicit chat selection opens without resuming writes');

 // A failed or unavailable host bridge leaves an actionable, unselected picker.
 await pickerPage.evaluate(()=>{
  window.openai.toolResponseMetadata={project_picker:window.pickerCatalog};window.dispatchEvent(new Event('openai:set_globals'));
  window.openai.callTool=async()=>{throw new Error('host unavailable');};
 });
 await pickerPage.locator('[data-project-id]').click();
 await pickerPage.waitForFunction(()=>document.getElementById('picker-status').textContent.includes('could not be opened'));
 assert.equal(await pickerPage.locator('[data-project-id]').isEnabled(),true);
 assert.equal(await pickerPage.evaluate(()=>window.pickerState.project_id),null);
 await pickerPage.evaluate(()=>{delete window.openai.callTool;});
 await pickerPage.locator('[data-project-id]').click();
 assert.equal(await pickerPage.locator('#picker-prompt').isVisible(),true);
 assert.match(await pickerPage.locator('#picker-prompt').inputValue(),/Open the saved Story Atom project project_inter_knotted/);
 await pickerPage.evaluate(()=>{window.openai.callTool=()=>new Promise(()=>{});});
 await pickerPage.locator('[data-project-id]').click();
 await pickerPage.waitForFunction(()=>!document.querySelector('[data-project-id]').disabled,{},{timeout:15000});
 assert.match(await pickerPage.locator('#picker-status').textContent(),/could not be opened/);
 assert.equal(await pickerPage.evaluate(()=>window.pickerState.project_id),null);
 await pickerPage.evaluate(()=>{
  window.openai.toolResponseMetadata={project_picker:{project_id:null,selection_required:true,projects:[],recommendations:[]}};
  window.dispatchEvent(new Event('openai:set_globals'));
 });
 assert.match(await pickerPage.locator('#project-list').textContent(),/No saved projects yet/);
 assert.equal(await pickerPage.evaluate(()=>window.pickerFollowups.length),0);
 await pickerPage.close();

 // With no tool metadata, opening the component still starts blank and unselected.
 const blankPicker=await browser.newPage({viewport:{width:360,height:640}});
 blankPicker.on('pageerror',e=>errors.push(e.message));
 await blankPicker.goto(origin);
 assert.equal(await blankPicker.locator('#project-picker').isVisible(),true);
 assert.equal(await blankPicker.locator('#graph').isHidden(),true);
 assert.equal(await blankPicker.locator('#graph canvas').count(),0);
 await blankPicker.close();


 // A standalone card asks the host for its measured content height, so every human control is visible without scrolling inside the card.
 const assertCardFits=async(p,selector,heights,message)=>{
  const fit=await p.evaluate(({selector,heights})=>{
   const card=document.querySelector(selector),top=card.getBoundingClientRect().top-card.scrollTop;
   const controls=[...card.querySelectorAll('button,input,textarea')].filter(c=>c.getClientRects().length);
   return {requested:window[heights].at(-1),content:card.scrollHeight,controls:Math.ceil(Math.max(...controls.map(c=>c.getBoundingClientRect().bottom-top)))};
  },{selector,heights});
  assert.ok(fit.requested>=fit.content&&fit.requested>=fit.controls,message+' '+JSON.stringify(fit));
 };
 // The actual packaged widget renders APPROVE without graph metadata and only a human click can press.
 const approvalPage=async(mode='normal')=>{
  const p=await browser.newPage({viewport:{width:900,height:700}});p.on('pageerror',e=>errors.push(e.message));
  await p.addInitScript(mode=>{
   const binding={project_id:'project_approval',workspace_id:'workspace_references',wave_id:'wave_'+'a'.repeat(32),manifest_hash:'b'.repeat(64),expected_version:1};
   window.approvalBinding=binding;window.approvalMode=mode;window.pressCalls=[];window.followups=[];window.approvalReads=0;window.approvalHeights=[];
   window.savedApproval={project_id:binding.project_id,workspace_id:binding.workspace_id,project_name:'Harbour Lantern',workspace_name:'References and director boards',wave_id:binding.wave_id,manifest_hash:binding.manifest_hash,version:mode==='stale'?2:1,state:'pending_approval',title:mode==='output'?'Output':'References',estimate_credits:32,items:[{label:'Lantern reference',credits:32}]};
   const meta=()=>({'story_atom/press_ticket':'private-widget-ticket','story_atom/approval':{...binding,estimate_credits:999,ticket_expires_at:new Date(mode==='expired'?0:Date.now()+3600000).toISOString()}});
   window.approvalMeta=meta();
   window.openai={toolOutput:{widget:'approve',...binding,estimate_credits:999},toolResponseMetadata:{mcp_tool_result:{_meta:window.approvalMeta}},notifyIntrinsicHeight:height=>window.approvalHeights.push(height),
    callTool:async(name,args)=>{
     if(name==='get_approval_state'){window.approvalReads++;return {structuredContent:structuredClone(window.savedApproval)};}
     if(name==='story_atom_press'){
      window.pressCalls.push(args);
      if(window.approvalMode==='uncertain')return new Promise(()=>{});
      if(window.approvalMode==='refused_ticket')return {isError:true,structuredContent:{code:'PRESS_NOT_FROM_WIDGET'}};
      window.savedApproval.state='approved';window.savedApproval.version++;
      return {structuredContent:{pressed:'approve'}};
     }
     if(name==='story_atom_approve'){
      const fresh={...args,ticket_expires_at:new Date(Date.now()+3600000).toISOString()};
      return {structuredContent:{widget:'approve',...args},_meta:{'story_atom/approval':fresh,'story_atom/press_ticket':'renewed-private-ticket'}};
     }
     throw Error('unexpected widget tool '+name);
    },sendFollowUpMessage:async message=>{window.followups.push(message);},
   };
  },mode);
  await p.goto(origin);await p.locator('#approval').waitFor({state:'visible'});
  await p.waitForFunction(()=>window.approvalReads>0&&!document.getElementById('approval-refresh').disabled);
  return p;
 };
 const approval=await approvalPage();
 assert.equal(await approval.locator('#approval-approve').isEnabled(),true);
 await assertCardFits(approval,'#approval','approvalHeights','standalone approval requests enough intrinsic height for its human controls');
 assert.match(await approval.locator('#approval-estimate').textContent(),/32 credits.*1 item/);
 assert.equal(await approval.locator('#approval-context').textContent(),'Harbour Lantern · References and director boards');
 assert.ok(!(await approval.locator('#approval-context').textContent()).includes('project_approval'));
 assert.equal(await approval.evaluate(()=>window.pressCalls.length),0,'hydration never approves');
 assert.ok(!(await approval.locator('body').textContent()).includes('private-widget-ticket'),'ticket is never written into DOM');
 await approval.locator('#approval-not-yet').click();
 assert.equal(await approval.locator('#approval-approve').isDisabled(),true);
 assert.equal(await approval.evaluate(()=>window.pressCalls.length),0,'Not yet writes nothing');
 await approval.locator('#approval-refresh').click();
 await approval.waitForFunction(()=>!document.getElementById('approval-approve').disabled);
 await approval.evaluate(()=>{document.getElementById('approval-approve').click();document.getElementById('approval-approve').click();});
 await approval.waitForFunction(()=>document.getElementById('approval-status').textContent.startsWith('Approved'));
 assert.equal(await approval.evaluate(()=>window.pressCalls.length),1,'double click produces one press');
 assert.deepEqual(await approval.evaluate(()=>window.pressCalls[0]),{ticket:'private-widget-ticket',payload:{wave_id:'wave_'+'a'.repeat(32),manifest_hash:'b'.repeat(64),expected_version:1}});
 assert.equal(await approval.evaluate(()=>window.followups.length),0,'approved render never dispatches or requests continuation');
 await approval.locator('#approval-continue').click();
 await approval.waitForFunction(()=>window.followups.length===1);
 const followup=await approval.evaluate(()=>window.followups[0].prompt);
 assert.match(followup,/project_approval/);assert.match(followup,/workspace_references/);assert.match(followup,/wave_/);assert.match(followup,/before video output/);
 // Graph rendering remains usable when the host changes the active tool context.
 await approval.evaluate(()=>{window.openai.toolResponseMetadata={graph:{project:{id:'project_return',name:'Back to graph'},nodes:[],timepoints:[],edges:[]}};window.dispatchEvent(new Event('openai:set_globals'));});
 await approval.locator('#approval').waitFor({state:'hidden'});await approval.locator('#graph canvas').waitFor();
 await approval.close();


 const approvedOutput=await approvalPage('output');
 await approvedOutput.locator('#approval-approve').click();
 await approvedOutput.waitForFunction(()=>document.getElementById('approval-status').textContent.startsWith('Approved'));
 assert.equal(await approvedOutput.evaluate(()=>window.followups.length),0,'approved output still needs an explicit continuation click');
 await approvedOutput.locator('#approval-continue').click();
 await approvedOutput.waitForFunction(()=>window.followups.length===1);
 const outputPrompt=await approvedOutput.evaluate(()=>window.followups[0].prompt);
 assert.match(outputPrompt,/frozen approved manifest/);assert.match(outputPrompt,/current requested scope/);
 assert.match(outputPrompt,/Additional paid waves still require their own approval/);
 assert.match(outputPrompt,/Honor any explicit instruction to stop before video output/);
 assert.ok(!outputPrompt.includes('references and director'),'generic output approval is not forced into a references-only workflow');
 assert.equal(await approvedOutput.evaluate(()=>window.pressCalls.length),1);
 await approvedOutput.close();

 for(const mode of ['stale','expired']){
  const p=await approvalPage(mode);
  assert.equal(await p.locator('#approval-approve').isDisabled(),true);
  assert.equal(await p.evaluate(()=>window.pressCalls.length),0);
  await p.locator('#approval-preview').click();
  await p.waitForFunction(()=>!document.getElementById('approval-approve').disabled);
  assert.equal(await p.evaluate(()=>window.pressCalls.length),0,'refreshing a stale/expired preview never presses');
  await p.close();
 }
 const missingPrice=await approvalPage();
 await missingPrice.evaluate(()=>{window.savedApproval.estimate_credits=null;document.getElementById('approval-refresh').click();});
 await missingPrice.waitForFunction(()=>document.getElementById('approval-estimate').textContent.includes('unavailable'));
 assert.equal(await missingPrice.locator('#approval-approve').isDisabled(),true,'caller estimate cannot replace missing canonical price');
 await missingPrice.close();

 const uncertain=await approvalPage('uncertain');
 await uncertain.locator('#approval-approve').click();
 await uncertain.waitForFunction(()=>!document.getElementById('approval-refresh').disabled,{},{timeout:15000});
 assert.equal(await uncertain.evaluate(()=>window.pressCalls.length),1);
 assert.equal(await uncertain.locator('#approval-approve').isDisabled(),true);
 await uncertain.locator('#approval-refresh').click();
 await uncertain.waitForFunction(()=>!document.getElementById('approval-refresh').disabled);
 await uncertain.evaluate(()=>{window.dispatchEvent(new Event('openai:set_globals'));document.getElementById('approval-approve').click();});
 assert.equal(await uncertain.evaluate(()=>window.pressCalls.length),1,'uncertain submission is not replayed by refresh/hydration/click');
 assert.equal(await uncertain.locator('#approval-continue').isVisible(),false);
 await uncertain.close();

 const ticketExpired=await approvalPage('refused_ticket');
 await ticketExpired.locator('#approval-approve').click();
 await ticketExpired.waitForFunction(()=>document.getElementById('approval-status').textContent.includes('ticket expired'));
 assert.equal(await ticketExpired.locator('#approval-approve').isDisabled(),true);
 await ticketExpired.evaluate(()=>{window.approvalMode='normal';});
 await ticketExpired.locator('#approval-preview').click();
 await ticketExpired.waitForFunction(()=>!document.getElementById('approval-approve').disabled);
 assert.equal(await ticketExpired.evaluate(()=>window.pressCalls.length),1,'ticket refresh does not approve');
 await ticketExpired.close();

 const fallback=await approvalPage();
 await fallback.evaluate(()=>{window.openai.sendFollowUpMessage=undefined;});
 await fallback.locator('#approval-approve').click();
 await fallback.waitForFunction(()=>document.getElementById('approval-status').textContent.startsWith('Approved'));
 await fallback.locator('#approval-continue').click();
 await fallback.locator('#approval-prompt').waitFor({state:'visible'});
 assert.match(await fallback.locator('#approval-prompt').inputValue(),/project_approval/);
 assert.equal(await fallback.evaluate(()=>window.pressCalls.length),1);
 await fallback.close();


 // Approval mode stops old graph streams/paints, including visibility/pageshow and a queued graph update.
 const lifecycle=await approvalPage();
 await lifecycle.evaluate(origin=>{
  window.graphMeta={graph:{project:{id:'project_stream',name:'Stream'},nodes:[],timepoints:[],edges:[]},
   stream:{url:origin+'/stream',token:'browser-test-ticket',project_id:'project_stream',expires_at:Date.now()+300000}};
  window.openai.toolResponseMetadata=window.graphMeta;window.dispatchEvent(new Event('openai:set_globals'));
 },origin);
 await lifecycle.locator('#graph canvas').waitFor({state:'visible'});
 const connectionDeadline=Date.now()+5000;
 for(;Date.now()<connectionDeadline&&!streamClients.size;)await lifecycle.waitForTimeout(50);
 assert.ok(streamClients.size);
 const approvalConnections=connections;
 await lifecycle.evaluate(()=>{
  const originalCall=window.openai.callTool;window.restoreApprovalCall=originalCall;
  window.openai.callTool=(name,args)=>name==='open_workspace'?new Promise((_resolve,reject)=>{window.rejectOldRenew=reject;}):originalCall(name,args);
  window.graphMeta.stream={...window.graphMeta.stream,token:'expired-ticket',expires_at:0};
  window.openai.toolResponseMetadata=window.graphMeta;window.dispatchEvent(new Event('openai:set_globals')); // starts an old renewal
  window.openai.toolResponseMetadata={...window.graphMeta,graph:{...window.graphMeta.graph}};
  window.dispatchEvent(new Event('openai:set_globals')); // a graph paint is now queued
  window.openai.toolResponseMetadata={call_tool_result:{_meta:window.approvalMeta}};
  window.dispatchEvent(new Event('openai:set_globals'));
  window.rejectOldRenew(Error('old graph read failed'));
  Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'));
  Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});document.dispatchEvent(new Event('visibilitychange'));
  window.dispatchEvent(new Event('pageshow'));
 });
 await lifecycle.waitForTimeout(350);
 assert.equal(await lifecycle.locator('#approval').isVisible(),true);
 assert.equal(await lifecycle.locator('#graph').isHidden(),true,'old queued paint cannot reveal the graph behind approval');
 assert.equal(await lifecycle.locator('#status').isHidden(),true,'an old graph renewal failure cannot overlay approval');
 assert.equal(connections,approvalConnections,'visibility/pageshow cannot reconnect graph SSE in approval mode');
 assert.equal(await lifecycle.evaluate(()=>window.pressCalls.length),0);
 await lifecycle.evaluate(()=>{window.openai.callTool=window.restoreApprovalCall;window.graphMeta.stream={...window.graphMeta.stream,token:'browser-test-ticket',expires_at:Date.now()+300000};window.openai.toolResponseMetadata=window.graphMeta;window.dispatchEvent(new Event('openai:set_globals'));});
 await lifecycle.locator('#graph canvas').waitFor({state:'visible'});
 for(let i=0;i<50&&connections===approvalConnections;i++)await lifecycle.waitForTimeout(50);
 assert.ok(connections>approvalConnections,'returning to graph resumes its stream');
 await lifecycle.close();


 // Frame review renders only clean private previews and records explicit nonpaid decisions.
 const framePage=async(mode='normal')=>{
  const p=await browser.newPage({viewport:{width:1000,height:700}});p.on('pageerror',e=>errors.push(e.message));
  await p.addInitScript(({mode,origin})=>{
   window.frameMode=mode;window.framePresses=[];window.frameReads=0;window.followups=[];window.frameHeights=[];
   const frames=Array.from({length:4},(_,i)=>({time_point:'time_point_'+String(i+1).padStart(4,'0'),media_id:'media_clean_'+i,caption:'Scene '+(i+1),ready:mode!=='missing'||i!==3,url:mode==='failed'&&i===3?origin+'/broken':origin+'/image.svg',decision:'keep'}));
   window.frameView={project_id:'project_frames',workspace_id:'workspace_boards',project_name:'Harbour Lantern',workspace_name:'Director boards',review_id:'a'.repeat(32),frames,snapshot_matches:mode!=='stale',all_ready:mode!=='missing',submission_state:'not_submitted',decisions:[],ticket_expires_at:new Date(mode==='expired'?0:Date.now()+3600000).toISOString()};
   const out=()=>({structuredContent:{widget:'frame_review'},_meta:{'story_atom/frame_review':structuredClone(window.frameView),'story_atom/press_ticket':'private-frame-ticket'}});
   window.frameMeta=out()._meta;
   window.openai={toolResponseMetadata:{mcp_tool_result:{_meta:window.frameMeta}},notifyIntrinsicHeight:h=>window.frameHeights.push(h),
    callTool:async(name,args)=>{
     if(name==='get_frame_review_state'){window.frameReads++;return out();}
     if(name==='story_atom_press'){
      window.framePresses.push(args);
      if(window.frameMode==='uncertain'){window.frameView.submission_state='unknown';return new Promise(()=>{});}
      if(window.frameMode==='refused'){return {isError:true,structuredContent:{code:'PRESS_NOT_FROM_WIDGET'}};}
      window.frameView.submission_state='confirmed';window.frameView.decisions=args.payload.decisions;
      return {structuredContent:{pressed:'frame_regenerate'}};
     }
     if(name==='story_atom_frame_review'){
      window.frameView.review_id='b'.repeat(32);window.frameView.snapshot_matches=true;window.frameView.all_ready=true;window.frameView.ticket_expires_at=new Date(Date.now()+3600000).toISOString();
      window.frameView.frames.forEach(f=>{f.ready=true;f.url=origin+'/image.svg';});window.frameMode='normal';return out();
     }
     throw Error('unexpected frame tool '+name);
    },sendFollowUpMessage:async message=>window.followups.push(message)};
  },{mode,origin});
  await p.goto(origin);await p.locator('#frame-review').waitFor({state:'visible'});
  await p.waitForFunction(()=>window.frameReads>0&&!document.getElementById('frame-refresh').disabled);
  if(!['failed','missing'].includes(mode))await p.waitForFunction(()=>[...document.querySelectorAll('#frame-list img')].every(i=>i.complete&&i.naturalWidth>0));
  return p;
 };
 const chooseFrames=async p=>{
  for(let i=0;i<4;i++)await p.locator('#frame-list article').nth(i).locator('input[value="'+(i===1?'regenerate':i===2?'edit':'keep')+'"]').check();
 };
 const frames=await framePage();
 assert.equal(await frames.locator('#frame-list img').count(),4);
 assert.equal(await frames.locator('#frame-list input:checked').count(),0,'historical Keep is never preselected');
 assert.equal(await frames.locator('#frame-confirm').isDisabled(),true);
 assert.equal(await frames.evaluate(()=>window.framePresses.length),0);
 assert.equal(await frames.evaluate(()=>window.followups.length),0);
 assert.equal(await frames.locator('#frame-context').textContent(),'Harbour Lantern · Director boards');
 assert.ok(!(await frames.locator('body').textContent()).includes('private-frame-ticket'));
 await assertCardFits(frames,'#frame-review','frameHeights','frame review requests enough intrinsic height for its loaded frames and controls');
 assert.match(await frames.locator('#frame-review').textContent(),/No charge or generation/);
 // Removed preview elements cannot poison fresh-image readiness after a status refresh.
 await frames.evaluate(()=>window.oldFrameImage=document.querySelector('#frame-list img'));
 await frames.locator('#frame-refresh').click();
 await frames.waitForFunction(()=>!document.getElementById('frame-refresh').disabled&&[...document.querySelectorAll('#frame-list img')].every(i=>i.complete&&i.naturalWidth>0));
 await frames.evaluate(()=>{window.oldFrameImage.dispatchEvent(new Event('error'));window.oldFrameImage.dispatchEvent(new Event('load'));});
 
 await chooseFrames(frames);
 await frames.waitForFunction(()=>!document.getElementById('frame-confirm').disabled);
 await frames.evaluate(()=>{document.getElementById('frame-confirm').click();document.getElementById('frame-confirm').click();});
 await frames.waitForFunction(()=>document.getElementById('frame-status').textContent.startsWith('Your decisions are confirmed'));
 assert.equal(await frames.evaluate(()=>window.framePresses.length),1);
 const framePress=await frames.evaluate(()=>window.framePresses[0]);
 assert.equal(framePress.ticket,'private-frame-ticket');assert.equal(framePress.payload.decisions.length,4);
 assert.deepEqual(Object.keys(framePress.payload.decisions[0]).sort(),['time_point','value']);
 assert.equal(framePress.payload.decisions[1].value,'regenerate');
 assert.equal(await frames.evaluate(()=>window.followups.length),0,'decision confirmation never auto-resumes or dispatches');
 await frames.locator('#frame-continue').click();await frames.waitForFunction(()=>window.followups.length===1);
 const framePrompt=await frames.evaluate(()=>window.followups[0].prompt);
 assert.match(framePrompt,/project_frames/);assert.match(framePrompt,/workspace_boards/);assert.match(framePrompt,/time_point_0002=regenerate/);assert.match(framePrompt,/grants no video or output approval/);assert.match(framePrompt,/Honor any explicit instruction to stop before video output/);assert.ok(!framePrompt.includes('Continue references and director boards'));assert.match(framePrompt,/own actual person approval/);
 // Dialog transitions suppress graph paint and visibility/SSE resume, then return normally.
 await frames.evaluate(()=>{
  window.openai.toolResponseMetadata={graph:{project:{id:'project_frame_return',name:'Return'},nodes:[],timepoints:[],edges:[]}};
  window.dispatchEvent(new Event('openai:set_globals'));
  window.openai.toolResponseMetadata={_meta:window.frameMeta};window.dispatchEvent(new Event('openai:set_globals'));
  document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('pageshow'));
 });
 await frames.waitForTimeout(150);
 assert.equal(await frames.locator('#graph').isHidden(),true);assert.equal(await frames.locator('#approval').isHidden(),true);
 assert.equal(await frames.locator('#status').isHidden(),true);
 await frames.evaluate(()=>{window.openai.toolResponseMetadata={graph:{project:{id:'project_frame_return',name:'Return'},nodes:[],timepoints:[],edges:[]}};window.dispatchEvent(new Event('openai:set_globals'));});
 await frames.locator('#frame-review').waitFor({state:'hidden'});await frames.locator('#graph canvas').waitFor({state:'visible'});await frames.close();
 for(const mode of ['missing','failed','stale','expired']){
  const p=await framePage(mode);if(mode!=='expired')await chooseFrames(p);
  assert.equal(await p.locator('#frame-confirm').isDisabled(),true,mode+' frame cannot confirm');
  assert.equal(await p.evaluate(()=>window.framePresses.length),0);
  await p.locator('#frame-preview').click();
  await p.waitForFunction(()=>window.frameView.review_id==='b'.repeat(32)&&!document.getElementById('frame-refresh').disabled);
  assert.equal(await p.locator('#frame-list input:checked').count(),0,'fresh preview requires fresh choices');
  assert.equal(await p.evaluate(()=>window.framePresses.length),0);
  await p.close();
 }
 const frameUnknown=await framePage('uncertain');await chooseFrames(frameUnknown);
 await frameUnknown.waitForFunction(()=>!document.getElementById('frame-confirm').disabled);
 await frameUnknown.locator('#frame-confirm').click();
 await frameUnknown.waitForFunction(()=>!document.getElementById('frame-refresh').disabled,{},{timeout:15000});
 assert.equal(await frameUnknown.evaluate(()=>window.framePresses.length),1);
 assert.equal(await frameUnknown.locator('#frame-preview').isDisabled(),true,'unknown delivery cannot mint a new review blindly');
 assert.equal(await frameUnknown.locator('#frame-continue').isVisible(),false);
 await frameUnknown.locator('#frame-refresh').click();await frameUnknown.waitForFunction(()=>!document.getElementById('frame-refresh').disabled);
 assert.equal(await frameUnknown.locator('#frame-confirm').isDisabled(),true);
 assert.equal(await frameUnknown.evaluate(()=>window.framePresses.length),1,'unknown submission is never replayed');
 await frameUnknown.evaluate(()=>{window.frameView.submission_state='confirmed';window.frameView.decisions=window.framePresses[0].payload.decisions;});
 await frameUnknown.locator('#frame-refresh').click();
 await frameUnknown.locator('#frame-continue').waitFor({state:'visible'});
 assert.equal(await frameUnknown.evaluate(()=>window.framePresses.length),1,'read-only reconciliation recovers confirmed receipt');
 await frameUnknown.close();


 assert.deepEqual(errors,[]);
}finally{await browser.close();await new Promise(r=>server.close(r));}


