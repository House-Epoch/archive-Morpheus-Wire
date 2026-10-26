// Shared helper for the handoff scripts: signs in as the dev test account (from .env) and talks to the local Studio API.
// Never prints a secret. STUDIO_API overrides the API address (default http://localhost:3911/studio-api).
export const API = (process.env.STUDIO_API || 'http://localhost:3911/studio-api').replace(/\/+$/, '');

export async function signIn() {
  const need = ['SUPABASE_URL', 'SUPABASE_PUBLISHABLE_KEY', 'MW_STUDIO_DEV_TEST_EMAIL', 'MW_STUDIO_DEV_TEST_PASSWORD'].filter(k => !process.env[k]);
  if (need.length) { console.error('Missing in .env: ' + need.join(', ') + ' (run with node --env-file=.env)'); process.exit(1); }
  const r = await fetch(`${process.env.SUPABASE_URL}/auth/v1/token?grant_type=password`, {
    method: 'POST',
    headers: { apikey: process.env.SUPABASE_PUBLISHABLE_KEY, 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: process.env.MW_STUDIO_DEV_TEST_EMAIL, password: process.env.MW_STUDIO_DEV_TEST_PASSWORD }),
  });
  const body = await r.json().catch(() => ({}));
  if (!body.access_token) { console.error('Sign-in failed (HTTP ' + r.status + ')'); process.exit(1); }
  return body.access_token;
}

export const headers = token => ({ Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' });

/** GET or POST JSON against the Studio API; throws with the status and body text on an error. */
export async function api(token, route, { method = 'GET', body } = {}) {
  const res = await fetch(API + route, { method, headers: headers(token), body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  if (!res.ok) throw new Error(`${method} ${route} -> ${res.status} ${text.slice(0, 300)}`);
  try { return JSON.parse(text); } catch { return text; }
}

/** Sends one chat request and reads the SSE stream: returns { status, ms, events, reply }. */
export async function chat(token, body) {
  const t0 = Date.now();
  const res = await fetch(API + '/chat', { method: 'POST', headers: headers(token), body: JSON.stringify(body) });
  const raw = await res.text();
  let reply = '', ev = '';
  const events = [];
  for (const line of raw.split('\n')) {
    if (line.startsWith('event: ')) ev = line.slice(7).trim();
    else if (line.startsWith('data: ')) {
      let d; try { d = JSON.parse(line.slice(6)); } catch { continue; }
      if (ev === 'text') reply += d.delta ?? '';
      else if (ev === 'replace' && d.from && reply.endsWith(d.from)) reply = reply.slice(0, reply.length - d.from.length) + (d.text ?? '');
      else if (ev !== 'done') events.push(ev + ' ' + JSON.stringify(d).slice(0, 220));
    }
  }
  return { status: res.status, ms: Date.now() - t0, events, reply };
}
