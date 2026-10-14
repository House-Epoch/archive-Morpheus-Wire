import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useMorpheusStore } from '../../store';
import type { Project, StudioCover, StudioView, WorkspaceSnapshot } from '../../types';
import { CoverStandIn } from './CoverStandIn';
import { coverScene, hashSeed } from './coverScene';
import { coverRoute, coverRouteLine } from './coverArt';
import { ProjectShelf } from './ProjectShelf';
import { Showcase } from './Showcase';

const noCover: StudioCover = {
  path: null, url: null, source: null, model: null, route: null, prompt: '', ingredients: [], createdAt: null, file: null,
  history: [], styleReference: true,
  available: [{ id: 'cast_mara', kind: 'cast', name: 'Mara' }, { id: 'loc_harbor', kind: 'locations', name: 'the stone harbor' }],
};

const studio = (cover: StudioCover | null): StudioView => ({
  brief: { name: 'Harbor Light', scope: 'film', style: 'live_clear', aspect: '16:9', premise: 'Mara keeps the light.', logline: '', look: '',
    durationSec: 20, coverUrl: cover?.url ?? null, cover },
  cast: [], locations: [], props: [], moments: [], audio: [], finalCut: null, activity: [], references: [], comicPages: [],
});

function mockApi(overrides: Partial<ElectronAPI> = {}) {
  const api = {
    chatUpload: vi.fn(async () => ({ ok: true, attachments: [{ name: 'mine.png', path: 'references/dropbox/mine.png', kind: 'image' }] })),
    chatSetCover: vi.fn(async () => ({ ok: true, cover: 'project_cover.png', source: 'upload' })),
    chatCoverRequest: vi.fn(async () => ({ ok: true, plan: { route: 'edit', model: 'gpt_image_2_5' } })),
    chatRecord: vi.fn(async () => ({ ok: true })),
    runStage: vi.fn(async () => ({ ok: true, run_id: 'r1', model: 'gpt_image_2_5' })),
    onPipelineProgress: vi.fn(() => () => undefined),
    listLocalProjects: vi.fn(async () => []),
    getSettings: vi.fn(async () => ({})),
    openInExplorer: vi.fn(async () => true),
    ...overrides,
  };
  window.electronAPI = api as unknown as ElectronAPI;
  return api;
}

const openCoverTab = () => {
  render(<Showcase />);
  fireEvent.click(screen.getByTestId('showcase-tab-media'));
  fireEvent.click(screen.getByTestId('media-tab-cover'));
};

afterEach(() => {
  cleanup();
  delete (window as { electronAPI?: ElectronAPI }).electronAPI;
  try { localStorage.removeItem('morpheus.reduceMotion'); } catch { /* storage may be unavailable */ }
});

describe('the cover stand-in', () => {
  it('is the same scene for the same project and a different one for another', () => {
    expect(coverScene('proj_0f570649201d')).toEqual(coverScene('proj_0f570649201d'));
    expect(hashSeed('a')).not.toBe(hashSeed('b'));
    const scenes = Array.from({ length: 12 }, (_, i) => coverScene(`proj_${i}`));
    expect(new Set(scenes.map((s) => s.family)).size).toBeGreaterThan(1);
    expect(new Set(scenes.map((s) => JSON.stringify(s.glows))).size).toBe(12);
  });

  it('keeps to the night background and the Morpheus ramp', () => {
    const scene = coverScene('proj_13d85abb369a');
    expect(scene.sky[2]).toBe('#0B0E14');
    expect([...scene.ramp].sort()).toEqual(['#8DF0FF', '#B9C6FF', '#C4A6FF']);
    expect(scene.bands.every((b) => /^M-200 /.test(b.line))).toBe(true);
  });

  it('moves slowly, and holds still when motion is reduced', () => {
    const { container, unmount } = render(<CoverStandIn seed="proj_a" />);
    const svg = container.querySelector('svg')!;
    expect(svg.getAttribute('class')).toBe('mw-cover-art');
    expect(container.querySelectorAll('.mw-flow').length).toBeGreaterThan(2);
    unmount();
    localStorage.setItem('morpheus.reduceMotion', '1');
    const still = render(<CoverStandIn seed="proj_a" title="Harbor Light" />);
    expect(still.container.querySelector('svg')!.getAttribute('class')).toContain('is-still');
    expect(still.container.querySelector('text')?.textContent).toBe('Harbor Light');
  });
});

describe('the shelf', () => {
  const card = (id: string, coverImageUrl: string | null): WorkspaceSnapshot['project'] => ({
    id, name: id === 'proj_a' ? 'With cover' : 'No cover', description: '', status: 'in_production', progress: 20,
    createdAt: '2026-10-01T00:00:00Z', updatedAt: id === 'proj_a' ? '2026-10-02T00:00:00Z' : '2026-10-03T00:00:00Z', coverImageUrl,
    mediaStyle: 'live_clear', projectScope: 'film',
  });

  it('shows the cover when there is one and the project’s own stand-in instead of a shared photo when not', async () => {
    mockApi({ listLocalProjects: vi.fn(async () => [card('proj_a', '/api/projects/a/file/project_cover.png?v=1'), card('proj_b', null)]) });
    const { container } = render(<ProjectShelf onOpen={() => undefined} onCreate={() => undefined} creating={false}
      createError={null} showNew={false} setShowNew={() => undefined} />);
    const withCover = await screen.findByTestId('shelf-poster-proj_a');
    expect(withCover.querySelector('img')?.getAttribute('src')).toContain('project_cover.png');
    const without = screen.getByTestId('shelf-poster-proj_b');
    expect(without.querySelector('[data-testid="cover-stand-in"]')).toBeTruthy();
    expect(without.textContent).toContain('No cover');
    // The featured project (most recent, no cover) uses its stand-in too; nothing points at the old shared photo.
    expect(screen.getByTestId('shelf-feature').querySelectorAll('[data-testid="cover-stand-in"]').length).toBe(2);
    expect(container.innerHTML).not.toContain('/media-styles/');
  });

  it('falls back to the stand-in when a cover fails to load', async () => {
    mockApi({ listLocalProjects: vi.fn(async () => [card('proj_a', '/missing.png')]) });
    render(<ProjectShelf onOpen={() => undefined} onCreate={() => undefined} creating={false}
      createError={null} showNew={false} setShowNew={() => undefined} />);
    const poster = await screen.findByTestId('shelf-poster-proj_a');
    fireEvent.error(poster.querySelector('img')!);
    expect(poster.querySelector('[data-testid="cover-stand-in"]')).toBeTruthy();
  });
});

