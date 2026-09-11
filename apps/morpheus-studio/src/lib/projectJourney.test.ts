import { describe, expect, it } from 'vitest';
import {
  journeyProgressLabel,
  journeySectionAvailable,
  journeySectionForTab,
  journeySectionsForScopes,
  journeyWorkingSection,
  preferredWorldTab,
  worldSectionForTab,
} from './projectJourney';

describe('project journey', () => {
  it('collapses the mechanical authoring and entity tabs into client steps', () => {
    expect(journeySectionForTab('outline')).toBe('project');
    expect(journeySectionForTab('script')).toBe('project');
    expect(journeySectionForTab('cut')).toBe('project');
    expect(journeySectionForTab('cast')).toBe('world');
    expect(journeySectionForTab('locations')).toBe('world');
    expect(journeySectionForTab('props')).toBe('world');
    expect(journeySectionForTab('storyboard')).toBe('frames');
    expect(journeySectionForTab('video')).toBe('video');
  });

  it('keeps world subsections concrete and predictable', () => {
    expect(worldSectionForTab('cast')).toBe('characters');
    expect(worldSectionForTab('locations')).toBe('locations');
    expect(worldSectionForTab('props')).toBe('props');
    expect(preferredWorldTab('outline', { characters: 0, locations: 2, props: 1 })).toBe('locations');
  });

  it('builds scope-shaped client journeys', () => {
    expect(journeySectionsForScopes(['film']).map((item) => item.id)).toEqual(['project', 'world', 'frames', 'video']);
    expect(journeySectionsForScopes(['comic']).map((item) => item.id)).toEqual(['project', 'world', 'pages']);
  });

  it('keeps comic visual production on Pages instead of hidden film steps', () => {
    expect(journeyWorkingSection('generating_frames', ['comic'])).toBe('pages');
    expect(journeyWorkingSection('timeline_review', ['comic'])).toBe('pages');
    expect(journeyWorkingSection('generating_video', ['comic'])).toBe('pages');
    expect(journeyWorkingSection('video_review', ['comic'])).toBe('pages');
    expect(journeyProgressLabel('generating_frames', ['comic'])).toBe('Drawing');
    expect(journeyProgressLabel('generating_video', ['comic'])).toBe('Composing');

    expect(journeyWorkingSection('generating_frames', ['film'])).toBe('frames');
    expect(journeyWorkingSection('generating_video', ['film'])).toBe('video');

    expect(journeySectionAvailable('pages', {
      status: 'generating_frames',
      scopes: ['comic'],
      worldCount: 3,
      frameCount: 0,
      videoCount: 0,
      pageCount: 0,
    })).toBe(true);
  });

  it('makes authored content visible regardless of the mechanical gate', () => {
    expect(journeySectionAvailable('world', {
      status: 'generating_assets',
      worldCount: 1,
      frameCount: 0,
      videoCount: 0,
      pageCount: 0,
    })).toBe(true);
    expect(journeySectionAvailable('frames', {
      status: 'script_review',
      worldCount: 3,
      frameCount: 1,
      videoCount: 0,
      pageCount: 0,
    })).toBe(true);
    expect(journeySectionAvailable('video', {
      status: 'timeline_review',
      worldCount: 3,
      frameCount: 5,
      videoCount: 1,
      pageCount: 0,
    })).toBe(true);
  });

  it('uses simple client progress words', () => {
    expect(journeyProgressLabel('generating_assets')).toBe('Writing');
    expect(journeyProgressLabel('generating_references')).toBe('Creating');
    expect(journeyProgressLabel('generating_script')).toBe('Refining');
    expect(journeyProgressLabel('generating_frames')).toBe('Framing');
    expect(journeyProgressLabel('generating_video')).toBe('Rendering');
  });
});