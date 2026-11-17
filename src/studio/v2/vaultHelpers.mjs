export const BYO_PROVIDERS = Object.freeze([
  'higgsfield_api_key',
  'higgsfield_connector',
  'anthropic_api_key',
  'openai_api_key',
  'cli_subscription',
]);

export const BYO_PROVIDER_META = Object.freeze({
  higgsfield_api_key: {
    provider: 'higgsfield_api_key',
    label: 'Higgsfield API Key',
    authMode: 'api_key',
    description: 'Direct BYO API key for Nano Banana 2.1, Seedance 2.5, and Text2Speech v2.',
    placeholder: 'hf_...',
  },
  higgsfield_connector: {
    provider: 'higgsfield_connector',
    label: 'Higgsfield Connector',
    authMode: 'oauth_connector',
    description: 'Connected Higgsfield account session (no platform wallet or credit ledger).',
    placeholder: 'Connector session token',
  },
  anthropic_api_key: {
    provider: 'anthropic_api_key',
    label: 'Anthropic API Key',
    authMode: 'api_key',
    description: 'BYO Claude key for two-step Class Lexicon and Time Graph comprehension.',
    placeholder: 'sk-ant-...',
  },
  openai_api_key: {
    provider: 'openai_api_key',
    label: 'OpenAI API Key',
    authMode: 'api_key',
    description: 'BYO OpenAI key for compatible LLM / Whisper ASR inspection steps.',
    placeholder: 'sk-...',
  },
  cli_subscription: {
    provider: 'cli_subscription',
    label: 'External CLI Subscription',
    authMode: 'cli_subscription',
    description: 'Local CLI subscription profile reference (e.g. claude, codex, gemini).',
    placeholder: 'claude --profile work',
  },
});

export const FORBIDDEN_WALLET_OR_SECRET_FIELDS = Object.freeze([
  'wallet',
  'wallet_balance',
  'walletId',
  'credit_balance',
  'credits',
  'credit_ledger',
  'creditLedger',
  'credit_limit',
  'creditLimit',
  'budget_ceiling',
  'budgetCeiling',
  'pricing_ceiling',
  'pricingCeiling',
  'monthly_spend_cap',
  'spend_cap',
  'api_key',
  'apiKey',
  'secret',
  'access_token',
  'accessToken',
  'refresh_token',
  'refreshToken',
  'plaintext_secret',
  'raw_key',
  'ciphertext_b64',
  'iv_b64',
  'auth_tag_b64',
]);

const SECRET_VALUE_PREFIXES = [
  /sk-ant-[A-Za-z0-9_-]{8,}/,
  /sk-[A-Za-z0-9_-]{16,}/,
  /hf_[A-Za-z0-9_-]{12,}/,
  /Bearer\s+[A-Za-z0-9._-]{16,}/i,
];

/**
 * Scans any UI state, DTO, or activity entry to ensure zero plaintext API keys,
 * ciphertext envelopes, or wallet/credit-ledger fields ever enter frontend state.
 */
export function scanForForbiddenVaultOrWalletData(payload, path = '$') {
  const violations = [];

  function walk(node, curPath) {
    if (typeof node === 'string') {
      for (const rx of SECRET_VALUE_PREFIXES) {
        if (rx.test(node)) {
          violations.push({
            code: 'plaintext_secret_leak',
            jsonPath: curPath,
            detail: 'Plaintext API key or bearer token value is forbidden in UI state or logs',
          });
        }
      }
      return;
    }
    if (Array.isArray(node)) {
      node.forEach((item, idx) => walk(item, `${curPath}[${idx}]`));
      return;
    }
    if (node && typeof node === 'object') {
      for (const [key, val] of Object.entries(node)) {
        if (FORBIDDEN_WALLET_OR_SECRET_FIELDS.includes(key)) {
          violations.push({
            code:
              key.includes('credit') || key.includes('wallet') || key.includes('ceiling') || key.includes('budget') || key.includes('spend')
                ? 'forbidden_wallet_or_ledger_field'
                : 'forbidden_secret_field',
            jsonPath: `${curPath}.${key}`,
            detail: `Field "${key}" is forbidden on 100% BYO studio.user_connection/1 projections`,
          });
        }
        walk(val, `${curPath}.${key}`);
      }
    }
  }

  walk(payload, path);
  return { valid: violations.length === 0, violations };
}

