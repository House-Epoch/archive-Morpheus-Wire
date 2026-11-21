import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  sliceSourceToTimePoints,
  splitSourceInto25TokenSlices,
  buildStep2Pools,
  STEP1_MODEL,
  STEP1_EFFORT,
  STEP2_MODEL,
  STEP2_EFFORT,
  DEFAULT_POOL_SIZE,
  DEFAULT_MARGIN_TPS,
  MIN_MAX_TOKENS,
  freezeStep1Lexicon,
  buildStep1CacheRequest,
  buildCombinedWarmupRequest,
  buildStep2PoolRequest,
  encodePoolToSparseCarry,
  expandSparseCarryToCanonical,
  executeStep2PoolWithBisection,
  runTwoStepComprehension,
  prepareStoryComprehension,
  TWO_STEP_WIRE_FORMAT,
  isTwoStepEnabled,
  estimateTwoStep2000TpCost,
  resolveTimeAnchors,
  patchTimePoint,
  applyWorkspaceTpOverrides,
  computeTimelineCoordinates,
  projectToPresentationPlan,
  runAdvisoryChecks,
} from '../src/v2-comprehension/index.mjs';
import { validateContract, isEntityUlid } from '../src/v2-comprehension/contracts.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PORTAL_ROOT = process.env.MORPHEUS_TEST_PORTAL_ROOT || path.resolve(HERE, '..', '..', '..');
const SPIKE_DIR = path.join(
  PORTAL_ROOT,
  'domains',
  'business',
  'Projects',
  'MorpheusWire',
  'Experiments',
  '2026-11-17-tp-pool-density-spike',
);
const RUN_01_DIR = path.join(SPIKE_DIR, 'run-01');
const SOURCES_DIR = path.join(
  PORTAL_ROOT,
  'domains',
  'business',
  'Projects',
  'MorpheusWire',
  'Plans',
  'PLAN-022-Story-House-Process-And-Generation',
  'references',
  'opus-cache-spike',
  'snapshots',
  'harness',
  'sources',
);

test('1. Slicer wrapper preserves exact token-slicer.mjs boundary determinism & tp_0001..tp_NNNN parity', () => {
  const sample = [
    'INT. HALLWAY - NIGHT',
    'Lyra pressed her back against the timber frame.',
    'KIRYA: "Wait! Did you hear the shuttle thrusters outside?"',
    'Lyra said, "Keep your voice down, or Commander Alsire will notice us before dawn."',
    'They crept past the brass lantern toward the courtyard gate.',
  ].join('\n');

  const legacy = splitSourceInto25TokenSlices(sample, { slicer: 'boundary' });
  const wrapped = sliceSourceToTimePoints(sample, { sourceId: 'src_sample' });

  assert.equal(wrapped.source_sha256, legacy.source_hash);
  assert.equal(wrapped.total_tokens, legacy.total_tokens);
  assert.equal(wrapped.tp_count, legacy.slices.length);
  wrapped.slices.forEach((s, idx) => {
    assert.equal(s.tp_id, `tp_${String(idx + 1).padStart(4, '0')}`);
    assert.equal(s.text, legacy.slices[idx].text);
    assert.equal(s.token_start, legacy.slices[idx].token_start);
    assert.equal(s.token_end, legacy.slices[idx].token_end);
    assert.equal(s.char_start, legacy.slices[idx].span_start);
    assert.equal(s.char_end, legacy.slices[idx].span_end);
  });

  // Parity check against recorded tp-spike/run-01 slicer-summary.json on interknotted
  const interknottedPath = path.join(SOURCES_DIR, 'interknotted.source.json');
  const summaryPath = path.join(RUN_01_DIR, 'slicer-summary.json');
  assert.ok(fs.existsSync(interknottedPath), 'interknotted.source.json must exist');
  assert.ok(fs.existsSync(summaryPath), 'run-01/slicer-summary.json must exist');

  const srcJson = JSON.parse(fs.readFileSync(interknottedPath, 'utf8'));
  const summary = JSON.parse(fs.readFileSync(summaryPath, 'utf8'));
  const rawText = srcJson.paragraphs.map((p) => p.text).join('\n');
  const sliced = sliceSourceToTimePoints(rawText, { sourceId: 'interknotted' });

  assert.equal(sliced.source_sha256, summary.source_sha256);
  assert.equal(sliced.total_tokens, summary.total_deterministic_tokens);
  assert.equal(sliced.tp_count, summary.total_tps);
  assert.equal(sliced.slices[0].tp_id, 'tp_0001');
  assert.equal(sliced.slices[sliced.slices.length - 1].tp_id, 'tp_0541');

  const pools = buildStep2Pools(sliced.slices.slice(144, 244), { poolSize: 50, margin: 2 });
  // When pooling over full slices with targetTpIds, margins read outside target window too
  const poolsFull = buildStep2Pools(sliced.slices, {
    poolSize: 50,
    margin: 2,
    targetTpIds: sliced.slices.slice(144, 244).map((s) => s.tp_id),
  });
  assert.equal(pools.length, 2);
  assert.equal(poolsFull.length, 2);
  assert.deepEqual(poolsFull[0].coreTpRange, ['tp_0145', 'tp_0194']);
  assert.deepEqual(poolsFull[0].marginBefore, ['tp_0143', 'tp_0144']);
  assert.deepEqual(poolsFull[0].marginAfter, ['tp_0195', 'tp_0196']);
  assert.deepEqual(poolsFull[1].coreTpRange, ['tp_0195', 'tp_0244']);
});

