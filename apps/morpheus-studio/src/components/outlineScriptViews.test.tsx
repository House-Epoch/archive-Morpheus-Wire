/**
 * @vitest-environment jsdom
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { SceneOutlineCard } from './SceneOutlineCard';
import { ShotListView } from './ShotListView';
import type { Scene, SkeletonPlan } from '../types';

afterEach(() => {
  cleanup();
});

const scene: Scene = {
  id: 'scene_0003',
  number: 3,
  heading: 'United Western Recorders',
  title: 'United Western Recorders',
  description: 'Emergency session.',
  location: 'United Western Recorders',
  characters: ['cast_bowen'],
  estimatedFrames: 3,
  events: [
    'Bowen arrives at the studio early the next morning.',
    'Bowen warns Sinatra that another recording already exists.',
  ],
  eventItems: [
    {
      chrId: 'chr_0001',
      eventId: 'evt_chr_0001',
      text: 'Bowen arrives at the studio early the next morning.',
      dialogue: [],
    },
    {
      chrId: 'chr_0002',
      eventId: 'evt_chr_0002',
      text: 'Bowen warns Sinatra that another recording already exists.',
      dialogue: [
        {
          dialogueId: 'spk_dlg_0001_0001',
          speaker: 'Bowen',
          text: 'Jack Jones already cut it.',
        },
      ],
    },
  ],
  frames: [
    {
      localFrame: 1,
      frameId: 'beat_1',
      isBeat: true,
      description: 'This beat must not appear in Outline.',
      dialogueLines: [{ speaker: 'Wrong', text: 'Beat dialogue belongs to Script only when framed.' }],
    },
  ],
};

const skeletonPlan: SkeletonPlan = {
  scenes: [scene],
  totalScenes: 1,
  estimatedDuration: 8,
  scriptProjection: {
    scenes: [
      {
        sceneId: 'scene_0003',
        number: 3,
        title: 'United Western Recorders',
        location: 'United Western Recorders',
        frames: [
          {
            frameId: 'frame_001',
            localFrame: 1,
            description: 'Bowen enters the control room.',
            dialogueLines: [],
          },
          {
            frameId: 'frame_002',
            localFrame: 2,
            description: 'Bowen stops across from Sinatra.',
            dialogueLines: [
              {
                dialogueId: 'spk_dlg_0001_0001',
                speaker: 'Bowen',
                text: 'Jack Jones already cut it.',
              },
            ],
          },
        ],
      },
    ],
  },
};

describe('Outline and Script stay different views', () => {
  it('renders chronicle events with inline dialogue and no frames', () => {
    render(<SceneOutlineCard scene={scene} />);
    expect(screen.getByTestId('scene-chronicle-scene_0003')).toBeTruthy();
    expect(screen.getAllByTestId('outline-chr-event')).toHaveLength(2);
    expect(screen.getByText('Bowen arrives at the studio early the next morning.')).toBeTruthy();
    expect(screen.getByText('Jack Jones already cut it.')).toBeTruthy();
    expect(screen.queryByText('This beat must not appear in Outline.')).toBeNull();
    expect(screen.queryByText('Bowen enters the control room.')).toBeNull();
  });

  it('renders script frames with dialogue on the authored frame', () => {
    render(<ShotListView skeletonPlan={skeletonPlan} />);
    expect(screen.getByText('Bowen enters the control room.')).toBeTruthy();
    expect(screen.getByText('Bowen stops across from Sinatra.')).toBeTruthy();
    expect(screen.getByText('Jack Jones already cut it.')).toBeTruthy();
    expect(screen.queryByText('Bowen arrives at the studio early the next morning.')).toBeNull();
    expect(screen.queryByText('This beat must not appear in Outline.')).toBeNull();
  });

  it('does not fall back to beat cards when no frames have been pictured yet', () => {
    render(
      <ShotListView
        skeletonPlan={{
          ...skeletonPlan,
          scriptProjection: { scenes: [{ sceneId: 'scene_0003', number: 3, frames: [] }] },
          outlineSections: [
            {
              kind: 'beats',
              title: 'Beats',
              items: [
                {
                  sceneId: 'scene_0003',
                  sceneNumber: 3,
                  isBeat: true,
                  description: 'This beat must not appear in Script.',
                },
              ],
            },
          ],
        }}
      />,
    );
    expect(screen.getByText('1 scene')).toBeTruthy();
    expect(screen.getByText('Emergency session.')).toBeTruthy();
    expect(screen.queryByText('This beat must not appear in Script.')).toBeNull();
    expect(screen.queryByText('Beat 1')).toBeNull();
  });
});
