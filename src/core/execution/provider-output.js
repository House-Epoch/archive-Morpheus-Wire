import { logLine } from '../log.js';
import { createHash } from 'node:crypto';
import { lookup as dnsLookup } from 'node:dns/promises';
import https from 'node:https';
import { isIP } from 'node:net';
import sharp from 'sharp';

// Provider output ingestion: a provider result URL becomes stored bytes only through these checks. The origin is an
// allowlisted provider CDN over HTTPS on the default port; every address the name resolves to is public, and the
// connection is pinned to the vetted address (no second lookup, so no DNS rebinding); no redirects; a bounded download;
// the bytes' own signature names the MIME type, which must match the job's kind and the declared Content-Type; SHA-256 is
// computed here. A URL or a provider "completed" flag alone is never ingestion.
const fail = (message, status = 502) => Object.assign(Error(message), { status });

export const MAX_OUTPUT_BYTES = 52428800; // the mwcp-media bucket and mwcp_media.size limit
// Higgsfield result CDNs. A leading dot allows any subdomain. Deployments can extend this with PROVIDER_OUTPUT_HOSTS_JSON;
// the live list must be confirmed in the first paid acceptance run.
export const OUTPUT_HOSTS = Object.freeze({
  higgsfield: ['.higgsfield.ai', 'd8j0ntlcm91z4.cloudfront.net', 'd3u0tzju9qaucj.cloudfront.net', 'd3snorpfx4xhv8.cloudfront.net', '.replicate.delivery', 'replicate.delivery'],
  runway: [],
});

export const hostAllowed = (host, list) => list.some(h => (h.startsWith('.') ? host.endsWith(h) && host.length > h.length : host === h));

const v4 = a => a.split('.').map(Number);
function publicV4([a, b, c]) {
  if (a === 0 || a === 10 || a === 127 || a >= 224) return false; // this-network, private, loopback, multicast and reserved
  if (a === 100 && b >= 64 && b <= 127) return false; // carrier-grade NAT
  if (a === 169 && b === 254) return false; // link-local, cloud metadata
  if (a === 172 && b >= 16 && b <= 31) return false;
  if (a === 192 && (b === 168 || (b === 0 && (c === 0 || c === 2)))) return false;
  if (a === 198 && (b === 18 || b === 19 || (b === 51 && c === 100))) return false;
  if (a === 203 && b === 0 && c === 113) return false;
  return true;
}
function hextets(a) {
  let text = a.toLowerCase().split('%')[0];
  const tail = /(\d+\.\d+\.\d+\.\d+)$/.exec(text);
  if (tail) { const [p, q, r, s] = v4(tail[1]); text = text.slice(0, -tail[1].length) + ((p << 8) | q).toString(16) + ':' + ((r << 8) | s).toString(16); }
  const [head, rest] = text.split('::');
  const left = head ? head.split(':') : [], right = rest !== undefined && rest ? rest.split(':') : [];
  const fill = rest !== undefined ? Array(8 - left.length - right.length).fill('0') : [];
  return [...left, ...fill, ...right].map(h => parseInt(h, 16));
}
// Only global unicast is public. IPv4-mapped addresses are judged as IPv4; NAT64, documentation and ULA are not public.
export function isPublicAddress(address) {
  const family = isIP(address);
  if (family === 4) return publicV4(v4(address));
  if (family !== 6) return false;
  const h = hextets(address);
  if (h.length !== 8 || h.some(Number.isNaN)) return false;
  if (h.slice(0, 5).every(x => x === 0) && h[5] === 0xffff) return publicV4([h[6] >> 8, h[6] & 255, h[7] >> 8, h[7] & 255]);
  if ((h[0] & 0xe000) !== 0x2000) return false; // outside 2000::/3
  if (h[0] === 0x2001 && h[1] === 0x0db8) return false; // documentation
  if (h[0] === 0x2002) return false; // 6to4 embeds an arbitrary IPv4 address
  if (h[0] === 0x2001 && h[1] < 0x0200) return false; // IETF protocol assignments (Teredo, ORCHID, benchmarking)
  return true;
}