test('2. Replays recorded tp-spike/run-01 artifacts: Step 1 Lexicon freeze, Sparse-to-Canonical expansion (-63% chars), & <$6/2000-TP cost formula', () => {
  const interknotted = JSON.parse(fs.readFileSync(path.join(SOURCES_DIR, 'interknotted.source.json'), 'utf8'));
  const sliced = sliceSourceToTimePoints(interknotted.paragraphs.map((p) => p.text).join('\n'), {
    sourceId: 'interknotted',
  });
  const sliceLookup = Object.fromEntries(sliced.slices.map((s) => [s.tp_id, s]));

  const recordedFrozen = JSON.parse(fs.readFileSync(path.join(RUN_01_DIR, 'frozen-lexicon.json'), 'utf8'));
  const analysis = JSON.parse(fs.readFileSync(path.join(RUN_01_DIR, 'analysis.json'), 'utf8'));

  // Freeze Step 1 Class Lexicon into story.class_lexicon/1 with rename-proof ent_<ulid> IDs
  const frozenBundle = freezeStep1Lexicon({
    projectId: 'proj_interknotted_v2',
    sourceId: 'interknotted',
    sourceSha256: sliced.source_sha256,
    markedText: sliced.marked_text,
    rawLexicon: {
      entities: [
        ...recordedFrozen.entities,
        // Also verify disguises/alternate personas remain distinct linked entities
        {
          id: 'ent_lyra_disguise_cadet',
          name: 'Lyra (Cadet Disguise)',
          cls: 'character',
          aliases: [{ alias: 'Cadet', scopeTpRange: ['tp_0200', 'tp_0220'] }],
          appearance: 'cropped hair under officer cap',
          first_tp: 'tp_0200',
          personaOf: 'ent_lyra',
        },
      ],
      known_facts: recordedFrozen.known_facts,
    },
    lexiconRevision: 1,
  });

  assert.equal(frozenBundle.lexicon.contract, 'story.class_lexicon/1');
  assert.ok(Object.isFrozen(frozenBundle.lexicon));
  assert.equal(frozenBundle.lexicon.entities.length, recordedFrozen.entities.length + 1);
  for (const ent of frozenBundle.lexicon.entities) {
    assert.ok(isEntityUlid(ent.entityId), `Expected ent_<ulid>, got ${ent.entityId}`);
  }
  assert.equal(frozenBundle.personaLinks.length, 1);
  assert.notEqual(
    frozenBundle.legacyIdToEntityId.ent_lyra,
    frozenBundle.legacyIdToEntityId.ent_lyra_disguise_cadet,
  );
  assert.equal(validateContract('story.class_lexicon/1', frozenBundle.lexicon).valid, true);

  // Load all 4 real Pool A outputs (100 TPs: tp_0145..tp_0244)
  const poolADir = path.join(RUN_01_DIR, 'pool-a-25tp');
  const workerDirs = fs.readdirSync(poolADir).sort();
  assert.equal(workerDirs.length, 4);

  const rawPoolAPoints = [];
  const workerOutputs = workerDirs.map((dir) => {
    const out = JSON.parse(fs.readFileSync(path.join(poolADir, dir, 'output.json'), 'utf8'));
    rawPoolAPoints.push(...out.time_points);
    return out;
  });
  assert.equal(rawPoolAPoints.length, 100);

  // Encode to Sparse Short-Key & Carry-Forward JSON and verify >60% compression parity
  const sparseEncoded = encodePoolToSparseCarry(rawPoolAPoints, {
    entityIdToShort: Object.fromEntries(
      recordedFrozen.entities.map((e, i) => [e.id, `e${i + 1}`]),
    ),
  });
  const fullChars = rawPoolAPoints.reduce((sum, p) => sum + JSON.stringify(p).length, 0);
  const sparseChars = sparseEncoded.reduce((sum, o) => sum + JSON.stringify(o).length, 0);
  const reductionPct = ((1 - sparseChars / fullChars) * 100);
  assert.ok(reductionPct >= 63.0, `Expected >=63% sparse compression, got ${reductionPct.toFixed(2)}%`);
  assert.ok(sparseChars <= analysis.json_compression_analysis.sparse_carry_json_chars_100tp);

  // Losslessly expand Sparse Short-Key & Carry-Forward back into canonical story.time_graph_batch/1 (two 50-TP pools)
  const pools50 = buildStep2Pools(sliced.slices, {
    poolSize: 50,
    margin: 2,
    targetTpIds: sliced.slices.slice(144, 244).map((s) => s.tp_id),
  });

  const expandedBatches = [
    expandSparseCarryToCanonical(
      { phase: 'time_graph', time_points: sparseEncoded.slice(0, 50), issues: workerOutputs[0].issues },
      {
        projectId: 'proj_interknotted_v2',
        sourceId: 'interknotted',
        frozenBundle,
        coreTpIds: pools50[0].coreTpIds,
        marginTpRange: pools50[0].marginTpRange,
        batchIndex: 1,
        sliceLookup,
      },
    ),
    expandSparseCarryToCanonical(
      { phase: 'time_graph', time_points: sparseEncoded.slice(50, 100), issues: workerOutputs[2].issues },
      {
        projectId: 'proj_interknotted_v2',
        sourceId: 'interknotted',
        frozenBundle,
        coreTpIds: pools50[1].coreTpIds,
        marginTpRange: pools50[1].marginTpRange,
        batchIndex: 2,
        sliceLookup,
      },
    ),
  ];

  const allExpandedTps = expandedBatches.flatMap((b) => b.batch.timePoints);
  assert.equal(allExpandedTps.length, 100);

  // Verify lossless equivalence against original Pool A records + valid @morpheus/contracts schema
  allExpandedTps.forEach((tp, idx) => {
    const orig = rawPoolAPoints[idx];
    assert.equal(tp.tp_id, orig.tp_id);
    assert.equal(tp.duration_seconds, orig.duration_s);
    assert.equal(tp.action_summary, orig.action ?? '');
    assert.equal(tp.dialogue.length, orig.dialogue.length);
    tp.dialogue.forEach((d, dIdx) => {
      assert.equal(d.text, orig.dialogue[dIdx].text);
      assert.equal(d.delivery_mode, orig.dialogue[dIdx].mode);
      assert.equal(d.utterance_boundary, orig.dialogue[dIdx].utt_b);
      assert.equal(d.speaker_turn_boundary, orig.dialogue[dIdx].turn_b);
    });
  });

  // Verify seam counter disambiguation across batch 1 vs batch 2
  assert.ok(expandedBatches[0].batch.timePoints[0].sequence_ref.startsWith('b01_'));
  assert.ok(expandedBatches[1].batch.timePoints[0].sequence_ref.startsWith('b02_'));

  // Advisory check on the expanded 100 TPs achieves 100% quoted dialogue recall with zero blocking
  const checkRes = runAdvisoryChecks({
    projectId: 'proj_interknotted_v2',
    frozenBundle,
    timePoints: allExpandedTps,
    modelNotices: expandedBatches.flatMap((b) => b.modelNotices),
    sliceLookup,
    expectedTpIds: allExpandedTps.map((t) => t.tp_id),
  });
  assert.equal(checkRes.blocking, false);
  assert.equal(checkRes.autoRetryTriggered, false);
  assert.equal(checkRes.quotedDialogueRecall, 1.0);
  // Recorded legacy output may need speaker attribution or turn-handle review.
  // These are retained advisories, never semantic rejection or paid auto-retry.
  assert.ok(checkRes.notices.every(n =>
    ['non_character_speaker_review', 'possible_fragmented_speaker_turn'].includes(n.code)
    && n.origin === 'checker' && n.blocking === false));
  assert.ok(checkRes.modelNotices.some((n) => n.origin === 'model' && n.code === 'new_entity_request'));

  // Verify exact < $6.00 / 2,000-TP cost formula parity with analysis.json
  const cost50Winner = estimateTwoStep2000TpCost({ poolSize: 50, outTokensPerTp: 105.2 });
  const cost25 = estimateTwoStep2000TpCost({ poolSize: 25, outTokensPerTp: 105.0, uncachedInputPerCall: 344 });
  const costMedium = estimateTwoStep2000TpCost({ poolSize: 50, outTokensPerTp: 291.9 });

  assert.equal(cost50Winner.totalUsd2000Tp, 5.8767);
  assert.equal(cost50Winner.under6Usd, true);
  assert.equal(cost25.under6Usd, false);
  assert.equal(costMedium.under6Usd, false);
});

