import { describe, expect, it } from 'vitest';
import { canonicalLegalDocSlug } from '../lib/legalDocuments';

describe('canonicalLegalDocSlug', () => {
  it('maps public aliases to the canonical document used by the page title', () => {
    expect(canonicalLegalDocSlug('terms')).toBe('terms-of-service');
    expect(canonicalLegalDocSlug(' Privacy ')).toBe('privacy-policy');
    expect(canonicalLegalDocSlug('ai-notice')).toBe('cookie-and-ai-notice');
  });

  it('preserves canonical and unknown normalized slugs', () => {
    expect(canonicalLegalDocSlug('billing-terms')).toBe('billing-terms');
    expect(canonicalLegalDocSlug('NOT-A-REAL-DOC')).toBe('not-a-real-doc');
  });
});
