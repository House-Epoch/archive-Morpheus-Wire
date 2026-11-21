/**
 * User-authorized, isolated Stripe integration seam. It does not contact Stripe,
 * manufacture provider IDs, or have access to database/ledger mutation services.
 * Replace with a verified sandbox adapter after credentials are supplied.
 */
export type CheckoutRequest = {
  price_id: string;
  quantity: number;
  mode: 'payment' | 'subscription';
  success_url: string;
  cancel_url: string;
};

export class StripeSandboxStub {
  readonly mode = 'sandbox_stub' as const;

  createCheckoutSession(request: CheckoutRequest) {
    if (!request.price_id || !Number.isSafeInteger(request.quantity) || request.quantity < 1) {
      throw new Error('invalid checkout request');
    }
    for (const url of [request.success_url, request.cancel_url]) {
      if (!['https:', 'http:'].includes(new URL(url).protocol)) throw new Error('invalid return URL');
    }
    return {
      integration_mode: this.mode,
      status: 'credentials_required' as const,
      checkout_session_id: null,
      checkout_url: null,
      payment_verified: false as const,
      can_grant_credits: false as const,
    };
  }

  receiveWebhook() {
    return {
      integration_mode: this.mode,
      status: 'not_verified' as const,
      accepted: false as const,
      can_grant_credits: false as const,
      reason: 'Actual Stripe webhook signing credentials and signature verification are required.',
    };
  }
}
