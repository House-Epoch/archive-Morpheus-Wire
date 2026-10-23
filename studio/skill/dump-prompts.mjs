// Writes the FULL Tier 1 prompt of every model call type, exactly as sent (system message = schema block + instructions +
// answer form), one <call_type>.txt per call type, so the board copy is the code copy. Tier 2 (graph snapshot) and Tier 3
// (the call's own input) are data, not instructions; each file ends with a note on what follows Tier 1 in that call.
// Usage: node studio/skill/dump-prompts.mjs [folder]   (default: <workspace>/_loop/prompts-dump/phase2)
// Needs Story Atom's definitions: STAGE2_SA_ROOT (read only).
import { mkdirSync, writeFileSync, existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadDefs, hash } from './schema.mjs';
import { bindingTier1s } from './binding.mjs';
import { graphNoteTier1s } from './graph-note.mjs';
import { timeGraphTier1 } from '../pregraph.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
const TAIL = {
  time_graph: 'Tier 2: none (no graph yet). Tier 3: the call\'s time points, one "[time_point_id] text" line each.',
  binding: 'Tier 2: EXISTING NODES roster of the round snapshot (characters, locations, then the rest). Tier 3: the call\'s input as JSON (nodes with evidence, candidates / source stretch / disputed items).',
  graph_note: 'Tier 2: graph snapshot of this level (EXISTING NODES roster, SOURCE time points, graph below this level). Tier 3: level nodes, changes since the snapshot, inbox items.',
};

export async function dumpPrompts(dir = path.resolve(here, '../../../../_loop/prompts-dump/phase2')) {
  const defs = await loadDefs();
  const all = { time_graph: timeGraphTier1(defs), ...bindingTier1s(defs), ...graphNoteTier1s(defs) };
  mkdirSync(dir, { recursive: true });
  const index = [];
  for (const [callType, tier1] of Object.entries(all)) {
    const family = callType.startsWith('binding') ? 'binding' : callType.startsWith('graph_note') ? 'graph_note' : 'time_graph';
    writeFileSync(path.join(dir, callType + '.txt'), `${tier1}\n\n----- (not part of Tier 1) -----\n${TAIL[family]}\n`);
    index.push(`${callType}\ttier1_hash=${hash(tier1)}\tchars=${tier1.length}`);
  }
  writeFileSync(path.join(dir, '_index.txt'), index.join('\n') + '\n');
  return { dir, index };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const { dir, index } = await dumpPrompts(process.argv[2] ? path.resolve(process.argv[2]) : undefined);
  console.log(`wrote ${index.length} call types to ${dir}`);
  console.log(index.join('\n'));
}
