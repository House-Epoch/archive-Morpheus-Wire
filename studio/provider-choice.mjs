// Which media provider a job runs on (Nik, D2): the provider selected in the person's account (studio_prefs.payer, set by the
// Studio's provider picker through POST /studio-api/providers/payer), unless the person or the API caller names one.
// What reaches Morpheus Wire media is the `provider` argument of prepare_wave_item / prepare_provider_job:
//   'wallet'     -> provider: 'morpheus_wallet': Morpheus Wire's own hosted routes (the Morpheus Wallet). Named, because a call with no
//                   provider runs on the account's selection, which Morpheus Wire reads itself (a person who names the Wallet gets it).
//   'higgsfield' -> provider: 'higgsfield' (the person's connected Higgsfield account).
//   'runway'     -> provider: 'runway' (the person's connected Runway account; the media service must accept it).
// Nothing here prices, holds or tracks payment.

export const PROVIDERS = ['wallet', 'higgsfield', 'runway'];
export const PROVIDER_NAMES = { wallet: 'Morpheus Wallet', higgsfield: 'Higgsfield', runway: 'Runway' };

/** The provider a job runs on: the one named (when it is a known provider), else the account's selection, else the wallet. */
export function resolveProvider(named, selected) {
  if (PROVIDERS.includes(named)) return named;
  return PROVIDERS.includes(selected) ? selected : 'wallet';
}

/** The fields a Morpheus Wire media call carries for this provider: { provider }, with the wallet named morpheus_wallet; none when unknown. */
export function providerArg(provider) {
  if (provider === 'wallet') return { provider: 'morpheus_wallet' };
  return provider && PROVIDERS.includes(provider) ? { provider } : {};
}

const AUTH = /not[_ ]connected|unauthori[sz]ed|forbidden|auth|grant|token|expired|reconnect|credential|sign[_ -]?in/i;
const UNSUPPORTED = /not[_ ]supported|unsupported|unknown[_ ]provider|invalid[_ ]provider|provider.*(const|enum|allowed|invalid)/i;

/**
 * A refusal that is about the provider (its connection or sign-in, or a provider the media service does not take), in words
 * that name the fix; null for any other failure. Never a gate: it only explains a refusal that already happened.
 */
export function providerFix(code, provider = 'wallet') {
  const text = String(code ?? '');
  if (!text) return null;
  const name = PROVIDER_NAMES[provider] ?? 'the selected provider';
  if (provider !== 'wallet' && UNSUPPORTED.test(text)) {
    return `${name} cannot make this yet. Switch to Morpheus Wallet or Higgsfield in the provider picker, or name one of them, and run it again.`;
  }
  if (AUTH.test(text)) {
    return provider === 'wallet'
      ? 'The Morpheus Wallet route refused the sign-in. Sign in again, or switch to a connected provider in the provider picker, and run it again.'
      : `${name} is the provider selected for this account and it is not connected (or its sign-in ran out). Connect ${name} on the Connectors page, or switch to Morpheus Wallet in the provider picker, and run it again.`;
  }
  return null;
}
