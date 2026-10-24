// Higgsfield client. Exactly two provider paths are ever called:
//   POST {base}/marketing-studio/image/flare   (submitFlare)
//   GET  {base}/requests/{request_id}/status   (status, request_id validated as a uuid)
// The key is 'id:secret' and is only ever sent in the Authorization header; it is never logged or put in errors.
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import path from 'node:path';

export const FLARE_ENDPOINT = 'marketing-studio/image/flare';

const REQUEST_ID = /^[0-9a-f-]{36}$/i;
const USER = /^[A-Za-z0-9_-]{1,80}$/;
const bad = message => Object.assign(new Error(message), { status: 400 });

function providerError(status, detail) {
  return Object.assign(new Error('higgsfield_' + status), {
    status,
    retryable: status >= 500 || status === 408 || status === 429,
    detail: typeof detail === 'string' ? detail.slice(0, 300) : '',
  });
}

export function higgsfieldClient({ key, fetchImpl = fetch, base = 'https://api.higgsfield.ai' } = {}) {
  const headers = () => ({ Authorization: `Key ${key}`, Accept: 'application/json', 'Content-Type': 'application/json' });

  async function call(url, init) {
    let res, text;
    try {
      res = await fetchImpl(url, { ...init, signal: AbortSignal.timeout(30000) });
      text = await res.text();
    } catch {
      throw Object.assign(new Error('higgsfield_network'), { status: 0, retryable: true, detail: '' });
    }
    let body = null;
    try { body = text ? JSON.parse(text) : null; } catch { body = null; }
    if (!res.ok) throw providerError(res.status, body && typeof body === 'object' ? body.detail : '');
    return body;
  }

  return {
    submitFlare(body, idempotencyKey) {
      return call(base + '/' + FLARE_ENDPOINT, {
        method: 'POST',
        headers: { ...headers(), 'Idempotency-Key': String(idempotencyKey) },
        body: JSON.stringify(body),
      });
    },
    status(request_id) {
      if (typeof request_id !== 'string' || !REQUEST_ID.test(request_id)) throw bad('invalid_request_id');
      return call(base + '/requests/' + request_id + '/status', { method: 'GET', headers: headers() });
    },
  };
}

/** Who pays for generation: the Morpheus wallet or the person's own connected provider. */
export const PAYERS = ['wallet', 'higgsfield', 'runway'];

/**
 * Live credit balance for a provider the person connects. No balance endpoint is documented for Higgsfield (checked in
 * this repo and the public API docs) and none for Runway, so nothing is fetched and the balance is reported unavailable
 * rather than guessed. HIGGSFIELD_API_KEY is only checked for presence here; its value is never read out or returned.
 */
export async function providerBalance(provider, { key } = {}) {
  if (provider !== 'higgsfield' && provider !== 'runway') throw bad('invalid_provider');
  if (provider === 'higgsfield' && !key) return { credits: null, reason: 'not_configured' };
  return { credits: null, reason: 'balance_not_available' };
}

/**
 * Who a generation is billed to, from the person's saved payer choice. Fails closed: a choice that cannot be served is
 * refused with a coded error and never moved to the wallet.
 *   'wallet'     -> { payer, wallet: true }   Morpheus Wallet hold and settle, as before.
 *   'higgsfield' -> { payer, wallet: false }  the Higgsfield account behind HIGGSFIELD_API_KEY; no wallet debit.
 *   'runway'     -> refused: no Studio generation path for Runway yet.
 * usable: whether the chosen account can serve this person now. The caller works it out: the Studio key is present, and
 * for 'higgsfield' the person has connected Higgsfield (their key-less generations would otherwise draw on the Studio's account).
 */
export function payerRoute(payer, { usable = true } = {}) {
  const refuse = (status, message) => Object.assign(new Error(message), { status });
  if (payer === 'runway') throw refuse(501, 'runway_not_supported_yet');
  if (payer === 'higgsfield') {
    if (!usable) throw refuse(409, 'payer_not_connected');
    return { payer, wallet: false };
  }
  if (payer !== 'wallet') throw refuse(400, 'invalid_payer');
  if (!usable) throw refuse(503, 'images_unavailable');
  return { payer, wallet: true };
}

/** Per-user preferences: { use_subscription: boolean, payer: one of PAYERS }, defaults false and 'wallet'. */
export function createPrefs(dir) {
  const file = user => {
    if (typeof user !== 'string' || !USER.test(user)) throw bad('invalid_user');
    return path.join(dir, 'prefs', user + '.json');
  };
  const clean = v => ({ use_subscription: v?.use_subscription === true, payer: PAYERS.includes(v?.payer) ? v.payer : 'wallet' });
  const get = async user => {
    try {
      return clean(JSON.parse(await readFile(file(user), 'utf8')));
    } catch (error) {
      if (error.code === 'ENOENT' || error instanceof SyntaxError) return clean(null);
      throw error;
    }
  };
  return {
    get,
    /** Changes only the fields given; the others keep their saved values. */
    async set(user, { use_subscription, payer } = {}) {
      const f = file(user);
      if (use_subscription !== undefined && typeof use_subscription !== 'boolean') throw bad('invalid_use_subscription');
      if (payer !== undefined && !PAYERS.includes(payer)) throw bad('invalid_payer');
      if (use_subscription === undefined && payer === undefined) throw bad('invalid_use_subscription');
      const next = clean({ ...await get(user), ...(use_subscription === undefined ? {} : { use_subscription }), ...(payer === undefined ? {} : { payer }) });
      await mkdir(path.dirname(f), { recursive: true });
      const tmp = f + '.tmp';
      await writeFile(tmp, JSON.stringify(next));
      await rename(tmp, f);
      return next;
    },
  };
}
