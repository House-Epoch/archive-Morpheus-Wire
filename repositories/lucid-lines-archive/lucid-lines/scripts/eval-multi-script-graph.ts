/**
 * Multi-script graph quality evaluation (deterministic path, no LLM).
 *
 * Usage: npx tsx scripts/eval-multi-script-graph.ts
 */
import { existsSync, readFileSync, writeFileSync, mkdirSync } from 'fs';
import { join, dirname, basename } from 'path';
import { fileURLToPath } from 'url';

import { parseScriptAuto } from '../src/context_engine/extraction/scene-parser.js';
import { fastExtractEntities } from '../src/context_engine/extraction/fast-extract.js';
import { runResolve } from '../src/context_engine/extraction/resolve-pipeline.js';
import { gateEntitiesDeterministic } from '../src/context_engine/extraction/deterministic-entity-gate.js';
import { buildGraph } from '../src/context_engine/enrichment/graph-builder.js';
import {
  buildDeterministicStoryThreadCandidates,
  buildFallbackStoryThreads,
  type ThreadSynthesisScene,
  type ThreadSynthesisEntity,
} from '../src/services/thread-synthesis.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const root = join(__dirname, '..');

interface ScriptCase {
  id: string;
  path: string;
  projectTitle: string;
  formatHint?: string;
  /** Ground-truth characters (name or alias substring match) */
  gtChars: string[];
  gtLocs?: string[];
  gtFactions?: string[];
  /** Words that must NOT appear as entities */
  mustNot?: string[];
  /** Expected cast co-occurrence pairs */
  coreEdges?: [string, string][];
}

const CASES: ScriptCase[] = [
  {
    id: 'meridian-fountain',
    path: join(root, 'test-scripts', 'master-seed-test.fountain'),
    projectTitle: 'Meridian',
    gtChars: ['Vasquez', 'Kessler', 'Rook', 'Tanaka', 'Osei'],
    gtLocs: ['Meridian Station', 'Underdeck', 'Southern Reach'],
    mustNot: ['Tonight', 'Options', 'Silence', 'Because'],
    coreEdges: [
      ['Vasquez', 'Kessler'],
      ['Rook', 'Tanaka'],
      ['Rook', 'Osei'],
      ['Vasquez', 'Rook'],
    ],
  },
  {
    id: 'night-bus-fountain',
    path: join(root, 'test-scripts', 'short-night-bus.fountain'),
    projectTitle: 'Night Bus',
    gtChars: ['Maya', 'Jordan', 'Alvarez', 'Holt'],
    gtLocs: ['Harbor Station', 'Pike'],
    mustNot: ['Tonight', 'Great', 'Thank'],
    coreEdges: [
      ['Maya', 'Jordan'],
      ['Maya', 'Holt'],
      ['Jordan', 'Holt'],
    ],
  },
  {
    id: 'flower-courtesan-pitch',
    path: join(root, 'archived', 'poc', 'scripts', 'pitch-flower-courtesan.md'),
    projectTitle: 'Flower Courtesan',
    gtChars: ['Mei', 'Lin', 'Chou', 'Zhao', 'Min Zhu'],
    gtLocs: ['Lu Xian', 'Flower Shop'],
    mustNot: ['Tonight', 'Freedom'],
    coreEdges: [
      ['Mei', 'Lin'],
      ['Mei', 'Min Zhu'],
    ],
  },
  {
    id: 'inter-knotted-ep1',
    path: 'C:/Users/Nikoles/Dropbox/Inter_Knotted/ep1.txt',
    projectTitle: 'Inter Knotted',
    gtChars: ['Lyra', 'Petey', 'Lyron', 'Masles', 'Ssiwo', 'Watanabe'],
    gtLocs: ['Earth', 'Japan', 'Tokyo'],
    gtFactions: ['Magla Coalition'],
    mustNot: ['Tonight', 'Thirty', 'Wait', 'Japanese'],
    coreEdges: [
      ['Lyra', 'Lyron'],
      ['Lyra', 'Masles'],
      ['Lyra', 'Ssiwo'],
      ['Petey', 'Watanabe'],
    ],
  },
  {
    id: 'inter-knotted-ep3-short',
    path: 'C:/Users/Nikoles/Dropbox/Inter_Knotted/Ep3.txt',
    projectTitle: 'Inter Knotted',
    gtChars: ['Lyra', 'Petey', 'Lucy', 'Saber', 'Himawri', 'Wanatabe'],
    gtLocs: [],
    mustNot: ['Tonight', 'During', 'Meanwhile'],
    coreEdges: [
      ['Lyra', 'Lucy'],
      ['Lyra', 'Petey'],
      ['Lucy', 'Saber'],
    ],
  },
  {
    id: 'power-rangers-rough',
    path: 'C:/Users/Nikoles/Dropbox/01.Nik/Power Rangers/rough draft.txt',
    projectTitle: 'Power Rangers Solstice',
    // Conversational brainstorm notes — noisy source on purpose
    gtChars: ['Zane', 'Rita', 'Tommy', 'Alex'],
    gtLocs: [],
    mustNot: ['Tonight', 'Anyway', 'Okay', 'Sorry'],
    coreEdges: [],
  },
];

