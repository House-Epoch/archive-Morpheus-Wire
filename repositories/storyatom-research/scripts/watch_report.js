// Deterministic report keeper: any change to entries, questions or runs rebuilds docs/clinical_research.pdf.
// Debounced 1.5 s so a burst of file writes triggers one rebuild. Rebuilds are serialised; a change during a rebuild queues one more.
import { watch, existsSync } from 'node:fs';
import { execSync } from 'node:child_process';
const DIRS = ['records/entries', 'records/questions', 'records/runs'];
let timer = null, running = false, again = false;
function rebuild(reason) {
  if (running) { again = true; return; }
  running = true;
  const t = new Date().toLocaleTimeString();
  try { execSync('node scripts/report.js', { stdio: ['ignore', 'ignore', 'inherit'] }); console.log(`[${t}] PDF rebuilt (${reason})`); }
  catch (e) { console.error(`[${t}] PDF rebuild FAILED (${reason}): ${e.message}`); }
  running = false;
  if (again) { again = false; rebuild('queued change'); }
}
for (const d of DIRS) {
  if (!existsSync(d)) continue;
  watch(d, (ev, file) => {
    if (!file || file.startsWith('.') || file.startsWith('_')) return;
    clearTimeout(timer); timer = setTimeout(() => rebuild(`${d}/${file}`), 1500);
  });
}
console.log(`[watch_report] watching ${DIRS.join(', ')}`);
rebuild('startup');
