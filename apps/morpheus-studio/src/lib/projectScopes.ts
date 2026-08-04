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

import type { ProjectScope } from '../types';

export interface ProjectScopeOption {
  id: ProjectScope;
  name: string;
  description: string;
  icon: React.ElementType;
}

export const PROJECT_SCOPE_OPTIONS: ProjectScopeOption[] = [
  {
    id: 'film',
    name: 'Film',
    description: 'Spatial previs, final frames, motion, and an assembled film.',
    icon: Film,
  },
  {
    id: 'short_story',
    name: 'Short Story',
    description: 'A concise short-film story with a tighter scene and beat plan.',
    icon: BookText,
  },
  {
    id: 'comic',
    name: 'Comic',
    description: 'A whole issue authored as pages, drawn at print proportions, with a PDF and PNG export.',
    icon: BookOpen,
  },
  {
    id: 'trailer',
    name: 'Trailer',
    description: 'A cut: the strongest images selected from the story and ordered for impact, not chronology.',
    icon: Clapperboard,
  },
];

/** Every scope the selector offers, for coverage checks. */
export const SELECTABLE_PROJECT_SCOPES: readonly ProjectScope[] =
  PROJECT_SCOPE_OPTIONS.map((option) => option.id);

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
