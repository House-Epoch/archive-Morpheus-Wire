import { describe, expect, it } from 'vitest';

import { dialogueEntriesForComicPage } from './dialogueDisplay';
import type { DialogueBlock, StoryboardFrame } from '../types';

function block(id: string, character: string, text: string, linked: string[] = []): DialogueBlock {
  return {
    id,
    character,
    text,
    startFrame: 1,
    endFrame: 1,
    duration: 2,
    linkedFrameIds: linked,
  } as DialogueBlock;
}

describe('dialogueEntriesForComicPage', () => {
  const page = { frameIds: ['panel_a', 'panel_b', 'panel_c'] };

  it('lists every line edged to the page panels, in reading order', () => {
    const lines = dialogueEntriesForComicPage(
      page,
      [
        block('dlg_1', 'Lyra', 'I am leaving.', ['panel_a']),
        block('dlg_2', 'Kirya', 'I will follow.', ['panel_a']),
        block('dlg_3', 'Bok', 'Wait.', ['panel_c']),
      ],
    );
    expect(lines.map((line) => line.dialogueId)).toEqual(['dlg_1', 'dlg_2', 'dlg_3']);
    expect(lines.map((line) => line.panelIndex)).toEqual([1, 1, 3]);
    expect(lines[0]?.text).toBe('I am leaving.');
  });

  it('does not invent a line for a silent panel', () => {
    const lines = dialogueEntriesForComicPage(
      { frameIds: ['panel_quiet'] },
      [block('dlg_1', 'Lyra', 'Spoken elsewhere.', ['panel_other'])],
    );
    expect(lines).toEqual([]);
  });

  it('picks up dialogue ids authored on the panel node, including edges', () => {
    const frames = [
      {
        id: 'panel_a',
        sceneId: 'scene_1',
        sequence: 1,
        description: '',
        shotType: 'panel',
        status: 'pending',
        dialogueIds: ['dlg_field'],
        storyAtom: {
          dialogue: [{ id: 'dlg_atom' }, { id: 'dlgx_chr_0008_0001', lettering: 'burst' }],
          edges: [{ type: 'speaks', to: 'dlg_edge' }],
        },
      },
    ] as StoryboardFrame[];
    const lines = dialogueEntriesForComicPage(
      { frameIds: ['panel_a'] },
      [
        block('dlg_field', 'Lyra', 'From the field.'),
        block('dlg_atom', 'Kirya', 'From the atom.'),
        block('dlgx_chr_0008_0001', 'Lyra', 'Dad!'),
        block('dlg_edge', 'Bok', 'From the edge.'),
      ],
      frames,
    );
    expect(lines.map((line) => line.dialogueId)).toEqual([
      'dlg_field',
      'dlg_atom',
      'dlgx_chr_0008_0001',
      'dlg_edge',
    ]);
  });

  it('does not drop a second line that shares a speaker', () => {
    const lines = dialogueEntriesForComicPage(
      { frameIds: ['panel_a'] },
      [
        block('dlg_1', 'Lyra', 'No.', ['panel_a']),
        block('dlg_2', 'Lyra', 'No.', ['panel_a']),
      ],
    );
    expect(lines).toHaveLength(2);
  });
});
