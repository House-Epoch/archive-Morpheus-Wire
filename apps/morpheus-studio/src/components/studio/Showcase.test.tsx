import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { useMorpheusStore } from '../../store';
import type { StudioView } from '../../types';
import { Showcase } from './Showcase';
import { clock, momentSeconds, studioMedia, timelineMoments } from './studioMedia';

const moment = (n: number, extra: Partial<StudioView['moments'][number]> = {}) => ({
  id: `chr_000${n}`, seq: n, line: `Moment ${n} line`, inCut: false, locationIds: ['loc_market'], castIds: ['cast_a'],
  frameUrl: null, clipUrl: null, clipSec: null, dialogue: [], ...extra,
});

const studio: StudioView = {
  brief: { name: 'Neon Bazaar', scope: 'trailer', style: 'chiaroscuro_live', aspect: '16:9', premise: 'A courier runs.', synopsis: 'A courier runs the night market.', notes: 'Wet streets. No guns.', logline: '', look: 'sodium lamps', durationSec: 20, coverUrl: null },
  cast: [{ id: 'cast_a', name: 'The Courier', description: 'Lean runner.', imageUrl: '/api/projects/p/file/cast/a.png', source: 'Generated', moments: [1, 2] }],
  locations: [{ id: 'loc_market', name: 'the night market', description: '', imageUrl: null, source: null, moments: [1, 2], tourUrl: null }],
  props: [],
  moments: [
    moment(1, { inCut: true, frameUrl: '/api/projects/p/file/frames/composed/f1.png', clipUrl: '/api/projects/p/file/video/clips/c1.mp4', clipSec: 5 }),
    moment(2),
    moment(3, { inCut: true, frameUrl: '/api/projects/p/file/frames/composed/f3.png' }),
  ],
  audio: [], finalCut: null, activity: [{ text: 'Storyboard frames finished.', at: new Date().toISOString(), tone: 'good' }], references: [],
};

describe('studio media helpers', () => {
  it('uses the cut and sizes moments by clip length or the agreed running time', () => {
    const moments = timelineMoments(studio);
    expect(moments.map((m) => m.seq)).toEqual([1, 3]);
    expect(momentSeconds(studio, moments)).toEqual([5, 10]);
    expect(clock(65)).toBe('1:05');
  });

  it('lists every pointable item with its file', () => {
    const media = studioMedia(studio);
    expect(media.get('cast_a')?.thumb).toContain('cast/a.png');
    expect(media.get('clip:chr_0001')?.url).toContain('c1.mp4');
    expect(media.has('frame:chr_0002')).toBe(false);
  });
});

describe('Showcase', () => {
  beforeEach(() => useMorpheusStore.setState({ studio, selectedItems: [], comicPages: [] }));
  afterEach(cleanup);

  it('shows the brief, the timeline and activity on Project', () => {
    render(<Showcase />);
    expect(screen.getByRole('heading', { name: 'Neon Bazaar' })).toBeTruthy();
    expect(screen.getByText('Trailer')).toBeTruthy();
    expect(screen.getByText('Storyboard frames finished.')).toBeTruthy();
    expect(screen.getByText('A courier runs the night market.')).toBeTruthy();
    expect(screen.getByTestId('project-notes').textContent).toBe('Wet streets. No guns.');
    expect(screen.getByTestId('project-chronology').textContent).toContain('Moment 1 line');
    expect(screen.getByTestId('project-chronology').textContent).toContain('chr_0002');
  });

  it('shows the world, and shift-click points the director at a card', () => {
    render(<Showcase />);
    fireEvent.click(screen.getByTestId('showcase-tab-world'));
    const card = screen.getByRole('button', { name: /The Courier/ });
    fireEvent.click(card, { shiftKey: true });
    expect(useMorpheusStore.getState().selectedItems.map((i) => i.id)).toEqual(['cast_a']);
    expect(screen.getByText('Not rendered yet')).toBeTruthy();
  });

  it('keeps Comics unavailable until there are pages', () => {
    render(<Showcase />);
    fireEvent.click(screen.getByTestId('showcase-tab-media'));
    expect((screen.getByRole('tab', { name: 'Comics' }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText('Moment 1 line')).toBeTruthy();
  });

  it('renders the Obsidian-style interactive graph with character bubbles, field satellites, and opens the detail modal on click', () => {
    const richStudio: StudioView = {
      ...studio,
      authoredGraph: [
        {
          id: 'cast_elena',
          wave: '2',
          type: 'cast',
          title: 'Elena Vance',
          authoredBy: 'cast_author',
          scope: 'trailer',
          fields: {
            role: 'Lead courier',
            appearance: 'Lean runner with silver cybernetic ocular implant',
            wardrobe: 'Rain-slicked crimson trench coat',
            voice: 'Low raspy alto',
          },
          body: 'Elena runs the night market rooftops.',
          imageUrl: '/api/projects/p/file/cast/elena.png',
        },
        {
          id: 'loc_rooftop',
          wave: '2',
          type: 'loc',
          title: 'Neon Rooftop',
          authoredBy: 'location_author',
          scope: 'trailer',
          fields: {
            atmosphere: 'Heavy rain and holographic billboards',
            lighting: 'Cyan and sodium amber reflections',
          },
          body: 'High above the bazaar.',
        },
      ],
      authoredEdges: [
        { source: 'cast_elena', target: 'loc_rooftop', type: 'LOCATED_AT' },
      ],
    };
    useMorpheusStore.setState({ studio: richStudio, selectedItems: [], comicPages: [] });
    render(<Showcase />);

    const vault = screen.getByTestId('obsidian-graph-vault');
    expect(vault).toBeTruthy();

    // Character and location bubbles render with their names and field satellite tags
    const bubbles = screen.getAllByTestId('graph-node-bubble');
    expect(bubbles.some((b) => b.getAttribute('data-node-id') === 'cast_elena')).toBe(true);
    expect(bubbles.some((b) => b.getAttribute('data-node-id') === 'loc_rooftop')).toBe(true);

    const satellites = screen.getAllByTestId('graph-field-satellite');
    expect(satellites.some((s) => s.textContent?.includes('wardrobe · Rain-slicked crimson'))).toBe(true);

    // Clicking a field satellite bubble opens the detail modal and highlights that field
    const wardrobeSat = satellites.find((s) => s.textContent?.includes('wardrobe · Rain-slicked crimson'))!;
    fireEvent.click(wardrobeSat);

    const modal = screen.getByTestId('graph-node-modal');
    expect(modal).toBeTruthy();
    expect(modal.textContent).toContain('Elena Vance');
    expect(modal.textContent).toContain('Rain-slicked crimson trench coat');

    const wardrobeCard = screen.getByTestId('graph-modal-field-wardrobe');
    expect(wardrobeCard.className).toContain('is-highlighted');

    // Connected node chip appears and clicking it navigates the modal to that connected node
    const connections = screen.getByTestId('graph-modal-connections');
    expect(connections.textContent).toContain('Neon Rooftop');
    const connBtn = connections.querySelector('button')!;
    fireEvent.click(connBtn);
    expect(screen.getByTestId('graph-node-modal').textContent).toContain('Heavy rain and holographic billboards');

    // Close modal
    fireEvent.click(screen.getByRole('button', { name: 'Close node details' }));
    expect(screen.queryByTestId('graph-node-modal')).toBeNull();
  });
});

