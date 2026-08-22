import { describe, expect, it } from 'vitest';

import {
  isTabInteractive,
  isTabPopulated,
  projectTabsForScopes,
  scopeFillsContainersWithScript,
  scriptReviewHasContent,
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

// Every scope's outline now runs the reading and stops: the cut builds
// containers in stage 3, after the reference images. Gating any Outline tab on
// scenes leaves it permanently muted on a pass that did everything it owed --
// which reached users as a trailer-only bug first, when only the trailer's plan
// stopped early.

describe('scopeFillsContainersWithScript', () => {
  it('is false only for a trailer, whose shots are its script', () => {
    expect(scopeFillsContainersWithScript(['trailer'])).toBe(false);
    expect(scopeFillsContainersWithScript([' Trailer ' as ProjectScope])).toBe(false);
    for (const scopes of [['film'], ['short_story'], ['comic']] as ProjectScope[][]) {
      expect(scopeFillsContainersWithScript(scopes)).toBe(true);
    }
  });

  it('keeps the filled answer for a mix or an unknown scope', () => {
    // The non-trailer lane does author a script layer, so the mix waits for it.
    expect(scopeFillsContainersWithScript(['trailer', 'film'])).toBe(true);
    expect(scopeFillsContainersWithScript(['trailer', 'comic'])).toBe(true);
    expect(scopeFillsContainersWithScript([])).toBe(true);
    expect(scopeFillsContainersWithScript(null)).toBe(true);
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

  it('does not call a scene list a script before the beats compile', () => {
    // Scenes and beats are cut in the same stage-3 pass, so a scene list with
    // no beats under it means the script is mid-flight. Counting the container
    // as content lit this tab up during the reference phase with nothing behind
    // it (live 2026-08-21).
    for (const scope of ['short_story', 'film', 'comic'] as ProjectScope[]) {
      expect(
        isTabPopulated(
          'script',
          ctx({
            scopes: [scope],
            scriptText: '',
            skeletonPlan: {
              scenes: [{ id: 'scene_01', title: 'Opening' }],
              outlineSections: [{ kind: 'beats', items: [] }],
            },
          }),
        ),
      ).toBe(false);
    }
  });

  it('populates a trailer cut from its containers, having no beat layer', () => {
    expect(
      isTabPopulated(
        'cut',
        ctx({
          scopes: ['trailer'],
          scriptText: '',
          skeletonPlan: { scenes: [{ id: 'cut_01' }], outlineSections: [{ kind: 'beats', items: [] }] },
        }),
      ),
    ).toBe(true);
  });

  // DetailPanel decides whether to draw the Script/Cut body with the same
  // predicate this file exercises. If the two ever disagree, the tab reads as
  // populated -- so it is clickable and unmuted -- and then renders
  // "Preparing the script...", which is the worst of both answers. These pin
  // the agreement in the two directions that differ by scope.
  const scriptBodyRenders = (scopes: ProjectScope[], scriptText: string, beats: unknown[], scenes: unknown[]) =>
    Boolean(scriptText) ||
    beats.length > 0 ||
    (!scopeFillsContainersWithScript(scopes) && scenes.length > 0);

  it.each<[ProjectScope, boolean]>([
    ['trailer', true],
    ['film', false],
    ['comic', false],
  ])('agrees with the rendered body for %s on containers alone', (scope, expected) => {
    const plan = { scenes: [{ id: 'c1' }], outlineSections: [{ kind: 'beats', items: [] }] };
    const populated = isTabPopulated('cut', ctx({ scopes: [scope], scriptText: '', skeletonPlan: plan }));

    expect(populated).toBe(expected);
    expect(scriptBodyRenders([scope], '', [], plan.scenes)).toBe(expected);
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

  it('populates a film outline from its world, no longer from scenes', () => {
    expect(isTabPopulated('outline', ctx({ scopes: ['film'], cast: [{}], locations: [{}] }))).toBe(
      true,
    );
    // Scenes alone are not an outline, and after this change they cannot even
    // exist at this rung -- the cut runs once the references are approved.
    expect(
      isTabPopulated('outline', ctx({ scopes: ['film'], skeletonPlan: { scenes: [{}] } })),
    ).toBe(false);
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

  it('populates the outline from the wave-3.5 packet even without a world yet', () => {
    expect(
      isTabPopulated(
        'outline',
        ctx({
          scopes: ['film'],
          projectStatus: 'generating_assets',
          outlinePackage: { available: true, events: [{ cid: 'chr_0001' }] },
        }),
      ),
    ).toBe(true);
  });

  it('populates script and cut from the wave-7 packet before beats land', () => {
    const packet = {
      available: true,
      containers: [{ cid: 'scene_0001', frames: [{ cid: 'frame_scene_0001_0001' }] }],
    };
    expect(
      isTabPopulated('script', ctx({ scopes: ['film'], scriptText: '', scriptsPackage: packet })),
    ).toBe(true);
    expect(
      isTabPopulated('cut', ctx({ scopes: ['trailer'], scriptText: '', scriptsPackage: packet })),
    ).toBe(true);
    expect(scriptReviewHasContent({
      scopes: ['film'],
      skeletonPlan: { scenes: [], outlineSections: [{ kind: 'beats', items: [] }] },
      scriptText: '',
      scriptsPackage: packet,
    })).toBe(true);
  });
});