test('3. Two-Step Engine: flag gating, Cache BP 1/BP 2 model+effort config, frozen-prefix invariant, & automatic binary bisection on max_tokens', async () => {
  const sample = Array.from({ length: 12 }, (_, i) =>
    `Lyra walked past corridor pillar ${i + 1} while Kirya counted the signal lanterns carefully.`
  ).join(' ');
  const slicesResult = sliceSourceToTimePoints(sample, { sourceId: 'src_bisect' });

  // Feature gate defaults to disabled when STORY_ATOM_TWO_STEP_ENABLED is false
  const disabledRes = await runTwoStepComprehension({
    projectId: 'proj_gate',
    sourceId: 'src_bisect',
    slicesResult,
    invokeStep1: () => { throw new Error('must not invoke when disabled'); },
    invokeStep2: () => { throw new Error('must not invoke when disabled'); },
    policyFlags: { STORY_ATOM_TWO_STEP_ENABLED: false },
  });
  assert.equal(disabledRes.status, 'disabled');
  assert.equal(disabledRes.enabled, false);

  // Verify request builder constraints: Step 1 medium, Step 2 low, maxTokens >= 16384
  const step1Req = buildStep1CacheRequest({
    sourceId: 'src_bisect',
    markedText: slicesResult.marked_text,
    totalTps: slicesResult.tp_count,
  });
  assert.equal(step1Req.model, STEP1_MODEL);
  assert.equal(step1Req.output_config.effort, STEP1_EFFORT);
  assert.equal(step1Req.max_tokens, MIN_MAX_TOKENS);
  assert.deepEqual(step1Req.messages[0].content[0].cache_control, { type: 'ephemeral' });

  assert.throws(() => buildStep1CacheRequest({
    sourceId: 'src_bisect',
    markedText: slicesResult.marked_text,
    totalTps: slicesResult.tp_count,
    maxTokens: 4096,
  }), /maxTokens must be >= 16384/);

  // Full orchestrated run with automatic binary bisection on max_tokens & unlisted participant
  const step2Calls = [];
  const res = await runTwoStepComprehension({
    projectId: 'proj_gate',
    sourceId: 'src_bisect',
    slicesResult,
    poolSize: DEFAULT_POOL_SIZE,
    margin: DEFAULT_MARGIN_TPS,
    policyFlags: { STORY_ATOM_TWO_STEP_ENABLED: true },
    invokeStep1: async ({ request }) => {
      assert.equal(request.output_config.effort, 'medium');
      return {
        parsed: {
          entities: [
            { slug: 'lyra', name: 'Lyra', cls: 'character', aliases: [], appearance: 'dark cloak', first_tp: 'tp_0001' },
            { slug: 'kirya', name: 'Kirya', cls: 'character', aliases: [], appearance: 'braid', first_tp: 'tp_0001' },
          ],
          known_facts: [
            { subj: 'lyra', pred: 'walks_with', obj: 'kirya', scope: 'time_local', unc: 'none', tps: ['tp_0001'] },
          ],
        },
        receipt: { usage: { input_tokens: 90, cache_creation_input_tokens: 1000, cache_read_input_tokens: 0, output_tokens: 300 } },
      };
    },
    invokeWarmup: async ({ request }) => {
      assert.equal(request.messages[0].content[1].cache_control.type, 'ephemeral');
      return { receipt: { usage: { input_tokens: 30, cache_creation_input_tokens: 300, cache_read_input_tokens: 1000, output_tokens: 19 } } };
    },
    invokeStep2: async ({ label, pool, request }) => {
      assert.equal(request.model, STEP2_MODEL);
      assert.equal(request.output_config.effort, STEP2_EFFORT);
      assert.ok(request.max_tokens >= 16384);
      step2Calls.push({ label, core: pool.coreTpIds, digest: request.combinedPrefixDigest });

      // Simulate max_tokens truncation on initial full pool, forcing deterministic bisection (-L / -R)
      if (!label.includes('-') && pool.coreTpIds.length > 1) {
        return {
          stop_reason: 'max_tokens',
          parsed: null,
          receipt: { stop_reason: 'max_tokens', usage: { input_tokens: 200, cache_read_input_tokens: 1300, output_tokens: 16384 } },
        };
      }

      // Emit sparse short-key JSON including one margin TP (must be ignored) and one unlisted participant
      const sparse = pool.coreTpIds.map((tpId, i) => ({
        tp: Number.parseInt(tpId.slice(3), 10),
        d: 3.2,
        s: 'seq_01:c',
        ...(i === 0 ? { l: null, p: ['e1', 'e2'] } : {}),
        ...(tpId === 'tp_0002' ? { dlg: [['ent_unlisted_guard', 'p', 'u_01', 'k', 'k', 'Halt!']] } : {}),
      }));
      // Inject an out-of-core margin TP at start to prove worker margin filtering
      if (pool.marginBefore.length > 0) {
        sparse.unshift({
          tp: Number.parseInt(pool.marginBefore[0].slice(3), 10),
          d: 2.5,
          s: 'seq_01:s',
          l: null,
          p: ['e1'],
        });
      }
      return {
        stop_reason: 'end_turn',
        parsed: {
          phase: 'time_graph',
          tps: sparse,
          issues: pool.coreTpIds.includes('tp_0002')
            ? [{ code: 'new_entity_request', tpIds: ['tp_0002'], message: 'A guard speaks, with no matching frozen reference.' }]
            : [],
        },
        receipt: { stop_reason: 'end_turn', usage: { input_tokens: 200, cache_read_input_tokens: 1300, output_tokens: 450 } },
      };
    },
  });

  assert.equal(res.status, 'completed');
  assert.equal(res.timePoints.length, slicesResult.tp_count);
  assert.ok(step2Calls.some((c) => c.label.endsWith('-L')) && step2Calls.some((c) => c.label.endsWith('-R')));
  // Every bisected worker reads the exact same immutable combinedPrefixDigest
  const digests = new Set(step2Calls.map((c) => c.digest));
  assert.equal(digests.size, 1);

  // Mid-fanout frozen-prefix invariant: unlisted participant emitted null + new_entity_request (origin: "model")
  const tp2 = res.timePoints.find((t) => t.tp_id === 'tp_0002');
  assert.equal(tp2.dialogue[0].speaker_entity_id, null);
  assert.ok(res.modelNotices.some((n) => n.origin === 'model' && n.code === 'new_entity_request' && n.tpIds.includes('tp_0002')));
  assert.ok(res.advisories.notices.some((n) => n.origin === 'checker' && n.code === 'new_entity_request' && n.tpIds.includes('tp_0002')));
  assert.equal(res.frozenBundle.lexicon.entities.length, 2); // Frozen lexicon NEVER mutated mid-fanout
});

