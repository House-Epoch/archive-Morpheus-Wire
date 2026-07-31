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

  it('always keeps the shared authoring tabs and ends on Output', () => {
    for (const scopes of [['comic'], ['film'], ['comic', 'film']] as ProjectScope[][]) {
      const tabs = ids(scopes);
      expect(tabs.slice(0, 6)).toEqual([
        'outline',
        'cast',
        'props',
        'locations',
        'script',
        'storyboard',
      ]);
      expect(tabs[tabs.length - 1]).toBe('output');
    }
  });
});
