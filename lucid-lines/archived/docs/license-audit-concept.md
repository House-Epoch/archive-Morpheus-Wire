# Lucid Lines AI — License Audit (Concept Phase)
**Agent:** Lex | **Date:** 2026-03-12 | **Phase:** Concept

---

## Dependency Scan — POC Node Modules (30 packages)

| Package | License | Risk |
|---------|---------|------|
| pdf-parse | MIT | ✓ Clear |
| sharp | Apache-2.0 | ✓ Clear |
| typescript | Apache-2.0 | ✓ Clear |
| zod | MIT | ✓ Clear |
| tsx | MIT | ✓ Clear |
| protobufjs | BSD-3-Clause | ✓ Clear (attribution required) |
| roarr | BSD-3-Clause | ✓ Clear (attribution required) |
| tar | BlueOak-1.0.0 | ✓ Clear (OSI-approved permissive) |
| yallist | BlueOak-1.0.0 | ✓ Clear |
| semver | ISC | ✓ Clear (MIT-equivalent) |
| wrappy | ISC | ✓ Clear |
| type-fest | MIT OR CC0-1.0 | ✓ Clear (dual-licensed, user chooses) |
| rc | BSD-2-Clause OR MIT OR Apache-2.0 | ✓ Clear (user chooses) |
| webidl-conversions | BSD-2-Clause | ✓ Clear |
| Adobe CMaps (via pdf.js) | BSD-3-Clause equivalent | ✓ Clear (attribution required) |
| All remaining 15 packages | MIT | ✓ Clear |

**GPL contamination: NONE detected.**

---

## Risk Findings

### P1 — Copyright Exposure in POC Test Assets
The POC includes two commercially copyrighted screenplays as test files:
- `batman-begins.pdf` — Warner Bros. property
- `inglourious-basterds.pdf` — The Weinstein Company / Universal property

These **must not ship to production** in any form. The production platform should also implement a user-facing disclaimer: uploading copyrighted scripts without authorization may violate copyright law (17 U.S.C. § 106, DMCA). A clear Terms of Service accepting user responsibility for uploaded content is required before launch.

**Remediation:** Remove test PDFs before Railway deployment. Add ToS clause covering uploaded content ownership.

### P2 — AI Processing Disclosure (GDPR + Anthropic ToS)
The AI Copilot feature sends user story content to the Anthropic Claude API. Per Anthropic's API Terms of Service (March 2024), Anthropic does not train on API data by default. However, GDPR Article 13 requires disclosure to EU users that their content is processed by a third-party AI system. A privacy policy and data processing disclosure are required before serving EU users.

**Remediation:** Privacy policy disclosing Anthropic as a sub-processor. Consider offering EU users an opt-out of AI features or a data residency option.

### P3 — Apache-2.0 Patent Clause (Low Risk)
Both `sharp` (image processing) and `typescript` are Apache-2.0 licensed. Apache-2.0 Section 3 terminates patent licenses if the project initiates patent litigation against contributors. This is standard for commercial software and represents no practical risk unless the project enters patent disputes. Flagging for awareness.

### P3 — Railway Platform Terms
Railway's standard Terms of Service permit commercial SaaS deployments. No restrictions found that conflict with Lucid Lines' use case. The team should review Railway's data processing addendum if handling EU user data.

---

## Overall Assessment
**License-clean.** No GPL or copyleft contamination in the dependency tree. The primary legal exposure is around user-uploaded copyrighted content and GDPR disclosure for AI processing — both are manageable with a ToS and privacy policy before launch.

---

## Recommended Pre-Launch Legal Checklist
- [ ] Remove batman-begins.pdf and inglourious-basterds.pdf from POC before any deployment
- [ ] Draft Terms of Service — user represents ownership/rights to all uploaded content
- [ ] Draft Privacy Policy — disclose Anthropic API as AI sub-processor
- [ ] Review Railway DPA if EU users are in scope for v1
- [ ] Include copyright notices for Apache-2.0 and BSD-3-Clause dependencies in production build
