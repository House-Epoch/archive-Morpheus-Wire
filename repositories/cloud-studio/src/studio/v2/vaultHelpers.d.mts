export type ByoProviderId =
  | 'higgsfield_api_key'
  | 'higgsfield_connector'
  | 'anthropic_api_key'
  | 'openai_api_key'
  | 'cli_subscription';

export type ByoAuthMode = 'api_key' | 'oauth_connector' | 'cli_subscription';

export type MaskedUserConnection = {
  readonly contract: 'studio.user_connection/1';
  readonly connection_id: string;
  readonly owner_auth_id: string;
  readonly provider: ByoProviderId;
  readonly auth_mode: ByoAuthMode | string;
  readonly connected: boolean;
  readonly key_hint_last4: string | null;
  readonly cli_command_ref: string | null;
  readonly status: string;
  readonly last_verified_at: string | null;
  readonly label?: string;
};

export const BYO_PROVIDERS: readonly ByoProviderId[];
export const BYO_PROVIDER_META: Readonly<
  Record<
    ByoProviderId,
    {
      provider: ByoProviderId;
      label: string;
      authMode: ByoAuthMode;
      description: string;
      placeholder: string;
    }
  >
>;
export const FORBIDDEN_WALLET_OR_SECRET_FIELDS: readonly string[];

export function scanForForbiddenVaultOrWalletData(
  payload: unknown,
  path?: string,
): { valid: boolean; violations: Array<{ code: string; jsonPath: string; detail: string }> };

export function sanitizeMaskedConnection(record: Record<string, unknown>): MaskedUserConnection;

export function buildVaultWritePayload(input: {
  provider: ByoProviderId;
  plaintextSecret?: string;
  cliCommandRef?: string;
  label?: string;
}): Record<string, unknown>;

export function formatMaskedHint(connection: MaskedUserConnection | null | undefined): string;
