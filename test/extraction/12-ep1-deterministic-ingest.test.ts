/**
 * TEST 12 — Deterministic ingestion on Inter Knotted ep1 prose
 *
 * Uses the Dropbox source (or local fixture copy) and asserts a clean
 * phase-1 entity set without any Grok/LLM calls.
 */

import { describe, it, expect, beforeAll } from 'vitest';
import { existsSync, readFileSync, writeFileSync, mkdirSync } from 'fs';
import { fileURLToPath } from 'url';
import { dirname, join } from 'path';

import { parseScriptAuto } from '../../src/context_engine/extraction/scene-parser.js';
import { fastExtractEntities } from '../../src/context_engine/extraction/fast-extract.js';
import { buildGraph } from '../../src/context_engine/enrichment/graph-builder.js';
import { runResolve } from '../../src/context_engine/extraction/resolve-pipeline.js';
import { gateEntitiesDeterministic } from '../../src/context_engine/extraction/deterministic-entity-gate.js';
import type { FastEntity } from '../../src/context_engine/extraction/fast-extract.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const WRITE_REPORTS = process.env.WRITE_EXTRACTION_REPORTS === '1';

const EP1_CANDIDATES = [
  'C:/Users/Nikoles/Dropbox/Inter_Knotted/ep1.txt',
  join(__dirname, '..', '..', 'test-scripts', 'ep1.txt'),
  join(__dirname, '..', '..', 'archived', 'poc', 'testscripts', 'ep1.txt'),
];

// Ground truth for chapter prose ep1 (not the full season bible)
const GT_CHARACTERS = [
  'Lyra',
  'Petey',
  'Lyron',
  'Masles',
  'Ssiwo',
  'Watanabe', // Dr. Watanabe / Dr. Watanabe Watanabe
];
const GT_LOCATIONS = ['Earth', 'Tokyo', 'Japan'];
const GT_FACTIONS = ['Magla Coalition']; // Magna typo variant accepted via alias
const MUST_NOT_APPEAR = [
  'Tonight',
  'Thirty',
  'Wait',
  'Three',
  'Six',
  'Hello',
  'World',
  'Japanese', // ethnonym noise
  'Thank',
  'Yes',
  'Can',
];

function readEp1(): string {
  for (const p of EP1_CANDIDATES) {
    if (existsSync(p)) return readFileSync(p, 'utf-8');
  }
  throw new Error(`ep1.txt not found. Checked: ${EP1_CANDIDATES.join(', ')}`);
}

function nameSet(entities: { name: string; aliases?: string[] }[]): Set<string> {
  const set = new Set<string>();
  for (const e of entities) {
    set.add(e.name.toLowerCase());
    for (const a of e.aliases ?? []) set.add(a.toLowerCase());
  }
  return set;
}

function hasName(set: Set<string>, target: string): boolean {
  const t = target.toLowerCase();
  if (set.has(t)) return true;
  return [...set].some((n) => n.includes(t) || t.includes(n));
}