/**
 * Normalizes a server response row into a strict masked `studio.user_connection/1` DTO.
 * Drops any unexpected or forbidden fields.
 */
export function sanitizeMaskedConnection(record) {
  if (!record || typeof record !== 'object') {
    throw new TypeError('Connection record must be an object');
  }
  const provider = String(record.provider ?? '');
  if (!BYO_PROVIDERS.includes(provider)) {
    throw new RangeError(`Unsupported BYO provider "${provider}"`);
  }

  const rawHint = record.key_hint_last4 ?? record.keyHintLast4 ?? null;
  const safeHint = typeof rawHint === 'string' && rawHint.trim().length > 0
    ? rawHint.trim().slice(-4)
    : null;

  const status = String(record.status ?? (record.connected ? 'connected' : 'disconnected'));
  const connected = typeof record.connected === 'boolean' ? record.connected : status === 'connected';
  const authMode = String(
    record.auth_mode ??
      record.authMode ??
      BYO_PROVIDER_META[provider]?.authMode ??
      'api_key',
  );

  const dto = {
    contract: 'studio.user_connection/1',
    connection_id: String(record.connection_id ?? record.connectionId ?? ''),
    owner_auth_id: String(record.owner_auth_id ?? record.ownerAuthId ?? ''),
    provider,
    auth_mode: authMode,
    connected,
    key_hint_last4: safeHint,
    cli_command_ref: typeof (record.cli_command_ref ?? record.cliCommandRef) === 'string'
      ? String(record.cli_command_ref ?? record.cliCommandRef).trim() || null
      : null,
    status,
    last_verified_at: record.last_verified_at ?? record.lastVerifiedAt ?? null,
  };

  if (typeof record.label === 'string' && record.label.trim().length > 0) {
    dto.label = record.label.trim();
  }
  return Object.freeze(dto);
}

/**
 * Builds a write-only payload for adding or rotating a BYO connection.
 * Never persists the raw secret in browser storage or returns it in UI state.
 */
export function buildVaultWritePayload({ provider, plaintextSecret = '', cliCommandRef = '', label = '' }) {
  if (!BYO_PROVIDERS.includes(provider)) {
    throw new RangeError(`Unsupported BYO provider "${provider}"`);
  }
  const meta = BYO_PROVIDER_META[provider];
  if (meta.authMode === 'cli_subscription') {
    const cleanRef = String(cliCommandRef ?? '').trim();
    if (!cleanRef) {
      throw new Error('CLI subscription profile command reference is required.');
    }
    return {
      provider,
      auth_mode: 'cli_subscription',
      cli_command_ref: cleanRef,
      ...(label.trim() ? { label: label.trim() } : {}),
    };
  }
  const secret = String(plaintextSecret ?? '').trim();
  if (!secret || secret.length < 6) {
    throw new Error(`Enter a valid ${meta.label} value.`);
  }
  return {
    provider,
    auth_mode: meta.authMode,
    plaintext_secret: secret,
    ...(label.trim() ? { label: label.trim() } : {}),
  };
}

/**
 * Formats a masked credential hint for display (e.g., `••••1a2b`).
 */
export function formatMaskedHint(connection) {
  if (!connection) return 'Not configured';
  if (connection.auth_mode === 'cli_subscription') {
    return connection.cli_command_ref ? `CLI: ${connection.cli_command_ref}` : 'CLI profile configured';
  }
  if (connection.key_hint_last4) {
    return `••••${connection.key_hint_last4}`;
  }
  return connection.connected ? 'Connected' : 'Not configured';
}
