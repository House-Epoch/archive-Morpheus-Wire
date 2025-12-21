/**
 * Tests for Workspace component
 */

import React from 'react';
import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Workspace } from '@/components/workspace';
import { useAppStore } from '@/lib/store';

// Mock next/link
jest.mock('next/link', () => {
  return ({ children, href, title, className }: { children: React.ReactNode; href: string; title?: string; className?: string }) => (
    <a href={href} title={title} className={className}>{children}</a>
  );
});

// Mock the API
jest.mock('@/lib/api', () => ({
  projectApi: {
    getWorldBible: jest.fn(() => Promise.resolve({
      success: true,
      data: { characters: [], locations: [], factions: [], props: [] },
    })),
  },
  contextApi: {
    getStats: jest.fn(() => Promise.resolve({
      success: true,
      data: { nodeCount: 0, edgeCount: 0, characterCount: 0, locationCount: 0 },
    })),
    getGraph: jest.fn(() => Promise.resolve({
      success: true,
      data: { nodes: [], edges: [] },
    })),
  },
}));

// Create a wrapper with QueryClientProvider
const createWrapper = () => {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  });
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
};

// Reset store before each test
beforeEach(() => {
  useAppStore.setState({
    workspaceView: 'dashboard',
    leftSidebarOpen: true,
    rightPanelOpen: false,
    rightPanelView: 'context',
  });
});

describe('Workspace', () => {
  const defaultProps = {
    project: {
      id: 'test-project',
      name: 'Test Project',
      description: 'A test project',
    },
  };

  it('should render workspace header with project name', () => {
    render(<Workspace {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    // Use getAllByText since project name may appear multiple times
    expect(screen.getAllByText('Test Project').length).toBeGreaterThan(0);
  });

  it('should render sidebar', () => {
    render(<Workspace {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    expect(screen.getByText('Dashboard')).toBeInTheDocument();
    // Use getAllByText since "World Bible" appears in sidebar and may appear in content
    expect(screen.getAllByText('World Bible').length).toBeGreaterThan(0);
  });

  it('should render dashboard view by default', () => {
    render(<Workspace {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    // Dashboard should show project description
    expect(screen.getByText('A test project')).toBeInTheDocument();
  });

  it('should render world-bible view when selected', () => {
    useAppStore.setState({ workspaceView: 'world-bible' });
    render(<Workspace {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    // Use getAllByText since "World Bible" appears in sidebar and heading
    expect(screen.getAllByText('World Bible').length).toBeGreaterThan(0);
    expect(screen.getByText('Define the elements of your story world')).toBeInTheDocument();
  });

  it('should render narrative view when selected', () => {
    useAppStore.setState({ workspaceView: 'narrative' });
    render(<Workspace {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    expect(screen.getByText(/Lucid Lines/)).toBeInTheDocument();
  });

  it('should render script view when selected', () => {
    useAppStore.setState({ workspaceView: 'script' });
    render(<Workspace {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    // Check for script-related content
    expect(screen.getByText('Script Writing')).toBeInTheDocument();
  });

  it('should not render right panel when closed', () => {
    useAppStore.setState({ rightPanelOpen: false });
    render(<Workspace {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    expect(screen.queryByText('Context Overview')).not.toBeInTheDocument();
  });

  it('should render right panel when open', () => {
    useAppStore.setState({ rightPanelOpen: true });
    render(<Workspace {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    expect(screen.getByText('Context Overview')).toBeInTheDocument();
  });
});

