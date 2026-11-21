// Applies the web home's auth settings to its Supabase project through the Management API:
// email + password with a confirmed email, the branded confirmation email (its link comes back to
// the page with a token hash, so it works on any device), Resend as the SMTP sender, the redirect
// URLs, and the email rate limit that custom SMTP allows.
//
//   SUPABASE_ACCESS_TOKEN=... RESEND_SMTP_KEY=... node scripts/supabase-auth.mjs
//
// Optional: SUPABASE_PROJECT_REF, SITE_URL, EXTRA_REDIRECT_URLS (comma-separated), MAIL_FROM.
import { readFileSync } from 'node:fs';

const env = process.env;
const ref = env.SUPABASE_PROJECT_REF || 'kvxxkubbdhexasypmvil';
const site = env.SITE_URL || 'https://web-home-production-345d.up.railway.app';
const redirects = [site, 'https://app.morpheuswire.io', 'http://localhost:3010', ...(env.EXTRA_REDIRECT_URLS || '').split(',')]
  .map((u) => u.trim().replace(/\/$/, '')).filter(Boolean);
if (!env.SUPABASE_ACCESS_TOKEN) throw new Error('Set SUPABASE_ACCESS_TOKEN.');
if (!env.RESEND_SMTP_KEY) throw new Error('Set RESEND_SMTP_KEY (a Resend API key with sending access to morpheuswire.io).');

const settings = {
  site_url: site,
  uri_allow_list: [...new Set(redirects.flatMap((u) => [u, `${u}/**`]))].join(','),
  external_email_enabled: true,
  disable_signup: false,
  mailer_autoconfirm: false,
  mailer_secure_email_change_enabled: true,
  password_min_length: 10,
  mailer_otp_exp: 86400,
  smtp_host: 'smtp.resend.com',
  smtp_port: '465',
  smtp_user: 'resend',
  smtp_pass: env.RESEND_SMTP_KEY,
  smtp_admin_email: env.MAIL_FROM || 'no-reply@morpheuswire.io',
  smtp_sender_name: 'Morpheus Wire',
  smtp_max_frequency: 60,
  rate_limit_email_sent: 200,
  mailer_subjects_confirmation: 'Confirm your Morpheus Wire account',
  mailer_templates_confirmation_content: readFileSync(new URL('../supabase/templates/confirm.html', import.meta.url), 'utf8'),
};

const response = await fetch(`https://api.supabase.com/v1/projects/${ref}/config/auth`, {
  method: 'PATCH',
  headers: { Authorization: `Bearer ${env.SUPABASE_ACCESS_TOKEN}`, 'Content-Type': 'application/json' },
  body: JSON.stringify(settings),
});
const body = await response.json().catch(() => ({}));
if (!response.ok) throw new Error(`Supabase answered ${response.status}: ${JSON.stringify(body).slice(0, 400)}`);
const pick = ['site_url', 'uri_allow_list', 'mailer_autoconfirm', 'password_min_length', 'smtp_host', 'smtp_port', 'smtp_admin_email', 'smtp_sender_name', 'rate_limit_email_sent', 'mailer_subjects_confirmation'];
console.log(JSON.stringify(Object.fromEntries(pick.map((k) => [k, body[k]])), null, 2));
console.log('smtp_pass set:', Boolean(body.smtp_pass), '· confirmation template set:', String(body.mailer_templates_confirmation_content || '').includes('token_hash'));
