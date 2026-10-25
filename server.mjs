// Morpheus Wire internal preview ("web home"): accounts, the beta terms and the installer download.
// Accounts live in Supabase Auth (email + password, email confirmed through a link sent by Resend);
// the terms, acceptances and downloads live in Supabase tables that only this server can reach.
// The installer lives on this service's volume (FILE_DIR, /data on Railway).
//
// The page signs people in with Supabase directly and sends its access token here as a Bearer token.
//
//   GET  /api/config                              Supabase URL + publishable key, terms version, release
//   POST /api/auth/check     { email }            none | unconfirmed | confirmed (picks the next step)
//   POST /api/auth/recover   { email }            forgot password: email an 8-digit code (10 minutes)
//   POST /api/auth/recover/verify { email, code, password }  that code + a new password
//   GET  /api/me                                  the account, terms accepted, downloads
//   GET  /api/terms[/:version]                    the terms, as stored
//   POST /api/terms/accept   { version }          accept the current terms (append-only record)
//   POST /api/download                            a link to the installer, signed for 15 minutes
//   GET  /api/file                                that link: streams the installer (resumable)
//   GET  /api/team/stats                          the number of accounts (team only)
//   PUT  /api/admin/upload                        a new installer onto the volume (ADMIN_UPLOAD_TOKEN)
import express from 'express';
import { cloudConfig, sdkConfig, storyAtomConfig } from './chatgpt-config.mjs';
import { mountOAuthGateway } from './oauth-gateway.mjs';
import { SPA_ROUTE, studioGate } from './studio-guard.mjs';
import path from 'node:path';
import { createHash, createHmac, randomBytes, randomInt, timingSafeEqual } from 'node:crypto';
import { createWriteStream, existsSync, mkdirSync, readFileSync, renameSync, statSync, unlinkSync, writeFileSync } from 'node:fs';
import { pipeline } from 'node:stream/promises';
import { Transform } from 'node:stream';
import { fileURLToPath } from 'node:url';
import { createClient } from '@supabase/supabase-js';

const root = path.dirname(fileURLToPath(import.meta.url));
const dist = path.join(root, 'dist');
const env = process.env;

const FILE_DIR = path.resolve(env.FILE_DIR || '/data');
const FILE_NAME = env.RELEASE_FILE_NAME || 'Morpheus-Wire-Setup-0.5.0.exe';
const VERSION = env.RELEASE_VERSION || '0.5.0';
// The team console: confirmed accounts at this domain (Supabase confirmed the address by email).
const TEAM_DOMAIN = (env.TEAM_EMAIL_DOMAIN || 'houseepoch.com').toLowerCase();
const LINK_SECRET = env.DOWNLOAD_LINK_SECRET || randomBytes(32).toString('hex');
// Long enough for a browser to resume a dropped 290 MB download; the link is tied to one account.
const LINK_SECONDS = 15 * 60;
const MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024;
const PRODUCTION = env.NODE_ENV === 'production' || Boolean(env.RAILWAY_ENVIRONMENT);

const SUPABASE_URL = (env.SUPABASE_URL || '').replace(/\/$/, '');
const SUPABASE_PUBLISHABLE_KEY = env.SUPABASE_PUBLISHABLE_KEY || '';
const SUPABASE_SECRET_KEY = env.SUPABASE_SECRET_KEY || '';
if (!SUPABASE_URL || !SUPABASE_PUBLISHABLE_KEY || !SUPABASE_SECRET_KEY) {
  throw new Error('Set SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY and SUPABASE_SECRET_KEY.');
}

/** One JSON line per event on stdout (Railway keeps the logs). Never log passwords, tokens or link signatures. */
const log = (event, fields = {}) => console.log(JSON.stringify({ t: new Date().toISOString(), event, ...fields }));

// The server's own client: the secret key, never sent to a browser.
const supabase = createClient(SUPABASE_URL, SUPABASE_SECRET_KEY, {
  auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
});

/** Throws on a Supabase error, so a failed write never passes for a saved one. */
function must({ data, error }, what) {
  if (error) throw Object.assign(new Error(`${what}: ${error.message}`), { status: 502 });
  return data;
}

// ---------------------------------------------------------------------------
// The terms: terms.json is published into beta_terms once per version; a published version never
// changes (the table refuses updates), so the server stops if the wording changed without a new version.

