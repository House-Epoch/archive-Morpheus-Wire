import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createPreGraph } from './src/pregraph/index.js';
import { StoryAtomMcpServer } from './src/mcp/index.js';
import { exportTelemetryPdf } from './src/telemetry/pdf_exporter.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

// Load API key from .env
let apiKey = process.env.BOUNDLESS_API_KEY;
try {
  const envContent = readFileSync(join(__dirname, '.env'), 'utf-8');
  const match = envContent.match(/BOUNDLESS_API_KEY=([^\r\n]+)/);
  if (match) apiKey = match[1].trim();
} catch {}

const MASTER_SCREENPLAY_PATH = join(__dirname, 'data/theres_something_about_julie.txt');

/**
 * Autonomous Simulated LLM Agent CLI Runner
 * Simulates an external reasoning agent (e.g. Claude 3.5 Sonnet / GPT-4o / Local Agent)
 * executing against the Canonical 4-Tool MCP server surface without custom prompt hacks.
 */
async function runMcpAgentBenchmark() {
  console.log('========================================================================');
  console.log('       STORY ATOM: STAGE 3 MCP AUTONOMOUS AGENT RUNNER');
  console.log('       "Living Epistemic Harness: Graph as Agent Hippocampus"');
  console.log('========================================================================');

  const overallStart = Date.now();

  // Read first 2 scenes of master screenplay
  const rawScript = readFileSync(MASTER_SCREENPLAY_PATH, 'utf-8');
  const scriptSample = rawScript.slice(0, 3500); // Intro through Last Light bar scene

  // -------------------------------------------------------------
  // Stage 1: Ingestion & Temporal Railroad Creation
  // -------------------------------------------------------------
  console.log('\n[STAGE 1] Ingesting "There\'s Something About Julie" into Pre-Graph...');
  const stage1Start = Date.now();
  const preGraph = await createPreGraph(scriptSample, {
    storyId: 'proj_julie_mcp_autonomous_01',
    apiKey
  });
  const stage1Duration = Date.now() - stage1Start;
  console.log(`✓ Stage 1 Complete in ${stage1Duration}ms (Minted ${preGraph.temporal_railroad.length} TPs)`);

  // -------------------------------------------------------------
  // Stage 3 MCP Mount
  // -------------------------------------------------------------
  console.log('\n[STAGE 3 MCP] Mounting Canonical 4-Tool MCP Server...');
  const mcp = new StoryAtomMcpServer(preGraph);

  // -------------------------------------------------------------
  // Phase 1: Orientation (storyatom_contract)
  // -------------------------------------------------------------
  console.log('\n[AGENT CALL 1] Invoking storyatom_contract()...');
  const contractRes = await mcp.callTool('storyatom_contract');
  console.log(`✓ Contract Loaded in ${contractRes.latency_ms}ms:`);
  console.log(`  - Alignment Status:        ${contractRes.output.alignment_status}`);
  console.log(`  - Genre / Theme:           ${contractRes.output.l1_trunk.genre} / ${contractRes.output.l1_trunk.theme}`);
  console.log(`  - Active Signposts:        ${contractRes.output.l4_signposts.length} entities`);
  console.log(`  - Working Context Tokens:  ${contractRes.output.estimated_context_tokens} tok`);

  // -------------------------------------------------------------
  // Phase 2: Focus & Inspection (storyatom_pack)
  // -------------------------------------------------------------
  console.log('\n[AGENT CALL 2] Touching TP_0002 with storyatom_pack(time_ref="TP_0002", epistemic="unknowing")...');
  const packRes = await mcp.callTool('storyatom_pack', {
    time_ref: 'TP_0002',
    epistemic_mode: 'unknowing'
  });
  console.log(`✓ Context Pack Delivered in ${packRes.latency_ms}ms:`);
  console.log(`  - Delivered Slice:         ${packRes.output.source_window?.estimated_tokens || 0} tokens`);
  console.log(`  - Active Entities in Beat: ${packRes.output.active_entities.map(e => e.display_name).join(', ')}`);

  // -------------------------------------------------------------
  // Phase 3: Alignment Audit & Self-Healing Commit (storyatom_unpack_commit)
  // -------------------------------------------------------------
  console.log('\n[AGENT CALL 3] Resolving entities & committing alignment via storyatom_unpack_commit()...');
  const commitRes = await mcp.callTool('storyatom_unpack_commit', {
    time_ref: 'TP_0002',
    mark_aligned: true,
    mutations: [
      {
        op: 'mint_or_update',
        canonical_id: 'L4:PROP:salt_shakers_geometry',
        category: 'PROP',
        level: 4,
        specificity_rank: 2,
        attributes: { alignment: 'facing north', psychological_trigger: 'Evan OCD radar' }
      },
      {
        op: 'mint_or_update',
        canonical_id: 'L4:CHAR:evan_mercer',
        category: 'CHAR',
        level: 4,
        specificity_rank: 1,
        attributes: { age: 32, trait: 'compulsive spatial radar' }
      }
    ]
  });
  console.log(`✓ Mutations Committed in ${commitRes.latency_ms}ms:`);
  console.log(`  - Status:                  ${commitRes.output.status}`);
  console.log(`  - Invariants Passed:       ${commitRes.output.invariants_verified}`);
  console.log(`  - Beat Sealed Aligned:     ${commitRes.output.temporal_point_aligned}`);

  // -------------------------------------------------------------
  // Phase 4: Playhead Progression (storyatom_advance_time)
  // -------------------------------------------------------------
  console.log('\n[AGENT CALL 4] Advancing timeline cursor via storyatom_advance_time()...');
  const advanceRes = await mcp.callTool('storyatom_advance_time', {
    advance_to_tp: 'TP_0002',
    event_summary: 'Evan manages the floor at The Last Light bar, obsessively adjusting coasters and salt shakers.'
  });
  console.log(`✓ Timeline Advanced in ${advanceRes.latency_ms}ms:`);
  console.log(`  - New Playhead Cursor:     ${advanceRes.output.new_cursor}`);
  console.log(`  - L3 Consolidated Events:  ${advanceRes.output.total_l3_events}`);

  const totalDuration = Date.now() - overallStart;
  console.log(`\n========================================================================`);
  console.log(`✓ Full 4-Tool MCP Autonomous Loop Complete in ${totalDuration}ms`);
  console.log(`========================================================================`);

  // Write Benchmark Log
  const runLog = {
    test_run_id: `run_mcp_autonomous_${Date.now()}`,
    timestamp: new Date().toISOString(),
    status: 'PASSED',
    stage: 'STAGE 3 MCP AGENT',
    total_duration_ms: totalDuration,
    mcp_operations: {
      contract_latency_ms: contractRes.latency_ms,
      pack_latency_ms: packRes.latency_ms,
      commit_latency_ms: commitRes.latency_ms,
      advance_latency_ms: advanceRes.latency_ms,
      total_mcp_tool_duration_ms: contractRes.latency_ms + packRes.latency_ms + commitRes.latency_ms + advanceRes.latency_ms
    },
    harness_metrics: {
      active_context_tokens: contractRes.output.estimated_context_tokens,
      epistemic_mode: packRes.output.epistemic_mode,
      temporal_points_count: preGraph.temporal_railroad.length,
      l3_events_consolidated: advanceRes.output.total_l3_events
    }
  };

  const runsDir = join(__dirname, 'benchmarks/runs');
  mkdirSync(runsDir, { recursive: true });
  const logFile = join(runsDir, `benchmark_${runLog.test_run_id}.json`);
  writeFileSync(logFile, JSON.stringify(runLog, null, 2), 'utf-8');

  // Export to ever-growing PDF
  console.log('\n[OBSERVABILITY] Updating Ever-Growing Clinical Research Dossier PDF...');
  const pdfPath = join(__dirname, 'docs/clinical_research.pdf');
  const pdfResult = exportTelemetryPdf(runsDir, pdfPath);
  console.log(`✓ Clinical Research PDF Dossier Updated: ${pdfPath}`);
  console.log(`  (Consolidated across ${pdfResult.totalRuns} empirical trials)`);

  return runLog;
}

runMcpAgentBenchmark().catch(err => {
  console.error('MCP Benchmark Failed:', err);
  process.exit(1);
});
