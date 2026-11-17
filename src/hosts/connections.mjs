import {
  scanForForbiddenByoOrWalletFields,
  validateContract,
} from '@morpheus/contracts';
import {
  ALLOWED_BYO_PROVIDERS,
  ALLOWED_AUTH_MODES,
  normalizeMasterKey,
  upsertUserConnection,
  listMaskedUserConnections,
  withDecryptedConnectionSecret,
} from '../security/byo-vault.mjs';
import { redactSecretString } from '../observability/trace-and-report.mjs';

async function withStudioRoleTx(sql, ownerAuthId, fn) {
  if (!sql) {
    throw new Error('Postgres sql client is required for BYO connections vault');
  }
  if (!ownerAuthId) {
    throw new Error('ownerAuthId is required for RLS-scoped BYO connections vault');
  }
  return sql.begin(async (tx) => {
    await tx.unsafe('SET LOCAL ROLE role_studio_app');
    const claimsJson = JSON.stringify({ sub: ownerAuthId, role: 'authenticated' });
    await tx`SELECT set_config('request.jwt.claims', ${claimsJson}, true)`;
    return fn(tx);
  });
}

/**
 * Resolves the 32-byte AES-256-GCM master key from explicit arg or environment.
 */
export function resolveVaultMasterKey(explicitMasterKey = null) {
  const raw = explicitMasterKey ?? process.env.MORPHEUS_VAULT_MASTER_KEY ?? null;
  if (!raw) {
    throw new Error('BYO vault masterKey is required (pass masterKey or set MORPHEUS_VAULT_MASTER_KEY)');
  }
  return normalizeMasterKey(raw);
}

function defaultAuthModeForProvider(provider) {
  if (provider === 'higgsfield_connector') return 'oauth_connector';
  if (provider === 'cli_subscription') return 'cli_subscription';
  return 'api_key';
}

function assertMaskedDtoSafe(dto) {
  const check = scanForForbiddenByoOrWalletFields(dto);
  if (!check.valid) {
    throw new Error(`BYO DTO safety violation: ${JSON.stringify(check.violations)}`);
  }
  return dto;
}

/**
 * Stores or updates an encrypted BYO credential in `studio_private.user_connections`.
 * Write-only secret intake; returns ONLY the masked DTO.
 */
export async function setByoConnection({
  sql,
  ownerAuthId,
  provider,
  authMode = null,
  plaintextSecret = null,
  cliCommandRef = null,
  masterKey = null,
  keyVersion = 1,
}) {
  if (!ALLOWED_BYO_PROVIDERS.includes(provider)) {
    throw new Error(`Unsupported BYO provider "${provider}"`);
  }
  const resolvedAuthMode = authMode ?? defaultAuthModeForProvider(provider);
  if (!ALLOWED_AUTH_MODES.includes(resolvedAuthMode)) {
    throw new Error(`Unsupported authMode "${resolvedAuthMode}"`);
  }

  const resolvedKey = resolvedAuthMode === 'cli_subscription'
    ? null
    : resolveVaultMasterKey(masterKey);

  if (resolvedAuthMode === 'cli_subscription' && (!cliCommandRef || typeof cliCommandRef !== 'string')) {
    throw new Error('cli_subscription authMode requires a non-empty cliCommandRef');
  }

  const masked = await withStudioRoleTx(sql, ownerAuthId, (tx) =>
    upsertUserConnection(tx, {
      ownerAuthId,
      provider,
      authMode: resolvedAuthMode,
      plaintextSecret,
      cliCommandRef,
      masterKey: resolvedKey,
      keyVersion,
      status: 'connected',
    }),
  );

  return assertMaskedDtoSafe({
    ...masked,
    authMode: resolvedAuthMode,
  });
}

/**
 * Lists masked BYO connections for `ownerAuthId`. Zero plaintext or ciphertext fields.
 */
export async function listByoConnections({ sql, ownerAuthId }) {
  const rows = await withStudioRoleTx(sql, ownerAuthId, (tx) =>
    listMaskedUserConnections(tx, ownerAuthId),
  );
  return rows.map((r) => assertMaskedDtoSafe(r));
}

