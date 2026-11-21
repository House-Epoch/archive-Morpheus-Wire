import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  createMemoryStore,
  createProject,
  addSource,
  TIME_POINT_TOKENS,
  tokenizeSource,
  countTokensDeterministic,
  splitSourceInto25TokenSlices,
  segmentSourceIntoTokenSlices,
  PREFIX_STAGE_ORDER,
  stableStringify,
  createInitialCacheState,
  appendWaveOutputToCache,
  buildLensMessages,
  HYBRID_WAVES,
  ALL_STANDALONE_LENSES,
  loadLensPromptsSync,
  runStageATimeGraphFanout,
  persistNaturalItemOutput,
  runAllHybridLensWaves,
  runHybridStoryAtomTreatment,
} from '../../service/sa/index.mjs';

const __dirname = dirname(fileURLToPath(import.meta.url));
const LENSES_DIR = resolve(__dirname, '../../skill/prompts/lenses');

const MING_STORY_TEXT = [
  'In the seventeenth year of the Wanli Emperor, young May Lin worked before dawn inside the Lantern Alley Silk Shop in Suzhou.',
  'Rain drummed against the cedar shutters while she threaded a silver needle with crimson tribute thread beside the iron brazier.',
  'Master Shen entered the workshop carrying a lacquered chest sealed with the Imperial Eunuch Bureau crest and set it upon the cutting table.',
  '"If a single stitch strays before the barge departs at dusk, the magistrate will shutter every loom on this canal," Master Shen warned softly.',
  'May Lin bowed her head, hiding the jade hairpin her exiled brother had left beneath her workbench, and swore silently to alter the hidden hem.'
].join(' ');

test('PLAN-007 §2: All 32 standalone prompt files exist, load cleanly, and enforce 1-item-per-prompt Correct & Create architecture', () => {
  assert.equal(HYBRID_WAVES.length, 6, 'Must have exactly 6 hybrid lens waves (L1..L6)');
  assert.equal(ALL_STANDALONE_LENSES.length, 30, 'Must have exactly 30 standalone L1-L6 item lenses');

  const expectedFiles = [
    '_system_framing.md',
    '00_stage_a_extract.md',
    ...ALL_STANDALONE_LENSES.map((l) => l.file),
  ];
  assert.equal(expectedFiles.length, 32, '32 total markdown files (1 framing + Prompt 0 + Prompts 1..30)');

  for (const file of expectedFiles) {
    const fullPath = resolve(LENSES_DIR, file);
    assert.ok(existsSync(fullPath), `Missing prompt file: ${file}`);
    const content = readFileSync(fullPath, 'utf8').trim();
    assert.ok(content.length > 100, `Prompt file ${file} must be non-empty and substantive`);
  }

  const loaded = loadLensPromptsSync();
  assert.ok(loaded.systemFraming.includes('ZERO CODE VALIDATION'));
  assert.ok(loaded.stageAExtract.includes('25-token'));

  for (const lens of ALL_STANDALONE_LENSES) {
    const text = loaded.lenses[lens.id];
    assert.ok(text, `Loaded prompt missing for ${lens.id}`);
    assert.ok(
      text.includes('Prefix C') || text.includes('C0') || text.includes('born_from'),
      `Prompt ${lens.id} (${lens.file}) must include Correct & Create instructions over cached prefixes`
    );
  }
});

