const LEGAL_DOC_ALIASES: Record<string, string> = {
  terms: 'terms-of-service',
  tos: 'terms-of-service',
  privacy: 'privacy-policy',
  aup: 'acceptable-use-policy',
  'acceptable-use': 'acceptable-use-policy',
  beta: 'beta-agreement',
  billing: 'billing-terms',
  refund: 'refund-policy',
  refunds: 'refund-policy',
  cookies: 'cookie-and-ai-notice',
  ai: 'cookie-and-ai-notice',
  'ai-notice': 'cookie-and-ai-notice',
};

export function canonicalLegalDocSlug(doc: string): string {
  const normalized = doc.trim().toLowerCase();
  return LEGAL_DOC_ALIASES[normalized] ?? normalized;
}
