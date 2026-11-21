// 31-PROMPT HYBRID LENS ORCHESTRATOR (PLAN-007 Layers C, D, E / D-20261026-010..018)
// Constitutional Rules:
//   1. ZERO CODE VALIDATORS EVER (D-20261026-015 / DEC-20261026-003): Code never validates, gates, scrubs,
//      or rejects semantic output. What the prompts emit is cached into C0–C5 and stored directly.
//   2. BESPOKE "CORRECT & CREATE" PROMPTS (D-20261026-016 / DEC-20261026-004): Each prompt inspects the
//      floating 25-token slice soup in C0 (and prior waves C1–C5), merges duplicates/aliases, nests
//      sub-elements into parents, and creates/populates full semantic truth.
//   3. ONE STANDALONE PROMPT PER ITEM PER LEVEL (D-20261026-017 / DEC-20261026-005):
//      1 Stage-A slice prompt + 30 individual L1–L6 item prompts (31 standalone prompts total).
import fs from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  createInitialCacheState,
  appendWaveOutputToCache,
  buildLensMessages
} from './cache-assembly.mjs';
import {
  splitSourceInto25TokenSlices,
  segmentSourceIntoTokenSlices,
  TIME_POINT_TOKENS
} from './token-slicer.mjs';
import { addSource } from './sources.mjs';

const DEFAULT_LENSES_DIR = fileURLToPath(new URL('../../skill/prompts/lenses', import.meta.url));

export const SYSTEM_FRAMING_FILE = '_system_framing.md';
export const STAGE_A_PROMPT_FILE = '00_stage_a_extract.md';

/**
 * Strip optional reasoning tags (<think>...</think>) and markdown code fences (```json ... ```)
 * and parse the outermost JSON object emitted by the live LLM.
 */
