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
const SCHEMA_VERSION = 2;
const TTL_MS = 24 * 60 * 60 * 1000; // 24 h
// LRU cap: keep at most this many cover entries; on a write that
// would exceed the cap, evict oldest-by-fetchedAt until we're back
// under. 100 covers ≈ a heavy operator session; bigger would risk
// quota exceeded in browsers with stingy IDB allowances (Safari).
const MAX_ENTRIES = 100;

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
        const store = db.createObjectStore(STORE_NAME, { keyPath: 'url' });
        store.createIndex('fetchedAt', 'fetchedAt', { unique: false });
      } else {
        const tx = (event.target as IDBOpenDBRequest).transaction;
        if (tx) {
          const store = tx.objectStore(STORE_NAME);
          if (!store.indexNames.contains('fetchedAt')) {
            store.createIndex('fetchedAt', 'fetchedAt', { unique: false });
          }
        }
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
    // A transaction can abort without the request handlers ever firing
    // (version change from another tab, disk pressure) — without these the
    // promise never settles and the caller's await leaks forever.
    tx.onabort = () => resolve(null);
    tx.onerror = () => resolve(null);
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
    // Same abort guard as readImageBlob — a quota-aborted write must not
    // leave the returned promise pending forever.
    tx.onabort = () => resolve();
    tx.onerror = () => resolve();
    const store = tx.objectStore(STORE_NAME);
    const entry: Entry = {
      url: key,
      blob,
      fetchedAt: Date.now(),
      contentType: blob.type || 'image/jpeg',
    };
    const req = store.put(entry);
    req.onerror = () => resolve();
    req.onsuccess = () => {
      // Best-effort prune of oldest entries when over cap. Runs in
      // the same transaction so the write + prune commits atomically;
      // if the cursor walk fails, the put still landed.
      try {
        const countReq = store.count();
        countReq.onsuccess = () => {
          const count = countReq.result;
          if (count <= MAX_ENTRIES) {
            resolve();
            return;
          }
          const overflow = count - MAX_ENTRIES;
          // Walk fetchedAt ASC, delete the first `overflow` entries.
          let pruned = 0;
          const idx = store.index('fetchedAt');
          const cursorReq = idx.openCursor(null, 'next');
          cursorReq.onsuccess = () => {
            const cursor = cursorReq.result;
            if (!cursor || pruned >= overflow) {
              resolve();
              return;
            }
            cursor.delete();
            pruned += 1;
            cursor.continue();
          };
          cursorReq.onerror = () => resolve();
        };
        countReq.onerror = () => resolve();
      } catch {
        resolve();
      }
    };
  });
}

/**
 * Convenience: fetch the URL with the browser's HTTP cache as the
 * first layer; on success, populate the IndexedDB blob cache.
 * Returns the blob URL the caller can drop into <img src>. Caller
 * is responsible for `URL.revokeObjectURL` on unmount.
 *
 * NOTE: do NOT pass `credentials: 'include'`. Supabase Storage signed
 * URLs carry their auth in the query token, not cookies, and the
 * Storage CDN serves `Access-Control-Allow-Origin: *` which is
 * incompatible with a credentialed fetch (CORS rule:
 * `Allow-Credentials: true` cannot coexist with `*`). A credentialed
 * fetch makes every cover preload fail with `net::ERR_FAILED` and
 * pollutes the console — observed live as the regression that broke
 * the audit pass against app.morpheuswire.io.
 */
export async function fetchAndCacheBlob(url: string): Promise<string | null> {
  try {
    const response = await fetch(url);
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