function norm(s: string): string {
  return s
    .toLowerCase()
    .replace(/^(the|a|an)\s+/i, '')
    .replace(/[^\w\s'-]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function hasEntity(
  seeds: { name: string; aliases?: string[] }[],
  target: string,
): boolean {
  const t = norm(target);
  return seeds.some((s) => {
    if (norm(s.name).includes(t) || t.includes(norm(s.name))) return true;
    return (s.aliases ?? []).some((a) => norm(a).includes(t) || t.includes(norm(a)));
  });
}

function findSeed(
  seeds: { name: string; aliases?: string[]; entityType: string }[],
  target: string,
) {
  const t = norm(target);
  return seeds.find(
    (s) =>
      norm(s.name).includes(t) ||
      t.includes(norm(s.name)) ||
      (s.aliases ?? []).some((a) => norm(a).includes(t) || t.includes(norm(a))),
  );
}

function pct(n: number): string {
  return `${(n * 100).toFixed(0)}%`;
}

function evaluateCase(c: ScriptCase) {
  if (!existsSync(c.path)) {
    return { id: c.id, skipped: true, reason: `missing: ${c.path}` };
  }

  const rawText = readFileSync(c.path, 'utf-8');
  const [format, scenes] = parseScriptAuto(rawText);
  const fast = fastExtractEntities(scenes, rawText, c.projectTitle);
  const rawGraph = buildGraph(scenes);

  const graphEdges: Record<string, Set<string>> = {};
  for (const e of rawGraph.edges) {
    if (!graphEdges[e.source]) graphEdges[e.source] = new Set();
    if (!graphEdges[e.target]) graphEdges[e.target] = new Set();
    graphEdges[e.source].add(e.target);
    graphEdges[e.target].add(e.source);
  }

  const resolved = runResolve(
    fast.map((e) => ({
      name: e.name,
      mentionCount: e.mentionCount,
      contexts: [] as string[],
      entityType: e.suggestedType === 'unknown' ? 'character' : e.suggestedType,
    })),
    rawText,
    { minMentions: 2, confirmThreshold: 0.65, graphEdges },
  );

  const confirmed = resolved.confirmed.filter(
    (x) => x.deducedType !== 'noise' && x.deducedType !== 'partial',
  );

  const seedsIn = (confirmed.length > 0 ? confirmed : fast).map((x) => {
    const fastHit = fast.find((f) => f.name.toLowerCase() === x.name.toLowerCase());
    const t = 'deducedType' in x ? x.deducedType : fastHit?.suggestedType ?? 'character';
    const entityType =
      t === 'location' || t === 'faction' || t === 'prop' || t === 'world' ? t : 'character';
    return {
      name: x.name,
      entityType: entityType as 'character' | 'location' | 'faction' | 'prop' | 'world',
      mentionCount: fastHit?.mentionCount ?? ('mentionCount' in x ? x.mentionCount : 2),
      confidence: 'confidence' in x ? x.confidence : fastHit?.confidence ?? 0.7,
      aliases: fastHit?.aliases ?? [],
    };
  });

  const gated = gateEntitiesDeterministic(rawText, seedsIn);
  const seeds = gated.seeds;

  // Character / location / faction recall
  const charFound = c.gtChars.filter((g) => hasEntity(seeds, g));
  const charMissed = c.gtChars.filter((g) => !hasEntity(seeds, g));
  const locFound = (c.gtLocs ?? []).filter((g) => hasEntity(seeds, g));
  const locMissed = (c.gtLocs ?? []).filter((g) => !hasEntity(seeds, g));
  const facFound = (c.gtFactions ?? []).filter((g) => hasEntity(seeds, g));
  const facMissed = (c.gtFactions ?? []).filter((g) => !hasEntity(seeds, g));

  const gtAll = [...c.gtChars, ...(c.gtLocs ?? []), ...(c.gtFactions ?? [])];
  let tp = 0;
  let fp = 0;
  const fps: string[] = [];
  for (const s of seeds) {
    const hit = gtAll.some(
      (g) =>
        norm(s.name).includes(norm(g)) ||
        norm(g).includes(norm(s.name)) ||
        (s.aliases ?? []).some((a) => norm(a).includes(norm(g)) || norm(g).includes(norm(a))),
    );
    if (hit) tp += 1;
    else {
      fp += 1;
      fps.push(`${s.name} (${s.entityType})`);
    }
  }
  const fn = charMissed.length + locMissed.length + facMissed.length;
  const precision = seeds.length === 0 ? 0 : tp / seeds.length;
  const recall = gtAll.length === 0 ? 1 : (gtAll.length - fn) / gtAll.length;
  const f1 = precision + recall === 0 ? 0 : (2 * precision * recall) / (precision + recall);

  const noiseLeaked = (c.mustNot ?? []).filter((n) =>
    seeds.some((s) => norm(s.name) === norm(n)),
  );

  // Projected co-occurrence among gated seeds
  const edgeMap = new Map<string, { a: string; b: string; w: number }>();
  for (const scene of scenes) {
    const hay = [
      ...(scene.characters_present ?? []),
      scene.location ?? '',
      scene.action_description ?? '',
      scene.raw_text ?? '',
    ]
      .join(' ')
      .toLowerCase();
    const present = seeds.filter((s) =>
      [s.name, ...(s.aliases ?? [])].some((n) => hay.includes(n.toLowerCase())),
    );
    for (let i = 0; i < present.length; i++) {
      for (let j = i + 1; j < present.length; j++) {
        const key = [norm(present[i].name), norm(present[j].name)].sort().join('|');
        const prev = edgeMap.get(key);
        if (prev) prev.w += 1;
        else edgeMap.set(key, { a: present[i].name, b: present[j].name, w: 1 });
      }
    }
  }
  const edges = [...edgeMap.values()];

  let edgeHits = 0;
  const edgeMisses: string[] = [];
  for (const [a, b] of c.coreEdges ?? []) {
    const hit = edges.some((e) => {
      const forms = [norm(e.a), norm(e.b)];
      const ha = forms.some((f) => f.includes(norm(a)) || norm(a).includes(f));
      const hb = forms.some((f) => f.includes(norm(b)) || norm(b).includes(f));
      return ha && hb;
    });
    if (hit) edgeHits += 1;
    else edgeMisses.push(`${a}↔${b}`);
  }
  const edgeRecall =
    !c.coreEdges || c.coreEdges.length === 0 ? null : edgeHits / c.coreEdges.length;

  // Thread candidates
  const synthScenes: ThreadSynthesisScene[] = scenes.map((scene, index) => {
    const hay = [scene.raw_text ?? '', scene.action_description ?? ''].join(' ').toLowerCase();
    const present = seeds.filter((s) =>
      [s.name, ...(s.aliases ?? [])].some((n) => hay.includes(n.toLowerCase())),
    );
    return {
      scenePointId: `s${index}`,
      sceneNumber: index + 1,
      title: scene.scene_heading || `Scene ${index + 1}`,
      summary: null,
      locationNames: present.filter((p) => p.entityType === 'location').map((p) => p.name),
      characterNames: present.filter((p) => p.entityType === 'character').map((p) => p.name),
      nonCharacterNames: present
        .filter((p) => p.entityType !== 'character' && p.entityType !== 'world')
        .map((p) => p.name),
      entityNames: present.map((p) => p.name),
      beatLines: [],
    };
  });
  const synthEntities: ThreadSynthesisEntity[] = seeds.map((s, i) => ({
    id: `e${i}`,
    name: s.name,
    entityType: s.entityType,
  }));
  const candidates = buildDeterministicStoryThreadCandidates(synthScenes, synthEntities, 8);
  const storyThreads = buildFallbackStoryThreads(candidates, 6);
  const charArcCount = seeds.filter((s) => s.entityType === 'character').length;

  const rawNodes = Object.keys(rawGraph.nodes).length;
  const rawNoiseRate =
    rawNodes === 0
      ? 0
      : Object.keys(rawGraph.nodes).filter(
          (n) => !gtAll.some((g) => norm(n).includes(norm(g)) || norm(g).includes(norm(n))),
        ).length / rawNodes;

  // Composite score (when GT present)
  const overall =
    gtAll.length === 0
      ? Math.round(50 + Math.min(40, seeds.length * 2) - noiseLeaked.length * 10)
      : Math.round(
          100 *
            (0.4 * f1 +
              0.25 * (charFound.length / Math.max(1, c.gtChars.length)) +
              0.15 * (edgeRecall ?? 0.7) +
              0.1 * (1 - Math.min(1, noiseLeaked.length / 3)) +
              0.1 * Math.min(1, (charArcCount + storyThreads.length) / 6)),
        );

  return {
    id: c.id,
    skipped: false,
    file: basename(c.path),
    format,
    sceneCount: scenes.length,
    chars: rawText.length,
    pipeline: {
      fast: fast.length,
      resolveConfirmed: confirmed.length,
      gated: seeds.length,
      rawGraphNodes: rawNodes,
      projectedEdges: edges.length,
      storyThreads: storyThreads.length,
      charArcs: charArcCount,
    },
    quality: {
      precision,
      recall,
      f1,
      charRecall: `${charFound.length}/${c.gtChars.length}`,
      charMissed,
      locRecall:
        (c.gtLocs ?? []).length === 0
          ? 'n/a'
          : `${locFound.length}/${c.gtLocs!.length}`,
      locMissed,
      facRecall:
        (c.gtFactions ?? []).length === 0
          ? 'n/a'
          : `${facFound.length}/${c.gtFactions!.length}`,
      facMissed,
      edgeRecall,
      edgeMisses,
      noiseLeaked,
      rawNoiseRate,
      falsePositives: fps.slice(0, 12),
      gatedSample: seeds.slice(0, 14).map((s) => `${s.name} [${s.entityType}]`),
      topEdges: edges
        .sort((a, b) => b.w - a.w)
        .slice(0, 8)
        .map((e) => `${e.a}↔${e.b} (w=${e.w})`),
      storyThreadLabels: storyThreads.map((t) => t.name),
      overall,
    },
  };
}

function main() {
  const results = CASES.map(evaluateCase);
  const active = results.filter((r) => !r.skipped) as Array<
    ReturnType<typeof evaluateCase> & { skipped: false; quality: any; pipeline: any }
  >;

  console.log('\n══════════════════════════════════════════════════════════════════');
  console.log('  MULTI-SCRIPT GRAPH QUALITY (deterministic gate, no LLM)');
  console.log('══════════════════════════════════════════════════════════════════\n');

  console.log(
    'Script'.padEnd(28) +
      'Fmt'.padEnd(12) +
      'Sc'.padStart(4) +
      ' Gat'.padStart(5) +
      '  P'.padStart(5) +
      '  R'.padStart(5) +
      '  F1'.padStart(5) +
      ' EdgeR'.padStart(7) +
      '  Score'.padStart(7),
  );
  console.log('-'.repeat(78));

  for (const r of results) {
    if (r.skipped) {
      console.log(`${r.id.padEnd(28)} SKIP — ${(r as any).reason}`);
      continue;
    }
    const q = r.quality;
    console.log(
      r.id.padEnd(28) +
        String(r.format).padEnd(12) +
        String(r.sceneCount).padStart(4) +
        String(r.pipeline.gated).padStart(5) +
        pct(q.precision).padStart(5) +
        pct(q.recall).padStart(5) +
        pct(q.f1).padStart(5) +
        (q.edgeRecall == null ? '   n/a' : pct(q.edgeRecall)).padStart(7) +
        String(q.overall).padStart(7),
    );
  }

  console.log('\n── Per-script detail ──\n');
  for (const r of active) {
    const q = r.quality;
    console.log(`▸ ${r.id}  (${r.file}, ${r.format}, ${r.sceneCount} scenes)`);
    console.log(
      `  pipeline: fast=${r.pipeline.fast} → resolve=${r.pipeline.resolveConfirmed} → gated=${r.pipeline.gated} | edges=${r.pipeline.projectedEdges} | threads=${r.pipeline.storyThreads}+${r.pipeline.charArcs} arcs`,
    );
    console.log(
      `  chars ${q.charRecall}${q.charMissed.length ? ' miss=[' + q.charMissed.join(', ') + ']' : ''}`,
    );
    if (q.locRecall !== 'n/a') {
      console.log(
        `  locs  ${q.locRecall}${q.locMissed.length ? ' miss=[' + q.locMissed.join(', ') + ']' : ''}`,
      );
    }
    if (q.noiseLeaked.length) console.log(`  noise leaked: ${q.noiseLeaked.join(', ')}`);
    if (q.edgeMisses?.length) console.log(`  edge misses: ${q.edgeMisses.join(' | ')}`);
    console.log(`  gated: ${q.gatedSample.join('; ')}`);
    if (q.topEdges.length) console.log(`  top edges: ${q.topEdges.join(' · ')}`);
    if (q.falsePositives.length) {
      console.log(`  extra (vs GT, not always wrong): ${q.falsePositives.join('; ')}`);
    }
    console.log(`  score: ${q.overall}/100  F1=${pct(q.f1)}  rawNoise=${pct(q.rawNoiseRate)}`);
    console.log('');
  }

  const scores = active.map((r) => r.quality.overall as number);
  const avg = scores.reduce((a, b) => a + b, 0) / Math.max(1, scores.length);
  console.log('══════════════════════════════════════════════════════════════════');
  console.log(
    `  AVERAGE SCORE: ${avg.toFixed(0)}/100 across ${active.length} scripts`,
  );
  console.log(
    `  Clean scripts (fountain/pitch/ep1): focus on those with structured writing.`,
  );
  console.log(
    `  Rough conversational notes (power-rangers) stress-test noise handling.`,
  );
  console.log('══════════════════════════════════════════════════════════════════\n');

  const outDir = join(root, 'test', 'extraction', 'output');
  mkdirSync(outDir, { recursive: true });
  const outPath = join(outDir, 'multi-script-graph-quality.json');
  writeFileSync(outPath, JSON.stringify({ average: avg, results }, null, 2));
  console.log(`Report: ${outPath}`);
}

main();
