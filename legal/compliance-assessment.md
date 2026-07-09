# Compliance Assessment — Morpheus Wire External Beta

> **Not legal advice.** This is an engineer's research assessment to help you
> scope risk and prioritize work before opening a global, paid external beta. It
> is **not** a legal opinion. Have a qualified attorney (privacy + consumer +
> tax) review the conclusions and the accompanying documents in `legal/`.

**Prepared:** [DATE] · **Scope:** Morpheus Wire (React + FastAPI, Supabase, Railway)
opening to a global paid beta.

## 1. Executive summary

Opening Morpheus Wire to strangers, worldwide, for money raises four obligation
clusters that the codebase did not previously address: **(1) privacy law**
(GDPR/UK GDPR/CCPA-CPRA), **(2) AI-content safety & IP**, **(3) consumer
protection** for paid digital goods, and **(4) tax** on cross-border digital
sales. This branch ships the legal documents and (in follow-up commits) the
privacy controls and sign-up consent gate. The credit-economy itself lives in the
**unmerged PR #98**; the billing-specific compliance wiring is deferred until that
merges.

**Highest-priority risks (do before launch):**

1. **AI-content harms** — image/video generation can be abused for CSAM, NCII, and
   non-consensual deepfakes. This is existential (criminal + platform liability).
   Mitigation: the [AUP](./acceptable-use-policy.md), an in-product report path, a
   moderation/abuse stance, and CSAM reporting to NCMEC.
