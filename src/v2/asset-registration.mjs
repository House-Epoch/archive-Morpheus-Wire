import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { probeMediaFile } from './assembly/comic-flipbook.mjs';
import { ALLOWED_ASSET_ROLES } from './media-store.mjs';
import { assertValidBucket } from './asset-store.mjs';

const fail = (code, status = 422) => Object.assign(new Error(code), { code, status });
const hash = (bytes) => crypto.createHash('sha256').update(bytes).digest('hex');
const UUID = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i;

function requireContext(ctx) {
  if (!UUID.test(ctx?.ownerAuthId ?? '') || !/^[A-Za-z0-9_.-]+$/.test(ctx?.projectId ?? '')) {
    throw fail('invalid_media_owner_context', 401);
  }
}

function dto(row) {
  return {
    assetId: row.asset_id,
    sha256: row.sha256,
    byteSize: Number(row.byte_size),
    mimeType: row.mime_type,
    assetRole: row.asset_role,
    bucketId: row.bucket_id,
    objectPath: row.object_path,
    metadata: row.metadata ?? {},
  };
}

/**
 * The media owner registers bytes produced elsewhere without generating media.
 * The caller supplies the authenticated owner context; this port never creates
 * project membership, a writer epoch, or a provider permission. A preflight
 * fence check precedes staging; registerAsset repeats it atomically at commit.
 * Staged bytes are immutable and do not become authoritative until registered.
 */
