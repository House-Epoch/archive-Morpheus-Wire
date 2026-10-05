import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { ProgressivePipelineBuild } from './ProgressivePipelineBuild';
import type { Entity, WorkerStatus } from '../types';
import { emptyProgressiveRun } from '../lib/progressiveRun';

afterEach(() => {
  cleanup();
});

describe('ProgressivePipelineBuild', () => {
  const mockEntities: Entity[] = [
    {
      id: 'cast_1',
      name: 'Mina',
      type: 'cast',
      description: 'Guarded and observant, seventeen years old.',
      imageUrl: 'https://example.com/mina.jpg',
    },
    {
      id: 'cast_2',
      name: 'Riko',
      type: 'cast',
      description: 'Candid, energetic, and playful.',
      imageUrl: '',
    },
    {
      id: 'loc_1',
      name: 'Quiet River Path',
      type: 'location',
      description: 'Dusk path winding along the riverbank.',
      imageUrl: 'https://example.com/river.jpg',
    },
    {
      id: 'prop_1',
      name: 'Art School Portfolio',
      type: 'prop',
      description: 'Envelope containing Riko sketches.',
      imageUrl: '',
    },
  ];

  const mockWorkers: WorkerStatus[] = [
    {
      id: 'worker_1',
      name: 'Director Worker',
      status: 'running',
      progress: 45,
      message: 'Synthesizing visual anchors and dialogue beats...',
      cancellable: true,
    },
  ];

  it('renders progress, status message, and milestones correctly', () => {
    render(
      <ProgressivePipelineBuild
        currentProject={{
          id: 'proj_1',
          name: 'The Long Way Home',
          status: 'generating_assets',
          progress: 45,
        }}
        entities={mockEntities}
        workers={mockWorkers}
      />
    );

    expect(screen.getByTestId('progressive-pipeline-build')).toBeDefined();
    expect(screen.getByText('Learning: The Long Way Home')).toBeDefined();
    expect(screen.getAllByText('Synthesizing visual anchors and dialogue beats...').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('45%')).toBeDefined();
    expect(screen.getByText('Story Ingestion')).toBeDefined();
    expect(screen.getByText('World Discovery')).toBeDefined();
    expect(screen.getByText('Beats & Script')).toBeDefined();
  });

  it('allows filtering entities by Cast, Locations, and Props', () => {
    const handleSelect = vi.fn();
    render(
      <ProgressivePipelineBuild
        currentProject={{ id: 'proj_1', name: 'Test' }}
        entities={mockEntities}
        workers={mockWorkers}
        onSelectEntity={handleSelect}
      />
    );

    // Initial state: All (4)
    expect(screen.getByText('Mina')).toBeDefined();
    expect(screen.getByText('Riko')).toBeDefined();
    expect(screen.getByText('Quiet River Path')).toBeDefined();
    expect(screen.getByText('Art School Portfolio')).toBeDefined();

    // Filter to Cast only
    fireEvent.click(screen.getByText('Cast (2)'));
    expect(screen.getByText('Mina')).toBeDefined();
    expect(screen.getByText('Riko')).toBeDefined();
    expect(screen.queryByText('Quiet River Path')).toBeNull();

    // Click entity card to select
    fireEvent.click(screen.getByText('Mina'));
    expect(handleSelect).toHaveBeenCalledWith('cast_1');

    // Filter to Locations
    fireEvent.click(screen.getByText('Locations (1)'));
    expect(screen.getByText('Quiet River Path')).toBeDefined();
    expect(screen.queryByText('Mina')).toBeNull();
  });

  it('displays settled costs and live progressive run projection', () => {
    const projection = emptyProgressiveRun();
    projection.frames.set('frame_1', {
      scope: 'run',
      eventId: 'run:frame_1',
      sequence: 1,
      kind: 'frame',
      durable: true,
      artifactId: 'art_frame_1',
    });

    render(
      <ProgressivePipelineBuild
        currentProject={{ id: 'proj_1', name: 'Test' }}
        entities={mockEntities}
        workers={mockWorkers}
        projection={projection}
      />
    );

    expect(screen.getByText(/1 cinematic storyboard frames composed and ready/i)).toBeDefined();
  });
});
