// One schema builder for every model call (directives 40, 42, 43, 44). Everything a call may write is GENERATED from Story
// Atom's own definitions, read at runtime from the Story Atom checkout (STAGE2_SA_ROOT): the level DAG (kinds, levels, id
// prefixes, parents), forms.mjs fieldsOf (fields per kind, types, enums, reference kinds), semantics.mjs SEMANTIC_RULES
// (relations with source/target kinds), time_points.mjs (time point form, time of day readings) and ids.mjs nodeId (the
// canonical naming rule, shown by example). Nothing here is a hand-written copy of those definitions.
//
// Prompt order (cache hierarchy, directive 40), fixed for every call type:
//   Tier 1  system message = SCHEMA block first, then the call type's instructions and answer form. Static: byte-identical
//           across every call of that call type (no graph data in it).
//   Tier 2  second message = graph snapshot: the existing nodes (id | canonical name), stable chunks first (characters,
//           locations, then the rest). Rebuilt only when the graph is rewritten.
//   Tier 3  last message = the call's own input (changes since the snapshot, source slice, conversation notes). Never cached.
// prompt_cache_key = call type + hash(Tier 1) + hash(Tier 2).
// Every call also sends response_format json_schema (strict) generated from the same definitions.
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const DEFAULT_SA_ROOT = fileURLToPath(new URL('../../../wt-sa', import.meta.url));
const arr = v => Array.isArray(v) ? v : [];
const uniq = list => [...new Set(list)];

// ---------------------------------------------------------------- Story Atom definitions
const cache = new Map();
/**
 * Story Atom's definitions, loaded once per root. {root, dag, kinds, fieldsOf, rules, timeOfDay, timePointFields, nodeId,
 * allowedParents, isRootKind, needsTimePoints, checkEntry, semanticProblems, validateNode}.
 */
export function loadDefs(root = process.env.STAGE2_SA_ROOT || DEFAULT_SA_ROOT) {
  const dir = path.resolve(root);
  if (!cache.has(dir)) cache.set(dir, (async () => {
    const mod = rel => import(pathToFileURL(path.join(dir, rel)).href);
    const dag = JSON.parse(await readFile(path.join(dir, 'config', 'level_dag.json'), 'utf8'));
    const [forms, sem, tp, ids, ld, val] = await Promise.all([mod('service/sa/forms.mjs'), mod('service/sa/semantics.mjs'), mod('service/sa/time_points.mjs'),
      mod('service/sa/ids.mjs'), mod('service/sa/level_dag.mjs'), mod('service/sa/validator.mjs')]);
    return { root: dir, dag, kinds: dag.kinds, fieldsOf: forms.fieldsOf, checkEntry: forms.checkEntry, rules: sem.SEMANTIC_RULES, semanticProblems: sem.semanticProblems,
      timeOfDay: [...tp.TIME_OF_DAY], timePointFields: tp.TIME_POINT_FIELDS, nodeId: ids.nodeId, allowedParents: ld.allowedParents, isRootKind: ld.isRootKind,
      needsTimePoints: ld.needsTimePoints, validateNode: val.validateNode };
  })());
  const p = cache.get(dir);
  p.catch(() => cache.delete(dir));
  return p;
}

// Fields every kind shares (Story Atom LEVEL FORM); the rest of fieldsOf(kind) are the kind's own.
export const LEVEL_FIELD_NAMES = ['name', 'description', 'born_from', 'time_points', 'confidence'];
export const kindFieldNames = (defs, kind) => Object.keys(defs.fieldsOf(kind)).filter(f => !LEVEL_FIELD_NAMES.includes(f));

// ---------------------------------------------------------------- Tier 1: the schema block
const fieldText = (name, f) => {
  const type = f.type === 'enum' ? 'one of ' + f.enum.join('|') : f.type === 'ref' ? 'id of ' + arr(f.kinds).join('|') : f.type === 'ref[]' ? (f.kinds === 'parents' ? 'ids of parents' : f.kinds === 'time_points' ? 'time point ids' : 'ids of ' + arr(f.kinds).join('|')) : f.type;
  return `${name} (${type}${f.required ? ', required' : ''}): ${f.description ?? ''}`.trim();
};
const kindLine = (defs, kind, { withFields = true } = {}) => {
  const k = defs.kinds[kind];
  const own = kindFieldNames(defs, kind).map(f => fieldText(f, defs.fieldsOf(kind)[f]));
  return `- ${kind} (level ${k.level}; id ${k.id_prefix}_<name>): ${k.description ?? ''} Parents (born_from): ${arr(k.born_from).join(', ') || 'none (root)'}.` +
    (withFields ? ` Own fields: ${own.length ? own.join('; ') : 'none beyond the shared fields.'}` : '');
};

