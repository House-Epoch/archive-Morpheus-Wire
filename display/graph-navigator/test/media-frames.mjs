// Browser coverage for the real Graph Navigator; fixtures stay in the test runner.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { mkdir, writeFile } from 'node:fs/promises';
const require = createRequire(resolve(process.env.RUNNER_TEMP, 'navigator-check/package.json'));
const { chromium } = require('playwright');
const { PNG } = require('pngjs');
const browser = await chromium.launch({ args: ['--enable-unsafe-swiftshader', '--use-angle=swiftshader'] });
try {
  const page = await browser.newPage({ viewport: { width: 1100, height: 700 } });
  const errors = []; page.on('pageerror', error => errors.push(error.message));
  await page.route('**/media-harness.html', route => route.fulfill({
    contentType: 'text/html', body: '<html><body style="margin:0"><div id="graph" style="width:1100px;height:700px"></div></body></html>',
  }));
  await page.goto('http://127.0.0.1:5181/media-harness.html');
  await page.evaluate(async () => {
    const { GraphNavigator } = await import('/src/index.ts');
    window.selections=[];
    window.nav = new GraphNavigator(document.querySelector('#graph'),{onSelect:n=>window.selections.push(n?.id??null)});
    window.graph = { timepoints: [{ id: 'time_point_0001', index: 0, label: 'Frame' }], nodes: [], edges: [] };
    await window.nav.load(window.graph);
    window.makeImage = color => URL.createObjectURL(new Blob([
      '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="50"><rect width="200" height="50" fill="' + color + '"/></svg>',
    ], { type: 'image/svg+xml' }));
    window.before = window.nav.snapshot();
  });
  const canvas = page.locator('#graph canvas');
  async function pixels(kind) {
    const png = PNG.sync.read(await canvas.screenshot());
    let count = 0;
    for (let i = 0; i < png.data.length; i += 4) {
      const [r,g,b] = png.data.subarray(i, i+3);
      if (kind === 'cyan' ? r < 65 && g > 155 && b > 155 : r > 155 && g < 65 && b > 155) count++;
    }
    return count;
  }
  async function until(check, label) {
    for (let i = 0; i < 50; i++) { if (await check()) return; await page.waitForTimeout(100); }
    throw Error(label);
  }
  assert.equal(await pixels('cyan'), 0);
  await page.evaluate(async () => {
    window.graph.timepoints[0].thumbnail_url = window.makeImage('#00ffff');
    await window.nav.sync(window.graph);
  });
  await until(async () => await pixels('cyan') > 700, 'the point must visibly become an image frame');
  assert.deepEqual(await page.evaluate(() => window.nav.snapshot().window), await page.evaluate(() => window.before.window));
  const box = await canvas.boundingBox();
  // The thumbnail corner is outside the former dot, but must still select the same point.
  await page.mouse.click(box.x + box.width / 2 + 20, box.y + box.height - 34);
  assert.equal(await page.evaluate(() => window.nav.snapshot().selected?.id), 'time_point_0001');
  await page.mouse.move(1, 1);
  await page.evaluate(async () => {
    window.graph.timepoints[0].thumbnail_url = window.makeImage('#ff00ff');
    await window.nav.sync(window.graph);
  });
  await until(async () => await pixels('magenta') > 700 && await pixels('cyan') === 0, 'media refresh replaces the previous thumbnail');
  assert.equal(await page.evaluate(() => window.nav.snapshot().selected?.id), 'time_point_0001');
  // Signed preview URL refreshes keep the ready image until its replacement arrives.
  let releasePreview;
  await page.route('**/delayed-preview.svg',async route=>{
    await new Promise(resolve=>{releasePreview=resolve;});
    await route.fulfill({contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="50"><rect width="200" height="50" fill="#00ffff"/></svg>'});
  });
  await page.evaluate(async()=>{window.graph.timepoints[0].thumbnail_url=location.origin+'/delayed-preview.svg';await window.nav.sync(window.graph);});
  await until(()=>Boolean(releasePreview),'replacement preview requested');
  assert.ok(await pixels('magenta')>700,'a pending replacement does not blank the existing preview');
  releasePreview();
  await until(async()=>await pixels('cyan')>700&&await pixels('magenta')===0,'replacement swaps only after loading');
  await mkdir('artifacts', { recursive: true });
  await page.screenshot({ path: 'artifacts/graph-navigator-media-frame.png' });
  await page.evaluate(async () => { delete window.graph.timepoints[0].thumbnail_url; await window.nav.sync(window.graph); });
  await until(async () => await pixels('cyan') === 0, 'removing media restores the point');
  await page.route('**/missing-preview.png', route => route.fulfill({ status: 404, body: '' }));
  await page.evaluate(async () => { window.graph.timepoints[0].thumbnail_url = location.origin + '/missing-preview.png'; await window.nav.sync(window.graph); });
  await page.waitForTimeout(300);
  assert.equal(await pixels('cyan'), 0);
  assert.equal(await pixels('magenta'), 0);
  assert.deepEqual(await page.evaluate(() => window.nav.snapshot().window), await page.evaluate(() => window.before.window));

  // Exercise the real d3/Pixi navigator away from the origin, including canonical
  // timepoint reorder/removal after story nodes already occupy simulation indices.
  await page.evaluate(async()=>{
    window.graph={timepoints:Array.from({length:16},(_,i)=>({id:'tp_'+(i+1),index:i,label:'Point '+(i+1),start:i,end:i+1})),
      nodes:[{id:'actor',type:'L4.CAST',label:'Actor'},{id:'place',type:'L4.LOCATION',label:'Place'},
        {id:'line',type:'L6.DIALOGUE',label:'A quiet line at seven'},{id:'action',type:'L6.ACTION',label:'An action at seven'},{id:'beat',type:'L5.BEAT',label:'A spanning beat'}],
      edges:[{source:'actor',target:'tp_7',kind:'time_point'},{source:'place',target:'tp_7',kind:'time_point'},
        {source:'line',target:'tp_7',kind:'time_point'},{source:'line',target:'actor',kind:'spoken_by'},
        {source:'action',target:'tp_7',kind:'time_point'},{source:'action',target:'actor',kind:'done_by'},
        ...[6,7,8].map(i=>({source:'beat',target:'tp_'+i,kind:'time_point'}))]};
    // Story beats are part of the Detailed view (Focus hides them).
    window.nav.setMode('detailed');await window.nav.load(window.graph);window.nav.setWindow(6,3);window.nav.selectById('tp_7');
  });
  await page.waitForFunction(()=>window.nav.sim.alpha()===0);
  const stable=await page.evaluate(()=>{const beat=window.nav.nodes.get('beat');return {view:window.nav.captureView(),snapshot:window.nav.snapshot(),beat:{x:beat.x,y:beat.y,bx0:beat.bx0,bx1:beat.bx1}};});
  assert.equal(stable.snapshot.selected.id,'tp_7');assert.deepEqual(stable.snapshot.window,{lo:5,hi:7,span:3,of:16});
  const afterAppend=await page.evaluate(async()=>{
    window.graph.timepoints.push({id:'tp_17',index:16,label:'Point 17'});
    window.graph.nodes.push({id:'arrival',type:'L4.CAST',label:'Arrival'});
    window.graph.edges.push({source:'arrival',target:'tp_7',kind:'time_point'});
    window.graph.nodes.push({id:'far_away',type:'L4.PROP',label:'Outside the current view'});
    window.graph.edges.push({source:'far_away',target:'tp_17',kind:'time_point'});
    await window.nav.sync(window.graph);
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    const beat=window.nav.nodes.get('beat');
    return {view:window.nav.captureView(),snapshot:window.nav.snapshot(),beat:{x:beat.x,y:beat.y,bx0:beat.bx0,bx1:beat.bx1},indices:window.graph.timepoints.map(t=>[t.index,window.nav.nodes.get(t.id).timeIndex])};
  });
  assert.ok(afterAppend.indices.every(([canonical,actual])=>canonical===actual),'d3 node indices never overwrite timeline indices');
  assert.equal(afterAppend.snapshot.selected.id,'tp_7');assert.equal(afterAppend.view.windowStart,stable.view.windowStart);
  for(const old of stable.view.layout){const next=afterAppend.view.layout.find(n=>n.id===old.id);assert.ok(next);assert.equal(next.x,old.x);assert.equal(next.y,old.y);}
  for(const key of ['x','y','bx0','bx1'])assert.ok(Math.abs(afterAppend.beat[key]-stable.beat[key])<=0.01,'an existing spanning BEAT stays fixed through unrelated additions: '+key);
  assert.equal(afterAppend.snapshot.settled,true,'background additions never restart the whole graph');
  const reordered=await page.evaluate(async()=>{
    const seven=window.graph.timepoints.splice(6,1)[0];window.graph.timepoints.splice(10,0,seven);
    window.graph.timepoints.forEach((t,index)=>t.index=index);seven.start=70;seven.end=71;
    window.graph.nodes[0]={...window.graph.nodes[0],type:'L4.PROP',label:'Updated prop'};
    await window.nav.sync(window.graph);
    return {view:window.nav.captureView(),snapshot:window.nav.snapshot(),index:window.nav.nodes.get('tp_7').timeIndex,props:window.nav.nodes.get('tp_7').props};
  });
  assert.equal(reordered.snapshot.selected.id,'tp_7');assert.equal(reordered.index,10);
  assert.equal(reordered.index-reordered.view.windowStart,1,'selected point keeps its window offset across reordering');
  assert.deepEqual(reordered.props,{start:70,end:71});assert.equal(reordered.snapshot.byType['L4.PROP'],1);
  const restored=await page.evaluate(async()=>{
    window.nav.world.position.set(9,-4);window.nav.world.scale.set(1.1);
    const view=window.nav.captureView();await window.nav.load(window.graph,view);
    return {before:view,after:window.nav.captureView(),settled:window.nav.snapshot().settled,appearance:window.nav.sim.nodes().map(n=>({r:n.r,a:n.a}))};
  });
  assert.equal(restored.after.selected,'tp_7');assert.equal(restored.after.windowStart,restored.before.windowStart);
  assert.deepEqual(restored.after.camera,restored.before.camera);
  for(const old of restored.before.layout){const next=restored.after.layout.find(n=>n.id===old.id);assert.equal(next.x,old.x);assert.equal(next.y,old.y);}
  assert.equal(restored.settled,true);assert.ok(restored.appearance.every(n=>n.r>0&&n.a>0),'restored nodes are fully present on the first frame');
  await page.evaluate(async()=>{
    window.graph.timepoints=window.graph.timepoints.filter(t=>t.id!=='tp_1');window.graph.timepoints.forEach((t,index)=>t.index=index);
    await window.nav.sync(window.graph);
  });
  assert.equal(await page.evaluate(()=>window.nav.snapshot().selected?.id),'tp_7');
  await page.evaluate(async()=>{
    window.graph.timepoints=window.graph.timepoints.filter(t=>t.id!=='tp_7');window.graph.timepoints.forEach((t,index)=>t.index=index);
    window.graph.edges=[];await window.nav.sync(window.graph);
  });
  assert.equal(await page.evaluate(()=>window.nav.captureView().selected),null);
  assert.equal(await page.evaluate(()=>window.selections.at(-1)),null,'removed selection is reported to the host');
  const offsetSelection=await page.evaluate(async()=>{
    const graph={timepoints:Array.from({length:16},(_,i)=>({id:'point_'+i,index:i,label:'Point '+(i+1)})),nodes:[],edges:[]};
    await window.nav.load(graph);window.nav.setWindow(6,3);window.nav.selectById('point_7');
    const view=window.nav.captureView(),point=graph.timepoints.splice(7,1)[0];graph.timepoints.splice(10,0,point);graph.timepoints.forEach((t,index)=>t.index=index);
    await window.nav.sync(graph);const live=window.nav.captureView();
    await window.nav.load(graph,view);return {live,restored:window.nav.captureView()};
  });
  for(const view of [offsetSelection.live,offsetSelection.restored]){
    assert.equal(view.selected,'point_7');assert.equal(view.windowStart,8);
    assert.ok(view.center>=view.windowStart&&view.center<view.windowStart+view.span,'off-center selected reorder keeps the timeline thumb inside its window');
  }
  // Throttle the actual browser scheduler before d3-timer/Pixi are imported. Both
  // force ticks and drawing run slowly; the layout must still settle within 10s.
  await page.close();
  const dense=await browser.newPage({viewport:{width:1100,height:700}});
  dense.on('pageerror',error=>errors.push(error.message));
  await dense.addInitScript(()=>{
    const nativeFrame=window.requestAnimationFrame.bind(window),pending=new Map();let nextId=0,queued=false;
    window.slowFrameStats={frames:0,started:performance.now(),last:performance.now(),maxGap:0};
    const schedule=()=>{
      if(queued||!pending.size)return;queued=true;
      setTimeout(()=>nativeFrame(now=>{
        const stats=window.slowFrameStats;stats.frames++;stats.maxGap=Math.max(stats.maxGap,now-stats.last);stats.last=now;
        for(const id of [...pending.keys()]){const callback=pending.get(id);pending.delete(id);callback?.(now);}
        queued=false;schedule();
      }),80);
    };
    window.requestAnimationFrame=callback=>{const id=++nextId;pending.set(id,callback);schedule();return id;};
    window.cancelAnimationFrame=id=>pending.delete(id);
  });
  await dense.route('**/slow-harness.html',route=>route.fulfill({contentType:'text/html',body:'<html><body style="margin:0"><div id="graph" style="width:1100px;height:640px"></div></body></html>'}));
  await dense.goto('http://127.0.0.1:5181/slow-harness.html');
  await dense.evaluate(async()=>{
    const {GraphNavigator}=await import('/src/index.ts');
    window.nav=new GraphNavigator(document.getElementById('graph'));
    const graph={timepoints:Array.from({length:16},(_,i)=>({id:'dense_tp_'+i,index:i,label:'Point '+(i+1)})),
      nodes:Array.from({length:30},(_,i)=>({id:'dense_actor_'+i,type:'L4.CAST',label:'Actor '+String(i).padStart(2,'0')})),
      edges:Array.from({length:30},(_,i)=>({source:'dense_actor_'+i,target:'dense_tp_6',kind:'time_point'}))};
    await window.nav.load(graph);
    const stats=window.motionStats={started:performance.now(),ticks:0,ends:0,views:0,completionTicks:0,freezes:[],reheats:[]};
    const tick=window.nav.sim.tick.bind(window.nav.sim);window.nav.sim.tick=(count=1)=>{stats.completionTicks+=count;return tick(count);};
    const freeze=window.nav.freezeLayout.bind(window.nav);window.nav.freezeLayout=(...args)=>{stats.freezes.push({alpha:window.nav.sim.alpha(),minimum:window.nav.sim.alphaMin()});return freeze(...args);};
    const original=window.nav.reheat.bind(window.nav);
    window.nav.reheat=function(alpha){
      if(!this.keepLayout&&this.sim.alpha()<alpha){stats.reheats.push({at:performance.now(),alpha:this.sim.alpha(),requested:alpha,from:new Error().stack.split('\n').slice(2,4).map(s=>s.slice(0,180))});if(stats.reheats.length>12)stats.reheats.shift();}
      return original(alpha);
    };
    window.nav.sim.on('tick.diagnostic',()=>stats.ticks++).on('end.diagnostic',()=>stats.ends++);
    const view=window.nav.opts.onViewChange;window.nav.opts.onViewChange=()=>{stats.views++;view?.();};
  });
  await dense.locator('[data-panel-toggle]').click();
  await dense.waitForFunction(()=>Math.abs(document.querySelector('[data-sidebar]').getBoundingClientRect().width-300)<1);
  await dense.locator('[data-span]').evaluate(el=>{el.value='3';el.dispatchEvent(new Event('input',{bubbles:true}));});
  await dense.locator('#graph canvas').click({position:{x:10,y:100}});
  for(let i=0;i<4;i++)await dense.keyboard.press('ArrowRight');
  try{
    await dense.waitForFunction(()=>{const v=window.nav.captureView();return v.center===6&&v.span===3&&v.windowStart===5&&v.settled;},{},{timeout:10000});
  }catch(error){
    const diagnostic=await dense.evaluate(()=>{const view=window.nav.captureView();return {now:performance.now(),alpha:window.nav.sim.alpha(),keepLayout:window.nav.keepLayout,stats:window.motionStats,frames:window.slowFrameStats,view:{...view,layout:view.layout.slice(0,8)}};});
    console.error('DENSE_NAVIGATOR_SETTLE_DIAGNOSTIC '+JSON.stringify(diagnostic));
    await mkdir('artifacts',{recursive:true});await writeFile('artifacts/dense-navigator-settle-diagnostic.json',JSON.stringify(diagnostic,null,2));
    await dense.screenshot({path:'artifacts/dense-navigator-settle-failure.png',timeout:5000}).catch(()=>{});
    throw error;
  }
  const slowProof=await dense.evaluate(()=>({alpha:window.nav.sim.alpha(),settled:window.nav.captureView().settled,stats:window.motionStats,frames:window.slowFrameStats,now:performance.now()}));
  const elapsedSeconds=(slowProof.now-slowProof.stats.started)/1000;
  assert.equal(slowProof.alpha,0);assert.equal(slowProof.settled,true,'the real solver freezes after completing its remaining cooling');
  assert.ok(slowProof.stats.completionTicks>0&&slowProof.stats.freezes.length>0&&slowProof.stats.freezes.every(f=>f.alpha<f.minimum),'remaining force iterations reach alphaMin before freeze resets alpha to zero');
  assert.ok(slowProof.stats.ticks>0&&slowProof.stats.ticks/elapsedSeconds<20,'the regression actually limits force timer callbacks below 20Hz');
  assert.ok(slowProof.frames.maxGap>=80&&slowProof.frames.frames/((slowProof.frames.last-slowProof.frames.started)/1000)<20,'the real renderer also runs below 20fps');
  await dense.close();
  // Each image-bearing node is a colored frame: cast and props in a circle, places and time points in their picture's shape. Media history and the
  // cast's encountered storyboard frames stay in the scrollable right details panel: the profile picture leads, six frames show,
  // "Show all" opens the rest.
  const gallery=await browser.newPage({viewport:{width:1100,height:700}});
  gallery.on('pageerror',error=>errors.push(error.message));
  await gallery.route('**/media-harness.html',route=>route.fulfill({
    contentType:'text/html',body:'<html><body style="margin:0"><div id="graph" style="width:1100px;height:700px"></div></body></html>',
  }));
  await gallery.goto('http://127.0.0.1:5181/media-harness.html');
  const imageBase='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="120" height="200"><rect width="120" height="200" fill="orange"/></svg>');
  await gallery.evaluate(async thumb=>{
    const {GraphNavigator}=await import('/src/index.ts');
    window.nav=new GraphNavigator(document.querySelector('#graph'));
    window.galleryGraph={
      nodes:[{id:'character_ren',type:'L4.CAST',label:'Ren',thumbnail_url:thumb,thumbnail_ratio:0.6,
        media:[{media_id:'media_portrait',thumbnail_url:thumb+'#profile',role:'icon',label:'Profile',section:'profile'},
          ...Array.from({length:12},(_,i)=>({media_id:'media_frame_'+i,thumbnail_url:thumb+'#frame-'+i,role:'frame',label:'Frame '+i,section:'storyboard',time_point:'time_point_0001'}))]}],
      timepoints:[{id:'time_point_0001',index:0,label:'Scene',thumbnail_url:thumb,thumbnail_ratio:1.777,
        media:[{media_id:'media_frame',thumbnail_url:thumb,role:'frame',label:'Storyboard frame'}]}],
      edges:[{source:'character_ren',target:'time_point_0001',kind:'time_point'}]};
    await window.nav.load(window.galleryGraph);
    window.nav.selectById('character_ren');
  },imageBase);
  await gallery.waitForFunction(()=>document.querySelectorAll('[data-media-gallery] img').length===6);
  const result=await gallery.evaluate(()=>{
    const n=window.nav.nodes.get('character_ren'),frame=window.nav.frameSize(n);
    const panel=document.querySelector('[data-detail]'),grid=panel.querySelector('[data-media-gallery]');
    return {selected:window.nav.snapshot().selected?.id,ratio:frame.w/frame.h,items:grid.querySelectorAll('img').length,
      hero:panel.querySelector('img[data-preview]')?.getAttribute('src'),more:panel.querySelector('[data-mwp-act="toggle"][data-key="media"]')?.textContent,
      heading:panel.textContent};
  });
  assert.equal(result.selected,'character_ren');
  assert.ok(Math.abs(result.ratio-1)<.001,'a cast profile picture sits in a circle frame, whatever the picture\'s shape');
  assert.ok(result.hero?.endsWith('#profile'),'the profile reference leads the panel');
  assert.equal(result.items,6);assert.equal(result.more,'Show all 12','the rest of the frames are one click away');
  assert.match(result.heading,/Time point 1/);
  await gallery.locator('[data-panel-toggle]').click();
  await gallery.locator('[data-detail] [data-mwp-act="toggle"][data-key="media"]').click();
  await gallery.waitForFunction(()=>document.querySelectorAll('[data-media-gallery] img').length===12);
  await gallery.evaluate(async()=>{
    const panel=document.querySelector('[data-detail]');panel.scrollTop=140;
    window.galleryBefore={view:window.nav.captureView(),scroll:panel.scrollTop,scrollable:panel.scrollHeight>panel.clientHeight};
    window.galleryGraph.nodes[0].media.push({media_id:'media_new',thumbnail_url:window.galleryGraph.nodes[0].thumbnail_url+'#new',role:'frame',section:'storyboard',label:'New frame'});
    await window.nav.sync(window.galleryGraph);
  });
  const after=await gallery.evaluate(()=>({view:window.nav.captureView(),scroll:document.querySelector('[data-detail]').scrollTop,
    count:document.querySelectorAll('[data-media-gallery] img').length}));
  const before=await gallery.evaluate(()=>window.galleryBefore);
  assert.equal(before.scrollable,true,'all contacted frames scroll in the sidebar');
  assert.equal(after.view.selected,before.view.selected);
  assert.deepEqual(after.view.camera,before.view.camera);
  assert.equal(after.scroll,before.scroll,'incremental media append preserves the details scroll');
  assert.equal(after.count,13,'an open "Show all" stays open across a live update');
  await gallery.close();
  assert.deepEqual(errors, []);
  console.log('PASS: preview refresh without blanking; canonical time indices, TP7 view/selection, passive layout, reorder/removal and settled restoration.');
} finally { await browser.close(); }

