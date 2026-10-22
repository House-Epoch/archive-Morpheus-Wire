const {chromium,expect}=require('@playwright/test');
const fs=require('node:fs'),path=require('node:path');
const base=process.env.PHASE6_EVIDENCE||'D:/Luna Portal/Tools/state/NK-Onyx/phase6';
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 const page=await browser.newPage({viewport:{width:1600,height:1050}}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(project=>{localStorage.setItem('morpheus.tour.v1','done');localStorage.setItem('morpheus.reopenLast','1');localStorage.setItem('morpheus.lastProjectPath',project);},path.join(base,'harbor-light'));
 try {
  await page.goto('http://127.0.0.1:5186');
  await expect(page.getByRole('button',{name:'characters: Mara'})).toBeVisible({timeout:60000});
  await page.waitForTimeout(800);
  await page.screenshot({path:path.join(base,'graph-final.png'),fullPage:true});
  await page.getByRole('button',{name:'characters: Mara'}).click();
  await page.screenshot({path:path.join(base,'cast-final.png'),fullPage:true});
  await page.getByTestId('topbar-settings').click();
  const nav=page.getByRole('navigation',{name:'Settings sections'});
  for(const name of ['Models','Higgsfield','Media','Engine','Storage','General']){
   await nav.getByRole('button',{name,exact:true}).click();
   await expect(nav.getByRole('button',{name,exact:true})).toBeVisible();
  }
  await page.screenshot({path:path.join(base,'settings.png'),fullPage:true});
  await page.locator('.studio-settings-back').click();
  await expect(page.getByRole('heading',{name:'State variants'})).toBeVisible();
  await page.getByTestId('topbar-projects').click();
  await expect(page.getByTestId('shelf-open')).toBeVisible({timeout:60000});
  await page.screenshot({path:path.join(base,'shelf.png'),fullPage:true});
  await page.getByTestId('shelf-open').click();
  await expect(page.getByRole('button',{name:'characters: Mara'})).toBeVisible({timeout:60000});
  await page.getByRole('tab',{name:'Video',exact:true}).click();
  await expect(page.locator('.ve-lane > button')).toHaveCount(2);
  await page.locator('.ve-tasks').scrollIntoViewIfNeeded();
  await page.screenshot({path:path.join(base,'tracks-and-tasks.png'),fullPage:true});
  await page.setViewportSize({width:1100,height:850});
  await page.getByRole('tab',{name:'Graph Navigator',exact:true}).click();
  await page.waitForTimeout(700);
  await page.screenshot({path:path.join(base,'graph-compact.png'),fullPage:true});
  await expect(page.getByLabel('Graph zoom')).toBeVisible();
  if(errors.length)throw Error(errors.join('\n'));
  fs.writeFileSync(path.join(base,'navigation.json'),JSON.stringify({settings:['Models','Higgsfield','Media','Engine','Storage','General'],returnedToProject:true,shelfReopened:true,savedClips:2,viewports:['1600x1050','1100x850'],errors},null,2));
  console.log('Settings, shelf, project, Video task track and responsive navigation passed.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
