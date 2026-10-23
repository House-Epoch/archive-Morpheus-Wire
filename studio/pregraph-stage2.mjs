// Pregraph stage 2: the fix pass over the stage-1 graph. Finds the same entity under several nodes (EVAN / EVAN (V.O.) /
// EVAN MERCER, a bar listed twice) on source evidence, merges them the way Story Atom expresses a merge (re-point every
// time point, union the kept node's time points, retire the duplicate with a replacement), and adds missed evidence.
//
// DESIGN. Never the whole script in one call. Pass A ("candidates"): one call per slice of 10 time points, which sees the
// slice's nodes, the other nodes of the same kinds, and the source around the slice (radius 250 tokens). Pass B
// ("investigate"): one call per unique candidate group, with each member's own evidence. Then the writes run sequentially
// in job order. The model's answer is trusted: no validator, no repair loop, no retry. A failed call, unparsed reply or
// rejected write is recorded and skipped; unknown stays unknown. The model caller is injected (`ask`) and the Story Atom
// caller is `client.call(tool, args)` -> {structuredContent, content, isError}.
import { encode, decode } from 'gpt-tokenizer/encoding/o200k_base';
import { countTokens, normName } from './windows.mjs';

const KINDS = ['characters', 'locations', 'props'];
const tpNum = id => parseInt(String(id).match(/(\d+)$/)?.[1] ?? '0', 10);
const sc = r => r?.structuredContent ?? {};
const errText = r => String(r?.content?.map?.(c => c?.text ?? '').join(' ') || 'refused').slice(0, 300);

/** First JSON object in a model reply (string-aware brace matching); throws when there is none. */
export function firstJson(text) {
  const s = String(text ?? '');
  for (let i = s.indexOf('{'); i >= 0; i = s.indexOf('{', i + 1)) {
    let depth = 0, inStr = false;
    for (let j = i; j < s.length; j++) {
      const c = s[j];
      if (inStr) { if (c === '\\') j++; else if (c === '"') inStr = false; continue; }
      if (c === '"') inStr = true;
      else if (c === '{') depth++;
      else if (c === '}' && --depth === 0) { try { return JSON.parse(s.slice(i, j + 1)); } catch { break; } }
    }
  }
  throw new Error('no JSON object in reply');
}

// ---------- mirror ----------

/** Reads the graph into memory: time points (window) and nodes (find). A node's tps = time points that reference it. */
export async function readMirror(client, project, tpIds) {
  const tps = new Map(), nodes = new Map();
  for (let i = 0; i < tpIds.length; i += 24) {
    const r = await client.call('story_atom_window', { project_id: project, from: tpIds[i], to: tpIds[Math.min(i + 23, tpIds.length - 1)] });
    if (r?.isError) throw new Error('story_atom_window refused: ' + errText(r));
    for (const t of sc(r).time_points ?? []) {
      tps.set(t.time_point, { time_point: t.time_point, order: t.order, text: t.text, location: t.location ?? null, cast: [...(t.cast ?? [])], props: [...(t.props ?? [])], dialogue: [...(t.dialogue ?? [])] });
    }
  }
  for (const kind of KINDS) {
    const r = await client.call('story_atom_find', { project_id: project, kind });
    if (r?.isError) throw new Error('story_atom_find refused: ' + errText(r));
    for (const n of sc(r).nodes ?? []) nodes.set(n.node, { id: n.node, kind: n.kind ?? kind, name: n.name, version: n.version, tps: new Set() });
  }
  for (const t of tps.values()) {
    for (const id of [...t.cast, ...t.props, ...(t.location ? [t.location] : [])]) nodes.get(id)?.tps.add(t.time_point);
  }
  return { tps, nodes };
}

/** Consecutive chunks of time points. */
export const stage2Jobs = (tpIds, size = 10) =>
  Array.from({ length: Math.ceil(tpIds.length / size) }, (_, index) => ({ index, tps: tpIds.slice(index * size, (index + 1) * size) }));

// ---------- radius excerpts ----------

