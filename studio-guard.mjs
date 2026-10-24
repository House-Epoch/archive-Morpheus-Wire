// The Studio is a separate service and is not deployed with this site. Its API routes answer a plain 503 JSON,
// never the page shell, so a client reads "not available" instead of parsing HTML as data.

/** Every path under the Studio API (the SPA fallback must never answer these). */
export const STUDIO_API = /^\/studio-api(?:\/|$)/;

/** The page itself: every route except the JSON API prefixes (the SPA fallback). */
export const SPA_ROUTE = /^(?!\/api\/|\/studio-api(?:\/|$)).*/;

export function studioUnavailable(_req, res) {
  res.status(503).json({ error: 'studio_unavailable' });
}
