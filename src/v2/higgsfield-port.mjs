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
  text2speech_v2: 'elevenlabs/text2speech-v2',
});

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

function buildSubmitBody({ modelId, kind, payload = {} }) {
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
    const res = await fetchImpl(connectorMcpUrl, {
      method: 'POST',
      redirect: 'error',
      signal: AbortSignal.timeout(timeoutMs),
      headers: {
        Authorization: `Bearer ${bearerToken}`,
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      body: JSON.stringify({
        jsonrpc: '2.0',
        id: toolName,
        method: 'tools/call',
        params: { name: toolName, arguments: args },
      }),
    });
    const text = await res.text().catch(() => '');
    let msg = null;
    try {
      msg = text ? JSON.parse(text) : null;
    } catch {
      msg = null;
    }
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
      ok: !msg?.error && !msg?.result?.isError,
      data: parsed,
    };
  }

  function resolveProviderType(connection) {
    const prov = connection?.provider ?? 'higgsfield_api_key';
    if (prov !== 'higgsfield_api_key' && prov !== 'higgsfield_connector') {
      throw makeError('unsupported_byo_provider', `Unsupported Higgsfield BYO provider "${prov}"`, 400);
    }
    return prov;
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
      const body = buildSubmitBody({ modelId, kind: check.spec.kind, payload });
      const byoProvider = resolveProviderType(connection);

      log(sanitizeLogPayload({
        event: 'higgsfield_submit_start',
        modelId,
        byoProvider,
        requestId,
        hasAudioReferences: Boolean(body.audio_references?.length),
      }));

      return resolveCredential({ ownerAuthId, provider: byoProvider }, async ({ masked, secret }) => {
        if (!secret) {
          throw makeError('byo_secret_missing', `Decrypted BYO credential missing for ${byoProvider}`, 403);
        }
        try {
          let resp;
          if (byoProvider === 'higgsfield_api_key') {
            const endpoint = HIGGSFIELD_ENDPOINTS[modelId];
            resp = await callApiWithKey(secret, 'POST', endpoint, body, { 'Idempotency-Key': requestId });
          } else {
            const toolName = check.spec.kind === 'image'
              ? 'generate_image'
              : check.spec.kind === 'video'
                ? 'generate_video'
                : 'text2speech_v2';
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
            return {
              status: 'rejected',
              code: `higgsfield_http_${resp.status}`,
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
            for (const resItem of raw?.results ?? []) {
              if (resItem?.url) outputs.push({ url: resItem.url, mimeType: resItem.mime_type ?? 'application/octet-stream', sha256: resItem.sha256 ?? null });
            }
            if (raw?.video?.url) {
              outputs.push({ url: raw.video.url, mimeType: raw.video.mime_type ?? 'video/mp4', sha256: raw.video.sha256 ?? null });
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
