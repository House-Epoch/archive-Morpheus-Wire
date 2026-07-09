/**
 * TEST 15 — Chronograph restore path (offline, no DB)
 *
 * Validates the data contracts that feed the chronograph:
 *   gated entities → co-occurrence graph → deterministic story threads
 *   structural chapter headings → CP2-like column boundaries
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
import {
  buildDeterministicStoryThreadCandidates,
  buildFallbackStoryThreads,
  type ThreadSynthesisScene,
  type ThreadSynthesisEntity,
} from '../../src/services/thread-synthesis.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const EP1 = [
  'C:/Users/Nikoles/Dropbox/Inter_Knotted/ep1.txt',
  join(__dirname, '..', '..', 'test-scripts', 'ep1.txt'),
];

function norm(s: string): string {
  return s.toLowerCase().replace(/^(the|a|an)\s+/i, '').trim();
}

/** Mirror of bootstrap inferBoundariesFromSceneHeadings (kept local for pure unit test). */
function inferBoundariesFromSceneHeadings(
  headings: string[],
): { label: string; startOrdinal: number; endOrdinal: number }[] | null {
  if (headings.length === 0) return null;
  const STRUCTURAL = /^(Chapter|Act|Part|Episode|Section|Book|Volume)\b[\s:.\-–—]*(.*)$/i;
  const groups: { label: string; startOrdinal: number; endOrdinal: number }[] = [];

  for (let i = 0; i < headings.length; i++) {
    const heading = headings[i].trim();
    const match = heading.match(STRUCTURAL);
    if (!match) continue;
    const kind = match[1];
    const rest = (match[2] || '').trim().replace(/^[:.\-–—]\s*/, '');
    const label = rest ? `${kind} ${rest}`.replace(/\s+/g, ' ').slice(0, 120) : heading.slice(0, 120);
    if (groups.length > 0) {
      const prev = groups[groups.length - 1];
      if (prev.endOrdinal < i - 1) prev.endOrdinal = i - 1;
    }
    const last = groups[groups.length - 1];
    if (!last || last.label.toLowerCase() !== label.toLowerCase()) {
      groups.push({ label, startOrdinal: i, endOrdinal: i });
    } else {
      last.endOrdinal = i;
    }
  }
  if (groups.length === 0) return null;
  groups[0].startOrdinal = 0;
  groups[groups.length - 1].endOrdinal = headings.length - 1;
  for (let g = 0; g < groups.length - 1; g++) {
    if (groups[g].endOrdinal + 1 < groups[g + 1].startOrdinal) {
      groups[g].endOrdinal = groups[g + 1].startOrdinal - 1;
    }
  }
  return groups;
}

