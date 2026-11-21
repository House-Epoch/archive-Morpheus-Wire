import {
  ALLOWED_MODEL_IDS,
  ModelRegistry,
  RETIRED_PROVIDERS,
  scanForForbiddenByoOrWalletFields,
  validateModelSelection,
} from '@morpheus/contracts';
import { withDecryptedConnectionSecret } from '@morpheus/runtime/security/byo-vault';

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

/**
 * Builds a credential resolver backed by `@morpheus/runtime/security/byo-vault`
 * executing under `role_studio_app` RLS for the given `ownerAuthId`.
 * The plaintext secret never escapes the callback boundary.
 */
export function createVaultCredentialResolver({ sql, masterKey }) {
  if (!sql || !masterKey) {
    throw makeError('vault_resolver_config_missing', 'sql and masterKey are required for BYO vault resolver', 500);
  }
  return async function resolveAtExecutionEdge({ ownerAuthId, provider }, adapterFn) {
    return sql.begin(async (tx) => {
      await tx.unsafe('SET LOCAL ROLE role_studio_app');
      const claims = JSON.stringify({ sub: String(ownerAuthId), role: 'authenticated' });
      await tx`SELECT set_config('request.jwt.claims', ${claims}, true)`;
      return withDecryptedConnectionSecret(tx, { ownerAuthId, provider, masterKey }, adapterFn);
    });
  };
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

function parseMcpResponseText(text, contentType, rpcId) {
  const ct = String(contentType ?? '').toLowerCase();
  const tryParseSse = () => {
    const blocks = String(text ?? '').split(/\r?\n\r?\n/);
    const messages = [];
    for (const block of blocks) {
      const dataLines = [];
      for (const line of block.split(/\r?\n/)) {
        if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).replace(/^ /, ''));
        }
      }
      if (dataLines.length === 0) continue;
      const joined = dataLines.join('\n').trim();
      if (!joined || joined === '[DONE]') continue;
      try {
        messages.push(JSON.parse(joined));
      } catch {
        // ignore non-JSON SSE chunks
      }
    }
    if (messages.length === 0) return null;
    const exactMatch = messages.find((m) => m && m.id === rpcId);
    if (exactMatch) return exactMatch;
    const withResultOrError = [...messages].reverse().find((m) => m && (m.result !== undefined || m.error !== undefined));
    return withResultOrError ?? messages[messages.length - 1];
  };

  if (ct.includes('text/event-stream')) {
    return tryParseSse();
  }
  try {
    return text ? JSON.parse(text) : null;
  } catch {
    if (String(text ?? '').includes('data:')) {
      return tryParseSse();
    }
    return null;
  }
}