test('PLAN-007 §3: Deterministic 25-token slicer cuts source into ~25-token slices and persists sa_time_points', async () => {
  assert.equal(TIME_POINT_TOKENS, 25);

  const { normalized, tokens } = tokenizeSource(MING_STORY_TEXT);
  assert.ok(normalized.length > 100);
  assert.ok(tokens.length > 60, 'Ming story should have >60 tokens');
  assert.equal(countTokensDeterministic(MING_STORY_TEXT), tokens.length);

  const { slices, total_tokens } = splitSourceInto25TokenSlices(MING_STORY_TEXT, { targetTokens: 25 });
  assert.equal(total_tokens, tokens.length);
  assert.ok(slices.length >= 3, 'Should produce multiple ~25-token slices');

  // Verify verbatim reconstruction coverage and token counts
  for (let i = 0; i < slices.length - 1; i++) {
    assert.ok(
      slices[i].token_count >= 18 && slices[i].token_count <= 30,
      `Slice ${i} token_count (${slices[i].token_count}) should be near 25 tokens`
    );
    assert.ok(slices[i].text.length > 0);
  }

  const store = createMemoryStore();
  const project = await createProject(store, { owner_id: 'user_test', name: 'Ming Silk Test' });
  const srcRow = await addSource(store, { project_id: project.id, text: MING_STORY_TEXT });
  const tpIds = await segmentSourceIntoTokenSlices(store, project.id, srcRow.id, { targetTokens: 25 });

  assert.equal(tpIds.length, slices.length);
  assert.equal(tpIds[0], 'time_point_0001');
  assert.equal(tpIds[1], 'time_point_0002');

  const storedTimePoints = await store.list('sa_time_points', { project_id: project.id }, { order: 'order.asc' });
  assert.equal(storedTimePoints.length, slices.length);
  assert.equal(storedTimePoints[0].text, slices[0].text);
  assert.equal(storedTimePoints[0].token_count, slices[0].token_count);
});

test('PLAN-007 §4: Static-first prefix cache assembly (C0 -> C6_FINAL) guarantees byte-identical prefixes and shared prompt_cache_key per wave', () => {
  assert.deepEqual(PREFIX_STAGE_ORDER, ['C0', 'C1', 'C2', 'C3', 'C4', 'C5', 'C6_FINAL']);

  // Verify deterministic key ordering in stableStringify
  const a = stableStringify({ z: 1, a: { d: 4, c: 3 } });
  const b = stableStringify({ a: { c: 3, d: 4 }, z: 1 });
  assert.equal(a, b, 'stableStringify must produce byte-identical JSON regardless of key insertion order');

  const state = createInitialCacheState({
    project_id: 'project_cache_test',
    source_text: MING_STORY_TEXT,
    slices: [{ id: 'time_point_0001', sequence: 1, text: 'In the seventeenth year...' }],
    stage_a_extractions: [{ time_point_id: 'time_point_0001', characters: ['May Lin'] }],
  });

  assert.ok(state.blocks.C0, 'C0 serialized block must exist');
  assert.ok(state.keys.C0, 'C0 cache key must exist');

  // Wave 1 (Prompts 1 & 2) both read C0
  const msg1A = buildLensMessages(state, 'C0', 'SYSTEM_FRAMING_TEXT', 'PROMPT_1_GENRE');
  const msg1B = buildLensMessages(state, 'C0', 'SYSTEM_FRAMING_TEXT', 'PROMPT_2_THEME');

  assert.equal(msg1A.prompt_cache_key, msg1B.prompt_cache_key, 'All parallel lenses in Wave 1 must share the exact same C0 prompt_cache_key');
  assert.deepEqual(
    msg1A.messages[0].content.slice(0, -1),
    msg1B.messages[0].content.slice(0, -1),
    'All static prefix blocks before the final lens instruction must be byte-identical'
  );
  assert.deepEqual(msg1A.messages[0].content[0].cache_control, { type: 'ephemeral' }, 'Prefix block must carry ephemeral cache_control breakpoint');
  assert.ok(msg1A.cache_stats.cached_ratio > 0.85, `Expected cached_ratio > 0.85, got ${msg1A.cache_stats.cached_ratio}`);

  // Advance C0 -> C1 and check Wave 2 (10 parallel lenses sharing C1)
  appendWaveOutputToCache(state, 'C1', {
    '4A_genre': { genre: [{ id: 'genre_0001', name: 'Historical Court Intrigue' }] },
    '4B_theme': { theme: [{ id: 'theme_0001', controlling_idea: 'Loyalty outlasts imperial coercion' }] },
  });
  assert.ok(state.blocks.C1, 'C1 block must be populated');
  assert.ok(state.keys.C1, 'C1 cache key must be populated');

  const wave2Lenses = HYBRID_WAVES[1].lenses;
  assert.equal(wave2Lenses.length, 10, 'Wave 2 must have 10 parallel lenses (Prompts 3..12)');
  const wave2Payloads = wave2Lenses.map((l) =>
    buildLensMessages(state, 'C1', 'SYSTEM_FRAMING_TEXT', `PROMPT_${l.promptNumber}`)
  );
  const firstKey = wave2Payloads[0].prompt_cache_key;
  const firstPrefixJson = JSON.stringify(wave2Payloads[0].messages[0].content.slice(0, -1));
  for (const payload of wave2Payloads) {
    assert.equal(payload.prompt_cache_key, firstKey, 'Every parallel call in Wave 2 must share the exact C1 prompt_cache_key');
    assert.equal(
      JSON.stringify(payload.messages[0].content.slice(0, -1)),
      firstPrefixJson,
      'Every parallel call in Wave 2 must share byte-identical C0+C1 prefix blocks'
    );
  }
});