export function extractJsonFromModelText(raw) {
  if (raw && typeof raw === 'object') return raw;
  const text = String(raw ?? '').trim();
  if (!text) throw new Error('Empty model response');
  const body = text.replace(/<think>[\s\S]*?<\/think>/gi, '').replace(/```(?:json)?/gi, '');
  const start = body.indexOf('{');
  if (start < 0) throw new Error('No JSON object found in model reply');
  let depth = 0, quoted = false, escaped = false;
  for (let i = start; i < body.length; i++) {
    const c = body[i];
    if (quoted) {
      if (escaped) escaped = false;
      else if (c === '\\') escaped = true;
      else if (c === '"') quoted = false;
      continue;
    }
    if (c === '"') quoted = true;
    else if (c === '{') depth++;
    else if (c === '}' && --depth === 0) {
      return JSON.parse(body.slice(start, i + 1));
    }
  }
  return JSON.parse(body.slice(start));
}

/**
 * Create a live OpenAI-compatible LLM invoker for `runHybridStoryAtomTreatment`.
 * Sends prefix-cached messages (`prompt_cache_key`, `response_format: { type: 'json_object' }`)
 * and records per-call token & cache metrics (`cached_tokens`, `prompt_tokens`, `completion_tokens`, `ms`).
 */
export function createLiveOpenAiInvoker({
  apiKey = process.env.OPENAI_API_KEY,
  baseUrl = (process.env.OPENAI_BASE_URL || 'https://api.openai.com/v1').replace(/\/+$/, ''),
  stageAModel = process.env.PREGRAPH_STAGE1_MODEL || 'gpt-6-luna',
  lensModel = process.env.PREGRAPH_REPAIR_MODEL || process.env.PREGRAPH_STAGE1_MODEL || 'gpt-6-luna',
  stageAEffort = process.env.PREGRAPH_STAGE1_EFFORT || 'low',
  lensEffort = 'low',
  stageAMaxTokens = null,
  lensMaxTokens = null,
  maxRetries = 5,
  onCallMetric = null
} = {}) {
  if (!apiKey) throw new Error('MISSING_OPENAI_API_KEY');
  const metrics = [];

  const invoker = async req => {
    const isStageA = req.stage === 'STAGE_A_SLICE';
    const model = (isStageA ? stageAModel : lensModel).replace(/^openai\//, '');
    const effort = isStageA ? stageAEffort : lensEffort;
    const max_completion_tokens = isStageA ? stageAMaxTokens : lensMaxTokens;

    const apiMessages = [];
    if (req.system) {
      apiMessages.push({ role: 'system', content: String(req.system) });
    }
    for (const m of req.messages || []) {
      if (Array.isArray(m.content)) {
        // Normalize content blocks to standard { type: 'text', text } for OpenAI chat/completions
        apiMessages.push({
          role: m.role,
          content: m.content.map(b => ({ type: 'text', text: String(b.text ?? '') }))
        });
      } else {
        apiMessages.push({ role: m.role, content: String(m.content ?? '') });
      }
    }

    const payload = {
      model,
      messages: apiMessages,
      response_format: { type: 'json_object' },
      ...(max_completion_tokens ? { max_completion_tokens } : {}),
      ...(effort ? { reasoning_effort: effort } : {}),
      ...(req.prompt_cache_key ? { prompt_cache_key: req.prompt_cache_key } : {})
    };

    let attempt = 0;
    const t0 = Date.now();
    for (;;) {
      attempt++;
      let res;
      try {
        res = await fetch(`${baseUrl}/chat/completions`, {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${apiKey}`,
            'Content-Type': 'application/json'
          },
          body: JSON.stringify(payload)
        });
      } catch (err) {
        if (attempt <= maxRetries) {
          await new Promise(r => setTimeout(r, 1000 * attempt));
          continue;
        }
        throw err;
      }

      const body = await res.json().catch(() => ({}));
      if ((res.status === 429 || res.status >= 500) && attempt <= maxRetries) {
        const retryAfterMs =
          Number(res.headers?.get?.('retry-after-ms')) ||
          Number(res.headers?.get?.('retry-after')) * 1000 ||
          1500 * 2 ** (attempt - 1);
        await new Promise(r => setTimeout(r, Math.min(30000, retryAfterMs)));
        continue;
      }

      if (!res.ok) {
        throw new Error(
          `LLM HTTP ${res.status} (${req.lensId || req.slice_id || 'call'}): ${String(
            body?.error?.message || JSON.stringify(body)
          ).slice(0, 300)}`
        );
      }

      const content = String(body.choices?.[0]?.message?.content ?? '').trim();
      const finishReason = body.choices?.[0]?.finish_reason || null;
      const usage = body.usage || {};

      if ((!content || finishReason === 'length') && attempt <= 2) {
        // Bump token ceiling or disable reasoning effort if budget was exhausted
        if (payload.max_completion_tokens) payload.max_completion_tokens *= 2;
        payload.reasoning_effort = 'none';
        continue;
      }

      const metric = {
        stage: isStageA ? 'STAGE_A_SLICE' : req.waveId,
        promptNumber: req.promptNumber,
        id: isStageA ? req.slice_id : req.lensId,
        item: req.item || 'time_point',
        model: body.model || model,
        ms: Date.now() - t0,
        attempts: attempt,
        finish_reason: finishReason,
        prompt_cache_key: req.prompt_cache_key || null,
        prompt_tokens: usage.prompt_tokens ?? 0,
        cached_tokens: usage.prompt_tokens_details?.cached_tokens ?? 0,
        completion_tokens: usage.completion_tokens ?? 0,
        reasoning_tokens: usage.completion_tokens_details?.reasoning_tokens ?? 0,
        total_tokens: usage.total_tokens ?? 0
      };
      metrics.push(metric);
      if (typeof onCallMetric === 'function') {
        try { onCallMetric(metric); } catch {}
      }
      return extractJsonFromModelText(content);
    }
  };

  invoker.metrics = metrics;
  return invoker;
}

