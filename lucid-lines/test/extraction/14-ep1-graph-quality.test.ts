/**
 * TEST 14 — Graph quality thresholds on ep1 (integration fixture).
 *
 * Asserts phase-1 deterministic extract → gate → projected co-occurrence graph
 * meets minimum quality bars. Detailed scorecard via:
 *   npx tsx scripts/eval-ep1-graph-quality.ts
 */
import { describe, it, expect, beforeAll } from 'vitest';
import { existsSync, readFileSync } from 'fs';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';

import { parseScriptAuto } from '../../src/context_engine/extraction/scene-parser.js';
import { fastExtractEntities } from '../../src/context_engine/extraction/fast-extract.js';
import { runResolve } from '../../src/context_engine/extraction/resolve-pipeline.js';
import { gateEntitiesDeterministic } from '../../src/context_engine/extraction/deterministic-entity-gate.js';
import { buildGraph } from '../../src/context_engine/enrichment/graph-builder.js';

const __dirname = dirname(fileURLToPath(import.meta.url));

const EP1 = [
  'C:/Users/Nikoles/Dropbox/Inter_Knotted/ep1.txt',
  join(__dirname, '..', '..', 'test-scripts', 'ep1.txt'),
];

const GT_CHARS = ['Lyra', 'Petey', 'Lyron', 'Masles', 'Ssiwo', 'Watanabe'];
const GT_LOCS = ['Earth', 'Japan', 'Tokyo', 'Starlight Weaver'];
const GT_FACTIONS = ['Magla Coalition'];
const MUST_NOT = ['Tonight', 'Thirty', 'Wait', 'Japanese', 'Way', 'Well'];

const CORE_EDGES: [string, string][] = [
  ['Lyra', 'Lyron'],
  ['Lyra', 'Masles'],
  ['Lyra', 'Ssiwo'],
  ['Lyron', 'Masles'],
  ['Masles', 'Ssiwo'],
  ['Lyra', 'Earth'],
  ['Petey', 'Earth'],
];