test('qualified proposal sends the whole frozen source and retains private response evidence', async () => {
  const sourceText = Array.from({ length: 100 }, (_, index) =>
    `At lantern ${index + 1}, Bea checked the pier's weather log and silently waved to the person returning from the water.`,
  ).join('\n');
  const sliced = sliceSourceToTimePoints(sourceText, { sourceId: 'src_recorded' });
  const recorded = [];
  const provider = [];
  const args = {
    projectId: 'proj_recorded',
    sourceId: 'src_recorded',
    sourceText,
    policyFlags: { STORY_ATOM_TWO_STEP_ENABLED: true },
    recordAttempt: async (entry) => recorded.push(entry),
    invokeModel: async (entry) => {
      provider.push(entry);
      assert.deepEqual(recorded.find((row) =>
        row.outcome === 'started' && row.stage === entry.stage && row.label === (entry.label ?? entry.stage))?.request, entry.request);
      assert.ok(entry.request.system.includes('RESPONSE_CONTRACT'));
      assert.ok(entry.request.messages[0].content[0].text.endsWith(sliced.marked_text));
      assert.ok(!Object.hasOwn(entry.request, 'combinedPrefixDigest') && !Object.hasOwn(entry.request, 'cache_breakpoints'));
      const parsed = entry.stage === 'lexicon'
        ? { phase: 'lexicon', entities: [{ slug: 'bea', name: 'Bea', cls: 'character' }] }
        : entry.stage === 'cache_ready'
          ? { phase: 'cache_ready', ready: true }
          : {
              phase: 'time_graph',
              wire_format: TWO_STEP_WIRE_FORMAT,
              tps: entry.pool.coreTpIds.map((id) => ({
                tp: Number(id.slice(3)), d: 2.2, s: 'tp_0001/1:c', l: null, p: ['e1'],
              })),
            };
      return { parsed, raw: JSON.stringify(parsed), stop_reason: 'end_turn' };
    },
  };
  const result = await prepareStoryComprehension(args);
  assert.equal(result.status, 'completed');
  assert.equal(result.coverage.expected, sliced.tp_count);
  assert.equal(result.coverage.accepted, sliced.tp_count);
  assert.ok(result.timePoints.length > 50);
  assert.deepEqual(result.timePoints.map((tp) => tp.source_text), sliced.slices.map((tp) => tp.text));
  assert.equal(new Set(result.timePoints.map((tp) => tp.sequence_ref)).size, 1);
  assert.equal(result.totalCostUsd, null);
  assert.equal(result.usageEvidence.scope, 'unknown');
  assert.equal(result.attempts.filter((entry) => 'response' in entry).length, 0);
  const settled = recorded.filter((row) => row.outcome === 'response_recorded');
  assert.equal(settled.length, provider.length);
  assert.ok(settled.every((row) => row.responseScope === 'raw' && typeof row.response === 'string'));
  const warmupPrefix = provider.find((entry) => entry.stage === 'cache_ready').request.messages[0].content.slice(0, 2);
  const pools = provider.filter((entry) => entry.stage === 'time_graph');
  assert.ok(pools.length > 1);
  assert.equal(pools[0].pool.marginAfter.length, 3);
  assert.equal(pools[1].pool.marginBefore.length, 3);
  assert.ok(pools.every((entry) => JSON.stringify(entry.request.messages[0].content.slice(0, 2)) === JSON.stringify(warmupPrefix)));

  assert.equal(isTwoStepEnabled({ STORY_ATOM_TWO_STEP_ENABLED: 'false' }), false);
  assert.equal(isTwoStepEnabled({}, { STORY_ATOM_TWO_STEP_ENABLED: 'true' }), false);
  assert.equal((await prepareStoryComprehension({ ...args, recordAttempt: null })).status, 'unavailable');
  assert.equal((await prepareStoryComprehension({ ...args, policyFlags: { STORY_ATOM_TWO_STEP_ENABLED: 'true' } })).status, 'disabled');
  assert.equal(recorded.length, provider.length * 2);
});

