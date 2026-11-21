import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';
import { validateContract } from '@morpheus/contracts';

export const PRIVATE_BUCKETS = Object.freeze([
  'morpheus-sources',
  'morpheus-assets',
  'morpheus-deliveries',
  'morpheus-shadow',
]);

export const SHADOW_BUCKET = 'morpheus-shadow';
export const MAX_SIGNED_URL_TTL_SECONDS = 3600;

function makeError(code, message, status = 400, extra = {}) {
  const err = new Error(message || code);
  err.code = code;
  err.status = status;
  Object.assign(err, extra);
  return err;
}

export function sha256Hex(bytes) {
  return crypto.createHash('sha256').update(bytes).digest('hex');
}

export function assertValidBucket(bucket, { isShadowMode = false } = {}) {
  if (!PRIVATE_BUCKETS.includes(bucket)) {
    throw makeError('invalid_bucket', `Unknown storage bucket "${bucket}"`, 400);
  }
  if (isShadowMode && bucket !== SHADOW_BUCKET) {
    throw makeError(
      'shadow_bucket_isolation_violation',
      `Shadow/dark-launch artifacts must use "${SHADOW_BUCKET}", got "${bucket}"`,
      403,
    );
  }
  if (!isShadowMode && bucket === SHADOW_BUCKET) {
    throw makeError(
      'shadow_bucket_isolation_violation',
      `Canonical non-shadow operations cannot write to "${SHADOW_BUCKET}"`,
      403,
    );
  }
}

/**
 * Validates and normalizes a storage object path, denying path traversal (`..`),
 * absolute paths, drive letters, backslashes, and null bytes.
 */
export function assertSafeObjectPath(objectPath) {
  if (typeof objectPath !== 'string' || objectPath.length === 0) {
    throw makeError('invalid_object_path', 'objectPath must be a non-empty string', 400);
  }
  if (
    objectPath.includes('\0') ||
    objectPath.includes('\\') ||
    objectPath.startsWith('/') ||
    /^[A-Za-z]:/.test(objectPath)
  ) {
    throw makeError('path_traversal_denied', `Unsafe object path "${objectPath}"`, 400);
  }
  const segments = objectPath.split('/');
  for (const seg of segments) {
    if (!seg || seg === '.' || seg === '..') {
      throw makeError('path_traversal_denied', `Path traversal or empty segment rejected in "${objectPath}"`, 400);
    }
  }
  return segments.join('/');
}

function buildValidatedReceipt({ assetId, projectId, bucket, sha256, byteLength, mimeType, status }) {
  const receipt = {
    contract: 'media.asset_receipt/1',
    assetId,
    projectId,
    bucket,
    sha256,
    byteLength,
    mimeType,
    status,
  };
  const check = validateContract('media.asset_receipt/1', receipt);
  if (!check.valid) {
    throw makeError('invalid_asset_receipt', 'Asset receipt failed contract validation', 500, { errors: check.errors });
  }
  return receipt;
}

/**
 * Local parity filesystem implementation of `AssetStorePort`.
 */