/**
 * The schema block (Tier 1 head). opts: {title, kinds: [kind ids] (default all), relations: [relation names] (default all),
 * timePoint: bool (include the time point form), shared: bool (include the shared fields, default true)}.
 * Deterministic for the same definitions and options, so it is byte-identical across calls of one call type.
 */
export function schemaBlock(defs, { title = 'STORY ATOM SCHEMA', kinds = Object.keys(defs.kinds), relations = Object.keys(defs.rules), timePoint = false, shared = true } = {}) {
  const lines = [`${title} (generated from Story Atom's own definitions; the only kinds, fields and relations you may write)`];
  if (shared) {
    const lf = defs.fieldsOf('characters');
    lines.push('SHARED FIELDS of every node: ' + LEVEL_FIELD_NAMES.filter(f => lf[f]).map(f => fieldText(f, lf[f])).join('; '));
  }
  if (kinds.length) {
    lines.push('KINDS (kind (level; id form): what it is. Parents. Own fields):');
    for (const kind of kinds) if (defs.kinds[kind]) lines.push(kindLine(defs, kind));
  }
  if (timePoint) lines.push('TIME POINT FORM (one per time point, by its id): ' + Object.entries(defs.timePointFields).map(([n, f]) => fieldText(n, f)).join('; '));
  const rels = relations.filter(r => defs.rules[r]);
  if (rels.length) {
    lines.push('RELATIONS (relation: source kinds -> target kinds; a relation\'s time_points must be time points of its source node):');
    for (const r of rels) {
      const x = defs.rules[r];
      lines.push(`- ${r}: ${arr(x.from).join('|')} -> ${arr(x.to).join('|')}` + (r === 'spoken_by' ? '; position: off_screen when the speaker is not seen' : r === 'positioned_at' ? '; position: the source wording of where' : ''));
    }
  }
  lines.push(namingLine(defs));
  lines.push(FORM_RULE);
  return lines.join('\n');
}

/** Canonical naming, shown with ids Story Atom's own nodeId builds. */
export function namingLine(defs) {
  const ex = [['characters', 'Evan Mercer'], ['characters', 'Dr. Leena Shah'], ['locations', "Julie's Apartment"], ['props', 'Cell Phone']]
    .filter(([k]) => defs.kinds[k]).map(([k, n]) => `${n} -> ${defs.nodeId(k, n)}`).join(', ');
  return `NAMING: code builds every id from the kind prefix and the name in full-word lowercase snake_case (${ex}; time points time_point_0001). Never invent an id for a new node; give its name, the fullest form exactly as the source writes it (titles attached), and code builds the id.`;
}
export const FORM_RULE = 'FORM RULE: reference an existing node by its id whenever one exists (EXISTING NODES). Create a new node only when none matches, and then only through this schema (its kinds, its fields, its relations) with canonical naming.';

// ---------------------------------------------------------------- Tier 2: the snapshot roster
const ORDER = ['characters', 'locations'];
/**
 * Existing nodes as Tier 2 text: one line per canonical node "id | name" (+ "also: member ids" when members are bound to it),
 * characters first, then locations, then the other kinds in Story Atom level order; inside a kind in id order (stable).
 * nodes: [{id, kind, name}]; canonOf(id) -> canonical id (optional); kinds: limit to these kinds (optional).
 */
export function rosterBlock(nodes, { canonOf = id => id, kinds = null, defs = null, title = 'EXISTING NODES (graph snapshot: reference these by id)' } = {}) {
  const list = arr(nodes).filter(n => n && n.id && (!kinds || kinds.includes(n.kind)));
  const byId = new Map(list.map(n => [n.id, n]));
  const groups = new Map();
  for (const n of list) {
    let c = canonOf(n.id);
    if (!byId.has(c)) c = n.id;
    if (!groups.has(c)) groups.set(c, []);
    if (c !== n.id) groups.get(c).push(n.id);
  }
  const level = k => defs?.kinds?.[k]?.level ?? 9;
  const kindsSeen = uniq(list.map(n => n.kind)).sort((a, b) => {
    const ia = ORDER.indexOf(a), ib = ORDER.indexOf(b);
    if (ia >= 0 || ib >= 0) return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    return level(a) - level(b) || a.localeCompare(b);
  });
  const lines = [title + ':'];
  if (!list.length) { lines.push('none yet'); return lines.join('\n'); }
  for (const kind of kindsSeen) {
    const canon = [...groups.keys()].filter(id => byId.get(id).kind === kind).sort();
    if (!canon.length) continue;
    lines.push(`[${kind}]`);
    for (const id of canon) {
      const also = groups.get(id).sort();
      lines.push(`${id} | ${String(byId.get(id).name ?? '').replace(/\s+/g, ' ').slice(0, 120)}${also.length ? ' | also: ' + also.join(', ') : ''}`);
    }
  }
  return lines.join('\n');
}

