# Privacy Policy

> **DRAFT — for qualified-attorney review. This is not legal advice.** This
> policy is a starting template tailored to Morpheus Wire and must be reviewed
> and adapted by a lawyer (including localization for the EU/UK and US states)
> before you rely on it.

**Effective date:** [EFFECTIVE DATE]
**Last updated:** [EFFECTIVE DATE]

This Privacy Policy explains how **[LEGAL ENTITY]** ("**we**," "**us**") collects,
uses, shares, and protects personal data when you use Morpheus Wire (the
"**Service**"). It is designed to meet our obligations under the EU GDPR, the UK
GDPR, and the California Consumer Privacy Act as amended by the CPRA, among other
laws.

## 1. Who we are (controller)

For users in the EEA/UK, **[LEGAL ENTITY]** is the **controller** of your
personal data, except where we act as a **processor** on behalf of a business
customer (see our [Data Processing Addendum](./dpa.md)).

- **Controller:** [LEGAL ENTITY], [ADDRESS]
- **Privacy contact:** [PRIVACY EMAIL]
- **EU representative (Art. 27 GDPR):** [EU REP]
- **UK representative:** [UK REP]
- **Data Protection Officer (if appointed):** [DPO / "not required"]

## 2. The data we collect

| Category | Examples | Source |
|----------|----------|--------|
| **Account & identity** | email address, display name, authentication identifiers | you / Supabase Auth |
| **Beta & contact requests** | email, name, company, stated interest, role | you (signup/contact form) |
| **Your content (Inputs)** | text prompts, scripts, uploaded images/video/audio | you |
| **Generated content (Outputs)** | images, video, audio, and project artifacts you generate | created by the Service |
| **Project & collaboration data** | project names, memberships, team roles | you / collaborators |
| **Usage & telemetry** | feature events, generation jobs, model/token usage and estimated cost, timestamps, approximate device/browser info, server-side traces (OpenTelemetry) | automatically |
| **Support communications** | messages, feedback you submit | you |
| **Payment data** *(when paid features are enabled)* | billing identifiers, transaction records; card details are entered directly with **Stripe** and are **not stored on our servers** | you / Stripe |

We do not intentionally collect special-category data. Please do not upload
content containing others' sensitive personal data without a lawful basis.

## 3. How we use your data and our legal bases (GDPR Art. 6)

| Purpose | Legal basis |
|---------|-------------|
| Provide the Service, your account, projects, and generations | Performance of a contract (Art. 6(1)(b)) |
| Process your Inputs through AI providers to produce Outputs (Section 5) | Performance of a contract |
| Process payments, prevent fraud, keep financial/tax records | Contract; legal obligation (Art. 6(1)(c)); legitimate interests |
| Secure the Service, prevent abuse, enforce our terms | Legitimate interests (Art. 6(1)(f)) |
| Improve and debug the Service | Legitimate interests |
| Send service/transactional messages | Contract / legitimate interests |
| Marketing emails (if any) | Consent, where required (Art. 6(1)(a)) |
| Comply with law and respond to lawful requests | Legal obligation |

Where we rely on consent, you may withdraw it at any time without affecting prior
processing.

## 4. AI processing — important disclosure

To generate Outputs, **your Inputs (including prompts, scripts, and any media you
upload) are transmitted to and processed by third-party AI providers** (see
Section 6). For example, audio may be sent for transcription and prompts/media
are sent to image/video/text models. Do not submit content you are not permitted
to share with these providers. We surface this disclosure in-product before you
generate or upload.

## 5. Who we share data with (subprocessors & recipients)

We do not sell your personal data. We share it with vendors who process it on our
behalf under contract, and only as needed to run the Service:

| Recipient | Role / what they receive | Purpose |
|-----------|--------------------------|---------|
| **xAI (Grok)** | prompts, and media you submit for generation | text/image/video generation |
| **OpenAI** | audio/text you submit (e.g., for transcription) | transcription / model features |
| **Replicate** | prompts/media submitted to hosted models | image/video generation |
| **Supabase** | account, database records, stored files | auth, database, file storage |
| **Railway** | application traffic/processing | hosting/infrastructure |
| **Stripe** *(when billing is enabled)* | billing identifiers, payment/transaction data | payment processing (Stripe is an independent controller for its own purposes) |

We will keep an up-to-date subprocessor list and verify each provider's data
handling (including whether your content may be used to train their models — see
the [compliance assessment](./compliance-assessment.md) action items). We may also
disclose data to comply with law, enforce our agreements, or in a corporate
transaction (with notice where required).

## 6. International transfers

We and our subprocessors may process data in the United States and elsewhere.
Where we transfer personal data out of the EEA/UK, we rely on appropriate
safeguards such as the **EU Standard Contractual Clauses** (and the UK Addendum)
or an adequacy decision. Contact us for more information about these safeguards.

## 7. Data retention

We keep personal data only as long as needed for the purposes above:

- **Account & content:** until you delete the content/your account, plus a short
  period in backups.
- **Financial/transaction records:** retained as required by tax and accounting
  law (commonly up to **[7] years**), even after account deletion.
- **Security/audit logs:** retained for a limited period; where they reference a
  deleted user, identifiers are **pseudonymized/redacted** rather than retained
  in identifiable form, under our legitimate-interest/legal-obligation basis.

## 8. Your rights

Depending on where you live, you may have the right to **access**, **correct**,
**delete**, **export/port**, **restrict**, or **object to** processing of your
personal data, and to **withdraw consent**. You can exercise the core rights
directly in-product:

- **Export:** Account settings → *Download my data*, or `GET /api/account/export`.
- **Delete:** Account settings → *Delete my account*, or `DELETE /api/account`.

You may also email **[PRIVACY EMAIL]**. We will respond within the time required
by law (generally one month under GDPR; 45 days under CCPA). You may lodge a
complaint with your supervisory authority (EEA/UK) — but we'd appreciate the
chance to help first.

## 9. California privacy (CCPA/CPRA)

In the prior 12 months we collected the categories described in Section 2 for the
business purposes in Section 3, and disclosed them to the service providers in
Section 5. **We do not "sell" or "share" personal information** as those terms are
defined under the CPRA, and we do not knowingly process the data of consumers
under 16 for sale/sharing. California residents may exercise the rights to know,
delete, correct, and opt out, and not to be discriminated against for exercising
them. You may use an authorized agent.

## 10. Cookies and similar technologies

We use only **functional/authentication** session identifiers needed to run the
Service and server-side telemetry; we do **not** use advertising cookies or
third-party analytics trackers. See the [Cookie & AI Notice](./cookie-and-ai-notice.md).

## 11. Children

The Service is for users **18+**. We do not knowingly collect data from children.
If you believe a child has provided us data, contact [PRIVACY EMAIL] and we will
delete it.

## 12. Security

We use technical and organizational measures appropriate to the risk (encryption
in transit, access controls, least-privilege service credentials). No method is
100% secure; see [SECURITY.md](../SECURITY.md) to report vulnerabilities.

## 13. Changes

We will post changes here and update the "Last updated" date; for material
changes we will provide additional notice where required.

## 14. Contact

**[LEGAL ENTITY]** — [ADDRESS] — [PRIVACY EMAIL]
EU representative: [EU REP] · UK representative: [UK REP]