export async function vetOutputUrl(text, { hosts, lookup = dnsLookup }) {
  let url;
  try { url = new URL(text); } catch { throw fail('output_origin_not_allowed'); }
  if (url.protocol !== 'https:' || url.username || url.password || (url.port && url.port !== '443') || isIP(url.hostname.replace(/^\[|\]$/g, ''))
    || !hostAllowed(url.hostname.toLowerCase(), hosts)) {
    // The host only (never the signed path or query), so an operator can confirm a provider's result CDN for PROVIDER_OUTPUT_HOSTS_JSON.
    logLine({ event: 'output_origin_refused', host: url.hostname.toLowerCase(), protocol: url.protocol });
    throw fail('output_origin_not_allowed');
  }
  let addresses;
  try { addresses = await lookup(url.hostname, { all: true, verbatim: true }); } catch { throw fail('output_address_unsafe'); }
  // Every answer must be public: a mixed answer could steer the connection inward.
  if (!addresses?.length || addresses.some(a => !isPublicAddress(a.address))) throw fail('output_address_unsafe');
  return { url, address: addresses[0].address, family: addresses[0].family };
}

// One GET to the vetted address with the URL's own host for TLS verification. No redirects, bounded size and time.
export function download({ url, address, family }, { request = https.request, maxBytes = MAX_OUTPUT_BYTES, timeoutMs = 60000 } = {}) {
  const pinned = (_host, options, callback) => (options?.all ? callback(null, [{ address, family }]) : callback(null, address, family));
  return new Promise((resolve, reject) => {
    let settled = false;
    const done = (error, value) => { if (settled) return; settled = true; clearTimeout(timer); error ? reject(error) : resolve(value); };
    const req = request(url, { method: 'GET', lookup: pinned, headers: { accept: 'image/*, video/*, audio/*' }, agent: false }, res => {
      if (res.statusCode !== 200) { res.resume(); return done(fail('output_download_failed')); }
      const declared = Number(res.headers['content-length']);
      if (Number.isFinite(declared) && declared > maxBytes) { res.destroy(); return done(fail('output_too_large')); }
      const chunks = []; let size = 0;
      res.on('data', chunk => {
        size += chunk.length;
        if (size > maxBytes) { res.destroy(); return done(fail('output_too_large')); }
        chunks.push(chunk);
      });
      res.on('end', () => done(null, { bytes: Buffer.concat(chunks), contentType: res.headers['content-type'] || null }));
      res.on('error', () => done(fail('output_download_failed')));
    });
    const timer = setTimeout(() => { req.destroy(); done(fail('output_download_failed')); }, timeoutMs);
    req.on('error', () => done(fail('output_download_failed')));
    req.end();
  });
}

