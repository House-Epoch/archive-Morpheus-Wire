// The production scopes a project can be, and what each one actually makes.
//
// A project is ONE of these. Story Atom runs a different pipeline per scope —
// a comic authors pages, a trailer authors a cut, a film authors beats and
// frames (see pipeline/storyatom/adapter._SCOPE_STAGE_PHASES) — so "film and
// comic at once" was never one project. It was two pipelines sharing a graph,
// with the deliverable, the tab strip and the spend plan each having to guess
// which one was meant.
//
// The wire still stores `projectScopes` as a list: projects created while the
// multi-select existed carry several, and every backend reader
// (active_project_scopes, media_plan, spend) is written against a list. Only
// the selection is single.

import { BookOpen, BookText, Clapperboard, Film } from 'lucide-react';

import type { MediaStyle, ProjectScope } from '../types';

// The card carries the scope name and nothing else. The blurbs that used to
// sit under each name described pipeline internals — panel batching, beat
// slots — which went stale the moment the pipelines changed, and none of it
// helped anyone pick.
export interface ProjectScopeOption {
  id: ProjectScope;
  name: string;
  icon: React.ElementType;
  /**
   * Shown on the card but not choosable yet.
   *
   * The scope still exists everywhere else — the pipeline runs it, existing
   * projects of this scope keep working, and every backend reader still
   * handles it. This only stops NEW projects being started on a deliverable
   * whose output is not good enough to hand someone. Hiding it outright would
   * be worse: people ask for it, and "coming soon" answers that where a
   * missing card just looks like the product cannot do it.
   */
  comingSoon?: boolean;
}

export const PROJECT_SCOPE_OPTIONS: ProjectScopeOption[] = [
  { id: 'film', name: 'Film', icon: Film },
  { id: 'short_story', name: 'Short Story', icon: BookText },
  { id: 'comic', name: 'Comic', icon: BookOpen },
  // Trailer output is not good enough to sell yet. The cut lands, the frames
  // and video after it do not hold up, so a new trailer project would spend a
  // user's credits on a deliverable we would not ship.
  { id: 'trailer', name: 'Trailer', icon: Clapperboard, comingSoon: true },
];

/** Every scope the selector shows, choosable or not — for coverage checks. */
export const SELECTABLE_PROJECT_SCOPES: readonly ProjectScope[] =
  PROJECT_SCOPE_OPTIONS.map((option) => option.id);

/** The scopes a new project can actually be started on today. */
export const CHOOSABLE_PROJECT_SCOPES: readonly ProjectScope[] =
  PROJECT_SCOPE_OPTIONS.filter((option) => !option.comingSoon).map((option) => option.id);

export function isScopeChoosable(scope: ProjectScope | string | null | undefined): boolean {
  const key = String(scope || '').trim().toLowerCase();
  return CHOOSABLE_PROJECT_SCOPES.some((item) => item === key);
}

/**
 * Whether a project's timeline is a strip of drawn pages rather than a time
 * axis of clips.
 *
 * True only for a comic-only project. A comic renders no clips and no frames —
 * `pages` replaced beats and frames for the scope — so a duration-based
 * timeline has nothing to lay out. A mix that also ships film keeps the video
 * timeline, because that lane still produces clips.
 */
export function showsComicPageStrip(
  scopes: readonly ProjectScope[] | null | undefined,
): boolean {
  const active = (scopes || [])
    .map((scope) => String(scope || '').trim().toLowerCase())
    .filter(Boolean);
  return active.length > 0 && active.every((scope) => scope === 'comic');
}

/**
 * The style a project of this scope starts on, before the user picks one.
 *
 * Mirrors pipeline/media_style.DEFAULT_MEDIA_STYLE_BY_SCOPE — asserted by
 * projectScopes.test.ts against the Python table, the same way the scope
 * vocabulary itself is kept in step.
 *
 * `live_clear` is live-action photography, and it was the default for every
 * scope. A comic is drawn, so it came out photographic rather than inked, and
 * `live_clear` additionally puts it through live-action upscaling. Only scopes
 * whose medium contradicts the default appear here — a film, a short story and
 * a trailer are all shot, so they keep it.
 */
const DEFAULT_MEDIA_STYLE_BY_SCOPE: Partial<Record<ProjectScope, MediaStyle>> = {
  comic: 'western_comic',
};

export const DEFAULT_MEDIA_STYLE: MediaStyle = 'live_clear';

export function defaultMediaStyleForScope(
  scope: ProjectScope | string | null | undefined,
): MediaStyle {
  const key = String(scope || '').trim().toLowerCase() as ProjectScope;
  return DEFAULT_MEDIA_STYLE_BY_SCOPE[key] ?? DEFAULT_MEDIA_STYLE;
}

/**
 * Normalize a stored scope list down to the one scope a project runs.
 *
 * Legacy rows can carry several. The first is the primary the backend already
 * treats as authoritative (`active_project_scopes` leads with the graph's
 * scalar scope), so it is the one that survives.
 */
export function primaryProjectScope(
  scopes: readonly ProjectScope[] | null | undefined,
  fallback: ProjectScope = 'film',
): ProjectScope {
  return scopes?.[0] ?? fallback;
}
