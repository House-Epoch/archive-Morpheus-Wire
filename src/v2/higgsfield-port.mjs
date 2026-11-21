import crypto from 'node:crypto';
import {
  ALLOWED_MODEL_IDS,
  canonicalizeJcs,
  ModelRegistry,
  RETIRED_PROVIDERS,
  scanForForbiddenByoOrWalletFields,
  validateModelSelection,
} from '@morpheus/contracts';
import { withProviderSession } from '../core/execution/provider-session.js';
import { payloadOf } from '../core/execution/provider-io.js';

export const HIGGSFIELD_ENDPOINTS = Object.freeze({
  nano_banana_2_1: 'google/nano-banana-2.1',
  seedance_2_5: 'bytedance/seedance-2.5/reference-to-video',
  seedance_2_5_text_to_video: 'bytedance/seedance-2.5/text-to-video',
  text2speech_v2: 'elevenlabs/text2speech-v2',
});

const SEEDANCE_REST_RESOLUTIONS = new Set(['480p', '720p', '1080p']);
const SEEDANCE_REST_ASPECTS = new Set(['16:9', '4:3', '1:1', '3:4', '9:16', '21:9']);
const SEEDANCE_REST_BITRATES = new Set(['standard', 'high']);
const TERMINAL_STATUSES = new Set(['completed', 'failed', 'nsfw', 'canceled', 'cancelled']);
const CONNECTOR_UPLOAD_EXTENSIONS = Object.freeze({
  'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp',
  'video/mp4': 'mp4', 'video/quicktime': 'mov', 'video/webm': 'webm',
  'audio/wav': 'wav', 'audio/x-wav': 'wav', 'audio/mpeg': 'mp3',
  'audio/mp4': 'm4a', 'audio/flac': 'flac', 'audio/ogg': 'ogg', 'audio/aac': 'aac',
});

function makeError(code, message, status = 400, detail = undefined) {
  const err = new Error(message || code);
  err.code = code;
  err.status = status;
  if (detail !== undefined) err.detail = detail;
  return err;
}

function sanitizeLogPayload(obj) {
  const safety = scanForForbiddenByoOrWalletFields(obj);
  if (!safety.valid) {
    throw makeError('secret_or_wallet_leak_blocked', 'Refused to emit payload containing secret or wallet field', 500);
  }
  return obj;
}

