// @vitest-environment jsdom
//
// Every tab strip has to follow the project's scope, not just the one that
// happened to be written scope-aware.
//
// `projectTabsForScopes` has been right since the Pages tab existed, and
// lib/projectTabs.scope.test.ts covers it thoroughly -- but only DetailPanel
// ever called it. LeftPanel and MobileDetailView iterated `PROJECT_TABS`, the
// film-shaped `projectTabsForScopes(null)` default, so on both surfaces a
// comic was offered a Frames tab its pipeline renders nothing into and a Video
// tab reading `timelineFrames[].videoUrl` it never populates, while Pages --
// the only thing a comic makes -- had no tab at all. On mobile the constant
// was module-level, so it could not have followed the scope even in principle.
//
// These render the real components against a comic project, because that is
// the thing the lib test cannot see: which strip a surface actually draws.
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { LeftPanel } from './LeftPanel';
import { MobileDetailView } from './MobileDetailView';
import { useMorpheusStore } from '../store';
import type { ComicPage, Project, ProjectScope } from '../types';

const BASE_STATE = useMorpheusStore.getState();

function comicPage(number: number, panels: number): ComicPage {
  return {
    id: `page_${number}`,
    sceneId: 'scene_1',
    number,
    sequence: number,
    frameIds: Array.from({ length: panels }, (_, index) => `frame_${number}_${index}`),
    beatIds: ['beat_1'],
    imageUrl: `https://example.test/page_${number}.png`,
    thumbnailUrl: null,
    imagePath: `pages/page_${number}.png`,
    status: 'complete',
  };
}

function selectProjectWithScopes(scopes: ProjectScope[], pages: ComicPage[] = []) {
  const project = {
    id: 'project_1',
    name: 'Scope Case',
    description: '',
    // `video_review` unlocks the stage-6 tabs (Pages shares Video's gate), so
    // the strip is asserted in the window where a comic's pages actually exist.
    status: 'video_review',
    createdAt: new Date(),
    updatedAt: new Date(),
    creativityLevel: 'balanced',
    projectScope: scopes[0],
    projectScopes: scopes,
    beatBudget: 'auto',
    generationMode: 'assisted',
    progress: 80,
  } as unknown as Project;
  useMorpheusStore.setState({
    currentProject: project,
    projects: [project],
    comicPages: pages,
  });
}

/** The tab labels one strip renders, in order. */
function stripLabels(container: HTMLElement): string[] {
  return within(container)
    .getAllByRole('button')
    .map((button) => button.textContent?.trim() || '')
    .filter(Boolean);
}

beforeEach(() => {
  useMorpheusStore.setState(BASE_STATE, true);
});

afterEach(() => {
  // This project has no vitest setup file, so RTL's auto-cleanup is never
  // registered: without this every render stays in document.body and a
  // `screen` query matches the previous test's tab strip first.
  cleanup();
  useMorpheusStore.setState(BASE_STATE, true);
});

describe.each([
  ['LeftPanel', () => render(<LeftPanel />)],
  ['MobileDetailView', () => render(<MobileDetailView />)],
])('%s tab strip', (_name, renderStrip) => {
  it('offers a comic its Pages tab and neither Frames nor Video', () => {
    selectProjectWithScopes(['comic'], [comicPage(1, 4)]);

    const { container } = renderStrip();
    const labels = stripLabels(container);

    expect(labels).toContain('Pages');
    expect(labels).not.toContain('Frames');
    expect(labels).not.toContain('Video');
  });

  it('leaves a film project its Frames and Video tabs', () => {
    selectProjectWithScopes(['film']);

    const { container } = renderStrip();
    const labels = stripLabels(container);

    expect(labels).toContain('Frames');
    expect(labels).toContain('Video');
    expect(labels).not.toContain('Pages');
  });

  it('gives a trailer its Cut tab in place of Script', () => {
    // Story Atom gives a trailer its own stage-3 phase: `cut` selects and
    // orders shots across the whole graph instead of decomposing a story into
    // beats. All three panels have rendered a `cut` case since that landed --
    // the two film-shaped strips just never offered the tab that reaches it,
    // so the trailer's authoring surface looked like it had been reverted.
    selectProjectWithScopes(['trailer']);

    const { container } = renderStrip();
    const labels = stripLabels(container);

    expect(labels).toContain('Cut');
    expect(labels).not.toContain('Script');
    // A trailer still draws frames and renders clips; only the authoring slot
    // differs from film.
    expect(labels).toContain('Frames');
    expect(labels).toContain('Video');
  });

  it('shows a film+trailer mix both authoring tabs', () => {
    // Two pipelines on one graph: hiding whichever lane the project was not
    // named for loses half its authoring surface.
    selectProjectWithScopes(['film', 'trailer']);

    const { container } = renderStrip();
    const labels = stripLabels(container);

    expect(labels).toContain('Script');
    expect(labels).toContain('Cut');
  });

  it('keeps the film-shaped strip when the summary carries no scopes', () => {
    // Legacy rows and cold row-only summaries: hiding a tab the project may
    // need is worse than showing one it does not.
    selectProjectWithScopes([]);

    const { container } = renderStrip();
    const labels = stripLabels(container);

    expect(labels).toContain('Frames');
    expect(labels).toContain('Video');
  });
});

describe('MobileDetailView pages surface', () => {
  it('draws the rendered pages with their panel counts', () => {
    // Mobile had no `pages` case at all, so selecting the tab fell through to
    // the placeholder ("Content for pages tab"). The count comes from the
    // page's own frameIds -- the panels Story Atom wired onto it -- not from
    // frame renders, which a comic never produces.
    selectProjectWithScopes(['comic'], [comicPage(1, 4), comicPage(2, 6)]);

    render(<MobileDetailView />);
    const pagesTab = screen
      .getAllByRole('button')
      .find((button) => button.textContent?.trim() === 'Pages');
    expect(pagesTab).toBeTruthy();
    fireEvent.click(pagesTab as HTMLElement);

    const grid = screen.getByTestId('mobile-comic-pages-grid');
    expect(within(grid).getByText(/Page 1 · 4 panels/)).toBeTruthy();
    expect(within(grid).getByText(/Page 2 · 6 panels/)).toBeTruthy();
  });
});

describe('MobileDetailView video surface', () => {
  it('previews durable timeline clips before a final export exists', () => {
    selectProjectWithScopes(['film']);
    useMorpheusStore.setState({
      timelineFrames: [
        {
          id: 'frame_2',
          sequence: 2,
          videoUrl: 'https://example.test/frame_2.mp4',
          imageUrl: 'https://example.test/frame_2.png',
        },
      ] as never,
      reports: {},
    });

    render(<MobileDetailView />);
    fireEvent.click(screen.getByRole('button', { name: 'Video' }));

    const preview = screen.getByTestId('mobile-video-preview');
    const video = within(preview).getByLabelText('Rendered timeline clip 2');
    expect(video.getAttribute('src')).toBe('https://example.test/frame_2.mp4');
    expect(within(preview).getByText('1 rendered timeline clip')).toBeTruthy();
  });
});
