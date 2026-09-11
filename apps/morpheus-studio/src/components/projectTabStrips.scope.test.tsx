// @vitest-environment jsdom
//
// Scope shaping still matters after the client-facing journey collapses the
// mechanical authoring tabs. LeftPanel remains a compatibility/internal strip;
// MobileDetailView now presents Project / World / Frames / Video (or Pages for
// comics) and must not be tested as if Script/Cut were still client steps.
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

function selectLegacySingularProject(scope: ProjectScope, pages: ComicPage[] = []) {
  const project = {
    id: 'legacy_project',
    name: 'Legacy Scope Case',
    description: '',
    status: 'video_review',
    createdAt: new Date(),
    updatedAt: new Date(),
    creativityLevel: 'balanced',
    projectScope: scope,
    projectScopes: undefined,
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

/** Button text from the compatibility strip, where labels are still mechanical. */
function stripLabels(container: HTMLElement): string[] {
  return within(container)
    .getAllByRole('button')
    .map((button) => button.textContent?.trim() || '')
    .filter(Boolean);
}

/** Client-facing journey labels, excluding progress text and action buttons. */
function journeyLabels(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll<HTMLElement>('.project-journey-label'))
    .map((element) => element.textContent?.trim() || '')
    .filter(Boolean);
}

beforeEach(() => {
  useMorpheusStore.setState(BASE_STATE, true);
});

afterEach(() => {
  cleanup();
  useMorpheusStore.setState(BASE_STATE, true);
});

describe('LeftPanel compatibility scope strip', () => {
  it('offers a comic Pages and neither Frames nor Video', () => {
    selectProjectWithScopes(['comic'], [comicPage(1, 4)]);
    const { container } = render(<LeftPanel />);
    const labels = stripLabels(container);
    expect(labels).toContain('Pages');
    expect(labels).not.toContain('Frames');
    expect(labels).not.toContain('Video');
  });

  it('keeps film Frames and Video', () => {
    selectProjectWithScopes(['film']);
    const { container } = render(<LeftPanel />);
    const labels = stripLabels(container);
    expect(labels).toContain('Frames');
    expect(labels).toContain('Video');
    expect(labels).not.toContain('Pages');
  });

  it('keeps trailer Cut in place of Script internally', () => {
    selectProjectWithScopes(['trailer']);
    const { container } = render(<LeftPanel />);
    const labels = stripLabels(container);
    expect(labels).toContain('Cut');
    expect(labels).not.toContain('Script');
    expect(labels).toContain('Frames');
    expect(labels).toContain('Video');
  });

  it('keeps both internal authoring routes for a film+trailer mix', () => {
    selectProjectWithScopes(['film', 'trailer']);
    const { container } = render(<LeftPanel />);
    const labels = stripLabels(container);
    expect(labels).toContain('Script');
    expect(labels).toContain('Cut');
  });
});

describe('MobileDetailView client journey', () => {
  it('offers a comic Project / World / Pages and no film destinations', () => {
    selectProjectWithScopes(['comic'], [comicPage(1, 4)]);
    const { container } = render(<MobileDetailView />);
    const labels = journeyLabels(container);

    expect(labels).toEqual(['Project', 'World', 'Pages']);
    expect(labels).not.toContain('Frames');
    expect(labels).not.toContain('Video');
    expect(labels).not.toContain('Script');
    expect(labels).not.toContain('Cut');
  });

  it('offers a film Project / World / Frames / Video', () => {
    selectProjectWithScopes(['film']);
    const { container } = render(<MobileDetailView />);
    expect(journeyLabels(container)).toEqual(['Project', 'World', 'Frames', 'Video']);
  });

  it('keeps trailer authoring inside Project rather than exposing Cut', () => {
    selectProjectWithScopes(['trailer']);
    const { container } = render(<MobileDetailView />);
    const labels = journeyLabels(container);

    expect(labels).toEqual(['Project', 'World', 'Frames', 'Video']);
    expect(labels).not.toContain('Cut');
    expect(labels).not.toContain('Script');
  });

  it('keeps mixed film+trailer authoring inside the same Project surface', () => {
    selectProjectWithScopes(['film', 'trailer']);
    const { container } = render(<MobileDetailView />);
    expect(journeyLabels(container)).toEqual(['Project', 'World', 'Frames', 'Video']);
  });

  it('honors a legacy singular comic scope before projectScopes hydration', () => {
    selectLegacySingularProject('comic', [comicPage(1, 4)]);
    const { container } = render(<MobileDetailView />);
    expect(journeyLabels(container)).toEqual(['Project', 'World', 'Pages']);
  });

  it('keeps the conservative film-shaped journey when no scope exists', () => {
    selectProjectWithScopes([]);
    const { container } = render(<MobileDetailView />);
    expect(journeyLabels(container)).toEqual(['Project', 'World', 'Frames', 'Video']);
  });
});

describe('MobileDetailView pages surface', () => {
  it('draws rendered pages with their panel counts', () => {
    selectProjectWithScopes(['comic'], [comicPage(1, 4), comicPage(2, 6)]);

    render(<MobileDetailView />);
    fireEvent.click(screen.getByRole('button', { name: /^Pages/ }));

    const grid = screen.getByTestId('mobile-comic-pages-grid');
    expect(within(grid).getByText(/Page 1 · 4 panels/)).toBeTruthy();
    expect(within(grid).getByText(/Page 2 · 6 panels/)).toBeTruthy();
  });

  it('offers comic export from Pages only when a deliverable exists', () => {
    selectProjectWithScopes(['comic'], [comicPage(1, 4)]);
    useMorpheusStore.setState({ reports: { comicPdf: 'https://example.test/comic.pdf' } as never });

    render(<MobileDetailView />);
    expect(screen.queryByRole('button', { name: 'Export' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /^Pages/ }));
    expect(screen.getByRole('button', { name: 'Export' })).toBeTruthy();
  });
});

describe('MobileDetailView video surface', () => {
  it('previews durable timeline clips and preserves film export access', () => {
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
    fireEvent.click(screen.getByRole('button', { name: /^Video/ }));

    const preview = screen.getByTestId('mobile-video-preview');
    const video = within(preview).getByLabelText('Rendered timeline clip 2');
    expect(video.getAttribute('src')).toBe('https://example.test/frame_2.mp4');
    expect(within(preview).getByText('1 rendered timeline clip')).toBeTruthy();
    expect(within(preview).getByRole('button', { name: 'Export' })).toBeTruthy();
  });
});