test('PLAN-007 §5-6: Full end-to-end Hybrid Story Atom Treatment pipeline (Prompt 0 + Prompts 1..30) with Correct & Create and Zero Code Validators', async () => {
  const store = createMemoryStore();
  const project = await createProject(store, { owner_id: 'user_nik', name: 'Lantern Alley Silk' });

  const stageACalls = [];
  const waveCalls = [];

  // Unified mock llmCall handling both Stage A (Prompt 0) and Waves 1..6 (Prompts 1..30)
  const llmCall = async (req) => {
    if (req.stage === 'STAGE_A_SLICE') {
      const { slice } = req;
      stageACalls.push(slice.id);
      if (slice.sequence === 1) {
        return {
          time_point_id: slice.id,
          time_of_day: 'dawn',
          characters: [{ id: 'c0_char_may_lin_1', name: 'May Lin', role: 'seamstress' }],
          locations: [{ id: 'c0_loc_shop_1', name: 'Lantern Alley Silk Shop', kind: 'building' }],
          props: [{ id: 'c0_prop_shutters', name: 'cedar shutters', note: 'misclassified architectural fixture' }],
          events: [{ id: 'c0_evt_1', summary: 'May Lin works before dawn' }],
          dialogue: [],
        };
      }
      return {
        time_point_id: slice.id,
        time_of_day: 'dawn',
        characters: [
          { id: `c0_char_girl_${slice.sequence}`, name: 'the young seamstress', role: 'alias fragment' },
          { id: `c0_char_shen_${slice.sequence}`, name: 'Master Shen', role: 'guild master' },
        ],
        locations: [{ id: `c0_loc_table_${slice.sequence}`, name: 'cutting table area', kind: 'room fragment' }],
        props: [
          { id: `c0_prop_needle_${slice.sequence}`, name: 'silver needle' },
          { id: `c0_prop_chest_${slice.sequence}`, name: 'lacquered chest' },
          { id: `c0_prop_hairpin_${slice.sequence}`, name: 'jade hairpin' },
        ],
        events: [{ id: `c0_evt_${slice.sequence}`, summary: `Slice ${slice.sequence} action fragment` }],
        dialogue: slice.text.includes('"')
          ? [{ id: `c0_dlg_${slice.sequence}`, speaker: 'unknown', line: 'If a single stitch strays...' }]
          : [],
      };
    }

    const { waveId, lensId, promptNumber, item, level, prompt_cache_key, reads_prefix } = req;
    waveCalls.push({ waveId, lensId, promptNumber, item, level, prompt_cache_key, reads_prefix });

    switch (lensId) {
      case '4A_genre':
        return {
          c0_genre_audit: { slice_drift_resolved: ['Unified domestic craft slice with imperial thriller slice'] },
          genre: [
            {
              id: 'genre_ming_craft_thriller',
              name: 'Ming Imperial Craft Thriller',
              primary_genre: 'Historical Thriller',
              sub_genre: 'Artisan Espionage',
              emergent_custom_tag: 'natural_unvalidated_field_kept_intact',
            },
          ],
        };
      case '4B_theme':
        return {
          theme: [
            {
              id: 'theme_silent_defiance',
              name: 'Silent Defiance Through Craft',
              thematic_proposition: 'Quiet artisan precision can subvert imperial tyranny.',
              born_from: ['genre_ming_craft_thriller'],
            },
          ],
        };
      case '6B_1_world':
        return {
          world: [
            {
              id: 'world_ming_empire',
              name: 'Late Ming Dynasty Canal Realm',
              born_from: ['genre_ming_craft_thriller'],
            },
          ],
        };
      case '6B_2_culture':
        return {
          culture: [
            {
              id: 'culture_suzhou_silk_guild',
              name: 'Suzhou Imperial Silk Tributary Guilds',
              born_from: ['world_ming_empire'],
            },
          ],
        };
      case '8A_characters':
        return {
          c0_character_consolidation: [
            {
              canonical_character_id: 'character_may_lin',
              replaces_c0_character_ids: ['c0_char_may_lin_1', 'c0_char_girl_2', 'c0_char_girl_3'],
              merge_reason: 'Merged named May Lin and floating seamstress pronoun references across slices',
            },
          ],
          characters: [
            {
              id: 'character_may_lin',
              name: 'May Lin',
              replaces_c0_character_ids: ['c0_char_may_lin_1', 'c0_char_girl_2'],
              nested_age_stages: [{ stage_id: 'character_may_lin_youth', age_range: '17', active_time_points: ['time_point_0001'] }],
              born_from: ['culture_suzhou_silk_guild', 'world_ming_empire'],
            },
            {
              id: 'character_master_shen',
              name: 'Master Shen',
              replaces_c0_character_ids: ['c0_char_shen_2'],
              born_from: ['culture_suzhou_silk_guild'],
            },
          ],
        };
      case '8B_locations':
        return {
          c0_location_consolidation: [
            {
              canonical_location_id: 'location_lantern_alley_workshop',
              replaces_c0_location_ids: ['c0_loc_shop_1', 'c0_loc_table_2'],
              reclassified_from_c0_prop_ids: ['c0_prop_shutters'],
            },
          ],
          locations: [
            {
              id: 'location_suzhou_canal_district',
              name: 'Suzhou Canal District',
              scale: 'macro_area',
            },
            {
              id: 'location_lantern_alley_workshop',
              name: 'Lantern Alley Silk Workshop',
              scale: 'room',
              parent_location_id: 'location_suzhou_canal_district',
              replaces_c0_location_ids: ['c0_loc_shop_1', 'c0_loc_table_2'],
              architectural_fixtures: ['cedar shutters', 'cutting table', 'iron brazier'],
              born_from: ['location_suzhou_canal_district'],
            },
          ],
        };
      case '8C_props':
        return {
          c0_prop_hygiene: {
            reclassified_to_locations: ['c0_prop_shutters'],
          },
          props: [
            {
              id: 'prop_jade_hairpin',
              name: 'Exiled Brother Jade Hairpin',
              replaces_c0_prop_ids: ['c0_prop_hairpin_3'],
              nested_states: [{ mode: 'concealed_under_workbench', time_points: ['time_point_0001'] }],
              born_from: ['character_may_lin'],
            },
          ],
        };
      case '12E_perspective':
        return {
          perspective: [
            {
              id: 'perspective_viewer_state',
              name: 'Close Third-Person Artisan Lens with 4-Mode Viewer',
              viewer: {
                entity_id: 'viewer_audience',
                mode_timeline: [
                  { time_point_id: 'time_point_0001', mode: 'Background', note: 'Establishing workshop atmosphere' },
                  { time_point_id: 'time_point_0002', mode: 'Unknowing', note: 'Sealed Imperial chest arrives before secret is known' },
                  { time_point_id: 'time_point_0003', mode: 'Knowing', note: 'Viewer sees the hidden jade hairpin Master Shen does not notice' },
                  { time_point_id: 'time_point_0004', mode: 'Subjective', note: 'Aligned with May Lin internal vow' },
                ],
              },
              born_from: ['character_may_lin'],
            },
          ],
        };
      default:
        // Return a clean canonical item array for every remaining standalone prompt
        return {
          [item]: [
            {
              id: `${item}_canonical_01`,
              name: `Canonical ${item} (Prompt ${promptNumber})`,
              prompt_number: promptNumber,
              lens_id: lensId,
              emergent_semantic_payload: { natural: true, wave: waveId },
            },
          ],
        };
    }
  };

  const treatment = await runHybridStoryAtomTreatment({
    store,
    project_id: project.id,
    source_text: MING_STORY_TEXT,
    llmCall,
  });

  // 1. Verify 25-token slicing + parallel Stage A fan-out
  assert.ok(treatment.slices.length >= 3, 'Source must be sliced into multiple 25-token time points');
  assert.equal(stageACalls.length, treatment.slices.length, 'Prompt 0 must run once per 25-token slice');

  // 2. Verify all 30 standalone L1-L6 prompts ran across 6 waves
  assert.equal(waveCalls.length, 30, 'Exactly 30 standalone L1-L6 item prompt calls must execute');
  const promptNumbersCalled = waveCalls.map((c) => c.promptNumber).sort((a, b) => a - b);
  assert.deepEqual(
    promptNumbersCalled,
    Array.from({ length: 30 }, (_, i) => i + 1),
    'Prompts 1 through 30 must all execute without bundling or skipping'
  );

  // 3. Verify every wave shared a single byte-identical prompt_cache_key across its parallel calls
  for (const summary of treatment.waveSummaries) {
    const uniqueCacheKeys = new Set(summary.promptCacheKeysUsed);
    assert.equal(
      uniqueCacheKeys.size,
      1,
      `Wave ${summary.waveId} parallel calls (${summary.lensCount}) must share a single prompt_cache_key`
    );
  }

  // 4. Verify final cache state reached C6_FINAL
  assert.ok(treatment.cacheState.blocks.C6_FINAL, 'C6_FINAL prefix block must be populated');
  assert.ok(treatment.cacheState.keys.C6_FINAL, 'C6_FINAL cache key must be populated');

  // 5. Verify zero-code-validator persistence into sa_nodes & sa_edges
  const storedNodes = await store.list('sa_nodes', { project_id: project.id });
  assert.ok(storedNodes.length >= 30, `Expected at least 30 persisted nodes in sa_nodes, found ${storedNodes.length}`);

  const mayLinNode = storedNodes.find((n) => n.id === 'character_may_lin');
  assert.ok(mayLinNode, 'Canonical merged character_may_lin must be persisted in sa_nodes');
  assert.deepEqual(mayLinNode.fields.replaces_c0_character_ids, ['c0_char_may_lin_1', 'c0_char_girl_2']);
  assert.equal(mayLinNode.fields.nested_age_stages[0].stage_id, 'character_may_lin_youth');

  const genreNode = storedNodes.find((n) => n.id === 'genre_ming_craft_thriller');
  assert.ok(genreNode, 'Genre node must be persisted');
  assert.equal(
    genreNode.fields.emergent_custom_tag,
    'natural_unvalidated_field_kept_intact',
    'Zero code validators: emergent semantic properties must be preserved verbatim without mechanical stripping'
  );

  const perspectiveNode = storedNodes.find((n) => n.id === 'perspective_viewer_state');
  assert.ok(perspectiveNode, 'Perspective node with 4-mode Viewer must be persisted');
  const modes = perspectiveNode.fields.viewer.mode_timeline.map((m) => m.mode);
  assert.deepEqual(modes, ['Background', 'Unknowing', 'Knowing', 'Subjective']);

  const storedEdges = await store.list('sa_edges', { project_id: project.id });
  assert.ok(
    storedEdges.some((e) => e.child_id === 'character_may_lin' && e.parent_id === 'culture_suzhou_silk_guild'),
    'Natural born_from lineage links must be persisted in sa_edges without code-validator rejection'
  );
});
