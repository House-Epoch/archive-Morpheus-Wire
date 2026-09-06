import { afterEach, describe, expect, it, vi } from 'vitest';
import API, { configureBackendBase, normalizeAssetUrl, setApiAccessToken, setAuthRefreshHandler } from './api';

afterEach(() => {
  setApiAccessToken(null);
  setAuthRefreshHandler(null);
  configureBackendBase('');
  vi.unstubAllGlobals();
});

describe('authenticated output downloads', () => {
  it.each([
    '/api/projects/proj_1/video/export.mp4?scope=film',
    '/runtime/proj_1/api/projects/proj_1/video/export.mp4?scope=film&access_token=old',
    'https://studio.test/runtime/proj_1/api/projects/proj_1/video/export.mp4?scope=film',
  ])('downloads %s with header auth and one runtime prefix', async (url) => {
    configureBackendBase('https://studio.test/runtime/proj_1');
    setApiAccessToken('current-token');
    const fetch = vi.fn(async () => new Response('film', {
      headers: { 'Content-Type': 'video/mp4', 'Content-Disposition': 'attachment; filename="complete-film.mp4"' },
    }));
    vi.stubGlobal('fetch', fetch);
    const result = await API.output.download(url);
    expect(result.filename).toBe('complete-film.mp4');
    expect(await result.blob.text()).toBe('film');
    const [requested, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(requested).toBe('https://studio.test/runtime/proj_1/api/projects/proj_1/video/export.mp4?scope=film');
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer current-token');
  });

  it('refreshes an expired bearer before retrying the blob request', async () => {
    configureBackendBase('https://studio.test/runtime/proj_refresh');
    setApiAccessToken('expired-token');
    setAuthRefreshHandler(async () => 'fresh-token');
    const headers: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init: RequestInit) => {
      headers.push(new Headers(init.headers).get('Authorization') || '');
      return headers.length === 1
        ? new Response('expired', { status: 401 })
        : new Response('script', { headers: { 'Content-Type': 'text/markdown', 'Content-Disposition': 'attachment; filename="script.md"' } });
    }));
    const result = await API.output.download('/api/projects/proj_refresh/script.md');
    expect(headers).toEqual(['Bearer expired-token', 'Bearer fresh-token']);
    expect(result.filename).toBe('script.md');
  });

  it.each([
    'https://storage.test/storage/v1/object/sign/assets/film.mp4?token=signed-storage-token',
    'https://external.test/api/projects/proj_1/video/export.mp4',
  ])('does not forward Studio credentials to %s', async (url) => {
    configureBackendBase('https://studio.test/runtime/proj_1');
    setApiAccessToken('private-studio-token');
    const fetch = vi.fn(async () => new Response('file'));
    vi.stubGlobal('fetch', fetch);
    expect(normalizeAssetUrl(url)).not.toContain('private-studio-token');
    await API.output.download(url);
    const [requested, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(requested).toBe(url);
    expect(new Headers(init.headers).get('Authorization')).toBeNull();
    expect(init.credentials).toBe('omit');
  });

  it('surfaces missing-clip conflicts without replaying the export', async () => {
    configureBackendBase('https://studio.test/runtime/proj_incomplete');
    setApiAccessToken('current-token');
    const fetch = vi.fn(async () => new Response(JSON.stringify({detail: 'missing complete clips: clip_006'}), {
      status: 409, headers: {'Content-Type': 'application/json'},
    }));
    vi.stubGlobal('fetch', fetch);
    await expect(API.output.download('/api/projects/proj_incomplete/video/export.mp4'))
      .rejects.toThrow('missing complete clips: clip_006');
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