/**
 * Verifies a stored BYO connection by decrypting strictly inside the vault adapter edge.
 * Never returns or logs the decrypted secret.
 */
export async function verifyByoConnection({
  sql,
  ownerAuthId,
  provider,
  masterKey = null,
  verifyProbeFn = null,
}) {
  if (!ALLOWED_BYO_PROVIDERS.includes(provider)) {
    throw new Error(`Unsupported BYO provider "${provider}"`);
  }

  try {
    const resolvedKey = resolveVaultMasterKey(masterKey);
    const verification = await withStudioRoleTx(sql, ownerAuthId, (tx) =>
      withDecryptedConnectionSecret(
        tx,
        { ownerAuthId, provider, masterKey: resolvedKey },
        async ({ masked, cliCommandRef, secret }) => {
          if (typeof verifyProbeFn === 'function') {
            const probe = await verifyProbeFn({ provider, cliCommandRef, secret });
            return {
              ...masked,
              verified: Boolean(probe?.verified ?? true),
              detail: probe?.detail ? redactSecretString(String(probe.detail)) : 'verified',
            };
          }
          const valid = Boolean(
            (typeof secret === 'string' && secret.trim().length > 0)
            || (typeof cliCommandRef === 'string' && cliCommandRef.trim().length > 0),
          );
          return {
            ...masked,
            verified: valid,
            detail: valid ? 'envelope_decrypted_and_aad_verified' : 'empty_credential',
          };
        },
      ),
    );
    return assertMaskedDtoSafe(verification);
  } catch (err) {
    return assertMaskedDtoSafe({
      provider,
      connected: false,
      verified: false,
      keyHintLast4: null,
      status: 'invalid',
      error: redactSecretString(err?.message ?? 'Verification failed'),
    });
  }
}

/**
 * Revokes/removes a stored BYO credential, wiping encrypted envelope fields via `byo-vault`.
 */
export async function removeByoConnection({ sql, ownerAuthId, provider }) {
  if (!ALLOWED_BYO_PROVIDERS.includes(provider)) {
    throw new Error(`Unsupported BYO provider "${provider}"`);
  }

  const masked = await withStudioRoleTx(sql, ownerAuthId, (tx) =>
    upsertUserConnection(tx, {
      ownerAuthId,
      provider,
      authMode: 'cli_subscription',
      plaintextSecret: null,
      cliCommandRef: null,
      masterKey: null,
      status: 'revoked',
    }),
  );

  return assertMaskedDtoSafe({
    ...masked,
    removed: true,
  });
}

/**
 * Executes an adapter callback with the decrypted BYO credential strictly scoped to memory.
 */
export async function withByoSecretForAdapter({
  sql,
  ownerAuthId,
  provider,
  masterKey = null,
}, adapterFn) {
  const resolvedKey = resolveVaultMasterKey(masterKey);
  return withStudioRoleTx(sql, ownerAuthId, (tx) =>
    withDecryptedConnectionSecret(
      tx,
      { ownerAuthId, provider, masterKey: resolvedKey },
      adapterFn,
    ),
  );
}

/**
 * Projects a masked connection record to a contract-valid `studio.user_connection/1` DTO.
 */
export function toContractUserConnectionDto({
  connectionId = 'conn_local',
  ownerAuthId,
  provider,
  authMode = null,
  status = 'connected',
  keyHintLast4 = null,
  cliCommandRef = null,
  lastVerifiedAt = null,
}) {
  const mappedStatus = status === 'invalid'
    ? 'error'
    : status === 'revoked'
      ? 'disconnected'
      : status;

  const dto = {
    contract: 'studio.user_connection/1',
    connection_id: connectionId,
    owner_auth_id: ownerAuthId,
    provider,
    auth_mode: authMode ?? defaultAuthModeForProvider(provider),
    connected: mappedStatus === 'connected',
    key_hint_last4: keyHintLast4,
    cli_command_ref: cliCommandRef,
    status: mappedStatus,
    last_verified_at: lastVerifiedAt,
  };
  const check = validateContract('studio.user_connection/1', dto);
  if (!check.valid) {
    throw new Error(`Invalid studio.user_connection/1 projection: ${JSON.stringify(check.errors)}`);
  }
  return assertMaskedDtoSafe(dto);
}