export function createAssetRegistrationPort({ mediaStore, assetStore, probeMedia = probeMediaFile } = {}) {
  if (!mediaStore?.assertWriteContext || !mediaStore?.registerAsset || !mediaStore?.getAsset
      || !assetStore?.putObject || !assetStore?.getObject) {
    throw fail('media_asset_ports_required', 500);
  }
  const port = {
    async register(ctx, params) {
      requireContext(ctx);
      const { requestId, assetId, assetRole = 'SpatialCapture', bucketId = 'morpheus-assets',
        mimeType, expectedSha256 = null, exifNormalized = false, width = null, height = null,
        durationSeconds = null, audioBinding = null } = params ?? {};
      if (!requestId || !assetId || typeof mimeType !== 'string' || !mimeType.trim()) throw fail('asset_registration_fields_required');
      if (!ALLOWED_ASSET_ROLES.includes(assetRole)) throw fail('invalid_asset_role');
      assertValidBucket(bucketId);
      if (audioBinding && (typeof audioBinding.sourceId !== 'string' || !audioBinding.sourceId
          || !/^tp_[0-9]{4,}$/.test(audioBinding.tpId ?? '')
          || !['supplied_audio', 'audio_first_tts'].includes(audioBinding.anchorMode)
          || audioBinding.tpRevision !== undefined && !Number.isSafeInteger(audioBinding.tpRevision)
          || audioBinding.sourceAssetId !== undefined && (typeof audioBinding.sourceAssetId!=='string'||!audioBinding.sourceAssetId||! /^[a-f0-9]{64}$/.test(audioBinding.sourceAssetSha256??'')))) throw fail('invalid_audio_binding');
      const metadata = audioBinding ? { audioBinding: {
        sourceId: audioBinding.sourceId, tpId: audioBinding.tpId, anchorMode: audioBinding.anchorMode,
        ...(audioBinding.tpRevision !== undefined ? { tpRevision: audioBinding.tpRevision } : {}),
        ...(audioBinding.sourceAssetId ? { sourceAssetId:audioBinding.sourceAssetId,sourceAssetSha256:audioBinding.sourceAssetSha256 } : {}),
      } } : {};
      const bytes = Buffer.from(params.bytes ?? []);
      if (!bytes.length) throw fail('empty_asset_bytes');
      const sha256 = hash(bytes);
      if (expectedSha256 && expectedSha256 !== sha256) throw fail('sha256_mismatch');
      await mediaStore.assertWriteContext(ctx);
      const objectPath = `${ctx.ownerAuthId}/${ctx.projectId}/${assetRole}/${sha256}`;
      const existing = await assetStore.getObject({ bucket: bucketId, objectPath });
      if (existing && (existing.sha256 !== sha256 || hash(existing.bytes) !== sha256)) throw fail('stored_asset_digest_mismatch');
      if (!existing) await assetStore.putObject({ bucket: bucketId, objectPath, bytes, mimeType,
        assetRole: 'CleanOriginal', expectedSha256: sha256 });
      // If this commit fails, staged bytes remain unlinked. A media-owned
      // orphan collector may reclaim them; never delete a shared hash here.
      const result = await mediaStore.registerAsset(ctx, { requestId, assetId, assetRole,
        bucketId, objectPath, sha256, mimeType, byteSize: bytes.length,
        exifNormalized, width, height, durationSeconds, metadata });
      const row = result?.asset_id ? result : result?.result;
      if (!row?.asset_id) throw fail('asset_registration_receipt_incomplete', 500);
      return dto(row);
    },

    async read(ctx, assetId) {
      requireContext(ctx);
      const row = await mediaStore.getAsset(ctx, assetId);
      if (!row) throw fail('media_asset_not_found', 404);
      const object = await assetStore.getObject({ bucket: row.bucket_id, objectPath: row.object_path });
      if (!object?.bytes || hash(object.bytes) !== row.sha256 || object.bytes.length !== Number(row.byte_size)) {
        throw fail('stored_asset_digest_mismatch');
      }
      return { ...dto(row), bytes: object.bytes };
    },

    async readMediaMetadata(ctx, { assetId, expectedSha256 } = {}) {
      const asset = await port.read(ctx, assetId);
      if (expectedSha256 && expectedSha256 !== asset.sha256) throw fail('media_asset_digest_mismatch');
      const workspace = await fs.mkdtemp(path.join(os.tmpdir(), 'morpheus-audio-probe-'));
      try {
        const filename = path.join(workspace, 'input.media');
        await fs.writeFile(filename, asset.bytes);
        const metadata = await probeMedia(filename);
        return { assetId, sha256: asset.sha256, metadata, mimeType: asset.mimeType, byteSize: asset.byteSize };
      } finally {
        const relative = path.relative(path.resolve(os.tmpdir()), path.resolve(workspace));
        if (!relative || relative.startsWith('..') || path.isAbsolute(relative)) throw fail('unsafe_temporary_cleanup', 500);
        await fs.rm(workspace, { recursive: true, force: true });
      }
    },

    async readAudioMeasurement(ctx, { assetId, expectedSha256 } = {}) {
        let observed;
        try { observed = await port.readMediaMetadata(ctx, { assetId, expectedSha256 }); }
        catch (error) {
          if (error.code === 'media_asset_digest_mismatch') throw fail('audio_asset_digest_mismatch');
          throw error;
        }
        if (!observed.mimeType.startsWith('audio/')) throw fail('audio_asset_required');
        const { metadata } = observed;
        const stream = metadata?.streams?.find((item) => item.codec_type === 'audio');
        const durationSeconds = Number(stream?.duration ?? metadata?.format?.duration);
        const sampleRate = Number(stream?.sample_rate);
        if (!stream || !Number.isFinite(durationSeconds) || durationSeconds <= 0
            || !Number.isSafeInteger(sampleRate) || sampleRate <= 0) throw fail('audio_measurement_unavailable');
        const samples = durationSeconds * sampleRate;
        const sampleCount = Math.abs(samples - Math.round(samples)) < 1e-5 && Number.isSafeInteger(Math.round(samples))
          ? Math.round(samples) : null;
        return { assetId, sha256: observed.sha256, revision: observed.sha256, byteSize: observed.byteSize,
          mimeType: observed.mimeType, durationSeconds, sampleRate,
          channels: Number.isSafeInteger(Number(stream.channels)) && Number(stream.channels) > 0 ? Number(stream.channels) : null,
          sampleCount, measurementKind: 'container_probe', evidenceScope: 'local_file' };
    },

    async readAudioObservation(ctx, { assetId, sourceId, tpId, anchorMode } = {}) {
      const asset = await port.read(ctx, assetId);
      const binding = asset.metadata.audioBinding;
      if (!binding || binding.sourceId !== sourceId || binding.tpId !== tpId || binding.anchorMode !== anchorMode) {
        throw fail('audio_time_point_binding_mismatch');
      }
      const measured = await port.readAudioMeasurement(ctx, { assetId, expectedSha256: asset.sha256 });
      return { assetId, revision: measured.revision, startSeconds: 0, endSeconds: measured.durationSeconds };
    },
  };
  return port;
}