export const HYBRID_WAVES = Object.freeze([
  {
    waveId: 'WAVE_1_LEVEL_1_ROOT_ATOMS',
    readsPrefix: 'C0',
    writesPrefix: 'C1',
    lenses: Object.freeze([
      { promptNumber: 1, id: '4A_genre', item: 'genre', level: 1, file: '01_l1_genre.md' },
      { promptNumber: 2, id: '4B_theme', item: 'theme', level: 1, file: '02_l1_theme.md' }
    ])
  },
  {
    waveId: 'WAVE_2_LEVEL_2_AND_LEVEL_3_FOUNDATIONS_AND_WORLD',
    readsPrefix: 'C1',
    writesPrefix: 'C2',
    lenses: Object.freeze([
      // Level 2 — Story Foundations (4 standalone parallel prompts)
      { promptNumber: 3, id: '6A_1_setting', item: 'setting', level: 2, file: '03_l2_setting.md' },
      { promptNumber: 4, id: '6A_2_era', item: 'era', level: 2, file: '04_l2_era.md' },
      { promptNumber: 5, id: '6A_3_principles', item: 'principles', level: 2, file: '05_l2_principles.md' },
      { promptNumber: 6, id: '6A_4_tone', item: 'tone', level: 2, file: '06_l2_tone.md' },
      // Level 3 — World and Events (6 standalone parallel prompts)
      { promptNumber: 7, id: '6B_1_world', item: 'world', level: 3, file: '07_l3_world.md' },
      { promptNumber: 8, id: '6B_2_culture', item: 'culture', level: 3, file: '08_l3_culture.md' },
      { promptNumber: 9, id: '6B_3_existence', item: 'existence', level: 3, file: '09_l3_existence.md' },
      { promptNumber: 10, id: '6B_4_advancements', item: 'advancements', level: 3, file: '10_l3_advancements.md' },
      { promptNumber: 11, id: '6B_5_events', item: 'events', level: 3, file: '11_l3_events.md' },
      { promptNumber: 12, id: '6B_6_ambience', item: 'ambience', level: 3, file: '12_l3_ambience.md' }
    ])
  },
  {
    waveId: 'WAVE_3_LEVEL_4_ENTITY_RECONCILIATION',
    readsPrefix: 'C2',
    writesPrefix: 'C3',
    lenses: Object.freeze([
      // Level 4 — Entity Reconciliation (3 standalone parallel Correct & Create prompts)
      { promptNumber: 13, id: '8A_characters', item: 'characters', level: 4, file: '13_l4_characters.md' },
      { promptNumber: 14, id: '8B_locations', item: 'locations', level: 4, file: '14_l4_locations.md' },
      { promptNumber: 15, id: '8C_props', item: 'props', level: 4, file: '15_l4_props.md' }
    ])
  },
  {
    waveId: 'WAVE_4_FACTIONS_NARRATIVES_AND_WARDROBE',
    readsPrefix: 'C3',
    writesPrefix: 'C4',
    lenses: Object.freeze([
      // 3 standalone parallel prompts over C3
      { promptNumber: 16, id: '10A_factions', item: 'factions', level: 4, file: '16_l4_factions.md' },
      { promptNumber: 17, id: '10B_narratives', item: 'narratives', level: 4, file: '17_l4_narratives.md' },
      { promptNumber: 18, id: '10C_wardrobe', item: 'wardrobe', level: 5, file: '18_l5_wardrobe.md' }
    ])
  },
  {
    waveId: 'WAVE_5_LEVEL_5_NARRATIVE_DEVELOPMENT',
    readsPrefix: 'C4',
    writesPrefix: 'C5',
    lenses: Object.freeze([
      // Level 5 — All 6 remaining items as standalone parallel prompts
      { promptNumber: 19, id: '12A_goals', item: 'goals', level: 5, file: '19_l5_goals.md' },
      { promptNumber: 20, id: '12B_conflicts', item: 'conflicts', level: 5, file: '20_l5_conflicts.md' },
      { promptNumber: 21, id: '12C_arcs', item: 'arcs', level: 5, file: '21_l5_arcs.md' },
      { promptNumber: 22, id: '12D_plot', item: 'plot', level: 5, file: '22_l5_plot.md' },
      { promptNumber: 23, id: '12E_perspective', item: 'perspective', level: 5, file: '23_l5_perspective.md' },
      { promptNumber: 24, id: '12F_relationships', item: 'relationships', level: 5, file: '24_l5_relationships.md' }
    ])
  },
  {
    waveId: 'WAVE_6_LEVEL_6_EXPRESSION',
    readsPrefix: 'C5',
    writesPrefix: 'C6_FINAL',
    lenses: Object.freeze([
      // Level 6 — All 6 expression items as standalone parallel prompts
      { promptNumber: 25, id: '14A_color', item: 'color', level: 6, file: '25_l6_color.md' },
      { promptNumber: 26, id: '14B_media_style', item: 'media_style', level: 6, file: '26_l6_media_style.md' },
      { promptNumber: 27, id: '14C_sound', item: 'sound', level: 6, file: '27_l6_sound.md' },
      { promptNumber: 28, id: '14D_progression', item: 'progression', level: 6, file: '28_l6_progression.md' },
      { promptNumber: 29, id: '14E_movement', item: 'movement', level: 6, file: '29_l6_movement.md' },
      { promptNumber: 30, id: '14F_dialogue', item: 'dialogue', level: 6, file: '30_l6_dialogue.md' }
    ])
  }
]);

