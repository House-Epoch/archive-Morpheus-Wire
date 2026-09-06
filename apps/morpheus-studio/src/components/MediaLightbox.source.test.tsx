// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import * as api from '../services/api';
import { MediaLightbox } from './MediaLightbox';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it('resolves only the open original and ignores a late reply after navigating', async () => {
  const pending = new Map<string, (url: string) => void>();
  const resolve = vi.spyOn(api, 'resolveLightboxMediaUrl').mockImplementation((source) =>
    new Promise((done) => pending.set(source, done)));
  const items = [1, 2].map((id) => ({ id: String(id), name: `Item ${id}`,
    imageUrl: `preview-${id}`, sourceImageUrl: `source-${id}` }));
  const { rerender } = render(<MediaLightbox items={items} isOpen={false} startIndex={0} onClose={() => {}} />);
  expect(resolve).not.toHaveBeenCalled();
  rerender(<MediaLightbox items={items} isOpen startIndex={0} onClose={() => {}} />);
  expect(resolve.mock.calls).toEqual([['source-1']]);
  expect(screen.getByRole('img').getAttribute('src')).toBe('preview-1');
  fireEvent.click(screen.getByRole('button', { name: 'Next', exact: true }));
  expect(resolve.mock.calls).toEqual([['source-1'], ['source-2']]);
  await act(async () => pending.get('source-1')!('original-1'));
  expect(screen.getByRole('img').getAttribute('src')).toBe('preview-2');
  await act(async () => pending.get('source-2')!('original-2'));
  expect(screen.getByRole('img').getAttribute('src')).toBe('original-2');
});
