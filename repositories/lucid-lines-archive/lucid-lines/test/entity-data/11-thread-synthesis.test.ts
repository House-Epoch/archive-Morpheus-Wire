import { describe, expect, it } from 'vitest';
import {
  buildDeterministicStoryThreadCandidates,
  buildFallbackStoryThreads,
  type ThreadSynthesisEntity,
  type ThreadSynthesisScene,
} from '../../src/services/thread-synthesis.js';

describe('11 - thread synthesis', () => {
  const entities: ThreadSynthesisEntity[] = [
    { id: 'char-lyra', name: 'Lyra', entityType: 'character' },
    { id: 'char-petey', name: 'Petey', entityType: 'character' },
    { id: 'char-suzu', name: 'Suzu', entityType: 'character' },
    { id: 'prop-shard', name: 'Atlas Shard', entityType: 'prop' },
    { id: 'loc-saber', name: 'Saber Station', entityType: 'location' },
    { id: 'world-faction', name: 'Magla Coalition', entityType: 'world_detail' },
  ];

  const scenes: ThreadSynthesisScene[] = [
    {
      scenePointId: 'scene-1',
      sceneNumber: 1,
      title: 'Arrival',
      summary: 'Lyra arrives with the Atlas Shard.',
      locationNames: ['Saber Station'],
      characterNames: ['Lyra', 'Petey'],
      nonCharacterNames: ['Atlas Shard', 'Saber Station'],
      entityNames: ['Lyra', 'Petey', 'Atlas Shard', 'Saber Station'],
      beatLines: ['action|Lyra|arrives|Atlas Shard'],
    },
    {
      scenePointId: 'scene-2',
      sceneNumber: 2,
      title: 'Pressure',
      summary: 'Petey questions Lyra about the Atlas Shard.',
      locationNames: ['Saber Station'],
      characterNames: ['Lyra', 'Petey'],
      nonCharacterNames: ['Atlas Shard', 'Saber Station', 'Magla Coalition'],
      entityNames: ['Lyra', 'Petey', 'Atlas Shard', 'Saber Station', 'Magla Coalition'],
      beatLines: ['dialogue|Petey|questions|Lyra', 'reveal|Lyra|hides|Atlas Shard'],
    },
    {
      scenePointId: 'scene-3',
      sceneNumber: 3,
      title: 'Pursuit',
      summary: 'Lyra and Suzu evade coalition agents.',
      locationNames: ['Saber Station'],
      characterNames: ['Lyra', 'Suzu'],
      nonCharacterNames: ['Atlas Shard', 'Saber Station', 'Magla Coalition'],
      entityNames: ['Lyra', 'Suzu', 'Atlas Shard', 'Saber Station', 'Magla Coalition'],
      beatLines: ['action|Lyra|protects|Atlas Shard', 'action|Suzu|evades|Magla Coalition'],
    },
  ];

  it('builds story candidates from recurring story evidence instead of only characters', () => {
    const candidates = buildDeterministicStoryThreadCandidates(scenes, entities, 8);

    expect(candidates.some((candidate) => candidate.label === 'Atlas Shard')).toBe(true);
    expect(candidates.some((candidate) => candidate.label === 'Lyra / Petey')).toBe(true);
    expect(candidates.some((candidate) => candidate.label === 'Lyra')).toBe(false);
  });

  it('creates bounded fallback story threads with a main plot', () => {
    const candidates = buildDeterministicStoryThreadCandidates(scenes, entities, 8);
    const fallbackThreads = buildFallbackStoryThreads(candidates, 3);

    expect(fallbackThreads.length).toBeGreaterThan(0);
    expect(fallbackThreads[0].narrativeType).toBe('main_plot');
    expect(fallbackThreads[0].isMainPlot).toBe(true);
    expect(fallbackThreads.every((thread) => thread.sceneNumbers.length > 0)).toBe(true);
  });
});
