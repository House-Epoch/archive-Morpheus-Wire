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
import { DEFAULT_SA_ROOT } from './sa-root.mjs';
import { readFile } from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import path from 'node:path';
import { pathToFileURL } from 'node:url';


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
export const LEVEL_FIELD_NAMES = ['name', 'description', 'born_from', 'time_points', 'confidence', 'notes'];   // notes: free text, appended on update (Story Atom LEVEL FORM)
// enrichment fields (service/sa/forms.mjs) are filled by the enrichment run, never asked of the extraction calls
export const kindFieldNames = (defs, kind) => Object.keys(defs.fieldsOf(kind)).filter(f => !LEVEL_FIELD_NAMES.includes(f) && !defs.fieldsOf(kind)[f].enrichment);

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
  const ex = [['characters', 'Tony Stark'], ['characters', 'Captain Jack Sparrow'], ['locations', 'Wayne Manor'], ['props', 'Cell Phone']]
    .filter(([k]) => defs.kinds[k]).map(([k, n]) => `${n} -> ${defs.nodeId(k, n)}`).join(', ');
  return `NAMING: code builds every id from the kind prefix and the name in full-word lowercase snake_case (${ex}; time points time_point_0001). Never invent an id for a new node; give its name in this order of preference: full proper name with title, then title + last name, then first or last name, then short role; never a pronoun. Code builds the id.`;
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
// json: true asks the API for JSON mode when a call has no schema of its own (the API then guarantees parseable JSON).
export async function tieredCall(ask, { callType, cacheType = callType, tier1, tier2 = '', tier3, format = null, json = false, model, effort, maxTokens, verbosity, signal, config }) {
  const messages = tieredMessages({ tier1, tier2, tier3 });
  const key = cacheKey(cacheType, tier1, tier2);
  const out = await ask({ callType, model, system: tier1, prompt: [tier2, tier3].filter(Boolean).join('\n\n'), messages,
    responseFormat: format ? responseFormat(callType, format) : json ? { type: 'json_object' } : undefined, cacheKey: key, effort, maxTokens, verbosity, signal, config });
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

// ---------------------------------------------------------------- pre-validation (advisory; nothing is dropped)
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
 * Checks forms the way Story Atom's story_atom_change will (its own checkEntry, validateNode, semanticProblems) BEFORE
 * sending, for INFORMATION only. NO mechanical operator on the graph: every entry the model wrote is returned in `forms`,
 * unchanged, whatever the checks say. `skipped` is always empty; what the checks found is listed in `advisory`
 * ([{kind, index, node?, name?, reasons}]) with `reasons` counted, so a refusal that Story Atom may still raise is visible
 * before it happens. Node entries written earlier in the same forms are visible to later entries by name.
 * Returns {forms, skipped: [], reasons: {}, advisory, advisory_reasons: {reason: count}}.
 */
export function prevalidate(defs, read, forms) {
  const graph = saGraph(read), kept = {}, advisory = [], advisory_reasons = {};
  const note = (kind, index, entry, list) => {
    advisory.push({ kind, index, ...(entry?.node ? { node: entry.node } : {}), ...(entry?.name ? { name: String(entry.name).slice(0, 80) } : {}), reasons: list });
    for (const r of list) { const key = reasonKey(r); advisory_reasons[key] = (advisory_reasons[key] ?? 0) + 1; }
  };
  for (const [kind, entries] of Object.entries(forms ?? {})) {
    if (!Array.isArray(entries)) { kept[kind] = entries; continue; }
    kept[kind] = [...entries];
    try {
      if (kind === 'semantic_relation') {
        if (typeof defs.semanticProblems !== 'function') continue;
        entries.forEach((e, i) => {
          const node = graph.nodes.get(e?.node);
          const problems = node ? defs.semanticProblems(node, e, graph) : ['source node does not exist'];
          if (node && !Number.isInteger(e?.expected_version)) problems.push('expected_version is required');
          if (problems.length) note(kind, i, e, problems);
        });
        continue;
      }
      if (kind === 'time_point') {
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
          if (problems.length) note(kind, i, e, problems);
        });
        continue;
      }
      if (!defs.kinds[kind]) { entries.forEach((e, i) => note(kind, i, e, [`unknown kind ${kind}`])); continue; }
      if (typeof defs.checkEntry !== 'function' || typeof defs.validateNode !== 'function') continue;   // Story Atom no longer exports its pre-checks: it keeps misfits as notes itself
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
          if (!current) {
            graph.nodes.set(id, { id, kind, name: e.name, time_points: arr(tps), version: 1 });   // visible to later entries by name (it is sent either way)
            graph.parents.set(id, bornFrom);
          }
        }
        if (problems.length) note(kind, i, e, problems);
      });
    } catch (error) {
      note(kind, -1, null, ['advisory check failed: ' + String(error?.message ?? error).slice(0, 120)]);
    }
  }
  return { forms: kept, skipped: [], reasons: {}, advisory, advisory_reasons };
}
/** A reason without its ids, so the same reason groups together. */
export const reasonKey = r => String(r).replace(/\b(?:time_point|character|location|prop|wardrobe|dialogue|action)[a-z0-9_]*\b/g, '<id>').replace(/"[^"]*"/g, '"..."').replace(/\d+/g, 'N').slice(0, 160);

