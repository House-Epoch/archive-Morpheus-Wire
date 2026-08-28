// @vitest-environment jsdom
//
// The frame card has to show what went into the picture.
//
// It showed one line -- the composition -- while the payload carried the whole
// authored node beside it: who is in the shot and in which state, where the
// camera is and why it faces that way, the light, the weather, the sound, the
// palette, and the packaged prompt actually sent to the renderer. When a frame
// comes back wrong (a crow drawn as a person, a cast member drawn as a
// stranger) the reason is in one of those fields, and none of them were on
// screen.
//
// The payload below is the real shape, taken from a live film frame and a live
// comic panel: the two dialects Story Atom writes, which differ in where the
// cast is recorded (`subjects` vs `cast_age_state`).
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { FrameAtomDetails } from './FrameAtomDetails';

const FILM_FRAME: Record<string, unknown> = {
  shot: 'medium',
  view: 'eye',
  angle: 'level',
  focus: 'cast_keeper',
  composition: 'keeper at the desk, ledger open under the lamp',
  position: 'seated, left of frame',
  bearing: 'rad_060',
  light: 'lamp warm, storm blue through the glass',
  weather: 'gale',
  sound: 'rain on glass',
  motion_phase: 'settle',
  palette_roles: ['brass', 'storm blue'],
  subjects: ['cast_keeper at age_keeper_adult'],
  props: ['prop_ledger'],
  dialogue: ['dlg_0001'],
  delivery_order: 1,
  evt_id: 'evt_0001',
  references: {
    cast: [
      {
        cast_id: 'cast_keeper',
        age_id: 'age_keeper_adult',
        state_id: 'state_keeper_lighthouse_working',
      },
    ],
    props: ['prop_ledger'],
    prop_modes: [],
    location: 'subloc_lighthouse_quarters',
  },
  image_prompt:
    'A medium shot at eye level of the lighthouse keeper seated at her desk, the ledger open beneath a warm lamp while the gale drives rain across the glass behind her.',
};

const COMIC_PANEL: Record<string, unknown> = {
  cast_age_state: ['cast_wren at age_wren_adult in state_wren_on_backward_route'],
  prop_state: ['prop_brass_route_key in mode_brass_route_key_carried'],
  location: 'loc_city',
  description: 'Wren walks along a stone-paved street. A crow sits on a ledge ahead, watching.',
  references: {
    cast: [
      {
        cast_id: 'cast_wren',
        age_id: 'age_wren_adult',
        state_id: 'state_wren_on_backward_route',
      },
    ],
    props: ['prop_brass_route_key'],
    prop_modes: ['mode_brass_route_key_carried'],
    location: 'loc_city',
  },
};

afterEach(cleanup);

describe('the frame card shows the whole authored node', () => {
  it('names who is in the shot and which state picks their reference', () => {
    render(<FrameAtomDetails atom={FILM_FRAME} />);

    // The state is the field that chooses the reference image. Showing the
    // cast without it is how a wardrobe mismatch stays invisible.
    expect(
      screen.getByText(/cast_keeper.*age_keeper_adult.*state_keeper_lighthouse_working/),
    ).toBeTruthy();
    expect(screen.getByText('subloc_lighthouse_quarters')).toBeTruthy();
    expect(screen.getByText('prop_ledger')).toBeTruthy();
  });

  it('shows the camera, the world and the prompt, not just the composition', () => {
    render(<FrameAtomDetails atom={FILM_FRAME} />);

    for (const value of [
      'medium',
      'rad_060',
      'lamp warm, storm blue through the glass',
      'gale',
      'rain on glass',
      'settle',
    ]) {
      expect(screen.getByText(value), `${value} must be on the card`).toBeTruthy();
    }
    expect(screen.getByText(/A medium shot at eye level of the lighthouse keeper/)).toBeTruthy();
  });

  it('reads a comic panel, which records its cast in a different field', () => {
    render(<FrameAtomDetails atom={COMIC_PANEL} />);

    // Once, not twice. The panel states its cast as a raw phrase and again as
    // a resolved reference; showing both reads as two facts about the shot.
    expect(
      screen.getAllByText(/cast_wren.*age_wren_adult.*state_wren_on_backward_route/),
    ).toHaveLength(1);
    // The prop's mode is its appearance in this panel -- a different reference
    // from the prop's base plate.
    expect(screen.getByText('mode_brass_route_key_carried')).toBeTruthy();
  });

  it('keeps the detail inside its own scroll box', () => {
    const { container } = render(<FrameAtomDetails atom={FILM_FRAME} />);
    // The card is a grid cell. Without a scroller, a long prompt sets the
    // cell's height and tears the row it sits in.
    expect(container.querySelector('.frame-atom-scroll')).toBeTruthy();
  });

  it('falls back to the prompt text when there is no authored node', () => {
    render(<FrameAtomDetails atom={undefined} fallbackText="Frame prompt pending." />);
    expect(screen.getByText('Frame prompt pending.')).toBeTruthy();
  });

  it('renders nothing at all rather than an empty box', () => {
    const { container } = render(<FrameAtomDetails atom={{}} />);
    expect(container.firstChild).toBeNull();
  });
});

