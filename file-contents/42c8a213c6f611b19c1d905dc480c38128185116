// One-off generator: extracts the VERBATIM prompts from LIVING_STAGE_SPEC.md and
// appends them as exported constants to service/schema_mode.mjs (INSTR_C, INSTR_REHYDRATE)
// and writes skill/ADD-SOURCE.md (PROMPT ADD SOURCE). Run from repo root: node scripts/gen-prompts.mjs
import { readFileSync, writeFileSync, appendFileSync, existsSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const specPath = process.argv[2] ? resolve(process.argv[2]) : resolve(ROOT, 'docs/LIVING_STAGE_SPEC.md');
const spec = readFileSync(specPath, 'utf8');

function between(startMarker, endMarker) {
  const i = spec.indexOf(startMarker);
  if (i < 0) throw new Error('missing marker: ' + startMarker);
  const from = i + startMarker.length;
  const j = endMarker ? spec.indexOf(endMarker, from) : spec.length;
  if (j < 0) throw new Error('missing end marker: ' + endMarker);
  return spec.slice(from, j).replace(/^\r?\n/, '').replace(/\r?\n\s*$/, '');
}

const PROMPT_C = between('## PROMPT C (schema_mode.mjs -> INSTR_C) — VERBATIM', '---\n## PROMPT ADD SOURCE');
const PROMPT_ADD_SOURCE = between('## PROMPT ADD SOURCE (skill/ADD-SOURCE.md + story_atom_add_source description) — VERBATIM', '---\n## PROMPT REHYDRATE');
const PROMPT_REHYDRATE = between('## PROMPT REHYDRATE (schema_mode.mjs -> INSTR_REHYDRATE) — VERBATIM', null);

const smPath = resolve(ROOT, 'service/schema_mode.mjs');
let sm = readFileSync(smPath, 'utf8');
if (sm.includes('export const INSTR_C')) throw new Error('schema_mode.mjs already has INSTR_C');
appendFileSync(smPath,
  '\n\n// === LIVING STAGE (spec-approved Oct 18 2026) — VERBATIM prompts, do not edit ===\n' +
  'export const INSTR_C = ' + JSON.stringify(PROMPT_C) + ';\n\n' +
  'export const INSTR_REHYDRATE = ' + JSON.stringify(PROMPT_REHYDRATE) + ';\n');
console.log('appended INSTR_C (' + PROMPT_C.length + ' chars) and INSTR_REHYDRATE (' + PROMPT_REHYDRATE.length + ' chars) to service/schema_mode.mjs');

writeFileSync(resolve(ROOT, 'skill/ADD-SOURCE.md'), PROMPT_ADD_SOURCE + '\n');
console.log('wrote skill/ADD-SOURCE.md (' + PROMPT_ADD_SOURCE.length + ' chars)');

// sanity: the written constants round-trip exactly
const sm2 = readFileSync(smPath, 'utf8');
for (const [name, want] of [['INSTR_C', PROMPT_C], ['INSTR_REHYDRATE', PROMPT_REHYDRATE]]) {
  const m = sm2.match(new RegExp('export const ' + name + ' = ([\\s\\S]*?);\\n'));
  if (!m || JSON.parse(m[1]) !== want) throw new Error(name + ' round-trip mismatch');
}
if (readFileSync(resolve(ROOT, 'skill/ADD-SOURCE.md'), 'utf8') !== PROMPT_ADD_SOURCE + '\n') throw new Error('ADD-SOURCE.md round-trip mismatch');
console.log('round-trip OK');