function norm(s: string): string {
  return s.toLowerCase().replace(/^(the|a|an)\s+/i, '').trim();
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

function mapPresent(
  names: string[],
  seeds: { name: string; aliases?: string[] }[],
): Set<string> {
  const present = new Set<string>();
  for (const n of names) {
    for (const s of seeds) {
      const forms = [s.name, ...(s.aliases ?? [])].map(norm);
      if (forms.some((f) => norm(n).includes(f) || f.includes(norm(n)))) {
        present.add(s.name);
      }
    }
  }
  return present;
}

describe('14 — ep1 graph quality thresholds', () => {
  let rawText: string;
  let scenes: ReturnType<typeof parseScriptAuto>[1];
  let gated: ReturnType<typeof gateEntitiesDeterministic>;
  let projectedEdges: { a: string; b: string; w: number }[];
  let rawNodeCount: number;
  let rawNoiseRate: number;

  beforeAll(() => {
    const path = EP1.find((p) => existsSync(p));
    if (!path) throw new Error('ep1.txt not found');
    rawText = readFileSync(path, 'utf-8');
    const [, sc] = parseScriptAuto(rawText);
    scenes = sc;

    const fast = fastExtractEntities(scenes, rawText, 'Inter Knotted');
    const rawGraph = buildGraph(scenes);
    rawNodeCount = Object.keys(rawGraph.nodes).length;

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
      (c) => c.deducedType !== 'noise' && c.deducedType !== 'partial',
    );

    const seeds = (confirmed.length > 0 ? confirmed : fast).map((c) => {
      const fastHit = fast.find((f) => f.name.toLowerCase() === c.name.toLowerCase());
      const t = 'deducedType' in c ? c.deducedType : fastHit?.suggestedType ?? 'character';
      const entityType =
        t === 'location' || t === 'faction' || t === 'prop' || t === 'world' ? t : 'character';
      return {
        name: c.name,
        entityType: entityType as 'character' | 'location' | 'faction' | 'prop' | 'world',
        mentionCount: fastHit?.mentionCount ?? c.mentionCount,
        confidence: 'confidence' in c ? c.confidence : fastHit?.confidence ?? 0.7,
        aliases: fastHit?.aliases ?? [],
      };
    });

    gated = gateEntitiesDeterministic(rawText, seeds);

    // Project co-occurrence onto gated set
    const edgeMap = new Map<string, { a: string; b: string; w: number }>();
    for (const scene of scenes) {
      const fromChars = mapPresent(scene.characters_present, gated.seeds);
      const hay = (scene.raw_text ?? '').toLowerCase();
      for (const s of gated.seeds) {
        const terms = [s.name, ...(s.aliases ?? [])];
        if (terms.some((t) => hay.includes(t.toLowerCase()))) fromChars.add(s.name);
      }
      const list = [...fromChars];
      for (let i = 0; i < list.length; i++) {
        for (let j = i + 1; j < list.length; j++) {
          const key = [norm(list[i]), norm(list[j])].sort().join('|');
          const prev = edgeMap.get(key);
          if (prev) prev.w += 1;
          else edgeMap.set(key, { a: list[i], b: list[j], w: 1 });
        }
      }
    }
    projectedEdges = [...edgeMap.values()];

    const gtSurfaces = new Set(
      [...GT_CHARS, ...GT_LOCS, ...GT_FACTIONS].map(norm),
    );
    const noiseNodes = Object.keys(rawGraph.nodes).filter((n) => {
      const nn = norm(n);
      return ![...gtSurfaces].some((g) => nn.includes(g) || g.includes(nn));
    });
    rawNoiseRate = rawNodeCount === 0 ? 0 : noiseNodes.length / rawNodeCount;
  });

  it('keeps gated set small and non-empty', () => {
    expect(gated.seeds.length).toBeGreaterThanOrEqual(8);
    expect(gated.seeds.length).toBeLessThanOrEqual(20);
  });

  it('recalls all GT characters', () => {
    const missed = GT_CHARS.filter((c) => !hasEntity(gated.seeds, c));
    expect(missed).toEqual([]);
  });

  it('recalls core locations', () => {
    const missed = GT_LOCS.filter((c) => !hasEntity(gated.seeds, c));
    expect(missed).toEqual([]);
  });

  it('recalls Magla Coalition as faction', () => {
    const faction = gated.seeds.find(
      (s) => s.entityType === 'faction' && /coalition/i.test(s.name),
    );
    expect(faction).toBeTruthy();
  });

  it('types Lyra as character and Earth as location', () => {
    const lyra = gated.seeds.find((s) => norm(s.name) === 'lyra');
    const earth = gated.seeds.find((s) => norm(s.name) === 'earth');
    expect(lyra?.entityType).toBe('character');
    expect(earth?.entityType).toBe('location');
  });

  it('leaks no prose noise into gated set', () => {
    const leaked = MUST_NOT.filter((n) =>
      gated.seeds.some((s) => norm(s.name) === norm(n)),
    );
    expect(leaked).toEqual([]);
  });

  it('projects co-occurrence edges for core cast pairs', () => {
    const hasEdge = (a: string, b: string) =>
      projectedEdges.some((e) => {
        const forms = [norm(e.a), norm(e.b)];
        const hitA = forms.some((f) => f.includes(norm(a)) || norm(a).includes(f));
        const hitB = forms.some((f) => f.includes(norm(b)) || norm(b).includes(f));
        return hitA && hitB && norm(e.a) !== norm(e.b);
      });

    const missed = CORE_EDGES.filter(([a, b]) => !hasEdge(a, b));
    expect(missed).toEqual([]);
  });

  it('projected graph is denser in signal than raw graph noise', () => {
    // Gated projection should exist; raw graph is known noisy on prose
    expect(projectedEdges.length).toBeGreaterThanOrEqual(CORE_EDGES.length);
    expect(rawNoiseRate).toBeGreaterThan(0.2); // documents the problem raw buildGraph has
    // Gated set should be much cleaner than raw node count
    expect(gated.seeds.length).toBeLessThan(rawNodeCount * 0.5);
  });

  it('entity precision against GT core set is >= 70%', () => {
    const core = [...GT_CHARS, ...GT_LOCS, ...GT_FACTIONS];
    let tp = 0;
    for (const s of gated.seeds) {
      if (core.some((g) => norm(s.name).includes(norm(g)) || norm(g).includes(norm(s.name)))) {
        tp += 1;
      } else if ((s.aliases ?? []).some((a) =>
        core.some((g) => norm(a).includes(norm(g)) || norm(g).includes(norm(a))),
      )) {
        tp += 1;
      }
    }
    const precision = tp / gated.seeds.length;
    expect(precision).toBeGreaterThanOrEqual(0.7);
  });
});