// ---------------------------------------------------------------- prompt files + Tier 1 text
/**
 * Nik 2026-11-02: no code caps on a model's answer. Binding and enrichment calls carry this instruction instead: be efficient,
 * with the old cap stated as the most a call should spend. The time graph carries none.
 */
export const BINDING_ROOM = 32768;   // a binding call (whole list, bucket, reconcile, mentions, merge check)
export const MICRO_ROOM = 400;       // one two-wave micro-call (one target)
export const ENRICH_ROOM = 32768;    // one enrichment call
export const efficiencyLine = upTo => 'EFFICIENCY: Be efficient. Spend only what this answer needs: think briefly, answer only in the requested JSON with no commentary, ' +
  'keep each quote to the few words that show it and each reason to one line. This call has room for up to about ' + upTo.toLocaleString('en-US') +
  ' tokens, thinking included; most answers need far less.';
const promptCache = new Map();
/** The call type's instructions: ./prompts/<name>.md beside this module, LF line endings, trimmed, read once. No live module calls this today; the legacy prompt tree is archived under docs/legacy-pregraph/skill/prompts/. */
export function loadPrompt(name) {
  if (!promptCache.has(name)) promptCache.set(name, readFileSync(new URL(`./prompts/${name}.md`, import.meta.url), 'utf8').replace(/\r\n/g, '\n').trim());
  return promptCache.get(name);
}
/** Tier 1 system text: schema block first, then the instructions, then the answer form rendered from the enforced JSON schema. Pure. */
export function tier1Text({ schema, prompt, format }) {
  return [schema, prompt, format ? 'ANSWER FORM (one JSON object, enforced by the API): ' + renderShape(format) : null].filter(Boolean).join('\n\n');
}

// ---------------------------------------------------------------- identity rule (a persona is never born from a differently named persona)
// Guidance, not a drop: when two differently named personas were grouped, no identity link is written and BOTH nodes get a
// text line in notes (identityNote) so the grouping is not lost.
export const IDENTITY_REASON = 'identity link between differently named personas';
/** The notes line for a grouping that was kept distinct: `<label> grouped with <name> (<id>); kept distinct: differently named persona`. */
export const identityNote = (label, name, id) => `${label} grouped with ${name}${id ? ` (${id})` : ''}; kept distinct: differently named persona`;
const TITLES = new Set(['mr', 'mrs', 'ms', 'miss', 'dr', 'doctor', 'officer', 'detective', 'det', 'sgt', 'sergeant', 'captain', 'capt', 'lt', 'lieutenant', 'agent',
  'professor', 'prof', 'sir', 'madam', 'lady', 'lord', 'aunt', 'uncle', 'father', 'mother',
  // directive 53: forms of address and ranks that come before a personal name (Master Min, Madame Chou, Merchant Min Zhu, Commander Zhao)
  'master', 'madame', 'mistress', 'merchant', 'commander', 'marshal', 'general', 'magistrate', 'lady', 'elder', 'sister', 'brother', 'auntie']);
// directive 53: a bare pronoun is a mention, not a personal name: it may join the named person the evidence shows (never a persona conflict)
export const PRONOUNS = new Set(['he', 'him', 'his', 'himself', 'she', 'her', 'hers', 'herself', 'they', 'them', 'their', 'theirs', 'themselves', 'i', 'me', 'my', 'mine', 'myself',
  'you', 'your', 'yours', 'yourself', 'we', 'us', 'our', 'ours', 'it', 'its', 'one', 'someone', 'somebody', 'anyone', 'everyone', 'nobody', 'who']);