const TERMS = JSON.parse(readFileSync(path.join(root, 'terms.json'), 'utf8'));
{
  const body = TERMS.lines.join('\n');
  const sha256 = createHash('sha256').update(body, 'utf8').digest('hex');
  const stored = must(await supabase.from('beta_terms').select('sha256').eq('version', TERMS.version).maybeSingle(), 'Reading the terms');
  if (!stored) {
    must(await supabase.from('beta_terms').insert({ version: TERMS.version, title: TERMS.title, body, sha256 }), 'Publishing the terms');
    log('terms.published', { version: TERMS.version, sha256 });
  } else if (stored.sha256 !== sha256) {
    throw new Error(`terms.json changed but kept version ${TERMS.version}: give the new wording a new version.`);
  }
}

async function termsFor(version) {
  const row = must(await supabase.from('beta_terms').select('version, title, body, sha256, published_at').eq('version', version).maybeSingle(), 'Reading the terms');
  return row ? { version: row.version, title: row.title, lines: row.body.split('\n'), sha256: row.sha256, publishedAt: row.published_at } : null;
}

// ---------------------------------------------------------------------------
// Accounts

/** The signed-in account for this request (from its Supabase access token), or null. */
async function personFor(req) {
  const token = (req.get('authorization') || '').replace(/^Bearer\s+/i, '');
  if (!token || token.length > 4096) return null;
  const { data, error } = await supabase.auth.getUser(token);
  if (error || !data?.user?.email || !data.user.email_confirmed_at) return null;
  return data.user;
}

const isTeam = (user) => Boolean(user.email_confirmed_at) && String(user.email).toLowerCase().endsWith(`@${TEAM_DOMAIN}`);
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const clientIp = (req) => req.ip || null;

// Counters per address per window: Railway's edge sets the client address itself, so a forged
// X-Forwarded-For does not reset them (checked live). Supabase limits sign-in and sign-up itself.
const WINDOW_MS = 10 * 60 * 1000;
const attempts = new Map();
function tooMany(req, bucket, limit) {
  const key = `${bucket}:${clientIp(req) || 'unknown'}`;
  const entry = attempts.get(key);
  const next = !entry || Date.now() - entry.since > WINDOW_MS ? { count: 1, since: Date.now() } : { count: entry.count + 1, since: entry.since };
  attempts.set(key, next);
  return next.count > limit;
}
setInterval(() => {
  for (const [key, entry] of attempts) if (Date.now() - entry.since > WINDOW_MS) attempts.delete(key);
}, WINDOW_MS).unref();

// ---------------------------------------------------------------------------
// The installer on the volume

mkdirSync(FILE_DIR, { recursive: true });
const installerPath = () => path.join(FILE_DIR, FILE_NAME);

function release() {
  let sizeBytes = null;
  let sha256 = null;
  try { sizeBytes = statSync(installerPath()).size; } catch { /* not uploaded yet */ }
  try { sha256 = readFileSync(`${installerPath()}.sha256`, 'utf8').trim() || null; } catch { /* none yet */ }
  return { version: VERSION, fileName: FILE_NAME, sizeBytes, sha256, platform: 'Windows 10 or 11, 64-bit', available: Boolean(sizeBytes) || Boolean(env.DOWNLOAD_URL) };
}

const sign = (userId, expires) => createHmac('sha256', LINK_SECRET).update(`${userId}.${expires}.${FILE_NAME}`).digest('base64url');

// ---------------------------------------------------------------------------
// HTTP

const app = express();
app.disable('x-powered-by');
app.set('trust proxy', true);

// Only this site's own scripts, styles and images; fonts from Google Fonts; the page talks to this
// server, Supabase Auth and the two cloud MCP services (connectors, consent, project view); project
// images are short-lived signed Supabase Storage URLs; nothing may frame it.
const CLOUD_ORIGINS = [sdkConfig(env), cloudConfig(env), storyAtomConfig(env)].filter(Boolean).map((s) => s.pluginOrigin).join(' ');
const CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
  "font-src 'self' https://fonts.gstatic.com",
  `img-src 'self' data: ${SUPABASE_URL}`,
  `connect-src 'self' ${SUPABASE_URL} ${CLOUD_ORIGINS}`.trim(),
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join('; ');
// The page document alone (the SPA shell below) also allows eval: the graph renderer (pixi.js, vendored in
// src/vendor/graph-navigator) refuses to start without it. TEMPORARY: the proper fix is rebuilding the
// navigator with `import 'pixi.js/unsafe-eval'` (Story Atom repo, display/graph-navigator); once that ships,
// drop 'unsafe-eval' here and keep the rest of the policy.
const PAGE_CSP = CSP.replace("script-src 'self'", "script-src 'self' 'unsafe-eval'");

