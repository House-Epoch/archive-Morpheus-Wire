/**
 * 100% BYO `studio.user_connection/1` contract helpers & redaction guards.
 * Enforces zero wallet / credit-ledger / pricing-ceiling / plaintext-secret fields.
 */

export const BYO_PROVIDERS = Object.freeze([
  'higgsfield_api_key',
  'higgsfield_connector',
  'anthropic_api_key',
  'openai_api_key',
  'cli_subscription',
]);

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
 * Checks an object recursively for forbidden wallet/credit-ledger/pricing-ceiling/secret keys or secret prefixes.
 * @param {unknown} payload
 * @param {string} [path='$']
 * @returns {{ valid: boolean, violations: Array<{ code: string, jsonPath: string, detail: string }> }}
 */
export function scanForForbiddenByoOrWalletFields(payload, path = '$') {
  const violations = [];

  function walk(node, curPath) {
    if (typeof node === 'string') {
      for (const rx of SECRET_VALUE_PREFIXES) {
        if (rx.test(node)) {
          violations.push({
            code: 'plaintext_secret_leak',
            jsonPath: curPath,
            detail: 'Plaintext API key or bearer token value is forbidden in wire DTOs',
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
            code: key.includes('credit') || key.includes('wallet') || key.includes('ceiling') || key.includes('budget') || key.includes('spend')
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
 * Projects a stored vault row into a strict masked `studio.user_connection/1` DTO.
 * Never returns plaintext secrets, ciphertext, or wallet/ledger fields.
 * @param {Record<string, unknown>} record
 */
export function projectMaskedUserConnection(record) {
  if (!record || typeof record !== 'object') {
    throw new TypeError('Connection record must be an object');
  }
  if (!BYO_PROVIDERS.includes(String(record.provider))) {
    throw new RangeError(`Unsupported BYO provider "${record.provider}"`);
  }

  const rawHint = record.key_hint_last4 ?? record.keyHintLast4 ?? null;
  const safeHint = typeof rawHint === 'string' && rawHint.length > 0
    ? rawHint.slice(-4)
    : null;

  const status = record.status ?? (record.connected ? 'connected' : 'disconnected');
  const connected = typeof record.connected === 'boolean'
    ? record.connected
    : status === 'connected';

  const dto = {
    contract: 'studio.user_connection/1',
    connection_id: String(record.connection_id ?? record.connectionId ?? ''),
    owner_auth_id: String(record.owner_auth_id ?? record.ownerAuthId ?? ''),
    provider: String(record.provider),
    auth_mode: String(
      record.auth_mode ??
        record.authMode ??
        (record.provider === 'higgsfield_connector'
          ? 'oauth_connector'
          : record.provider === 'cli_subscription'
            ? 'cli_subscription'
            : 'api_key'),
    ),
    connected,
    key_hint_last4: safeHint,
    cli_command_ref: record.cli_command_ref ?? record.cliCommandRef ?? null,
    status: String(status),
    last_verified_at: record.last_verified_at ?? record.lastVerifiedAt ?? null,
  };

  if (record.label !== undefined) {
    dto.label = String(record.label);
  }
  return dto;
}
