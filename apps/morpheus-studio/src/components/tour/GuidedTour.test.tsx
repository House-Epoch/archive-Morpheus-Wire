import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { GuidedTour } from './GuidedTour';
import { HelpButton, OPEN_TOUR_EVENT } from './HelpButton';
import { markTourSeen, tourSeen, type TourActions, type TourStep } from './tourSteps';

const actions = (): TourActions => ({
  openSettings: vi.fn(), closeSettings: vi.fn(), goProjects: vi.fn(),
  ensureDemo: vi.fn().mockResolvedValue(true), openDemo: vi.fn().mockResolvedValue(true),
});

function place(id: string) {
  const el = document.createElement('div');
  el.id = id;
  // jsdom lays nothing out; give the target a size so the tour accepts it.
  el.getBoundingClientRect = () => ({ x: 40, y: 40, left: 40, top: 40, width: 120, height: 40, right: 160, bottom: 80, toJSON: () => ({}) });
  document.body.appendChild(el);
  return el;
}

const title = () => document.querySelector('#mw-tour-title')?.textContent;
const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });

describe('guided tour', () => {
  let leaveA: ReturnType<typeof vi.fn>;
  let steps: TourStep[];

  beforeEach(() => {
    place('a');
    place('d');
    leaveA = vi.fn();
    steps = [
      { id: 'hello', welcome: true, title: 'Hello', body: 'Welcome.' },
      { id: 'a', title: 'Step A', body: 'First.', target: '#a', enter: (ctx) => ctx.openSettings('models'), leave: leaveA },
      { id: 'skipped', title: 'Not this', body: 'Skipped by when.', target: '#a', when: () => false },
      { id: 'self-skip', title: 'Nor this', body: 'Its enter says no.', target: '#a', enter: () => false },
      { id: 'd', title: 'Step D', body: 'Last.', target: '#d', examples: ['Make it rain.'] },
    ];
  });
  afterEach(() => { cleanup(); document.body.innerHTML = ''; localStorage.clear(); });

  it('opens on the welcome card, then walks the steps that apply', async () => {
    const tourActions = actions();
    const onClose = vi.fn();
    render(<GuidedTour actions={tourActions} onClose={onClose} steps={steps} />);
    await settle();
    expect(title()).toBe('Hello');
    expect(screen.getByTestId('tour-next').textContent).toContain('Start the tour');

    fireEvent.click(screen.getByTestId('tour-next'));
    await settle();
    expect(title()).toBe('Step A');
    expect(tourActions.openSettings).toHaveBeenCalledWith('models');
    expect(screen.getByTestId('tour-count').textContent).toBe('1 of 4');

    // "skipped" (when) and "self-skip" (enter returned false) are passed over.
    fireEvent.click(screen.getByTestId('tour-next'));
    await settle();
    expect(title()).toBe('Step D');
    expect(leaveA).toHaveBeenCalledTimes(1);
    expect(screen.getByText('“Make it rain.”')).toBeTruthy();
    expect(screen.getByTestId('tour-next').textContent).toBe('Finish');

    fireEvent.click(screen.getByTestId('tour-back'));
    await settle();
    expect(title()).toBe('Step A');

    fireEvent.click(screen.getByTestId('tour-next'));
    await settle();
    fireEvent.click(screen.getByTestId('tour-next'));
    await settle();
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('closes on Escape and runs the open step’s leave', async () => {
    const onClose = vi.fn();
    render(<GuidedTour actions={actions()} onClose={onClose} steps={steps} />);
    await settle();
    fireEvent.click(screen.getByTestId('tour-next'));
    await settle();
    fireEvent.keyDown(window, { key: 'Escape' });
    await settle();
    expect(leaveA).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('remembers that the tour was seen on this computer', () => {
    expect(tourSeen()).toBe(false);
    markTourSeen();
    expect(tourSeen()).toBe(true);
  });

  it('the help button asks the studio to replay the tour, in the corner or on the composer', () => {
    const open = vi.fn();
    window.addEventListener(OPEN_TOUR_EVENT, open);
    const { rerender } = render(<HelpButton />);
    const button = screen.getByRole('button', { name: 'Help: take the guided tour again' });
    expect(screen.getByRole('tooltip').textContent).toBe('Anytime you need help, click this button');
    expect(button.className).toBe('mw-help');
    fireEvent.click(button);
    expect(open).toHaveBeenCalledTimes(1);
    rerender(<HelpButton docked />);
    expect(screen.getByTestId('help-button').className).toBe('mw-help is-docked');
    window.removeEventListener(OPEN_TOUR_EVENT, open);
  });
});