function buildRestSeedanceBody(payload = {}) {
  const prompt = String(payload.prompt ?? '').trim().slice(0, 2000);
  if (!prompt) throw makeError('prompt_required', 'seedance_2_5 requires a non-empty prompt', 400);

  const rawDuration = Number(payload.duration ?? 5);
  if (!Number.isFinite(rawDuration)) {
    throw makeError('invalid_duration', 'seedance_2_5 duration must be a finite integer in 4..30', 400);
  }
  const duration = Math.min(30, Math.max(4, Math.round(rawDuration)));

  const resolution = String(payload.resolution ?? '720p').toLowerCase();
  if (!SEEDANCE_REST_RESOLUTIONS.has(resolution)) {
    throw makeError('invalid_resolution', `seedance_2_5 REST resolution must be 480p|720p|1080p, got "${payload.resolution}"`, 400);
  }

  const aspectRatio = String(payload.aspect_ratio ?? '16:9');
  if (!SEEDANCE_REST_ASPECTS.has(aspectRatio)) {
    throw makeError('invalid_aspect_ratio', `seedance_2_5 REST aspect_ratio "${aspectRatio}" is not supported`, 400);
  }

  const bitrateMode = String(payload.bitrate_mode ?? 'standard').toLowerCase();
  if (!SEEDANCE_REST_BITRATES.has(bitrateMode)) {
    throw makeError('invalid_bitrate_mode', `seedance_2_5 REST bitrate_mode must be standard|high, got "${payload.bitrate_mode}"`, 400);
  }

  const imageUrls = (Array.isArray(payload.image_references)
    ? payload.image_references
    : Array.isArray(payload.image_urls)
      ? payload.image_urls
      : []).filter((u) => typeof u === 'string' && u.length > 0).slice(0, 30);
  const videoUrls = (Array.isArray(payload.video_references)
    ? payload.video_references
    : Array.isArray(payload.video_urls)
      ? payload.video_urls
      : []).filter((u) => typeof u === 'string' && u.length > 0).slice(0, 10);
  const audioUrls = (Array.isArray(payload.audio_references)
    ? payload.audio_references
    : Array.isArray(payload.audio_urls)
      ? payload.audio_urls
      : []).filter((u) => typeof u === 'string' && u.length > 0).slice(0, 10);

  return {
    prompt,
    duration,
    resolution,
    aspect_ratio: aspectRatio,
    bitrate_mode: bitrateMode,
    generate_audio: Boolean(payload.mutedClip ? false : (payload.generate_audio ?? true)),
    ...(imageUrls.length ? { image_urls: imageUrls } : {}),
    ...(videoUrls.length ? { video_urls: videoUrls } : {}),
    ...(audioUrls.length ? { audio_urls: audioUrls } : {}),
  };
}

