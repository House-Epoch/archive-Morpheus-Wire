import { describe, expect, it } from 'vitest';

import {
  isTabInteractive,
  isTabPopulated,
  projectTabsForScopes,
  stage1AuthorsScenes,
} from './projectTabs';
import type { ProjectScope } from '../types';

// A comic-only project renders no clips: stage 6 produces pages, and the Video
// panel reads timelineFrames[].videoUrl, which such a project never populates.
// It used to show a Video tab with a play button over a permanently empty
// stage while 36 rendered comic pages had nowhere to live.

const ids = (scopes: ProjectScope[] | null) => projectTabsForScopes(scopes).map((tab) => tab.id);

describe('projectTabsForScopes', () => {
  it('keeps Storage-backed video reachable through a stale earlier gate', () => {
    expect(isTabInteractive('video', 'timeline_review', true)).toBe(true);
    expect(isTabInteractive('video', 'timeline_review', false)).toBe(false);
  });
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

// A trailer's Story Atom stage 1 runs world/story/enrich and stops: the `cut`
// phase builds its containers at stage 3. Gating its Outline tab on scenes left
// the tab permanently muted on a pass that had done everything it owed.

describe('stage1AuthorsScenes', () => {
  it('is false for trailer-only and comic-only (containers land later)', () => {
    expect(stage1AuthorsScenes(['trailer'])).toBe(false);
    expect(stage1AuthorsScenes([' Trailer ' as ProjectScope])).toBe(false);
    expect(stage1AuthorsScenes(['comic'])).toBe(false);
    for (const scopes of [['film'], ['short_story']] as ProjectScope[][]) {
      expect(stage1AuthorsScenes(scopes)).toBe(true);
    }
  });

  it('keeps the scene-shaped answer for a film mix or an unknown scope', () => {
    // Film lane authors scenes in stage 1, so a mix that includes film is true.
    expect(stage1AuthorsScenes(['trailer', 'film'])).toBe(true);
    expect(stage1AuthorsScenes(['comic', 'film'])).toBe(true);
    expect(stage1AuthorsScenes([])).toBe(true);
    expect(stage1AuthorsScenes(null)).toBe(true);
  });
});

describe('isTabPopulated: outline', () => {
  const ctx = (over: Record<string, unknown> = {}) => ({
    projectStatus: 'skeleton_review',
    skeletonPlan: { scenes: [] },
    scriptText: '',
    cast: [],
    locations: [],
    props: [],
    storyboardFrames: [],
    timelineFrames: [],
    finalExport: null,
    ...over,
  }) as Parameters<typeof isTabPopulated>[1];

  it('populates a trailer outline from its world, not from scenes', () => {
    expect(
      isTabPopulated('outline', ctx({ scopes: ['trailer'], cast: [{}], locations: [{}] })),
    ).toBe(true);
  });

  it('populates the comic script tab from page-ordered panels', () => {
    expect(
      isTabPopulated(
        'script',
        ctx({
          scopes: ['comic'],
          scriptText: '',
          skeletonPlan: {
            outlineSections: [
              {
                kind: 'beats',
                items: [{ isPanel: true, sceneId: 'page_0001', localFrame: 1 }],
              },
            ],
          },
        }),
      ),
    ).toBe(true);
  });

  it('populates the short_story script tab from scenes before beats compile', () => {
    expect(
      isTabPopulated(
        'script',
        ctx({
          scopes: ['short_story'],
          scriptText: '',
          skeletonPlan: {
            scenes: [{ id: 'scene_01', title: 'Opening' }],
            outlineSections: [{ kind: 'beats', items: [] }],
          },
        }),
      ),
    ).toBe(true);
  });

  it('populates a comic outline from world entities, not from film scenes', () => {
    // Comic stage 1 has no wave-4 scenes; pages land later.
    expect(
      isTabPopulated('outline', ctx({ scopes: ['comic'], cast: [{}], locations: [{}] })),
    ).toBe(true);
    expect(
      isTabPopulated('outline', ctx({ scopes: ['comic'], cast: [{}] })),
    ).toBe(false);
  });

  it('leaves a trailer outline empty until the world lands', () => {
    expect(isTabPopulated('outline', ctx({ scopes: ['trailer'], cast: [{}] }))).toBe(false);
    expect(isTabPopulated('outline', ctx({ scopes: ['trailer'] }))).toBe(false);
  });

  it('still requires scenes for every scope that authors them at stage 1', () => {
    expect(isTabPopulated('outline', ctx({ scopes: ['film'], cast: [{}], locations: [{}] }))).toBe(
      false,
    );
    expect(
      isTabPopulated('outline', ctx({ scopes: ['film'], skeletonPlan: { scenes: [{}] } })),
    ).toBe(true);
  });

  it('stays empty while the outline job is still running', () => {
    expect(
      isTabPopulated(
        'outline',
        ctx({
          scopes: ['trailer'],
          projectStatus: 'generating_assets',
          cast: [{}],
          locations: [{}],
        }),
      ),
    ).toBe(false);
  });
});