// ---------------------------------------------------------------- messages + cache key
export const hash = text => createHash('sha256').update(String(text)).digest('hex').slice(0, 12);
/** The three tiers in fixed order. Tier 2 may be empty (then two messages). */
export function tieredMessages({ tier1, tier2 = '', tier3 }) {
  return [{ role: 'system', content: tier1 }, ...(tier2 ? [{ role: 'user', content: tier2 }] : []), { role: 'user', content: tier3 }];
}
/** prompt_cache_key: stable per call type + Tier 1 + Tier 2 (a graph rewrite = a new Tier 2 = a new key). Max 64 chars. */
export const cacheKey = (callType, tier1, tier2 = '') => `${String(callType).slice(0, 36)}_${hash(tier1).slice(0, 8)}_${hash(tier2).slice(0, 8)}`;

// ---------------------------------------------------------------- JSON schema (response_format, strict)
// Strict mode: every object lists all its properties as required and sets additionalProperties false; optional values are
// nullable. Id enums are used only while they stay inside OpenAI's limits (ENUM_MAX per enum, ENUM_BUDGET per schema).
export const ENUM_MAX = 250, ENUM_BUDGET = 900;
export const S = {
  str: (description) => ({ type: 'string', ...(description ? { description } : {}) }),
  nstr: (description) => ({ type: ['string', 'null'], ...(description ? { description } : {}) }),
  bool: (description) => ({ type: 'boolean', ...(description ? { description } : {}) }),
  num: (description) => ({ type: ['number', 'null'], ...(description ? { description } : {}) }),
  int: (description) => ({ type: 'integer', ...(description ? { description } : {}) }),
  enum: (values, description, nullable = false) => ({ type: nullable ? ['string', 'null'] : 'string', enum: nullable ? [...values, null] : [...values], ...(description ? { description } : {}) }),
  arr: (items, description) => ({ type: 'array', items, ...(description ? { description } : {}) }),
  obj: (properties, description) => ({ type: 'object', additionalProperties: false, required: Object.keys(properties), properties, ...(description ? { description } : {}) }),
};
/** An id field: an enum of the given ids while the budget allows, else a plain string. budget = {left}. */
export function idField(ids, description, budget = { left: ENUM_BUDGET }, nullable = false) {
  const list = uniq(arr(ids).filter(x => typeof x === 'string')).sort();
  if (list.length && list.length <= ENUM_MAX && list.length + (nullable ? 1 : 0) <= budget.left) {
    budget.left -= list.length + (nullable ? 1 : 0);
    return S.enum(list, description, nullable);
  }
  return nullable ? S.nstr(description) : S.str(description);
}
/** A Story Atom field spec as a strict JSON schema value (nullable: optional field). refIds(kinds) -> ids for ref enums. */
export function fieldSchema(f, { nullable = true, refIds = null, budget } = {}) {
  const d = f.description;
  if (f.type === 'enum') return S.enum(f.enum, d, nullable);
  if (f.type === 'number') return nullable ? S.num(d) : { type: 'number', description: d };
  if (f.type === 'text[]') return nullable ? { type: ['array', 'null'], items: { type: 'string' }, description: d } : S.arr(S.str(), d);
  if (f.type === 'ref') return refIds && Array.isArray(f.kinds) ? idField(refIds(f.kinds), d, budget, nullable) : (nullable ? S.nstr(d) : S.str(d));
  if (f.type === 'ref[]') {
    const item = refIds && Array.isArray(f.kinds) ? idField(refIds(f.kinds), undefined, budget) : S.str();
    return nullable ? { type: ['array', 'null'], items: item, description: d } : S.arr(item, d);
  }
  return nullable ? S.nstr(d) : S.str(d);
}
/** response_format for chat/completions. */
export const responseFormat = (name, schema) => ({ type: 'json_schema', json_schema: { name: String(name).replace(/[^a-zA-Z0-9_-]/g, '_').slice(0, 64), strict: true, schema } });

