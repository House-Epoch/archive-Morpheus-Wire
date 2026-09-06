// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { API, configureBackendBase, resolveLightboxMediaUrl, setApiAccessToken } from './api';

afterEach(() => { setApiAccessToken(null); vi.unstubAllGlobals(); });

it('retains the exact API source and signs it without a transform only on viewer demand', async () => {
  configureBackendBase('/runtime/source-project');
  setApiAccessToken('test-token');
  const source = '/api/projects/source-project/file/props/renders/key-original.png';
  const batches: Array<Array<Record<string, unknown>>> = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).includes('/media/signed-urls')) {
      expect(String(input)).toContain('/bridge/projects/source-project/media/signed-urls');
      expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer test-token');
      const items = JSON.parse(String(init?.body)).items as Array<Record<string, unknown>>;
      batches.push(items);
      return new Response(JSON.stringify({ items: items.map((item, index) => ({ index,
        signedUrl: `https://assets.example/${item.width || 'original'}/key.png`, ttlSeconds: 300 })) }));
    }
    expect(String(input)).toContain('/api/projects/source-project/entities');
    return new Response(JSON.stringify([{ id: 'key', name: 'Key', type: 'prop', description: '',
      status: 'complete', imageUrl: source }]), { headers: { 'Content-Type': 'application/json' } });
  }));
  const [entity] = await API.entities.list('source-project');
  expect(entity.imageUrl).toBe('https://assets.example/640/key.png');
  expect(entity.thumbnailUrl).toBe('https://assets.example/320/key.png');
  expect(entity.sourceImageUrl).toContain(source);
  expect(batches.flat().every((item) => item.width === 640 || item.width === 320)).toBe(true);
  configureBackendBase('/runtime/other-project');
  expect(await resolveLightboxMediaUrl(entity.sourceImageUrl!)).toBe('https://assets.example/original/key.png');
  expect(batches.at(-1)).toEqual([{ kind: 'props', filename: 'key-original.png' }]);
  expect(entity.imageUrl).toBe('https://assets.example/640/key.png');
});