// Every request: an id (Railway's, when present), the security headers, and one log line when it ends.
// Paths are logged without their query, so a download link's signature or an email token hash never
// reaches the logs.
app.use((req, res, next) => {
  const started = process.hrtime.bigint();
  const id = req.get('x-railway-request-id') || randomBytes(8).toString('hex');
  res.locals.id = id;
  res.set({
    'X-Request-Id': id,
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
    'X-Frame-Options': 'DENY',
    'Content-Security-Policy': CSP,
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=(), usb=()',
    'Cross-Origin-Opener-Policy': 'same-origin',
    'Cross-Origin-Resource-Policy': 'same-origin',
    ...(PRODUCTION ? { 'Strict-Transport-Security': 'max-age=31536000; includeSubDomains' } : {}),
  });
  if (req.path !== '/healthz') {
    res.on('finish', () => log('http', {
      id, method: req.method, path: req.originalUrl.split('?')[0], status: res.statusCode,
      ms: Math.round(Number(process.hrtime.bigint() - started) / 1e6), ip: clientIp(req),
    }));
  }
  next();
});
// Changes come only as JSON from this site's own pages.
app.use('/api', (req, res, next) => {
  if (req.method !== 'POST') return next();
  if (!req.is('application/json')) return res.status(415).json({ error: 'Send JSON.' });
  const origin = req.get('origin');
  let host = null;
  try { host = origin ? new URL(origin).host : null; } catch { /* "null" or junk: refused below */ }
  if (origin && host !== req.get('host')) return res.status(403).json({ error: 'Not allowed.' });
  return next();
});
app.use('/api', express.json({ limit: '8kb' }));
app.use('/api', (_req, res, next) => { res.set('Cache-Control', 'no-store'); next(); });

// Ready when Supabase answers. The installer may not be uploaded yet; that is reported, not fatal.
app.get('/healthz', async (_req, res) => {
  res.set('Cache-Control', 'no-store');
  const { error } = await supabase.from('beta_terms').select('version').limit(1);
  if (error) {
    log('health.failed', { message: error.message });
    return res.status(503).json({ ok: false });
  }
  return res.json({ ok: true, installer: existsSync(installerPath()) });
});

mountOAuthGateway(app, { supabase, personFor, termsVersion: TERMS.version, termsTable: 'beta_terms_acceptances', env });

app.get('/api/config', (_req, res) => {
  res.json({
    sdk: sdkConfig(env),
    cloud: cloudConfig(env),
    storyAtom: storyAtomConfig(env),
    supabaseUrl: SUPABASE_URL, supabaseKey: SUPABASE_PUBLISHABLE_KEY,
    termsVersion: TERMS.version, termsAgreement: TERMS.agreement, teamDomain: TEAM_DOMAIN, release: release(),
  });
});

app.post('/api/auth/check', async (req, res) => {
  if (tooMany(req, 'check', 60)) return res.status(429).json({ error: 'Too many tries. Wait a few minutes.' });
  const email = String(req.body?.email || '').trim().toLowerCase();
  if (!EMAIL.test(email) || email.length > 254) return res.status(400).json({ error: 'Enter a valid email.' });
  const status = must(await supabase.rpc('web_home_account_status', { p_email: email }), 'Checking the account');
  return res.json({ status: status || 'none' });
});

// ---------------------------------------------------------------------------
// Forgot password: an email with 8 random digits, good for 10 minutes and 5 tries; the person types
// them with a new password. Only a keyed hash of the code is stored.

const RECOVERY_DIGITS = 8;
const RECOVERY_MINUTES = 10;
const RECOVERY_TRIES = 5;
const MAIL_FROM = env.MAIL_FROM || 'Morpheus Wire <no-reply@morpheuswire.io>';
const recoveryHash = (userId, code) => createHmac('sha256', LINK_SECRET).update(`recover:${userId}:${code}`).digest('hex');