describe('Media → Cover art', () => {
  beforeEach(() => {
    useMorpheusStore.setState({
      currentProject: { id: 'proj_harbor', name: 'Harbor Light', localPath: 'D:/projects/harbor' } as Project,
      selectedItems: [], studio: studio(noCover),
    });
  });

  it('shows the stand-in and routes a story cover through GPT Image 2.5 with the style reference last', () => {
    mockApi();
    openCoverTab();
    expect(screen.getByTestId('cover-art-frame').querySelector('[data-testid="cover-stand-in"]')).toBeTruthy();
    expect(screen.getByTestId('cover-art-source').textContent).toContain('No cover yet');
    expect(screen.getByTestId('cover-art-route').textContent).toContain(
      'GPT Image 2.5 Flare (Nano Banana 2.1 fallback) · Mara, the stone harbor, then the style reference last');
    fireEvent.click(screen.getByTestId('cover-art-use-story'));
    expect(screen.getByTestId('cover-art-route').textContent).toContain('Soul 2.0 (Z Image fallback) · from the words alone');
  });

  it('saves the prompt, then renders the cover stage with the creator’s go-ahead', async () => {
    const api = mockApi();
    openCoverTab();
    fireEvent.change(screen.getByTestId('cover-art-prompt'), { target: { value: 'Mara raises the lantern at dusk' } });
    await act(async () => { fireEvent.click(screen.getByTestId('cover-art-render')); });
    await waitFor(() => expect(api.runStage).toHaveBeenCalled());
    expect(api.chatCoverRequest).toHaveBeenCalledWith('D:/projects/harbor', { prompt: 'Mara raises the lantern at dusk', useIngredients: true });
    expect(api.runStage).toHaveBeenCalledWith({ projectDir: 'D:/projects/harbor', stage: 'cover', authorized: true });
    expect(api.chatCoverRequest.mock.invocationCallOrder[0]).toBeLessThan(api.runStage.mock.invocationCallOrder[0]);
  });

  it('says why a render stopped', async () => {
    mockApi({ runStage: vi.fn(async () => { throw new Error('Higgsfield CLI authentication is required.'); }) });
    openCoverTab();
    await act(async () => { fireEvent.click(screen.getByTestId('cover-art-render')); });
    expect((await screen.findByRole('alert')).textContent).toContain('authentication is required');
  });

  it('uploads an image as the cover', async () => {
    const api = mockApi();
    openCoverTab();
    const file = new File([new Uint8Array([137, 80, 78, 71])], 'mine.png', { type: 'image/png' });
    await act(async () => { fireEvent.change(screen.getByTestId('cover-art-upload'), { target: { files: [file] } }); });
    await waitFor(() => expect(api.chatSetCover).toHaveBeenCalledWith('D:/projects/harbor', 'references/dropbox/mine.png'));
    expect(api.chatUpload).toHaveBeenCalledWith('D:/projects/harbor', [{ name: 'mine.png', data: expect.any(String) }]);
    expect(api.runStage).not.toHaveBeenCalled();
  });

  it('shows the cover, where it came from, and picks an earlier one again', async () => {
    const api = mockApi();
    useMorpheusStore.setState({ studio: studio({
      ...noCover, path: 'project_cover.png', url: '/api/projects/h/file/project_cover.png?v=2', source: 'prompted',
      model: 'gpt_image_2_5', route: 'edit', prompt: 'Mara at dusk', file: 'covers/cover_2.png',
      history: [{ path: 'covers/cover_2.png', url: '/c2.png' }, { path: 'covers/upload_1.png', url: '/u1.png' }],
    }) });
    openCoverTab();
    expect(screen.getByTestId('cover-art-image').getAttribute('src')).toContain('project_cover.png');
    expect(screen.getByTestId('cover-art-source').textContent).toContain('From your prompt · GPT Image 2.5 Flare');
    const [current, earlier] = screen.getAllByRole('listitem');
    expect(current.className).toContain('is-current');
    await act(async () => { fireEvent.click(earlier); });
    expect(api.chatSetCover).toHaveBeenCalledWith('D:/projects/harbor', 'covers/upload_1.png');
  });
});

describe('cover routing words', () => {
  it('never routes an edit without the style reference', () => {
    expect(coverRoute({ available: noCover.available, styleReference: false }, true).route).toBe('base');
    expect(coverRouteLine(coverRoute({ available: [], styleReference: true }, true))).toContain('the style reference as its only input');
  });
});
