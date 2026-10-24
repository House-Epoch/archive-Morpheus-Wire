// Dumps one characters binding call (Tier 1 system, full-list user message, tool definition, example slice) to a sample file.
// READ-ONLY: reads sa_time_points and sa_nodes from Supabase, writes only the sample markdown. Env values are never printed.
// Usage (from the _satom folder): node <worktree>/studio/skill/dump-binding-call.mjs
import { writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createSupabaseStore } from 'file:///C:/Users/Nikoles/Downloads/morpheuswire%20cloud%20app/storyatom/storyatom-cloud-mcp-commit/service/sa/store/index.mjs';
import { indexGraph, tier1For } from './binding.mjs';
import { loadDefs, castMention } from './schema.mjs';
import { SLICE_TOOL, sliceText, fullListBlock } from './slice-tool.mjs';

const P = process.env.P || 'project_test_2';
const here = path.dirname(fileURLToPath(import.meta.url));
const OUT = process.env.OUT_FILE || path.resolve(here, '../../../runs/binding-call-sample.md');

const store = createSupabaseStore();
const time_points = await store.list('sa_time_points', { project_id: P });
const nodes = await store.list('sa_nodes', { project_id: P });
const g = indexGraph({ time_points, nodes });

const characters = g.byKind('characters').filter(n => !castMention(n.name));
const tier1 = tier1For(await loadDefs(), 'binding_characters');
const tier3 = fullListBlock(g, characters);

const fence = text => {
  const longest = Math.max(2, ...(String(text).match(/`+/g) ?? []).map(s => s.length));
  const f = '`'.repeat(longest + 1);
  return `${f}\n${text}\n${f}`;
};

const exampleIds = characters.slice(0, 2).map(n => n.id);
const example = sliceText(g, { node_ids: exampleIds });
const listLines = tier3.split('\n').slice(1).filter(Boolean).length;

const md = [
  '# Binding call sample: binding_characters',
  '',
  `Project: ${P}`,
  `Character nodes (after castMention filter): ${characters.length}`,
  `Full list lines (excluding header): ${listLines}`,
  '',
  '## SYSTEM (tier 1)',
  '',
  fence(tier1),
  '',
  '## USER (full list)',
  '',
  fence(tier3),
  '',
  '## TOOL DEFINITION',
  '',
  fence(JSON.stringify(SLICE_TOOL, null, 2)),
  '',
  `## EXAMPLE read_slices RESULT (node ids: ${exampleIds.join(', ') || 'none'}, default radius)`,
  '',
  fence(example),
  '',
].join('\n');

writeFileSync(OUT, md, 'utf8');
console.log(`characters=${characters.length} list_lines=${listLines} match=${characters.length === listLines}`);
console.log(`time_points=${time_points.length} nodes=${nodes.length}`);
console.log(`wrote ${OUT}`);