2. **No data-subject mechanism** — GDPR/CCPA require deletion & access/portability.
   Mitigation: the `DELETE /api/account` + `GET /api/account/export` endpoints and
   the consent record (this PR's code commits).
3. **Undisclosed third-party AI processing** — user content is sent to xAI/OpenAI/
   Replicate with no notice/consent. Mitigation: Privacy Policy §4–5, the Cookie &
   AI notice, and the in-product AI disclosure + sign-up consent gate.
4. **Tax on cross-border digital sales** — as **seller of record** you owe VAT/GST/
   sales tax from the first applicable sale; deferring "reporting" does not defer
   liability. Mitigation: enable Stripe Tax + register (EU non-Union OSS, UK VAT)
   before meaningful EU/UK volume.

## 2. Data map

| Data | Where stored | Shared with |
|------|--------------|-------------|
| Account/identity (email, name) | Supabase (auth + DB) | Supabase |
| Beta/contact requests | Supabase (`beta_signups`, `contact_requests`) | Supabase |
| Inputs (prompts, scripts, uploads) | Supabase Storage (`project-assets/{user_id}/…`) + DB | **xAI, OpenAI, Replicate** (for generation), Supabase |
| Outputs (generated media) | Supabase Storage + DB | Supabase |
| Projects/memberships | Supabase (`screenwire_projects`, memberships, `user_projects`) | Supabase |
| Usage/cost telemetry | Supabase (`screenwire_usage_jobs`, `screenwire_token_usage`, daily rollups) + server traces | Supabase; OpenTelemetry backend |
| Payment/transaction data *(when #98 lands)* | Stripe; order/wallet tables | **Stripe** |
| Audit log | `screenwire_admin_audit_log` | internal |

**Subprocessors:** xAI (Grok), OpenAI, Replicate, Supabase, Railway, Stripe.
Mirrored in [Privacy Policy](./privacy-policy.md) §5 and [DPA](./dpa.md) Annex III.

## 3. Obligations matrix

| Requirement | GDPR / UK GDPR (EEA/UK users) | CCPA/CPRA (California) | Status / where |
|---|---|---|---|
| Privacy notice | Yes (Arts. 13–14) | Yes (notice at collection) | [privacy-policy.md](./privacy-policy.md) |
| Lawful basis / purpose limitation | Yes (Art. 6) | N/A (notice + opt-out model) | privacy-policy §3 |
| Consent for non-essential processing | Where applicable | — | sign-up consent gate (code) |
| Access & portability | Yes | Yes (right to know) | `GET /api/account/export` |
| Erasure | Yes | Yes (delete) | `DELETE /api/account` |
| Correction | Yes | Yes | profile edit + contact |
| Opt-out of sale/share | N/A | Yes — **we state we do not sell/share** | privacy-policy §9 |
| Subprocessors + transfers | Yes (SCCs) | Service-provider terms | privacy-policy §5–6, DPA |
| Retention schedule | Yes | Yes | privacy-policy §7 |
| Children | 18+ gate | <16 sale restriction (we don't sell) | ToS §1, privacy §11 |
| EU/UK representative | If no EU/UK establishment (Art. 27) | — | `[EU REP]` / `[UK REP]` |
| Breach notification | 72h to authority | AG/consumer per statute | SECURITY.md + internal runbook **[to define]** |

## 4. Liability hot-spots & mitigations

**(a) AI-generated content (highest).** Generation of CSAM, NCII, or
non-consensual deepfakes/likenesses carries criminal and civil exposure and
platform-trust risk. *Mitigations:* explicit prohibitions ([AUP](./acceptable-use-policy.md)),
user attestation of rights, an abuse-report channel, a takedown/enforcement
process, CSAM reporting to NCMEC, and (recommended) input/output moderation and
logging sufficient to respond to law-enforcement requests. **Action:** define a
written moderation/trust-&-safety procedure.

**(b) IP of inputs/outputs + provider training.** Users may submit infringing
inputs or rely on infringing outputs; providers may use submitted content to
train. *Mitigations:* ToS §5–6 (user rights/responsibility, "no guarantee of
originality"), AUP IP rules. **Action:** verify and document each provider's
**training/retention terms** (xAI, OpenAI, Replicate) and whether opt-out is
needed; reflect in the subprocessor list.

**(c) Privacy & international transfers.** US processing of EEA/UK data needs SCCs
+ transfer risk assessment. *Mitigations:* privacy-policy §6, DPA §6. **Action:**
execute provider DPAs/SCCs; appoint EU/UK Art. 27 representatives.

**(d) Consumer protection (paid digital goods).**
- **EU/UK 14-day withdrawal** for digital content requires the **immediate-access
  waiver** to be collected at purchase; otherwise refunds are owed. *Mitigation:*
  [refund-policy.md](./refund-policy.md) + the waiver UI (deferred to #98 wiring).
- **Auto-renewing subscriptions** are regulated (e.g., California **ARL**, EU
  consumer law): clear pre-purchase disclosure, consent, renewal reminders, and
  **easy cancellation**. *Mitigation:* billing-terms §4 + disclosure/cancel UI
  (deferred to #98 wiring).
- **Gap:** PR #98 currently has **no monetary-refund or proration code path and no
  Stripe refund/dispute webhook**. **Action:** build a refund path (or honor
  refunds manually via Stripe) **before** EU/UK sales.

**(e) Tax / VAT / sales tax.** As **seller of record**, you owe indirect tax where
obligations arise. **EU/UK B2C digital VAT has effectively no registration
threshold for non-established sellers — liability accrues from the first EU/UK
sale.** US states tax SaaS/digital goods above economic-nexus thresholds.
Deferring the "reporting mechanism" does **not** defer the liability. *Mitigations:*
billing-terms §8 (tax may be added). **Action (high):** enable **Stripe Tax**
(auto-calculate + collect) and register (**EU non-Union OSS**, **UK VAT**, relevant
US states) before meaningful volume.

**(f) Economy mechanics.** Credits are **non-refundable to cash**, currently have
**no expiry/rollover** (good — avoids gift-card/escheat issues, but if you add
expiry it becomes a regulated disclosure), and the **0.01-credit settlement
marker** is a real (tiny) debit worth disclosing. Holds (estimated + 20% buffer,
reconciled to actual) should be described so users understand pending vs. final
charges — covered in billing-terms §2.

## 5. Site economics & margin view (from PR #98)

Pricing is **cost-plus**: charged credits = provider API cost × (1 + per-tier
markup). 1 credit ≈ US$1 of provider spend (convention, not a coded constant).

| Plan | $/mo | Incl. credits | Markup | Gross margin on usage* |
|------|------|---------------|--------|------------------------|
| Pay As You Go | 0 | 0 | 1.75× | ~43% of charge (+ per-job fees $3.99–$29.99) |
| Trial | 0 | 5 | 1.75× | invite-only; capped at 30 frames → ≤ ~$5 exposure |
| Starter | 24.99 | 35 | 1.50× | ~33% of usage charge |
| Creator | 44.99 | 65 | 1.35× | ~26% of usage charge |
| Pro | 69.99 | 100 | 1.25× | ~20% of usage charge |

\*Margin on the **usage markup** only; *(markup)/(1+markup)* of each generation
charge is gross margin before Stripe fees (~2.9%+$0.30) and **the tax you owe as
seller of record**. Subscription credit grants are a cost center if heavily used;
the markup is thinnest on the highest tier (Pro 1.25×), so a power user on Pro can
compress margin — model worst-case usage per tier. Credit packs carry volume
bonuses (Spark $4.99/5cr → Supernova $99.99/175cr), i.e. effective per-credit price
falls from ~$1.00 to ~$0.57; ensure pack pricing still covers cost×markup at the
bonus rate.

**Trial cost exposure:** invite-gated, 5 credits + 30-frame cap ⇒ bounded (~$5)
per invited user; the main risk is invite-abuse/multi-account — gate accordingly.

## 6. Open action items

1. **Entity/brand reconciliation** — code references both `morpheuswire.io` and
   `houseepoch.com`; confirm the legal entity and fill all `[PLACEHOLDER]` values.
2. **Appoint EU & UK representatives** (Art. 27) if no EEA/UK establishment.
3. **Execute provider DPAs/SCCs** and document **training/retention/opt-out** for
   xAI, OpenAI, Replicate.
4. **Tax:** enable Stripe Tax; register EU non-Union OSS + UK VAT + US nexus states.
5. **Refund mechanism:** implement (or operationalize manual) refunds + the EU/UK
   withdrawal waiver before EU/UK sales.
6. **Trust & Safety:** written moderation, takedown, and CSAM/NCMEC procedures.
7. **Breach runbook:** 72-hour notification process.

## 7. Prioritized roadmap

- **P0 (pre-launch):** Privacy Policy + ToS + AUP live and **accepted at sign-up**;
  delete/export working; AI-processing disclosure shown; entity/placeholders
  resolved; attorney sign-off.
- **P1 (before EU/UK paid volume):** Stripe Tax + VAT registrations; withdrawal
  waiver + auto-renewal disclosures (with #98); refund path; provider DPAs/SCCs +
  EU/UK reps.
- **P2:** moderation tooling, breach runbook automation, DPA execution for
  business customers, periodic subprocessor review.

## 8. Pre-launch gate (must be true before opening the beta)

- [ ] Entity confirmed; all `[PLACEHOLDER]` values filled.
- [ ] Privacy Policy, ToS, AUP, Billing & Refund live and linked in-product.
- [ ] Sign-up **hard-gates** on ToS + Privacy + AI-disclosure acceptance (recorded, versioned).
- [ ] `DELETE /api/account` and `GET /api/account/export` working; audit log pseudonymized; financial records retained.
- [ ] AI-processing disclosure shown before upload/generation.
- [ ] (If billing live) Stripe Tax on; withdrawal waiver + auto-renewal disclosure + easy cancel; refund path.
- [ ] Attorney sign-off.