/** The answer form as one line for the prompt, rendered from the JSON schema itself (so prompt and enforced form agree). */
export function renderShape(schema) {
  const val = s => {
    if (!s) return '""';
    const types = arr(s.type).length ? arr(s.type) : [s.type];
    if (s.enum) { const vals = s.enum.filter(v => v !== null); return JSON.stringify(vals.length > 12 ? (s.description ? s.description : 'id') : vals.join('|')); }
    if (types.includes('object')) return '{' + Object.entries(s.properties ?? {}).map(([k, v]) => JSON.stringify(k) + ':' + val(v)).join(',') + '}';
    if (types.includes('array')) return '[' + val(s.items) + ']';
    if (types.includes('boolean')) return 'false';
    if (types.includes('number') || types.includes('integer')) return '0';
    return JSON.stringify(s.description ?? '');
  };
  return val(schema);
}

/**
 * One tiered, form-based call. tier1/tier2/tier3 text, format = the strict JSON schema (or null), callType names the cost row.
 * Returns {out, fields} where fields are the cost-log fields every model row carries: call_type, cached_tokens,
 * uncached_tokens, response_format (json_schema | json_object | none), cache_key, tier1_hash, tier2_hash.
 */
export async function tieredCall(ask, { callType, tier1, tier2 = '', tier3, format = null, model, effort, maxTokens, verbosity, signal, config }) {
  const messages = tieredMessages({ tier1, tier2, tier3 });
  const key = cacheKey(callType, tier1, tier2);
  const out = await ask({ model, system: tier1, prompt: [tier2, tier3].filter(Boolean).join('\n\n'), messages,
    responseFormat: format ? responseFormat(callType, format) : undefined, cacheKey: key, effort, maxTokens, verbosity, signal, config });
  return { out, fields: usageFields(out, callType, tier1, tier2) };
}
/** Cost-log fields of one model answer (cached vs uncached input tokens per call type). */
export function usageFields(out, callType, tier1 = '', tier2 = '') {
  const input = Number(out?.input) || 0, cached = Number(out?.cached) || 0;
  return { call_type: callType, cached_tokens: cached, uncached_tokens: out?.uncached ?? Math.max(0, input - cached), response_format: out?.format ?? null,
    cache_key: out?.cache_key ?? null, tier1_hash: hash(tier1), tier2_hash: hash(tier2) };
}

// ---------------------------------------------------------------- new vs reused
/**
 * Counts references to existing nodes (reused) and new nodes asked for (new). refs: ids or names the answer pointed at;
 * news: names of new nodes the answer created. existing: Set of ids, or Map/Set of normalised names via nameKey.
 */
export const nameKey = s => String(s ?? '').normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase();
export function newVsReused({ refs = [], news = [] }, existingIds = new Set(), existingNames = new Set()) {
  let reused = 0, created = 0;
  for (const r of arr(refs)) if (typeof r === 'string' && (existingIds.has(r) || existingNames.has(nameKey(r)))) reused++;
  for (const n of arr(news)) if (typeof n === 'string' && n.trim()) { if (existingNames.has(nameKey(n))) reused++; else created++; }
  return { new_nodes: created, reused_nodes: reused };
}

// ---------------------------------------------------------------- pre-validation (before story_atom_change)
/**
 * Story Atom's graph shape for its own checks, from a story_atom_graph read: {nodes: Map, parents: Map, timePoints: Set, reservedIds: Set}.
 */
export function saGraph(read) {
  const nodes = new Map(arr(read?.nodes).map(n => [n.id, { ...n, time_points: arr(n.time_points) }]));
  const parents = new Map(Object.entries(read?.parents ?? {}).map(([k, v]) => [k, arr(v)]));
  for (const n of nodes.values()) if (!parents.has(n.id) && Array.isArray(n.born_from)) parents.set(n.id, n.born_from);
  return { nodes, parents, timePoints: new Set(arr(read?.time_points).map(t => t.id ?? t)), reservedIds: new Set(nodes.keys()) };
}

/**
 * Checks forms the way Story Atom's story_atom_change will (its own checkEntry, validateNode, semanticProblems), BEFORE
 * sending. Entries that would be refused are skipped and counted with the reason; the rest go through unchanged. Node
 * entries written earlier in the same forms are visible to later entries by name (as Story Atom resolves them).
 * Returns {forms, skipped: [{kind, index, node?, name?, reasons}], reasons: {reason: count}}.
 */
