// @vitest-environment jsdom
//
// A comic's strip replaces the video timeline, and the video timeline has
// always been able to move: TimelineBar carries prev/next (`stepPlayableClip`)
// and clicking a clip selects that clip. The page strip had neither.
//
// Every thumbnail in the rail ran `setActiveTab('pages')` and nothing else, so
// clicking page 14 and clicking page 1 did exactly the same thing — land you
// at the top of the Pages grid — and there was no control that stepped from
// one page to the next at all. On a 23-page issue that leaves the rail as
// decoration: the only way to reach a page is to scroll the grid hunting for
// it.
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { ComicPageStrip } from './ComicPageStrip';
import { useMorpheusStore } from '../store';
import type { ComicPage } from '../types';

const BASE_STATE = useMorpheusStore.getState();

function comicPage(number: number): ComicPage {
  return {
    id: `page_${number}`,
    sceneId: 'scene_1',
    number,
    sequence: number,
    frameIds: [`frame_${number}`],
    beatIds: ['beat_1'],
    imageUrl: `https://example.test/page_${number}.png`,
    thumbnailUrl: null,
    imagePath: `comic/pages/page_${number}.png`,
    status: 'complete',
  };
}

const PAGES = [comicPage(1), comicPage(2), comicPage(3)];

beforeEach(() => {
  useMorpheusStore.setState({
    ...BASE_STATE,
    comicPages: PAGES,
    selectedComicPageId: null,
    activeTab: 'outline',
    isTimelineCollapsed: false,
    isTimelineExpanded: false,
  });
  // jsdom has no layout, so the scroll-into-view the strip performs is a no-op
  // it does not implement. Stubbed so the click path under test runs to the end.
  Element.prototype.scrollIntoView = () => {};
});

afterEach(() => {
  cleanup();
  useMorpheusStore.setState(BASE_STATE);
});

describe('comic page strip navigation', () => {
  it('opens the page that was clicked, not just the Pages tab', () => {
    render(<ComicPageStrip />);

    fireEvent.click(screen.getByTestId('comic-page-page_3'));

    const state = useMorpheusStore.getState();
    // Both halves matter: the tab is where a page is readable, and the
    // selection is which page. Switching without selecting is what this strip
    // used to do, and it landed on page 1 whichever thumbnail you pressed.
    expect(state.activeTab).toBe('pages');
    expect(state.selectedComicPageId).toBe('page_3');
  });

  it('steps forward and back through the issue', () => {
    useMorpheusStore.setState({ selectedComicPageId: 'page_2' });
    render(<ComicPageStrip />);

    fireEvent.click(screen.getByTestId('comic-page-next'));
    expect(useMorpheusStore.getState().selectedComicPageId).toBe('page_3');

    fireEvent.click(screen.getByTestId('comic-page-prev'));
    expect(useMorpheusStore.getState().selectedComicPageId).toBe('page_2');
  });

  it('opens the first page when nothing is selected yet', () => {
    render(<ComicPageStrip />);

    // Forward from no selection has to do something on the first press, or the
    // control reads as broken until you have already clicked into the rail.
    fireEvent.click(screen.getByTestId('comic-page-next'));

    expect(useMorpheusStore.getState().selectedComicPageId).toBe('page_1');
    expect(useMorpheusStore.getState().activeTab).toBe('pages');
  });

  it('cannot step off either end of the issue', () => {
    useMorpheusStore.setState({ selectedComicPageId: 'page_1' });
    render(<ComicPageStrip />);

    const disabled = (testId: string) =>
      (screen.getByTestId(testId) as HTMLButtonElement).disabled;

    expect(disabled('comic-page-prev')).toBe(true);
    expect(disabled('comic-page-next')).toBe(false);

    fireEvent.click(screen.getByTestId('comic-page-next'));
    fireEvent.click(screen.getByTestId('comic-page-next'));

    expect(useMorpheusStore.getState().selectedComicPageId).toBe('page_3');
    expect(disabled('comic-page-next')).toBe(true);
  });

  it('marks the selected page in the rail', () => {
    useMorpheusStore.setState({ selectedComicPageId: 'page_2' });
    render(<ComicPageStrip />);

    // The highlight is the only thing telling the operator where stepping
    // will go next.
    expect(screen.getByTestId('comic-page-page_2').getAttribute('aria-current')).toBe('true');
    expect(screen.getByTestId('comic-page-page_1').getAttribute('aria-current')).toBeNull();
    expect(screen.getByTestId('comic-page-page_2').className).toContain('is-selected');
  });

  it('reads out the position within the issue', () => {
    useMorpheusStore.setState({ selectedComicPageId: 'page_2' });
    render(<ComicPageStrip />);

    expect(screen.getByText('2 / 3')).toBeTruthy();
  });

  it('offers no stepping controls for a single-page issue', () => {
    useMorpheusStore.setState({ comicPages: [comicPage(1)] });
    render(<ComicPageStrip />);

    expect(screen.queryByTestId('comic-page-next')).toBeNull();
    expect(screen.queryByTestId('comic-page-prev')).toBeNull();
  });
});