test('codec preserves source lineage, time range, full dialogue spans and scoped relationships across pool boundaries', () => {
  const frozenBundle = freezeStep1Lexicon({
    projectId: 'proj_codec',
    sourceId: 'src_codec',
    sourceSha256: 'a'.repeat(64),
    markedText: '[tp_0001]\nPresent.\n[tp_0002]\nStill here.',
    rawLexicon: { entities: [{ slug: 'bea', name: 'Bea', cls: 'character' }] },
  });
  const bea = frozenBundle.lexicon.entities[0].entityId;
  const relationships = [{
    subject_entity_id: bea, predicate: 'holds', object_entity_id: null,
    temporal_scope: 'while the light is on', uncertainty: 'object unseen', evidence_tps: ['tp_0001', 'tp_0002'],
  }];
  const durations = { duration_seconds: 2.2, duration_range: [1.8, 2.7], duration_assumptions: ['pause inside the line'] };
  const canonical = ['tp_0001', 'tp_0002'].map((tp_id, index) => ({
    tp_id, ...durations, sequence_ref: 'tp_0001/1', sequence_boundary: index ? 'ends' : 'starts',
    relationships, dialogue: [{
      speaker_entity_id: bea, delivery_mode: 'physically_spoken',
      utterance_ref: 'tp_0001/3', speaker_turn_ref: 'tp_0001/2',
      utterance_boundary: index ? 'ends' : 'starts', speaker_turn_boundary: index ? 'ends' : 'starts',
      text: index ? 'Still here.' : 'Present.', tp_spans: ['tp_0001', 'tp_0002'],
    }],
  }));
  const echoed = canonical.map((point, index) => {
    const encoded = encodePoolToSparseCarry([point], frozenBundle.shortEntityMap);
    const expanded = expandSparseCarryToCanonical({ tps: encoded, wire_format: TWO_STEP_WIRE_FORMAT }, {
      projectId: 'proj_codec', sourceId: 'src_codec', frozenBundle, coreTpIds: [point.tp_id], batchIndex: 9 - index,
    });
    assert.equal(expanded.checkerNotices.length, 0);
    return expanded.batch.timePoints[0];
  });
  echoed.forEach((point, index) => {
    assert.deepEqual(point.dialogue, canonical[index].dialogue);
    assert.deepEqual(point.duration_range, durations.duration_range);
    assert.deepEqual(point.duration_assumptions, durations.duration_assumptions);
    assert.deepEqual(point.relationships, relationships);
    assert.equal(point.sequence_ref, canonical[index].sequence_ref);
  });
});

