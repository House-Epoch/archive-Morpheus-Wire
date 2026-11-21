// npm run report  -> validates every record and renders docs/clinical_research.pdf
// npm run check   -> validates only; exits 1 if any record is rejected
import { resolve } from 'node:path';
import { loadRuns, loadEntries, loadQuestions } from '../src/telemetry/records.js';
import { exportTelemetryPdf } from '../src/telemetry/pdf_exporter.js';

const root = process.cwd();
const checks = [
  ['runs', loadRuns(resolve(root, 'records/runs')).invalid],
  ['entries', loadEntries(resolve(root, 'records/entries')).invalid],
  ['questions', loadQuestions(resolve(root, 'records/questions')).invalid],
];
let bad = 0;
for (const [kind, invalid] of checks) for (const x of invalid) {
  bad++;
  console.error(`REJECTED ${kind}/${x.file}\n  - ${x.errors.join('\n  - ')}`);
}
if (process.argv.includes('--check')) {
  console.log(bad ? `${bad} record(s) rejected` : 'All records valid');
  process.exit(bad ? 1 : 0);
}
const r = exportTelemetryPdf(root);
console.log(r.ok ? `Dossier written: ${r.pdfPath}` : `PDF failed: ${r.error}\nHTML is at ${r.htmlPath}`);
if (bad) console.log(`${bad} rejected record(s) are listed at the end of the dossier.`);
process.exit(r.ok ? 0 : 1);
