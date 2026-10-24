// Writes the FULL Tier 1 prompt of every model call type, exactly as sent (system message = schema block + instructions +
// answer form), one <call_type>.txt per call type, so the board copy is the code copy. Tier 2 (graph snapshot) and Tier 3
// (the call's own input) are data, not instructions; each file ends with a note on what follows Tier 1 in that call.
// Usage: node studio/skill/dump-prompts.mjs [folder]   (default: <workspace>/_loop/prompts-dump/phase2; then also the mesh set)
//        node studio/skill/dump-prompts.mjs --mesh [folder]   (only the Graph Note mesh set, default <workspace>/_loop/prompts-dump/mesh:
//        graph_note_postman + graph_note_L1..L6 specialists, one .txt each, _index.txt with the full SHA-256 of each Tier 1)
// Needs Story Atom's definitions: STAGE2_SA_ROOT (read only).
import { mkdirSync, writeFileSync, existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadDefs, hash } from './schema.mjs';
import { bindingTier1s } from './binding.mjs';
import { graphNoteTier1s } from './graph-note.mjs';
import { meshTier1s } from './graph-note-mesh.mjs';
import { createHash } from 'node:crypto';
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
  mesh_postman: 'Tier 2: EXISTING NODES roster (id | canonical name, each kind header with its level). Tier 3: the postbox batch as JSON {items: [{item, type, seq, at, text | fragment | changed | time_points, ...}]}; a re-send adds must_deliver.',
  mesh_specialist: 'Tier 2: EXISTING NODES roster (id | canonical name, each kind header with its level). Tier 3: the level batch as JSON: full pass {level, mode: full_pass, part?, items, level_nodes, graph_below, time_points} or items {level, mode: items, items, about_nodes, neighbours, level_nodes_named, links, time_points}.',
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

/** The Graph Note mesh set: graph_note_postman + graph_note_L1..L6 specialists, one <call_type>.txt each, _index.txt with sha256. */
export async function dumpMeshPrompts(dir = path.resolve(here, '../../../../_loop/prompts-dump/mesh')) {
  const defs = await loadDefs();
  mkdirSync(dir, { recursive: true });
  const index = [];
  for (const [callType, tier1] of Object.entries(meshTier1s(defs))) {
    writeFileSync(path.join(dir, callType + '.txt'), `${tier1}\n\n----- (not part of Tier 1) -----\n${TAIL[callType === 'graph_note_postman' ? 'mesh_postman' : 'mesh_specialist']}\n`);
    index.push(`${callType}\tsha256=${createHash('sha256').update(tier1).digest('hex')}\ttier1_hash=${hash(tier1)}\tchars=${tier1.length}`);
  }
  writeFileSync(path.join(dir, '_index.txt'), index.join('\n') + '\n');
  return { dir, index };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const meshOnly = process.argv[2] === '--mesh', folder = process.argv[meshOnly ? 3 : 2];
  const runs = meshOnly ? [await dumpMeshPrompts(folder ? path.resolve(folder) : undefined)]
    : [await dumpPrompts(folder ? path.resolve(folder) : undefined), await dumpMeshPrompts()];
  for (const { dir, index } of runs) { console.log(`wrote ${index.length} call types to ${dir}`); console.log(index.join('\n')); }
}