test('an invalid point and a failed sibling pool remain partial with missing coverage and raw diagnostics', async () => {
  const source = Array.from({ length: 20 }, () => 'Bea walked slowly around the pier and documented a fresh painted mark on every corner.').join(' ');
  const slicesResult = sliceSourceToTimePoints(source, { sourceId: 'src_partial' });
  const result = await runTwoStepComprehension({
    projectId: 'proj_partial', sourceId: 'src_partial', slicesResult, poolSize: 2,
    policyFlags: { STORY_ATOM_TWO_STEP_ENABLED: true },
    invokeStep1: async () => ({
      parsed: { entities: [{ slug: 'bea', cls: 'character' }] },
      receipt: { usage: { input_tokens: 100, output_tokens: 40 } },
    }),
    invokeStep2: async ({ pool }) => {
      if (pool.batchIndex === 2) throw new Error('retryable transport unavailable');
      const parsed = { tps: pool.coreTpIds.map((tpId) => ({ tp: Number(tpId.slice(3)), d: tpId === 'tp_0002' ? 0 : 1.5 })) };
      return { parsed, raw: JSON.stringify(parsed) };
    },
  });
  assert.equal(result.status, 'partial');
  assert.equal(result.timePoints[0].tp_id, 'tp_0001');
  assert.deepEqual(result.coverage.missing, ['tp_0002', 'tp_0003', 'tp_0004']);
  assert.ok(result.attempts.some((attempt) => attempt.responseScope === 'raw' && attempt.response.includes('"d":0')));
  assert.ok(result.attempts.some((attempt) => attempt.outcome === 'transport_failed'));
  assert.ok(result.advisories.notices.some((notice) => notice.code === 'invalid_duration_seconds'));
  assert.equal(result.usageEvidence.scope, 'partial');
  assert.equal(result.totalCostUsd, null);
});

