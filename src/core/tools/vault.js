import { z } from 'zod';
import { CID } from '../graph.js';
import { KINDS, LEVEL_NAMES, atomClass, kindsAt } from '../vault/kinds.js';
import { DEFAULT_BUDGET, atTime, communities, electron, index, neighbors, note, obsidian, path, search, subgraph, viewerAt } from '../vault/query.js';
import { readVault } from '../vault/write.js';
import { levels } from './data.js';

// The vault's read tools (docs/plans/cloud-story-atom-vault.md §5) and the level pass. Every read is a budgeted walk over
// one vault snapshot and is logged on the project (operation, budget, hits), like the Electron pack's queries.jsonl.
const cid = z.string().regex(CID, 'Invalid id');
const project = { project_id: z.uuid() };
const budget = { budget: z.number().int().min(200).max(20000).default(DEFAULT_BUDGET) };
const viewer = z.string().min(1).max(160);
const read = { bucket: 'reasoning', scope: 'projects:read', readOnly: true };
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
const strip = ({ _view, ...rest }) => rest;
const fail = (code, details, status = 400) => Object.assign(Error(code), { status, category: 'invalid_input', details });

async function load(ctx, project_id) {
  const vault = await readVault(ctx, project_id);
  return { vault, ix: index(vault) };
}
// Logged after the answer is built; a failed log never fails the read.
const log = (ctx, project_id, operation, b, hits, detail = {}) => ctx.ws.gateway('vault_log', { project_id, operation, budget: b, hits, detail }).catch(() => null);
const notFound = id => fail('NODE_NOT_FOUND', { cid: id, scope: null }, 404);
const head = vault => ({ project_id: vault.project_id, skeleton: vault.skeleton, project_revision: vault.project_revision, story_revision: vault.story_revision });

// The graphic the chat surface draws after a level lands: notes by level, with their time bindings.
export function vaultGraphic(vault) {
  const byLevel = Object.fromEntries([1, 2, 3, 4, 5, 6].map(l => [l, []]));
  for (const n of vault.nodes) {
    const l = n.fields?.level ?? KINDS[atomClass(n.type)]?.level;
    if (byLevel[l]) byLevel[l].push(n.cid);
  }
  return { levels: (vault.levels || []).map(x => ({ level: x.level, name: LEVEL_NAMES[x.level], status: x.status, notes: byLevel[x.level].length })), notes: byLevel };
}

