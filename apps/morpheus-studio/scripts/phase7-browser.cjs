// Real localhost acceptance: no IPC/network fixtures. Evidence/profile stay outside Git.
const {chromium, expect}=require('@playwright/test');
const fs=require('node:fs');const path=require('node:path');
const access=process.argv[2],mode=process.argv[3];
const base=process.env.PHASE7_EVIDENCE;
if(!base||!['A','B','C'].includes(access))throw Error('PHASE7_EVIDENCE and access A/B/C required');
const project=path.join('C:/Users/Nikoles/Documents/Morpheus Projects','phase7_'+access.toLowerCase());
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.MORPHEUS_RENDER_BROWSER,proxy:{server:'http://127.0.0.1:5198',bypass:'127.0.0.1,localhost'}});
 const page=await browser.newPage({viewport:{width:1600,height:1050}});
 const errors=[],requests=[];
 const step=label=>fs.appendFileSync(path.join(base,`${access}-${mode}-steps.log`),`${new Date().toISOString()} ${label}\n`);
 step('browser opened');
 page.setDefaultTimeout(30000);
 page.on('pageerror',e=>errors.push(e.message));
 page.on('request',r=>{const u=new URL(r.url());requests.push({at:new Date().toISOString(),origin:u.origin,path:u.pathname,method:r.method()});});
 await page.addInitScript(({project})=>{
  localStorage.setItem('morpheus.tour.v1','done');localStorage.setItem('morpheus.reopenLast','1');localStorage.setItem('morpheus.lastProjectPath',project);
  localStorage.setItem('morpheus.chatModel.v1',JSON.stringify({provider:'codex',model:'gpt-6-luna',effort:'low'}));
 },{project});
 try{
  await page.goto('http://127.0.0.1:5187');
  step('page loaded');
  await expect(page.getByTestId('director-chat')).toBeVisible({timeout:60000});
  if(mode==='chat'){
   const prompt=fs.readFileSync(path.join(base,`${access}-${process.argv[4]}-prompt.txt`),'utf8');
   const input=page.locator('.studio-composer textarea');
   const fallback=page.getByTestId('director-chat').locator('textarea');
   const composer=await input.count()?input:fallback;
   await expect(composer).toBeEnabled({timeout:60000});
   await composer.fill(prompt);
   const response=page.waitForResponse(async r=>r.url().includes('/local-dev-ipc')&&r.request().postDataJSON()?.channel==='chat:send',{timeout:1900000});
   await composer.press('Enter');
   const reply=await response;
   fs.writeFileSync(path.join(base,`${access}-${process.argv[4]}-ui-response.json`),JSON.stringify(await reply.json(),null,2));
   await expect(composer).toBeEnabled({timeout:30000});
  }
  if(mode==='finish'||mode==='approval'){
   await expect(page.getByRole('complementary',{name:'Media approvals'})).toBeVisible({timeout:60000});
   await page.getByText('Review exact request',{exact:true}).first().click();
   step('approval expanded');
   await page.screenshot({path:path.join(base,`${access}-approval.png`),fullPage:true});
   const cardText=await page.getByRole('complementary',{name:'Media approvals'}).innerText();
   fs.writeFileSync(path.join(base,`${access}-approval.txt`),cardText);
   if(mode==='finish'){
   // No confirm button is clicked. Edit existing supplied media only.
   await page.getByRole('tab',{name:'Video',exact:true}).click();
   step('video clicked');
   await expect(page.getByRole('heading',{name:'Project media'})).toBeVisible({timeout:60000});
   step('video loaded');
   const clips=page.locator('.ve-lane > button');
   if(!await clips.count()){
    await page.locator('.ve-preview aside > button').filter({hasText:'video/mp4'}).first().click();
   }else await clips.first().click();
   await page.getByLabel('Clip duration',{exact:true}).fill('90');
   await page.getByLabel('Clip trim',{exact:true}).fill('0');
   await page.getByLabel('Clip track',{exact:true}).selectOption('v2');
   await page.getByRole('button',{name:'Save edit',exact:true}).click();
   await expect(page.getByText(/Saved revision/)).toBeVisible();
   await page.screenshot({path:path.join(base,`${access}-video-edit.png`),fullPage:true});
   await page.getByRole('button',{name:'Render video',exact:true}).click();
   await expect(page.getByText('Rendered on this computer')).toBeVisible({timeout:240000});
   const render=await page.locator('.ve-result code').textContent();
   fs.writeFileSync(path.join(base,`${access}-render.json`),JSON.stringify({project,render,path:path.join(project,render),timeline:JSON.parse(fs.readFileSync(path.join(project,'video-editor/timeline.json'),'utf8'))},null,2));
   await page.locator('.ve-result').scrollIntoViewIfNeeded();
   await page.screenshot({path:path.join(base,`${access}-render.png`),fullPage:true});
   await page.reload();await page.getByRole('tab',{name:'Video',exact:true}).click();
   await expect(page.locator('.ve-lane > button')).not.toHaveCount(0);
   }
  }
  await page.screenshot({path:path.join(base,`${access}-${mode}.png`),fullPage:true});
  fs.writeFileSync(path.join(base,`${access}-${mode}-body.txt`),await page.locator('body').innerText());
  if(errors.length)throw Error(errors.join('\n'));
 }catch(e){fs.writeFileSync(path.join(base,`${access}-${mode}-failure.txt`),String(e.stack));await page.screenshot({path:path.join(base,`${access}-${mode}-failure.png`),fullPage:true,timeout:10000}).catch(()=>{});throw e;}
 finally{fs.writeFileSync(path.join(base,`${access}-${mode}-browser-network.json`),JSON.stringify({requests,errors},null,2));await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