let tokCache = { text: null, offs: null, n: 0 };
/** offs[k] = char offset where token k starts (offs[n] = text length); tokens splitting a character share its offset. */
function tokenOffsets(text) {
  if (tokCache.text === text) return tokCache;
  const toks = encode(text), offs = new Array(toks.length + 1);
  let pos = 0, i = 0;
  while (i < toks.length) {
    let j = i + 1, s = decode(toks.slice(i, j));
    while (s.includes('�') && j < toks.length) { j++; s = decode(toks.slice(i, j)); }
    for (let k = i; k < j; k++) offs[k] = Math.min(pos, text.length);
    pos += s.length; i = j;
  }
  offs[toks.length] = text.length;
  return (tokCache = { text, offs, n: toks.length });
}

/**
 * Source around the given time points: tokens [start - radius, end + radius] each, overlapping intervals unioned, decoded
 * back to exact substrings of `text`. A line `[time_point_0007]` is inserted where each time point starts inside an
 * interval; separate intervals are joined by "\n...\n". `tokens` is measured on the result.
 */
export function radiusExcerpt(text, ranges, ids, radius = 250) {
  const { offs, n } = tokenOffsets(text);
  const byId = new Map(ranges.map(r => [r.time_point, r]));
  const lower = c => { let lo = 0, hi = n; while (lo < hi) { const m = (lo + hi + 1) >> 1; if (offs[m] <= c) lo = m; else hi = m - 1; } return lo; };
  const upper = c => { let lo = 0, hi = n; while (lo < hi) { const m = (lo + hi) >> 1; if (offs[m] >= c) hi = m; else lo = m + 1; } return lo; };
  const ivs = [];
  for (const id of ids) {
    const r = byId.get(id);
    if (!r) continue;
    const a = Math.max(0, lower(r.start) - radius), b = Math.min(n, upper(r.end) + radius);
    ivs.push([offs[a], offs[b]]);
  }
  ivs.sort((x, y) => x[0] - y[0]);
  const merged = [];
  for (const iv of ivs) {
    const last = merged[merged.length - 1];
    if (last && iv[0] <= last[1]) last[1] = Math.max(last[1], iv[1]); else merged.push([...iv]);
  }
  const sorted = [...ranges].sort((x, y) => x.start - y.start);
  const parts = merged.map(([cs, ce]) => {
    let out = '', pos = cs;
    for (const r of sorted) {
      if (r.start < cs || r.start >= ce) continue;
      out += text.slice(pos, r.start) + `[${r.time_point}]\n`; pos = r.start;
    }
    return out + text.slice(pos, ce);
  });
  const out = parts.join('\n...\n');
  return { text: out, tokens: countTokens(out) };
}

// ---------- prompts ----------

export const CANDIDATES_SYSTEM = `You check a slice of a story graph against its source excerpt.
For EVERY node kind given (characters, locations, props), list groups of nodes that may be the same thing: the same person under a nickname, surname only, a name with (V.O.) / (O.S.) / (CONT'D), or a title plus name; the same place under different names; the same object. Only the same kind with the same kind. Never group on a shared role or title alone.
You may also add new evidence seen in the excerpt: entities that are missing (kind characters|locations|props, name verbatim from the excerpt, the time points it appears in) and short plain descriptions of existing nodes.
If unsure, leave it out. The excerpt marks time points as [time_point_0007].
Reply with one JSON object only: {"candidates":[{"kind":"characters","members":["id","id"],"why":"..."}],"add":[{"kind":"props","name":"...","time_points":["time_point_0007"],"description":"..."}],"describe":[{"node":"id","description":"..."}]}`;

export const INVESTIGATE_SYSTEM = `Decide from the evidence whether these nodes are truly the same one thing in the story.
Reply with one JSON object only: {"same":true|false,"keep":"<id with the fullest, most specific name>","members":["ids confirmed the same, including keep"],"evidence":["time point ids"],"reason":"one sentence"}
If the evidence does not settle it, same:false.`;

