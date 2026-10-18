// SEALED HARNESS — preloaded into every sealed run (node --import). Tests import only sealedSource()/sealedOut from here.
// Every network call is recorded as evidence (request + response, hashed and stored). Keys never written.
import { appendFileSync, readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
const OUT = process.env.SEALED_OUT;
if (!OUT) { console.error('SEALED: no output dir — refusing to run outside the sealed launcher.'); process.exit(97); }
const h = s => createHash('sha256').update(s).digest('hex');
let seq = 0;
const realFetch = globalThis.fetch;
globalThis.fetch = async (url, init = {}) => {
  // network allowlist: only the model inference hosts. No fetching old results, keys or data from anywhere else.
  const host = new URL(String(url)).hostname;
  if (!['api.inference.boundless.network', 'api.typesafe.ai'].includes(host)) { console.error(`SEALED: ERR_ACCESS_DENIED network host ${host}`); process.exit(95); }
  const n = ++seq, t0 = Date.now(), body = typeof init.body === 'string' ? init.body : '';
  const rec = { n, url: String(url), method: init.method || 'GET', started: new Date(t0).toISOString(), request_sha256: h(body), request: body };
  try {
    const r = await realFetch(url, init), text = await r.text();
    Object.assign(rec, { status: r.status, ms: Date.now() - t0, response_sha256: h(text), response: text });
    appendFileSync(`${OUT}/evidence.jsonl`, JSON.stringify(rec) + '\n');
    return new Response(text, { status: r.status, statusText: r.statusText, headers: r.headers });
  } catch (e) {
    Object.assign(rec, { status: 'error', ms: Date.now() - t0, error: String(e?.message ?? e) });
    appendFileSync(`${OUT}/evidence.jsonl`, JSON.stringify(rec) + '\n'); throw e;
  }
};
// The ONE authoritative input. Read fresh; hash must match the launcher's fingerprint.
export function sealedSource() {
  const text = readFileSync(process.env.SEALED_SOURCE, 'utf8');
  if (h(text) !== process.env.SEALED_SOURCE_SHA256) { console.error('SEALED: source changed mid-run'); process.exit(96); }
  return text;
}
export const sealedOut = OUT;
