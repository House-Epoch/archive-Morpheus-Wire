/**
 * Tiny IndexedDB blob cache for cover-image first-paint.
 *
 * Why
 * ---
 * The gateway sets `Cache-Control: private, max-age=3300` on signed
 * cover URLs (web_gateway.py:4017), which keeps warm sessions fast.
 * But a cold reload (private mode, fresh tab, Railway redeploy) waits
 * on the round-trip: gateway → 307 → Supabase CDN. On a slow uplink
 * the home page renders a wall of shimmering placeholders while
 * covers stream in.
 *
 * This cache stores the decoded response blob keyed by a stable URL
 * (signed-token bits stripped) so that a second cold load — or an
 * offline tab — paints covers from disk in O(1).
 *
 * Footgun avoidance:
 * - Blob URLs minted from cache MUST be revoked or browsers leak
 *   memory; consumers track and revoke on unmount.
 * - Cached blobs go stale if the asset is replaced; default TTL
 *   24 h, falls back to a fresh fetch + cache-write on miss.
 * - IndexedDB is a soft dependency. If unavailable (Safari
 *   private mode, quota errors, schema mismatch) all helpers
 *   degrade to no-op so callers don't have to special-case.
 */

const DB_NAME = 'morpheus.image-cache';
const STORE_NAME = 'covers';
const SCHEMA_VERSION = 1;
const TTL_MS = 24 * 60 * 60 * 1000; // 24 h

interface Entry {
  url: string;        // canonical key (no signed-token query)
  blob: Blob;
  fetchedAt: number;  // epoch ms
  contentType: string;
}

let dbPromise: Promise<IDBDatabase | null> | null = null;

function openDb(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === 'undefined') return Promise.resolve(null);
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve) => {
    let request: IDBOpenDBRequest;
    try {
      request = indexedDB.open(DB_NAME, SCHEMA_VERSION);
    } catch {
      resolve(null);
      return;
    }
    request.onerror = () => resolve(null);
    request.onblocked = () => resolve(null);
    request.onupgradeneeded = (event) => {
      const db = (event.target as IDBOpenDBRequest).result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: 'url' });
      }
    };
    request.onsuccess = () => resolve(request.result);
  });
  return dbPromise;
}

/** Strip volatile query params (signed tokens, expiry, etc.) so the
 *  same logical asset hashes the same regardless of which signing
 *  cycle minted the URL. We keep only origin+pathname. */
function canonicalKey(url: string): string {
  try {
    const parsed = new URL(url, window.location.href);
    return `${parsed.origin}${parsed.pathname}`;
  } catch {
    return url;
  }
}

/** Read an entry. Returns null on miss, expired, or any failure. */
export async function readImageBlob(url: string): Promise<Blob | null> {
  const db = await openDb();
  if (!db) return null;
  const key = canonicalKey(url);
  return new Promise((resolve) => {
    let tx: IDBTransaction;
    try {
      tx = db.transaction(STORE_NAME, 'readonly');
    } catch {
      resolve(null);
      return;
    }
    const store = tx.objectStore(STORE_NAME);
    const req = store.get(key);
    req.onerror = () => resolve(null);
    req.onsuccess = () => {
      const entry = req.result as Entry | undefined;
      if (!entry || !entry.blob) {
        resolve(null);
        return;
      }
      if (Date.now() - entry.fetchedAt > TTL_MS) {
        resolve(null);
        return;
      }
      resolve(entry.blob);
    };
  });
}

/** Write an entry. Errors are swallowed (cache is best-effort). */
export async function writeImageBlob(url: string, blob: Blob): Promise<void> {
  const db = await openDb();
  if (!db) return;
  const key = canonicalKey(url);
  return new Promise((resolve) => {
    let tx: IDBTransaction;
    try {
      tx = db.transaction(STORE_NAME, 'readwrite');
    } catch {
      resolve();
      return;
    }
    const store = tx.objectStore(STORE_NAME);
    const entry: Entry = {
      url: key,
      blob,
      fetchedAt: Date.now(),
      contentType: blob.type || 'image/jpeg',
    };
    const req = store.put(entry);
    req.onerror = () => resolve();
    req.onsuccess = () => resolve();
  });
}

/**
 * Convenience: fetch the URL with the browser's HTTP cache as the
 * first layer; on success, populate the IndexedDB blob cache.
 * Returns the blob URL the caller can drop into <img src>. Caller
 * is responsible for `URL.revokeObjectURL` on unmount.
 */
export async function fetchAndCacheBlob(url: string): Promise<string | null> {
  try {
    const response = await fetch(url, { credentials: 'include' });
    if (!response.ok) return null;
    const blob = await response.blob();
    void writeImageBlob(url, blob);
    return URL.createObjectURL(blob);
  } catch {
    return null;
  }
}

/** Read-then-fetch flow used by MediaImage. Returns a blob URL on
 *  cache hit; otherwise falls back to fetchAndCacheBlob. */
export async function loadImageBlobUrl(url: string): Promise<string | null> {
  const cached = await readImageBlob(url);
  if (cached) {
    try {
      return URL.createObjectURL(cached);
    } catch {
      return null;
    }
  }
  return fetchAndCacheBlob(url);
}