export function createLocalParityFsAssetStore({
  rootDir,
  signingSecret = crypto.randomBytes(32).toString('hex'),
  now = () => Date.now(),
}) {
  if (!rootDir || typeof rootDir !== 'string') {
    throw makeError('root_dir_required', 'rootDir is required for local-parity-fs', 500);
  }
  const absRoot = path.resolve(rootDir);

  async function assertNoSymlinksAndResolve(bucket, safePath) {
    const bucketRoot = path.resolve(absRoot, bucket);
    await fs.mkdir(bucketRoot, { recursive: true });
    const segments = safePath.split('/');
    let cur = bucketRoot;
    for (const seg of segments) {
      cur = path.join(cur, seg);
      try {
        const st = await fs.lstat(cur);
        if (st.isSymbolicLink()) {
          throw makeError('symlink_denied', `Symlink rejected at "${cur}"`, 403);
        }
      } catch (err) {
        if (err?.code === 'ENOENT') continue;
        throw err;
      }
    }
    const resolved = path.resolve(bucketRoot, ...segments);
    if (!resolved.startsWith(bucketRoot + path.sep)) {
      throw makeError('path_traversal_denied', `Resolved path escapes bucket root`, 403);
    }
    return { bucketRoot, filePath: resolved, metaPath: `${resolved}.meta.json` };
  }

  async function readMeta(metaPath) {
    try {
      const raw = await fs.readFile(metaPath, 'utf8');
      return JSON.parse(raw);
    } catch (err) {
      if (err?.code === 'ENOENT') return null;
      throw err;
    }
  }

  return {
    backend: 'local-parity-fs',

    async putObject({
      bucket,
      objectPath,
      bytes,
      mimeType = 'application/octet-stream',
      assetRole = 'DeliveryDerivative',
      expectedSha256 = null,
      isShadowMode = false,
    }) {
      assertValidBucket(bucket, { isShadowMode });
      const safePath = assertSafeObjectPath(objectPath);
      const buf = Buffer.isBuffer(bytes) ? bytes : Buffer.from(bytes);
      if (buf.length < 1) {
        throw makeError('empty_asset_bytes', 'Asset payload cannot be empty', 400);
      }
      const actualSha = sha256Hex(buf);
      if (expectedSha256 && actualSha !== expectedSha256) {
        throw makeError('sha256_mismatch', `Expected sha256 ${expectedSha256}, got ${actualSha}`, 422, {
          expectedSha256,
          actualSha256: actualSha,
        });
      }

      const { filePath, metaPath } = await assertNoSymlinksAndResolve(bucket, safePath);
      const existingMeta = await readMeta(metaPath);
      if (existingMeta?.assetRole === 'CleanOriginal') {
        throw makeError(
          'clean_original_immutable',
          `CleanOriginal object "${bucket}/${safePath}" is immutable and cannot be overwritten`,
          409,
        );
      }

      await fs.mkdir(path.dirname(filePath), { recursive: true });
      const tmpPath = `${filePath}.${crypto.randomUUID()}.tmp`;
      await fs.writeFile(tmpPath, buf);
      await fs.rename(tmpPath, filePath);
      await fs.writeFile(metaPath, JSON.stringify({
        bucket,
        objectPath: safePath,
        mimeType,
        assetRole,
        sha256: actualSha,
        byteLength: buf.length,
        createdAt: new Date(now()).toISOString(),
      }));

      return { bucket, objectPath: safePath, sha256: actualSha, byteLength: buf.length, mimeType, assetRole };
    },

    async getObject({ bucket, objectPath, isShadowMode = false }) {
      assertValidBucket(bucket, { isShadowMode });
      const safePath = assertSafeObjectPath(objectPath);
      const { filePath, metaPath } = await assertNoSymlinksAndResolve(bucket, safePath);
      try {
        const bytes = await fs.readFile(filePath);
        const meta = await readMeta(metaPath);
        return {
          bytes,
          sha256: sha256Hex(bytes),
          byteLength: bytes.length,
          mimeType: meta?.mimeType ?? 'application/octet-stream',
          assetRole: meta?.assetRole ?? null,
        };
      } catch (err) {
        if (err?.code === 'ENOENT') return null;
        throw err;
      }
    },

    async createSignedUrl({ bucket, objectPath, expiresInSeconds = 300, isShadowMode = false }) {
      assertValidBucket(bucket, { isShadowMode });
      const safePath = assertSafeObjectPath(objectPath);
      if (!Number.isFinite(expiresInSeconds) || expiresInSeconds <= 0 || expiresInSeconds > MAX_SIGNED_URL_TTL_SECONDS) {
        throw makeError('invalid_signed_url_ttl', `expiresInSeconds must be between 1 and ${MAX_SIGNED_URL_TTL_SECONDS}`, 400);
      }
      const { filePath } = await assertNoSymlinksAndResolve(bucket, safePath);
      try {
        await fs.access(filePath);
      } catch {
        throw makeError('asset_object_missing', `Object "${bucket}/${safePath}" does not exist`, 404);
      }

      const expMs = now() + Math.floor(expiresInSeconds * 1000);
      const payload = `${bucket}/${safePath}:${expMs}`;
      const sig = crypto.createHmac('sha256', signingSecret).update(payload).digest('hex');
      const url = `local-asset://signed/${bucket}/${safePath}?exp=${expMs}&sig=${sig}`;
      return { signedUrl: url, expiresAt: new Date(expMs).toISOString() };
    },

    async fetchSignedObject(signedUrl) {
      let parsed;
      try {
        parsed = new URL(signedUrl);
      } catch {
        throw makeError('signed_url_invalid', 'Malformed signed URL', 400);
      }
      if (parsed.protocol !== 'local-asset:' || parsed.hostname !== 'signed') {
        throw makeError('signed_url_invalid', 'Unsupported signed URL scheme', 400);
      }
      const rawPath = parsed.pathname.replace(/^\/+/, '');
      const slashIdx = rawPath.indexOf('/');
      if (slashIdx <= 0) {
        throw makeError('signed_url_invalid', 'Missing bucket/objectPath in signed URL', 400);
      }
      const bucket = rawPath.slice(0, slashIdx);
      const objectPath = decodeURIComponent(rawPath.slice(slashIdx + 1));
      const expMs = Number(parsed.searchParams.get('exp'));
      const sig = parsed.searchParams.get('sig');
      if (!Number.isFinite(expMs) || !sig) {
        throw makeError('signed_url_invalid', 'Missing expiry or signature', 403);
      }
      const safePath = assertSafeObjectPath(objectPath);
      const expectedSig = crypto
        .createHmac('sha256', signingSecret)
        .update(`${bucket}/${safePath}:${expMs}`)
        .digest('hex');
      if (!crypto.timingSafeEqual(Buffer.from(sig, 'utf8'), Buffer.from(expectedSig, 'utf8'))) {
        throw makeError('signed_url_invalid', 'Invalid signed URL signature', 403);
      }
      if (now() >= expMs) {
        throw makeError('signed_url_expired', 'Signed URL has expired', 403);
      }
      const obj = await this.getObject({ bucket, objectPath: safePath, isShadowMode: bucket === SHADOW_BUCKET });
      if (!obj) {
        throw makeError('asset_object_missing', 'Signed target object missing', 404);
      }
      return obj;
    },

    async verifyAndLink({
      assetId,
      projectId,
      bucket,
      objectPath,
      expectedSha256,
      mimeType = 'application/octet-stream',
      isShadowMode = false,
    }) {
      assertValidBucket(bucket, { isShadowMode });
      const safePath = assertSafeObjectPath(objectPath);
      const obj = await this.getObject({ bucket, objectPath: safePath, isShadowMode });
      if (!obj) {
        throw makeError('asset_object_missing', `Cannot link missing object "${bucket}/${safePath}"`, 404);
      }
      if (obj.sha256 !== expectedSha256) {
        const quarantined = buildValidatedReceipt({
          assetId,
          projectId,
          bucket,
          sha256: obj.sha256,
          byteLength: obj.byteLength,
          mimeType,
          status: 'quarantined',
        });
        throw makeError('sha256_mismatch', `SHA-256 verification failed before link`, 422, { receipt: quarantined });
      }
      return buildValidatedReceipt({
        assetId,
        projectId,
        bucket,
        sha256: obj.sha256,
        byteLength: obj.byteLength,
        mimeType: mimeType || obj.mimeType,
        status: 'linked',
      });
    },

    async adoptOrphanIntent({
      assetId,
      projectId,
      bucket,
      objectPath,
      expectedSha256,
      mimeType = 'application/octet-stream',
      isShadowMode = false,
    }) {
      const receipt = await this.verifyAndLink({
        assetId,
        projectId,
        bucket,
        objectPath,
        expectedSha256,
        mimeType,
        isShadowMode,
      });
      return { adopted: true, receipt };
    },
  };
}

