import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
import {readFile,mkdir} from 'node:fs/promises';
import {createServer} from 'node:http';
const require=createRequire(resolve(process.env.RUNNER_TEMP,'navigator-check/package.json'));
const {chromium}=require('playwright'),{PNG}=require('pngjs');
const html=await readFile('dist/graph-widget.html','utf8');
const server=createServer((req,res)=>{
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
 assert.deepEqual(errors,[]);
 await mkdir('artifacts',{recursive:true});await page.screenshot({path:'artifacts/packaged-sdk-widget.png'});
}finally{await browser.close();await new Promise(r=>server.close(r));}