/** Sends one email through Resend's API. */
async function sendMail({ to, subject, html, text }) {
  if (!env.RESEND_API_KEY) throw Object.assign(new Error('Email is not set up (RESEND_API_KEY).'), { status: 503 });
  const response = await fetch('https://api.resend.com/emails', {
    method: 'POST',
    headers: { Authorization: `Bearer ${env.RESEND_API_KEY}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ from: MAIL_FROM, to: [to], subject, html, text }),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(`Resend refused the email: ${body.message || response.status}`), { status: 502 });
  return body.id;
}

const recoveryEmail = (code) => {
  const spaced = `${code.slice(0, 4)} ${code.slice(4)}`;
  return {
    subject: `${spaced} is your Morpheus Wire code`,
    text: `Your code to change your Morpheus Wire password: ${spaced}\n\nIt works for ${RECOVERY_MINUTES} minutes. If you did not ask for it, ignore this email; your password stays as it is.`,
    html: `<!doctype html><html><body style="margin:0;padding:0;background:#0b0e14;font-family:Manrope,Segoe UI,Arial,sans-serif;color:#f4f6fa;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#0b0e14;padding:32px 16px;"><tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background:#10151f;border:1px solid #1f2735;border-radius:16px;padding:32px;"><tr><td>
<p style="margin:0 0 4px;font-size:13px;font-weight:700;letter-spacing:0.32em;color:#f4f6fa;">MORPHEUS</p>
<p style="margin:0 0 24px;font-size:10px;font-weight:600;letter-spacing:0.5em;color:#b9c6ff;">WIRE</p>
<p style="margin:0 0 8px;font-size:18px;font-weight:700;">Change your password.</p>
<p style="margin:0 0 20px;font-size:15px;line-height:1.6;color:#c3c9d6;">Enter this code on the page, then choose a new password.</p>
<p style="margin:0 0 20px;font-family:Consolas,'Cascadia Mono',monospace;font-size:32px;letter-spacing:8px;color:#f4f6fa;">${spaced}</p>
<p style="margin:0 0 6px;font-size:12px;line-height:1.5;color:#7d869a;">It works for ${RECOVERY_MINUTES} minutes, once.</p>
<p style="margin:0;font-size:12px;line-height:1.5;color:#7d869a;">If you did not ask for it, ignore this email; your password stays as it is.</p>
<p style="margin:24px 0 0;font-size:10px;letter-spacing:0.18em;color:#5a6276;">EXPERIMENTAL · INTERNAL PREVIEW</p>
</td></tr></table></td></tr></table></body></html>`,
  };
};

app.post('/api/auth/recover', async (req, res) => {
  if (tooMany(req, 'recover', 10)) return res.status(429).json({ error: 'Too many tries. Wait a few minutes.' });
  const email = String(req.body?.email || '').trim().toLowerCase();
  if (!EMAIL.test(email) || email.length > 254) return res.status(400).json({ error: 'Enter a valid email.' });
  const userId = must(await supabase.rpc('web_home_confirmed_user', { p_email: email }), 'Finding the account');
  // The same answer whether or not the account exists.
  if (!userId) return res.json({ ok: true, minutes: RECOVERY_MINUTES });
  const recent = must(await supabase.from('web_home_recovery_codes').select('created_at')
    .eq('user_id', userId).gte('created_at', new Date(Date.now() - 60 * 60 * 1000).toISOString())
    .order('created_at', { ascending: false }), 'Reading codes');
  if (recent.length && Date.now() - Date.parse(recent[0].created_at) < 60 * 1000) {
    return res.status(429).json({ error: 'A code was just sent. Wait a minute before asking for another.' });
  }
  if (recent.length >= 5) return res.status(429).json({ error: 'Too many codes this hour. Try again later.' });
  const code = String(randomInt(0, 10 ** RECOVERY_DIGITS)).padStart(RECOVERY_DIGITS, '0');
  // A new code replaces any earlier one.
  must(await supabase.from('web_home_recovery_codes').update({ used_at: new Date().toISOString() }).eq('user_id', userId).is('used_at', null), 'Retiring old codes');
  must(await supabase.from('web_home_recovery_codes').insert({
    user_id: userId, code_hash: recoveryHash(userId, code), ip_address: clientIp(req),
    expires_at: new Date(Date.now() + RECOVERY_MINUTES * 60 * 1000).toISOString(),
  }), 'Saving the code');
  const mailId = await sendMail({ to: email, ...recoveryEmail(code) });
  log('recover.sent', { id: res.locals.id, user: userId, mail: mailId });
  return res.json({ ok: true, minutes: RECOVERY_MINUTES });
});

app.post('/api/auth/recover/verify', async (req, res) => {
  if (tooMany(req, 'recover-verify', 20)) return res.status(429).json({ error: 'Too many tries. Wait a few minutes.' });
  const email = String(req.body?.email || '').trim().toLowerCase();
  const code = String(req.body?.code || '').replace(/\D/g, '');
  const password = String(req.body?.password || '');
  if (code.length !== RECOVERY_DIGITS) return res.status(400).json({ error: `Enter the ${RECOVERY_DIGITS}-digit code.`, field: 'code' });
  if (password.length < 10) return res.status(400).json({ error: 'Use at least 10 characters for your password.', field: 'password' });
  if (password.length > 256) return res.status(400).json({ error: 'Use at most 256 characters for your password.', field: 'password' });
  const wrong = { error: 'That code is wrong or has expired. Ask for a new one.', field: 'code' };
  const userId = EMAIL.test(email) ? must(await supabase.rpc('web_home_confirmed_user', { p_email: email }), 'Finding the account') : null;
  if (!userId) return res.status(400).json(wrong);
  const row = must(await supabase.from('web_home_recovery_codes').select('id, code_hash, expires_at, attempts')
    .eq('user_id', userId).is('used_at', null).order('created_at', { ascending: false }).limit(1).maybeSingle(), 'Reading the code');
  if (!row || Date.parse(row.expires_at) < Date.now() || row.attempts >= RECOVERY_TRIES) return res.status(400).json(wrong);
  const expected = Buffer.from(row.code_hash);
  const given = Buffer.from(recoveryHash(userId, code));
  if (expected.length !== given.length || !timingSafeEqual(expected, given)) {
    must(await supabase.from('web_home_recovery_codes').update({ attempts: row.attempts + 1 }).eq('id', row.id), 'Counting the try');
    log('recover.wrong', { id: res.locals.id, user: userId, attempts: row.attempts + 1 });
    return res.status(400).json(wrong);
  }
  must(await supabase.from('web_home_recovery_codes').update({ used_at: new Date().toISOString() }).eq('id', row.id), 'Using the code');
  const { error } = await supabase.auth.admin.updateUserById(userId, { password });
  if (error) return res.status(400).json({ error: error.message, field: 'password' });
  log('recover.changed', { id: res.locals.id, user: userId });
  return res.json({ ok: true });
});

app.get('/api/me', async (req, res) => {
  const person = await personFor(req);
  if (!person) return res.status(401).json({ error: 'Not signed in.' });
  const [acceptances, downloads] = await Promise.all([
    supabase.from('beta_terms_acceptances').select('terms_version, terms_sha256, accepted_at, ip_address')
      .eq('user_id', person.id).order('accepted_at', { ascending: false }),
    supabase.from('beta_downloads').select('version, downloaded_at')
      .eq('user_id', person.id).order('downloaded_at', { ascending: false }).limit(20),
  ]);
  const accepted = must(acceptances, 'Reading acceptances').map((a) => ({ version: a.terms_version, sha256: a.terms_sha256, acceptedAt: a.accepted_at, ip: a.ip_address }));
  return res.json({
    email: person.email, createdAt: person.created_at, lastSignInAt: person.last_sign_in_at ?? null,
    team: isTeam(person), accepted: accepted.some((a) => a.version === TERMS.version), acceptances: accepted,
    downloads: must(downloads, 'Reading downloads').map((d) => ({ version: d.version, downloadedAt: d.downloaded_at })),
  });
});

app.get('/api/terms', async (_req, res) => res.json(await termsFor(TERMS.version)));
app.get('/api/terms/:version', async (req, res) => {
  const terms = await termsFor(String(req.params.version).slice(0, 64));
  return terms ? res.json(terms) : res.status(404).json({ error: 'No such version.' });
});

app.post('/api/terms/accept', async (req, res) => {
  const person = await personFor(req);
  if (!person) return res.status(401).json({ error: 'Sign in first.' });
  const terms = await termsFor(String(req.body?.version || '').slice(0, 64));
  if (!terms || terms.version !== TERMS.version) return res.status(409).json({ error: 'These terms have changed. Reload the page.' });
  const row = must(await supabase.from('beta_terms_acceptances').insert({
    user_id: person.id, email: person.email, terms_version: terms.version, terms_sha256: terms.sha256,
    ip_address: clientIp(req), user_agent: String(req.get('user-agent') || '').slice(0, 400),
  }).select('accepted_at').single(), 'Recording the acceptance');
  log('terms.accepted', { id: res.locals.id, user: person.id, version: terms.version, sha256: terms.sha256 });
  return res.status(201).json({ version: terms.version, sha256: terms.sha256, acceptedAt: row.accepted_at, ip: clientIp(req) });
});

app.post('/api/download', async (req, res) => {
  const person = await personFor(req);
  if (!person) return res.status(401).json({ error: 'Sign in first.' });
  const accepted = must(await supabase.from('beta_terms_acceptances').select('id').eq('user_id', person.id).eq('terms_version', TERMS.version).limit(1), 'Checking the terms');
  if (!accepted.length) return res.status(403).json({ error: 'Accept the beta terms first.' });
  let url = env.DOWNLOAD_URL;
  if (!url) {
    if (!existsSync(installerPath())) return res.status(503).json({ error: 'The installer has not been uploaded yet. Try again soon.' });
    const expires = Math.floor(Date.now() / 1000) + LINK_SECONDS;
    url = `/api/file?u=${person.id}&e=${expires}&s=${sign(person.id, expires)}`;
  }
  must(await supabase.from('beta_downloads').insert({ user_id: person.id, version: VERSION, ip_address: clientIp(req) }), 'Recording the download');
  log('download.link', { id: res.locals.id, user: person.id, version: VERSION });
  return res.json({ url, fileName: FILE_NAME });
});

app.get('/api/file', (req, res) => {
  const { u, e, s } = req.query;
  const expires = Number(e);
  const expected = typeof u === 'string' ? sign(u, expires) : '';
  const given = typeof s === 'string' ? s : '';
  const valid = expected.length === given.length && timingSafeEqual(Buffer.from(expected), Buffer.from(given));
  if (!valid || !Number.isFinite(expires) || expires < Date.now() / 1000) {
    log('download.refused', { id: res.locals.id, reason: valid ? 'expired' : 'bad-signature' });
    return res.status(403).type('text/plain').send('This download link has expired. Go back to the page and download again.');
  }
  if (!existsSync(installerPath())) return res.status(404).type('text/plain').send('The installer is not available.');
  const started = Date.now();
  const range = req.get('range') || undefined;
  res.set('Cache-Control', 'private, no-store');
  // Streamed from the volume (never held in memory), resumable with Range requests.
  return res.download(installerPath(), FILE_NAME, {
    acceptRanges: true, dotfiles: 'allow', headers: { 'Content-Type': 'application/vnd.microsoft.portable-executable' },
  }, (error) => {
    log(error ? 'download.interrupted' : 'download.served', {
      id: res.locals.id, user: u, version: VERSION, status: res.statusCode, range,
      seconds: Math.round((Date.now() - started) / 1000), ...(error ? { reason: error.code || error.message } : {}),
    });
  });
});

app.get('/api/team/stats', async (req, res) => {
  const person = await personFor(req);
  if (!person) return res.status(401).json({ error: 'Sign in first.' });
  if (!isTeam(person)) return res.status(403).json({ error: 'Team only.' });
  const users = must(await supabase.rpc('web_home_user_count'), 'Counting accounts');
  return res.json({ users: Number(users) });
});

/**
 * A new installer onto the volume: streamed, hashed on the way, swapped in only when complete.
 * Send X-Content-SHA256 (the hash of the file as built) and a damaged upload is refused.
 * One upload at a time; downloads already running keep reading the old file until they finish.
 */
let uploading = false;
app.put('/api/admin/upload', async (req, res) => {
  const token = (req.get('authorization') || '').replace(/^Bearer\s+/i, '');
  const admin = env.ADMIN_UPLOAD_TOKEN || '';
  const allowed = admin.length >= 32 && token.length === admin.length && timingSafeEqual(Buffer.from(token), Buffer.from(admin));
  if (!allowed) {
    log('upload.refused', { id: res.locals.id, ip: clientIp(req) });
    return res.status(401).json({ error: 'Not allowed.' });
  }
  if (Number(req.get('content-length') || 0) > MAX_UPLOAD_BYTES) return res.status(413).json({ error: 'Too large.' });
  if (uploading) return res.status(409).json({ error: 'Another upload is running.' });
  uploading = true;
  const expectedSha = String(req.get('x-content-sha256') || '').trim().toLowerCase();
  const partial = `${installerPath()}.${randomBytes(6).toString('hex')}.uploading`;
  const hash = createHash('sha256');
  let bytes = 0;
  try {
    await pipeline(req, new Transform({
      transform(chunk, _encoding, done) {
        bytes += chunk.length;
        if (bytes > MAX_UPLOAD_BYTES) return done(new Error('Too large.'));
        hash.update(chunk);
        done(null, chunk);
      },
    }), createWriteStream(partial));
    if (!bytes) throw new Error('Empty upload.');
    const sha256 = hash.digest('hex');
    if (expectedSha && expectedSha !== sha256) throw new Error(`The upload arrived damaged: SHA-256 ${sha256}, expected ${expectedSha}.`);
    writeFileSync(`${installerPath()}.sha256.next`, sha256);
    renameSync(partial, installerPath());
    renameSync(`${installerPath()}.sha256.next`, `${installerPath()}.sha256`);
    log('upload', { id: res.locals.id, file: FILE_NAME, version: VERSION, bytes, sha256, verified: Boolean(expectedSha) });
    return res.json({ ok: true, fileName: FILE_NAME, bytes, sha256, verified: Boolean(expectedSha) });
  } catch (error) {
    try { unlinkSync(partial); } catch { /* nothing to remove */ }
    log('upload.failed', { id: res.locals.id, bytes, message: error instanceof Error ? error.message : String(error) });
    return res.status(400).json({ error: error instanceof Error ? error.message : 'Upload failed.' });
  } finally {
    uploading = false;
  }
});

app.use('/api', (_req, res) => res.status(404).json({ error: 'Not found.' }));
// The Studio is a separate service (STUDIO_INTERNAL_URL, private network). Unset: its API says so in JSON
// instead of falling through to the page. Set: the request is streamed to the Studio service unchanged.
app.use('/studio-api', studioGate(env.STUDIO_INTERNAL_URL, { log }));

if (existsSync(dist)) {
  // Built assets carry a content hash in their names, so they can be cached for good.
  app.use('/assets', express.static(path.join(dist, 'assets'), { index: false, immutable: true, maxAge: '1y', fallthrough: false }));
  app.use(express.static(dist, { index: false, maxAge: '1h' }));
  // Every other route is the page itself.
  app.get(SPA_ROUTE, (_req, res) => {
    res.set('Content-Security-Policy', PAGE_CSP);
    res.sendFile(path.join(dist, 'index.html'));
  });
}

// Errors answer in JSON with a plain message; the details go to the log, never to the browser.
app.use((error, req, res, _next) => {
  const status = Number(error?.status || error?.statusCode) || 500;
  if (status >= 500) log('error', { id: res.locals.id, method: req.method, path: req.path, message: error?.message, stack: error?.stack });
  if (res.headersSent) return res.end();
  return res.status(status).json({ error: status >= 500 ? 'Something went wrong. Try again.' : status === 404 ? 'Not found.' : 'Bad request.' });
});

const port = Number(env.PORT || 3000);
const server = app.listen(port, () => log('start', {
  port, dataDir: FILE_DIR, release: VERSION, terms: TERMS.version, installer: existsSync(installerPath()),
  supabase: new URL(SUPABASE_URL).host, linkSecret: Boolean(env.DOWNLOAD_LINK_SECRET), uploadToken: Boolean(env.ADMIN_UPLOAD_TOKEN),
}));

// On a redeploy Railway sends SIGTERM: stop taking requests and let running ones finish briefly.
function shutDown(signal) {
  log('shutdown', { signal });
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(0), 8000).unref();
}
process.on('SIGTERM', () => shutDown('SIGTERM'));
process.on('SIGINT', () => shutDown('SIGINT'));
