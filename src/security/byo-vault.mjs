import crypto from 'node:crypto';

export const ALLOWED_BYO_PROVIDERS = Object.freeze([
  'higgsfield_api_key',
  'higgsfield_connector',
  'anthropic_api_key',
  'openai_api_key',
  'cli_subscription',
]);

export const ALLOWED_AUTH_MODES = Object.freeze([
  'api_key',
  'oauth_connector',
  'cli_subscription',
]);

const AES_ALGORITHM = 'aes-256-gcm';
const IV_BYTES = 12;
const KEY_BYTES = 32;

/**
 * Normalizes and validates an application master key (32 bytes for AES-256-GCM).
 * Accepts a 32-byte Buffer/Uint8Array, a 64-char hex string, or a base64 string encoding 32 bytes.
 */
export function normalizeMasterKey(masterKey) {
  if (Buffer.isBuffer(masterKey) || masterKey instanceof Uint8Array) {
    const buf = Buffer.from(masterKey);
    if (buf.length !== KEY_BYTES) {
      throw new Error(`Invalid master key length: expected ${KEY_BYTES} bytes, got ${buf.length}`);
    }
    return buf;
  }
  if (typeof masterKey === 'string') {
    const trimmed = masterKey.trim();
    if (/^[0-9a-fA-F]{64}$/.test(trimmed)) {
      return Buffer.from(trimmed, 'hex');
    }
    const b64 = Buffer.from(trimmed, 'base64');
    if (b64.length === KEY_BYTES && b64.toString('base64') === trimmed.replace(/\s+/g, '')) {
      return b64;
    }
    if (Buffer.byteLength(trimmed, 'utf8') === KEY_BYTES) {
      return Buffer.from(trimmed, 'utf8');
    }
  }
  throw new Error('BYO vault master key must be exactly 32 bytes (raw Buffer, 64-char hex, or 32-byte base64)');
}

function buildAad({ ownerAuthId, provider }) {
  if (!ownerAuthId || !provider) {
    return null;
  }
  return Buffer.from(`${ownerAuthId}:${provider}`, 'utf8');
}

function computeSafeHintLast4(secret) {
  if (typeof secret !== 'string' || secret.length <= 4) {
    return null;
  }
  return secret.slice(-4);
}

/**
 * Encrypts a user-supplied BYO secret using AES-256-GCM with an optional AAD binding
 * to (ownerAuthId, provider). Never returns the plaintext secret.
 */
export function encryptByoSecret({
  plaintextSecret,
  masterKey,
  keyVersion = 1,
  ownerAuthId = null,
  provider = null,
}) {
  if (typeof plaintextSecret !== 'string' || plaintextSecret.length === 0) {
    throw new Error('plaintextSecret must be a non-empty string');
  }
  if (!Number.isInteger(keyVersion) || keyVersion < 1) {
    throw new Error('keyVersion must be a positive integer');
  }
  if (provider !== null && !ALLOWED_BYO_PROVIDERS.includes(provider)) {
    throw new Error(`Unsupported BYO provider: ${provider}`);
  }

  const key = normalizeMasterKey(masterKey);
  const iv = crypto.randomBytes(IV_BYTES);
  const cipher = crypto.createCipheriv(AES_ALGORITHM, key, iv);
  const aad = buildAad({ ownerAuthId, provider });
  if (aad) {
    cipher.setAAD(aad);
  }

  const ciphertext = Buffer.concat([
    cipher.update(plaintextSecret, 'utf8'),
    cipher.final(),
  ]);
  const authTag = cipher.getAuthTag();

  return {
    ciphertextB64: ciphertext.toString('base64'),
    ivB64: iv.toString('base64'),
    authTagB64: authTag.toString('base64'),
    keyVersion,
    keyHintLast4: computeSafeHintLast4(plaintextSecret),
  };
}

/**
 * Decrypts a stored AES-256-GCM envelope. Intended strictly for immediate in-memory
 * adapter dispatch; never forward the returned string to UI, logs, or LLM prompts.
 */
export function decryptByoSecret({
  ciphertextB64,
  ivB64,
  authTagB64,
  masterKey,
  ownerAuthId = null,
  provider = null,
}) {
  if (!ciphertextB64 || !ivB64 || !authTagB64) {
    throw new Error('Missing encrypted envelope fields (ciphertextB64, ivB64, authTagB64)');
  }
  const key = normalizeMasterKey(masterKey);
  const iv = Buffer.from(ivB64, 'base64');
  const authTag = Buffer.from(authTagB64, 'base64');
  const ciphertext = Buffer.from(ciphertextB64, 'base64');

  const decipher = crypto.createDecipheriv(AES_ALGORITHM, key, iv);
  decipher.setAuthTag(authTag);
  const aad = buildAad({ ownerAuthId, provider });
  if (aad) {
    decipher.setAAD(aad);
  }

  const plaintext = Buffer.concat([
    decipher.update(ciphertext),
    decipher.final(),
  ]);
  return plaintext.toString('utf8');
}