const ARTICLES = new Set(['a', 'an', 'the', 'his', 'her', 'their', 'my', 'your', 'our', 'its']);
const GENERIC = new Set(['man', 'woman', 'men', 'women', 'older', 'old', 'young', 'younger', 'elderly', 'girl', 'boy', 'guy', 'lady', 'kid', 'child', 'person', 'someone',
  'stranger', 'figure', 'voice', 'cop', 'officer', 'bartender', 'waitress', 'waiter', 'customer', 'driver', 'nurse', 'doctor', 'regular', 'regulars', 'patron', 'clerk',
  'guard', 'crowd', 'people', 'wife', 'husband', 'mom', 'dad', 'friend', 'neighbor', 'neighbour', 'tall', 'short', 'blonde', 'brunette', 'masked', 'hooded', 'female',
  'male', 'small', 'big', 'other', 'second', 'first', 'two', 'three']);
const words = s => s.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
// Nik (2026-10-24, pronouns vs names): a pronoun or a vague person mention (he, they, the man, a woman, someone, an older man) is a
// MENTION on its time point, never a cast name. A short role (the bartender, his girlfriend) is still cast.
const MENTION_DETS = new Set(['a', 'an', 'the', 'this', 'that', 'these', 'those', 'some', 'another', 'one', 'every', 'each', 'all', 'any', 'his', 'her', 'their', 'my',
  'your', 'our', 'its', 'no', 'other']);
const PERSON_HEADS = new Set(['man', 'woman', 'men', 'women', 'boy', 'boys', 'girl', 'girls', 'guy', 'guys', 'kid', 'kids', 'child', 'children', 'person', 'persons', 'people',
  'someone', 'somebody', 'anyone', 'anybody', 'everyone', 'everybody', 'nobody', 'stranger', 'strangers', 'figure', 'figures', 'voice', 'voices', 'lady', 'ladies',
  'gentleman', 'gentlemen', 'other', 'others', 'one', 'individual', 'fellow']);
const PERSON_ADJ = new Set(['old', 'older', 'young', 'younger', 'elderly', 'tall', 'short', 'small', 'big', 'second', 'first', 'two', 'three', 'masked', 'hooded', 'blonde',
  'brunette', 'female', 'male', 'mysterious', 'unknown', 'strange', 'same', 'new', 'little', 'middle', 'aged']);
