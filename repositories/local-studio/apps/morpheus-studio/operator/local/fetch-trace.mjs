// Outbound trace (evidence for D14: local mode reaches the cloud only through the provider forwarder and the connector).
// installFetchTrace wraps target.fetch. For every call to a NON-loopback URL it writes one JSON line, before the call is awaited:
//   {"event":"outbound","ts":"<ISO>","method":"GET","origin":"https://host","path":"/pathname","inflight":<n>}
// inflight counts the non-loopback calls still open, this one included; it drops when the response (or error) settles.
// Never logged: query string, headers, bodies. Loopback calls (127.0.0.1, localhost, ::1) pass through unlogged and uncounted.
// Returns uninstall(), which puts the original fetch back.

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '[::1]', '::1']);

const defaultLog = line => console.log(line);

function describe(input, init) {
  const raw = typeof input === 'string' ? input : input instanceof URL ? input.href : input?.url;
  let url;
  try { url = new URL(String(raw)); } catch { return null; }
  const method = String(init?.method ?? input?.method ?? 'GET').toUpperCase();
  return { method, url };
}

export function installFetchTrace({ log = defaultLog, target = globalThis } = {}) {
  const original = target.fetch;
  if (typeof original !== 'function') throw new TypeError('fetch_not_available');
  let inflight = 0;

  const traced = function tracedFetch(input, init) {
    const call = describe(input, init);
    if (!call || LOOPBACK_HOSTS.has(call.url.hostname)) return original.call(this, input, init);

    inflight += 1;
    log(JSON.stringify({
      event: 'outbound', ts: new Date().toISOString(), method: call.method,
      origin: call.url.origin, path: call.url.pathname, inflight,
    }));
    const settle = () => { inflight -= 1; };
    let pending;
    try {
      pending = original.call(this, input, init);
    } catch (error) {
      settle();
      throw error;
    }
    pending.then(settle, settle);
    return pending;
  };

  target.fetch = traced;
  return function uninstall() {
    if (target.fetch === traced) target.fetch = original;
  };
}