/**
 * Projects a studio_private.user_connections row into a strict masked DTO safe for
 * external UI, logs, and LLM prompts. Zero plaintext secrets or encrypted material.
 */
export function toMaskedConnectionDto(row) {
  if (!row || typeof row !== 'object') {
    throw new Error('Connection row is required');
  }
  const provider = row.provider;
  const status = row.status ?? 'disconnected';
  const keyHintLast4 = row.key_hint_last4 ?? row.keyHintLast4 ?? null;

  return Object.freeze({
    provider,
    connected: status === 'connected',
    keyHintLast4,
    status,
  });
}

/**
 * Persists an encrypted BYO credential (or CLI subscription ref) into studio_private.user_connections
 * using the active transaction/role context (RLS enforced). Returns ONLY the masked DTO.
 */
export async function upsertUserConnection(sql, {
  ownerAuthId,
  provider,
  authMode,
  plaintextSecret = null,
  cliCommandRef = null,
  masterKey = null,
  keyVersion = 1,
  status = 'connected',
}) {
  if (!ALLOWED_BYO_PROVIDERS.includes(provider)) {
    throw new Error(`Unsupported BYO provider: ${provider}`);
  }
  if (!ALLOWED_AUTH_MODES.includes(authMode)) {
    throw new Error(`Unsupported authMode: ${authMode}`);
  }

  let envelope = {
    ciphertextB64: null,
    ivB64: null,
    authTagB64: null,
    keyVersion,
    keyHintLast4: null,
  };

  if (authMode !== 'cli_subscription') {
    envelope = encryptByoSecret({
      plaintextSecret,
      masterKey,
      keyVersion,
      ownerAuthId,
      provider,
    });
  }

  const [row] = await sql`
    INSERT INTO studio_private.user_connections (
      owner_auth_id,
      provider,
      auth_mode,
      ciphertext_b64,
      iv_b64,
      auth_tag_b64,
      key_version,
      key_hint_last4,
      cli_command_ref,
      status,
      last_verified_at,
      updated_at
    ) VALUES (
      ${ownerAuthId}::uuid,
      ${provider},
      ${authMode},
      ${envelope.ciphertextB64},
      ${envelope.ivB64},
      ${envelope.authTagB64},
      ${envelope.keyVersion},
      ${envelope.keyHintLast4},
      ${cliCommandRef},
      ${status},
      now(),
      now()
    )
    ON CONFLICT (owner_auth_id, provider) DO UPDATE SET
      auth_mode        = EXCLUDED.auth_mode,
      ciphertext_b64   = EXCLUDED.ciphertext_b64,
      iv_b64           = EXCLUDED.iv_b64,
      auth_tag_b64     = EXCLUDED.auth_tag_b64,
      key_version      = EXCLUDED.key_version,
      key_hint_last4   = EXCLUDED.key_hint_last4,
      cli_command_ref  = EXCLUDED.cli_command_ref,
      status           = EXCLUDED.status,
      last_verified_at = now(),
      updated_at       = now()
    RETURNING provider, key_hint_last4, status
  `;

  return toMaskedConnectionDto(row);
}

/**
 * Lists masked connection DTOs for the authenticated owner. Never selects secret ciphertext columns.
 */
export async function listMaskedUserConnections(sql, ownerAuthId) {
  const rows = await sql`
    SELECT provider, key_hint_last4, status
    FROM studio_private.user_connections
    WHERE owner_auth_id = ${ownerAuthId}::uuid
    ORDER BY provider ASC
  `;
  return rows.map(toMaskedConnectionDto);
}

/**
 * Executes a callback with the decrypted secret strictly scoped to adapter dispatch,
 * guaranteeing the secret is never returned outside the vault boundary.
 */
export async function withDecryptedConnectionSecret(sql, {
  ownerAuthId,
  provider,
  masterKey,
}, adapterFn) {
  const [row] = await sql`
    SELECT owner_auth_id, provider, auth_mode, ciphertext_b64, iv_b64, auth_tag_b64, key_hint_last4, cli_command_ref, status
    FROM studio_private.user_connections
    WHERE owner_auth_id = ${ownerAuthId}::uuid
      AND provider = ${provider}
      AND status = 'connected'
  `;
  if (!row) {
    throw new Error(`No connected BYO credential found for provider=${provider}`);
  }
  if (row.auth_mode === 'cli_subscription') {
    return adapterFn({
      masked: toMaskedConnectionDto(row),
      cliCommandRef: row.cli_command_ref,
      secret: null,
    });
  }
  const secret = decryptByoSecret({
    ciphertextB64: row.ciphertext_b64,
    ivB64: row.iv_b64,
    authTagB64: row.auth_tag_b64,
    masterKey,
    ownerAuthId: row.owner_auth_id,
    provider: row.provider,
  });
  return adapterFn({
    masked: toMaskedConnectionDto(row),
    cliCommandRef: row.cli_command_ref,
    secret,
  });
}
