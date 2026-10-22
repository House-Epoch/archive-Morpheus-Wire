// Real local-host acceptance. Requires a prepared Harbor Light copy, never mocks IPC.
const { chromium, expect } = require('@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
const base = process.env.PHASE6_EVIDENCE || 'D:/Luna Portal/Tools/state/NK-Onyx/phase6';
const project = path.join(base,'harbor-light');
(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true});
  const page=await browser.newPage({viewport:{width:1600,height:1050}});
  const savedFile=path.join(project,'video-editor/timeline.json');
  const initialRevision=fs.existsSync(savedFile)?JSON.parse(fs.readFileSync(savedFile,'utf8')).revision:0;
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(({project})=>{localStorage.setItem('morpheus.tour.v1','done');localStorage.setItem('morpheus.reopenLast','1');localStorage.setItem('morpheus.lastProjectPath',project);},{project});
  try {
    await page.goto('http://127.0.0.1:5186');
    await expect(page.getByRole('button',{name:'characters: Mara'})).toBeVisible({timeout:60000});
    await page.waitForTimeout(900);
    await page.screenshot({path:path.join(base,'graph.png'),fullPage:true});
    await page.getByLabel('Graph zoom').fill('110');
    await expect(page.getByText('110%')).toBeVisible();
    await page.getByLabel('Story scope').fill('1');
    await page.getByRole('button',{name:'characters: Mara'}).click();
    await expect(page.getByRole('heading',{name:'State variants'})).toBeVisible();
    await expect(page.getByRole('heading',{name:'Appears in'})).toBeVisible();
    await expect(page.locator('.nv-detail video')).toHaveCount(1);
    await expect(page.locator('.nv-detail img')).toHaveCount(4);
    await page.waitForTimeout(600);
    await page.screenshot({path:path.join(base,'cast-media.png'),fullPage:true});
    await page.getByRole('button',{name:'← Node track'}).click();
    await page.getByRole('button',{name:'time_point: time_point_0001',exact:true}).click();
    await expect(page.getByRole('heading',{name:'Source slices'})).toBeVisible();
    await expect(page.locator('.nv-detail blockquote')).toContainText('Mara lights an old brass lantern');
    await page.screenshot({path:path.join(base,'timepoint.png'),fullPage:true});
    await page.getByRole('tab',{name:'Video',exact:true}).click();
    await expect(page.getByRole('heading',{name:'Project media'})).toBeVisible();
    while(await page.locator('.ve-lane > button').count()){await page.locator('.ve-lane > button').first().click();await page.getByRole('button',{name:'Remove clip',exact:true}).click();}
    const mediaButtons=page.locator('.ve-preview aside > button');
    await expect(mediaButtons).toHaveCount(5);
    // Existing Harbor Light video plus its real extracted dialogue audio.
    await mediaButtons.filter({hasText:'video/mp4'}).click();
    await page.getByLabel('Clip duration',{exact:true}).fill('90');
    await page.getByLabel('Clip trim',{exact:true}).fill('15');
    await page.getByLabel('Clip volume',{exact:true}).fill('0');
    await page.getByLabel('Clip track',{exact:true}).selectOption('v2');
    await mediaButtons.filter({hasText:'audio/wav'}).click();
    await page.getByLabel('Clip duration',{exact:true}).fill('90');
    await page.getByLabel('Clip trim',{exact:true}).fill('15');
    await page.getByLabel('Clip track',{exact:true}).selectOption('a2');
    await page.getByRole('button',{name:'Save edit',exact:true}).click();
    await expect(page.getByText(`Saved revision ${initialRevision+1}`,{exact:false})).toBeVisible();
    await page.getByRole('button',{name:'Undo',exact:true}).click();
    await page.getByRole('button',{name:'Redo',exact:true}).click();
    await page.getByRole('button',{name:'Save edit',exact:true}).click();
    await expect(page.getByText(`Saved revision ${initialRevision+2}`,{exact:false})).toBeVisible();
    await page.screenshot({path:path.join(base,'video-edit.png'),fullPage:true});
    await page.getByRole('button',{name:'Render video',exact:true}).click();
    await expect(page.getByText('Rendered on this computer')).toBeVisible({timeout:240000});
    const render=await page.locator('.ve-result code').textContent();
    await page.screenshot({path:path.join(base,'render-complete.png'),fullPage:true});
    await page.reload();
    await expect(page.getByRole('tab',{name:'Video',exact:true})).toBeVisible({timeout:60000});
    await page.getByRole('tab',{name:'Video',exact:true}).click();
    await expect(page.locator('.ve-lane > button')).toHaveCount(2);
    await expect(page.getByText(`Saved revision ${initialRevision+2}`,{exact:false})).toBeVisible();
    await page.getByRole('tab',{name:'Graph Navigator',exact:true}).click();
    await expect(page.getByRole('button',{name:'characters: Mara'})).toBeVisible();
    await expect(page.getByText('Chat session belongs to a different project directory.')).toHaveCount(0);
    fs.writeFileSync(path.join(base,'clickthrough.json'),JSON.stringify({url:page.url(),project,screenshots:['graph.png','cast-media.png','timepoint.png','video-edit.png','render-complete.png'],renderedVideo:path.join(project,render),errors,timeline:JSON.parse(fs.readFileSync(path.join(project,'video-editor/timeline.json'),'utf8'))},null,2));
    if(errors.length)throw new Error(errors.join('\n'));
    console.log('Click-through and actual render passed:',path.join(project,render));
  } catch(e) {await page.screenshot({path:path.join(base,'failure.png'),fullPage:true});fs.writeFileSync(path.join(base,'failure.txt'),e.stack+'\n'+await page.locator('body').innerText());throw e;}
  finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
