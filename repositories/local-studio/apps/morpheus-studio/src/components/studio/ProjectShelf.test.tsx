import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ProjectShelf } from './ProjectShelf';

const project = (id: string, name: string, openedDaysAgo: number) => ({
  id, name, description: '', status: 'in_progress', progress: 10, projectScope: 'film', mediaStyle: 'live_clear',
  createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z',
  lastOpenedAt: new Date(Date.now() - openedDaysAgo * 86400000).toISOString(),
});

function shelfNames() {
  const shelf = screen.getByRole('region', { name: 'In production' });
  return within(shelf).getAllByRole('button').map((b) => b.getAttribute('aria-label')).filter(Boolean);
}

describe('project shelf sort menu', () => {
  beforeEach(() => {
    Object.assign(window, {
      electronAPI: {
        listLocalProjects: vi.fn().mockResolvedValue([project('p1', 'Zephyr', 1), project('p2', 'Atlas', 3), project('p3', 'Meridian', 2)]),
        getSettings: vi.fn().mockResolvedValue({}),
      },
    });
  });
  afterEach(() => { cleanup(); delete (window as { electronAPI?: unknown }).electronAPI; });

  const renderShelf = () => render(
    <ProjectShelf onOpen={() => undefined} onCreate={() => undefined} creating={false} createError={null} showNew={false} setShowNew={() => undefined} />,
  );

  it('opens a listbox with the current order checked and re-sorts on choice', async () => {
    renderShelf();
    await screen.findByRole('button', { name: 'Zephyr' });
    expect(shelfNames()).toEqual(['Zephyr', 'Meridian', 'Atlas']);

    const trigger = screen.getByTestId('shelf-sort');
    expect(trigger.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(trigger);
    const list = screen.getByRole('listbox', { name: 'Sort projects' });
    expect(within(list).getByRole('option', { name: 'Recently opened' }).getAttribute('aria-selected')).toBe('true');

    fireEvent.click(within(list).getByRole('option', { name: 'Name A–Z' }));
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(trigger.getAttribute('aria-label')).toBe('Sort projects: Name A–Z');
    expect(shelfNames()).toEqual(['Atlas', 'Meridian', 'Zephyr']);
  });

  it('works from the keyboard and closes on Escape', async () => {
    renderShelf();
    await screen.findByRole('button', { name: 'Zephyr' });
    const trigger = screen.getByTestId('shelf-sort');

    fireEvent.keyDown(trigger, { key: 'ArrowDown' });
    const list = screen.getByRole('listbox');
    fireEvent.keyDown(list, { key: 'End' });
    expect(list.getAttribute('aria-activedescendant')).toBe('shelf-sort-progress');
    fireEvent.keyDown(list, { key: 'Escape' });
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(trigger.getAttribute('aria-label')).toBe('Sort projects: Recently opened');

    fireEvent.keyDown(trigger, { key: 'ArrowDown' });
    fireEvent.keyDown(screen.getByRole('listbox'), { key: 'ArrowDown' });
    fireEvent.keyDown(screen.getByRole('listbox'), { key: 'Enter' });
    expect(trigger.getAttribute('aria-label')).toBe('Sort projects: Name A–Z');
  });
});
