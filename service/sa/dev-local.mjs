// Local development (SA_DEV_USER set, no SERVICE_TOKEN): the service answers without a token as the dev user, so it must answer
// this machine only. It listens on the loopback addresses, and a request is served only when it came from loopback, names a loopback
// Host (no DNS rebinding) and, when a browser sends an Origin, that Origin is a page on this machine (no other website can call it).
export const devOpen = env => Boolean(env?.SA_DEV_USER && !env?.SERVICE_TOKEN);
export const DEV_HOSTS = ['127.0.0.1', '::1'];
const LOOPBACK_HOST = /^(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?$/i;
const LOOPBACK_ADDR = new Set(['127.0.0.1', '::1', '::ffff:127.0.0.1']);

/** An http(s) URL on this machine (localhost, 127.0.0.1 or [::1], any port). */
export function isLoopbackUrl(value) {
  try {
    const u = new URL(String(value));
    return (u.protocol === 'http:' || u.protocol === 'https:') && LOOPBACK_HOST.test(u.host);
  } catch { return false; }
}

/** Whether a dev-mode request may be served: loopback peer, loopback Host, and no Origin or a loopback one ("null" is refused). */
export function devRequestAllowed(req) {
  if (!LOOPBACK_ADDR.has(String(req?.socket?.remoteAddress ?? ''))) return false;
  if (!LOOPBACK_HOST.test(String(req?.headers?.host ?? ''))) return false;
  const origin = req?.headers?.origin;
  return origin === undefined || isLoopbackUrl(origin);
}
