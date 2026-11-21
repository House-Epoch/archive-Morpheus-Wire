// Provider fetch guard (D14, local mode). Every OpenAI, Replicate and Higgsfield call this process makes goes through the cloud
// provider proxy: the loopback forwarder (provider-proxy.mjs) holds the person's Connect Morpheus bearer, nothing else does.
// Some callers reach a provider with the global fetch directly: the vendored Story Atom's Replicate branch (pregraph.mjs) and the
// Explore image calls when a provider key is set in the environment. This guard closes those paths.
//   installProviderFetchGuard({ loopback, fetchImpl = globalThis.fetch, log }) -> uninstall() -> boolean
//     loopback   the object startProviderLoopback resolves to; only its `url` is used (http://127.0.0.1:<port>).
//     fetchImpl  the fetch the guard passes everything else to (default: the fetch in place when the guard is installed).
//     log        receives one object per rewrite: { event: 'provider_fetch_guard', provider, method, path }. path is the provider's own
//                path (e.g. /v1/models/...), without the query; no headers, no body.
//     Replaces globalThis.fetch with a wrapper. A call whose URL is a provider URL (https://api.openai.com, https://api.replicate.com,
//     https://api.higgsfield.ai, the exact origins in provider-proxy.mjs) is sent to the matching loopback route with the same method,
//     headers, body and query: {loopback.url}/openai/..., /replicate/... or /higgsfield/.... The loopback replaces Authorization itself.
//     The mapping is not duplicated here: providerProxyUrl (provider-proxy.mjs) gives the cloud route for a provider URL, and its
//     provider and path are reused as the loopback route.
//     Any other URL (loopback, morpheuswire.io, replicate.delivery, look-alike hosts) reaches fetchImpl unchanged, with the same input.
//     Accepts a string, a URL or a Request as input. A Request is rebuilt on the rewritten URL, so its body stream is carried over.
//     Idempotent: installing again while this wrapper is in place only updates its loopback and log; it never wraps twice, and the
//     fetchImpl of the first install stays the one the guard passes to.
//     uninstall() puts the fetch back and returns true. If another wrapper was installed on top of this one, uninstall leaves the
//     chain as it is and returns false.
import { providerProxyUrl } from './provider-proxy.mjs';

// Any origin that is not a provider works here: providerProxyUrl needs a serve origin, and only its provider and path are used.
const ROUTE_ORIGIN = 'http://provider-fetch-guard.invalid';
// providerProxyUrl's cloud route is {serve}/studio-api/serve/<provider><path+query>; the loopback route is {loopback}/<provider><path+query>.
const CLOUD_PREFIX = '/studio-api/serve';
const LOOPBACK_URL = /^http:\/\/127\.0\.0\.1:\d+$/;
const defaultLog = line => console.log(JSON.stringify(line));

let active = null; // { wrapper, original, base, log } while this module's wrapper is in place

// The loopback route for a provider URL: { provider, path, target } with target = {loopback.url}/<provider><path+query>, else null.
function routeFor(raw, base) {
  const cloud = providerProxyUrl(raw, ROUTE_ORIGIN);
  if (!cloud) return null;
  const prefix = ROUTE_ORIGIN + CLOUD_PREFIX + '/';
  if (!cloud.startsWith(prefix)) throw new Error('provider_fetch_guard_route_unexpected');
  const tail = cloud.slice(ROUTE_ORIGIN.length + CLOUD_PREFIX.length); // '/<provider><path+query>'
  return {
    provider: /^\/([a-z]+)/.exec(tail)[1],
    path: new URL(raw).pathname,
    target: `${base}${tail}`,
  };
}

function loopbackBase(loopback) {
  const url = String(loopback?.url ?? '');
  if (!LOOPBACK_URL.test(url)) throw new TypeError('provider_fetch_guard_loopback_required');
  return url;
}

function uninstallFor(state) {
  return () => {
    if (globalThis.fetch !== state.wrapper) return false;
    globalThis.fetch = state.original;
    if (active === state) active = null;
    return true;
  };
}

export function installProviderFetchGuard({ loopback, fetchImpl = globalThis.fetch, log = defaultLog } = {}) {
  const base = loopbackBase(loopback);
  if (typeof log !== 'function') throw new TypeError('provider_fetch_guard_log_required');

  if (active && globalThis.fetch === active.wrapper) {
    active.base = base;
    active.log = log;
    return uninstallFor(active);
  }
  if (typeof fetchImpl !== 'function') throw new TypeError('fetch_not_available');

  const state = { wrapper: null, original: fetchImpl, base, log };
  state.wrapper = async function providerFetchGuard(input, init) {
    // A Request is read by its url; a string or URL is stringified. Anything else is not a provider URL and passes through.
    const raw = input instanceof Request ? input.url : String(input);
    const route = routeFor(raw, state.base);
    if (!route) return state.original.call(globalThis, input, init);

    const method = String(init?.method ?? (input instanceof Request ? input.method : 'GET')).toUpperCase();
    state.log({ event: 'provider_fetch_guard', provider: route.provider, method, path: route.path });
    const rewritten = input instanceof Request ? new Request(route.target, input) : route.target;
    return state.original.call(globalThis, rewritten, init);
  };

  globalThis.fetch = state.wrapper;
  active = state;
  return uninstallFor(state);
}
