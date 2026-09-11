// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MobileDetailView } from './MobileDetailView';
import { useMorpheusStore } from '../store';
import type { Entity, Project, StoryboardFrame } from '../types';

const BASE_STATE = useMorpheusStore.getState();

function entity(id: string, type: Entity['type'] = 'prop'): Entity {
  return { id, type, name: id, description: id, status: 'complete',
    thumbnailUrl: `https://example.test/${id}-320.jpg`, imageUrl: `https://example.test/${id}-full.jpg` };
}

function tap(node: HTMLElement) {
  fireEvent.touchStart(node);
  fireEvent.touchEnd(node);
}

function openWorldSection(label: string) {
  fireEvent.click(screen.getByRole('button', { name: 'World', exact: true }));
  const switcher = screen.getByRole('tablist', { name: 'World section' });
  const tab = within(switcher).getByRole('tab', { name: new RegExp(`^${label} \\d+$`) });
  fireEvent.click(tab);
  expect(tab.getAttribute('aria-selected')).toBe('true');
}

beforeEach(() => {
  useMorpheusStore.setState(BASE_STATE, true);
  useMorpheusStore.setState({
    currentProject: { id: 'mobile-project', name: 'Mobile proof', status: 'video_review',
      projectScopes: ['film'], projectScope: 'film' } as Project,
    entities: [entity('Brass key'), entity('Blue tag'), entity('Mara', 'cast'), entity('Harbour', 'location')],
    storyboardFrames: [{ id: 'frame-1', sequence: 1, sceneId: 'scene-1', description: 'The exchange',
      imageUrl: 'https://example.test/frame-full.jpg', thumbnailUrl: 'https://example.test/frame-320.jpg',
      shotType: 'Wide', status: 'approved', prompt: 'Exact prompt' } as StoryboardFrame],
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  useMorpheusStore.setState(BASE_STATE, true);
});

describe('mobile image previews', () => {
  it('keeps later reference uploads available with an explicit target and no automatic save', () => {
    render(<MobileDetailView />);
    openWorldSection('Props');
    fireEvent.click(screen.getByRole('button', { name: 'Add images', exact: true }));
    const dialog = screen.getByRole('dialog', { name: 'Upload references' });
    expect(within(dialog).getByLabelText('Reference role')).toBeTruthy();
    expect((within(dialog).getByRole('button', { name: 'Save reference' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('opens the exact available source while leaving the card on its thumbnail', async () => {
    useMorpheusStore.getState().updateEntity('Brass key', {
      imageUrl: 'https://example.test/key-640.jpg', sourceImageUrl: 'https://example.test/key-original-1024.png',
    });
    render(<MobileDetailView />);
    openWorldSection('Props');
    const card = screen.getByRole('button', { name: 'Preview Brass key' });
    expect(within(card).getByRole('img').getAttribute('src')).toContain('-320.jpg');
    tap(card);
    const dialog = screen.getByRole('dialog', { name: 'Media viewer — Brass key' });
    await waitFor(() => expect(within(dialog).getByRole('img').getAttribute('src')).toBe('https://example.test/key-original-1024.png'));
  });

  it('does not retain an old original after a reference or frame image is replaced', () => {
    const store = useMorpheusStore.getState();
    store.updateEntity('Brass key', { imageUrl: 'preview-old', sourceImageUrl: 'original-old' });
    store.updateEntity('Brass key', { imageUrl: 'preview-new' });
    expect(useMorpheusStore.getState().entities[0].sourceImageUrl).toBe('preview-new');
    store.uploadEntityImage('Brass key', 'uploaded-image');
    expect(useMorpheusStore.getState().entities[0].sourceImageUrl).toBe('uploaded-image');
    store.updateEntity('Brass key', { imageUrl: undefined });
    expect(useMorpheusStore.getState().entities[0].sourceImageUrl).toBeUndefined();
    store.setStoryboardFrames([{ ...store.storyboardFrames[0], sourceImageUrl: 'original-old' }]);
    store.updateFrameImage('frame-1', 'new-frame');
    expect(useMorpheusStore.getState().storyboardFrames[0].sourceImageUrl).toBe('new-frame');
  });

  it.each([['Props', 'Brass key'], ['Characters', 'Mara'], ['Locations', 'Harbour'], ['Frames', 'Frame 1']])(
    'opens the full image from %s, using the existing portal and close control', (tab, name) => {
      const { container } = render(<MobileDetailView />);
      if (tab === 'Frames') {
        fireEvent.click(screen.getByRole('button', { name: tab, exact: true }));
      } else {
        openWorldSection(tab);
      }
      tap(screen.getByRole('button', { name: `Preview ${name}`, exact: true }));
      const dialog = screen.getByRole('dialog', { name: `Media viewer — ${name}` });
      expect(container.contains(dialog)).toBe(false);
      expect(within(dialog).getByRole('img').getAttribute('src')).toContain('-full.jpg');
      expect(useMorpheusStore.getState().openOverlays).toContain('media-lightbox');
      fireEvent.click(within(dialog).getByRole('button', { name: 'Close media viewer' }));
      expect(screen.queryByRole('dialog')).toBeNull();
      expect(useMorpheusStore.getState().openOverlays).not.toContain('media-lightbox');
    },
  );

  it('supports keyboard preview and gallery navigation without changing selection', () => {
    render(<MobileDetailView />);
    openWorldSection('Props');
    fireEvent.keyDown(screen.getByRole('button', { name: 'Preview Brass key' }), { key: 'Enter' });
    fireEvent.click(screen.getByRole('button', { name: 'Next', exact: true }));
    expect(screen.getByRole('dialog', { name: 'Media viewer — Blue tag' })).toBeTruthy();
    expect(useMorpheusStore.getState().highlightedItem).toBe(BASE_STATE.highlightedItem);
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('does not open a preview after a scrolling or cancelled touch', () => {
    render(<MobileDetailView />);
    openWorldSection('Props');
    const card = screen.getByRole('button', { name: 'Preview Brass key' });
    fireEvent.touchStart(card);
    fireEvent.touchMove(card);
    fireEvent.touchEnd(card);
    expect(screen.queryByRole('dialog')).toBeNull();
    fireEvent.touchStart(card);
    fireEvent.touchCancel(card);
    fireEvent.touchEnd(card);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('keeps long-press chat focus and cancels its timer on unmount', () => {
    vi.useFakeTimers();
    const focus = vi.fn();
    const setView = vi.fn();
    useMorpheusStore.setState({ injectFocusToChat: focus, setMobileView: setView });
    const { unmount } = render(<MobileDetailView />);
    openWorldSection('Props');
    const card = screen.getByRole('button', { name: 'Preview Brass key' });
    fireEvent.touchStart(card);
    act(() => vi.advanceTimersByTime(601));
    fireEvent.touchEnd(card);
    expect(focus).toHaveBeenCalledExactlyOnceWith({ type: 'entity', id: 'Brass key', name: 'Brass key' });
    expect(setView).toHaveBeenCalledWith('chat');
    expect(screen.queryByRole('dialog')).toBeNull();
    fireEvent.touchStart(card);
    unmount();
    act(() => vi.advanceTimersByTime(601));
    expect(focus).toHaveBeenCalledTimes(1);
  });

  it('does not carry an open image into a different project', () => {
    render(<MobileDetailView />);
    openWorldSection('Props');
    tap(screen.getByRole('button', { name: 'Preview Brass key' }));
    act(() => useMorpheusStore.setState({ currentProject: {
      ...useMorpheusStore.getState().currentProject!, id: 'other-project',
    } }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(useMorpheusStore.getState().openOverlays).not.toContain('media-lightbox');
  });
});
