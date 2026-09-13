import { test, expect, type Page } from '@playwright/test';
// Component integration with explicit in-memory API/Storage doubles. Not a live run.
test.beforeEach(async ({ page }) => {
  page.on('pageerror', error => { throw error; });
  await page.route('**/api/**', route => route.fulfill({json:{}}));
});
const saved = (page: Page) => page.getByRole('img', { name:'Accepted lamp in warm light' });
test('stopped plan closes, creates a new plan and resumes once while accepted output stays visible', async ({page}) => {
  await page.goto('/e2e/fixtures/studio-recovery.html');
  await expect(saved(page)).toBeVisible();
  await expect.poll(() => saved(page).evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
  await page.getByRole('button',{name:'Production stopped. Review the saved plan to continue or end it.'}).click();
  await expect(page.getByRole('dialog').getByText('Production is stopped. Saved results remain available.')).toBeVisible();
  await expect(page.getByText('Sequential production is running.')).toHaveCount(0);
  await expect(page.getByText(/Sequential Director production is running/)).toHaveCount(0);
  await expect(page.getByRole('dialog').getByText(/Production is stopped. Review the saved plan/)).toBeVisible();
  await page.getByRole('button',{name:'End production',exact:true}).click();
  await page.getByLabel('Reason for ending this production').fill('End the stopped plan; retain paid output and approve current continuation.');
  await page.getByRole('button',{name:'Confirm end',exact:true}).evaluate((b:HTMLButtonElement)=>{b.click();b.click();});
  await expect(page.getByRole('button',{name:'Generate',exact:true})).toBeEnabled();
  await page.getByRole('button',{name:'Generate',exact:true}).evaluate((b:HTMLButtonElement)=>{b.click();b.click();});
  await page.getByRole('button',{name:'Resume saved work',exact:true}).evaluate((b:HTMLButtonElement)=>{b.click();b.click();});
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(saved(page)).toBeVisible();
  await expect.poll(()=>page.evaluate(()=>(window as unknown as { __recoveryCounts: Record<string, number> }).__recoveryCounts)).toEqual({close:1,create:1,resume:1,unexpected:0});
});
test('exhausted allowance retains server guidance and disables further dispatch',async({page})=>{
  await page.goto('/e2e/fixtures/studio-recovery.html?case=exhausted');
  await expect(saved(page)).toBeVisible();
  await expect(page.getByRole('button',{name:/This production plan has used its approved response-repair/})).toBeDisabled();
  expect(await page.evaluate(()=>(window as unknown as { __recoveryCounts: Record<string, number> }).__recoveryCounts)).toEqual({close:0,create:0,resume:0,unexpected:0});
});
test('expired evidence permits plan review with the exact actionable explanation',async({page})=>{
  await page.goto('/e2e/fixtures/studio-recovery.html?case=expired');
  await expect(saved(page)).toBeVisible();
  await page.getByRole('button',{name:/Review this production plan. Its provider evidence/}).click();
  await expect(page.getByRole('dialog').getByText(/Its provider evidence needs renewal/)).toBeVisible();
  await expect(page.getByRole('button',{name:'End production',exact:true})).toBeEnabled();
  await expect(page.getByRole('button',{name:/Resume saved work|Continue generating|Resume Director repair/})).toHaveCount(0);
  expect(await page.evaluate(()=>(window as unknown as { __recoveryCounts: Record<string, number> }).__recoveryCounts)).toEqual({close:0,create:0,resume:0,unexpected:0});
});
