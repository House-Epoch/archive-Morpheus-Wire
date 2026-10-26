// A picture read from a Morpheus Wire delivery link, never trusted for its size: https only (http only to this machine, the local
// dev storage), an image type only, the declared length checked first, and the body counted as it streams, stopped past the cap.
export const IMAGE_MAX_BYTES = 16 * 1024 * 1024;
const LOOPBACK = /^(localhost|127\.0\.0\.1|\[::1\])$/i;
// IP literals of loopback, private, link-local and unique-local ranges (v4 and v6).
const PRIVATE_IP = /^(?:127\.|10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.|169\.254\.|0\.|::1$|::$|f[cd][0-9a-f]{2}:|fe80:|::ffff:)/i;

/**
 * The delivery link in a Morpheus Wire get_media_delivery result: its _meta.delivery_url, a delivery_url or url field, else the first
 * markdown link in its display text (the local Morpheus answers with "[Open the image](http://localhost:3217/...)" only).
 */
export function deliveryUrlOf(result) {
  const direct = result?._meta?.delivery_url ?? result?.structuredContent?.delivery_url ?? result?.structuredContent?.url ?? result?.delivery_url ?? result?.url;
  if (typeof direct === 'string' && /^https?:\/\//.test(direct)) return direct;
  // The display-text fallback is the local dev storage only (security review): a markdown link to anywhere else is never followed.
  const texts = [result?._meta?.returnDisplay, ...(Array.isArray(result?.content) ? result.content.map(c => c?.text) : [])].filter(t => typeof t === 'string');
  for (const t of texts) {
    const m = /\]\((http:\/\/(?:localhost|127\.0\.0\.1|\[::1\]):\d{2,5}\/dev-storage\/[^)\s]+)\)/.exec(t);
    if (m) return m[1];
  }
  return null;
}

/** { bytes, type } for a png, jpeg or webp picture no larger than `max`, else null. */
export async function fetchImageCapped(url, { max = IMAGE_MAX_BYTES, fetchImpl = fetch, timeoutMs = 15000 } = {}) {
  let u;
  try { u = new URL(String(url)); } catch { return null; }
  if (!(u.protocol === 'https:' || (u.protocol === 'http:' && LOOPBACK.test(u.hostname)))) return null;
  // An https link to an address on a private network is never followed (security review); names are left to the delivery service.
  if (u.protocol === 'https:' && PRIVATE_IP.test(u.hostname.replace(/^\[|\]$/g, ''))) return null;
  const res = await fetchImpl(u.href, { redirect: 'error', signal: AbortSignal.timeout(timeoutMs) });
  if (!res?.ok) return null;
  const type = String(res.headers.get('content-type') ?? '').split(';')[0].trim().toLowerCase();
  if (!/^image\/(png|jpeg|webp)$/.test(type)) return null;
  const declared = Number(res.headers.get('content-length'));
  if (Number.isFinite(declared) && declared > max) return null;
  if (!res.body) return null;
  const chunks = [];
  let total = 0;
  for await (const chunk of res.body) {
    total += chunk.length;
    if (total > max) { try { await res.body.cancel?.(); } catch { /* the stream is dropped either way */ } return null; }
    chunks.push(Buffer.from(chunk));
  }
  return total ? { bytes: Buffer.concat(chunks), type } : null;
}
