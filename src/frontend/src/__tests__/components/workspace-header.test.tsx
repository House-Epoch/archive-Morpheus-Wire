/**
 * Tests for WorkspaceHeader component
 */

import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { WorkspaceHeader } from '@/components/workspace-header';
import { useAppStore } from '@/lib/store';

// Mock next/link
jest.mock('next/link', () => {
  return ({ children, href, title, className }: { children: React.ReactNode; href: string; title?: string; className?: string }) => (
    <a href={href} title={title} className={className}>{children}</a>
  );
});

// Reset store before each test
beforeEach(() => {
  useAppStore.setState({
    rightPanelOpen: false,
    isGenerating: false,
    generationProgress: 0,
    generationMessage: '',
  });
});

describe('WorkspaceHeader', () => {
  const defaultProps = {
    project: {
      id: 'test-project',
      name: 'Test Project',
    },
  };

  it('should render project name', () => {
    render(<WorkspaceHeader {...defaultProps} />);

    expect(screen.getByText('Test Project')).toBeInTheDocument();
  });

  it('should render home link', () => {
    render(<WorkspaceHeader {...defaultProps} />);

    const homeLink = screen.getByTitle('Back to Dashboard');
    expect(homeLink).toBeInTheDocument();
    expect(homeLink.closest('a')).toHaveAttribute('href', '/');
  });

  it('should render Generate button', () => {
    render(<WorkspaceHeader {...defaultProps} />);

    expect(screen.getByText('Generate')).toBeInTheDocument();
  });

  it('should toggle right panel when clicking panel button', () => {
    render(<WorkspaceHeader {...defaultProps} />);

    const panelButton = screen.getByTitle('Open panel');
    fireEvent.click(panelButton);

    expect(useAppStore.getState().rightPanelOpen).toBe(true);
  });

  it('should show close panel title when panel is open', () => {
    useAppStore.setState({ rightPanelOpen: true });
    render(<WorkspaceHeader {...defaultProps} />);

    expect(screen.getByTitle('Close panel')).toBeInTheDocument();
  });

  it('should not show generation status when not generating', () => {
    render(<WorkspaceHeader {...defaultProps} />);

    expect(screen.queryByText('Generating...')).not.toBeInTheDocument();
  });

  it('should show generation status when generating', () => {
    useAppStore.setState({
      isGenerating: true,
      generationMessage: 'Generating content...',
      generationProgress: 50,
    });
    render(<WorkspaceHeader {...defaultProps} />);

    expect(screen.getByText('Generating content...')).toBeInTheDocument();
  });

  it('should show progress bar when generating with progress', () => {
    useAppStore.setState({
      isGenerating: true,
      generationMessage: 'Working...',
      generationProgress: 75,
    });
    render(<WorkspaceHeader {...defaultProps} />);

    // Progress bar should be visible
    const progressBar = document.querySelector('[style*="width: 75%"]');
    expect(progressBar).toBeInTheDocument();
  });

  it('should not show progress bar when progress is 0', () => {
    useAppStore.setState({
      isGenerating: true,
      generationMessage: 'Starting...',
      generationProgress: 0,
    });
    render(<WorkspaceHeader {...defaultProps} />);

    // Progress bar container should not be visible
    const progressBar = document.querySelector('[style*="width: 0%"]');
    expect(progressBar).not.toBeInTheDocument();
  });
});

