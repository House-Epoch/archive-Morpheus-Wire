// Stage 2 prompt loader. Node built-ins only.
// Resolves {{sa:...}} placeholders against the Cloud Story Atom prompts
// (read-only code root) and {{KEY}} placeholders against caller vars.
import { DEFAULT_SA_ROOT } from '../sa-root.mjs';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const NEVER_RETIRE = 'NEVER RETIRE OR REMOVE SOURCE NODES (client directive 13j: nothing referred to in the source is ever removed): never retire, delete, merge away or drop a node that comes from the source, whatever it is (a duplicate, an alias, a nickname, a fragment, a different reference to the same thing, or something you think was misfiled). Keep the node and attach it under its identity, as in SAME IDENTITY (pointing at the full-name canonical node); correct a wrong type or field by updating the node, never by retiring it. node_retire is only for a node YOU wrote in error that has no source evidence (no time points from the source); if the node has source evidence, do not retire it.';

const HERE = dirname(fileURLToPath(import.meta.url));

export function saRoot() {
  return process.env.STAGE2_SA_ROOT || DEFAULT_SA_ROOT;
}

// cleanup.md line N (1-based) that is allowed, with the words it must start with.
// #8 is not read from the file: it is NEVER_RETIRE.
const CLEANUP_LINES = {
  2: { line: 3, start: '2) INSIDE' },
  7: { line: 8, start: 'Pick only from the lists' },
  9: { line: 9, start: 'FILL THE FORM' },
};

export function resolve(text, vars = {}, root = saRoot()) {
  let out = String(text);

  out = out.replace(/\{\{sa:living_stage\.md\}\}/g, () =>
    readFileSync(join(root, 'skill/prompts/living_stage.md'), 'utf8').trim(),
  );

  out = out.replace(/\{\{sa:cleanup\.md#([^}]*)\}\}/g, (whole, n) => {
    if (n === '8') return NEVER_RETIRE;
    const spec = CLEANUP_LINES[n];
    if (!spec) throw new Error(`Unknown placeholder ${whole}`);
    const lines = readFileSync(join(root, 'skill/prompts/cleanup.md'), 'utf8').split(/\r?\n/);
    const raw = lines[spec.line - 1] ?? '';
    if (!raw.startsWith(spec.start)) {
      throw new Error(`Placeholder ${whole} does not match: line ${spec.line} must start with "${spec.start}"`);
    }
    return raw.trim();
  });

  for (const [key, value] of Object.entries(vars)) {
    out = out.split(`{{${key}}}`).join(String(value));
  }

  if (out.includes('{{')) throw new Error('unresolved placeholder');
  return out.trim();
}

export function loadPrompt(name, vars = {}) {
  const text = readFileSync(join(HERE, 'prompts', name), 'utf8');
  return resolve(text, vars);
}
