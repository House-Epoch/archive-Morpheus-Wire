import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createPreGraph } from '../src/pregraph/index.js';
import { alignStoryGraph, DisjointSetCoalescence, InvariantGate } from '../src/align/index.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

// Read .env if present
let apiKey = process.env.BOUNDLESS_API_KEY;
try {
  const envContent = readFileSync(join(__dirname, '../.env'), 'utf-8');
  const match = envContent.match(/BOUNDLESS_API_KEY=([^\r\n]+)/);
  if (match) apiKey = match[1].trim();
} catch {}

const SAMPLE_SCRIPT = `
INT. PRECINCT ARCHIVE - NIGHT

Fluorescent lights hum overhead. EVAN (30s) pulls a thick yellowed folder from the shelf.
Behind him, OFFICER REED (50s) stands in the doorway.

OFFICER REED
Working late again, Evan? Some files are better left buried.

EXT. PRECINCT PARKING LOT - NIGHT

Heavy rain pounds against the asphalt. Evan rushes to his sedan, clutching the folder.
Across the street, A LIMPING MAN stands under a flickering streetlight.
The man pulls up his collar, revealing a scar matching the police profile for BILL HAMPSHIRE.
`;

test('Stage 2: Align-to-Source, Disjoint-Set Coalescence & Progressive Detachment', async () => {
  const startTime = Date.now();

  // 1. Run Stage 1 Pre-Graph to produce sealed manifest
  const preGraph = await createPreGraph(SAMPLE_SCRIPT, {
    storyId: 'benchmark_stage2_coalescence_01',
    apiKey
  });

  assert.equal(preGraph.alignment_status, 'unaligned');

  // 2. Identify the provisional Limping Man entity
  const limpingMan = preGraph.provisional_entities.find(e => e.display_name === 'A LIMPING MAN' || e.canonical_id.includes('limping_man'));
  assert.ok(limpingMan, 'Must find provisional Limping Man from Stage 1');
  assert.equal(limpingMan.specificity_rank, 4, 'Must be Rank 4 provisional stub');

  // 3. Inject Canonical Master Bill Hampshire (Rank 1 Full Proper Name)
  const hostTp = limpingMan.first_seen_tp;
  const billHampshire = {
    canonical_id: 'L4:CHAR:bill_hampshire',
    display_name: 'Bill Hampshire',
    level: 4,
    category: 'CHAR',
    specificity_rank: 1, // Winner
    first_seen_tp: hostTp,
    active_tps: [hostTp],
    akas: ['Bill Hampshire', 'Bill']
  };
  preGraph.provisional_entities.push(billHampshire);

  // 4. Run Stage 2 Align-to-Source with Coalescence & Invariants
  const alignedManifest = await alignStoryGraph(preGraph, {
    coalescencePairs: [
      { source_id: limpingMan.canonical_id, target_id: billHampshire.canonical_id }
    ],
    principles: [
      'All anomalies have a physical human paper trail',
      'No supernatural elements allowed'
    ]
  });

  const duration = Date.now() - startTime;

  // 5. Verify Coalescence Mechanics
  assert.equal(alignedManifest.alignment_status, 'aligned');
  assert.equal(alignedManifest.alignment_summary.coalescence_merges, 1);

  // The active canonical entities must include Bill Hampshire (Rank 1) and NOT Limping Man
  const activeEntities = alignedManifest.canonical_graph.l4_entities;
  const winner = activeEntities.find(e => e.canonical_id === 'L4:CHAR:bill_hampshire');
  assert.ok(winner, 'Bill Hampshire must be the active canonical entity');
  assert.equal(winner.specificity_rank, 1, 'Winner must retain Rank 1');

  // Verify AKA absorption
  assert.ok(winner.akas.includes(limpingMan.display_name) || winner.akas.includes(limpingMan.canonical_id), 'Must absorb Limping Man into AKAs');

  // Verify Historical Railroad Pointer Rewriting
  const tpHost = alignedManifest.canonical_graph.temporal_railroad.find(t => t.tp_id === hostTp);
  assert.ok(tpHost.active_entities.includes('L4:CHAR:bill_hampshire'), `${hostTp} must now reference Bill Hampshire directly`);
  assert.ok(!tpHost.active_entities.includes(limpingMan.canonical_id), `${hostTp} must NOT contain the merged stub ID`);

  // 6. Verify Source Detachment
  assert.equal(alignedManifest.alignment_summary.source_detached, true);
  assert.ok(alignedManifest.alignment_summary.raw_source_tokens_detached > 0);
  assert.ok(tpHost.cold_source_pointer.byte_end > 0, 'Must have cold source byte pointer');
  assert.equal(tpHost.source_slice, undefined, 'Verbatim source slice must be detached from active graph');

  // 7. Test Invariant Gate Unit-Test Rejection
  const gate = new InvariantGate(['No supernatural elements allowed']);
  const invalidResult = gate.evaluate([
    {
      node_id: 'L4:PROP:magic_wand',
      category: 'PROP',
      payload: { description: 'A wand capable of casting a psychic spell' }
    }
  ]);
  assert.equal(invalidResult.passed, false, 'Must block supernatural violation');
  assert.equal(invalidResult.violations.length, 1);

  // 8. Write Benchmark Run Result Log
  const runLog = {
    test_run_id: `run_stage2_${Date.now()}`,
    timestamp: new Date().toISOString(),
    status: 'PASSED',
    total_duration_ms: duration,
    stage_2_duration_ms: alignedManifest.telemetry.stage_2_duration_ms,
    alignment_summary: alignedManifest.alignment_summary,
    coalescence: {
      loser_stub: limpingMan.canonical_id,
      winner_canonical: winner.canonical_id,
      winner_rank: winner.specificity_rank,
      merged_akas: winner.akas
    },
    temporal_railroad_aligned: alignedManifest.canonical_graph.temporal_railroad.map(tp => ({
      tp_id: tp.tp_id,
      scene: tp.scene_slugline,
      active_entities: tp.active_entities,
      cold_pointer: tp.cold_source_pointer
    }))
  };

  const runsDir = join(__dirname, '../benchmarks/runs');
  mkdirSync(runsDir, { recursive: true });
  const logFile = join(runsDir, `benchmark_${runLog.test_run_id}.json`);
  writeFileSync(logFile, JSON.stringify(runLog, null, 2), 'utf-8');

  console.log('✅ Stage 2 Benchmark Complete. Run Log written to:', logFile);
  console.log(JSON.stringify(runLog, null, 2));
});

test('detached tokens are the union of core byte spans', async () => {
  const preGraph = {
    story_id: 'union_count',
    provisional_entities: [],
    temporal_railroad: [
      {
        tp_id: 'TP_0001', seq_order: 1, scene_slugline: 'a', active_entities: [],
        source_slice: { text: 'packaged window with overlap labels', estimated_tokens: 500, byte_start: 0, byte_end: 100 }
      },
      {
        tp_id: 'TP_0002', seq_order: 2, scene_slugline: 'b', active_entities: [],
        source_slice: { text: 'another packaged window', estimated_tokens: 500, byte_start: 80, byte_end: 180 }
      }
    ]
  };

  const aligned = await alignStoryGraph(preGraph, { apiKey: '' });
  // [0, 100) ∪ [80, 180) = 180 characters = 45 tokens. Summing estimated_tokens would be 1000.
  assert.equal(aligned.alignment_summary.raw_source_tokens_detached, 45);
  assert.equal(aligned.telemetry.raw_source_tokens_detached, 45);
});
