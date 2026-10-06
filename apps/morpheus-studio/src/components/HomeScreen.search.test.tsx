/** @vitest-environment jsdom */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { HomeScreen } from './HomeScreen';
import type { Project } from '../types';

const mockProjects: Project[] = [
  {
    id: 'proj-alpha',
    name: 'Alpha Odyssey',
    description: 'An epic space voyage',
    status: 'draft',
    progress: 10,
    projectScope: 'film',
    projectScopes: ['film'],
    createdAt: new Date('2026-01-01T00:00:00Z'),
    updatedAt: new Date('2026-01-05T00:00:00Z'),
    lastOpenedAt: null,
  },
  {
    id: 'proj-beta',
    name: 'Beta Cyberpunk',
    description: 'Neon alleys and rogue synthetics',
    status: 'script_review',
    progress: 40,
    projectScope: 'film',
    projectScopes: ['film'],
    createdAt: new Date('2026-01-02T00:00:00Z'),
    updatedAt: new Date('2026-01-06T00:00:00Z'),
    lastOpenedAt: null,
  },
  {
    id: 'proj-gamma',
    name: 'Gamma Noir',
    description: 'A detective in the rain',
    status: 'complete',
    progress: 100,
    projectScope: 'comic',
    projectScopes: ['comic'],
    createdAt: new Date('2026-01-03T00:00:00Z'),
    updatedAt: new Date('2026-01-04T00:00:00Z'),
    lastOpenedAt: null,
  },
];

vi.mock('../services', () => ({
  bridgeService: {
    isAvailable: () => true,
    isLocalMode: () => false,
    listProjects: vi.fn().mockImplementation((opts?: { sort?: string; q?: string }) => {
      let filtered = [...mockProjects];
      if (opts?.q) {
        const q = opts.q.toLowerCase();
        filtered = filtered.filter(
          (p) => p.name.toLowerCase().includes(q) || (p.description && p.description.toLowerCase().includes(q)),
        );
      }
      return Promise.resolve({
        items: filtered,
        total: filtered.length,
        limit: 16,
        offset: 0,
        nextOffset: null,
      });
    }),
    selectProject: vi.fn().mockResolvedValue(true),
    createProject: vi.fn(),
    deleteProject: vi.fn(),
    uploadProjectCover: vi.fn(),
    regenerateProjectCover: vi.fn(),
  },
}));

vi.mock('../store', () => ({
  useMorpheusStore: Object.assign(
    () => ({
      projects: mockProjects,
      selectProject: vi.fn(),
      setCurrentView: vi.fn(),
      currentProject: null,
    }),
    {
      setState: vi.fn(),
      getState: () => ({ projects: mockProjects, currentProject: null }),
    },
  ),
}));

vi.mock('./HomeNewsStrip', () => ({
  HomeNewsStrip: () => <div data-testid="mock-news-strip" />,
}));

beforeEach(() => {
  sessionStorage.clear();
  sessionStorage.setItem('morpheus-home-splash-seen', '1');
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('HomeScreen Search and Sort Controls', () => {
  it('renders search input and sort dropdown', async () => {
    render(<HomeScreen />);

    await waitFor(() => {
      expect(screen.getByTestId('home-project-search-input')).toBeTruthy();
      expect(screen.getByTestId('home-project-sort-select')).toBeTruthy();
    });

    const sortSelect = screen.getByTestId('home-project-sort-select') as HTMLSelectElement;
    expect(sortSelect.value).toBe('updated');
  });

  it('filters project cards by name when typing in search bar', async () => {
    render(<HomeScreen />);

    const grid = await screen.findByTestId('home-project-page-grid');
    expect(within(grid).getByText('Alpha Odyssey')).toBeTruthy();
    expect(within(grid).getByText('Beta Cyberpunk')).toBeTruthy();
    expect(within(grid).getByText('Gamma Noir')).toBeTruthy();

    const searchInput = screen.getByTestId('home-project-search-input');
    fireEvent.change(searchInput, { target: { value: 'Cyberpunk' } });

    await waitFor(() => {
      expect(within(grid).getByText('Beta Cyberpunk')).toBeTruthy();
      expect(within(grid).queryByText('Alpha Odyssey')).toBeNull();
      expect(within(grid).queryByText('Gamma Noir')).toBeNull();
    });
  });

  it('shows empty search state when no projects match and allows clearing', async () => {
    render(<HomeScreen />);

    await screen.findByTestId('home-project-page-grid');

    const searchInput = screen.getByTestId('home-project-search-input');
    fireEvent.change(searchInput, { target: { value: 'NonexistentProjectXYZ' } });

    await waitFor(() => {
      expect(screen.getByText(/No projects matching.*NonexistentProjectXYZ/i)).toBeTruthy();
      expect(screen.queryByTestId('home-project-page-grid')).toBeNull();
    });

    const clearButton = screen.getByTestId('home-clear-project-search');
    fireEvent.click(clearButton);

    const restoredGrid = await screen.findByTestId('home-project-page-grid');
    expect(within(restoredGrid).getByText('Alpha Odyssey')).toBeTruthy();
    expect(within(restoredGrid).getByText('Beta Cyberpunk')).toBeTruthy();
    expect(within(restoredGrid).getByText('Gamma Noir')).toBeTruthy();
  });

  it('allows changing sort order to alphabetical', async () => {
    render(<HomeScreen />);

    const sortSelect = (await screen.findByTestId('home-project-sort-select')) as HTMLSelectElement;
    fireEvent.change(sortSelect, { target: { value: 'alphabetical' } });

    expect(sortSelect.value).toBe('alphabetical');
  });
});
