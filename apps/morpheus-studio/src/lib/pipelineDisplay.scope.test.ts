import { describe, expect, it } from 'vitest';

import {
  PROJECT_STATUS_LABELS,
  gateLabelForScopes,
  statusLabelForScopes,
} from './pipelineDisplay';

// The shell's copy is film-shaped by default. Two stages read as wrong for the
// other scopes: a comic renders pages rather than clips, and a trailer builds a
// cut rather than a script. Everything else is genuinely shared and keeps its
// label rather than being forked for the sake of it.

describe('statusLabelForScopes', () => {
  it('renames the render stage and its gate for a comic', () => {
    expect(statusLabelForScopes('generating_video', ['comic'])).toBe('Rendering Comic Pages');
    expect(statusLabelForScopes('video_review', ['comic'])).toBe('Page Approval');
  });

  it('names the cut for a trailer', () => {
    expect(statusLabelForScopes('generating_script', ['trailer'])).toBe('Building the Cut');
    expect(statusLabelForScopes('generating_video', ['trailer'])).toBe('Rendering the Trailer');
  });

  it('leaves the shared stages alone', () => {
    for (const scopes of [['comic'], ['trailer'], ['film']]) {
      for (const status of ['skeleton_review', 'entity_review', 'reference_review'] as const) {
        expect(statusLabelForScopes(status, scopes)).toBe(PROJECT_STATUS_LABELS[status]);
      }
    }
  });

  it('falls back to the film wording for film, a mix, or no scope at all', () => {
    // A mix genuinely does render film clips, so the default is right for it —
    // there is no single answer to override with.
    for (const scopes of [['film'], ['comic', 'film'], [], null, undefined]) {
      expect(statusLabelForScopes('generating_video', scopes)).toBe(
        PROJECT_STATUS_LABELS.generating_video,
      );
    }
  });

  it('ignores casing and padding in the scope list', () => {
    expect(statusLabelForScopes('generating_video', [' Comic '])).toBe('Rendering Comic Pages');
  });

  it('treats a repeated scope as a single scope', () => {
    expect(statusLabelForScopes('generating_video', ['comic', 'comic'])).toBe(
      'Rendering Comic Pages',
    );
  });
});

describe('gateLabelForScopes', () => {
  it('approves a page for a comic and a cut for a trailer', () => {
    expect(gateLabelForScopes('video', ['comic'])).toBe('Page Review');
    expect(gateLabelForScopes('script', ['trailer'])).toBe('Cut Approval');
    expect(gateLabelForScopes('video', ['trailer'])).toBe('Trailer Review');
  });

  it('keeps the default gate labels elsewhere', () => {
    expect(gateLabelForScopes('video', ['film'])).toBe('Film Review');
    expect(gateLabelForScopes('skeleton', ['comic'])).toBe('Outline Approval');
    expect(gateLabelForScopes('references', ['trailer'])).toBe('Reference Approval');
  });

  it('still humanizes an unknown gate rather than dropping it', () => {
    expect(gateLabelForScopes('some_new_gate', ['comic'])).toBe('some new gate review');
  });
});