describe('12 — Deterministic ep1 ingestion', () => {
  let rawText: string;
  let format: string;
  let sceneCount: number;
  let fastEntities: FastEntity[];
  let gated: ReturnType<typeof gateEntitiesDeterministic>;
  let resolveConfirmed: { name: string; deducedType: string }[];

  beforeAll(() => {
    rawText = readEp1();
    const [fmt, scenes] = parseScriptAuto(rawText);
    format = fmt;
    sceneCount = scenes.length;

    fastEntities = fastExtractEntities(scenes, rawText, 'Inter Knotted');

    const graph = buildGraph(scenes);
    const graphEdges: Record<string, Set<string>> = {};
    for (const edge of graph.edges) {
      if (!graphEdges[edge.source]) graphEdges[edge.source] = new Set();
      if (!graphEdges[edge.target]) graphEdges[edge.target] = new Set();
      graphEdges[edge.source].add(edge.target);
      graphEdges[edge.target].add(edge.source);
    }

    const resolveResult = runResolve(
      fastEntities.map((e) => ({
        name: e.name,
        mentionCount: e.mentionCount,
        contexts: [] as string[],
        entityType: e.suggestedType === 'unknown' ? 'character' : e.suggestedType,
      })),
      rawText,
      { minMentions: 2, confirmThreshold: 0.65, graphEdges },
    );
    resolveConfirmed = resolveResult.confirmed
      .filter((c) => c.deducedType !== 'noise' && c.deducedType !== 'partial')
      .map((c) => ({ name: c.name, deducedType: c.deducedType }));

    const seeds = (resolveConfirmed.length > 0
      ? resolveConfirmed.map((c) => {
          const fast = fastEntities.find((f) => f.name.toLowerCase() === c.name.toLowerCase());
          return {
            name: c.name,
            entityType: (c.deducedType === 'character' || c.deducedType === 'location' || c.deducedType === 'faction' || c.deducedType === 'prop' || c.deducedType === 'world'
              ? c.deducedType
              : 'character') as 'character' | 'location' | 'faction' | 'prop' | 'world',
            mentionCount: fast?.mentionCount ?? 2,
            confidence: 0.75,
            aliases: fast?.aliases ?? [],
          };
        })
      : fastEntities.map((e) => ({
          name: e.name,
          entityType: (e.suggestedType === 'unknown' ? 'character' : e.suggestedType) as 'character' | 'location' | 'faction' | 'prop' | 'world',
          mentionCount: e.mentionCount,
          confidence: e.confidence,
          aliases: e.aliases ?? [],
        }))
    );

    gated = gateEntitiesDeterministic(rawText, seeds);

    if (WRITE_REPORTS) {
      const outDir = join(__dirname, 'output');
      mkdirSync(outDir, { recursive: true });
      writeFileSync(
        join(outDir, 'ep1-deterministic-report.json'),
        JSON.stringify(
          {
            format,
            sceneCount,
            fastEntities,
            resolveConfirmed,
            gatedSeeds: gated.seeds,
            decisions: gated.decisions,
          },
          null,
          2,
        ),
      );
    }
  });

  it('detects prose format', () => {
    expect(format).toBe('prose');
  });

  it('splits at least 5 chapter/scene units (including mid-line Chapter 5)', () => {
    expect(sceneCount).toBeGreaterThanOrEqual(5);
  });

  it('fast-extract does not emit prose noise as entities', () => {
    const names = nameSet(fastEntities);
    const leaked = MUST_NOT_APPEAR.filter((n) => names.has(n.toLowerCase()));
    expect(leaked).toEqual([]);
  });

  it('does not merge Lyra into Lyran/Lyrans', () => {
    const lyra = fastEntities.find((e) => e.name.toLowerCase() === 'lyra');
    expect(lyra).toBeTruthy();
    const aliases = (lyra?.aliases ?? []).map((a) => a.toLowerCase());
    expect(aliases).not.toContain('lyran');
    expect(aliases).not.toContain('lyrans');
  });

  it('does not merge Japan into Japanese', () => {
    const japan = fastEntities.find((e) => e.name.toLowerCase() === 'japan');
    const japanese = fastEntities.find((e) => e.name.toLowerCase() === 'japanese');
    // Japanese should be filtered; Japan may appear as location
    expect(japanese).toBeUndefined();
    if (japan) {
      expect((japan.aliases ?? []).map((a) => a.toLowerCase())).not.toContain('japanese');
    }
  });

  it('gated seeds keep all GT characters', () => {
    const names = nameSet(gated.seeds);
    const missed = GT_CHARACTERS.filter((gt) => !hasName(names, gt));
    expect(missed).toEqual([]);
  });

  it('gated seeds keep core locations', () => {
    const names = nameSet(gated.seeds);
    const missed = GT_LOCATIONS.filter((gt) => !hasName(names, gt));
    expect(missed).toEqual([]);
  });

  it('gated seeds keep Magla Coalition as faction', () => {
    const faction = gated.seeds.find(
      (s) =>
        s.entityType === 'faction' &&
        /magla|magna/i.test(s.name) &&
        /coalition/i.test(s.name),
    );
    expect(faction).toBeTruthy();
  });

  it('types Lyra as character (not location)', () => {
    const lyra = gated.seeds.find((s) => s.name.toLowerCase() === 'lyra' || (s.aliases ?? []).some((a) => a.toLowerCase() === 'lyra'));
    expect(lyra).toBeTruthy();
    expect(lyra!.entityType).toBe('character');
  });

  it('types Earth as location', () => {
    const earth = gated.seeds.find((s) => s.name.toLowerCase() === 'earth');
    expect(earth).toBeTruthy();
    expect(earth!.entityType).toBe('location');
  });

  it('drops prose noise from gated output', () => {
    const names = nameSet(gated.seeds);
    const leaked = MUST_NOT_APPEAR.filter((n) => names.has(n.toLowerCase()));
    expect(leaked).toEqual([]);
  });

  it('keeps entity volume tight for graph fill', () => {
    // Enough for a useful graph, not a spam dump of capitalized words
    expect(gated.seeds.length).toBeGreaterThanOrEqual(8);
    expect(gated.seeds.length).toBeLessThanOrEqual(30);
  });

  it('is fully deterministic (two runs identical)', () => {
    const seeds = gated.seeds.map((s) => ({
      name: s.name,
      entityType: s.entityType,
      mentionCount: s.mentionCount,
      confidence: s.confidence,
      aliases: s.aliases,
    }));
    const again = gateEntitiesDeterministic(rawText, seeds);
    expect(again.seeds.map((s) => `${s.name}|${s.entityType}`)).toEqual(
      gated.seeds.map((s) => `${s.name}|${s.entityType}`),
    );
  });
});