test('4. Dual Time-Anchor Resolver (opus_context | supplied_audio | audio_first_tts), timeline drags, & 3 non-conflated coordinates', async () => {
  const baseTps = [
    {
      tp_id: 'tp_0001',
      ordinal: 1,
      duration_seconds: 3.1,
      duration_source: 'model_estimate',
      timeAnchorMode: 'opus_context',
      audio_anchor_asset_id: null,
      timing_group_ref: 'tg_01',
      sequence_ref: 'seq_01',
      sequence_boundary: 'starts',
      location_entity_id: null,
      present_entity_ids: [],
      mentioned_entity_ids: [],
      action_summary: 'Door opens quietly',
      dialogue: [],
    },
    {
      tp_id: 'tp_0002',
      ordinal: 2,
      duration_seconds: 5.4,
      duration_source: 'model_estimate',
      timeAnchorMode: 'opus_context',
      audio_anchor_asset_id: null,
      timing_group_ref: 'tg_01', // concurrent with tp_0001
      sequence_ref: 'seq_01',
      sequence_boundary: 'continues',
      location_entity_id: null,
      present_entity_ids: [],
      mentioned_entity_ids: [],
      action_summary: 'Lyra whispers while crossing threshold',
      dialogue: [],
    },
    {
      tp_id: 'tp_0003',
      ordinal: 3,
      duration_seconds: 2.75,
      duration_source: 'model_estimate',
      timeAnchorMode: 'opus_context',
      audio_anchor_asset_id: null,
      timing_group_ref: null,
      sequence_ref: 'seq_02',
      sequence_boundary: 'complete',
      location_entity_id: null,
      present_entity_ids: [],
      mentioned_entity_ids: [],
      action_summary: 'Flashback to harbor dock',
      dialogue: [],
    },
  ];

  // Mode A: opus_context respects fluid non-4s/8s durations & timing_group concurrency (max(3.1, 5.4) + 2.75 = 8.15s)
  const ctxResolved = await resolveTimeAnchors({ timePoints: baseTps, timeAnchorMode: 'opus_context' });
  assert.equal(ctxResolved.audioLockedBeforeVisuals, false);
  assert.equal(ctxResolved.timeline.effectivePresentationDurationSeconds, 8.15);
  assert.equal(ctxResolved.timeline.intervalValidation.valid, true);

  // Mode B: supplied_audio locks duration_seconds + audio_anchor_asset_id before visuals roll
  const supplied = await resolveTimeAnchors({
    timePoints: baseTps,
    timeAnchorMode: 'supplied_audio',
    suppliedAudioAnchors: {
      tp_0001: { assetId: 'asset_sup_01', durationSeconds: 2.4 },
      tp_0002: { assetId: 'asset_sup_02', durationSeconds: 6.15 },
      tp_0003: { assetId: 'asset_sup_03', durationSeconds: 3.3 },
    },
  });
  assert.equal(supplied.audioLockedBeforeVisuals, true);
  assert.equal(supplied.timePoints[1].duration_seconds, 6.15);
  assert.equal(supplied.timePoints[1].duration_source, 'measured_audio');
  assert.equal(supplied.timePoints[1].audio_anchor_asset_id, 'asset_sup_02');
  assert.equal(supplied.audioReferences.length, 3);

  // Mode C: audio_first_tts locks durations via Higgsfield text2speech_v2 before visuals
  const ttsResolved = await resolveTimeAnchors({
    timePoints: baseTps,
    timeAnchorMode: 'audio_first_tts',
    ttsSynthesize: async (tp) => ({
      provider: 'higgsfield',
      modelId: 'text2speech_v2',
      assetId: `tts_${tp.tp_id}`,
      durationSeconds: tp.ordinal * 1.85,
    }),
  });
  assert.equal(ttsResolved.audioLockedBeforeVisuals, true);
  assert.equal(ttsResolved.timePoints[2].duration_seconds, 5.55);
  assert.equal(ttsResolved.audioReferences[2].tts_model_id, 'text2speech_v2');

  // Dynamic timeline drag (`patchTimePoint`) + `workspace_tp_overrides` + non-conflated 3 coordinates
  const dragged = patchTimePoint({
    timePoints: ttsResolved.timePoints,
    tpId: 'tp_0002',
    patch: { duration_seconds: 7.25 },
  });
  assert.equal(dragged[1].duration_source, 'user_edit');

  const overridden = applyWorkspaceTpOverrides({
    timePoints: dragged,
    overrides: [{ tp_id: 'tp_0003', duration_seconds: 4.1 }],
  });
  assert.equal(overridden[2].duration_source, 'workspace_override');
  assert.equal(overridden[2].duration_seconds, 4.1);

  // Flashback tp_0003 happened FIRST in world chronology, stayed 3rd in source, and moved to 2nd in presentation trailer
  const coords = computeTimelineCoordinates(overridden, {
    worldOrder: ['tp_0003', 'tp_0001', 'tp_0002'],
    presentationOrder: ['tp_0001', 'tp_0003', 'tp_0002'],
  });
  const tp3Coord = coords.coordinates.find((c) => c.tp_id === 'tp_0003');
  assert.equal(tp3Coord.source.ordinal, 3);
  assert.equal(tp3Coord.world.world_index, 1);
  assert.equal(tp3Coord.presentation.presentation_index, 2);

  // Projects cleanly into validated story.presentation_plan/1
  const plan = projectToPresentationPlan({
    projectId: 'proj_anchors',
    outputWorkspaceId: 'ws_comic',
    medium: 'comic_book',
    timeAnchorMode: 'audio_first_tts',
    timePoints: overridden,
  });
  assert.equal(plan.contract, 'story.presentation_plan/1');
  assert.equal(plan.items[1].duration_seconds, 7.25);
});

