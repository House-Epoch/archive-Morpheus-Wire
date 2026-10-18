import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createPreGraph } from '../src/pregraph/index.js';
import { alignStoryGraph } from '../src/align/index.js';
import { StoryAtomMcpServer } from '../src/mcp/index.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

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
`;

test('Stage 3: Canonical 4-Tool MCP Server Lifecycle Verification', async () => {
  // 1. Ingest script to Stage 1 Pre-Graph
  const preGraph = await createPreGraph(SAMPLE_SCRIPT, {
    storyId: 'mcp_lifecycle_test_01',
    apiKey
  });

  const mcp = new StoryAtomMcpServer(preGraph);

  // Tool Verification: List Tools
  const tools = mcp.listTools();
  assert.equal(tools.length, 4, 'Must register exactly 4 canonical tools');
  const toolNames = tools.map(t => t.name);
  assert.ok(toolNames.includes('storyatom_contract'));
  assert.ok(toolNames.includes('storyatom_pack'));
  assert.ok(toolNames.includes('storyatom_unpack_commit'));
  assert.ok(toolNames.includes('storyatom_advance_time'));

  // -------------------------------------------------------------
  // Step 1: storyatom_contract (Orientation)
  // -------------------------------------------------------------
  const contractRes = await mcp.callTool('storyatom_contract');
  assert.equal(contractRes.tool, 'storyatom_contract');
  assert.equal(contractRes.output.alignment_status, 'unaligned');
  assert.ok(contractRes.output.l1_trunk);
  assert.ok(contractRes.output.l4_signposts.length > 0);
  assert.ok(contractRes.output.estimated_context_tokens < 600);

  // -------------------------------------------------------------
  // Step 2: storyatom_pack on unaligned TP_0002 (1k Touch Diameter + Overlap)
  // -------------------------------------------------------------
  const packRes = await mcp.callTool('storyatom_pack', {
    time_ref: 'TP_0002',
    epistemic_mode: 'unknowing'
  });
  assert.equal(packRes.tool, 'storyatom_pack');
  assert.equal(packRes.output.time_ref, 'TP_0002');
  assert.ok(packRes.output.source_window.text.includes('PRECINCT PARKING LOT'));
  assert.ok(packRes.output.source_window.overlap_prev_tokens > 0, 'Must have natural causal overlap');

  // -------------------------------------------------------------
  // Step 3: storyatom_unpack_commit with Invariant Check & Coalescence
  // -------------------------------------------------------------
  // Negative test: Supernatural mutation violates L2 principle
  const badCommitRes = await mcp.callTool('storyatom_unpack_commit', {
    time_ref: 'TP_0002',
    mutations: [
      {
        op: 'mint_or_update',
        canonical_id: 'L4:CHAR:vampire_demon',
        payload: { magic_spell: 'teleport into mist' }
      }
    ]
  });
  assert.equal(badCommitRes.output.status, 'BLOCKED');
  assert.equal(badCommitRes.output.committed, false);
  assert.ok(badCommitRes.output.violations.length > 0);

  // Positive test: Legitimate mutation + Coalescence pair commit
  const limpingMan = preGraph.provisional_entities.find(e => e.display_name === 'A LIMPING MAN');
  assert.ok(limpingMan);

  const goodCommitRes = await mcp.callTool('storyatom_unpack_commit', {
    time_ref: 'TP_0002',
    mark_aligned: true,
    coalesce_pairs: [
      { source_id: limpingMan.canonical_id, target_id: 'L4:CHAR:bill_hampshire' }
    ],
    mutations: [
      {
        op: 'mint_or_update',
        canonical_id: 'L4:PROP:lapd_folder_4409',
        category: 'PROP',
        level: 4,
        specificity_rank: 2,
        attributes: { condition: 'water-soaked', contents: 'ballistics report' }
      }
    ]
  });

  assert.equal(goodCommitRes.output.status, 'COMMITTED');
  assert.equal(goodCommitRes.output.committed, true);
  assert.equal(goodCommitRes.output.temporal_point_aligned, true);

  // -------------------------------------------------------------
  // Step 4: storyatom_advance_time (Playhead progression & Rollup)
  // -------------------------------------------------------------
  const advanceRes = await mcp.callTool('storyatom_advance_time', {
    advance_to_tp: 'TP_0002',
    event_summary: 'Evan escapes precinct archive with evidence file and spots limping observer.'
  });

  assert.equal(advanceRes.output.status, 'TIME_ADVANCED');
  assert.equal(advanceRes.output.new_cursor, 'TP_0002');
  assert.ok(advanceRes.output.beats_rolled_into_l3_events.includes('TP_0001'));
  assert.equal(advanceRes.output.total_l3_events, 1);
});
