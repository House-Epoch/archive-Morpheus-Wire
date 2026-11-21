import { describe, expect, it } from 'vitest';
import { buildEntityVerificationSamples } from '../../src/context_engine/extraction/grok-entity-verifier.js';

describe('11 - grok entity verifier sampling', () => {
  it('samples alias mentions as evidence windows', () => {
    const text = [
      'Captain Lyron steps onto the bridge as alarms flare.',
      'The crew watches Lyron reset the relay.',
      'Later, Captain Lyron studies the fractured map while Lyron stays silent.',
    ].join(' ');

    const samples = buildEntityVerificationSamples(text, 'Lyron', ['Captain Lyron'], 10, 6);

    expect(samples.length).toBeGreaterThan(0);
    expect(samples.some((sample) => sample.includes('Captain Lyron'))).toBe(true);
    expect(samples.some((sample) => sample.includes('Lyron reset the relay'))).toBe(true);
  });

  it('caps sampling at ten deterministic windows', () => {
    const text = Array.from({ length: 18 }, (_, index) => `Lyra checks node ${index} before Lyra moves on.`).join(' ');

    const first = buildEntityVerificationSamples(text, 'Lyra', [], 10, 4);
    const second = buildEntityVerificationSamples(text, 'Lyra', [], 10, 4);

    expect(first).toHaveLength(10);
    expect(second).toEqual(first);
  });
});
