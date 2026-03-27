import { describe, expect, it } from 'vitest';
import { buildActorContextBlock } from '../../src/modules/ask-actor/prompt-context.js';
import type { NarrativeContextPacket } from '../../src/services/context-packets.js';

describe('07 - Ask actor context shaping', () => {
  it('builds a compact actor context block from layered packets', () => {
    const packet: NarrativeContextPacket = {
      point: {
        pointId: 'scene-1',
        pointClass: 'grain',
        pointType: 'scene',
        title: 'Bridge Scene',
      },
      ancestors: {
        seriesSummary: 'A first-contact mystery fractures the world order.',
        seasonSummary: 'Lyra is forced into open conflict with the sabotage network.',
        episodeSummary: 'The bridge scene reveals the relay has already been compromised.',
      },
      world: {
        entityId: 'world-1',
        fields: [
          {
            fieldName: 'technology_level',
            category: 'technology',
            value: 'Near-future orbital transit and encrypted relay networks.',
            origin: 'enrichment',
            confidence: 0.9,
            mergeStrategy: 'replace',
            temporal: false,
          },
        ],
      },
      threads: {
        focusThreadId: 'thread-1',
        focusThreadName: 'Sabotage Thread',
        active: [
          {
            threadId: 'thread-1',
            name: 'Sabotage Thread',
            color: '#bb3300',
            intensity: 0.8,
            inherited: false,
          },
        ],
      },
      scene: {
        sceneId: 'scene-1',
        title: 'Bridge Scene',
        location: 'Saber Station',
        timeOfDay: 'night',
        explicitTime: '03:10',
        entities: [
          { entityId: 'lyra', name: 'Lyra', entityType: 'character', role: 'protagonist' },
        ],
        beatSummaries: ['@Lyra > confronts > @Sabotage Cell'],
      },
      beat: {
        beatId: 'beat-1',
        beatType: 'action',
        shorthandLine: '@Lyra > confronts > @Sabotage Cell',
        proseSpan: 'Lyra steps onto the bridge and sees the dead relay bank.',
        focusEntityIds: ['lyra'],
        inheritedThreads: [
          {
            threadId: 'thread-1',
            name: 'Sabotage Thread',
            color: '#bb3300',
            intensity: 0.8,
            inherited: true,
          },
        ],
      },
      entities: [],
      styleAnchor: [],
    };

    const block = buildActorContextBlock(packet);

    expect(block).toContain('SERIES:');
    expect(block).toContain('SEASON:');
    expect(block).toContain('EPISODE:');
    expect(block).toContain('WORLD:');
    expect(block).toContain('THREADS: Sabotage Thread');
    expect(block).toContain('SCENE: Bridge Scene | Saber Station | night');
    expect(block).toContain('BEAT: @Lyra > confronts > @Sabotage Cell');
  });
});
