// The operator's one logger (studio/obs.mjs): <OBS_LOG_DIR or the homepage repo's logs/>/events.jsonl, service 'op'.
// Browser reports are written here too, as svc 'web'. Read back by tools/trace.mjs and the owner's debug view.
import path from 'node:path';
import { readFileSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { createObs } from './obs.mjs';

export const LOG_DIR = process.env.OBS_LOG_DIR ? path.resolve(process.env.OBS_LOG_DIR) : fileURLToPath(new URL('../logs/', import.meta.url));
export const obs = createObs({ service: 'op', dir: LOG_DIR });

/** Newest-first records from the current and the latest rotated events file that pass keep(rec), at most max. */
export function readRecent(keep, { max = 50, dir = LOG_DIR } = {}) {
  let files;
  try { files = readdirSync(dir).filter(f => /^events(\..+)?\.jsonl$/.test(f)).sort(); } catch { return []; }
  const ordered = ['events.jsonl', ...files.filter(f => f !== 'events.jsonl').reverse()].filter(f => files.includes(f)).slice(0, 2);
  const out = [];
  for (const f of ordered) {
    let lines;
    try { lines = readFileSync(path.join(dir, f), 'utf8').split('\n'); } catch { continue; }
    for (let i = lines.length - 1; i >= 0 && out.length < max; i--) {
      if (!lines[i]) continue;
      let rec;
      try { rec = JSON.parse(lines[i]); } catch { continue; }
      if (keep(rec)) out.push(rec);
    }
    if (out.length >= max) break;
  }
  return out;
}