function buildSubmitBody({ modelId, kind, payload = {}, byoProvider = 'higgsfield_api_key' }) {
  const safety = scanForForbiddenByoOrWalletFields(payload);
  if (!safety.valid) {
    throw makeError(
      'forbidden_byo_or_wallet_field',
      'Job payload contains forbidden wallet, ledger, or plaintext secret field',
      400,
      safety.violations,
    );
  }

  if (modelId === 'nano_banana_2_1' || kind === 'image') {
    const prompt = String(payload.prompt ?? '').trim();
    if (!prompt) throw makeError('prompt_required', 'nano_banana_2_1 requires a non-empty prompt', 400);
    return {
      model: 'nano_banana_2_1',
      prompt,
      aspect_ratio: payload.aspect_ratio ?? '16:9',
      resolution: payload.resolution ?? '4k',
      thinking_level: payload.thinking_level ?? 'high',
      ...(Array.isArray(payload.image_references) && payload.image_references.length
        ? { image_urls: payload.image_references }
        : {}),
    };
  }

  if (modelId === 'seedance_2_5' || kind === 'video') {
    if (byoProvider === 'higgsfield_api_key') {
      return buildRestSeedanceBody(payload);
    }
    const prompt = String(payload.prompt ?? '').trim();
    if (!prompt) throw makeError('prompt_required', 'seedance_2_5 requires a non-empty prompt', 400);
    const audioReferences = Array.isArray(payload.audio_references) ? payload.audio_references : [];
    const imageReferences = Array.isArray(payload.image_references) ? payload.image_references : [];
    const videoReferences = Array.isArray(payload.video_references) ? payload.video_references : [];
    return {
      model: 'seedance_2_5',
      prompt: prompt.slice(0, 2000),
      duration: Number(payload.duration ?? 5),
      aspect_ratio: payload.aspect_ratio ?? '16:9',
      resolution: payload.resolution ?? '720p',
      bitrate_mode: payload.bitrate_mode ?? 'standard',
      generate_audio: payload.mutedClip ? false : (payload.generate_audio ?? true),
      ...(imageReferences.length ? { image_urls: imageReferences } : {}),
      ...(videoReferences.length ? { video_urls: videoReferences } : {}),
      ...(audioReferences.length ? { audio_references: audioReferences } : {}),
    };
  }

  if (modelId === 'text2speech_v2' || kind === 'tts') {
    const text = String(payload.text ?? payload.prompt ?? '').trim();
    if (!text) throw makeError('tts_text_required', 'text2speech_v2 requires non-empty text', 400);
    return {
      model: 'text2speech_v2',
      text,
      variant: payload.variant ?? 'elevenlabs',
      voice_type: payload.voice_type ?? 'preset',
      voice_id: payload.voice_id ?? 'default',
      ...(payload.speaker_entity_id ? { speaker_entity_id: payload.speaker_entity_id } : {}),
      ...(payload.speed !== undefined ? { speed: Number(payload.speed) } : {}),
    };
  }

  throw makeError('unsupported_model', `Unsupported Higgsfield model "${modelId}"`, 400);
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
} = {}) {
  if (typeof resolveCredential !== 'function') {
    throw makeError('credential_resolver_required', 'BYO resolveCredential adapter function is required', 500);
  }

  const normalizedApiBase = apiBaseUrl.replace(/\/+$/, '');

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
    const rpcId = toolName;
    const res = await fetchImpl(connectorMcpUrl, {
      method: 'POST',
      redirect: 'error',
      signal: AbortSignal.timeout(timeoutMs),
      headers: {
        Authorization: `Bearer ${bearerToken}`,
        'Content-Type': 'application/json',
        Accept: 'application/json, text/event-stream',
        'mcp-protocol-version': '2025-06-18',
      },
      body: JSON.stringify({
        jsonrpc: '2.0',
        id: rpcId,
        method: 'tools/call',
        params: { name: toolName, arguments: args },
      }),
    });
    const text = await res.text().catch(() => '');
    const msg = parseMcpResponseText(text, res.headers?.get?.('content-type'), rpcId);
    if (res.status === 401 || res.status === 403) {
      return { status: res.status, ok: false, data: null };
    }
    if (!res.ok) {
      return { status: res.status, ok: false, data: msg };
    }
    const contentText = msg?.result?.content?.[0]?.text;
    let parsed = msg?.result ?? null;
    if (typeof contentText === 'string') {
      try {
        parsed = JSON.parse(contentText);
      } catch {
        parsed = { text: contentText };
      }
    }
    return {
      status: res.status,
      ok: Boolean(msg) && !msg?.error && !msg?.result?.isError,
      data: parsed,
    };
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

  return {
    provider: 'higgsfield',
    allowedModels: ALLOWED_MODEL_IDS,

    capabilities() {
      return ModelRegistry;
    },

    validateRequest,

    async submitJob({
      ownerAuthId,
      connection,
      requestId,
      modelId,
      kind,
      payload,
    }) {
      const check = validateRequest({ provider: 'higgsfield', modelId, kind, payload });
      if (!check.valid) {
        throw makeError(check.code, check.detail, 400);
      }
      if (!requestId) {
        throw makeError('request_id_required', 'requestId is required for idempotent provider submit', 400);
      }
      const byoProvider = resolveProviderType(connection);
      const body = buildSubmitBody({ modelId, kind: check.spec.kind, payload, byoProvider });

      log(sanitizeLogPayload({
        event: 'higgsfield_submit_start',
        modelId,
        byoProvider,
        requestId,
        hasAudioReferences: Boolean(body.audio_references?.length || body.audio_urls?.length),
      }));

      return resolveCredential({ ownerAuthId, provider: byoProvider }, async ({ masked, secret }) => {
        if (!secret) {
          throw makeError('byo_secret_missing', `Decrypted BYO credential missing for ${byoProvider}`, 403);
        }
        try {
          let resp;
          if (byoProvider === 'higgsfield_api_key') {
            const endpoint = resolveRestSubmitEndpoint(modelId, body);
            resp = await callApiWithKey(secret, 'POST', endpoint, body, { 'Idempotency-Key': requestId });
          } else {
            const toolName = check.spec.kind === 'image'
              ? 'generate_image'
              : check.spec.kind === 'video'
                ? 'generate_video'
                : 'generate_audio';
            resp = await callConnectorMcp(secret, toolName, { params: body, request_id: requestId });
          }

          if (resp.status === 401 || resp.status === 403) {
            return {
              status: 'auth_failed',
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
            if (
              byoProvider === 'higgsfield_api_key' &&
              (modelId === 'nano_banana_2_1' || modelId === 'text2speech_v2') &&
              resp.status === 404 &&
              resp.data?.detail === 'model_not_found'
            ) {
              return {
                status: 'rejected',
                code: 'model_requires_higgsfield_connector',
                detail: 'Connect Higgsfield OAuth Connector in Connections & Keys for Nano Banana 2.1 / text2speech_v2, or use Seedance 2.5 via API key',
                retryable: false,
                requestId,
              };
            }
            return {
              status: 'rejected',
              code: `higgsfield_http_${resp.status}`,
              detail: typeof resp.data?.detail === 'string' ? resp.data.detail : undefined,
              retryable: false,
              requestId,
            };
          }
          const providerJobId = resp.data?.request_id ?? resp.data?.job_id ?? null;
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
            rawStatus: resp.data?.status ?? 'queued',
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

    async importMediaUrl({
      ownerAuthId,
      connection,
      url,
      type = 'auto',
    }) {
      if (!isHttpOrHttpsUrl(url)) {
        throw makeError('invalid_media_url', 'importMediaUrl requires a valid http/https url', 400);
      }
      const allowedTypes = new Set(['auto', 'image', 'video', 'audio']);
      if (!allowedTypes.has(type)) {
        throw makeError('invalid_media_type', `Unsupported media_import_url type "${type}"`, 400);
      }
      const byoProvider = resolveProviderType(connection, 'higgsfield_connector');
      if (byoProvider !== 'higgsfield_connector') {
        throw makeError('unsupported_byo_provider', 'importMediaUrl requires higgsfield_connector', 400);
      }

      log(sanitizeLogPayload({
        event: 'higgsfield_connector_media_import',
        byoProvider,
        type,
      }));

      return resolveCredential({ ownerAuthId, provider: byoProvider }, async ({ masked, secret }) => {
        if (!secret) {
          throw makeError('byo_secret_missing', `Decrypted BYO credential missing for ${byoProvider}`, 403);
        }
        const resp = await callConnectorMcp(secret, 'media_import_url', { url, type });
        if (resp.status === 401 || resp.status === 403) {
          return {
            status: 'auth_failed',
            code: 'byo_provider_auth_failed',
            retryable: false,
            keyHintLast4: masked?.keyHintLast4 ?? null,
          };
        }
        if (resp.status >= 500) {
          return {
            status: 'dispatch_uncertain',
            uncertaintyReason: `higgsfield_http_${resp.status}`,
            retryable: false,
          };
        }
        if (!resp.ok) {
          return {
            status: 'rejected',
            code: resp.data?.error ?? `higgsfield_http_${resp.status}`,
            retryable: false,
          };
        }
        return {
          status: 'imported',
          mediaId: resp.data?.media_id ?? null,
          media_id: resp.data?.media_id ?? null,
          type: resp.data?.type ?? type,
          data: resp.data,
          keyHintLast4: masked?.keyHintLast4 ?? null,
        };
      });
    },

    async uploadMedia({
      ownerAuthId,
      connection,
      bytes,
      contentType,
    }) {
      const byoProvider = resolveProviderType(connection, 'higgsfield_api_key');
      if (byoProvider !== 'higgsfield_api_key') {
        throw makeError('unsupported_byo_provider', 'uploadMedia requires higgsfield_api_key', 400);
      }
      const buf = Buffer.isBuffer(bytes) ? bytes : (bytes instanceof Uint8Array ? Buffer.from(bytes) : null);
      if (!buf || buf.length === 0) {
        throw makeError('upload_bytes_required', 'Non-empty bytes Buffer/Uint8Array is required', 400);
      }
      const contentTypeClean = String(contentType ?? '').trim();
      if (!contentTypeClean) {
        throw makeError('content_type_required', 'contentType is required for uploadMedia', 400);
      }

      log(sanitizeLogPayload({
        event: 'higgsfield_rest_upload_start',
        byoProvider,
        contentType: contentTypeClean,
        size: buf.length,
      }));

      return resolveCredential({ ownerAuthId, provider: byoProvider }, async ({ secret }) => {
        if (!secret) {
          throw makeError('byo_secret_missing', `Decrypted BYO credential missing for ${byoProvider}`, 403);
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
        const safeHeaders = Object.fromEntries(
          Object.entries(made.data.upload_headers || {}).filter(
            ([k, v]) => typeof v === 'string' && !/^authorization$/i.test(k),
          ),
        );
        const putRes = await fetchImpl(made.data.upload_url, {
          method: 'PUT',
          redirect: 'error',
          signal: AbortSignal.timeout(Math.max(timeoutMs, 60_000)),
          headers: {
            'Content-Type': contentTypeClean,
            ...safeHeaders,
          },
          body: buf,
        });
        await putRes.body?.cancel?.();
        if (!putRes.ok) {
          throw makeError('upload_failed', `Presigned upload PUT failed (${putRes.status})`, 502);
        }
        return {
          public_url: made.data.public_url,
          content_type: contentTypeClean,
          size: buf.length,
        };
      });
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

    async submitRestDiagnosticImage({
      ownerAuthId,
      connection,
      requestId,
      endpoint = 'marketing-studio/image/flare',
      body = {},
    }) {
      const byoProvider = resolveProviderType(connection, 'higgsfield_api_key');
      if (byoProvider !== 'higgsfield_api_key') {
        throw makeError('unsupported_byo_provider', 'submitRestDiagnosticImage requires higgsfield_api_key', 400);
      }
      if (!requestId) {
        throw makeError('request_id_required', 'requestId is required for idempotent provider submit', 400);
      }
      const cleanEndpoint = sanitizeRelativeEndpoint(endpoint);
      const safety = scanForForbiddenByoOrWalletFields(body);
      if (!safety.valid) {
        throw makeError('forbidden_byo_or_wallet_field', 'Diagnostic image body contains forbidden field', 400, safety.violations);
      }
      const prompt = String(body?.prompt ?? '').trim();
      if (!prompt) {
        throw makeError('prompt_required', 'submitRestDiagnosticImage requires a non-empty prompt', 400);
      }
      const imageUrls = Array.isArray(body?.image_urls)
        ? body.image_urls.filter((u) => typeof u === 'string' && u.length > 0)
        : [];
      const cleanBody = {
        prompt,
        resolution: body?.resolution ?? '1k',
        aspect_ratio: body?.aspect_ratio ?? '16:9',
        quality: body?.quality ?? 'low',
        enhance_prompt: false,
        ...(imageUrls.length ? { image_urls: imageUrls } : {}),
      };

      log(sanitizeLogPayload({
        event: 'higgsfield_diagnostic_image_submit_start',
        endpoint: cleanEndpoint,
        byoProvider,
        requestId,
      }));

      return resolveCredential({ ownerAuthId, provider: byoProvider }, async ({ masked, secret }) => {
        if (!secret) {
          throw makeError('byo_secret_missing', `Decrypted BYO credential missing for ${byoProvider}`, 403);
        }
        try {
          const resp = await callApiWithKey(secret, 'POST', cleanEndpoint, cleanBody, {
            'Idempotency-Key': requestId,
          });
          if (resp.status === 401 || resp.status === 403) {
            return {
              status: 'auth_failed',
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
              code: `higgsfield_http_${resp.status}`,
              detail: typeof resp.data?.detail === 'string' ? resp.data.detail : undefined,
              retryable: false,
              requestId,
            };
          }
          const providerJobId = resp.data?.request_id ?? resp.data?.job_id ?? null;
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
            rawStatus: resp.data?.status ?? 'queued',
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
            resp = await callConnectorMcp(secret, 'jobs_wait', {
              timeout_seconds: 0,
              jobs: [{ index: 0, job_id: providerJobId ?? requestId, request_id: requestId }],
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
          const st = String(raw?.status ?? 'unknown').toLowerCase();
          const outputs = [];
          if (st === 'completed') {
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
            terminal: TERMINAL_STATUSES.has(st),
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
