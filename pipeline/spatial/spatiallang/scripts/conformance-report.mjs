/**
 * Report conformance ledger coverage for CI.
 * Exit 0 always for informational mode; use --strict-missing to fail if matrix missing.
 *
 *   node scripts/conformance-report.mjs
 *   node scripts/conformance-report.mjs --json
 */
import { readFile, access } from 'node:fs/promises';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const MATRIX = resolve(ROOT, 'spec/conformance-matrix.json');

const args = new Set(process.argv.slice(2));
if (args.has('--generate') || args.has('-g')) {
  const r = spawnSync(process.execPath, [resolve(ROOT, 'scripts/generate-conformance-matrix.mjs')], {
    stdio: 'inherit',
  });
  if (r.status !== 0) process.exit(r.status ?? 1);
}

try {
  await access(MATRIX);
} catch {
  console.error('Missing spec/conformance-matrix.json — run: node scripts/generate-conformance-matrix.mjs');
  process.exit(args.has('--strict-missing') ? 1 : 0);
}

const matrix = JSON.parse(await readFile(MATRIX, 'utf8'));
const byGate = {};
const byStatus = { missing: 0, partial: 0, implemented: 0, certified: 0 };
const missingCritical = [];

for (const req of matrix.requirements) {
  byStatus[req.status] = (byStatus[req.status] ?? 0) + 1;
  const g = req.gate ?? '?';
  byGate[g] ??= { missing: 0, partial: 0, implemented: 0, certified: 0, total: 0 };
  byGate[g][req.status] = (byGate[g][req.status] ?? 0) + 1;
  byGate[g].total += 1;
  if (req.status === 'missing' && (req.gate === 'A' || String(req.id).startsWith('MCG-CONF-TG'))) {
    missingCritical.push(req.id);
  }
}

const report = {
  project: matrix.project,
  wireRevision: matrix.wireRevision,
  generatedAt: matrix.generatedAt,
  summary: matrix.summary,
  byStatus,
  byGate,
  missingCriticalSample: missingCritical.slice(0, 20),
  nextRedItems: matrix.requirements
    .filter((r) => r.status === 'missing' && r.tests?.length)
    .map((r) => r.id)
    .slice(0, 15),
};

if (args.has('--json')) {
  console.log(JSON.stringify(report, null, 2));
} else {
  console.log(`SpatialLang conformance ledger — ${matrix.summary.total} requirements`);
  console.log(
    `  missing=${byStatus.missing} partial=${byStatus.partial} implemented=${byStatus.implemented} certified=${byStatus.certified}`,
  );
  console.log(`  estimated completeness: ${matrix.summary.estimatedCompletenessPercent}%`);
  console.log('  by gate:');
  for (const gate of Object.keys(byGate).sort()) {
    const row = byGate[gate];
    console.log(
      `    ${gate}: ${row.total} total · missing ${row.missing} · partial ${row.partial} · implemented ${row.implemented} · certified ${row.certified}`,
    );
  }
  if (report.nextRedItems.length) {
    console.log('  failing-test targets (sample):');
    for (const id of report.nextRedItems) console.log('   -', id);
  }
}

// Informational CI gate: ledger must exist and parse; completeness is not yet 100%.
process.exit(0);
