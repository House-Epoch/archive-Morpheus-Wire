# Refund Policy

> **DRAFT — for qualified-attorney review. This is not legal advice.** This policy
> must be localized for the EU/UK and US states. It describes the credit economy
> designed in PR #98 and applies when paid features are enabled.

**Effective date:** [EFFECTIVE DATE]

This Refund Policy is part of the [Terms of Service](./terms-of-service.md) and
works together with the [Billing Terms](./billing-terms.md).

## 1. Your statutory rights come first

Nothing in this policy limits mandatory consumer-protection rights you may have
under the laws of your country or state. Where those rights conflict with this
policy, **your statutory rights prevail.**

## 2. EU/EEA & UK 14-day right of withdrawal (digital content)

If you are a consumer in the EEA or UK, you generally have the right to withdraw
from a purchase of digital content within **14 days**, **unless** you have
expressly consented to immediate performance and acknowledged that you thereby
**lose** the right of withdrawal.

Because credits and AI generations are **digital content supplied immediately**,
at checkout we ask you to:

> ☐ *I request that [LEGAL ENTITY] begin providing the digital content/credits
> immediately, and I acknowledge that I will lose my 14-day right of withdrawal
> once delivery/performance begins.*

- If you provide this consent and we begin delivery (e.g., credits are added or a
  generation is started), the right of withdrawal **no longer applies** to the
  content already supplied.
- If you have **not** yet consented to immediate delivery, or delivery has not
  begun, you may withdraw within 14 days for a **full refund** of the affected
  purchase. To withdraw, contact **[BILLING EMAIL]** (you may use the model
  withdrawal form **[link]**).

## 3. Credits

- **Unused credits.** Outside the statutory withdrawal scenario above, prepaid
  credits are generally **non-refundable**. As a matter of policy we may, at our
  discretion, refund **unused** credits from a recent purchase on request —
  **[define your voluntary window, e.g., 14 days, unused only]**.
- **Consumed credits.** Credits already spent on generations (including completed
  jobs) are **non-refundable**, because the underlying processing has been
  performed and paid to our providers.
- **Held credits.** Amounts temporarily held for a job that fails or is cancelled
  are automatically **released** back to your balance (see Billing Terms §2) — this
  is not a monetary refund.

## 4. Subscriptions

- You may cancel at any time; cancellation **stops future renewals**.
- Your plan stays active until the end of the current paid month and then changes
  to Pay As You Go. **We do not prorate or refund the remaining current period**
  unless required by law (e.g., a valid withdrawal under §2, or a renewal that
  occurred without legally required notice).
- Credits already in your balance remain available after cancellation.

## 5. How refunds are issued

Approved refunds are returned to your original payment method via **Stripe**.
Processing time depends on Stripe and your bank. We refund in the original currency;
we are not responsible for currency-conversion differences or bank fees.

## 6. Errors and duplicate charges

If you were charged incorrectly or twice, contact **[BILLING EMAIL]** and we will
investigate and correct genuine errors.

## 7. Chargebacks

Please contact us **before** disputing a charge with your bank so we can resolve it
directly. Chargebacks filed in bad faith may lead to suspension.

## 8. How to request a refund or withdraw

Email **[BILLING EMAIL]** with your account email, the transaction, and the reason.
We will respond within the time required by law.

> **Implementation note (remove before publishing):** PR #98 currently implements
> credit-hold release but **no monetary refund or subscription-proration code
> path, and no Stripe refund/dispute webhook handling**. Until those exist,
> statutory refunds/withdrawals must be honored **manually** via Stripe. This gap
> is tracked in the [compliance assessment](./compliance-assessment.md) and should
> be closed before EU/UK sales.
