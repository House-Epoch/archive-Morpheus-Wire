// Higgsfield clients. Two different accounts, never mixed:
//   higgsfieldClient  the Morpheus business key (HIGGSFIELD_API_KEY), used only for the wallet payer. Exactly two calls:
//     POST {base}/marketing-studio/image/flare   (submitFlare)
//     GET  {base}/requests/{request_id}/status   (status, request_id validated as a uuid)
//   higgsfieldAccount the person's OWN Higgsfield account, through Morpheus Wire (which holds their OAuth grant). Used
//     for the Higgsfield payer. The business key is never used on this path.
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

/**
 * The person's own Higgsfield account, read through Morpheus Wire. Morpheus holds the person's sealed OAuth grant and makes
 * the call with it; the Studio sends the person's cloud session and never sees the token or the business key.
 *   balance(person)                    -> { credits }        the account's live credits (GET /providers/higgsfield/balance)
 * Images do NOT go through a bare route here: they run as Morpheus Wire provider jobs (prepare, the person's Approve,
 * execute, collect) from images.mjs, so every paid request has a job and an approval. The image routes are 501 on Morpheus Wire.
 * call(person, method, path, { body, idempotencyKey }) is supplied by the server and throws with .status on failure
 * (a person without a Higgsfield connection is 409 payer_not_connected, and never reaches the provider).
 */
export function higgsfieldAccount({ call }) {
  return {
    async balance(person) {
      const data = await call(person, 'GET', '/higgsfield/balance');
      if (typeof data?.credits !== 'number' || !Number.isFinite(data.credits)) throw Object.assign(new Error('balance_unavailable'), { status: 502 });
      return { credits: data.credits };
    },
  };
}

/** Who pays for generation: the Morpheus wallet or the person's own connected provider. */
export const PAYERS = ['wallet', 'higgsfield', 'runway'];

/**
 * The balance a person sees for one provider, { credits, reason? }. Higgsfield's credits are read through Morpheus Wire with
 * the person's own grant, so they are returned only when the person is connected. Anything else is null with a reason.
 * Runway has no balance endpoint, so its credits are never guessed.
 */
export async function providerBalance(provider, { connected = false, available = true, account = null, person = null } = {}) {
  if (provider === 'runway') return { credits: null, reason: 'balance_not_available' };
  if (provider !== 'higgsfield') throw bad('invalid_provider');
  if (!available) return { credits: null, reason: 'providers_unavailable' };
  if (!connected) return { credits: null, reason: 'not_connected' };
  return { credits: (await account.balance(person)).credits };
}

/**
 * Who a generation is billed to, from the person's saved payer choice. Fails closed: a choice that cannot be served is
 * refused with a coded error and never moved to the wallet.
 *   'wallet'     -> { payer, wallet: true }   Morpheus Wallet hold and settle, as before.
 *   'higgsfield' -> { payer, wallet: false }  the person's own Higgsfield account, through Morpheus Wire; no wallet debit.
 *   'runway'     -> refused: no Studio generation path for Runway yet.
 * usable: whether the chosen account can serve this person now. The caller works it out: for 'wallet' the business key is
 * present; for 'higgsfield' the person has connected Higgsfield through Morpheus Wire (the business key plays no part).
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

/**
 * Per-user preferences over any backend: read(user) -> saved object | null, write(user, next) -> void.
 * Shape: { use_subscription: boolean, payer: one of PAYERS }, defaults false and 'wallet'.
 */
export function createPrefsOver({ read, write }) {
  const checkUser = user => { if (typeof user !== 'string' || !USER.test(user)) throw bad('invalid_user'); return user; };
  const clean = v => ({ use_subscription: v?.use_subscription === true, payer: PAYERS.includes(v?.payer) ? v.payer : 'wallet' });
  const get = async user => clean(await read(checkUser(user)));
  return {
    get,
    /** Changes only the fields given; the others keep their saved values. */
    async set(user, { use_subscription, payer } = {}) {
      checkUser(user);
      if (use_subscription !== undefined && typeof use_subscription !== 'boolean') throw bad('invalid_use_subscription');
      if (payer !== undefined && !PAYERS.includes(payer)) throw bad('invalid_payer');
      if (use_subscription === undefined && payer === undefined) throw bad('invalid_use_subscription');
      const next = clean({ ...await get(user), ...(use_subscription === undefined ? {} : { use_subscription }), ...(payer === undefined ? {} : { payer }) });
      await write(user, next);
      return next;
    },
  };
}

/** File backend: one JSON file per person under <dir>/prefs. */
export function createPrefs(dir) {
  const file = user => path.join(dir, 'prefs', user + '.json');
  return createPrefsOver({
    async read(user) {
      try {
        return JSON.parse(await readFile(file(user), 'utf8'));
      } catch (error) {
        if (error.code === 'ENOENT' || error instanceof SyntaxError) return null;
        throw error;
      }
    },
    async write(user, next) {
      const f = file(user);
      await mkdir(path.dirname(f), { recursive: true });
      const tmp = f + '.tmp';
      await writeFile(tmp, JSON.stringify(next));
      await rename(tmp, f);
    },
  });
}
