import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createPreGraph, chunkIntoTemporalPoints } from '../src/pregraph/index.js';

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

Fluorescent lights hum overhead. EVAN (30s), haggard and unshaven, pulls a thick yellowed folder from the shelf.

EVAN
(to himself)
Twenty years of dust, and the dates still don't line up.

He flips through the pages. A vintage .38 revolver stamped LAPD 4409 is listed in the evidence log.

Behind him, footsteps echo. OFFICER REED (50s) stands in the doorway, uniform crisp, hands resting on his duty belt.

OFFICER REED
Working late again, Evan? Some files are better left buried.

EVAN
Just checking the ballistics report from ninety-eight. The serial numbers match the gun found at the docks yesterday.

Reed's eyes harden. He takes half a step into the room.

OFFICER REED
Don't dig too deep, kid. The desert has plenty of room for fixers who ask too many questions.

EXT. PRECINCT PARKING LOT - NIGHT

Heavy rain pounds against the asphalt. Evan rushes to his sedan, clutching the folder under his jacket.

In the shadows across the street, A LIMPING MAN stands under a flickering streetlight, watching him.

The man pulls up his collar, turning away before Evan can see his face.
`;

test('25-token slices cover the whole stream', () => {
  const points = chunkIntoTemporalPoints(SAMPLE_SCRIPT);
  const sliceChars = 25 * 4;
  assert.equal(points.length, Math.ceil(SAMPLE_SCRIPT.length / sliceChars));
  assert.equal(points[0].source_slice.byte_start, 0);
  assert.equal(points.at(-1).source_slice.byte_end, SAMPLE_SCRIPT.length);
  for (const tp of points.slice(0, -1)) {
    assert.equal(tp.source_slice.byte_end - tp.source_slice.byte_start, sliceChars);
    assert.equal(tp.source_slice.core_tokens, 25);
  }
  assert.ok(points.at(-1).source_slice.core_tokens <= 25);
  const middle = points[Math.min(10, points.length - 1)];
  if (middle.source_slice.byte_start >= 200 * 4) assert.equal(middle.source_slice.overlap_prev_tokens, 200);
  if (SAMPLE_SCRIPT.length - middle.source_slice.byte_end >= 200 * 4) assert.equal(middle.source_slice.overlap_next_tokens, 200);
  assert.match(points[1].source_slice.text, /\[PREV_BEAT_CONTEXT\]/);
});

test('Pre-Graph Pipeline: Ingestion, 25-Token Slices, Entity Extraction & LAYA Classification', async () => {
  const startTime = Date.now();
  
  const manifest = await createPreGraph(SAMPLE_SCRIPT, {
    storyId: 'benchmark_morpheus_reed_evan_01',
    apiKey
  });

  const duration = Date.now() - startTime;

  // 1. Verify Structure & Metadata
  assert.equal(manifest.alignment_status, 'unaligned');
  assert.equal(manifest.temporal_railroad.length, Math.ceil(SAMPLE_SCRIPT.length / 100));
  assert.equal(manifest.temporal_railroad[0].tp_id, 'TP_0001');
  assert.equal(manifest.temporal_railroad[0].source_slice.byte_start, 0);
  assert.equal(manifest.temporal_railroad.at(-1).source_slice.byte_end, SAMPLE_SCRIPT.length);

  // 2. Verify 25-token cores and neighbour overlap
  const tp1 = manifest.temporal_railroad[0];
  const tp2 = manifest.temporal_railroad[1];

  assert.ok(tp1.source_slice.estimated_tokens > 0);
  assert.ok(tp2.source_slice.overlap_prev_tokens > 0, 'TP_0002 must contain overlap from TP_0001');
  assert.match(tp2.source_slice.text, /\[PREV_BEAT_CONTEXT\]/, 'Must include previous beat context tag');

  // 3. Verify Provisional Entity Discovery
  const entityNames = manifest.provisional_entities.map(e => e.display_name);
  assert.ok(entityNames.includes('EVAN'), 'Must extract Evan');
  assert.ok(entityNames.includes('OFFICER REED'), 'Must extract Officer Reed');
  assert.ok(entityNames.includes('A LIMPING MAN'), 'Must extract Limping Man');

  // 4. Verify Specificity Ranks
  const reed = manifest.provisional_entities.find(e => e.display_name === 'OFFICER REED');
  assert.equal(reed.specificity_rank, 2, 'Officer Reed should be Rank 2 (Title/Role)');

  const limping = manifest.provisional_entities.find(e => e.display_name === 'A LIMPING MAN');
  assert.equal(limping.specificity_rank, 4, 'A Limping Man should be Rank 4 (Visual Descriptor)');

  // 5. Verify Boundless LAYA Decisions (if API key active)
  if (apiKey) {
    assert.equal(manifest.telemetry.boundless_calls, manifest.temporal_railroad.length);
    assert.ok(manifest.telemetry.boundless_avg_latency_ms > 0);
    assert.ok(tp1.laya_decision.level, 'Must have Story Atom level');
    assert.ok(tp1.laya_decision.rail_score > 0, 'Must have rail score');
  }

  // 6. Write Benchmark Run Result Log
  const runLog = {
    test_run_id: `run_${Date.now()}`,
    timestamp: new Date().toISOString(),
    status: 'PASSED',
    duration_ms: duration,
    script_stats: {
      characters: manifest.source_meta.total_characters,
      estimated_tokens: manifest.source_meta.estimated_raw_tokens
    },
    pregraph_results: {
      temporal_points_minted: manifest.temporal_railroad.length,
      provisional_entities_minted: manifest.provisional_entities.length,
      boundless_calls: manifest.telemetry.boundless_calls,
      boundless_avg_latency_ms: manifest.telemetry.boundless_avg_latency_ms,
      boundless_latencies: manifest.telemetry.boundless_latencies,
      boundless_decisions: manifest.temporal_railroad.map(tp => ({
        tp_id: tp.tp_id,
        scene: tp.scene_slugline,
        level: tp.laya_decision?.level,
        category: tp.laya_decision?.category,
        clue_prob: tp.laya_decision?.is_clue_prob,
        rail_score: tp.laya_decision?.rail_score,
        latency_ms: tp.laya_decision?.latency_ms
      }))
    }
  };

  const runsDir = join(__dirname, '../benchmarks/runs');
  mkdirSync(runsDir, { recursive: true });
  const logFile = join(runsDir, `benchmark_${runLog.test_run_id}.json`);
  writeFileSync(logFile, JSON.stringify(runLog, null, 2), 'utf-8');

  console.log('✅ Pre-Graph Benchmark Complete. Run Log written to:', logFile);
  console.log(JSON.stringify(runLog, null, 2));
});
