/**
 * Quality evaluation: deterministic ingest → gated entities → graph
 * against ep1 ground truth. Writes a report JSON + console scorecard.
 *
 * Usage: npx tsx scripts/eval-ep1-graph-quality.ts
 */
import { existsSync, readFileSync, writeFileSync, mkdirSync } from 'fs';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';

import { parseScriptAuto } from '../src/context_engine/extraction/scene-parser.js';
import { fastExtractEntities } from '../src/context_engine/extraction/fast-extract.js';
import { runResolve } from '../src/context_engine/extraction/resolve-pipeline.js';
import { gateEntitiesDeterministic } from '../src/context_engine/extraction/deterministic-entity-gate.js';
import { buildGraph } from '../src/context_engine/enrichment/graph-builder.js';

const __dirname = dirname(fileURLToPath(import.meta.url));

const EP1_CANDIDATES = [
  'C:/Users/Nikoles/Dropbox/Inter_Knotted/ep1.txt',
  join(__dirname, '..', 'test-scripts', 'ep1.txt'),
];

/** Ground truth for ep1 prose only (chapter source, not full season bible). */
const GT = {
  characters: [
    { name: 'Lyra', aliases: [] as string[] },
    { name: 'Petey', aliases: [] },
    { name: 'Lyron', aliases: ['Commander Lyron Alsire', 'Lyron Alsire', 'Alsire'] },
    { name: 'Masles', aliases: [] },
    { name: 'Ssiwo', aliases: [] },
    { name: 'Watanabe', aliases: ['Dr. Watanabe', 'Dr. Watanabe Watanabe'] },
  ],
  locations: [
    { name: 'Earth', aliases: [] as string[] },
    { name: 'Japan', aliases: [] },
    { name: 'Tokyo', aliases: [] },
    { name: 'Starlight Weaver', aliases: ['Starlight', 'Weaver'] },
  ],
  factions: [
    { name: 'Magla Coalition', aliases: ['The Magla Coalition', 'Magla', 'Magna Coalition'] },
  ],
  /** Expected true co-occurrence pairs (unordered) among main cast */
  trueEdges: [
    ['Lyra', 'Lyron'],
    ['Lyra', 'Masles'],
    ['Lyra', 'Ssiwo'],
    ['Lyron', 'Masles'],
    ['Lyron', 'Ssiwo'],
    ['Masles', 'Ssiwo'],
    ['Petey', 'Watanabe'], // narrative reference in ch2
    ['Lyra', 'Earth'],
    ['Lyron', 'Earth'],
    ['Watanabe', 'Earth'],
    ['Petey', 'Earth'],
    ['Lyra', 'Starlight Weaver'],
    ['Lyron', 'Starlight Weaver'],
  ],
  mustNotAppear: [
    'Tonight', 'Thirty', 'Wait', 'Three', 'Six', 'Hello', 'World',
    'Japanese', 'Thank', 'Yes', 'Can', 'Way', 'Well', 'Though',
  ],
};

function readEp1(): string {
  for (const p of EP1_CANDIDATES) {
    if (existsSync(p)) return readFileSync(p, 'utf-8');
  }
  throw new Error(`ep1 not found: ${EP1_CANDIDATES.join(', ')}`);
}

