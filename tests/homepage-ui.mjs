import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdir} from 'node:fs/promises';
import path from 'node:path';
import {chromium} from '@playwright/test';
import {connectorCatalog} from '../src/cloud-catalog.js';
const root=path.resolve(import.meta.dirname,'../..'),home=path.join(root,'homepage'),url='http://127.0.0.1:44661';
const vite=spawn(process.execPath,[path.join(home,'node_modules/vite/bin/vite.js'),'--host','127.0.0.1','--port','44661','--strictPort'],{cwd:home,stdio:['ignore','pipe','pipe']});
let log='';vite.stdout.on('data',d=>log+=d);vite.stderr.on('data',d=>log+=d);
let browser;
try{
 let available=false;for(let i=0;i<50;i++){try{available=(await fetch(url+'/e2e/cloud-preview.html')).ok;if(available)break;}catch{}await new Promise(r=>setTimeout(r,100));}
 assert.ok(available,'Preview server did not start: '+log);
 try{browser=await chromium.launch({headless:true,channel:'chrome'});}catch{browser=await chromium.launch({headless:true,channel:'msedge'});}
 const context=await browser.newContext({viewport:{width:1280,height:1000},permissions:['clipboard-read','clipboard-write']});
 const errors=[];const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
 const headers={'access-control-allow-origin':'*','access-control-allow-headers':'Authorization, Content-Type','access-control-allow-methods':'GET, POST, OPTIONS'};
 await context.route('https://cloud.test/**',async route=>{
  const request=route.request();if(request.method()==='OPTIONS')return route.fulfill({status:204,headers});
  const pathname=new URL(request.url()).pathname;
  const data=pathname==='/connection-catalog'?connectorCatalog({},'https://cloud.test'):pathname.startsWith('/oauth/requests/')?{client_name:'Fixture Claude',scopes:['projects:read']}:
   {connections:[{id:'11111111-1111-4111-8111-111111111111',client_name:'Fixture Claude',scopes:['projects:read'],revoked_at:null}]};
  await route.fulfill({status:200,headers,contentType:'application/json',body:JSON.stringify(data)});
 });
 await page.goto(url+'/e2e/cloud-preview.html');
 await page.getByRole('heading',{name:'Connector availability'}).waitFor();
 await page.getByText('Fixture Claude',{exact:false}).waitFor();
 assert.equal(await page.getByRole('button',{name:'OAuth implementation pending'}).count(),2);
 assert.ok(await page.getByRole('button',{name:'OAuth implementation pending'}).first().isDisabled());
 assert.ok(await page.getByText('Media-provider OAuth and generation dispatch are not implemented yet.',{exact:false}).isVisible());
 assert.ok((await page.locator('a[href*="claude.ai/customize/connectors"]').getAttribute('href')).includes('modal=add-custom-connector'));
 await page.getByTestId('cloud-copy-url').click();assert.equal(await page.evaluate(()=>navigator.clipboard.readText()),'https://cloud.test/mcp');
 await page.getByRole('button',{name:'Claude',exact:true}).click();assert.equal(await page.getByRole('button',{name:'Claude',exact:true}).getAttribute('aria-pressed'),'true');
 await page.waitForFunction(()=>Number(getComputedStyle(document.querySelector('.splash-body')).opacity)>=0.99);
 const evidence=path.join(root,'evidence');await mkdir(evidence,{recursive:true});
 await page.screenshot({path:path.join(evidence,'cloud-connectors-desktop.png'),fullPage:true,animations:'disabled'});
 await page.setViewportSize({width:390,height:844});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),'Mobile layout overflows viewport');
 await page.screenshot({path:path.join(evidence,'cloud-connectors-mobile.png'),fullPage:true,animations:'disabled'});
 await page.emulateMedia({reducedMotion:'reduce'});assert.equal(await page.getByTestId('pulse-fixture').evaluate(el=>getComputedStyle(el).animationName),'none');
 await page.goto(url+'/e2e/cloud-preview.html?request='+'r'.repeat(43)+'&terms=no');
 await page.getByRole('button',{name:'Allow connection'}).waitFor();assert.ok(await page.getByRole('button',{name:'Allow connection'}).isDisabled());
 assert.ok((await page.getByRole('link',{name:'review the current beta terms'}).getAttribute('href')).startsWith('#/connectors?request='));
 assert.ok(await page.getByRole('button',{name:'Deny',exact:true}).isEnabled());
 assert.deepEqual(errors,[]);
 console.log('PASS: desktop/mobile layout, URL copy, Claude setup link, disabled provider buttons, reduced motion and cloud terms-review route.');
 console.log('Screenshots: '+evidence+' (explicit test fixtures, not real account connections).');
}finally{if(browser)await browser.close();vite.kill();}
