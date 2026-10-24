// The account a wave's generations bill to: the Studio's Pay With choice, stored on the wave at request time and copied onto each of its
// jobs at prepare. Missing (null) is today's behaviour: the owner's provider connection. Nothing here moves money; it only refuses.
export const PAYERS = Object.freeze(['higgsfield', 'wallet', 'runway']);

const refusal = (code, status, details = {}) => Object.assign(Error(code), { status, category: 'invalid_input', details: { reason: code, ...details } });

// Dispatch gate (before the claim, so nothing is submitted or spent). Morpheus Wire has no wallet or platform-key billing path, so a
// wallet payer is refused rather than billed to the owner's connection; a runway payer is refused until Runway waves exist.
export function assertPayer(payer, provider) {
  if (payer == null) return;
  if (payer === 'runway') throw refusal('runway_not_supported_yet', 501, { payer });
  if (payer === 'wallet') throw refusal('wallet_billing_not_supported_for_waves', 501, { payer });
  if (payer === 'higgsfield' && provider === 'higgsfield') return;
  throw refusal('payer_provider_mismatch', 409, { payer, provider });
}
