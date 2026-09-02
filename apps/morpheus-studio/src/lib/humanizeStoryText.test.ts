import { describe, expect, it } from 'vitest';

import { humanizeStoryText, laneLabel } from './humanizeStoryText';

const names = {
  cast_mara: 'Mara',
  cast_teo: 'Teo',
  loc_harbour_pier: 'Harbor pier',
  prop_lantern: 'Brass lantern',
};

describe('humanizeStoryText', () => {
  it('replaces every graph id in a Story Atom sentence with a name', () => {
    const line =
      'cast_mara stands at the end of loc_harbour_pier holding prop_lantern in mode_lantern_held over black water';
    expect(humanizeStoryText(line, names)).toBe(
      'Mara stands at the end of Harbor pier holding Brass lantern in lantern held over black water',
    );
  });

  it('reads a state beside its owner without repeating the name', () => {
    expect(humanizeStoryText('cast_mara at age_mara_adult — state_mara_waiting_for_last_ferry', names)).toBe(
      'Mara — waiting for last ferry',
    );
  });

  it('turns chronicle ranges into moment numbers', () => {
    expect(humanizeStoryText('chr_0001 → chr_0011: Stands braced on the gallery.', names)).toBe(
      'moments 1–11: Stands braced on the gallery.',
    );
    expect(humanizeStoryText('lane_2', names)).toBe('timeline 2');
  });

  it('falls back to a readable id when no name is known', () => {
    expect(humanizeStoryText('cast_pim waves at xtr_second_clerk', {})).toBe('Pim waves at Second clerk');
  });

  it('leaves ordinary prose alone', () => {
    expect(humanizeStoryText('The fog is why I brought the lantern.', names)).toBe(
      'The fog is why I brought the lantern.',
    );
  });
});

describe('laneLabel', () => {
  it('uses the authored lane name and relation when the packet carries them', () => {
    expect(laneLabel('lane_2', [{ cid: 'lane_2', name: '1987 lamp room night', relation: 'prior' }])).toEqual({
      title: '1987 lamp room night',
      relation: 'prior',
    });
  });

  it('numbers the timeline when the lane has no name', () => {
    expect(laneLabel('lane_1', [])).toEqual({ title: 'Timeline 1', relation: '' });
  });
});
