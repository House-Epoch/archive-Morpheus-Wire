/**
 * @vitest-environment jsdom
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { OutlinePackageView } from './OutlinePackageView';
import { DialogueCoverageBanner } from './ScriptsPackageView';
import type { OutlinePackageSnapshot } from '../types';

afterEach(() => {
  cleanup();
});

const packet: OutlinePackageSnapshot = {
  available: true,
  synopsis: [
    {
      cid: 'syn_main',
      strings: {
        premise: 'cast_mara waits at the end of loc_harbour_pier for the last ferry.',
        follows: 'cast_mara throughout, with cast_teo present.',
        turns_on: 'Whether she keeps what she said.',
      },
    },
  ],
  arcs: [
    {
      cid: 'arc_mara',
      strings: { cast_id: 'cast_mara', from: 'Waiting on loc_harbour_pier.', to: 'Departed.', shape: 'commitment' },
      progression: [{ from_chr: 'chr_0001', to_chr: 'chr_0006', text: 'Holds prop_lantern and does not move.' }],
    },
  ],
  lanes: [
    { cid: 'lane_1', name: 'the last ferry at dusk', relation: 'present' },
    { cid: 'lane_2', name: '1987 lamp room', relation: 'prior' },
  ],
  events: [
    {
      cid: 'chr_0002',
      chr: { cid: 'chr_0002', strings: { lane: 'lane_1', lane_seq: 2, line: 'cast_teo jogs up loc_harbour_pier', grain: 'x', extent: ['r0011', 'r0012'] } },
      bodies: [{ cid: 'cast_teo', kind: 'cast', strings: { name: 'Teo' } }],
      places: [{ cid: 'loc_harbour_pier', kind: 'place', strings: { name: 'Harbor pier' } }],
      dialogue: [],
    },
    {
      cid: 'chr_0001',
      chr: { cid: 'chr_0001', strings: { lane: 'lane_1', lane_seq: 1, line: 'cast_mara stands at the end of loc_harbour_pier' } },
      bodies: [{ cid: 'cast_mara', kind: 'cast', strings: { name: 'Mara' } }],
      dialogue: [
        { cid: 'spk_dlg_0001_0001', kind: 'spk', strings: { speaker: 'cast_mara', text: 'It always comes around.', tone: 'calm', delivery: 'to herself' } },
      ],
    },
    {
      cid: 'chr_0009',
      chr: { cid: 'chr_0009', strings: { lane: 'lane_2', lane_seq: 1, line: 'cast_mara hauls on the chain' } },
      dialogue: [],
    },
  ],
};

describe('OutlinePackageView reads like a treatment', () => {
  it('names entities, groups the chronicle by timeline, and prints dialogue as script', () => {
    render(<OutlinePackageView packet={packet} />);
    // ids are names now, in synopsis, arcs and events
    expect(screen.getByText('Mara waits at the end of Harbor pier for the last ferry.')).toBeTruthy();
    expect(screen.getByText('Teo jogs up Harbor pier')).toBeTruthy();
    expect(screen.getByText('Holds Brass lantern and does not move.'.replace('Brass lantern', 'Lantern'))).toBeTruthy();
    expect(screen.getByText('moments 1–6')).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/\bchr_\d+\b|\bcast_[a-z]+\b|\bloc_[a-z_]+\b/);
    // one heading per timeline, in lane order, numbered by lane_seq
    const lanes = screen.getAllByTestId('outline-package-lane');
    expect(lanes.map((lane) => lane.getAttribute('data-lane'))).toEqual(['lane_1', 'lane_2']);
    expect(screen.getByText('The last ferry at dusk')).toBeTruthy();
    expect(screen.getByText('1987 lamp room')).toBeTruthy();
    expect(screen.getByText('prior')).toBeTruthy();
    const events = screen.getAllByTestId('outline-package-event');
    expect(events.map((event) => event.getAttribute('data-cid'))).toEqual(['chr_0001', 'chr_0002', 'chr_0009']);
    // script-style dialogue: speaker, parenthetical, line
    expect(screen.getAllByText('Mara').length).toBeGreaterThan(0);
    expect(screen.getByText('(to herself, calm)')).toBeTruthy();
    expect(screen.getByText('It always comes around.')).toBeTruthy();
    // arc card named for its character with the shape
    expect(screen.getByTestId('packet-arc').textContent).toContain('commitment');
  });

  it('calls a single-timeline chronicle simply Chronicle', () => {
    render(<OutlinePackageView packet={{ ...packet, events: packet.events!.slice(0, 2), lanes: [] }} />);
    expect(screen.getByText('Chronicle')).toBeTruthy();
    expect(screen.queryByText('Timeline 1')).toBeNull();
  });
});

describe('DialogueCoverageBanner', () => {
  it('lists the lines nothing places and stays quiet when every line is placed', () => {
    render(
      <DialogueCoverageBanner
        report={{
          losses: ['lost: cast_teo: "Not in this fog."'],
          lost: 1,
          stage: 'frames',
          phase: 'frame_generation',
          authored: 6,
          spoken: 5,
          missing: [{ id: 'spk_dlg_0003_0001', speaker: 'cast_teo', text: 'Not in this fog.' }],
        }}
      />,
    );
    const banner = screen.getByTestId('dialogue-coverage-banner');
    expect(banner.getAttribute('data-lost')).toBe('1');
    expect(banner.textContent).toContain('6 lines authored');
    expect(banner.textContent).toContain('5 placed on frames');
    expect(banner.textContent).toContain('Not in this fog.');
    cleanup();
    render(<DialogueCoverageBanner report={{ losses: [], lost: 0, stage: 'clips', phase: 'video_generation', authored: 6, spoken: 6 }} />);
    expect(screen.getByTestId('dialogue-coverage-banner').textContent).toContain('every line spoken');
    cleanup();
    // before packaging, a line a scene span carries is spoken off-screen, not lost; ids read as names
    render(
      <DialogueCoverageBanner
        names={{ cast_teo: 'Teo' }}
        report={{
          losses: [],
          lost: 0,
          stage: 'frames',
          phase: 'frame_generation',
          authored: 6,
          spoken: 4,
          carried: [{ id: 'spk_dlg_0002_0001', speaker: 'cast_teo', text: 'It always comes around.', sceneId: 'scene_0001' }],
        }}
      />,
    );
    const carriedBanner = screen.getByTestId('dialogue-coverage-banner');
    expect(carriedBanner.getAttribute('data-carried')).toBe('1');
    expect(carriedBanner.textContent).toContain('1 carried into clips off-screen');
    expect(carriedBanner.textContent).toContain('Teo');
    expect(carriedBanner.textContent).not.toContain('cast_teo');
    cleanup();
    const { container } = render(<DialogueCoverageBanner report={null} />);
    expect(container.textContent).toBe('');
  });
});