const at = (b, offset, text) => b.length >= offset + text.length && b.toString('latin1', offset, offset + text.length) === text;
// The stored type comes from the bytes, never from a header or a file name.
export function sniff(b) {
  if (b.length >= 8 && b.readUInt32BE(0) === 0x89504e47 && b.readUInt32BE(4) === 0x0d0a1a0a) return 'image/png';
  if (b.length >= 3 && b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) return 'image/jpeg';
  if (at(b, 0, 'RIFF') && at(b, 8, 'WEBP')) return 'image/webp';
  if (at(b, 0, 'RIFF') && at(b, 8, 'WAVE')) return 'audio/wav';
  // ISO media: only video brands; HEIC/AVIF stills and M4A audio are not types the bucket stores.
  if (at(b, 4, 'ftyp')) return /^(heic|heix|hevc|mif1|msf1|avif|avis|M4A |M4B )$/.test(b.toString('latin1', 8, 12)) ? null : 'video/mp4';
  if (b.length >= 4 && b.readUInt32BE(0) === 0x1a45dfa3) return 'video/webm';
  if (at(b, 0, 'OggS')) return 'audio/ogg';
  if (at(b, 0, 'ID3') || (b.length >= 2 && b[0] === 0xff && (b[1] & 0xe0) === 0xe0)) return 'audio/mpeg';
  return null;
}
const EXT = { 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp', 'video/mp4': 'mp4', 'video/webm': 'webm', 'audio/mpeg': 'mp3', 'audio/wav': 'wav', 'audio/ogg': 'ogg' };
export const extensionOf = mime => EXT[mime];

// Pixel size from the header bytes alone (PNG, JPEG, WebP), so the synchronous verifyOutput can report it. Decoding and
// the content checks (blank, ratio) are checkImage's job, which needs sharp and is async.
export function imageSize(b) {
  if (b.length >= 24 && at(b, 12, 'IHDR')) return { width: b.readUInt32BE(16), height: b.readUInt32BE(20) };
  if (b.length >= 4 && b[0] === 0xff && b[1] === 0xd8) { // JPEG: walk the segments to the first start-of-frame marker
    let i = 2;
    while (i + 9 <= b.length && b[i] === 0xff) {
      const marker = b[i + 1];
      if (marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc) return { height: b.readUInt16BE(i + 5), width: b.readUInt16BE(i + 7) };
      i += 2 + b.readUInt16BE(i + 2);
    }
    return null;
  }
  if (b.length >= 30 && at(b, 0, 'RIFF') && at(b, 8, 'WEBP')) {
    const chunk = b.toString('latin1', 12, 16);
    if (chunk === 'VP8X') return { width: 1 + b.readUIntLE(24, 3), height: 1 + b.readUIntLE(27, 3) };
    if (chunk === 'VP8L' && b[20] === 0x2f) { const bits = b.readUInt32LE(21); return { width: (bits & 0x3fff) + 1, height: ((bits >> 14) & 0x3fff) + 1 }; }
    if (chunk === 'VP8 ' && b[23] === 0x9d && b[24] === 0x01 && b[25] === 0x2a) return { width: b.readUInt16LE(26) & 0x3fff, height: b.readUInt16LE(28) & 0x3fff };
  }
  return null;
}

// AUTO CHECKS for an image: it must decode, and may be required to have a width/height ratio (within tolerance) and must
// not be near-uniform (every channel's standard deviation under 3). Problems: invalid, ratio, blank.
export async function checkImage(buffer, { expectRatio = null, tolerance = 0.04 } = {}) {
  let meta, stats;
  try {
    const image = sharp(buffer, { failOn: 'error', limitInputPixels: 80_000_000 });
    meta = await image.metadata();
    stats = await image.stats();
  } catch {
    return { ok: false, width: null, height: null, problems: ['invalid'] };
  }
  const { width, height } = meta;
  if (!width || !height) return { ok: false, width: null, height: null, problems: ['invalid'] };
  const problems = [];
  if (expectRatio && Math.abs(width / height - expectRatio) / expectRatio > tolerance) problems.push('ratio');
  if (stats.channels.every(c => c.stdev < 3)) problems.push('blank');
  return { ok: problems.length === 0, width, height, problems };
}

// Synchronous header checks (type, size, declared MIME agreement) and the header dimensions. The content checks
// (decode, ratio, blank) run in checkImage; fetchProviderOutput adds them, so problems here is [] or ['invalid'] for an
// image whose header does not give a size. Callers that need the content checks use fetchProviderOutput or checkImage.
export function verifyOutput(bytes, contentType, expectedKind = null, maxBytes = MAX_OUTPUT_BYTES) {
  if (!bytes.length) throw fail('output_type_unrecognized');
  if (bytes.length > maxBytes) throw fail('output_too_large');
  const mime = sniff(bytes);
  if (!mime) throw fail('output_type_unrecognized');
  const kind = mime.split('/')[0];
  if (expectedKind && kind !== expectedKind) throw fail('output_mime_mismatch');
  const declared = String(contentType || '').split(';')[0].trim().toLowerCase();
  if (declared && declared !== 'application/octet-stream' && declared.split('/')[0] !== kind) throw fail('output_mime_mismatch');
  const dims = kind === 'image' ? imageSize(bytes) : null;
  const problems = kind === 'image' && !dims ? ['invalid'] : [];
  return { mime, size: bytes.length, sha256: createHash('sha256').update(bytes).digest('hex'),
    width: dims?.width ?? null, height: dims?.height ?? null, problems };
}

// expectRatio (width / height) comes from the job's aspect ratio; null means no ratio check.
export async function fetchProviderOutput(text, { hosts, expectedKind = null, expectRatio = null, lookup, request } = {}) {
  const vetted = await vetOutputUrl(text, { hosts, lookup });
  const { bytes, contentType } = await download(vetted, { request });
  const verified = verifyOutput(bytes, contentType, expectedKind);
  const image = verified.mime.startsWith('image/') ? await checkImage(bytes, { expectRatio }) : null;
  return { bytes, ...verified, ...(image ? { width: image.width, height: image.height, problems: image.problems } : {}),
    source_host: vetted.url.hostname };
}