/**
 * Supabase Storage REST API implementation of `AssetStorePort`
 * targeting the 4 private buckets (`morpheus-sources`, `morpheus-assets`, `morpheus-deliveries`, `morpheus-shadow`).
 */
export function createSupabaseStorageAssetStore({
  supabaseUrl,
  serviceKey,
  fetchImpl = globalThis.fetch,
}) {
  if (!supabaseUrl || !serviceKey) {
    throw makeError('supabase_storage_config_missing', 'supabaseUrl and serviceKey are required', 500);
  }
  const baseUrl = supabaseUrl.replace(/\/+$/, '');
  const cleanOriginalIndex = new Set();

  function encodePath(safePath) {
    return safePath.split('/').map(encodeURIComponent).join('/');
  }

  async function storageFetch(relPath, init = {}) {
    const res = await fetchImpl(`${baseUrl}/storage/v1${relPath}`, {
      ...init,
      redirect: 'error',
      headers: {
        apikey: serviceKey,
        Authorization: `Bearer ${serviceKey}`,
        ...(init.headers ?? {}),
      },
    });
    return res;
  }

  return {
    backend: 'local-parity-storage',

    async putObject({
      bucket,
      objectPath,
      bytes,
      mimeType = 'application/octet-stream',
      assetRole = 'DeliveryDerivative',
      expectedSha256 = null,
      isShadowMode = false,
    }) {
      assertValidBucket(bucket, { isShadowMode });
      const safePath = assertSafeObjectPath(objectPath);
      const buf = Buffer.isBuffer(bytes) ? bytes : Buffer.from(bytes);
      if (buf.length < 1) {
        throw makeError('empty_asset_bytes', 'Asset payload cannot be empty', 400);
      }
      const actualSha = sha256Hex(buf);
      if (expectedSha256 && actualSha !== expectedSha256) {
        throw makeError('sha256_mismatch', `Expected sha256 ${expectedSha256}, got ${actualSha}`, 422);
      }

      const key = `${bucket}/${safePath}`;
      if (assetRole === 'CleanOriginal') {
        if (cleanOriginalIndex.has(key)) {
          throw makeError('clean_original_immutable', `CleanOriginal "${key}" is immutable`, 409);
        }
        const head = await storageFetch(`/object/info/authenticated/${bucket}/${encodePath(safePath)}`);
        if (head.ok) {
          cleanOriginalIndex.add(key);
          throw makeError('clean_original_immutable', `CleanOriginal "${key}" already exists and is immutable`, 409);
        }
      }

      const res = await storageFetch(`/object/${bucket}/${encodePath(safePath)}`, {
        method: 'POST',
        headers: {
          'Content-Type': mimeType,
          'x-upsert': assetRole === 'CleanOriginal' ? 'false' : 'true',
        },
        body: buf,
      });
      if (!res.ok) {
        const text = await res.text().catch(() => '');
        if (assetRole === 'CleanOriginal' && res.status === 409) {
          cleanOriginalIndex.add(key);
          throw makeError('clean_original_immutable', `CleanOriginal "${key}" is immutable`, 409);
        }
        throw makeError('storage_upload_failed', `Storage upload failed (${res.status}): ${text}`, 502);
      }
      if (assetRole === 'CleanOriginal') {
        cleanOriginalIndex.add(key);
      }

      return { bucket, objectPath: safePath, sha256: actualSha, byteLength: buf.length, mimeType, assetRole };
    },

    async getObject({ bucket, objectPath, isShadowMode = false }) {
      assertValidBucket(bucket, { isShadowMode });
      const safePath = assertSafeObjectPath(objectPath);
      const res = await storageFetch(`/object/${bucket}/${encodePath(safePath)}`, { method: 'GET' });
      if (res.status === 404 || res.status === 400) {
        const txt = await res.text().catch(() => '');
        if (res.status === 404 || txt.includes('not_found') || txt.includes('Object not found')) return null;
      }
      if (!res.ok) {
        throw makeError('storage_read_failed', `Storage read failed (${res.status})`, 502);
      }
      const bytes = Buffer.from(await res.arrayBuffer());
      const mimeType = String(res.headers.get('content-type') || 'application/octet-stream').split(';')[0].trim();
      return {
        bytes,
        sha256: sha256Hex(bytes),
        byteLength: bytes.length,
        mimeType,
        assetRole: null,
      };
    },

    async createSignedUrl({ bucket, objectPath, expiresInSeconds = 300, isShadowMode = false }) {
      assertValidBucket(bucket, { isShadowMode });
      const safePath = assertSafeObjectPath(objectPath);
      if (!Number.isFinite(expiresInSeconds) || expiresInSeconds <= 0 || expiresInSeconds > MAX_SIGNED_URL_TTL_SECONDS) {
        throw makeError('invalid_signed_url_ttl', `expiresInSeconds must be between 1 and ${MAX_SIGNED_URL_TTL_SECONDS}`, 400);
      }
      const res = await storageFetch(`/object/sign/${bucket}/${encodePath(safePath)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ expiresIn: Math.floor(expiresInSeconds) }),
      });
      if (!res.ok) {
        const text = await res.text().catch(() => '');
        throw makeError('signed_url_create_failed', `Signed URL creation failed (${res.status}): ${text}`, res.status === 404 ? 404 : 502);
      }
      const data = await res.json();
      const relSigned = data.signedURL ?? data.signedUrl;
      if (!relSigned) {
        throw makeError('signed_url_create_failed', 'Storage did not return signedURL', 502);
      }
      const signedUrl = relSigned.startsWith('http')
        ? relSigned
        : `${baseUrl}/storage/v1${relSigned.startsWith('/') ? '' : '/'}${relSigned}`;
      return {
        signedUrl,
        expiresAt: new Date(Date.now() + Math.floor(expiresInSeconds) * 1000).toISOString(),
      };
    },

    async fetchSignedObject(signedUrl) {
      const res = await fetchImpl(signedUrl, { method: 'GET', redirect: 'error' });
      if (!res.ok) {
        if (res.status === 400 || res.status === 401 || res.status === 403) {
          throw makeError('signed_url_expired', `Signed URL denied (${res.status})`, 403);
        }
        throw makeError('storage_read_failed', `Signed fetch failed (${res.status})`, 502);
      }
      const bytes = Buffer.from(await res.arrayBuffer());
      const mimeType = String(res.headers.get('content-type') || 'application/octet-stream').split(';')[0].trim();
      return {
        bytes,
        sha256: sha256Hex(bytes),
        byteLength: bytes.length,
        mimeType,
        assetRole: null,
      };
    },

    async verifyAndLink({
      assetId,
      projectId,
      bucket,
      objectPath,
      expectedSha256,
      mimeType = 'application/octet-stream',
      isShadowMode = false,
    }) {
      assertValidBucket(bucket, { isShadowMode });
      const safePath = assertSafeObjectPath(objectPath);
      const obj = await this.getObject({ bucket, objectPath: safePath, isShadowMode });
      if (!obj) {
        throw makeError('asset_object_missing', `Cannot link missing object "${bucket}/${safePath}"`, 404);
      }
      if (obj.sha256 !== expectedSha256) {
        const quarantined = buildValidatedReceipt({
          assetId,
          projectId,
          bucket,
          sha256: obj.sha256,
          byteLength: obj.byteLength,
          mimeType,
          status: 'quarantined',
        });
        throw makeError('sha256_mismatch', `SHA-256 verification failed before link`, 422, { receipt: quarantined });
      }
      return buildValidatedReceipt({
        assetId,
        projectId,
        bucket,
        sha256: obj.sha256,
        byteLength: obj.byteLength,
        mimeType: mimeType || obj.mimeType,
        status: 'linked',
      });
    },

    async adoptOrphanIntent({
      assetId,
      projectId,
      bucket,
      objectPath,
      expectedSha256,
      mimeType = 'application/octet-stream',
      isShadowMode = false,
    }) {
      const receipt = await this.verifyAndLink({
        assetId,
        projectId,
        bucket,
        objectPath,
        expectedSha256,
        mimeType,
        isShadowMode,
      });
      return { adopted: true, receipt };
    },
  };
}

/**
 * Factory selecting `local-parity-fs` or `local-parity-storage` behind one `AssetStorePort`.
 */
export function createAssetStore(options) {
  if (!options || options.backend === 'local-parity-fs') {
    return createLocalParityFsAssetStore(options);
  }
  if (options.backend === 'local-parity-storage') {
    return createSupabaseStorageAssetStore(options);
  }
  throw makeError('unsupported_asset_store_backend', `Unknown backend "${options.backend}"`, 400);
}
