import { describe, expect, it } from 'vitest';

import { isTabPopulated, isTabUnlocked, type TabPopulationContext } from './projectTabs';
import type { ProjectStatus } from '../types';

// Output is not a phase. It reads whatever the project has right now, and an
// item it cannot offer renders as pending inside the tab rather than as a
// locked tab. Gating it on the render window meant a project sitting on a
// finished script, a Story Atom wiki and a full entity pass reported an Output
// tab with nothing in it, for the hours those stages take.

const EVERY_STATUS: ProjectStatus[] = [
  'draft',
  'onboarding',
  'generating_assets',
  'skeleton_review',
  'entity_review',
  'generating_references',
  'reference_review',
  'generating_script',
  'script_review',
  'generating_frames',
  'timeline_review',
  'generating_video',
  'video_review',
  'generating_export',
  'complete',
];

function ctx(patch: Partial<TabPopulationContext> = {}): TabPopulationContext {
  return {
    projectStatus: 'reference_review',
    skeletonPlan: null,
    scriptText: '',
    cast: [],
    locations: [],
    props: [],
    storyboardFrames: [],
    timelineFrames: [],
    comicPages: [],
    finalExport: null,
    ...patch,
  };
}

describe('Output tab availability', () => {
  it('is never locked, at any status', () => {
    for (const status of EVERY_STATUS) {
      expect(isTabUnlocked('output', status)).toBe(true);
    }
    expect(isTabUnlocked('output', null)).toBe(true);
  });

  it('fills in as soon as the project has anything to hand back', () => {
    // Each of these exists well before the first clip does.
    expect(isTabPopulated('output', ctx({ scriptText: 'KAELIN: The bridges are dying.' }))).toBe(true);
    expect(isTabPopulated('output', ctx({ cast: [{}] }))).toBe(true);
    expect(isTabPopulated('output', ctx({ locations: [{}] }))).toBe(true);
    expect(isTabPopulated('output', ctx({ props: [{}] }))).toBe(true);
  });

  it('still fills in on the render deliverables', () => {
    expect(isTabPopulated('output', ctx({ finalExport: '/x_final.mp4' }))).toBe(true);
    expect(isTabPopulated('output', ctx({ timelineFrames: [{ videoUrl: '/x.mp4' }] }))).toBe(true);
    expect(isTabPopulated('output', ctx({ storyboardFrames: [{ imageUrl: '/x.png' }] }))).toBe(true);
    // A comic's pages are its deliverable and were not counted at all before.
    expect(isTabPopulated('output', ctx({ comicPages: [{ imageUrl: '/page_001.png' }] }))).toBe(true);
  });

  it('stays empty for a project that has genuinely produced nothing', () => {
    expect(isTabPopulated('output', ctx())).toBe(false);
  });
});
