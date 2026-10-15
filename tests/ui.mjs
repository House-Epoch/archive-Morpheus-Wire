import {chromium} from '@playwright/test';
import {mkdir,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {uiStack} from './ui-stack.js';
const s=await uiStack();let browser;
try{
 browser=await chromium.launch({headless:true,executablePath:process.env.MWCP_TEST_BROWSER||undefined});
 await mkdir('evidence',{recursive:true});
 const page=await browser.newPage({viewport:{width:1440,height:900}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto(s.url);const frame=page.frameLocator('iframe');
 await frame.getByRole('button',{name:'Create project',exact:true}).waitFor();
 await frame.getByLabel('New project name').fill('Local verification project');
 await frame.getByRole('button',{name:'Create project',exact:true}).click();
 await frame.getByRole('tab',{name:'Documents'}).waitFor();
 await frame.getByRole('button',{name:/source_files\/onboarding_config/}).click();
 await frame.locator('pre').filter({hasText:'creativeFreedom'}).waitFor();
 await page.screenshot({path:'evidence/widget-desktop.png',fullPage:true});
 await frame.getByRole('tab',{name:'Graph',exact:true}).click();
 await frame.locator('pre').filter({hasText:'nodes'}).waitFor();
 await frame.getByRole('tab',{name:'Media',exact:true}).click();
 await frame.getByText('No media in this project.').waitFor();
 await page.setViewportSize({width:390,height:844});
 await page.screenshot({path:'evidence/widget-mobile.png',fullPage:true});
 assert.equal(await frame.locator('body').evaluate(e=>e.scrollWidth>window.innerWidth),false);
 await frame.getByRole('button',{name:'Fullscreen',exact:true}).click();
 await frame.getByRole('button',{name:'Compact',exact:true}).waitFor();
 await frame.getByRole('button',{name:'Library',exact:true}).click();
 await frame.getByRole('button',{name:/Local verification project/}).waitFor();
 assert.equal((await s.db.query('select * from public.mwcp_projects')).rows.length,1);
 assert.equal(errors.length,0,errors.join('\n'));
 await writeFile('evidence/ui-results.json',JSON.stringify({fixture:true,viewports:['1440x900','390x844'],checks:['bridge handshake','create durable project','read onboarding','query empty graph','media empty state','fullscreen','library reopen','no horizontal overflow'],browserErrors:errors},null,2));
 console.log('UI fixture checks passed; screenshots saved. Live ChatGPT/Storage not verified.');
}catch(e){console.error('UI VALIDATION FAILED (not skipped):',e.message);process.exitCode=1;}
finally{if(browser)await browser.close();await s.close();}
