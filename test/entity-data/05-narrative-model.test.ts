import { describe, expect, it } from 'vitest';
import { normalizeNarrativeFieldInput } from '../../src/lib/narrative-model.js';

describe('05 - Narrative field registry', () => {
  it('normalizes stable world fields with canonical names', () => {
    const normalized = normalizeNarrativeFieldInput('technologyLevel', 'orbital mesh', {
      scopeHint: 'world',
    });

    expect(normalized).toBeTruthy();
    expect(normalized?.fieldName).toBe('technology_level');
    expect(normalized?.category).toBe('technology');
    expect(normalized?.temporal).toBe(false);
    expect(normalized?.mergeStrategy).toBe('replace');
  });

  it('marks entity mood as temporal instead of a stable sub-entry', () => {
    const normalized = normalizeNarrativeFieldInput('mood', 'furious', {
      scopeHint: 'entity',
    });

    expect(normalized).toBeTruthy();
    expect(normalized?.fieldName).toBe('mood');
    expect(normalized?.category).toBe('state');
    expect(normalized?.temporal).toBe(true);
    expect(normalized?.mergeStrategy).toBe('temporal');
  });

  it('keeps world mood as a stable world-setting field', () => {
    const normalized = normalizeNarrativeFieldInput('mood', 'windswept and ominous', {
      scopeHint: 'world',
    });

    expect(normalized).toBeTruthy();
    expect(normalized?.category).toBe('world_setting');
    expect(normalized?.temporal).toBe(false);
  });

  it('normalizes voice aliases and preserves entity scope', () => {
    const normalized = normalizeNarrativeFieldInput('voiceDescription', 'low, clipped, surgical', {
      scopeHint: 'entity',
    });

    expect(normalized).toBeTruthy();
    expect(normalized?.fieldName).toBe('voice_description');
    expect(normalized?.category).toBe('voice');
    expect(normalized?.temporal).toBe(false);
  });
});