/** True when a cast name is a pronoun or a vague person mention, not a proper name or a role. */
export function castMention(name) {
  const w = words(String(name ?? '').normalize('NFKC').trim().toLowerCase());
  if (!w.length) return false;
  if (w.every(t => PRONOUNS.has(t))) return true;
  const rest = MENTION_DETS.has(w[0]) ? w.slice(1) : w;
  if (!rest.length) return true;
  return PERSON_HEADS.has(rest[rest.length - 1]) && rest.slice(0, -1).every(t => PERSON_ADJ.has(t) || PERSON_HEADS.has(t));
}
/** {descriptor, tokens}: descriptor = a role/description ("older woman", "the bartender"), not a personal name; tokens = the name words without titles. */
export function personalName(name) {
  const norm = String(name ?? '').normalize('NFKC').trim().toLowerCase().replace(/\([^)]*\)/g, ' ');
  const possMatch = norm.match(/^(.+?)[’']s\s+(.+)$/);
  if (possMatch) {
    const possessor = words(possMatch[1]).filter(t => !ARTICLES.has(t) && !TITLES.has(t));
    const head = words(possMatch[2]).filter(t => !ARTICLES.has(t));
    if (head.length && head.every(t => GENERIC.has(t) || TITLES.has(t))) {
      return { descriptor: true, tokens: head, possessor };
    }
  }
  const base = norm.replace(/['’]s\b/g, '');
  const raw = words(base);
  let tokens = raw.filter(t => !ARTICLES.has(t));
  while (tokens.length && TITLES.has(tokens[0])) tokens = tokens.slice(1);   // leading titles; a lone title leaves nothing
  const descriptor = ['a', 'an', 'the', 'his', 'her', 'their', 'some'].includes(raw[0]) || !tokens.length || tokens.every(t => GENERIC.has(t)) || (raw.length > 0 && raw.every(t => PRONOUNS.has(t)));
  return { descriptor, tokens };
}
const tokenMatch = (a, b, loose) => a === b || (loose && Math.min(a.length, b.length) >= 2 && (a.startsWith(b) || b.startsWith(a) || a.endsWith(b) || b.endsWith(a)));
/** True when two names are different personas (so neither may descend from, or be an age variant of, the other). */
export function identityConflict(nameA, nameB) {
  const a = personalName(nameA), b = personalName(nameB);
  if (a.possessor?.length && !b.descriptor && a.possessor.every(t => b.tokens.some(u => tokenMatch(t, u, a.possessor.length === 1)))) return true;
  if (b.possessor?.length && !a.descriptor && b.possessor.every(t => a.tokens.some(u => tokenMatch(t, u, b.possessor.length === 1)))) return true;
  if (a.descriptor || b.descriptor) return false;
  const [s, l] = a.tokens.length <= b.tokens.length ? [a.tokens, b.tokens] : [b.tokens, a.tokens];
  return !s.every(t => l.some(u => tokenMatch(t, u, s.length === 1)));
}

// ---------------------------------------------------------------- repair in code, before prevalidate
// Repairs CONVERT shape (a name into an id, a string into a list, a number into range); they never delete content. Whatever
// does not fit a field (unknown field, value outside an enum, a reference that resolves to nothing, an unsupported relation,
// an unknown time point, a differently named persona) is sent as plain text in the node's `notes` field, one line each.
export const NOTES = 'notes';
const normEnum = v => String(v).trim().toLowerCase().replace(/[\s-]+/g, '_');
const asText = v => Array.isArray(v) ? v.map(x => typeof x === 'object' && x ? asText(x) : String(x)).join('; ')
  : v && typeof v === 'object' ? Object.entries(v).map(([k, x]) => `${k}: ${typeof x === 'object' && x ? asText(x) : x}`).join('; ') : String(v);
const hasValue = v => !(v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length));
const joinNotes = (a, b) => [a, b].filter(x => typeof x === 'string' && x).join('\n');

/**
 * Repairs in code what can be repaired before prevalidate; never mutates the input and never drops content. read =
 * story_atom_graph structuredContent. opts.label names the stage in identity lines ('Binding', 'Graph Note').
 * Returns {forms, repairs: {reason: count}, identity: [{kind, node?, name?, parent, parent_name, reason}], deferred: [{node, line}],
 * unattached: [{kind, ...}], notes_written}. `deferred` = notes for nodes that have no entry in these forms (send them after, in
 * their own change, with a fresh version: sendDeferredNotes). `unattached` = text that has no node to ride on (a time point has
 * no notes field); it is returned for the record, never lost silently.
 */
export function repairForms(defs, read, forms, { label = 'Write' } = {}) {
  const graph = saGraph(read), repairs = {}, identity = [], out = {}, deferred = [], unattached = [];
  let notesWritten = 0;
  const bump = r => { repairs[r] = (repairs[r] ?? 0) + 1; };
  const existing = [...graph.nodes.values()];
  const created = [];   // {kind, name, entry} written earlier in these forms
  const sameName = (list, name) => list.filter(n => nameKey(n.name) === nameKey(name));
  const enumFix = (f, v) => {
    if (f.type !== 'enum' || typeof v !== 'string' || f.enum.includes(v)) return { ok: true, v };
    const hit = f.enum.find(x => normEnum(x) === normEnum(v));
    return hit !== undefined ? { ok: true, v: hit } : { ok: false };
  };
  // a note for a node that is not the entry being repaired: an existing node (deferred) or one created earlier in these forms (its entry)
  const noteTo = (node, line) => {
    notesWritten++;
    if (node.entry) node.entry.notes = joinNotes(node.entry.notes, line);
    else deferred.push({ node: node.id, line });
  };
  // the node a value refers to, of the given kinds: an existing id, a unique existing name, or a node created earlier in these forms
  const refNode = (kinds, v) => {
    if (typeof v !== 'string' || !v.trim()) return null;
    const n = graph.nodes.get(v);
    if (n) return kinds.includes(n.kind) ? { id: n.id, kind: n.kind, name: n.name } : null;
    const hits = [...existing.filter(x => kinds.includes(x.kind)).map(x => ({ id: x.id, kind: x.kind, name: x.name })), ...created.filter(c => kinds.includes(c.kind))].filter(x => nameKey(x.name) === nameKey(v));
    return hits.length === 1 ? hits[0] : null;
  };
  const charNode = v => refNode(['characters'], v);
  const keys = Object.keys(forms ?? {}), order = [...keys.filter(k => k !== 'time_point'), ...keys.filter(k => k === 'time_point')];   // time points last: they point at nodes written in the same forms
  const done = {};
  for (const kind of order) {
    const list = forms[kind];
    if (!Array.isArray(list)) { done[kind] = list; continue; }
    if (kind === 'semantic_relation') {
      done[kind] = [];
      for (const e0 of list) {
        const src = e0 && graph.nodes.get(e0.node);
        if (!src || (e0.operation !== undefined && e0.operation !== 'add')) { done[kind].push(e0); continue; }
        const rule = defs.rules[e0.relation];
        const targetText = typeof e0.target === 'string' ? e0.target : e0.target == null ? '' : asText(e0.target);
        let tgt = graph.nodes.get(e0.target);
        if (!tgt && typeof e0.target === 'string') {
          const hit = sameName(existing.filter(n => !rule || rule.to.includes(n.kind)), e0.target);
          if (hit.length === 1) { tgt = hit[0]; bump('target resolved by name'); }
        }
        const asNote = why => { noteTo({ id: src.id }, `${e0.relation}: ${tgt ? tgt.name : targetText}`); bump(`relation sent as notes (${why})`); };
        if (!rule || !rule.from.includes(src.kind)) { asNote('relation not supported for this source kind'); continue; }
        if (!tgt) { asNote('target not found'); continue; }
        if (!rule.to.includes(tgt.kind)) { asNote('relation not supported for this target kind'); continue; }
        if (e0.relation === 'same_as' && src.kind === 'characters' && tgt.kind === 'characters' && identityConflict(src.name, tgt.name)) {
          identity.push({ kind: 'semantic_relation', node: src.id, name: String(src.name), parent: tgt.id, parent_name: tgt.name, reason: IDENTITY_REASON });
          bump(IDENTITY_REASON);
          noteTo({ id: src.id }, identityNote(label, tgt.name, tgt.id));
          noteTo({ id: tgt.id }, identityNote(label, src.name, src.id));
          continue;
        }
        const e = { ...e0, target: tgt.id };
        if (Array.isArray(e.time_points)) {
          const own = e.time_points.filter(t => src.time_points.includes(t));
          const lost = e.time_points.filter(t => !src.time_points.includes(t));
          let tps = own;
          if (!tps.length) tps = [...src.time_points];
          if (lost.length) { noteTo({ id: src.id }, `${e0.relation}: ${tgt.name} (time points not on this node: ${lost.join(', ')})`); bump('time_points not on source node sent as notes'); }
          if (tps.length !== e.time_points.length || tps.some((t, i) => t !== e.time_points[i])) { e.time_points = tps; bump('time_points fitted to source node'); }
        }
        if (!Number.isInteger(e.expected_version)) { e.expected_version = src.version; bump('expected_version filled'); }
        done[kind].push(e);
      }
      continue;
    }
    if (kind === 'time_point') {
      // A time point has no notes field: Story Atom keeps what does not fit (unknown field, value that is not an option, unknown time
      // point) as text in a notes node itself, so every field goes through exactly as written; only the case of an enum value is fitted.
      const tpf = defs.timePointFields;
      done[kind] = list.map(e0 => {
        if (!e0 || typeof e0 !== 'object') return e0;
        const e = { ...e0 };
        for (const [k, v] of Object.entries(e0)) {
          const f = tpf[k];
          if (f?.type !== 'enum') continue;
          const r = enumFix(f, v);
          if (r.ok && r.v !== v) { e[k] = r.v; bump('enum value normalised'); }
        }
        return e;
      });
      continue;
    }
    if (!defs.kinds[kind]) { done[kind] = list; continue; }
    const fields = defs.fieldsOf(kind), allowed = defs.allowedParents(kind), isChar = kind === 'characters';
    done[kind] = [];
    for (const e0 of list) {
      if (!e0 || typeof e0 !== 'object') { done[kind].push(e0); continue; }
      const e = { ...e0 }, current = e.node !== undefined ? graph.nodes.get(e.node) : null;
      const lines = [];   // notes lines of this entry
      const entryName = e.name ?? current?.name;
      const had = current ? graph.parents.get(current.id) ?? [] : [];
      // identity: a differently named persona is never linked; both nodes get a notes line
      const conflict = v => {
        if (had.includes(v)) return false;   // append-only: a parent already in the graph stays, only new links are held back
        const pn = charNode(v);
        if (!pn || !entryName || !identityConflict(entryName, pn.name)) return false;
        identity.push({ kind, ...(e.node ? { node: e.node } : {}), name: String(entryName), parent: pn.id ?? v, parent_name: pn.name, reason: IDENTITY_REASON });
        bump(IDENTITY_REASON);
        lines.push(identityNote(label, pn.name, pn.id));
        noteTo(pn.entry ? pn : { id: pn.id }, identityNote(label, entryName, current?.id));
        return true;
      };
      for (const [k, v] of Object.entries(e0)) {
        if (k === 'node' || k === 'expected_version' || k === 'replace_notes') continue;   // replace_notes: control key (notes replaced whole)
        if (k === NOTES) { if (hasValue(v)) e[k] = typeof v === 'string' ? v : asText(v); else delete e[k]; continue; }
        if (isChar && k === 'identity_of' && typeof v === 'string' && v && conflict(v)) { delete e[k]; continue; }
        const f = fields[k];
        if (!f) { delete e[k]; if (hasValue(v)) lines.push(`${k}: ${asText(v)}`); bump('unknown field sent as notes'); continue; }
        if (k === 'born_from' || k === 'time_points') continue;
        if (f.type === 'text[]' && typeof v === 'string') { e[k] = [v]; bump('field coerced to declared type'); }
        else if (f.type === 'text[]' && Array.isArray(v) && v.some(x => typeof x !== 'string')) { e[k] = v.map(x => typeof x === 'string' ? x : asText(x)); bump('field coerced to declared type'); }
        else if (f.type === 'text' && v && typeof v === 'object') { e[k] = asText(v); bump('field coerced to declared type'); }
        else if (f.type === 'text' && typeof v === 'number') { e[k] = String(v); bump('field coerced to declared type'); }
        else if (f.type === 'number') {
          let n = typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v)) ? Number(v) : v;
          if (typeof n === 'number') { if (f.min !== undefined) n = Math.max(f.min, n); if (f.max !== undefined) n = Math.min(f.max, n); }
          if (typeof n !== 'number' && hasValue(n)) { delete e[k]; lines.push(`${k}: ${asText(v)}`); bump('field value sent as notes'); }
          else if (n !== v) { e[k] = n; bump('field coerced to declared type'); }
        } else if (f.type === 'enum') {
          const r = enumFix(f, v);
          if (!r.ok) { delete e[k]; if (hasValue(v)) lines.push(`${k}: ${asText(v)}`); bump('enum value not allowed sent as notes'); } else if (r.v !== v) { e[k] = r.v; bump('enum value normalised'); }
        } else if ((f.type === 'ref' || f.type === 'ref[]') && Array.isArray(f.kinds) && hasValue(v)) {
          const one = x => refNode(f.kinds, x);
          if (f.type === 'ref' && !one(v)) { delete e[k]; lines.push(`${k}: ${asText(v)}`); bump('unresolved reference sent as notes'); }
          else if (f.type === 'ref[]' && Array.isArray(v) && v.some(x => !one(x))) {
            e[k] = v.filter(one); lines.push(`${k}: ${v.filter(x => !one(x)).map(asText).join(', ')}`); bump('unresolved reference sent as notes');
          }
        }
      }
      if (e.node !== undefined && current && !Number.isInteger(e.expected_version)) { e.expected_version = current.version; bump('expected_version filled'); }
      if (Array.isArray(e.time_points)) {
        const keep = e.time_points.filter(t => graph.timePoints.has(t)), lost = e.time_points.filter(t => !graph.timePoints.has(t));
        if (lost.length) { lines.push(`time_points: ${lost.join(', ')}`); bump('unknown time_points sent as notes'); }
        e.time_points = keep;
      }
      if (Array.isArray(e.born_from)) {
        const keep = [];
        for (const v of e.born_from) {
          let val = v;
          const n = typeof v === 'string' ? graph.nodes.get(v) : null;
          if (n) { if (!allowed.includes(n.kind)) { lines.push(`born_from: ${n.name} (${n.id})`); bump('parent of disallowed kind sent as notes'); continue; } }
          else {
            const hits = [...existing.filter(x => allowed.includes(x.kind)), ...created.filter(c => allowed.includes(c.kind))].filter(x => nameKey(x.name) === nameKey(v));
            if (hits.length !== 1) { lines.push(`born_from: ${asText(v)}`); bump('unresolvable parent sent as notes'); continue; }
            if (hits[0].id) val = hits[0].id;
            bump('parent resolved by name');
          }
          if (isChar && conflict(val)) continue;
          keep.push(val);
        }
        e.born_from = [...new Set(keep)];
      }
      if (lines.length) { notesWritten += lines.length; e[NOTES] = joinNotes(e[NOTES], lines.join('\n')); }
      if (e.node === undefined && e.name) created.push({ kind, name: e.name, entry: e });
      done[kind].push(e);
    }
  }
  for (const k of keys) out[k] = done[k];
  // notes for existing nodes that are in these forms ride on their own entry (one entry per node, one version)
  const rest = [];
  for (const d of deferred) {
    const n = graph.nodes.get(d.node), entry = n && Array.isArray(out[n.kind]) ? out[n.kind].find(x => x && x.node === n.id) : null;
    if (entry) entry[NOTES] = joinNotes(entry[NOTES], d.line); else rest.push(d);
  }
  return { forms: out, repairs, identity, deferred: rest, unattached, notes_written: notesWritten };
}