/** "tp 3-7,9" from time point ids. */
export function compactTps(ids) {
  const nums = [...new Set([...ids].map(tpNum))].sort((a, b) => a - b);
  if (!nums.length) return 'tp -';
  const parts = [];
  for (let i = 0; i < nums.length;) {
    let j = i; while (nums[j + 1] === nums[j] + 1) j++;
    parts.push(j > i ? `${nums[i]}-${nums[j]}` : `${nums[i]}`); i = j + 1;
  }
  return 'tp ' + parts.join(',');
}
const nodeLine = n => `${n.kind} | ${n.id} | ${n.name} | ${compactTps(n.tps)}`;
const words = name => new Set(normName(name).split(/[^\p{L}\p{N}]+/u).filter(w => w.length > 2));

export function candidatesPrompt(job, mirror, excerpt) {
  const jobSet = new Set(job.tps);
  const inSlice = [...mirror.nodes.values()].filter(n => [...n.tps].some(t => jobSet.has(t)));
  const kinds = [...new Set(inSlice.map(n => n.kind))];
  const sliceIds = new Set(inSlice.map(n => n.id));
  const other = [];
  for (const kind of kinds) {
    const sw = new Set(inSlice.filter(n => n.kind === kind).flatMap(n => [...words(n.name)]));
    const rest = [...mirror.nodes.values()].filter(n => n.kind === kind && !sliceIds.has(n.id));
    const shares = n => [...words(n.name)].some(w => sw.has(w));
    other.push(...[...rest.filter(shares), ...rest.filter(n => !shares(n))].slice(0, 150));
  }
  return [
    'NODES IN THIS SLICE (kind | id | name | time points)', inSlice.map(nodeLine).join('\n') || '(none)', '',
    'OTHER NODES OF THE SAME KINDS', other.map(nodeLine).join('\n') || '(none)', '',
    'TIME POINTS', job.tps.join(', '), '',
    'SOURCE (evidence)', excerpt.text,
  ].join('\n');
}

const byOrder = (set, mirror) => [...set].sort((a, b) => (mirror.tps.get(a)?.order ?? tpNum(a)) - (mirror.tps.get(b)?.order ?? tpNum(b)) || tpNum(a) - tpNum(b));
const pick4 = a => a.length <= 4 ? a : [...new Set([a[0], a[Math.floor((a.length - 1) / 3)], a[Math.floor(2 * (a.length - 1) / 3)], a[a.length - 1]])];
const MEMBER_CAP = 900;

/** Same as investigatePrompt but also reports the evidence tokens (for cost rows). */
export function investigateBuild(group, mirror, text, ranges, radius = 250) {
  let excerptTokens = 0;
  const blocks = group.members.map(id => {
    const n = mirror.nodes.get(id);
    const tps = byOrder(n.tps, mirror);
    const conn = new Set();
    for (const t of tps) {
      const row = mirror.tps.get(t);
      if (!row) continue;
      for (const o of [...(row.location ? [row.location] : []), ...row.cast, ...row.props]) if (o !== id && mirror.nodes.has(o)) conn.add(mirror.nodes.get(o).name);
    }
    // Trim to ~900 tokens by shrinking the radius locally (a size budget, not a validator-driven retry).
    let ex = null;
    for (let r = radius; r >= 0; r = r > 50 ? r - 50 : r - 25) { ex = radiusExcerpt(text, ranges, pick4(tps), r); if (ex.tokens <= MEMBER_CAP) break; }
    excerptTokens += ex?.tokens ?? 0;
    return [`MEMBER ${id} | ${n.kind} | ${n.name} | ${compactTps(n.tps)}`, `connections: ${[...conn].slice(0, 12).join('; ') || '(none)'}`, 'evidence:', ex?.text ?? ''].join('\n');
  });
  return { prompt: [`CANDIDATE GROUP (${group.kind}): ${group.why || ''}`.trim(), '', ...blocks.flatMap(b => [b, ''])].join('\n'), excerptTokens };
}
export const investigatePrompt = (group, mirror, text, ranges) => investigateBuild(group, mirror, text, ranges).prompt;