function norm(s: string): string {
  return s
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/^(the|a|an)\s+/i, '')
    .replace(/[^\w\s'-]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function entityKeySet(entities: { name: string; aliases?: string[] }[]): Map<string, string> {
  /** map of every surface form → canonical name */
  const map = new Map<string, string>();
  for (const e of entities) {
    map.set(norm(e.name), e.name);
    for (const a of e.aliases ?? []) map.set(norm(a), e.name);
  }
  return map;
}

function matchGt(
  gtList: { name: string; aliases: string[] }[],
  extracted: { name: string; aliases?: string[]; entityType?: string }[],
): { found: string[]; missed: string[]; matchedAs: Record<string, string> } {
  const surfaces = entityKeySet(extracted);
  const found: string[] = [];
  const missed: string[] = [];
  const matchedAs: Record<string, string> = {};

  for (const gt of gtList) {
    const candidates = [gt.name, ...gt.aliases].map(norm);
    let hit: string | undefined;
    for (const c of candidates) {
      if (surfaces.has(c)) {
        hit = surfaces.get(c);
        break;
      }
    }
    // partial: any surface contains or is contained by gt name
    if (!hit) {
      for (const [surface, canon] of surfaces) {
        if (candidates.some((c) => surface.includes(c) || c.includes(surface))) {
          hit = canon;
          break;
        }
      }
    }
    if (hit) {
      found.push(gt.name);
      matchedAs[gt.name] = hit;
    } else {
      missed.push(gt.name);
    }
  }
  return { found, missed, matchedAs };
}

function precisionRecall(tp: number, fp: number, fn: number) {
  const precision = tp + fp === 0 ? 0 : tp / (tp + fp);
  const recall = tp + fn === 0 ? 0 : tp / (tp + fn);
  const f1 = precision + recall === 0 ? 0 : (2 * precision * recall) / (precision + recall);
  return { precision, recall, f1 };
}

function edgeKey(a: string, b: string): string {
  return [norm(a), norm(b)].sort().join('|||');
}

function resolveToGt(
  name: string,
  gtSurfaces: Map<string, string>,
): string | null {
  const n = norm(name);
  if (gtSurfaces.has(n)) return gtSurfaces.get(n)!;
  for (const [surface, canon] of gtSurfaces) {
    if (n.includes(surface) || surface.includes(n)) return canon;
  }
  return null;
}

function main() {
  const rawText = readEp1();
  const projectTitle = 'Inter Knotted'; // only for title-word filter; not baked into gate rules
  const [format, scenes] = parseScriptAuto(rawText);

  const fast = fastExtractEntities(scenes, rawText, projectTitle);
  const rawGraph = buildGraph(scenes);

  // Resolve + gate (mirrors bootstrap phase-1)
  const graphEdges: Record<string, Set<string>> = {};
  for (const edge of rawGraph.edges) {
    if (!graphEdges[edge.source]) graphEdges[edge.source] = new Set();
    if (!graphEdges[edge.target]) graphEdges[edge.target] = new Set();
    graphEdges[edge.source].add(edge.target);
    graphEdges[edge.target].add(edge.source);
  }

  const resolveResult = runResolve(
    fast.map((e) => ({
      name: e.name,
      mentionCount: e.mentionCount,
      contexts: [] as string[],
      entityType: e.suggestedType === 'unknown' ? 'character' : e.suggestedType,
    })),
    rawText,
    { minMentions: 2, confirmThreshold: 0.65, graphEdges },
  );

  const confirmed = resolveResult.confirmed.filter(
    (c) => c.deducedType !== 'noise' && c.deducedType !== 'partial',
  );

  const seeds = (confirmed.length > 0 ? confirmed : fast).map((c) => {
    const name = 'name' in c ? c.name : (c as { name: string }).name;
    const fastHit = fast.find((f) => f.name.toLowerCase() === name.toLowerCase());
    const type =
      'deducedType' in c
        ? (c.deducedType as string)
        : (fastHit?.suggestedType ?? 'character');
    const entityType =
      type === 'location' || type === 'faction' || type === 'prop' || type === 'world'
        ? type
        : 'character';
    return {
      name,
      entityType: entityType as 'character' | 'location' | 'faction' | 'prop' | 'world',
      mentionCount: fastHit?.mentionCount ?? ('mentionCount' in c ? (c as { mentionCount: number }).mentionCount : 2),
      confidence: 'confidence' in c ? (c as { confidence: number }).confidence : fastHit?.confidence ?? 0.7,
      aliases: fastHit?.aliases ?? [],
    };
  });

  const gated = gateEntitiesDeterministic(rawText, seeds);

  // ── Entity quality vs GT ──────────────────────────────────────────────────
  const chars = matchGt(GT.characters, gated.seeds.filter((s) => s.entityType === 'character'));
  const locs = matchGt(
    GT.locations,
    gated.seeds.filter((s) => s.entityType === 'location' || s.entityType === 'world'),
  );
  // locations may also match if typed wrong — also check all seeds for recall
  const locsAny = matchGt(GT.locations, gated.seeds);
  const factions = matchGt(
    GT.factions,
    gated.seeds.filter((s) => s.entityType === 'faction'),
  );
  const factionsAny = matchGt(GT.factions, gated.seeds);

  const allGtNames = [
    ...GT.characters.map((g) => g.name),
    ...GT.locations.map((g) => g.name),
    ...GT.factions.map((g) => g.name),
  ];
  const allGtSurfaces = entityKeySet([
    ...GT.characters,
    ...GT.locations,
    ...GT.factions,
  ]);

  // TP = extracted that match some GT; FP = extracted that match no GT
  let tp = 0;
  let fp = 0;
  const falsePositives: string[] = [];
  const truePositives: string[] = [];
  for (const seed of gated.seeds) {
    const hit = resolveToGt(seed.name, allGtSurfaces);
    if (hit) {
      tp += 1;
      truePositives.push(`${seed.name} → ${hit} (${seed.entityType})`);
    } else {
      // also check aliases
      const aliasHit = (seed.aliases ?? []).some((a) => resolveToGt(a, allGtSurfaces));
      if (aliasHit) {
        tp += 1;
        truePositives.push(`${seed.name} (via alias) (${seed.entityType})`);
      } else {
        fp += 1;
        falsePositives.push(`${seed.name} (${seed.entityType}, m=${seed.mentionCount})`);
      }
    }
  }
  const fn = allGtNames.filter((gt) => {
    return !gated.seeds.some(
      (s) =>
        resolveToGt(s.name, allGtSurfaces) === gt ||
        (s.aliases ?? []).some((a) => resolveToGt(a, allGtSurfaces) === gt) ||
        norm(s.name).includes(norm(gt)) ||
        norm(gt).includes(norm(s.name)),
    );
  });
  // recompute FN properly
  const foundGt = new Set<string>();
  for (const seed of gated.seeds) {
    const hit = resolveToGt(seed.name, allGtSurfaces);
    if (hit) foundGt.add(hit);
    for (const a of seed.aliases ?? []) {
      const ah = resolveToGt(a, allGtSurfaces);
      if (ah) foundGt.add(ah);
    }
    // partial
    for (const gt of allGtNames) {
      if (norm(seed.name).includes(norm(gt)) || norm(gt).includes(norm(seed.name))) {
        foundGt.add(gt);
      }
    }
  }
  const missedGt = allGtNames.filter((g) => !foundGt.has(g));
  const entityScores = precisionRecall(foundGt.size, fp, missedGt.length);

  // Noise leakage
  const noiseLeaked = GT.mustNotAppear.filter((n) =>
    gated.seeds.some((s) => norm(s.name) === norm(n)),
  );

  // Type accuracy among matched entities
  const typeChecks: { name: string; expected: string; actual: string; ok: boolean }[] = [];
  for (const gt of GT.characters) {
    const seed = gated.seeds.find(
      (s) => resolveToGt(s.name, allGtSurfaces) === gt.name || norm(s.name).includes(norm(gt.name)),
    );
    if (seed) {
      typeChecks.push({
        name: gt.name,
        expected: 'character',
        actual: seed.entityType,
        ok: seed.entityType === 'character',
      });
    }
  }
  for (const gt of GT.locations) {
    const seed = gated.seeds.find(
      (s) =>
        resolveToGt(s.name, allGtSurfaces) === gt.name ||
        norm(s.name) === norm(gt.name) ||
        norm(s.name).includes(norm(gt.name)),
    );
    if (seed) {
      typeChecks.push({
        name: gt.name,
        expected: 'location',
        actual: seed.entityType,
        ok: seed.entityType === 'location' || seed.entityType === 'world',
      });
    }
  }
  for (const gt of GT.factions) {
    const seed = gated.seeds.find(
      (s) =>
        resolveToGt(s.name, allGtSurfaces) === gt.name ||
        /coalition/i.test(s.name),
    );
    if (seed) {
      typeChecks.push({
        name: gt.name,
        expected: 'faction',
        actual: seed.entityType,
        ok: seed.entityType === 'faction',
      });
    }
  }
  const typeAccuracy =
    typeChecks.length === 0 ? 0 : typeChecks.filter((t) => t.ok).length / typeChecks.length;

  // ── Graph quality ─────────────────────────────────────────────────────────
  // Project raw scene co-occurrence onto gated entity set (what bootstrap should seed)
  const gatedNames = gated.seeds.map((s) => s.name);
  const gatedNormToCanon = new Map(gated.seeds.map((s) => [norm(s.name), s.name]));
  for (const s of gated.seeds) {
    for (const a of s.aliases ?? []) gatedNormToCanon.set(norm(a), s.name);
  }

  function mapToGated(name: string): string | null {
    const n = norm(name);
    if (gatedNormToCanon.has(n)) return gatedNormToCanon.get(n)!;
    for (const [surface, canon] of gatedNormToCanon) {
      if (n.includes(surface) || surface.includes(n)) return canon;
    }
    return null;
  }

  // Scene-level co-occurrence among gated entities only
  const cooccur = new Map<string, { a: string; b: string; weight: number; scenes: number[] }>();
  for (const scene of scenes) {
    const present = new Set<string>();
    for (const c of scene.characters_present) {
      const g = mapToGated(c);
      if (g) present.add(g);
    }
    // also scan raw text of scene for gated entity mentions
    const hay = (scene.raw_text ?? scene.action_description ?? '').toLowerCase();
    for (const seed of gated.seeds) {
      const terms = [seed.name, ...(seed.aliases ?? [])];
      if (terms.some((t) => hay.includes(t.toLowerCase()))) present.add(seed.name);
    }
    const list = [...present];
    for (let i = 0; i < list.length; i++) {
      for (let j = i + 1; j < list.length; j++) {
        const key = edgeKey(list[i], list[j]);
        const existing = cooccur.get(key);
        if (existing) {
          existing.weight += 1;
          existing.scenes.push(scene.scene_number);
        } else {
          cooccur.set(key, {
            a: list[i],
            b: list[j],
            weight: 1,
            scenes: [scene.scene_number],
          });
        }
      }
    }
  }

  const projectedEdges = [...cooccur.values()].sort((x, y) => y.weight - x.weight);

  // Score expected edges
  const gtEdgeSet = new Set(GT.trueEdges.map(([a, b]) => edgeKey(a, b)));
  // map GT edge endpoints through found entities
  let edgeTp = 0;
  let edgeFn = 0;
  const edgeHits: string[] = [];
  const edgeMisses: string[] = [];
  for (const [a, b] of GT.trueEdges) {
    const key = edgeKey(a, b);
    // find if any projected edge maps to this pair via GT surfaces
    const hit = projectedEdges.some((e) => {
      const ea = resolveToGt(e.a, allGtSurfaces) ?? e.a;
      const eb = resolveToGt(e.b, allGtSurfaces) ?? e.b;
      return edgeKey(ea, eb) === key || edgeKey(e.a, e.b) === key;
    });
    // also direct name match
    const hit2 = projectedEdges.some((e) => edgeKey(e.a, e.b) === key);
    if (hit || hit2) {
      edgeTp += 1;
      edgeHits.push(`${a} ↔ ${b}`);
    } else {
      edgeFn += 1;
      edgeMisses.push(`${a} ↔ ${b}`);
    }
  }

  // FP edges: both endpoints in GT but pair not expected, OR one endpoint not in GT
  let edgeFp = 0;
  const edgeFalse: string[] = [];
  for (const e of projectedEdges) {
    const ea = resolveToGt(e.a, allGtSurfaces);
    const eb = resolveToGt(e.b, allGtSurfaces);
    if (ea && eb) {
      const key = edgeKey(ea, eb);
      if (!gtEdgeSet.has(key) && ea !== eb) {
        // not necessarily FP — GT edge list is incomplete. Count as "extra true-ish"
        // only flag as soft-extra
      }
    } else if (!ea || !eb) {
      edgeFp += 1;
      edgeFalse.push(`${e.a} ↔ ${e.b} (w=${e.weight})`);
    }
  }

  const edgeScores = precisionRecall(edgeTp, edgeFn === 0 && edgeTp === 0 ? 0 : Math.max(0, projectedEdges.length - edgeTp), edgeFn);
  // better: recall on expected edges; precision = edges with both ends in GT / all edges
  const edgesBothGt = projectedEdges.filter((e) => {
    const ea = resolveToGt(e.a, allGtSurfaces);
    const eb = resolveToGt(e.b, allGtSurfaces);
    return Boolean(ea && eb && ea !== eb);
  });
  const edgePrecision = projectedEdges.length === 0 ? 0 : edgesBothGt.length / projectedEdges.length;
  const edgeRecall = GT.trueEdges.length === 0 ? 0 : edgeTp / GT.trueEdges.length;
  const edgeF1 =
    edgePrecision + edgeRecall === 0
      ? 0
      : (2 * edgePrecision * edgeRecall) / (edgePrecision + edgeRecall);

  // Raw graph pollution (pre-gate)
  const rawNodeNames = Object.keys(rawGraph.nodes);
  const rawNoiseNodes = rawNodeNames.filter((n) => !resolveToGt(n, allGtSurfaces) && !mapToGated(n));
  const rawNoiseRate = rawNodeNames.length === 0 ? 0 : rawNoiseNodes.length / rawNodeNames.length;

  // ── Scorecard ─────────────────────────────────────────────────────────────
  const scorecard = {
    source: 'ep1.txt',
    format,
    sceneCount: scenes.length,
    pipeline: {
      fastEntityCount: fast.length,
      resolveConfirmed: confirmed.length,
      gatedEntityCount: gated.seeds.length,
      rawGraphNodes: rawNodeNames.length,
      rawGraphEdges: rawGraph.edges.length,
      projectedGraphEdges: projectedEdges.length,
    },
    entityQuality: {
      ...entityScores,
      foundGt: [...foundGt],
      missedGt,
      falsePositives,
      truePositives,
      noiseLeaked,
      characterRecall: chars.found.length / GT.characters.length,
      locationRecall: locsAny.found.length / GT.locations.length,
      factionRecall: factionsAny.found.length / GT.factions.length,
      typeAccuracy,
      typeChecks,
      characters: chars,
      locations: locsAny,
      factions: factionsAny,
    },
    graphQuality: {
      expectedEdgeRecall: edgeRecall,
      endpointPrecision: edgePrecision, // fraction of edges whose both ends are GT entities
      edgeF1,
      expectedEdgeHits: edgeHits,
      expectedEdgeMisses: edgeMisses,
      edgesWithNonGtEndpoint: edgeFalse.slice(0, 30),
      topProjectedEdges: projectedEdges.slice(0, 25).map((e) => ({
        a: e.a,
        b: e.b,
        weight: e.weight,
        scenes: e.scenes,
        bothGt: Boolean(resolveToGt(e.a, allGtSurfaces) && resolveToGt(e.b, allGtSurfaces)),
      })),
      rawNoiseNodeRate: rawNoiseRate,
      rawNoiseSample: rawNoiseNodes.slice(0, 20),
    },
    gatedSeeds: gated.seeds,
    overall: {
      // Simple composite 0–100
      score: Math.round(
        100 *
          (0.35 * entityScores.f1 +
            0.25 * (chars.found.length / GT.characters.length) +
            0.15 * typeAccuracy +
            0.15 * edgeRecall +
            0.1 * edgePrecision),
      ),
    },
  };

  // Console report
  const pct = (n: number) => `${(n * 100).toFixed(1)}%`;
  console.log('\n═══════════════════════════════════════════════════════════');
  console.log('  EP1 DETERMINISTIC GRAPH QUALITY EVALUATION');
  console.log('═══════════════════════════════════════════════════════════');
  console.log(`  Format: ${format} | Scenes: ${scenes.length}`);
  console.log(`  Fast → Resolve → Gated: ${fast.length} → ${confirmed.length} → ${gated.seeds.length}`);
  console.log(`  Raw graph: ${rawNodeNames.length} nodes, ${rawGraph.edges.length} edges`);
  console.log(`  Projected (gated) graph: ${projectedEdges.length} co-occurrence edges`);
  console.log('');
  console.log('  ── Entity quality ──');
  console.log(`  Precision: ${pct(entityScores.precision)}  Recall: ${pct(entityScores.recall)}  F1: ${pct(entityScores.f1)}`);
  console.log(`  Char recall:    ${chars.found.length}/${GT.characters.length}  missed=[${chars.missed.join(', ') || 'none'}]`);
  console.log(`  Location recall:${locsAny.found.length}/${GT.locations.length}  missed=[${locsAny.missed.join(', ') || 'none'}]`);
  console.log(`  Faction recall: ${factionsAny.found.length}/${GT.factions.length}  missed=[${factionsAny.missed.join(', ') || 'none'}]`);
  console.log(`  Type accuracy:  ${pct(typeAccuracy)}`);
  console.log(`  Noise leaked:   ${noiseLeaked.length ? noiseLeaked.join(', ') : 'none'}`);
  console.log(`  False positives (${falsePositives.length}):`);
  for (const fpItem of falsePositives.slice(0, 15)) console.log(`    - ${fpItem}`);
  console.log('');
  console.log('  ── Graph quality ──');
  console.log(`  Expected edge recall: ${pct(edgeRecall)}  (${edgeTp}/${GT.trueEdges.length})`);
  console.log(`  Endpoint precision:   ${pct(edgePrecision)}  (both ends in GT)`);
  console.log(`  Edge F1 (composite):  ${pct(edgeF1)}`);
  console.log(`  Expected hits:   ${edgeHits.join(' | ') || 'none'}`);
  console.log(`  Expected misses: ${edgeMisses.join(' | ') || 'none'}`);
  console.log(`  Raw node noise rate: ${pct(rawNoiseRate)}`);
  console.log('');
  console.log('  Top projected edges:');
  for (const e of projectedEdges.slice(0, 15)) {
    const flag = resolveToGt(e.a, allGtSurfaces) && resolveToGt(e.b, allGtSurfaces) ? '✓' : '?';
    console.log(`    ${flag} ${e.a} ↔ ${e.b}  w=${e.weight}  scenes=[${e.scenes.join(',')}]`);
  }
  console.log('');
  console.log(`  ══ OVERALL SCORE: ${scorecard.overall.score}/100 ══`);
  console.log('═══════════════════════════════════════════════════════════\n');

  const outDir = join(__dirname, '..', 'test', 'extraction', 'output');
  mkdirSync(outDir, { recursive: true });
  const outPath = join(outDir, 'ep1-graph-quality-report.json');
  writeFileSync(outPath, JSON.stringify(scorecard, null, 2));
  console.log(`Report written: ${outPath}`);
}

main();