export const ALL_STANDALONE_LENSES = Object.freeze(HYBRID_WAVES.flatMap(w => w.lenses));

/**
 * Load all 31 standalone prompt files + universal system framing from disk.
 */
export function loadLensPromptsSync(promptsDir = DEFAULT_LENSES_DIR) {
  const systemFraming = readFileSync(path.join(promptsDir, SYSTEM_FRAMING_FILE), 'utf8').trim();
  const stageAExtract = readFileSync(path.join(promptsDir, STAGE_A_PROMPT_FILE), 'utf8').trim();
  const lenses = {};
  for (const lens of ALL_STANDALONE_LENSES) {
    lenses[lens.id] = readFileSync(path.join(promptsDir, lens.file), 'utf8').trim();
  }
  return { systemFraming, stageAExtract, lenses };
}

/**
 * Run Prompt 0 (Stage A Per-25-Token-Slice Time-Graph Extraction) in parallel across all slices.
 */
export async function runStageATimeGraphFanout({
  slices,
  llmCall,
  promptsDir = DEFAULT_LENSES_DIR,
  parallel = 8
}) {
  const stageAPrompt = await fs.readFile(path.join(promptsDir, STAGE_A_PROMPT_FILE), 'utf8');
  const limit = parallel > 0 ? Math.min(parallel, slices.length) : slices.length;
  const results = new Array(slices.length);
  let cursor = 0;

  const runSlice = async idx => {
    const slice = slices[idx];
    const raw = await llmCall({
      stage: 'STAGE_A_SLICE',
      promptNumber: 0,
      slice_id: slice.id,
      sequence: slice.sequence,
      slice,
      system: stageAPrompt,
      messages: [
        {
          role: 'user',
          content: [
            {
              type: 'text',
              text: `[${slice.id}] (sequence=${slice.sequence}, tokens=${slice.token_count})\n${slice.text}`
            }
          ]
        }
      ]
    });
    let parsed = raw;
    if (typeof raw === 'string') {
      try {
        parsed = JSON.parse(raw);
      } catch {
        parsed = { time_point: { id: slice.id, sequence: slice.sequence, text: slice.text }, raw_output: raw };
      }
    }
    results[idx] = parsed;
  };

  await Promise.all(
    Array.from({ length: limit }, async () => {
      while (cursor < slices.length) {
        const idx = cursor++;
        await runSlice(idx);
      }
    })
  );

  return results;
}

/**
 * Persist natural semantic output from a standalone lens directly into the store without any mechanical code validation.
 * Whatever the prompt emits is stored directly as canonical story truth.
 */