describe('copying the frame details', () => {
  let written: string[];

  beforeEach(() => {
    written = [];
    Object.assign(navigator, {
      clipboard: {
        writeText: vi.fn((text: string) => {
          written.push(text);
          return Promise.resolve();
        }),
      },
    });
  });

  it('copies every field, not only the visible ones', async () => {
    render(<FrameAtomDetails atom={FILM_FRAME} />);
    fireEvent.click(screen.getByRole('button', { name: /copy/i }));

    expect(written).toHaveLength(1);
    expect(written[0]).toContain('state_keeper_lighthouse_working');
    expect(written[0]).toContain('rad_060');
    expect(written[0]).toContain('A medium shot at eye level');
  });

  it('does not open the lightbox the card opens on click', () => {
    // The whole panel has an onClick that opens a full-screen viewer. Copying
    // a prompt must not also throw the reader into it.
    const cardClicked = vi.fn();
    render(
      <div onClick={cardClicked}>
        <FrameAtomDetails atom={FILM_FRAME} />
      </div>,
    );

    fireEvent.click(screen.getByRole('button', { name: /copy/i }));
    expect(cardClicked).not.toHaveBeenCalled();
  });

  it('does not open it when the reader scrolls the box either', () => {
    const cardClicked = vi.fn();
    const { container } = render(
      <div onClick={cardClicked}>
        <FrameAtomDetails atom={FILM_FRAME} />
      </div>,
    );

    fireEvent.click(container.querySelector('.frame-atom-scroll') as Element);
    expect(cardClicked).not.toHaveBeenCalled();
  });
});

describe('the class names exist in the stylesheet', () => {
  // Precedent: the Pages grid once referenced three classes that were never
  // added to App.css, and the card rendered as bare text. Nothing in review
  // catches that, because the JSX is correct and the CSS is simply absent.
  const css = readFileSync(join(__dirname, '..', 'App.css'), 'utf8');
  const source = readFileSync(join(__dirname, 'FrameAtomDetails.tsx'), 'utf8');

  // Scanned rather than parsed out of `className=`, because one of them is
  // built in a template literal (`frame-atom-copy${copied ? ...}`) and a
  // quote-anchored match silently skips it -- which would leave the copy
  // button unstyled and the test still green.
  const used = new Set([...source.matchAll(/\bframe-atom[a-z-]*/g)].map((match) => match[0]));

  it('uses at least the container, the scroller and the copy button', () => {
    expect(used.has('frame-atom')).toBe(true);
    expect(used.has('frame-atom-scroll')).toBe(true);
    expect(used.has('frame-atom-copy')).toBe(true);
  });

  for (const name of ['frame-atom', 'frame-atom-scroll', 'frame-atom-copy', 'frame-atom-rows', 'frame-atom-row', 'frame-atom-fallback']) {
    it(`styles .${name}`, () => {
      expect(css).toContain(`.${name}`);
    });
  }

  it('constrains the height and scrolls the overflow', () => {
    const block = css.slice(css.indexOf('.frame-atom-scroll {'));
    expect(block).toContain('overflow-y: auto');
    expect(block).toContain('max-height');
  });
});

describe('the Frames tab keeps its thumbnail copy minimal', () => {
  const panel = readFileSync(join(__dirname, 'DetailPanel.tsx'), 'utf8');

  it('shows only the authored composition in thumbnail copy', () => {
    expect(panel).toContain('function frameThumbnailComposition');
    expect(panel).toContain('const composition = frameThumbnailComposition(frame, entityNames);');
    expect(panel).not.toContain('<FrameAtomDetails');
  });

  it('keeps the image view free of text overlays', () => {
    expect(panel).not.toContain('storyboard-panel-overlay');
  });

  it('does not expose the internal hero-frame vocabulary', () => {
    const timeline = readFileSync(join(__dirname, 'TimelineBar.tsx'), 'utf8');
    expect(panel).not.toContain('Beat hero');
    expect(panel).not.toContain('storyboard-panel-hero-mark');
    expect(timeline).not.toContain('hero selected');
    expect(timeline).not.toContain('timeline hero');
  });

  it('does not expose schema rebuild notifications or controls', () => {
    const agentChat = readFileSync(join(__dirname, 'AgentChat.tsx'), 'utf8');
    expect(agentChat).not.toContain('Schema update available');
    expect(agentChat).not.toContain('schema-update-banner');
    expect(agentChat).not.toContain('refreshSchema');
  });
});
