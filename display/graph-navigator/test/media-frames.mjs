// Browser coverage for the real Graph Navigator; fixtures stay in the test runner.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { mkdir } from 'node:fs/promises';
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
    await window.nav.load(window.graph);window.nav.setWindow(6,3);window.nav.selectById('tp_7');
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
  assert.deepEqual(errors, []);
  console.log('PASS: preview refresh without blanking; canonical time indices, TP7 view/selection, passive layout, reorder/removal and settled restoration.');
} finally { await browser.close(); }