export const vaultTools = [
  {
    ...read, name: 'vault_pack', title: 'Level context pack', render: 'pack',
    description: 'Everything one level step needs: that level\'s prompt and emit contract, its allowed kinds, the stored notes it may depend on (same and earlier levels, ' +
      'bound to time), the level passes so far and the current graphic. With viewer and at, notes the viewer does not yet know at that point are withheld from the deliverable list. ' +
      'Without level, the first open level.',
    input: z.object({ ...project, level: z.number().int().min(1).max(6).optional(), viewer: viewer.optional(), at: cid.optional(), ...budget }).strict(),
    run: async (ctx, p) => {
      const { vault, ix } = await load(ctx, p.project_id);
      if (vault.skeleton !== 'vault-v1') throw fail('VAULT_RULE', { reason: 'This project uses the v1.5 graph; vault packs are for vault projects.' });
      const open = vault.levels.find(l => l.status !== 'confirmed')?.level ?? 6;
      const level = p.level ?? open;
      const prompt = levels.find(l => l.level === level);
      const dependable = vault.nodes.filter(n => n.scope == null && (n.fields?.level ?? 0) >= 1 && n.fields.level <= level && !(level === 6 && n.fields.level === 6) && !n.fields.unresolved)
        .sort((a, b) => a.fields.level - b.fields.level || a.ordinal - b.ordinal).map(n => n.cid);
      const view = p.viewer ? viewerAt(ix, p.viewer, p.at) : null;
      const withheld = new Set(view?.withheld || []);
      // Prompt and graphic first; the dependable notes fill what is left of the budget.
      const used = Math.ceil((prompt.text.length + 600) / 4);
      const filled = [];
      let spent = used, complete = true;
      for (const c of dependable.filter(c => !withheld.has(c))) {
        const n = note(ix.nodes.get(c), { body: 280 });
        const cost = Math.ceil(JSON.stringify(n).length / 4);
        if (spent + cost > p.budget + used && filled.length) { complete = false; break; }
        filled.push(n); spent += cost;
      }
      const data = {
        ...head(vault), level, level_name: LEVEL_NAMES[level], open_level: open, path: prompt.path, prompt: prompt.text, allowed_kinds: kindsAt(level),
        dependable: filled, dependable_total: dependable.length - withheld.size, complete, ...(view ? { viewer: view } : {}),
        levels: vault.levels, graphic: vaultGraphic(vault),
      };
      await log(ctx, p.project_id, 'pack', p.budget, filled.length, { level, viewer: p.viewer || null });
      return { data, summary: 'Level ' + level + ' (' + LEVEL_NAMES[level] + '): ' + plural(filled.length, 'dependable note') + '; kinds ' + kindsAt(level).join(', ') + '.',
        view: { project_id: p.project_id, tab: 'graph' } };
    },
  },
  {
    name: 'complete_level', title: 'Complete a Story Atom level', bucket: 'reasoning', scope: 'projects:write', render: 'levels', mutation: true,
    description: 'Record a valid Story Atom level pass after its notes are saved. Passes must be complete and in order; no per-level user approval is required. The whole graph is reviewed at the story-to-media transition. ' +
      'Level 1 needs the root span and a point; every other level needs at least one note of that level bound to time.',
    run: async (ctx, p) => {
      const data = strip(await ctx.ws.gateway('level_complete', p));
      const next = data.levels.find(l => l.status !== 'confirmed');
      return { data, summary: 'Completed level ' + p.level + ' (' + LEVEL_NAMES[p.level] + ').' + (next ? ' Next: level ' + next.level + '.' : ' All six levels are graphed; present the graph and obtain approval before media generation.'),
        view: { project_id: p.project_id, tab: 'graph' } };
    },
  },
  {
    ...read, name: 'vault_search', title: 'Search the vault', render: 'vault',
    description: 'Find notes by words in their id, title or body, filtered by kind, level, a point (at) or a span (during). Budgeted.',
    input: z.object({ ...project, query: z.string().max(200).default(''), kind: z.string().max(40).optional(), level: z.number().int().min(1).max(6).optional(),
      at: cid.optional(), during: cid.optional(), ...budget }).strict(),
    run: async (ctx, p) => {
      const { vault, ix } = await load(ctx, p.project_id);
      const r = search(ix, p);
      await log(ctx, p.project_id, 'search', p.budget, r.hits, { query: p.query.slice(0, 80) });
      return { data: { ...head(vault), ...r }, summary: plural(r.hits, 'match') + (r.complete ? '.' : '; showing ' + r.notes.length + ' within the budget.') };
    },
  },
  {
    ...read, name: 'vault_node', title: 'One note', render: 'vault',
    description: 'One note with its envelope, fields, media plates and every edge in and out, each with its provenance.',
    input: z.object({ ...project, id: cid }).strict(),
    run: async (ctx, p) => {
      const { vault, ix } = await load(ctx, p.project_id);
      const n = ix.nodes.get(p.id);
      if (!n) throw notFound(p.id);
      const r = neighbors(ix, p.id, { budget: 400 });
      await log(ctx, p.project_id, 'node', 0, 1, { id: p.id });
      return { data: { ...head(vault), node: note(n, { body: 20000 }), edges: r.edges }, summary: p.id + ' is a ' + n.type + ' at version ' + n.version + '.' };
    },
  },
  {
    ...read, name: 'vault_neighbors', title: 'Neighbours', render: 'vault',
    description: 'The notes one hop from a note (depends_on, relates_to and derived links), optionally by edge type. Budgeted.',
    input: z.object({ ...project, id: cid, types: z.array(z.string().max(40)).max(12).optional(), ...budget }).strict(),
    run: async (ctx, p) => {
      const { vault, ix } = await load(ctx, p.project_id);
      const r = neighbors(ix, p.id, p);
      if (!r) throw notFound(p.id);
      await log(ctx, p.project_id, 'neighbors', p.budget, r.notes.length, { id: p.id });
      return { data: { ...head(vault), ...r }, summary: plural(r.notes.length, 'neighbour') + ' of ' + p.id + '.' };
    },
  },
  {
    ...read, name: 'vault_path', title: 'Path between notes', render: 'vault',
    description: 'The shortest chain of links between two notes (breadth-first, up to 8 hops). Budgeted.',
    input: z.object({ ...project, from: cid, to: cid, max_depth: z.number().int().min(1).max(8).default(8), ...budget }).strict(),
    run: async (ctx, p) => {
      const { vault, ix } = await load(ctx, p.project_id);
      const r = path(ix, p.from, p.to, p);
      if (!r) throw notFound(ix.nodes.has(p.from) ? p.to : p.from);
      await log(ctx, p.project_id, 'path', p.budget, r.notes.length, { from: p.from, to: p.to });
      return { data: { ...head(vault), ...r }, summary: r.found ? p.from + ' reaches ' + p.to + ' in ' + plural(r.length, 'hop') + '.' : 'No path within ' + p.max_depth + ' hops.' };
    },
  },
  {
    ...read, name: 'vault_subgraph', title: 'Subgraph', render: 'vault',
    description: 'Seed notes and everything one hop (or depth hops) around them, with the links between them. Budgeted.',
    input: z.object({ ...project, seeds: z.array(cid).min(1).max(20), depth: z.number().int().min(1).max(3).default(1), ...budget }).strict(),
    run: async (ctx, p) => {
      const { vault, ix } = await load(ctx, p.project_id);
      const r = subgraph(ix, p.seeds, p);
      await log(ctx, p.project_id, 'subgraph', p.budget, r.notes.length, { seeds: p.seeds.slice(0, 5) });
      return { data: { ...head(vault), ...r }, summary: plural(r.notes.length, 'note') + ', ' + plural(r.edges.length, 'link') + (r.complete ? '.' : ' (budget reached).') };
    },
  },
  {
    ...read, name: 'vault_communities', title: 'Communities', render: 'vault',
    description: 'The vault grouped by time: one group per span (its points and the notes bound to it), each with the narratives that depend on it and their notes.',
    input: z.object({ ...project, ...budget }).strict(),
    run: async (ctx, p) => {
      const { vault, ix } = await load(ctx, p.project_id);
      const r = communities(ix, p);
      await log(ctx, p.project_id, 'communities', p.budget, r.communities.length);
      return { data: { ...head(vault), ...r }, summary: plural(r.total, 'community') + '.' };
    },
  },
  {
    ...read, name: 'vault_at_time', title: 'At a point or span', render: 'vault',
    description: 'Dissect a moment: from a point, every note at it and the depends_on chain up to earlier levels; from a span, its points, the narratives depending ' +
      'on it and what depends on them, plus related spans (other timelines at the same time). entity narrows a point to one character, place or thing.',
    input: z.object({ ...project, time: cid, entity: cid.optional(), viewer: viewer.optional(), ...budget }).strict(),
    run: async (ctx, p) => {
      const { vault, ix } = await load(ctx, p.project_id);
      const r = atTime(ix, p.time, p);
      if (!r) throw notFound(p.time);
      if (r.error) throw fail('VAULT_RULE', { reason: p.time + ' is a ' + r.kind + ', not a point or a span' });
      const view = p.viewer ? viewerAt(ix, p.viewer, atomClass(ix.nodes.get(p.time).type) === 'point' ? p.time : undefined) : null;
      await log(ctx, p.project_id, 'at_time', p.budget, r.notes.length, { time: p.time });
      return { data: { ...head(vault), ...r, ...(view ? { viewer: view } : {}) }, summary: plural(r.notes.length, 'note') + ' at ' + p.time + (r.complete ? '.' : ' (budget reached).') };
    },
  },
  {
    ...read, name: 'vault_export', title: 'Export the vault', render: 'export',
    description: 'Export the vault as an Obsidian vault (one Markdown note per node with frontmatter level, kind, at, during; wikilinks for depends_on and relates_to; ' +
      'a time index), or with format electron as a storyatom.graph/v1.5 document in the desktop shape. Paged by file.',
    input: z.object({ ...project, format: z.enum(['obsidian', 'electron']).default('obsidian'), offset: z.number().int().min(0).max(100000).default(0),
      limit: z.number().int().min(1).max(40).default(20) }).strict(),
    run: async (ctx, p) => {
      const { vault, ix } = await load(ctx, p.project_id);
      const files = p.format === 'electron' ? [{ path: 'graph/project_graph.electron.json', content: JSON.stringify(electron(ix), null, 2) }] : obsidian(ix);
      const page = files.slice(p.offset, p.offset + p.limit);
      const next_offset = p.offset + page.length < files.length ? p.offset + page.length : null;
      await log(ctx, p.project_id, 'export', 0, files.length, { format: p.format });
      return { data: { ...head(vault), format: p.format, total_files: files.length, offset: p.offset, next_offset, files: page },
        summary: 'Files ' + (p.offset + 1) + '–' + (p.offset + page.length) + ' of ' + files.length + (next_offset === null ? '.' : '; continue at offset ' + next_offset + '.') };
    },
  },
];
