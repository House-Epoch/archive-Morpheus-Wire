// Slice tool for the binding calls: the model reads verbatim source by node or time point id, then answers.
// Pure ESM, no top-level side effects.
import { tieredMessages, responseFormat, cacheKey } from './schema.mjs';

export const SLICE_TOOL = {
  type: 'function',
  function: {
    name: 'read_slices',
    description: 'Read the verbatim source text of the story. Give node ids (every time point of those nodes) and/or time point ids, plus radius = how many neighbouring time points on each side (0-6, default 1). Call it as often as you need before answering.',
    parameters: {
      type: 'object',
      properties: {
        node_ids: { type: 'array', items: { type: 'string' } },
        time_points: { type: 'array', items: { type: 'string' } },
        radius: { type: 'integer' },
      },
      required: [],
      additionalProperties: false,
    },
  },
};

const MAX_RADIUS = 6;
const words = s => String(s ?? '').split(/\s+/).filter(Boolean);
const oneLine = s => String(s ?? '').replace(/\r?\n/g, ' ');

/** Verbatim lines for the requested nodes and time points, widened by radius. */
export function sliceText(g, args = {}, { maxTps = 60, maxWords = 4000 } = {}) {
  const nodeIds = Array.isArray(args?.node_ids) ? args.node_ids.map(String) : [];
  const tpIds = Array.isArray(args?.time_points) ? args.time_points.map(String) : [];
  let radius = Number.isFinite(Number(args?.radius)) ? Math.trunc(Number(args.radius)) : 1;
  radius = Math.min(MAX_RADIUS, Math.max(0, radius));
  const last = g.tps.length - 1;

  const base = [];
  const unknown = [];
  for (const id of nodeIds) {
    const n = g.nodes.get(id);
    if (n) base.push(...n.idx);
    else unknown.push(id);
  }
  for (const id of tpIds) {
    const i = g.tpIdx.get(id);
    if (i !== undefined) base.push(i);
    else unknown.push(id);
  }

  const set = new Set();
  for (const i of base) {
    for (let k = Math.max(0, i - radius); k <= Math.min(last, i + radius); k++) set.add(k);
  }
  let idx = [...set].sort((a, b) => a - b);
  let capped = false;
  if (idx.length > maxTps) { idx = idx.slice(0, maxTps); capped = true; }

  const unknownLine = unknown.length ? `unknown: ${[...new Set(unknown)].join(', ')}` : null;
  if (!idx.length) return ['no matching time points', unknownLine].filter(Boolean).join('\n');

  const out = [];
  let used = 0;
  let truncated = capped;
  let prev = null;
  for (const i of idx) {
    if (used >= maxWords) { truncated = true; break; }
    if (prev !== null && i !== prev + 1) out.push('...');
    const tp = g.tps[i];
    out.push(`[${tp.id}] ${oneLine(tp.text)}`);
    used += words(tp.text).length;
    prev = i;
  }
  if (truncated) out.push('(truncated)');
  if (unknownLine) out.push(unknownLine);
  return out.join('\n');
}

/** Full list of every node of one type, one line per node, in the order given. */
export function fullListBlock(g, nodes, { contextWords = 16, header = null } = {}) {
  const list = (nodes ?? []).map(n => (typeof n === 'string' ? g.nodes.get(n) : n)).filter(Boolean);
  const lines = [header ? String(header) : `FULL LIST (${list.length} nodes, every node of this type, never split):`];
  for (const n of list) {
    const tps = n.time_points ?? [];
    const first = tps[0] ?? '-';
    const lastTp = tps[tps.length - 1] ?? '-';
    const name = String(n.name ?? '');
    const needle = name.toLowerCase();
    const hit = needle ? tps.find(id => {
      const i = g.tpIdx.get(id);
      return i !== undefined && String(g.tps[i].text ?? '').toLowerCase().includes(needle);
    }) : undefined;
    const ctxId = hit ?? tps[0];
    const ctxText = ctxId !== undefined && g.tpIdx.has(ctxId) ? g.tps[g.tpIdx.get(ctxId)].text : '';
    const context = words(ctxText).slice(0, contextWords).join(' ');
    lines.push(`${n.id} | ${oneLine(name)} | ${tps.length} tp: ${first}..${lastTp} | "${context}"`);
  }
  return lines.join('\n');
}

const num = v => Number(v) || 0;

/**
 * Tool loop around the model client. Each round asks the model; read_slices calls are answered from the source and the
 * loop continues. On the last allowed round the model is asked without tools so it must answer.
 */
export async function toolLoop(ask, {
  callType, tier1, tier2 = '', tier3, format = null, model, effort, maxTokens, signal, config, g,
  tools = [SLICE_TOOL], maxRounds = 8, onTool = null,
}) {
  const messages = tieredMessages({ tier1, tier2, tier3 });
  const toolCalls = [];
  const usage = { input: 0, output: 0, reasoning: 0, cached: 0 };
  let text = '';
  let rounds = 0;
  let answerFormat = null;

  for (let round = 1; ; round++) {
    rounds = round;
    const lastRound = round >= maxRounds;
    // the same ask arguments as tieredCall (schema.mjs): wrapped response format, cache key, prompt
    const out = await ask({
      callType, model, system: tier1, prompt: [tier2, tier3].filter(Boolean).join('\n\n'), messages, tools: lastRound ? undefined : tools,
      responseFormat: format ? responseFormat(callType, format) : undefined, cacheKey: cacheKey(callType, tier1, tier2),
      effort, maxTokens, signal, config,
    });
    for (const k of Object.keys(usage)) usage[k] += num(out?.[k]);
    answerFormat = out?.format ?? answerFormat;

    const calls = Array.isArray(out?.calls) ? out.calls : [];
    if (!calls.length || lastRound) { text = out?.text ?? ''; break; }

    messages.push({ role: 'assistant', content: out.text ?? '', tool_calls: calls });
    for (const call of calls) {
      const name = call?.function?.name;
      let args = {};
      try {
        const parsed = JSON.parse(call?.function?.arguments || '{}');
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) args = parsed;
      } catch { args = {}; }
      let content = 'unknown tool';
      if (name === 'read_slices') content = sliceText(g, args);
      toolCalls.push({ name, args });
      onTool?.({ name, args, chars: name === 'read_slices' ? content.length : 0 });
      messages.push({ role: 'tool', tool_call_id: call.id, content });
    }
  }

  return { text, rounds, toolCalls, ...usage, format: answerFormat };
}
