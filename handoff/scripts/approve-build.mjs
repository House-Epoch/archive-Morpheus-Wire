// Presses Approve on a waiting graph build (the card's button), then polls until it ends. Spends OpenAI budget.
// node --env-file=.env handoff/scripts/approve-build.mjs <pg_run_id>
import { api, signIn } from './_studio.mjs';

const run = process.argv[2];
if (!run) { console.error('usage: approve-build.mjs <pg_run_id>'); process.exit(1); }
const token = await signIn();
const r = await api(token, '/pregraph/' + encodeURIComponent(run) + '/approve', { method: 'POST', body: {} });
console.log('approve', r.status ?? JSON.stringify(r).slice(0, 200));
const t0 = Date.now();
let last = '';
for (;;) {
  await new Promise(res => setTimeout(res, 10000));
  const view = await api(token, '/pregraph/' + encodeURIComponent(run)).catch(e => ({ status: 'poll_error: ' + e.message }));
  const line = `${view.status}${view.step ? ' / ' + view.step : ''}${view.done !== undefined ? ' ' + view.done + '/' + (view.total ?? '?') : ''}`;
  if (line !== last) { console.log(`${Math.round((Date.now() - t0) / 1000)}s`, line); last = line; }
  if (/^(done|failed|declined|expired|blocked)/.test(String(view.status))) break;
  if (Date.now() - t0 > 45 * 60 * 1000) { console.log('Still running after 45 min.'); break; }
}
