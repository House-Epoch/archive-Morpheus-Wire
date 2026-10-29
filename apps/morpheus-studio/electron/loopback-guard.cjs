// Keeps the no-auth local Studio operator reachable only from this computer (it is proxied from a dev server that may be on a LAN).
const LOOPBACK = new Set(['127.0.0.1', '::1', '::ffff:127.0.0.1']);
const LOCAL_HOSTNAMES = new Set(['localhost', '127.0.0.1', '::1', '[::1]']);

const isLoopbackAddress = (address) => LOOPBACK.has(String(address || ''));

/** No Origin (same-origin GET, curl) is fine; a present Origin must be a localhost one. */
function isLocalOrigin(origin) {
  if (origin === undefined || origin === null || origin === '') return true;
  try { return LOCAL_HOSTNAMES.has(new URL(String(origin)).hostname); } catch { return false; }
}

/** DNS-rebinding defence: the Host header must name this computer; a missing or unparsable one fails closed. */
function isLocalHost(host) {
  if (typeof host !== 'string' || !host) return false;
  try { return LOCAL_HOSTNAMES.has(new URL('http://' + host).hostname); } catch { return false; }
}

/** True when the request may reach the operator: loopback peer, local Host, and no foreign Origin. */
const allowRequest = (req) => isLoopbackAddress(req?.socket?.remoteAddress) && isLocalHost(req?.headers?.host) && isLocalOrigin(req?.headers?.origin);

/** Answers 403 and returns false when the request is not allowed. */
function guardResponse(req, res) {
  if (allowRequest(req)) return true;
  res.statusCode = 403;
  res.setHeader('Content-Type', 'application/json');
  res.end(JSON.stringify({ error: 'The Studio operator is only available on this computer.' }));
  return false;
}

module.exports = { isLocalHost, isLoopbackAddress, isLocalOrigin, allowRequest, guardResponse };