// ---------- groups and merge forms ----------

/** Proposals from all jobs -> unique groups of >=2 existing same-kind nodes (first proposing job wins). */
export function uniqueGroups(proposals, mirror) {
  const seen = new Map();
  for (const p of proposals) {
    const members = [...new Set((p.members ?? []).filter(id => mirror.nodes.get(id)?.kind === p.kind))];
    if (members.length < 2) continue;
    const key = [...members].sort().join('|');
    if (!seen.has(key)) seen.set(key, { key, job: p.job, kind: p.kind, members, why: p.why ?? '' });
  }
  return [...seen.values()];
}

const resolver = alias => id => { for (let i = 0; i < 50 && alias.has(id); i++) id = alias.get(id); return id; };

/** PURE. Story Atom forms that merge the verdict's members into one kept node; null when fewer than 2 distinct nodes remain. */
export function mergeForms(verdict, reads, mirror, alias) {
  const res = resolver(alias);
  let ids = [...new Set((verdict.members ?? []).map(res))].filter(id => reads.has(id) && !reads.get(id).retired);
  const kindOf = id => reads.get(id)?.kind ?? mirror.nodes.get(id)?.kind;
  const kind0 = kindOf(res(verdict.keep)) ?? kindOf(ids[0]);
  ids = ids.filter(id => !kind0 || !kindOf(id) || kindOf(id) === kind0);
  if (ids.length < 2) return null;
  let keep = res(verdict.keep);
  if (!ids.includes(keep)) keep = ids.reduce((b, id) => (String(reads.get(id).name).length > String(reads.get(b).name).length ? id : b));
  const dupSet = new Set(ids.filter(id => id !== keep));
  const kr = reads.get(keep), kind = kindOf(keep);
  const union = [...new Set(ids.flatMap(id => reads.get(id).time_point_ids ?? []))].sort();
  const forms = { [kind]: [{ node: keep, expected_version: kr.version, name: kr.name, time_points: union }] };
  const tpForms = [];
  for (const t of mirror.tps.values()) {
    const e = { time_point: t.time_point };
    const swap = list => [...new Set(list.map(id => (dupSet.has(id) ? keep : id)))];
    if (t.cast.some(id => dupSet.has(id))) e.cast = swap(t.cast);
    if (t.props.some(id => dupSet.has(id))) e.props = swap(t.props);
    if (t.location && dupSet.has(t.location)) e.location = keep;
    if (Object.keys(e).length > 1) tpForms.push(e);
  }
  if (tpForms.length) forms.time_point = tpForms;
  const retire = [], dups = [];
  for (const d of dupSet) {
    const own = reads.get(d).time_point_ids ?? [];
    if (!own.length) continue;
    retire.push({ node: d, expected_version: reads.get(d).version, reason: ('Same as ' + kr.name + ': ' + (verdict.reason ?? '')).slice(0, 1000), time_points: own, replacement: keep });
    dups.push(d);
  }
  if (retire.length) forms.node_retire = retire;
  return { forms, keep, dups };
}

// story_atom_change answers {written: <count>, rejected: [{kind, index, node?, time_point?, problems}], rejected_kinds}
// (live shape: no per-entry receipts). An entry is written unless it is listed as rejected.
const rejectedNodes = (receipt, kind) => new Set((receipt?.rejected ?? []).filter(r => r.kind === kind).map(r => r.node).filter(Boolean));
const kindRefused = (receipt, kind) => (receipt?.rejected_kinds ?? []).some(k => k.kind === kind);

/**
 * Folds a written merge into the mirror: each dup whose retire was not rejected becomes an alias of keep and disappears.
 * Returns the retired dups. Versions are not tracked here: every write reads its nodes first.
 */