export async function persistNaturalItemOutput(store, project_id, lensMeta, parsedOutput) {
  if (!store || !project_id || !parsedOutput || typeof parsedOutput !== 'object') {
    return { storedNodes: [], storedEdges: [] };
  }

  const storedNodes = [];
  const storedEdges = [];

  const rawCandidate = parsedOutput[lensMeta.item] ?? parsedOutput.nodes;
  const candidateList = Array.isArray(rawCandidate)
    ? rawCandidate
    : rawCandidate && typeof rawCandidate === 'object'
      ? [rawCandidate]
      : [];

  for (let i = 0; i < candidateList.length; i++) {
    const rawNode = candidateList[i];
    if (!rawNode || typeof rawNode !== 'object') continue;

    const id = String(rawNode.id || `${lensMeta.item}_${String(i + 1).padStart(4, '0')}`);
    const kind = String(rawNode.type || rawNode.kind || lensMeta.item);
    const level = Number(rawNode.level || lensMeta.level);
    const name = String(
      rawNode.name ||
        rawNode.title ||
        rawNode.primary_genre ||
        rawNode.period_name ||
        rawNode.desired_outcome ||
        rawNode.line_text ||
        id
    );
    const description =
      rawNode.description ||
      rawNode.premise ||
      rawNode.thematic_proposition ||
      rawNode.established_reality ||
      rawNode.permanent_appearance ||
      rawNode.spine_summary ||
      rawNode.standing_statement ||
      null;

    const time_points = Array.isArray(rawNode.time_points) ? rawNode.time_points : [];
    const born_from = Array.isArray(rawNode.born_from) ? rawNode.born_from : [];

    // Store all natural semantic fields untouched
    const fields = { ...rawNode };
    const existing = await store.get('sa_nodes', { project_id, id });
    if (existing) {
      const nextVersion = (existing.version || 1) + 1;
      await store.update(
        'sa_nodes',
        { project_id, id },
        {
          kind,
          level,
          name,
          description,
          fields,
          time_points,
          version: nextVersion
        }
      );
      await store.insert('sa_node_versions', {
        project_id,
        node_id: id,
        version: nextVersion,
        data: { id, kind, level, name, description, fields, time_points, version: nextVersion },
        written_by: lensMeta.id
      });
    } else {
      await store.insert('sa_nodes', {
        project_id,
        id,
        kind,
        level,
        name,
        description,
        fields,
        time_points,
        confidence: rawNode.confidence ?? 1,
        version: 1,
        stale: false,
        stale_reason: null,
        stale_from: null,
        media: []
      });
      await store.insert('sa_node_versions', {
        project_id,
        node_id: id,
        version: 1,
        data: { id, kind, level, name, description, fields, time_points, version: 1 },
        written_by: lensMeta.id
      });
    }
    storedNodes.push(id);

    // Store natural born_from edges without mechanical DAG gate rejection
    await store.remove('sa_edges', { project_id, child_id: id });
    for (const parent_id of born_from) {
      if (!parent_id || typeof parent_id !== 'string') continue;
      const parentRow = await store.get('sa_nodes', { project_id, id: parent_id });
      await store
        .insert('sa_edges', {
          project_id,
          child_id: id,
          parent_id,
          relation: 'born_from',
          status: parentRow ? 'resolved' : 'pending',
          parent_kind: parentRow?.kind ?? null
        })
        .catch(() => {});
      storedEdges.push({ child_id: id, parent_id });
    }
  }

  return { storedNodes, storedEdges };
}

/**
 * Execute all 6 Waves (30 standalone L1–L6 item prompts) in parallel per wave,
 * passing each wave's natural semantic output directly into the next prefix (C1..C5..C6_FINAL)
 * and persisting directly into the store with zero mechanical code validators.
 */