export function prevalidate(defs, read, forms) {
  const graph = saGraph(read), kept = {}, skipped = [], reasons = {};
  const skip = (kind, index, entry, list) => {
    skipped.push({ kind, index, ...(entry?.node ? { node: entry.node } : {}), ...(entry?.name ? { name: String(entry.name).slice(0, 80) } : {}), reasons: list });
    for (const r of list) { const key = reasonKey(r); reasons[key] = (reasons[key] ?? 0) + 1; }
  };
  for (const [kind, entries] of Object.entries(forms ?? {})) {
    if (!Array.isArray(entries)) continue;
    if (kind === 'semantic_relation') {
      kept[kind] = [];
      entries.forEach((e, i) => {
        const node = graph.nodes.get(e?.node);
        const problems = node ? defs.semanticProblems(node, e, graph) : ['source node does not exist'];
        if (node && !Number.isInteger(e?.expected_version)) problems.push('expected_version is required');
        if (problems.length) skip(kind, i, e, problems); else kept[kind].push(e);
      });
      continue;
    }
    if (kind === 'time_point') {
      kept[kind] = [];
      entries.forEach((e, i) => {
        const problems = [];
        if (!graph.timePoints.has(e?.time_point)) problems.push(`time point ${e?.time_point} does not exist`);
        for (const [k, v] of Object.entries(e ?? {})) {
          if (k === 'time_point') continue;
          const f = defs.timePointFields[k];
          if (!f) { problems.push(`unknown field ${k}`); continue; }
          if (f.type === 'enum' && v != null && v !== '' && !f.enum.includes(v)) problems.push(`${k} must be one of ${f.enum.join(', ')}`);
          const ok = id => graph.nodes.has(id) && f.kinds.includes(graph.nodes.get(id).kind) || [...graph.nodes.values()].some(n => f.kinds.includes(n.kind) && nameKey(n.name) === nameKey(id));
          if (f.type === 'ref' && v && !ok(v)) problems.push(`${k} must be an existing ${f.kinds.join('/')} node`);
          if (f.type === 'ref[]' && Array.isArray(v) && !v.every(ok)) problems.push(`${k} must list existing ${f.kinds.join('/')} nodes`);
        }
        if (problems.length) skip(kind, i, e, problems); else kept[kind].push(e);
      });
      continue;
    }
    if (!defs.kinds[kind]) { entries.forEach((e, i) => skip(kind, i, e, [`unknown kind ${kind}`])); continue; }
    kept[kind] = [];
    entries.forEach((e, i) => {
      const { problems } = defs.checkEntry(kind, e, graph);
      if (!problems.length) {
        // the node as Story Atom would build it: references resolved by name, versions and parents checked
        const current = e.node !== undefined ? graph.nodes.get(e.node) : null;
        const id = current ? current.id : defs.nodeId(kind, e.name, x => graph.nodes.has(x));
        const resolve = list => arr(list).map(x => graph.nodes.has(x) ? x : ([...graph.nodes.values()].find(n => nameKey(n.name) === nameKey(x) && defs.allowedParents(kind).includes(n.kind))?.id ?? x));
        const bornFrom = e.born_from !== undefined ? resolve(e.born_from) : (current ? graph.parents.get(id) ?? [] : []);
        const tps = e.time_points ?? (current ? current.time_points : []);
        const v = defs.validateNode({ id, kind, born_from: bornFrom, time_points: tps }, graph, { pendingAllowed: true });
        problems.push(...v.problems.map(p => p.message));
        if (current && e.expected_version !== current.version) problems.push(`write_conflict: expected_version ${e.expected_version} is not the current version ${current.version}`);
        if (!problems.length && !current) {
          graph.nodes.set(id, { id, kind, name: e.name, time_points: arr(tps), version: 1 });   // visible to later entries by name
          graph.parents.set(id, bornFrom);
        }
      }
      if (problems.length) skip(kind, i, e, problems); else kept[kind].push(e);
    });
  }
  for (const k of Object.keys(kept)) if (!kept[k].length) delete kept[k];
  return { forms: kept, skipped, reasons };
}
/** A refusal reason without its ids, so the same reason groups together. */
export const reasonKey = r => String(r).replace(/\b(?:time_point|character|location|prop|wardrobe|dialogue|action)[a-z0-9_]*\b/g, '<id>').replace(/"[^"]*"/g, '"..."').replace(/\d+/g, 'N').slice(0, 160);
