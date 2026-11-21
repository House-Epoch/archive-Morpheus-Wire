/**
 * Tests for Sidebar component
 */

import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { Sidebar } from '@/components/sidebar';
import { useAppStore } from '@/lib/store';

// Reset store before each test
beforeEach(() => {
  useAppStore.setState({
    workspaceView: 'dashboard',
    leftSidebarOpen: true,
  });
});

describe('Sidebar', () => {
  const defaultProps = {
    isOpen: true,
    projectId: 'test-project',
  };

  it('should render all navigation items', () => {
    render(<Sidebar {...defaultProps} />);

    expect(screen.getByText('Dashboard')).toBeInTheDocument();
    expect(screen.getByText('World Bible')).toBeInTheDocument();
    expect(screen.getByText('Narrative')).toBeInTheDocument();
    expect(screen.getByText('Script')).toBeInTheDocument();
    expect(screen.getByText('Visual Script')).toBeInTheDocument();
    expect(screen.getByText('Storyboard')).toBeInTheDocument();
    expect(screen.getByText('Context Graph')).toBeInTheDocument();
  });

  it('should render descriptions when open', () => {
    render(<Sidebar {...defaultProps} />);

    expect(screen.getByText('Project overview')).toBeInTheDocument();
    expect(screen.getByText('Characters, locations, factions')).toBeInTheDocument();
    expect(screen.getByText('Plot structure and arcs')).toBeInTheDocument();
  });

  it('should not render descriptions when closed', () => {
    render(<Sidebar {...defaultProps} isOpen={false} />);

    expect(screen.queryByText('Project overview')).not.toBeInTheDocument();
    expect(screen.queryByText('Characters, locations, factions')).not.toBeInTheDocument();
  });

  it('should change workspace view when clicking navigation item', () => {
    render(<Sidebar {...defaultProps} />);

    const worldBibleButton = screen.getByText('World Bible').closest('button');
    fireEvent.click(worldBibleButton!);

    expect(useAppStore.getState().workspaceView).toBe('world-bible');
  });

  it('should change to narrative view', () => {
    render(<Sidebar {...defaultProps} />);

    const narrativeButton = screen.getByText('Narrative').closest('button');
    fireEvent.click(narrativeButton!);

    expect(useAppStore.getState().workspaceView).toBe('narrative');
  });

  it('should change to script view', () => {
    render(<Sidebar {...defaultProps} />);

    const scriptButton = screen.getByText('Script').closest('button');
    fireEvent.click(scriptButton!);

    expect(useAppStore.getState().workspaceView).toBe('script');
  });

  it('should change to storyboard view', () => {
    render(<Sidebar {...defaultProps} />);

    const storyboardButton = screen.getByText('Storyboard').closest('button');
    fireEvent.click(storyboardButton!);

    expect(useAppStore.getState().workspaceView).toBe('storyboard');
  });

  it('should toggle sidebar when clicking toggle button', () => {
    useAppStore.setState({ leftSidebarOpen: true });
    render(<Sidebar {...defaultProps} />);

    // Find the toggle button (last button in sidebar)
    const buttons = screen.getAllByRole('button');
    const toggleButton = buttons[buttons.length - 1];
    
    fireEvent.click(toggleButton);

    expect(useAppStore.getState().leftSidebarOpen).toBe(false);
  });

  it('should highlight active navigation item', () => {
    useAppStore.setState({ workspaceView: 'world-bible' });
    render(<Sidebar {...defaultProps} />);

    const worldBibleButton = screen.getByText('World Bible').closest('button');
    expect(worldBibleButton).toHaveClass('bg-accent/20');
  });
});