function sanitizeRelativeEndpoint(endpoint) {
  const clean = String(endpoint ?? '').trim().replace(/^\/+/, '');
  if (!clean || clean.includes('..') || clean.includes('://') || /[\s?#]/.test(clean)) {
    throw makeError('invalid_endpoint', `Invalid Higgsfield endpoint "${endpoint}"`, 400);
  }
  return clean;
}

function isHttpOrHttpsUrl(value) {
  try {
    const parsed = new URL(String(value));
    return parsed.protocol === 'https:' || parsed.protocol === 'http:';
  } catch {
    return false;
  }
}

function bindReferences(payload, { kind, connector }) {
  const list = [];
  const shape = [
    ['image_references', 'image_urls', kind === 'image' ? 14 : 30],
    ['video_references', 'video_urls', kind === 'image' ? 1 : 10],
    ['audio_references', 'audio_urls', kind === 'image' ? 0 : 10],
  ];
  for (const [role, restField, max] of shape) {
    if (payload[role] !== undefined && payload[restField] !== undefined) {
      throw makeError('ambiguous_media_references', `Specify only one field for ${role}`);
    }
    const values = payload[role] ?? payload[restField] ?? [];
    if (!Array.isArray(values) || values.length > max) {
      throw makeError('unsupported_media_reference_count', `${role} accepts at most ${max} references`);
    }
    for (const value of values) {
      const valid = typeof value === 'string' && (connector
        ? /^[A-Za-z0-9_.:-]{1,128}$/.test(value)
        : isHttpOrHttpsUrl(value));
      if (!valid) {
        throw makeError('unresolved_media_reference', `Stage every ${role} asset before submission`);
      }
      list.push({ role, restField, value });
    }
  }
  return list;
}

function requireText(value, code) {
  if (typeof value !== 'string' || !value.trim()) {
    throw makeError(code, 'A non-empty string is required');
  }
  return value;
}

function buildSubmitBody({ modelId, kind, payload = {}, byoProvider }) {
  const connector = byoProvider === 'higgsfield_connector';
  if (kind === 'tts') {
    const prompt = requireText(payload.prompt ?? payload.text, 'tts_text_required');
    const voiceType = payload.voice_type;
    if (!['preset', 'element'].includes(voiceType) || !payload.voice_id || payload.voice_id === 'default') {
      throw makeError('voice_selection_required', 'Choose a Higgsfield voice ID and type before generating');
    }
    return {
      model: modelId,
      prompt,
      variant: payload.variant ?? 'elevenlabs',
      voice_type: voiceType,
      voice_id: payload.voice_id,
      ...(payload.speed !== undefined ? { speed: Number(payload.speed) } : {}),
    };
  }

  const prompt = requireText(payload.prompt, 'prompt_required');
  const refs = bindReferences(payload, { kind, connector });
  // The public MCP surface uses canonical media roles; REST field names stay internal.
  const medias = refs.map(({ role, value }) => ({ role: role.replace('_references', ''), value }));
  if (kind === 'image') {
    const resolution = String(payload.resolution ?? '4k').toLowerCase();
    if (resolution !== '4k') {
      throw makeError('invalid_image_resolution', 'Nano Banana 2.1 images require 4K');
    }
    return {
      model: modelId,
      prompt,
      aspect_ratio: payload.aspect_ratio ?? '16:9',
      resolution,
      thinking_level: payload.thinking_level ?? 'high',
      ...(medias.length ? { medias } : {}),
    };
  }

  const duration = payload.duration ?? 5;
  if (!Number.isInteger(duration) || duration < 4 || duration > 30) {
    throw makeError('invalid_duration', 'Seedance 2.5 requires an approved whole-second duration in 4..30');
  }
  const resolution = String(payload.resolution ?? '720p').toLowerCase();
  if (!SEEDANCE_REST_RESOLUTIONS.has(resolution) && !(connector && resolution === '4k')) {
    throw makeError('invalid_resolution', 'Requested resolution is unavailable on the selected Higgsfield route');
  }
  const aspectRatio = payload.aspect_ratio ?? '16:9';
  if (!SEEDANCE_REST_ASPECTS.has(aspectRatio) && !(connector && aspectRatio === 'auto')) {
    throw makeError('invalid_aspect_ratio', 'Requested aspect is unavailable on the selected Higgsfield route');
  }
  const bitrateMode = payload.bitrate_mode ?? 'standard';
  if (!SEEDANCE_REST_BITRATES.has(bitrateMode)) {
    throw makeError('invalid_bitrate_mode', 'Seedance 2.5 bitrate must be standard or high');
  }

  const core = {
    prompt,
    duration,
    resolution,
    aspect_ratio: aspectRatio,
    bitrate_mode: bitrateMode,
    generate_audio: payload.mutedClip ? false : (payload.generate_audio ?? true),
  };
  if (connector) {
    return {
      ...core,
      model: modelId,
      mode: medias.length ? 'omni_reference' : 't2v',
      ...(medias.length ? { medias } : {}),
    };
  }
  const urls = {};
  for (const { restField, value } of refs) (urls[restField] ??= []).push(value);
  return { ...core, ...urls };
}

const RECEIPT_FIELDS = ['model', 'prompt', 'resolution', 'duration', 'aspect_ratio', 'medias', 'mode', 'generate_audio', 'voice_id', 'voice_type', 'variant'];

function reportedRequestChanged(job, adjustments, request) {
  if (job.model && job.model !== request.model) return true;
  if (adjustments && RECEIPT_FIELDS.some((field) => Object.hasOwn(adjustments, field))) return true;
  const params = job.params ?? {};
  return RECEIPT_FIELDS.filter((field) => field !== 'model').some((field) => {
    if (params[field] === undefined || params[field] === null || request[field] === undefined) return false;
    if (field === 'resolution') return String(params[field]).toLowerCase() !== request[field];
    return canonicalizeJcs(params[field]) !== canonicalizeJcs(request[field]);
  });
}

/**
 * 100% BYO Higgsfield-only `MediaProviderPort` adapter.
 * Zero Replicate fallback; zero Morpheus Wallet billing.
 *
 * @param {{
 *   resolveCredential: (ctx: { ownerAuthId: string, provider: 'higgsfield_api_key' | 'higgsfield_connector' }, fn: Function) => Promise<unknown>,
 *   fetchImpl?: typeof fetch,
 *   apiBaseUrl?: string,
 *   connectorMcpUrl?: string,
 *   timeoutMs?: number,
 *   log?: (ev: Record<string, unknown>) => void,
 * }} options
 */
export function createHiggsfieldProviderPort({
  resolveCredential,
  fetchImpl = globalThis.fetch,
  apiBaseUrl = 'https://api.higgsfield.ai',
  connectorMcpUrl = 'https://mcp.higgsfield.ai/mcp',
  timeoutMs = 30_000,
  log = () => {},
  runProviderEffect = null,
} = {}) {
  if (typeof resolveCredential !== 'function') {
    throw makeError('credential_resolver_required', 'BYO resolveCredential adapter function is required', 500);
  }

  const normalizedApiBase = apiBaseUrl.replace(/\/+$/, '');
  const connectorTarget = new URL(connectorMcpUrl);
  if (connectorTarget.username || connectorTarget.password || connectorTarget.search || connectorTarget.hash
      || connectorTarget.protocol !== 'https:' && !(connectorTarget.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(connectorTarget.hostname))) {
    throw makeError('invalid_connector_endpoint', 'Connector endpoint requires HTTPS without embedded credentials', 400);
  }

  async function putUpload({ url, bytes, contentType, headers = {} }) {
    const safeHeaders = Object.fromEntries(
      Object.entries(headers).filter(([name, value]) => typeof value === 'string' && !/^(authorization|cookie|proxy-authorization)$/i.test(name)),
    );
    const response = await fetchImpl(url, {
      method: 'PUT',
      redirect: 'error',
      signal: AbortSignal.timeout(Math.max(timeoutMs, 60_000)),
      headers: { 'Content-Type': contentType, ...safeHeaders },
      body: bytes,
    });
    await response.body?.cancel?.();
    if (!response.ok) {
      throw makeError('upload_failed', `Presigned upload PUT failed (${response.status})`, 502);
    }
  }

  function assertConnectorUploadOk(response, code) {
    if (response.status === 401 || response.status === 403) {
      throw makeError('byo_provider_auth_failed', 'Higgsfield connector authorization failed', response.status);
    }
    if (!response.ok) throw makeError(code, 'Higgsfield connector could not stage the reference', 502);
  }

  function validateRequest(req) {
    if (!req || typeof req !== 'object') {
      return { valid: false, code: 'invalid_request', detail: 'Request must be an object' };
    }
    const provider = String(req.provider ?? 'higgsfield').toLowerCase();
    if (RETIRED_PROVIDERS.includes(provider)) {
      return {
        valid: false,
        code: 'retired_provider_replicate',
        detail: `Provider "${provider}" is retired; Higgsfield is the sole provider`,
      };
    }
    const sel = validateModelSelection({
      provider,
      modelId: req.modelId,
      kind: req.kind,
    });
    if (!sel.valid) return sel;

    const safety = scanForForbiddenByoOrWalletFields(req);
    if (!safety.valid) {
      return {
        valid: false,
        code: 'forbidden_byo_or_wallet_field',
        detail: 'Request contains forbidden wallet, credit-ledger, or plaintext secret fields',
      };
    }
    return { valid: true, spec: sel.spec };
  }

  async function callApiWithKey(apiKey, method, relPath, body, extraHeaders = {}) {
    const res = await fetchImpl(`${normalizedApiBase}/${relPath.replace(/^\/+/, '')}`, {
      method,
      redirect: 'error',
      signal: AbortSignal.timeout(timeoutMs),
      headers: {
        Authorization: `Key ${apiKey}`,
        Accept: 'application/json',
        ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
        ...extraHeaders,
      },
      ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    });
    const text = await res.text().catch(() => '');
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = null;
    }
    return { status: res.status, ok: res.ok, data };
  }

  async function callConnectorMcp(bearerToken, toolName, args) {
    try {
      return await withProviderSession({
        url: connectorMcpUrl,
        token: bearerToken,
        version: '2.0.0',
        fetchImpl,
      }, async (session) => {
        const result = await session.call(toolName, args);
        const data = payloadOf(result);
        return { status: 200, ok: Boolean(data && !result.isError && !data.error), data };
      });
    } catch (error) {
      // The SDK returns an HTTP code when authentication or transport failed.
      // Do not retry a generation that could have reached Higgsfield.
      const status = Number.isInteger(error?.code) && error.code >= 400 && error.code <= 599 ? error.code : 502;
      return { status, ok: false, data: null };
    }
  }

  function resolveProviderType(connection, defaultProvider = 'higgsfield_api_key') {
    const prov = connection?.provider ?? defaultProvider;
    if (prov !== 'higgsfield_api_key' && prov !== 'higgsfield_connector') {
      throw makeError('unsupported_byo_provider', `Unsupported Higgsfield BYO provider "${prov}"`, 400);
    }
    return prov;
  }

  function resolveRestSubmitEndpoint(modelId, body) {
    if (modelId === 'seedance_2_5') {
      const hasRefs = Boolean(
        body?.image_urls?.length ||
        body?.video_urls?.length ||
        body?.audio_urls?.length,
      );
      return hasRefs
        ? HIGGSFIELD_ENDPOINTS.seedance_2_5
        : HIGGSFIELD_ENDPOINTS.seedance_2_5_text_to_video;
    }
    return HIGGSFIELD_ENDPOINTS[modelId];
  }

  function prepareJob({ connection, modelId, kind, payload }) {
    const checked = validateRequest({ provider: 'higgsfield', modelId, kind, payload });
    if (!checked.valid) throw makeError(checked.code, checked.detail, 400);
    const connectionProvider = resolveProviderType(connection);
    if (connectionProvider === 'higgsfield_api_key' && checked.spec.kind !== 'video') {
      throw makeError('model_requires_higgsfield_connector', 'The pinned image/voice model requires the Higgsfield connector', 422);
    }
    const body = buildSubmitBody({ modelId, kind: checked.spec.kind, payload, byoProvider: connectionProvider });
    const connector = connectionProvider === 'higgsfield_connector';
    const operation = connector ? (checked.spec.kind === 'image' ? 'generate_image' : checked.spec.kind === 'video' ? 'generate_video' : 'generate_audio')
      : resolveRestSubmitEndpoint(modelId, body);
    const request = { provider: 'higgsfield', connectionProvider, modelId, kind: checked.spec.kind,
      transport: connector ? 'mcp' : 'http', operation,
      endpoint: connector ? connectorMcpUrl : normalizedApiBase + '/' + operation,
      arguments: connector ? { params: body } : body };
    const requestDigestSha256 = crypto.createHash('sha256').update(canonicalizeJcs(request)).digest('hex');
    return { ...structuredClone(request), requestDigestSha256 };
  }

  return {
    provider: 'higgsfield',
    allowedModels: ALLOWED_MODEL_IDS,

    capabilities() {
      return ModelRegistry;
    },

    validateRequest,
    prepareJob,

    async listVoices({ ownerAuthId, connection, cursor, size = 20 }) {
      const provider = resolveProviderType(connection, 'higgsfield_connector');
      if (provider !== 'higgsfield_connector') {
        throw makeError('model_requires_higgsfield_connector', 'Voice selection requires a Higgsfield OAuth connection', 422);
      }
      if (!Number.isInteger(size) || size < 1 || size > 100 ||
          (cursor !== undefined && (typeof cursor !== 'string' || cursor.length > 2048))) {
        throw makeError('invalid_voice_page', 'Choose a valid page size and cursor');
      }
      return resolveCredential({ ownerAuthId, provider }, async ({ secret }) => {
        if (!secret) throw makeError('byo_secret_missing', 'Higgsfield OAuth connection is unavailable', 403);
        const response = await callConnectorMcp(secret, 'list_voices', { size, ...(cursor ? { cursor } : {}) });
        if (!response.ok || !Array.isArray(response.data?.voices)) {
          const status = response.status === 401 || response.status === 403 ? response.status : 502;
          throw makeError('higgsfield_voice_list_unavailable', 'Higgsfield did not return a voice list', status);
        }
        const voices = response.data.voices.filter((voice) =>
          typeof voice?.voice_id === 'string' && typeof voice?.name === 'string' &&
          ['preset', 'element'].includes(voice.voice_type)
        ).map(({ voice_id, voice_type, name }) => ({ voice_id, voice_type, name }));
        const next_cursor = typeof response.data.next_cursor === 'string' ? response.data.next_cursor : null;
        return { voices, has_more: response.data.has_more === true, next_cursor };
      });
    },

    async submitJob({
      ownerAuthId,
      connection,
      requestId,
      modelId,
      kind,
      payload,
      expectedRequestDigestSha256 = null,
    }) {
      const check = validateRequest({ provider: 'higgsfield', modelId, kind, payload });
      if (!check.valid) {
        throw makeError(check.code, check.detail, 400);
      }
      if (!requestId) {
        throw makeError('request_id_required', 'requestId is required for idempotent provider submit', 400);
      }
      const byoProvider = resolveProviderType(connection);
      if (byoProvider === 'higgsfield_api_key' && check.spec.kind !== 'video') {
        return { status: 'rejected', code: 'model_requires_higgsfield_connector',
          detail: 'The selected Nano Banana or voice route requires a Higgsfield OAuth connection.',
          retryable: false, requestId };
      }
      const prepared = prepareJob({ connection, modelId, kind, payload });
      if (expectedRequestDigestSha256 && expectedRequestDigestSha256 !== prepared.requestDigestSha256) {
        throw makeError('prepared_request_digest_mismatch', 'Provider request changed after preparation', 409);
      }
      const body = prepared.transport === 'mcp' ? prepared.arguments.params : prepared.arguments;

      log(sanitizeLogPayload({
        event: 'higgsfield_submit_start',
        modelId,
        byoProvider,
        requestId,
        hasAudioReferences: Boolean(body.audio_urls?.length || body.medias?.some((item) => item.role === 'audio')),
      }));

      if (typeof runProviderEffect !== 'function') {
        return { status: 'rejected', code: 'runtime_effect_gateway_unavailable', retryable: false, requestId };
      }
      return resolveCredential({ ownerAuthId, provider: byoProvider }, async ({ masked, secret }) => {
        if (!secret) {
          throw makeError('byo_secret_missing', `Decrypted BYO credential missing for ${byoProvider}`, 403);
        }
        try {
          const effect = await runProviderEffect({ ownerAuthId, requestId, modelId, kind, preparedRequest: prepared,
            send: async () => {
              if (byoProvider === 'higgsfield_api_key') {
                return callApiWithKey(secret, 'POST', resolveRestSubmitEndpoint(modelId, body), body, { 'Idempotency-Key': requestId });
              }
              const toolName = check.spec.kind === 'image' ? 'generate_image' : check.spec.kind === 'video' ? 'generate_video' : 'generate_audio';
              return callConnectorMcp(secret, toolName, { params: body });
            },
          });
          if (!effect?.allowed) {
            return { status: effect?.status === 'dispatch_uncertain' ? 'dispatch_uncertain' : 'rejected',
              code: effect?.denialCode ?? 'runtime_effect_denied', permitId: effect?.permitId ?? null, retryable: false, requestId };
          }
          const resp = effect.response;

          if (resp.status === 401 || resp.status === 403) {
            return {
              status: 'rejected',
              code: 'byo_provider_auth_failed',
              retryable: false,
              requestId,
              keyHintLast4: masked?.keyHintLast4 ?? null,
            };
          }
          if (resp.status >= 500) {
            return {
              status: 'dispatch_uncertain',
              uncertaintyReason: `higgsfield_http_${resp.status}`,
              retryable: false,
              requestId,
            };
          }
          if (!resp.ok) {
            return {
              status: 'rejected',
              code: byoProvider === 'higgsfield_connector' ? 'higgsfield_connector_rejected' : `higgsfield_http_${resp.status}`,
              retryable: false,
              requestId,
            };
          }
          if(resp.data?.unlim_choice || resp.data?.cost){
            return {status:'rejected',code:resp.data.unlim_choice?'higgsfield_payment_choice_required':'higgsfield_preflight_only',permitId:effect.permitId,retryable:false,requestId};
          }
          const connectorJob = Array.isArray(resp.data?.results) && resp.data.results.length === 1
            ? resp.data.results[0]
            : null;
          const providerJobId = byoProvider === 'higgsfield_connector'
            ? connectorJob?.id ?? connectorJob?.job_id ?? resp.data?.job_id ?? null
            : resp.data?.request_id ?? resp.data?.job_id ?? null;
          if (connectorJob && reportedRequestChanged(connectorJob, resp.data.adjustments, body)) {
            return { status: 'rejected', code: 'higgsfield_request_changed', providerJobId, permitId: effect.permitId, retryable: false, requestId };
          }
          if (!providerJobId || typeof providerJobId !== 'string') {
            return {
              status: 'dispatch_uncertain',
              uncertaintyReason: 'missing_provider_job_id_in_receipt',
              retryable: false,
              requestId,
            };
          }
          return {
            status: 'submitted',
            providerJobId,
            rawStatus: connectorJob?.status ?? resp.data?.status ?? 'queued',
            permitId: effect.permitId,
            requestId,
            keyHintLast4: masked?.keyHintLast4 ?? null,
          };
        } catch (err) {
          return {
            status: 'dispatch_uncertain',
            uncertaintyReason: err?.name === 'TimeoutError' ? 'provider_submit_timeout' : 'provider_network_uncertain',
            retryable: false,
            requestId,
          };
        }
      });
    },

    async importMediaUrl() { return { status: 'rejected', code: 'unsupported_connector_import_surface', retryable: false }; },

    async uploadMedia({
      ownerAuthId,
      connection,
      bytes,
      contentType,
    }) {
      const byoProvider = resolveProviderType(connection, 'higgsfield_api_key');
      const buf = Buffer.isBuffer(bytes) ? bytes : (bytes instanceof Uint8Array ? Buffer.from(bytes) : null);
      if (!buf || buf.length === 0) {
        throw makeError('upload_bytes_required', 'Non-empty bytes Buffer/Uint8Array is required', 400);
      }
      const contentTypeClean = String(contentType ?? '').trim().toLowerCase();
      if (!contentTypeClean) {
        throw makeError('content_type_required', 'contentType is required for uploadMedia', 400);
      }

      log(sanitizeLogPayload({
        event: 'higgsfield_upload_start',
        byoProvider,
        contentType: contentTypeClean,
        size: buf.length,
      }));

      if (typeof runProviderEffect !== 'function') throw makeError('runtime_effect_gateway_unavailable', 'Reference staging requires a Runtime dispatch grant', 409);
      const uploadDigest = crypto.createHash('sha256').update(canonicalizeJcs({ sha256: crypto.createHash('sha256').update(buf).digest('hex'), contentType: contentTypeClean, byoProvider })).digest('hex');
      const effect = await runProviderEffect({ ownerAuthId, requestId: 'upload_' + uploadDigest, modelId: 'media_upload', kind: 'upload',
        preparedRequest: { requestDigestSha256: uploadDigest, operation: 'media_upload' },
        send: async () => ({ status: 200, data: await resolveCredential({ ownerAuthId, provider: byoProvider }, async ({ secret }) => {
        if (!secret) {
          throw makeError('byo_secret_missing', `Decrypted BYO credential missing for ${byoProvider}`, 403);
        }
        if (byoProvider === 'higgsfield_connector') {
          const extension = CONNECTOR_UPLOAD_EXTENSIONS[contentTypeClean];
          if (!extension) throw makeError('unsupported_media_type', 'Connector reference MIME type is unsupported');
          const type = contentTypeClean.split('/')[0];
          const reserved = await callConnectorMcp(secret, 'media_upload', {
            filename: `reference.${extension}`,
            content_type: contentTypeClean,
            method: 'upload_url',
          });
          assertConnectorUploadOk(reserved, 'upload_url_failed');
          const upload = reserved.data.uploads?.length === 1 ? reserved.data.uploads[0] : null;
          if (!upload?.media_id || !isHttpOrHttpsUrl(upload.upload_url) || upload.method !== 'PUT' ||
            upload.content_type !== contentTypeClean) {
            throw makeError('upload_url_failed', 'Connector did not return a matching presigned PUT slot', 502);
          }
          const target = new URL(upload.upload_url);
          if (target.protocol !== 'https:' && target.origin !== new URL(connectorMcpUrl).origin) {
            throw makeError('upload_url_failed', 'Connector returned a non-HTTPS upload URL', 502);
          }
          await putUpload({ url: target.href, bytes: buf, contentType: contentTypeClean });
          const confirmed = await callConnectorMcp(secret, 'media_confirm', { media_id: upload.media_id, type });
          assertConnectorUploadOk(confirmed, 'upload_confirmation_failed');
          const record = confirmed.data.results?.find((item) => item.media_id === upload.media_id);
          if (!record || !['confirmed', 'ready', 'completed'].includes(record.status) ||
            (record.type && record.type !== type)) {
            throw makeError('upload_confirmation_failed', 'Connector did not confirm the uploaded reference', 502);
          }
          return { mediaId: record.media_id, content_type: contentTypeClean, size: buf.length };
        }
        const made = await callApiWithKey(secret, 'POST', 'files/generate-upload-url', {
          content_type: contentTypeClean,
        });
        if (made.status === 401 || made.status === 403) {
          throw makeError('byo_provider_auth_failed', 'Higgsfield API key rejected on files/generate-upload-url', made.status);
        }
        if (!made.ok || !isHttpOrHttpsUrl(made.data?.upload_url) || !isHttpOrHttpsUrl(made.data?.public_url)) {
          throw makeError('upload_url_failed', `Failed to generate upload URL (${made.status})`, made.status >= 400 ? made.status : 502);
        }
        await putUpload({ url: made.data.upload_url, bytes: buf, contentType: contentTypeClean, headers: made.data.upload_headers });
        return {
          public_url: made.data.public_url,
          content_type: contentTypeClean,
          size: buf.length,
        };
        }) }),
      });
      if (!effect?.allowed) throw makeError(effect?.denialCode ?? 'runtime_effect_denied', 'Reference staging was denied by Runtime', 409);
      return effect.response.data;
    },

    async estimateEndpoint({
      ownerAuthId,
      connection,
      endpoint,
      body = {},
    }) {
      const byoProvider = resolveProviderType(connection, 'higgsfield_api_key');
      if (byoProvider !== 'higgsfield_api_key') {
        throw makeError('unsupported_byo_provider', 'estimateEndpoint requires higgsfield_api_key', 400);
      }
      const cleanEndpoint = sanitizeRelativeEndpoint(endpoint);
      const safety = scanForForbiddenByoOrWalletFields(body);
      if (!safety.valid) {
        throw makeError('forbidden_byo_or_wallet_field', 'Estimate body contains forbidden field', 400, safety.violations);
      }

      return resolveCredential({ ownerAuthId, provider: byoProvider }, async ({ secret }) => {
        if (!secret) {
          throw makeError('byo_secret_missing', `Decrypted BYO credential missing for ${byoProvider}`, 403);
        }
        const resp = await callApiWithKey(secret, 'POST', `estimate/${cleanEndpoint}`, body);
        return {
          status: resp.status,
          ok: resp.ok,
          endpoint: cleanEndpoint,
          data: resp.data,
        };
      });
    },

    async submitRestDiagnosticImage() { return { status: 'rejected', code: 'diagnostic_model_not_in_registry', retryable: false }; },

    async pollJob({
      ownerAuthId,
      connection,
      providerJobId = null,
      requestId = null,
    }) {
      if (!providerJobId && !requestId) {
        throw makeError('poll_identifier_required', 'Either providerJobId or requestId is required to poll', 400);
      }
      const byoProvider = resolveProviderType(connection);

      return resolveCredential({ ownerAuthId, provider: byoProvider }, async ({ secret }) => {
        if (!secret) {
          throw makeError('byo_secret_missing', `Decrypted BYO credential missing for ${byoProvider}`, 403);
        }
        try {
          let resp;
          if (byoProvider === 'higgsfield_api_key') {
            const rel = providerJobId
              ? `requests/${encodeURIComponent(providerJobId)}/status`
              : `requests/by-idempotency/${encodeURIComponent(requestId)}`;
            resp = await callApiWithKey(secret, 'GET', rel);
          } else {
            if (!providerJobId) {
              return { status: 'unknown', providerJobId, outputs: [], terminal: false };
            }
            resp = await callConnectorMcp(secret, 'jobs_wait', {
              timeout_seconds: 0,
              jobs: [{ index: 0, job_id: providerJobId }],
            });
          }

          if (resp.status === 404) {
            return { status: 'not_found', providerJobId, outputs: [], terminal: false };
          }
          if (!resp.ok || !resp.data) {
            return { status: 'unknown', providerJobId, outputs: [], terminal: false };
          }

          const raw = Array.isArray(resp.data?.jobs) ? resp.data.jobs[0] : resp.data;
          const resolvedProviderJobId = raw?.job_id ?? raw?.request_id ?? providerJobId ?? null;
          if (byoProvider === 'higgsfield_connector' && (!raw || raw.job_id !== providerJobId)) {
            return { status: 'unknown', providerJobId, outputs: [], terminal: false };
          }
          const st = String(raw?.status ?? 'unknown').toLowerCase();
          const outputs = [];
          if (st === 'completed') {
            if (typeof raw.result_url === 'string' && isHttpOrHttpsUrl(raw.result_url)) {
              const mimeType = ({ image: 'image/png', video: 'video/mp4', audio: 'audio/mpeg' })[raw.type];
              outputs.push({ url: raw.result_url, mimeType: mimeType ?? 'application/octet-stream', sha256: null });
            }
            for (const img of raw?.images ?? []) {
              if (img?.url) outputs.push({ url: img.url, mimeType: img.mime_type ?? 'image/png', sha256: img.sha256 ?? null });
            }
            if (raw?.image?.url) {
              outputs.push({ url: raw.image.url, mimeType: raw.image.mime_type ?? 'image/png', sha256: raw.image.sha256 ?? null });
            }
            for (const resItem of raw?.results ?? []) {
              if (resItem?.url) outputs.push({ url: resItem.url, mimeType: resItem.mime_type ?? 'application/octet-stream', sha256: resItem.sha256 ?? null });
            }
            if (raw?.video?.url) {
              outputs.push({ url: raw.video.url, mimeType: raw.video.mime_type ?? 'video/mp4', sha256: raw.video.sha256 ?? null });
            }
            for (const vid of raw?.videos ?? []) {
              if (vid?.url) outputs.push({ url: vid.url, mimeType: vid.mime_type ?? 'video/mp4', sha256: vid.sha256 ?? null });
            }
            if (raw?.audio?.url) {
              outputs.push({ url: raw.audio.url, mimeType: raw.audio.mime_type ?? 'audio/mpeg', sha256: raw.audio.sha256 ?? null });
            }
          }

          return {
            status: st,
            providerJobId: resolvedProviderJobId,
            terminal: TERMINAL_STATUSES.has(st) || (st === 'lookup_failed' && raw.retryable === false),
            outputs,
            failureReason: raw?.error ?? raw?.reason ?? null,
          };
        } catch {
          return { status: 'unknown', providerJobId, outputs: [], terminal: false };
        }
      });
    },

    async downloadOutput({ url, maxBytes = 100 * 1024 * 1024 }) {
      let parsed;
      try {
        parsed = new URL(url);
      } catch {
        throw makeError('invalid_output_url', 'Invalid output URL', 400);
      }
      if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') {
        throw makeError('invalid_output_url', 'Output URL must use http or https', 400);
      }
      const res = await fetchImpl(url, {
        method: 'GET',
        redirect: 'error',
        signal: AbortSignal.timeout(timeoutMs),
      });
      if (!res.ok) {
        throw makeError('output_download_failed', `Output download failed (${res.status})`, 502);
      }
      const bytes = Buffer.from(await res.arrayBuffer());
      if (bytes.length > maxBytes) {
        throw makeError('output_too_large', `Output exceeded maxBytes (${maxBytes})`, 413);
      }
      const mimeType = String(res.headers.get('content-type') || 'application/octet-stream').split(';')[0].trim();
      return { bytes, mimeType };
    },
  };
}