test('5. Nonblocking Advisory Checker keeps origin:"checker" distinct from origin:"model" and emits actionable whereToFix/howToFix', () => {
  const validEnt = 'ent_01J00000000000000000000001';
  const frozenBundle = {
    lexicon: {
      entities: [{ entityId: validEnt }],
    },
  };
  const badTps = [
    {
      tp_id: 'tp_0001',
      ordinal: 1,
      duration_seconds: -2, // invalid non-positive
      duration_source: 'model_estimate',
      timeAnchorMode: 'supplied_audio', // missing audio_anchor_asset_id!
      audio_anchor_asset_id: null,
      timing_group_ref: null,
      sequence_ref: 'seq_01',
      sequence_boundary: 'starts',
      location_entity_id: '@wardrobe:cloak_01', // dual-index violation!
      present_entity_ids: [validEnt, 'ent_01J99999999999999999999999'], // unknown entity!
      mentioned_entity_ids: [],
      action_summary: 'Test beat',
      dialogue: [],
    },
  ];
  const modelNotices = [
    {
      contract: 'story.advisory_notice/1',
      noticeId: 'notice_model_1',
      projectId: 'proj_chk',
      origin: 'model',
      blocking: false,
      code: 'new_entity_request',
      message: 'Unlisted passerby noted.',
      tpIds: ['tp_0001'],
      whereToFix: { primaryCardId: 'tp_0001', primaryCardType: 'time_point', primaryFacet: 'present_entity_ids' },
      howToFix: 'Optionally add passerby to lexicon.',
      suggestedPatches: [{ operation: 'add', cardId: 'class_lexicon', facet: 'entities' }],
    },
  ];

  const report = runAdvisoryChecks({
    projectId: 'proj_chk',
    frozenBundle,
    timePoints: badTps,
    modelNotices,
    expectedTpIds: ['tp_0001', 'tp_0002'],
  });

  assert.equal(report.blocking, false);
  assert.equal(report.autoRetryTriggered, false);
  assert.equal(report.passedAllChecks, false);
  assert.equal(report.modelNotices.length, 1);
  assert.equal(report.modelNotices[0].origin, 'model');

  const codes = new Set(report.notices.map((n) => n.code));
  assert.ok(codes.has('invalid_duration_seconds'));
  assert.ok(codes.has('missing_audio_anchor_asset'));
  assert.ok(codes.has('dual_index_mismatch'));
  assert.ok(codes.has('unknown_reference'));
  assert.ok(codes.has('missing_time_point'));
  for (const n of report.notices) {
    assert.equal(n.origin, 'checker');
    assert.equal(n.blocking, false);
    assert.ok(n.whereToFix?.primaryCardId);
    assert.ok(n.howToFix.length > 0);
    assert.ok(n.suggestedPatches.length >= 1);
    assert.equal(validateContract('story.advisory_notice/1', n).valid, true);
  }
});
