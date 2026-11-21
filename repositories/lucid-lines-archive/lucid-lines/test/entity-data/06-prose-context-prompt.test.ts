import { describe, expect, it } from 'vitest';
import { buildExecutionPrompt, type ExecutionPromptContext } from '../../src/services/prose-prompt-builder.js';

describe('06 - Prose execution context shaping', () => {
  it('renders layered packet sections into the prose prompt', () => {
    const context: ExecutionPromptContext = {
      anchor: {
        id: 'block-1',
        blockText: 'Lyra reaches Saber Station and realizes the thread has turned against her.',
        threadId: 'thread-1',
        targetPointId: 'point-1',
      },
      adjacentBlocks: [
        { blockText: 'Lyra follows the signal into orbit.', position: 'before', episodeTitle: 'Episode 2' },
        { blockText: 'Petey traces the sabotage back to the Coalition.', position: 'after', episodeTitle: 'Episode 4' },
      ],
      parallelBlocks: [
        { blockText: 'Suzu stalls the council vote on Earth.', threadName: 'Council Thread', threadColor: '#224466' },
      ],
      contextPacket: {
        point: {
          pointId: 'point-1',
          pointClass: 'coarse',
          pointType: 'episode',
          title: 'Episode 3',
        },
        ancestors: {
          seriesSummary: 'First contact destabilizes the existing order.',
          seasonSummary: 'The season tracks Lyra as she pulls hidden factions into the open.',
          episodeSummary: 'Episode 3 pushes the sabotage plot into direct confrontation.',
        },
        world: {
          entityId: 'world-1',
          fields: [
            {
              fieldName: 'technology_level',
              category: 'technology',
              value: 'Near-future orbital infrastructure with civilian deep-space transit.',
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
              intensity: 0.82,
              inherited: false,
            },
          ],
        },
        scene: {
          sceneId: 'scene-9',
          title: 'Saber Station Dock',
          location: 'Saber Station',
          timeOfDay: 'night',
          explicitTime: '03:10',
          entities: [
            { entityId: 'lyra', name: 'Lyra', entityType: 'character', role: 'protagonist' },
            { entityId: 'petey', name: 'Petey', entityType: 'character', role: 'supporting' },
          ],
          beatSummaries: ['@Lyra > approaches > @Saber Station', '@Petey > warns > @Lyra'],
          projectedParagraphs: [
            'Saber Station is described as scorched and unstable. Lyra moves toward the dock doors.',
            'Petey says, "The sabotage cell is still inside."',
          ],
          projectedProse: 'Saber Station is described as scorched and unstable. Lyra moves toward the dock doors.\n\nPetey says, "The sabotage cell is still inside."',
        },
        beat: {
          beatId: 'beat-1',
          beatType: 'action',
          shorthandLine: '@Lyra > confronts > @Sabotage Cell',
          proseSpan: 'Lyra steps off the tram and sees the scorched blast doors still smoking.',
          focusEntityIds: ['lyra'],
          inheritedThreads: [
            {
              threadId: 'thread-1',
              name: 'Sabotage Thread',
              color: '#bb3300',
              intensity: 0.82,
              inherited: true,
            },
          ],
        },
        entities: [
          {
            entityId: 'lyra',
            name: 'Lyra',
            entityType: 'character',
            scope: 'focus',
            summary: 'A systems pilot forced into open conflict.',
            fields: [
              {
                fieldName: 'personality',
                category: 'personality',
                value: 'Controlled until she smells a trap.',
                origin: 'enrichment',
                confidence: 0.8,
                mergeStrategy: 'replace',
                temporal: false,
              },
            ],
            activeStates: ['injury: burned left hand'],
          },
        ],
        styleAnchor: ['Lyra kept her voice level, but every sentence landed like a threat.'],
      },
    };

    const prompt = buildExecutionPrompt(context);

    expect(prompt).toContain('WORLD CANON');
    expect(prompt).toContain('ACTIVE THREADS');
    expect(prompt).toContain('SCENE CONTEXT');
    expect(prompt).toContain('SCENE BEAT PROJECTION');
    expect(prompt).toContain('BEAT CONTEXT');
    expect(prompt).toContain('FOCUS ENTITIES');
    expect(prompt).toContain('WRITING STYLE REFERENCE');
    expect(prompt).toContain('PREVIOUS THREAD PROGRESS');
    expect(prompt).toContain('PARALLEL STORYLINES IN THIS EPISODE');
    expect(prompt).toContain('OUTLINE TO EXPAND');
    expect(prompt).toContain('Sabotage Thread');
    expect(prompt).toContain('burned left hand');
  });
});
