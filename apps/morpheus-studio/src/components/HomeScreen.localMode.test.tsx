/** @vitest-environment jsdom */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { HomeScreen } from './HomeScreen';
import type { Project } from '../types';

const mockLocalProjects: Project[] = [
  {
    id: 'proj_local_123',
    name: 'Local Cyberpunk Workspace',
    description: 'Direct local project from filesystem',
    status: 'generating_assets',
    progress: 60,
    projectScope: 'film',
    projectScopes: ['film'],
    createdAt: new Date('2026-10-06T00:00:00Z'),
    updatedAt: new Date('2026-10-06T00:00:00Z'),
    lastOpenedAt: new Date('2026-10-06T00:00:00Z'),
    localPath: 'scratch/test_local_proj',
  },
];

vi.mock('../services', () => ({
  bridgeService: {
    isAvailable: () => true,
    isLocalMode: () => true,
    listProjects: vi.fn().mockImplementation(() =>
      Promise.resolve({
        items: mockLocalProjects,
        total: mockLocalProjects.length,
        limit: 16,
        offset: 0,
        nextOffset: null,
      }),
    ),
    selectProject: vi.fn().mockResolvedValue({ projectId: 'proj_local_123', apiBaseUrl: '' }),
  },
}));

describe('HomeScreen Local File Mode', () => {
  beforeEach(() => {
    sessionStorage.clear();
    localStorage.clear();
    // Bypass initial splash screen
    sessionStorage.setItem('morpheus-home-splash-seen', '1');
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('renders local mode indicator banner and does NOT show database error banner', async () => {
    render(<HomeScreen />);

    // Wait for project hydration
    await waitFor(() => {
      expect(screen.getByTestId('local-mode-indicator')).toBeTruthy();
    });

    // Verify indicator text
    expect(screen.getByText(/Local File Mode Active/i)).toBeTruthy();
    expect(screen.getByText(/Operating directly from local workspace files/i)).toBeTruthy();

    // Verify that the error banner "Could not load your projects" is absent
    expect(screen.queryByTestId('home-action-error')).toBeNull();
    expect(screen.queryByText(/Could not load your projects/i)).toBeNull();

    // Verify local project is displayed
    expect(screen.getAllByText('Local Cyberpunk Workspace').length).toBeGreaterThan(0);
  });
});
