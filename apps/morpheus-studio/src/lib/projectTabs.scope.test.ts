import { describe, expect, it } from 'vitest';

import { projectTabsForScopes } from './projectTabs';
import type { ProjectScope } from '../types';

// A comic-only project renders no clips: stage 6 produces pages, and the Video
// panel reads timelineFrames[].videoUrl, which such a project never populates.
// It used to show a Video tab with a play button over a permanently empty
// stage while 36 rendered comic pages had nowhere to live.

const ids = (scopes: ProjectScope[] | null) => projectTabsForScopes(scopes).map((tab) => tab.id);

describe('projectTabsForScopes', () => {
  it('gives a comic-only project a Pages tab and no Video tab', () => {
    const tabs = ids(['comic']);
    expect(tabs).toContain('pages');
    expect(tabs).not.toContain('video');
  });

  it('labels it Pages, not Video', () => {
    const pages = projectTabsForScopes(['comic']).find((tab) => tab.id === 'pages');
    expect(pages?.label).toBe('Pages');
  });

  it.each<[ProjectScope]>([['film'], ['short_story'], ['trailer']])(
    'keeps Video and omits Pages for %s',
    (scope) => {
      const tabs = ids([scope]);
      expect(tabs).toContain('video');
      expect(tabs).not.toContain('pages');
    },
  );

  it('shows both when a mix renders both deliverables', () => {
    const tabs = ids(['comic', 'trailer']);
    expect(tabs).toContain('video');
    expect(tabs).toContain('pages');
    // Video first: it is the film-lane deliverable the mix inherits.
    expect(tabs.indexOf('video')).toBeLessThan(tabs.indexOf('pages'));
  });

  it('falls back to the film-shaped strip when scopes are unknown', () => {
    // Legacy rows and cold row-only summaries carry no scope list; hiding a
    // tab the project may need is worse than showing an empty one.
    for (const scopes of [null, [] as ProjectScope[]]) {
      const tabs = ids(scopes);
      expect(tabs).toContain('video');
      expect(tabs).not.toContain('pages');
    }
  });

  // Story Atom gives a trailer its own pipeline: `cut` replaces the scene/beat
  // cascade, selecting images from the whole graph and ordering them for
  // effect. The authoring slot is named for the phase that fills it.
  it('gives a trailer a Cut tab in place of Script', () => {
    const tabs = ids(['trailer']);
    expect(tabs).toContain('cut');
    expect(tabs).not.toContain('script');
    // Cut replaces scenes and beats, not frames — the trailer still draws its
    // shots, so Frames stays.
    expect(tabs).toContain('storyboard');
    expect(tabs.indexOf('cut')).toBeLessThan(tabs.indexOf('storyboard'));
  });

  it('labels it Cut, not Script', () => {
    const cut = projectTabsForScopes(['trailer']).find((tab) => tab.id === 'cut');
    expect(cut?.label).toBe('Cut');
  });

  it.each<[ProjectScope]>([['film'], ['short_story'], ['comic']])(
    'keeps Script and omits Cut for %s',
    (scope) => {
      const tabs = ids([scope]);
      expect(tabs).toContain('script');
      expect(tabs).not.toContain('cut');
    },
  );

  it('shows both authoring tabs when a mix runs both pipelines', () => {
    const tabs = ids(['film', 'trailer']);
    expect(tabs).toContain('script');
    expect(tabs).toContain('cut');
    // Script first: it is the film-lane phase the mix inherits.
    expect(tabs.indexOf('script')).toBeLessThan(tabs.indexOf('cut'));
  });

  it('keeps Script when scopes are unknown', () => {
    // A legacy row that turns out to be a trailer is better off with a Script
    // tab holding the same containers than with no authoring tab at all.
    for (const scopes of [null, [] as ProjectScope[]]) {
      expect(ids(scopes)).toContain('script');
      expect(ids(scopes)).not.toContain('cut');
    }
  });

  it('always keeps the shared authoring tabs and ends on Output', () => {
    for (const scopes of [['comic'], ['film'], ['comic', 'film'], ['trailer']] as ProjectScope[][]) {
      const tabs = ids(scopes);
      // The source and the entities are shared by every scope. What comes
      // after them is not: the authoring slot is Script or Cut, and Frames
      // only exists for a scope that renders frames.
      expect(tabs.slice(0, 4)).toEqual(['outline', 'cast', 'props', 'locations']);
      expect(tabs[tabs.length - 1]).toBe('output');
    }
  });

  // A comic draws each page whole from its authored panel prose, so nothing
  // ever renders into a Frames tab — it used to sit there permanently empty.
  it('gives a comic-only project no Frames tab', () => {
    const tabs = ids(['comic']);
    expect(tabs).not.toContain('storyboard');
    expect(tabs).toContain('pages');
    expect(tabs).toEqual([
      'outline', 'cast', 'props', 'locations', 'script', 'pages', 'output',
    ]);
  });

  it('keeps Frames for a mix that also renders film', () => {
    // The film lane still renders frames; the comic pages simply gain that
    // panel artwork as extra references.
    expect(ids(['comic', 'film'])).toContain('storyboard');
  });

  it.each<[ProjectScope]>([['film'], ['short_story'], ['trailer']])(
    'keeps Frames for %s',
    (scope) => {
      expect(ids([scope])).toContain('storyboard');
    },
  );
});
