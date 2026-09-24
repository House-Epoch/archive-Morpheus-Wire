/** @vitest-environment jsdom */
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { configureBackendBase, setApiAccessToken } from '../services/api';
import { useMorpheusStore } from '../store';
import { VideoExportWizard } from './VideoExportWizard';
import type { Project, TimelineFrame } from '../types';

vi.mock('../hooks/useOverlayLock', () => ({ useOverlayLock: () => {} }));
afterEach(() => { cleanup(); setApiAccessToken(null); configureBackendBase(''); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it('downloads the final film with the signed-in bearer from the actual wizard', async () => {
  configureBackendBase('https://studio.test/runtime/fixture-film');
  setApiAccessToken('fixture-owner-token');
  useMorpheusStore.setState({ currentProject: { id: 'fixture-film', name: 'Test Film', status: 'complete' } as Project,
    timelineFrames: [{ id: 'frame_1', videoUrl: 'https://storage.test/clip.mp4' } as TimelineFrame],
    storyboardFrames: [], reports: { finalExport: '/api/projects/fixture-film/video/export.mp4' }, isExportWizardOpen: true });
  const requests: RequestInit[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_url, init: RequestInit = {}) => {
    requests.push(init);
    return new Headers(init.headers).get('Authorization') === 'Bearer fixture-owner-token'
      ? new Response('film', { headers: { 'Content-Type': 'video/mp4' } })
      : new Response('{"detail":"Authentication required."}', { status: 401 });
  }));
  URL.createObjectURL = vi.fn(() => 'blob:fixture');
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  render(<VideoExportWizard />);
  fireEvent.click(screen.getByRole('button', { name: 'Download export' }));
  await waitFor(() => expect(requests).toHaveLength(1));
  expect(new Headers(requests[0].headers).get('Authorization')).toBe('Bearer fixture-owner-token');
  await waitFor(() => expect(useMorpheusStore.getState().isExportWizardOpen).toBe(false));
});

it('offers individual clips without claiming an incomplete film is ready', () => {
  useMorpheusStore.setState({ currentProject: { id: 'fixture-film', name: 'Test Film', status: 'video_generation' } as Project,
    timelineFrames: [{ id: 'frame_1', videoUrl: 'https://storage.test/clip.mp4' } as TimelineFrame],
    storyboardFrames: [], reports: {}, isExportWizardOpen: true });

  render(<VideoExportWizard />);

  expect(screen.getByText('Clips (ZIP)')).toBeTruthy();
  expect(screen.queryByText('Final video')).toBeNull();
});