describe('15 — chronograph restore path', () => {
  let rawText: string;
  let scenes: ReturnType<typeof parseScriptAuto>[1];
  let gated: ReturnType<typeof gateEntitiesDeterministic>;
  let storyThreads: ReturnType<typeof buildFallbackStoryThreads>;
  let characterArcCount: number;

  beforeAll(() => {
    const path = EP1.find((p) => existsSync(p));
    if (!path) throw new Error('ep1.txt not found');
    rawText = readFileSync(path, 'utf-8');
    const [, sc] = parseScriptAuto(rawText);
    scenes = sc;

    const fast = fastExtractEntities(scenes, rawText, 'Inter Knotted');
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

    // Build synthesis scenes from gated presence in raw text
    const synthesisScenes: ThreadSynthesisScene[] = scenes.map((scene, index) => {
      const hay = [
        ...(scene.characters_present ?? []),
        scene.location ?? '',
        scene.action_description ?? '',
        scene.raw_text ?? '',
      ].join(' ').toLowerCase();

      const present = gated.seeds.filter((s) => {
        const forms = [s.name, ...(s.aliases ?? [])];
        return forms.some((f) => hay.includes(f.toLowerCase()));
      });

      return {
        scenePointId: `scene-${index}`,
        sceneNumber: index + 1,
        title: scene.scene_heading || `Scene ${index + 1}`,
        summary: scene.action_description?.slice(0, 200) ?? null,
        locationNames: present.filter((p) => p.entityType === 'location').map((p) => p.name),
        characterNames: present.filter((p) => p.entityType === 'character').map((p) => p.name),
        nonCharacterNames: present
          .filter((p) => p.entityType !== 'character' && p.entityType !== 'world')
          .map((p) => p.name),
        entityNames: present.map((p) => p.name),
        beatLines: [],
      };
    });

    const synthesisEntities: ThreadSynthesisEntity[] = gated.seeds.map((s, i) => ({
      id: `e-${i}`,
      name: s.name,
      entityType: s.entityType,
    }));

    const candidates = buildDeterministicStoryThreadCandidates(
      synthesisScenes,
      synthesisEntities,
      10,
    );
    storyThreads = buildFallbackStoryThreads(candidates, 6);
    characterArcCount = gated.seeds.filter((s) => s.entityType === 'character').length;
  });

  it('infers multi-chapter CP2 boundaries from scene headings', () => {
    const headings = scenes.map((s) => s.scene_heading || '');
    const boundaries = inferBoundariesFromSceneHeadings(headings);
    expect(boundaries).toBeTruthy();
    expect(boundaries!.length).toBeGreaterThanOrEqual(3);
    expect(boundaries!.some((b) => /chapter/i.test(b.label))).toBe(true);
    // Full coverage
    expect(boundaries![0].startOrdinal).toBe(0);
    expect(boundaries![boundaries!.length - 1].endOrdinal).toBe(scenes.length - 1);
  });

  it('produces deterministic story threads with scene weights', () => {
    expect(storyThreads.length).toBeGreaterThanOrEqual(1);
    for (const thread of storyThreads) {
      expect(thread.sceneNumbers.length).toBeGreaterThanOrEqual(1);
      expect(thread.sceneWeights.length).toBeGreaterThanOrEqual(1);
      expect(thread.relatedEntityNames.length).toBeGreaterThanOrEqual(1);
      for (const w of thread.sceneWeights) {
        expect(w.intensity).toBeGreaterThan(0);
        expect(w.intensity).toBeLessThanOrEqual(1);
      }
    }
  });

  it('has enough character arcs to paint chronograph lines', () => {
    // Character arcs are one thread per present character
    expect(characterArcCount).toBeGreaterThanOrEqual(4);
  });

  it('story + character threads form a non-empty chronograph track set', () => {
    const totalTracks = characterArcCount + storyThreads.length;
    expect(totalTracks).toBeGreaterThanOrEqual(5);
  });

  it('gated co-occurrence among main cast is non-empty', () => {
    const cast = gated.seeds.filter((s) => s.entityType === 'character');
    let pairs = 0;
    for (const scene of scenes) {
      const hay = (scene.raw_text ?? scene.action_description ?? '').toLowerCase();
      const present = cast.filter((c) =>
        [c.name, ...(c.aliases ?? [])].some((n) => hay.includes(n.toLowerCase())),
      );
      pairs += (present.length * (present.length - 1)) / 2;
    }
    expect(pairs).toBeGreaterThan(0);
  });

  it('main cast names appear in at least one story or character thread seed', () => {
    const main = ['Lyra', 'Petey', 'Lyron', 'Masles', 'Ssiwo'];
    const threadNames = new Set(
      storyThreads.flatMap((t) => t.relatedEntityNames.map(norm)),
    );
    for (const m of main) {
      const inGated = gated.seeds.some(
        (s) => norm(s.name).includes(norm(m)) || norm(m).includes(norm(s.name)),
      );
      expect(inGated).toBe(true);
      // either character arc (gated) or story thread
      const inStory = [...threadNames].some((n) => n.includes(norm(m)) || norm(m).includes(n));
      expect(inGated || inStory).toBe(true);
    }
  });
});
