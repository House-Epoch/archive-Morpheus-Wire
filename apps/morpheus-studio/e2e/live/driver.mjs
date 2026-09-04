// Live Studio driver: a persistent Chromium profile signed in as the
// operator-configured test account (the same TEST_ACCOUNT_USER /
// TEST_USER_PASSWORD env the post-deploy smoke uses), plus a tiny task runner
// so an operator or agent can act on the deployed app step by step.
//
//   node e2e/live/driver.mjs login
//   node e2e/live/driver.mjs task <file.mjs>   # default export: async ({page, expect, helpers}) => result
//   node e2e/live/driver.mjs shot <out.png> [url]
//
// Credentials are read from the environment only; nothing is logged.
import { chromium } from '@playwright/test';
import { expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const BASE = process.env.PLAYWRIGHT_BASE_URL || 'https://app.morpheuswire.io';
const PROFILE = process.env.MW_LIVE_PROFILE_DIR || path.resolve('output/live-profile');
const EMAIL = process.env.TEST_ACCOUNT_USER || process.env.MORPHEUS_TEST_EMAIL || '';
const PASSWORD = process.env.TEST_USER_PASSWORD || process.env.MORPHEUS_TEST_PASSWORD || '';
const HEADLESS = process.env.MW_LIVE_HEADED ? false : true;

function log(...args) {
  console.error(`[live-driver ${new Date().toISOString()}]`, ...args);
}

async function isSignedIn(page) {
  return page.getByTestId('nav-brand-home').isVisible().catch(() => false);
}

async function login(page) {
  if (!EMAIL || !PASSWORD) {
    throw new Error('TEST_ACCOUNT_USER / TEST_USER_PASSWORD are not set in the environment');
  }
  await page.goto(`${BASE}/?surface=landing`, { waitUntil: 'domcontentloaded' });
  // A landing that offers "Open studio" already holds a session.
  const openStudio = page.getByRole('link', { name: 'Open studio' }).or(page.getByRole('button', { name: 'Open studio' }));
  if (await openStudio.first().isVisible().catch(() => false)) {
    await openStudio.first().click();
    await expect(page.getByTestId('nav-brand-home').or(page.getByTestId('project-workspace-shell'))).toBeVisible({ timeout: 60_000 });
    log('existing session via Open studio');
    return;
  }
  const landingSignIn = page.getByRole('link', { name: 'Sign in' });
  if (await landingSignIn.isVisible().catch(() => false)) {
    await landingSignIn.click();
  }
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible({ timeout: 20_000 });
  await page.getByLabel('Email address').fill(EMAIL);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page.getByLabel('Password')).toBeVisible({ timeout: 15_000 });
  await page.getByLabel('Password').fill(PASSWORD);
  await page.locator('form').getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByTestId('nav-brand-home')).toBeVisible({ timeout: 45_000 });
  await expect(page.getByTestId('home-projects-loading')).toBeHidden({ timeout: 45_000 });
  log('signed in');
}

async function ensureSignedIn(page) {
  await page.goto(`${BASE}/?surface=studio`, { waitUntil: 'domcontentloaded' });
  // Give the app a moment to bootstrap a stored session. The workspace deep
  // link renders the studio shell (no home brand) so accept either.
  const home = page.getByTestId('nav-brand-home');
  const shell = page.getByTestId('project-workspace-shell');
  const signInHeading = page.getByRole('heading', { name: 'Sign in' });
  const signInLink = page.getByRole('link', { name: 'Sign in' }).or(page.getByRole('button', { name: 'Sign in' }));
  const deadline = Date.now() + 60_000;
  while (Date.now() < deadline) {
    if (await home.isVisible().catch(() => false) || await shell.isVisible().catch(() => false)) {
      await expect(page.getByTestId('home-projects-loading')).toBeHidden({ timeout: 45_000 }).catch(() => {});
      return;
    }
    if (await signInHeading.isVisible().catch(() => false) || await signInLink.isVisible().catch(() => false)) {
      break;
    }
    await page.waitForTimeout(500);
  }
  if (await isSignedIn(page)) return;
  log('no stored session; signing in');
  await login(page);
}

const helpers = {
  BASE,
  log,
  async openProject(page, projectId) {
    await page.goto(`${BASE}/?surface=studio&project=${encodeURIComponent(projectId)}`, {
      waitUntil: 'domcontentloaded',
    });
    await expect(page.locator('[data-morpheus-app-rendered="loading"]')).toBeHidden({ timeout: 90_000 });
    await expect(
      page.getByTestId('project-workspace-shell').or(page.getByTestId('project-workspace-mobile')),
    ).toBeVisible({ timeout: 30_000 });
  },
  async apiFetch(page, url, init) {
    // Runs inside the page so the Studio's own auth headers apply via the
    // service layer is not reachable; use the stored session token instead.
    return page.evaluate(
      async ({ url, init }) => {
        const key = Object.keys(localStorage).find((k) => /^sb-.*-auth-token$/.test(k));
        const raw = key ? localStorage.getItem(key) : null;
        let token = '';
        try {
          token = raw ? JSON.parse(raw).access_token || '' : '';
        } catch {
          token = '';
        }
        const headers = Object.assign({ 'content-type': 'application/json' }, init?.headers || {});
        if (token) headers.authorization = `Bearer ${token}`;
        const resp = await fetch(url, Object.assign({}, init, { headers }));
        const text = await resp.text();
        let body;
        try {
          body = JSON.parse(text);
        } catch {
          body = text;
        }
        return { status: resp.status, body };
      },
      { url, init: init || {} },
    );
  },
};

async function main() {
  const [cmd, ...rest] = process.argv.slice(2);
  fs.mkdirSync(PROFILE, { recursive: true });
  const context = await chromium.launchPersistentContext(PROFILE, {
    headless: HEADLESS,
    viewport: { width: 1440, height: 900 },
    ignoreHTTPSErrors: false,
  });
  const page = context.pages()[0] || (await context.newPage());
  page.setDefaultTimeout(30_000);
  let exit = 0;
  try {
    if (cmd === 'login') {
      await ensureSignedIn(page);
      console.log(JSON.stringify({ ok: true, signedIn: await isSignedIn(page), url: page.url() }));
    } else if (cmd === 'shot') {
      const [out, url] = rest;
      await ensureSignedIn(page);
      if (url) await page.goto(url.startsWith('http') ? url : `${BASE}${url}`, { waitUntil: 'domcontentloaded' });
      await page.waitForTimeout(1500);
      await page.screenshot({ path: out, fullPage: false });
      console.log(JSON.stringify({ ok: true, out, url: page.url() }));
    } else if (cmd === 'task') {
      const [file] = rest;
      await ensureSignedIn(page);
      const mod = await import(pathToFileURL(path.resolve(file)).href);
      const result = await mod.default({ page, context, expect, helpers });
      console.log(JSON.stringify({ ok: true, result }, null, 1));
    } else {
      throw new Error(`unknown command ${cmd}`);
    }
  } catch (err) {
    exit = 1;
    const shot = path.resolve('output/live-driver-failure.png');
    try {
      await page.screenshot({ path: shot });
    } catch {}
    console.log(JSON.stringify({ ok: false, error: String(err && err.message || err), url: page.url(), screenshot: shot }));
  } finally {
    await context.close();
  }
  process.exit(exit);
}

main();