export function applyMergeToMirror(mirror, alias, merge, receipt) {
  const refused = rejectedNodes(receipt, 'node_retire');
  const retired = kindRefused(receipt, 'node_retire') ? [] : merge.dups.filter(d => !refused.has(d));
  const keepNode = mirror.nodes.get(merge.keep);
  for (const d of retired) {
    alias.set(d, merge.keep);
    const dn = mirror.nodes.get(d);
    if (dn && keepNode) for (const t of dn.tps) keepNode.tps.add(t);
    mirror.nodes.delete(d);
    for (const t of mirror.tps.values()) {
      const swap = l => [...new Set(l.map(id => (id === d ? merge.keep : id)))];
      t.cast = swap(t.cast); t.props = swap(t.props);
      if (t.location === d) t.location = merge.keep;
    }
  }
  return retired;
}

// ---------- the run ----------

async function pool(items, n, fn, signal) {
  let i = 0;
  await Promise.all(Array.from({ length: Math.min(Math.max(1, n), items.length) }, async () => {
    while (i < items.length && !signal?.aborted) { const k = i++; await fn(items[k], k); }
  }));
}
const label = ids => (ids.length ? `tp ${Math.min(...ids.map(tpNum))}..${Math.max(...ids.map(tpNum))}` : 'tp -');
const problemsOf = receipt => [
  ...(receipt.rejected ?? []).flatMap(r => (r.problems ?? []).map(p => p.message)),
  ...(receipt.rejected_kinds ?? []).map(k => k.problem),
].filter(Boolean).map(String);

/**
 * The whole stage-2 pass. `ask({system,prompt,meta})` -> {text,input,output,reasoning,ms} or throws. Token totals are
 * input + output (output includes reasoning, as OpenAI counts it); reasoning is reported alongside.
 */