export async function runAllHybridLensWaves({
  llmCall,
  promptsDir = DEFAULT_LENSES_DIR,
  cacheState,
  store = null,
  project_id = 'project_0001'
}) {
  const systemFraming = await fs.readFile(path.join(promptsDir, SYSTEM_FRAMING_FILE), 'utf8');
  const waveSummaries = [];

  for (const wave of HYBRID_WAVES) {
    const waveOutputs = {};
    const promptCacheKeysUsed = [];
    const storedByLens = {};

    await Promise.all(
      wave.lenses.map(async lens => {
        const lensPrompt = await fs.readFile(path.join(promptsDir, lens.file), 'utf8');
        const payload = buildLensMessages(cacheState, wave.readsPrefix, systemFraming, lensPrompt);
        promptCacheKeysUsed.push(payload.prompt_cache_key);

        const rawOutput = await llmCall({
          ...payload,
          waveId: wave.waveId,
          lensId: lens.id,
          promptNumber: lens.promptNumber,
          item: lens.item,
          level: lens.level
        });

        let parsed = rawOutput;
        if (typeof rawOutput === 'string') {
          try {
            parsed = JSON.parse(rawOutput);
          } catch {
            parsed = { [lens.item]: [], raw_semantic_output: rawOutput };
          }
        }

        waveOutputs[lens.id] = parsed;
        if (store) {
          storedByLens[lens.id] = await persistNaturalItemOutput(store, project_id, lens, parsed);
        }
      })
    );

    appendWaveOutputToCache(cacheState, wave.writesPrefix, waveOutputs);
    waveSummaries.push({
      waveId: wave.waveId,
      readsPrefix: wave.readsPrefix,
      writesPrefix: wave.writesPrefix,
      lensCount: wave.lenses.length,
      promptCacheKeysUsed,
      storedByLens
    });
  }

  return {
    cacheState,
    waveSummaries
  };
}

/**
 * Complete end-to-end Hybrid Story Atom Treatment pipeline (Stage 0 -> Stage 6):
 *   1. Stage 0: Split source into calculated 25-token slices and store in sa_time_points.
 *   2. Stage A (Prompt 0): Run parallel per-slice Time-Graph extraction and freeze Prefix C0.
 *   3. Waves 1–6 (Prompts 1–30): Run 1 standalone prompt per item per level in parallel per wave,
 *      accumulating C1..C5..C6_FINAL and storing all natural L1–L6 outputs directly.
 */
export async function runHybridStoryAtomTreatment({
  store,
  project_id,
  source_text,
  source_id = null,
  llmCall = null,
  promptsDir = DEFAULT_LENSES_DIR,
  targetTokens = TIME_POINT_TOKENS,
  parallelStageA = 8
}) {
  const activeLlmCall = llmCall || createLiveOpenAiInvoker();
  let activeSourceId = source_id;
  if (store && !activeSourceId) {
    const srcRow = await addSource(store, { project_id, text: source_text });
    activeSourceId = srcRow.id;
  }

  let slices;
  if (store && activeSourceId) {
    const tpIds = await segmentSourceIntoTokenSlices(store, project_id, activeSourceId, { targetTokens });
    const rows = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
    slices = rows
      .filter(r => tpIds.includes(r.id))
      .map((r, idx) => ({
        id: r.id,
        type: 'time_point',
        level: 1,
        sequence: idx + 1,
        order: r.order,
        text: r.text,
        token_count: r.token_count ?? targetTokens,
        source_span: r.source_span,
        born_from: []
      }));
  } else {
    slices = splitSourceInto25TokenSlices(source_text, {
      targetTokens,
      source_id: activeSourceId || 'source_0001'
    }).slices;
  }

  const stage_a_extractions = await runStageATimeGraphFanout({
    slices,
    llmCall: activeLlmCall,
    promptsDir,
    parallel: parallelStageA
  });

  const cacheState = createInitialCacheState({
    project_id,
    source_text,
    slices,
    stage_a_extractions
  });

  const { waveSummaries } = await runAllHybridLensWaves({
    llmCall: activeLlmCall,
    promptsDir,
    cacheState,
    store,
    project_id
  });

  return {
    project_id,
    source_id: activeSourceId,
    slice_count: slices.length,
    slices,
    stage_a_extractions,
    cacheState,
    waveSummaries,
    callMetrics: activeLlmCall.metrics || []
  };
}
