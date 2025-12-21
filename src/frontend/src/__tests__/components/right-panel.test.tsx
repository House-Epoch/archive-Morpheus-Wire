/**
 * Tests for RightPanel component
 */

import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { RightPanel } from '@/components/right-panel';
import { useAppStore } from '@/lib/store';

// Mock the API
jest.mock('@/lib/api', () => ({
  contextApi: {
    getStats: jest.fn(() => Promise.resolve({
      success: true,
      data: {
        nodeCount: 10,
        edgeCount: 15,
        characterCount: 5,
        locationCount: 3,
      },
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
    rightPanelView: 'context',
    selectedElement: null,
  });
});

describe('RightPanel', () => {
  const defaultProps = {
    isOpen: true,
    projectId: 'test-project',
  };

  it('should not render when closed', () => {
    render(<RightPanel {...defaultProps} isOpen={false} />, {
      wrapper: createWrapper(),
    });

    expect(screen.queryByText('Context')).not.toBeInTheDocument();
  });

  it('should render tabs when open', () => {
    render(<RightPanel {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    expect(screen.getByText('Context Overview')).toBeInTheDocument();
  });

  it('should switch to chat view when clicking Chat tab', () => {
    render(<RightPanel {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    const chatTab = screen.getAllByRole('button').find(btn => 
      btn.textContent?.includes('Chat')
    );
    fireEvent.click(chatTab!);

    expect(useAppStore.getState().rightPanelView).toBe('chat');
  });

  it('should switch to properties view when clicking Properties tab', () => {
    render(<RightPanel {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    const propertiesTab = screen.getAllByRole('button').find(btn => 
      btn.textContent?.includes('Properties')
    );
    fireEvent.click(propertiesTab!);

    expect(useAppStore.getState().rightPanelView).toBe('properties');
  });

  it('should switch to history view when clicking History tab', () => {
    render(<RightPanel {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    const historyTab = screen.getAllByRole('button').find(btn => 
      btn.textContent?.includes('History')
    );
    fireEvent.click(historyTab!);

    expect(useAppStore.getState().rightPanelView).toBe('history');
  });

  it('should show chat content when in chat view', () => {
    useAppStore.setState({ rightPanelView: 'chat' });
    render(<RightPanel {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    expect(screen.getByText('AI Assistant')).toBeInTheDocument();
  });

  it('should show properties content when in properties view', () => {
    useAppStore.setState({ rightPanelView: 'properties' });
    render(<RightPanel {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    // Use getAllByText since "Properties" appears in both tab and heading
    expect(screen.getAllByText('Properties').length).toBeGreaterThan(0);
    expect(screen.getByText('Select an element to view its properties.')).toBeInTheDocument();
  });

  it('should show selected element in properties view', () => {
    useAppStore.setState({
      rightPanelView: 'properties',
      selectedElement: { type: 'character', id: 'char-1' },
    });
    render(<RightPanel {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    expect(screen.getByText('Selected: character - char-1')).toBeInTheDocument();
  });

  it('should show history content when in history view', () => {
    useAppStore.setState({ rightPanelView: 'history' });
    render(<RightPanel {...defaultProps} />, {
      wrapper: createWrapper(),
    });

    // Use getAllByText since "History" appears in both tab and heading
    expect(screen.getAllByText('History').length).toBeGreaterThan(0);
    expect(screen.getByText('Recent changes will appear here.')).toBeInTheDocument();
  });
});

