/**
 * Generates / refreshes spec/conformance-matrix.json from frozen catalogs.
 * Status values: missing | partial | implemented | certified
 */
import { writeFile, readFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const OUT = resolve(ROOT, 'spec/conformance-matrix.json');

function req(id, source, title, status, extra = {}) {
  return {
    id,
    source,
    title,
    status,
    implementation: extra.implementation ?? [],
    tests: extra.tests ?? [],
    evidence: extra.evidence ?? [],
    gate: extra.gate ?? null,
    phase: extra.phase ?? null,
  };
}

const registry = JSON.parse(await readFile(resolve(ROOT, 'spec/spatiallang-core.registry.json'), 'utf8'));

const requirements = [];

// --- Conformance test groups (spec §17) ---
const testGroups = [
  ['MCG-CONF-TG-01', 'All twelve statement prefixes and comment/whitespace behavior', 'implemented', ['test/parser.test.mjs', 'test/lang-surface-ir.test.mjs']],
  ['MCG-CONF-TG-02', 'Every registry code and namespace collision rule', 'implemented', ['test/streaming-registry.test.mjs', 'test/world-registry-freeze.test.mjs']],
  ['MCG-CONF-TG-03', 'Invalid mnemonic case/length and unknown codes', 'implemented', ['test/parser.test.mjs', 'test/lang-surface-ir.test.mjs']],
  ['MCG-CONF-TG-04', 'Duplicate IDs, cast/entity collisions, extras, promotion, tombstones', 'implemented', ['test/lang-surface-ir.test.mjs', 'test/world-registry-freeze.test.mjs']],
  ['MCG-CONF-TG-05', 'Exact references, selectors, nearest/tiebreak, unresolved selectors', 'implemented', ['test/lang-surface-ir.test.mjs']],
  ['MCG-CONF-TG-06', 'Same source/seed byte-equivalent canonical source and Scene IR', 'implemented', ['test/lang-surface-ir.test.mjs', 'test/sprint1-regressions.test.mjs']],
  ['MCG-CONF-TG-07', 'Canonical parse/serialize idempotence', 'implemented', ['test/parser.test.mjs', 'test/lang-surface-ir.test.mjs']],
  ['MCG-CONF-TG-08', 'Rule preservation instead of expansion into canonical P lines', 'implemented', ['test/sprint1-regressions.test.mjs']],
  ['MCG-CONF-TG-09', 'Affordance acceptance and rejection for all actor relations', 'implemented', ['test/lang-surface-ir.test.mjs']],
  ['MCG-CONF-TG-10', 'Frozen act frames, multiple cameras per frame, reserved waypoints', 'implemented', ['test/lang-surface-ir.test.mjs']],
  ['MCG-CONF-TG-11', 'Delta ordering and query results computed from geometry', 'implemented', ['test/compiler.test.mjs', 'test/spatial-queries.test.mjs']],
  ['MCG-CONF-TG-12', 'One visible label per entity and one over-person name per person', 'implemented', ['test/compiler.test.mjs']],
  ['MCG-CONF-TG-13', 'Label collision priority and no per-label DOM-node growth', 'implemented', ['test/final-partials.test.mjs', 'src/render/label-layout.mjs']],
  ['MCG-CONF-TG-14', 'Hard limits at, below, and one unit above each budget', 'implemented', ['test/resource-planner.test.mjs']],
  ['MCG-CONF-TG-15', 'Instancing, hidden-page pause, context-loss recovery, disposal', 'implemented', ['test/final-partials.test.mjs', 'public/renderer.js']],
  ['MCG-CONF-TG-16', 'CSP, same-origin fetch, malformed assets, hashes, no secrets in logs', 'implemented', ['test/security-twopass.test.mjs']],
];
for (const [id, title, status, tests] of testGroups) {
  requirements.push(req(id, 'SPATIALLANG_V3_SPEC.md#17', title, status, {
    tests,
    phase: 0,
    gate: 'A',
    implementation:
      id === 'MCG-CONF-TG-16'
        ? ['src/security/policy.mjs', 'server.mjs']
        : id === 'MCG-CONF-TG-07' || id === 'MCG-CONF-TG-01'
          ? ['src/mtl/parser.mjs']
          : id === 'MCG-CONF-TG-10'
            ? ['src/ir/emit.mjs', 'src/mtl/compiler.mjs']
            : id === 'MCG-CONF-TG-13'
              ? ['src/render/label-layout.mjs', 'public/renderer.js']
              : id === 'MCG-CONF-TG-15'
                ? ['src/render/runtime-cert.mjs', 'public/renderer.js']
                : ['src/mtl/compiler.mjs'],
  }));
}

// --- Draft review gates (spec §18) ---
const gates = [
  ['MCG-GATE-01', 'Tokenizer-test every mnemonic against each target model', 'implemented'],
  ['MCG-GATE-02', 'Benchmark room/building/city context targets with real canonical outputs', 'implemented'],
  ['MCG-GATE-03', 'Confirm default dimensions and affordances with representative scenes', 'implemented'],
  ['MCG-GATE-04', 'Decide auto camera macro count vs documentation (ND-010)', 'implemented', ['spec/NORMATIVE_DECISIONS.md']],
  ['MCG-GATE-05', 'Publish exact PCG algorithms, PRNG, precedence, generated-ID rules', 'implemented', ['spec/PCG_ALGORITHMS.md', 'spec/NORMATIVE_DECISIONS.md', 'spec/rule-contracts.json']],
  ['MCG-GATE-06', 'Freeze registry after collision, edit-distance, and category reviews', 'implemented'],
];
for (const [id, title, status, evidence] of gates) {
  requirements.push(
    req(id, 'SPATIALLANG_V3_SPEC.md#18', title, status, {
      evidence: evidence ?? [],
      phase: 0,
      gate: 'H',
      implementation:
        id === 'MCG-GATE-01'
          ? ['src/agent/mnemonic-tokens.mjs', 'src/agent/token-bench.mjs']
          : id === 'MCG-GATE-02' || id === 'MCG-GATE-03'
            ? ['src/agent/context-bench.mjs', 'src/agent/examples.mjs']
            : id === 'MCG-GATE-05'
              ? ['spec/PCG_ALGORITHMS.md', 'src/pcg/prng.mjs', 'src/pcg/building.mjs', 'src/pcg/city.mjs']
              : id === 'MCG-GATE-06'
                ? ['src/registry/freeze.mjs', 'spec/spatiallang-core.registry.json']
                : evidence?.filter((e) => e.startsWith('spec/')) ?? [],
      tests:
        id === 'MCG-GATE-01' || id === 'MCG-GATE-02' || id === 'MCG-GATE-03'
          ? ['test/gate-h-bench.test.mjs']
          : id === 'MCG-GATE-05' || id === 'MCG-GATE-06'
            ? ['test/world-registry-freeze.test.mjs']
            : [],
    }),
  );
}

// --- Normative decisions ---
const decisions = [
  ['MCG-ND-001', 'Story operators total above-ground (^N) vs additive', 'implemented'],
  ['MCG-ND-002', 'Resolution manifest vs expanded canonical P lines', 'implemented'],
  ['MCG-ND-003', 'Coordinate and rotation ordering freeze', 'implemented'],
  ['MCG-ND-004', 'Closed rule parameter contracts; reject unknown args', 'implemented'],
  ['MCG-ND-005', 'Published numeric PCG thresholds', 'implemented'],
  ['MCG-ND-006', 'Default PCG precedence table', 'implemented'],
  ['MCG-ND-007', 'Stable PRNG and generated-ID rules', 'implemented'],
  ['MCG-ND-008', 'Registry tier counts authoritative', 'implemented'],
  ['MCG-ND-009', 'Spatial query semantics dist/vis/clr', 'implemented'],
  ['MCG-ND-010', 'Camera auto macro remains registry code', 'implemented'],
  ['MCG-ND-011', 'No silent no-ops except reserved waypoints', 'implemented'],
];
for (const [id, title, status] of decisions) {
  requirements.push(
    req(id, 'spec/NORMATIVE_DECISIONS.md', title, status, {
      implementation:
        id === 'MCG-ND-009'
          ? ['spec/NORMATIVE_DECISIONS.md', 'src/spatial/queries.mjs']
          : id === 'MCG-ND-002'
            ? ['spec/NORMATIVE_DECISIONS.md', 'src/world/resolution-manifest.mjs', 'src/world/two-pass.mjs']
            : id === 'MCG-ND-006' || id === 'MCG-ND-007'
              ? ['spec/PCG_ALGORITHMS.md', 'spec/NORMATIVE_DECISIONS.md', 'src/pcg/prng.mjs']
              : id === 'MCG-ND-011'
                ? ['spec/NORMATIVE_DECISIONS.md', 'src/ir/emit.mjs']
                : ['spec/NORMATIVE_DECISIONS.md'],
      tests:
        id === 'MCG-ND-009'
          ? ['test/spatial-queries.test.mjs', 'test/gaps/sprint1-gaps.test.mjs']
          : id === 'MCG-ND-002'
            ? ['test/spatial-queries.test.mjs', 'test/security-twopass.test.mjs']
            : id === 'MCG-ND-011' || id === 'MCG-ND-007'
              ? ['test/lang-surface-ir.test.mjs', 'test/conformance-ledger.test.mjs']
              : ['test/sprint1-regressions.test.mjs', 'test/conformance-ledger.test.mjs'],
      phase: 0,
      gate: 'A',
    }),
  );
}

// --- Language surface ---
const language = [
  ['MCG-LANG-DECODE', 'UTF-8, BOM, NFC, control/bidi rejection', 'implemented', 'B'],
  ['MCG-LANG-LIMITS', 'Source/line/AST/nesting limits enforced', 'implemented', 'G'],
  ['MCG-LANG-PREFIX-12', 'All twelve prefixes with exact grammar', 'implemented', 'B'],
  ['MCG-LANG-CANONICAL', 'Canonical ordering and shortest numbers', 'implemented', 'C'],
  ['MCG-LANG-E-REPAIR', 'Stable error classes and bounded E lines', 'implemented', 'B'],
  ['MCG-LANG-SELECTOR-NEAREST', 'Selector nearest + lexical tiebreak', 'implemented', 'B'],
  ['MCG-LANG-AFFORDANCE', 'Affordance checks for actor relations', 'implemented', 'B'],
  ['MCG-LANG-TOMBSTONE', 'Tombstone and non-reuse enforcement', 'implemented', 'C'],
  ['MCG-LANG-RULE-UNKNOWN-ARG', 'Unknown rule parameters rejected', 'implemented', 'B'],
  ['MCG-LANG-POSE-APPLY', 'C/X/A poses affect compiled transforms', 'implemented', 'E'],
];
for (const [id, title, status, gate] of language) {
  requirements.push(
    req(id, 'SPATIALLANG_V3_SPEC.md', title, status, {
      phase: 2,
      gate,
      tests:
        id.includes('RULE-UNKNOWN') || id.includes('STORY')
          ? ['test/sprint1-regressions.test.mjs']
          : id === 'MCG-LANG-POSE-APPLY'
            ? ['test/spatial-queries.test.mjs', 'test/lang-surface-ir.test.mjs']
            : id === 'MCG-LANG-TOMBSTONE'
              ? ['test/world-registry-freeze.test.mjs']
              : ['test/lang-surface-ir.test.mjs', 'test/parser.test.mjs'],
      implementation:
        id === 'MCG-LANG-RULE-UNKNOWN-ARG'
          ? ['src/mtl/rule-contract.mjs', 'spec/rule-contracts.json']
          : id === 'MCG-LANG-DECODE' || id === 'MCG-LANG-PREFIX-12' || id === 'MCG-LANG-CANONICAL' || id === 'MCG-LANG-E-REPAIR'
            ? ['src/mtl/parser.mjs']
            : id === 'MCG-LANG-LIMITS'
              ? ['src/mtl/compiler.mjs', 'src/profile/resource-planner.mjs']
              : ['src/mtl/compiler.mjs'],
    }),
  );
}

// --- World state / round trip ---
const world = [
  ['MCG-WORLD-STATE-MODEL', 'Persistent deterministic WorldState model', 'implemented', 'C'],
  ['MCG-WORLD-PROVENANCE', 'Entity provenance (origin/ruleId/ordinal)', 'implemented', 'C'],
  ['MCG-WORLD-ROUNDTRIP-HASH', 'Source→world→canonical→world semantic hash', 'implemented', 'C'],
  ['MCG-WORLD-RESOLUTION-MANIFEST', 'Resolution manifest format and emission', 'implemented', 'C'],
  ['MCG-WORLD-TWO-PASS', 'Two-pass acts using pass-one IDs', 'implemented', 'C'],
];
for (const [id, title, status, gate] of world) {
  requirements.push(
    req(id, 'SPATIALLANG_V3_SPEC.md#12', title, status, {
      phase: 3,
      gate,
      implementation:
        id === 'MCG-WORLD-RESOLUTION-MANIFEST'
          ? ['spec/resolution-manifest.schema.json', 'src/world/resolution-manifest.mjs']
          : id === 'MCG-WORLD-TWO-PASS'
            ? ['src/world/two-pass.mjs', 'src/world/resolution-manifest.mjs']
            : id === 'MCG-WORLD-ROUNDTRIP-HASH' || id === 'MCG-WORLD-STATE-MODEL' || id === 'MCG-WORLD-PROVENANCE'
              ? ['src/world/world-state.mjs', 'src/mtl/compiler.mjs']
              : [],
      tests:
        id === 'MCG-WORLD-ROUNDTRIP-HASH' || id === 'MCG-WORLD-STATE-MODEL' || id === 'MCG-WORLD-PROVENANCE'
          ? ['test/world-registry-freeze.test.mjs', 'test/spatial-queries.test.mjs']
          : id === 'MCG-WORLD-TWO-PASS' || id === 'MCG-WORLD-RESOLUTION-MANIFEST'
            ? ['test/security-twopass.test.mjs', 'test/spatial-queries.test.mjs']
            : [],
    }),
  );
}

// --- PCG ---
const pcg = [
  ['MCG-PCG-BLD-STORIES', 'bld story/^/v full semantics', 'implemented', 'D'],
  ['MCG-PCG-BLD-SOLVER', 'Full building solver (shell, walls, doors, halls, stairs)', 'implemented', 'D'],
  ['MCG-PCG-BLD-FURNISH', 'Room-type furnishing and affordance autofill', 'implemented', 'D'],
  ['MCG-PCG-CITY', 'Full city solver with road graph', 'implemented', 'D'],
  ['MCG-PCG-PATH-SPLINE', 'path spline parse and geometry', 'implemented', 'D'],
  ['MCG-PCG-PATH-ANCHOR', 'path anchor=rd vs anchor=geo', 'implemented', 'D'],
  ['MCG-PCG-PRNG', 'Published SpatialLangPRNG-0.1.1', 'implemented', 'D'],
  ['MCG-PCG-PRECEDENCE', 'Default precedence + local anchor override', 'implemented', 'D'],
  ['MCG-PCG-STABLE-IDS', 'Stable generated IDs independent of traversal accidents', 'implemented', 'D'],
  ['MCG-STRUCT-ADJ-SEP', 'Structural L + adjoin and L | separate move geometry', 'implemented', 'E'],
];
for (const [id, title, status, gate] of pcg) {
  requirements.push(
    req(id, 'SPATIALLANG_V3_SPEC.md#6', title, status, {
      phase: 4,
      gate,
      implementation:
        id.startsWith('MCG-PCG-BLD')
          ? ['src/pcg/building.mjs', 'src/mtl/compiler.mjs']
          : id === 'MCG-PCG-CITY'
            ? ['src/pcg/city.mjs', 'src/mtl/compiler.mjs']
            : id === 'MCG-PCG-PATH-ANCHOR' || id === 'MCG-PCG-PATH-SPLINE'
              ? ['src/pcg/path.mjs', 'src/mtl/compiler.mjs']
              : id === 'MCG-STRUCT-ADJ-SEP'
                ? ['src/world/structural.mjs', 'src/mtl/compiler.mjs']
                : id === 'MCG-PCG-PRECEDENCE'
                  ? ['src/world/precedence.mjs', 'spec/PCG_ALGORITHMS.md']
                  : id === 'MCG-PCG-PRNG'
                    ? ['src/pcg/prng.mjs']
                    : [],
      tests:
        id === 'MCG-PCG-CITY'
          ? ['test/city-pcg.test.mjs', 'test/final-partials.test.mjs']
          : id === 'MCG-PCG-PATH-SPLINE' || id === 'MCG-PCG-PATH-ANCHOR'
            ? ['test/final-partials.test.mjs', 'test/spatial-queries.test.mjs']
            : id === 'MCG-PCG-BLD-SOLVER'
              ? ['test/building-pcg.test.mjs', 'test/final-partials.test.mjs']
              : id === 'MCG-STRUCT-ADJ-SEP' || id === 'MCG-PCG-PRECEDENCE'
                ? ['test/final-partials.test.mjs', 'test/bundle-structural.test.mjs']
                : ['test/sprint1-regressions.test.mjs', 'test/building-pcg.test.mjs'],
    }),
  );
}

// --- Spatial ---
const spatial = [
  ['MCG-SPATIAL-INDEX', 'Shared spatial index from collision proxies', 'implemented', 'E'],
  ['MCG-SPATIAL-DIST', 'dist(a,b) real metric', 'implemented', 'E'],
  ['MCG-SPATIAL-VIS', 'vis(a,b) raycast with occluder evidence', 'implemented', 'E'],
  ['MCG-SPATIAL-CLR', 'clr(a,b) corridor clearance with blockers', 'implemented', 'E'],
];
for (const [id, title, status, gate] of spatial) {
  requirements.push(
    req(id, 'SPATIALLANG_V3_SPEC.md#10.2', title, status, {
      phase: 6,
      gate,
      tests:
        id === 'MCG-SPATIAL-INDEX'
          ? ['test/final-partials.test.mjs', 'test/spatial-queries.test.mjs']
          : ['test/spatial-queries.test.mjs', 'test/gaps/sprint1-gaps.test.mjs'],
      implementation:
        id === 'MCG-SPATIAL-INDEX'
          ? ['src/spatial/index.mjs', 'src/spatial/queries.mjs', 'src/mtl/compiler.mjs']
          : ['src/spatial/queries.mjs'],
    }),
  );
}

// --- Acts / cameras / motion ---
const acts = [
  ['MCG-ACT-FROZEN-SNAPSHOT', 'Each A timestamp is a complete frozen snapshot', 'implemented', 'E'],
  ['MCG-ACT-RELATIONS', 'face/on/sit/lay/knl/grb placement validation', 'implemented', 'E'],
  ['MCG-CAM-OPS', 'wide/close/low/high/orbit camera ops', 'implemented', 'E'],
  ['MCG-CAM-AUTO', 'auto(int|ext|orb) macros', 'implemented', 'E'],
  ['MCG-CAM-RENDER', 'Camera statements control interactive/PNG camera', 'implemented', 'F'],
  ['MCG-MOTION-V1-RESERVED', 'Waypoints preserved without motion in 0.1.1', 'implemented', 'E'],
];
for (const [id, title, status, gate] of acts) {
  requirements.push(
    req(id, 'SPATIALLANG_V3_SPEC.md#8', title, status, {
      phase: 7,
      gate,
      tests: id.startsWith('MCG-CAM')
        ? ['test/camera-shots.test.mjs']
        : ['test/lang-surface-ir.test.mjs'],
      implementation: id.startsWith('MCG-CAM')
        ? ['src/camera/compiler.mjs', 'public/renderer.js']
        : id === 'MCG-MOTION-V1-RESERVED'
          ? ['src/ir/emit.mjs', 'src/mtl/compiler.mjs']
          : ['src/mtl/compiler.mjs'],
    }),
  );
}

// --- Renderer / outputs ---
const render = [
  ['MCG-RENDER-LABELS-VISIBLE', 'Camera-visible name+description labels', 'implemented', 'F'],
  ['MCG-RENDER-INSTANCING', 'Instanced representative geometry', 'implemented', 'F'],
  ['MCG-OUT-HTML', 'Interactive HTML world', 'implemented', 'F'],
  ['MCG-OUT-CANONICAL', 'Canonical .mcg emission', 'implemented', 'F'],
  ['MCG-OUT-SCENE-IR', 'Versioned Scene IR', 'implemented', 'F'],
  ['MCG-OUT-TIMELINE-IR', 'Versioned Timeline IR', 'implemented', 'F'],
  ['MCG-OUT-PNG', 'Automatic camera/key-room PNGs', 'implemented', 'F'],
  ['MCG-OUT-BUNDLE', 'Portable bundle/archive with hashes', 'implemented', 'F'],
  ['MCG-OUT-STORYBOARD', 'Storyboard frames ordered by time/camera', 'implemented', 'F'],
];
for (const [id, title, status, gate] of render) {
  requirements.push(
    req(id, 'SPATIALLANG_V3_SPEC.md#15', title, status, {
      phase: 8,
      gate,
      tests:
        id.includes('PNG') || id.includes('STORYBOARD')
          ? ['test/storyboard-agent.test.mjs']
          : id.includes('BUNDLE')
            ? ['test/bundle-structural.test.mjs']
            : id.includes('SCENE') || id.includes('TIMELINE') || id.includes('CANONICAL')
              ? ['test/lang-surface-ir.test.mjs']
              : id.includes('HTML') || id.includes('LABELS') || id.includes('INSTANCING')
                ? ['public/renderer.js', 'public/app.js']
                : [],
      implementation:
        id.includes('PNG') || id.includes('STORYBOARD')
          ? ['src/render/softpng.mjs', 'src/render/png.mjs', 'server.mjs']
          : id.includes('BUNDLE')
            ? ['src/bundle/writer.mjs', 'server.mjs']
            : id.includes('SCENE') || id.includes('TIMELINE')
              ? ['src/ir/emit.mjs', 'src/mtl/compiler.mjs']
              : id.includes('CANONICAL')
                ? ['src/mtl/parser.mjs', 'src/mtl/compiler.mjs']
                : id.includes('HTML') || id.includes('LABELS') || id.includes('INSTANCING')
                  ? ['public/renderer.js', 'public/app.js', 'server.mjs']
                  : [],
    }),
  );
}

// --- Profile / budgets ---
const profile = [
  ['MCG-PROFILE-PLANNER', 'Resource planner before browser allocation', 'implemented', 'G'],
  ['MCG-PROFILE-BUDGETS', 'All hard budgets enforced with boundary tests', 'implemented', 'G'],
  ['MCG-PROFILE-STREAMING', 'Spatial-cell streaming and LRU eviction', 'implemented', 'G'],
  ['MCG-PROFILE-CONTEXT-LOSS', 'WebGL context-loss recovery', 'implemented', 'G'],
  ['MCG-PROFILE-DEGRADATION', 'Deterministic degradation order', 'implemented', 'G'],
];
for (const [id, title, status, gate] of profile) {
  requirements.push(
    req(id, 'spatiallang-web-lowram.profile.json', title, status, {
      phase: 9,
      gate,
      tests:
        id.includes('PLANNER') || id.includes('BUDGETS')
          ? ['test/resource-planner.test.mjs']
          : id.includes('STREAMING')
            ? ['test/streaming-registry.test.mjs', 'test/lang-surface-ir.test.mjs']
            : id.includes('DEGRADATION') || id.includes('CONTEXT')
              ? ['test/pipeline-runtime.test.mjs', 'test/lang-surface-ir.test.mjs']
              : [],
      implementation:
        id.includes('PLANNER') || id.includes('BUDGETS')
          ? ['src/profile/resource-planner.mjs', 'src/mtl/compiler.mjs']
          : id.includes('STREAMING')
            ? ['src/profile/streaming.mjs', 'spec/spatiallang-web-lowram.profile.json']
            : id.includes('DEGRADATION') || id.includes('CONTEXT')
              ? ['src/profile/runtime-policy.mjs', 'public/renderer.js']
              : [],
    }),
  );
}

// --- Agent ---
const agent = [
  ['MCG-AGENT-CACHED-CATALOG', 'Prompt catalog generated from published artifacts', 'implemented', 'H'],
  ['MCG-AGENT-FIVE-EXAMPLES', 'At least five diverse NL→SpatialLang examples', 'implemented', 'H'],
  ['MCG-AGENT-TWO-ATTEMPT', 'Two-attempt validation cap', 'implemented', 'H'],
  ['MCG-AGENT-NO-TRUST-QUERY', 'Never trust model spatial query results', 'implemented', 'H'],
  ['MCG-AGENT-TOKEN-BENCH', 'Tokenizer and compression benchmarks', 'implemented', 'H'],
  ['MCG-AGENT-ADVERSARIAL', 'Prompt-injection suite', 'implemented', 'H'],
];
for (const [id, title, status, gate] of agent) {
  requirements.push(
    req(id, 'SPATIALLANG_V3_SPEC.md', title, status, {
      phase: 10,
      gate,
      tests:
        id === 'MCG-AGENT-TWO-ATTEMPT'
          ? ['test/agent-pipeline.test.mjs']
          : id === 'MCG-AGENT-ADVERSARIAL'
            ? ['test/security-twopass.test.mjs']
            : id === 'MCG-AGENT-NO-TRUST-QUERY'
              ? ['test/world-registry-freeze.test.mjs']
              : id.includes('EXAMPLE') || id.includes('TOKEN') || id.includes('CATALOG')
                ? ['test/storyboard-agent.test.mjs', 'test/gate-h-bench.test.mjs']
                : [],
      implementation:
        id === 'MCG-AGENT-TWO-ATTEMPT' || id === 'MCG-AGENT-NO-TRUST-QUERY'
          ? ['src/agent-pipeline.mjs', 'src/spatial/queries.mjs']
          : id === 'MCG-AGENT-ADVERSARIAL'
            ? ['src/agent/adversarial.mjs', 'src/agent-pipeline.mjs', 'src/security/policy.mjs']
            : id.includes('EXAMPLE')
              ? ['src/agent/examples.mjs', 'src/agent.mjs']
              : id.includes('TOKEN') || id.includes('CATALOG')
                ? ['src/agent/token-bench.mjs', 'src/agent/mnemonic-tokens.mjs', 'src/registry.mjs']
                : [],
    }),
  );
}

// --- Registry entry placement smoke (one requirement covering inventory) ---
requirements.push(
  req('MCG-REG-INVENTORY-117', 'spatiallang-core.registry.json', 'Registry publishes 117 object codes with unique code/id', 'implemented', {
    tests: ['test/compiler.test.mjs', 'test/conformance-ledger.test.mjs'],
    implementation: ['spec/spatiallang-core.registry.json', 'src/registry.mjs'],
    phase: 2,
    gate: 'B',
    evidence: [`count=${registry.entries.length}`],
  }),
);
requirements.push(
  req('MCG-REG-PLACE-ALL-CODES', 'SPATIALLANG_V3_SPEC.md#11', 'Every registry object code has a placement-and-compile test', 'implemented', {
    phase: 2,
    gate: 'B',
    tests: ['test/streaming-registry.test.mjs'],
    implementation: ['spec/spatiallang-core.registry.json', 'src/mtl/compiler.mjs'],
  }),
);

// --- Pipeline stages ---
const stages = [
  ['decode', 'implemented'],
  ['parse', 'implemented'],
  ['registry-validation', 'implemented'],
  ['semantic-validation', 'implemented'],
  ['world-state', 'implemented'],
  ['pcg-expansion', 'implemented'],
  ['reference-resolution', 'implemented'],
  ['selector-resolution', 'implemented'],
  ['deltas-materials-relations', 'implemented'],
  ['timeline-cameras', 'implemented'],
  ['spatial-queries', 'implemented'],
  ['resource-planning', 'implemented'],
  ['serialization-bundle', 'implemented'],
];
for (const [stage, status] of stages) {
  requirements.push(
    req(`MCG-PIPE-${stage.toUpperCase()}`, 'Delivery plan Phase 1', `Compiler stage: ${stage}`, status, {
      phase: 1,
      gate: 'B',
      implementation: ['src/mtl/pipeline.mjs', 'src/mtl/compiler.mjs'],
      tests: ['test/pipeline-runtime.test.mjs'],
    }),
  );
}

requirements.sort((a, b) => a.id.localeCompare(b.id));

const counts = { missing: 0, partial: 0, implemented: 0, certified: 0 };
for (const r of requirements) counts[r.status] = (counts[r.status] ?? 0) + 1;
const weight = { missing: 0, partial: 0.45, implemented: 0.85, certified: 1 };
let score = 0;
for (const r of requirements) score += weight[r.status] ?? 0;
const completeness = Math.round((1000 * score) / requirements.length) / 10;

const matrix = {
  format: 'spatiallang-conformance-matrix',
  formatVersion: '0.1.1',
  project: 'SpatialLang',
  wireRevision: '0.1.1',
  generatedAt: new Date().toISOString(),
  normativeDecisionsDoc: 'spec/NORMATIVE_DECISIONS.md',
  ruleContracts: 'spec/rule-contracts.json',
  resolutionManifestSchema: 'spec/resolution-manifest.schema.json',
  deliveryGates: {
    A: 'Frozen contracts and complete conformance matrix',
    B: 'Fully conforming language processor',
    C: 'Real world-state round trip',
    D: 'Complete deterministic PCG engine',
    E: 'Spatial truth, acts, cameras, and motion',
    F: 'Production renderer and all outputs',
    G: 'Enforced low-RAM/security profile',
    H: 'Validated agent economics and release certification',
  },
  summary: {
    total: requirements.length,
    ...counts,
    estimatedCompletenessPercent: completeness,
    note: 'Percent is ledger-weighted status, not marketing progress.',
  },
  requirements,
};

await writeFile(OUT, JSON.stringify(matrix, null, 2) + '\n', 'utf8');
console.log(`Wrote ${requirements.length} requirements → ${OUT}`);
console.log(JSON.stringify(matrix.summary, null, 2));
