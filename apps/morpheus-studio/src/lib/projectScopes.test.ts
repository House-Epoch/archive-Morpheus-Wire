import { describe, expect, it } from 'vitest';

import {
  DEFAULT_MEDIA_STYLE,
  PROJECT_SCOPE_OPTIONS,
  SELECTABLE_PROJECT_SCOPES,
  defaultMediaStyleForScope,
  primaryProjectScope,
} from './projectScopes';
import { projectTabsForScopes } from './projectTabs';
import { MEDIA_STYLES } from '../types';
import type { ProjectScope } from '../types';

// Every scope the wire supports must be offerable, or a project type exists
// that nobody can create. Comic reached production before this list did.
const WIRE_SCOPES: ProjectScope[] = ['film', 'short_story', 'comic', 'trailer'];

describe('PROJECT_SCOPE_OPTIONS', () => {
  it('offers every scope the wire supports, and nothing it does not', () => {
    expect([...SELECTABLE_PROJECT_SCOPES].sort()).toEqual([...WIRE_SCOPES].sort());
  });

  it('offers comic', () => {
    expect(SELECTABLE_PROJECT_SCOPES).toContain('comic');
  });

  it('gives every option a name and an icon — the card carries nothing else', () => {
    for (const option of PROJECT_SCOPE_OPTIONS) {
      expect(option.name.trim()).not.toBe('');
      expect(option.icon).toBeTruthy();
    }
  });

  it('has no duplicate ids', () => {
    expect(new Set(SELECTABLE_PROJECT_SCOPES).size).toBe(SELECTABLE_PROJECT_SCOPES.length);
  });

  // Each scope runs its own Story Atom pipeline, so each must produce a
  // coherent tab strip on its own — that is what makes single-select safe.
  it('every selectable scope produces a usable tab strip on its own', () => {
    for (const scope of SELECTABLE_PROJECT_SCOPES) {
      const tabs = projectTabsForScopes([scope]).map((tab) => tab.id);
      expect(tabs[0]).toBe('outline');
      expect(tabs[tabs.length - 1]).toBe('output');
      // Exactly one authoring surface: Script or Cut, never both, never none.
      const authoring = tabs.filter((id) => id === 'script' || id === 'cut');
      expect(authoring).toHaveLength(1);
      // Exactly one stage surface: Video or Pages.
      const stage = tabs.filter((id) => id === 'video' || id === 'pages');
      expect(stage).toHaveLength(1);
    }
  });
});

describe('defaultMediaStyleForScope', () => {
  it('starts a comic inked, not as live-action photography', () => {
    // `live_clear` is "live action, modern digital photography aesthetic ...
    // ultra-sharp clinical resolution", and every project started on it. A
    // comic is drawn, so its pages came out photographic rather than inked.
    expect(defaultMediaStyleForScope('comic')).toBe('western_comic');
    expect(defaultMediaStyleForScope('comic')).not.toBe(DEFAULT_MEDIA_STYLE);
  });

  it('leaves the shot scopes on the live-action default', () => {
    for (const scope of ['film', 'short_story', 'trailer'] as ProjectScope[]) {
      expect(defaultMediaStyleForScope(scope)).toBe(DEFAULT_MEDIA_STYLE);
    }
  });

  it('resolves every selectable scope to a style the picker actually offers', () => {
    const offered = new Set(MEDIA_STYLES.map((style) => style.id));
    for (const scope of SELECTABLE_PROJECT_SCOPES) {
      expect(offered).toContain(defaultMediaStyleForScope(scope));
    }
  });

  it('falls back rather than throwing on a scope it has never heard of', () => {
    // Called with whatever a stored summary holds, including nothing.
    for (const value of ['', null, undefined, 'podcast']) {
      expect(defaultMediaStyleForScope(value as ProjectScope)).toBe(DEFAULT_MEDIA_STYLE);
    }
  });

  it('ignores casing and padding, like every other scope reader', () => {
    expect(defaultMediaStyleForScope(' Comic ' as ProjectScope)).toBe('western_comic');
  });
});

describe('primaryProjectScope', () => {
  it('takes the first scope of a legacy multi-scope row', () => {
    // The backend already treats the first as authoritative
    // (active_project_scopes leads with the graph's scalar scope).
    expect(primaryProjectScope(['comic', 'film'])).toBe('comic');
  });

  it('falls back when a project carries no scope at all', () => {
    expect(primaryProjectScope([])).toBe('film');
    expect(primaryProjectScope(null)).toBe('film');
    expect(primaryProjectScope(undefined)).toBe('film');
    expect(primaryProjectScope(undefined, 'comic')).toBe('comic');
  });
});
