/**
 * Server security policy helpers (testable without binding a port).
 */

export const REQUIRED_SECURITY_HEADERS = {
  'Content-Security-Policy':
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; font-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer',
  'Cross-Origin-Resource-Policy': 'same-origin',
  'X-Frame-Options': 'DENY',
};

export function requestOriginAllowed(request) {
  const fetchSite = request.headers?.['sec-fetch-site'];
  if (fetchSite === 'cross-site') return false;
  const origin = request.headers?.origin;
  if (!origin) return true;
  try {
    return new URL(origin).host === request.headers.host;
  } catch {
    return false;
  }
}

export function isSecretKeyName(key) {
  return /api[_-]?key|token|secret|password|authorization/i.test(String(key));
}

/** Ensure log field objects never include secret values (keys may be listed). */
export function redactLogFields(fields) {
  const out = {};
  for (const [key, value] of Object.entries(fields || {})) {
    if (isSecretKeyName(key)) {
      out[key] = typeof value === 'string' && value ? '[redacted]' : value;
    } else {
      out[key] = value;
    }
  }
  return out;
}

export function assertNoSecretValuesInText(text, secretValues = []) {
  const hay = String(text ?? '');
  for (const secret of secretValues) {
    if (!secret) continue;
    if (hay.includes(secret)) {
      const err = new Error('Secret value leaked into log or response text');
      err.code = 'MCG501';
      throw err;
    }
  }
  return true;
}
