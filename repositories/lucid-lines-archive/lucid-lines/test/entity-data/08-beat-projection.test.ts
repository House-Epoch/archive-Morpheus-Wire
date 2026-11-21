import { describe, expect, it } from 'vitest';
import {
  projectBeatSentence,
  projectSceneParagraphs,
  projectSceneProse,
} from '../../src/services/beat-projection.js';

describe('08 - Beat projection', () => {
  it('projects dialogue and action beats into deterministic sentences', () => {
    const projected = projectSceneParagraphs([
      {
        beatId: 'beat-1',
        ordinal: 0,
        beatType: 'setting',
        itemText: 'Saber Station',
        verbCanonical: 'DESCRIBE',
        objectText: 'half-lit and under lockdown',
      },
      {
        beatId: 'beat-2',
        ordinal: 1,
        beatType: 'action',
        itemText: 'Lyra',
        verbCanonical: 'ENTER',
        objectText: 'the relay room',
      },
      {
        beatId: 'beat-3',
        ordinal: 2,
        beatType: 'dialogue',
        itemText: 'Petey',
        verbCanonical: 'SAY',
        attachments: [
          {
            attachmentType: 'dialogue',
            content: 'They were here first',
          },
        ],
      },
    ]);

    expect(projected).toEqual([
      'Saber Station is described as half-lit and under lockdown.',
      'Lyra enters the relay room. Petey says, "They were here first."',
    ]);
    expect(projectSceneProse([
      {
        beatId: 'beat-1',
        ordinal: 0,
        beatType: 'action',
        itemText: 'Lyra',
        verbCanonical: 'MOVE',
        objectText: 'toward the docking ring',
      },
    ])).toBe('Lyra moves toward the docking ring.');
  });

  it('keeps attempted actions and signal attachments explicit', () => {
    const sentence = projectBeatSentence({
      beatId: 'beat-9',
      ordinal: 0,
      beatType: 'action',
      itemText: 'Lyra',
      verbCanonical: 'BREAK',
      objectText: 'the seal',
      isAttempted: true,
      attachments: [
        {
          attachmentType: 'signal',
          signalType: 'sound',
          signalContent: 'A warning klaxon cuts through the room',
        },
      ],
    });

    expect(sentence).toBe('Lyra tries to break the seal. Sound cue: A warning klaxon cuts through the room.');
  });
});
