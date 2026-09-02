// A structured report must not be treated as a media URL.
//
// normalizeWorkspace resolves every `reports` entry as a project media URL.
// The first structured entry, `dialogueCoverage`, threw
// `e.startsWith is not a function` inside the resolver and the Studio showed
// "Couldn't open workspace" for every project (live 2026-09-02 01:00Z).

import { describe, expect, it } from 'vitest';
import { configureBackendBase, resolveReportValue } from './api';

describe('report values', () => {
  it('passes a structured report through with only its url resolved', async () => {
    configureBackendBase('/runtime/project_a');
    const report = {
      authored: 6,
      spoken: 2,
      lost: 4,
      losses: ['lost: cast_teo: "Not in this fog."'],
      missing: [{ id: 'spk_dlg_0003_0001', speaker: 'cast_teo', text: 'Not in this fog.' }],
      url: '/api/projects/project_a/file/reports/storyatom_dialogue_coverage.json',
    };
    const resolved = (await resolveReportValue(report)) as typeof report;
    expect(resolved.authored).toBe(6);
    expect(resolved.missing).toEqual(report.missing);
    expect(resolved.url).toContain('/runtime/project_a/');
  });

  it('still resolves plain string reports and leaves null alone', async () => {
    configureBackendBase('/runtime/project_a');
    expect(await resolveReportValue(null)).toBeUndefined();
    expect(await resolveReportValue('/api/projects/project_a/file/reports/report.md')).toContain('/runtime/project_a/');
  });
});
