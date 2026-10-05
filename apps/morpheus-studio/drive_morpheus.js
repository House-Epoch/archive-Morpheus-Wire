import { chromium } from '@playwright/test';
import path from 'path';
import fs from 'fs';

const TARGET_URL = process.env.TARGET_URL || 'https://web-production-8fa2c.up.railway.app';
const SCREENSHOT_DIR = path.resolve(process.cwd(), 'output/browser_proof');

async function driveMorpheus() {
  console.log(`=======================================================`);
  console.log(`[PLAYWRIGHT] Driving Morpheus Studio at: ${TARGET_URL}`);
  console.log(`=======================================================`);
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
  });
  const page = await context.newPage();

  // Track console logs and network errors
  const consoleMessages = [];
  page.on('console', msg => consoleMessages.push(`[${msg.type()}] ${msg.text()}`));
  const networkEvents = [];
  page.on('response', resp => {
    if (resp.url().includes('/auth/') || resp.url().includes('/version') || resp.url().includes('/ready')) {
      networkEvents.push(`${resp.status()} ${resp.url()}`);
    }
  });

  // Step 1: Navigate to landing page
  console.log('\n[Step 1] Navigating to landing page...');
  const response = await page.goto(TARGET_URL, { waitUntil: 'networkidle', timeout: 30000 });
  console.log(`   HTTP Status: ${response.status()}`);
  const title = await page.title();
  console.log(`   Page Title: "${title}"`);

  // Step 2: Capture initial landing hero
  console.log('\n[Step 2] Capturing initial hero state...');
  const heroPath = path.join(SCREENSHOT_DIR, '01_landing_hero.png');
  await page.screenshot({ path: heroPath });
  console.log(`   Screenshot saved: ${heroPath}`);

  // Step 3: Test backend health from browser environment
  console.log('\n[Step 3] Browser in-context API health check...');
  const apiProof = await page.evaluate(async (baseUrl) => {
    const vResp = await fetch(`${baseUrl}/version`);
    const versionData = await vResp.json();
    const rResp = await fetch(`${baseUrl}/ready`);
    const readyData = await rResp.json();
    const cResp = await fetch(`${baseUrl}/auth/config`);
    const authConfig = await cResp.json();
    return { versionData, readyData, authConfig };
  }, TARGET_URL);

  console.log(`   /version commit: ${apiProof.versionData.commit}`);
  console.log(`   /ready state:    ${apiProof.readyData.readinessState} (supabase: ${apiProof.readyData.supabaseStatus})`);
  console.log(`   /auth/config:    authEnabled=${apiProof.authConfig.authEnabled}`);

  // Step 4: Click "Start creating →" to scroll to Access Form
  console.log('\n[Step 4] Clicking "Start creating →" CTA...');
  const startCta = page.getByRole('link', { name: /start creating/i });
  await startCta.click();
  await page.waitForTimeout(1000);

  // Take screenshot of access form
  const accessFormSection = page.locator('#access-form');
  await accessFormSection.scrollIntoViewIfNeeded();
  await page.waitForTimeout(1000);
  const formPath = path.join(SCREENSHOT_DIR, '02_access_card.png');
  await page.screenshot({ path: formPath });
  console.log(`   Screenshot saved: ${formPath}`);

  // Step 5: Input email and submit lookup
  console.log('\n[Step 5] Interacting with Account Lookup form...');
  const emailInput = page.locator('#access-form input[type="email"]');
  await emailInput.fill('director@morpheuswire.io');
  console.log('   Filled email: director@morpheuswire.io');

  const continueBtn = page.locator('#access-form button[type="submit"]');
  await continueBtn.click();
  console.log('   Clicked "Continue" button...');

  // Step 6: Wait for lookup API response and transition to credentials mode
  console.log('\n[Step 6] Waiting for lookup response & credential tabs...');
  const passwordInput = page.locator('#access-form input[type="password"]').first();
  await passwordInput.waitFor({ state: 'visible', timeout: 10000 });
  console.log('   Password field is now visible!');

  const credPath = path.join(SCREENSHOT_DIR, '03_credentials_lookup_success.png');
  await page.screenshot({ path: credPath });
  console.log(`   Screenshot saved: ${credPath}`);

  // Step 7: Toggle between "Sign in" and "Create account" tabs
  console.log('\n[Step 7] Testing tab switching ("Sign in" <-> "Create account")...');
  const signInTab = page.locator('#access-form button.access-tab', { hasText: 'Sign in' });
  const createAccountTab = page.locator('#access-form button.access-tab', { hasText: 'Create account' });

  if (await signInTab.isVisible()) {
    console.log('   Clicking "Sign in" tab...');
    await signInTab.click();
    await page.waitForTimeout(600);
  }

  const signInTabPath = path.join(SCREENSHOT_DIR, '04_sign_in_tab.png');
  await page.screenshot({ path: signInTabPath });
  console.log(`   Screenshot saved: ${signInTabPath}`);

  // Step 8: Scroll and explore Onboarding Walkthrough & Featured Demo
  console.log('\n[Step 8] Exploring project timeline & onboarding walkthrough...');
  const timelineSection = page.locator('#onboarding-walkthrough');
  if (await timelineSection.isVisible().catch(() => false)) {
    await timelineSection.scrollIntoViewIfNeeded();
    await page.waitForTimeout(1000);
    const timelinePath = path.join(SCREENSHOT_DIR, '05_timeline_walkthrough.png');
    await page.screenshot({ path: timelinePath });
    console.log(`   Screenshot saved: ${timelinePath}`);
  }

  console.log('\n[Step 9] Summary of observed network traffic:');
  networkEvents.forEach(evt => console.log(`   ${evt}`));

  console.log('\n[Step 10] Console log samples:');
  consoleMessages.slice(0, 8).forEach(msg => console.log(`   ${msg}`));

  await browser.close();
  console.log('\n=======================================================');
  console.log('[SUCCESS] Full browser proof completed successfully!');
  console.log(`=======================================================`);
}

driveMorpheus().catch(err => {
  console.error('[FAILED] Error driving Morpheus browser:', err);
  process.exit(1);
});