/** Notes entries (one per node, fresh versions) for deferred lines: {kind: [{node, expected_version, notes}]}. read = story_atom_graph structuredContent. */
export function deferredForms(read, deferred) {
  const graph = saGraph(read), by = new Map(), forms = {};
  for (const d of arr(deferred)) { if (!by.has(d.node)) by.set(d.node, []); by.get(d.node).push(d.line); }
  for (const [id, lines] of by) {
    const n = graph.nodes.get(id);
    if (!n) continue;
    (forms[n.kind] ||= []).push({ node: id, expected_version: n.version, [NOTES]: lines.join('\n') });
  }
  return forms;
}
/**
 * Sends deferred notes: reads the graph fresh (versions moved with the main write), one story_atom_change of notes-only
 * entries. A failure is returned, never thrown. Returns {written, rejected, lines, error?}.
 */
export async function sendDeferredNotes(client, project, deferred) {
  const lines = arr(deferred).length;
  if (!lines) return { written: 0, rejected: 0, lines: 0 };
  try {
    const g = await client.call('story_atom_graph', { project_id: project });
    const forms = deferredForms(g?.structuredContent ?? {}, deferred);
    if (!Object.keys(forms).length) return { written: 0, rejected: 0, lines, error: 'no node to attach the notes to' };
    const reply = await client.call('story_atom_change', { project_id: project, forms });
    const sc = reply?.structuredContent ?? {};
    const rejected = [...arr(sc.rejected), ...arr(sc.rejected_kinds)].length;
    return { written: Number(sc.written) || 0, rejected, lines, ...(reply?.isError ? { error: String(reply.content?.[0]?.text ?? 'refused').slice(0, 300) } : {}) };
  } catch (error) { return { written: 0, rejected: 0, lines, error: String(error?.message ?? error).slice(0, 300) }; }
}

/**
 * repairForms, then prevalidate (advisory). Nothing is skipped: forms holds every entry the model wrote (shape-converted, with
 * what did not fit as text in notes). skipped is always []; reasons counts identity groupings kept distinct (information).
 * Returns {forms, skipped: [], reasons, repairs, identity, deferred, unattached, notes_written, advisory, advisory_reasons}.
 */
export function prepareWrite(defs, read, forms, opts = {}) {
  const r = repairForms(defs, read, forms, opts), p = prevalidate(defs, read, r.forms);
  const reasons = {};
  if (r.identity.length) reasons[IDENTITY_REASON] = r.identity.length;
  return { forms: p.forms, skipped: [], reasons, repairs: r.repairs, identity: r.identity, deferred: r.deferred, unattached: r.unattached, notes_written: r.notes_written,
    advisory: p.advisory, advisory_reasons: p.advisory_reasons };
}