export async function runStage2({ client, project, text, ranges, ask, record = async () => {}, report = () => {}, signal, parallel = 8, jobSize = 10, radius = 250 }) {
  const t0 = Date.now();
  const rec = async row => { try { await record(row); } catch { /* cost logging never blocks the run */ } };
  const tool = async (name, args) => { try { return await client.call(name, { project_id: project, ...args }); } catch (e) { return { isError: true, content: [{ text: e.message }] }; } };
  const tpIds = ranges.map(r => r.time_point);
  const mirror = await readMirror(client, project, tpIds);
  const jobs = stage2Jobs(tpIds, jobSize);
  // Node counts per kind as Story Atom reported them before stage 2 (characters, locations, props).
  const countKinds = () => Object.fromEntries(KINDS.map(k => [k, [...mirror.nodes.values()].filter(n => n.kind === k).length]));
  const nodesBefore = countKinds();
  const alias = new Map();
  const perJob = jobs.map(j => ({ job: j.index, time_points: label(j.tps), total: 0, input: 0, output: 0, reasoning: 0 }));
  let calls = 0;
  report({ type: 'stage2', jobs: jobs.length });

  // One model call: records the cost row, tallies tokens to `job`, returns the parsed JSON or null (never retries).
  async function modelCall({ step, job, system, prompt, excerptTokens, tpLabel }) {
    calls++;
    const base = { kind: 'model', stage: 'stage2', step, project, job, time_points: tpLabel, excerpt_tokens: excerptTokens, prompt_tokens_est: countTokens(system) + countTokens(prompt) };
    let r;
    try { r = await ask({ system, prompt, meta: { step, job, project } }); } catch (e) {
      await rec({ ...base, input_tokens: 0, output_tokens: 0, reasoning_tokens: 0, total_tokens: 0, ms: 0, outcome: 'failed', reason: String(e?.message ?? e).slice(0, 300) });
      return null;
    }
    const input = r?.input ?? 0, output = r?.output ?? 0, reasoning = r?.reasoning ?? 0;
    // Output tokens already include reasoning tokens (OpenAI completion_tokens); reasoning is shown, never added twice.
    const pj = perJob[job]; pj.input += input; pj.output += output; pj.reasoning += reasoning; pj.total += input + output;
    let parsed = null, reason;
    try { parsed = firstJson(r?.text); } catch (e) { reason = e.message; }
    await rec({ ...base, input_tokens: input, output_tokens: output, reasoning_tokens: reasoning, total_tokens: input + output, ms: r?.ms ?? 0, outcome: parsed ? 'answered' : 'unparsed', ...(reason ? { reason } : {}) });
    return parsed;
  }

  // Pass A: candidates + evidence per slice.
  const answers = new Array(jobs.length).fill(null);
  await pool(jobs, parallel, async job => {
    const excerpt = radiusExcerpt(text, ranges, job.tps, radius);
    answers[job.index] = await modelCall({ step: 'candidates', job: job.index, system: CANDIDATES_SYSTEM, prompt: candidatesPrompt(job, mirror, excerpt), excerptTokens: excerpt.tokens, tpLabel: label(job.tps) });
  }, signal);
  const proposals = answers.flatMap((a, job) => (Array.isArray(a?.candidates) ? a.candidates : []).map(c => ({ job, kind: c?.kind, members: Array.isArray(c?.members) ? c.members : [], why: c?.why })));
  const groups = uniqueGroups(proposals, mirror);
  report({ type: 'stage2', jobs: jobs.length, groups: groups.length });

  // Pass B: one investigation per unique group.
  const verdicts = new Map();
  await pool(groups, parallel, async g => {
    const b = investigateBuild(g, mirror, text, ranges, radius);
    const v = await modelCall({ step: 'investigate', job: g.job, system: INVESTIGATE_SYSTEM, prompt: b.prompt, excerptTokens: b.excerptTokens, tpLabel: label(g.members.flatMap(m => [...mirror.nodes.get(m).tps])) });
    if (v && typeof v === 'object') verdicts.set(g.key, v);
  }, signal);
  const confirmed = groups.filter(g => verdicts.get(g.key)?.same === true);

  // Writes: sequential, in job order.
  const res = resolver(alias);
  const sum = { merges_written: 0, retired: 0, rejected: 0, added: 0, described: 0 };
  const merges = [];
  // New nodes written by earlier jobs (kind|normName): a later job never adds the same name again.
  const addedNames = new Set();
  let stopped = !!signal?.aborted;
  for (const job of jobs) {
    if (signal?.aborted) { stopped = true; break; }
    let merged = 0, added = 0, described = 0;
    for (const g of confirmed.filter(x => x.job === job.index)) {
      if (signal?.aborted) { stopped = true; break; }
      const v = verdicts.get(g.key);
      const vm = Array.isArray(v.members) ? v.members.filter(id => g.members.includes(id)) : [];
      const ids = [...new Set((vm.length ? vm : g.members).map(res))].filter(id => mirror.nodes.has(id));
      const reads = new Map();
      for (const id of ids) { const n = sc(await tool('story_atom_node', { node: id })).node; if (n) reads.set(id, n); }
      const m = mergeForms({ ...v, members: ids, keep: v.keep }, reads, mirror, alias);
      if (!m) continue;
      const r = await tool('story_atom_change', { forms: m.forms });
      const row = { kind: 'stage2_write', project, job: job.index, step: 'merge', kind_merged: g.kind, keep: m.keep, dups: m.dups, written: 0, rejected: 0, rejected_detail: [] };
      if (r?.isError) {
        row.rejected = Object.values(m.forms).flat().length; row.rejected_detail = [errText(r)];
      } else {
        const rc = sc(r);
        row.written = Number(rc.written) || 0;
        row.rejected = (rc.rejected ?? []).length + (rc.rejected_kinds ?? []).length;
        row.rejected_detail = problemsOf(rc).slice(0, 3);
        const gone = applyMergeToMirror(mirror, alias, m, rc);
        if (gone.length) {
          merged++; sum.merges_written++; sum.retired += gone.length;
          const dupInfo = gone.map(id => ({ id, name: reads.get(id)?.name }));
          merges.push({ kind: g.kind, keep: m.keep, keep_name: reads.get(m.keep)?.name, dups: dupInfo, reason: v.reason ?? '' });
        }
      }
      sum.rejected += row.rejected;
      await rec(row);
    }
    // Enrichment of this job: new nodes and descriptions in one call.
    const a = answers[job.index];
    if (a && !signal?.aborted) {
      const forms = {}, describeIds = new Set();
      const seenNew = new Set();
      for (const e of Array.isArray(a.add) ? a.add : []) {
        const kind = e?.kind, name = typeof e?.name === 'string' ? e.name.trim() : '';
        if (!KINDS.includes(kind) || !name) continue;
        const nn = normName(name), tps = [...new Set((e.time_points ?? []).filter(t => mirror.tps.has(t)))];
        if (!tps.length || seenNew.has(kind + '|' + nn) || addedNames.has(kind + '|' + nn)) continue;
        if ([...mirror.nodes.values()].some(n => n.kind === kind && normName(n.name) === nn)) continue;
        seenNew.add(kind + '|' + nn);
        (forms[kind] ??= []).push({ name, time_points: tps, ...(e.description ? { description: String(e.description) } : {}) });
      }
      for (const e of Array.isArray(a.describe) ? a.describe : []) {
        const id = res(e?.node), n = mirror.nodes.get(id);
        if (!n || !e?.description || describeIds.has(id)) continue;
        const cur = sc(await tool('story_atom_node', { node: id })).node;
        if (!cur || cur.retired || (cur.description ?? '').trim()) continue; // never overwrite an existing description
        describeIds.add(id);
        (forms[n.kind] ??= []).push({ node: id, expected_version: cur.version, name: cur.name, ...(cur.time_point_ids?.length ? { time_points: cur.time_point_ids } : {}), description: String(e.description) });
      }
      if (Object.keys(forms).length) {
        const r = await tool('story_atom_change', { forms });
        const row = { kind: 'stage2_write', project, job: job.index, step: 'enrich', written: 0, rejected: 0, rejected_detail: [] };
        if (r?.isError) { row.rejected = Object.values(forms).flat().length; row.rejected_detail = [errText(r)]; } else {
          const rc = sc(r);
          row.written = Number(rc.written) || 0;
          row.rejected = (rc.rejected ?? []).length + (rc.rejected_kinds ?? []).length;
          row.rejected_detail = problemsOf(rc).slice(0, 3);
          // New entries carry no node id; a rejected one is listed by kind + index. Described nodes are listed by node.
          for (const kind of KINDS) {
            if (kindRefused(rc, kind)) continue;
            const badIdx = new Set((rc.rejected ?? []).filter(r => r.kind === kind).map(r => r.index));
            const badNode = rejectedNodes(rc, kind);
            (forms[kind] ?? []).forEach((e, idx) => {
              if (badIdx.has(idx) || (e.node && badNode.has(e.node))) return;
              if (e.node) described++; else { added++; addedNames.add(kind + '|' + normName(e.name)); }
            });
          }
        }
        sum.rejected += row.rejected; sum.added += added; sum.described += described;
        await rec(row);
      }
    }
    report({ type: 'stage2_job', job: job.index, merged, added, described, tokens: perJob[job.index].total });
  }

  const totals = perJob.map(p => p.total).sort((x, y) => x - y);
  const median = totals.length ? (totals[(totals.length - 1) >> 1] + totals[totals.length >> 1]) / 2 : 0;
  const summary = {
    jobs: jobs.length, calls, groups: groups.length, confirmed: confirmed.length, ...sum,
    nodes_before: nodesBefore, nodes_after_estimate: Object.fromEntries(KINDS.map(k => [k, countKinds()[k] + [...addedNames].filter(x => x.startsWith(k + '|')).length])),
    tokens: { per_job: perJob, median, max: totals.length ? totals[totals.length - 1] : 0, total: totals.reduce((s, x) => s + x, 0) },
    wall_ms: Date.now() - t0, ...(stopped ? { stopped: true } : {}),
  };
  await rec({ kind: 'stage2_summary', project, ...summary });
  return { ...summary, merges };
}
