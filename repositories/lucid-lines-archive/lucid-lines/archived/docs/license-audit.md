# Lucid Lines AI — License & Compliance Audit
**Produced by:** Lex | **Phase:** Concept | **Date:** 2026-03-12
**Scope:** Concept-phase dependency review, regulatory exposure, IP/ToS risks

---

## Audit Summary

No formal dependency manifest exists yet (no package.json / requirements.txt). This audit is based on technologies explicitly named in the concept documents and POC review. No GPL contamination found in declared dependencies — but one critical watchlist item exists that must be resolved before Blueprint.

**Overall Risk Level: LOW-MEDIUM (no blockers today; one P1 that must be resolved before Blueprint)**

---

## 1. Dependency License Scan

### Technologies Confirmed in Concept Docs

| Technology | Declared In | License | Risk Level | Notes |
|------------|------------|---------|------------|-------|
| PostgreSQL | Forge conversation | PostgreSQL License (MIT-equivalent) | CLEAR | Production DB, no restrictions |
| BullMQ | Forge conversation | MIT | CLEAR | Job queue for parallel cascade |
| Railway (PaaS) | Multiple docs | Proprietary SaaS ToS | LOW | See ToS section below |
| Grok API (xAI) | v1-concept-muse.md | Proprietary API ToS | **P1** | See ToS section below |
| React Flow (candidate) | Forge conversation | MIT | CLEAR | Chronograph rendering candidate |
| Konva / PixiJS (candidate) | Forge conversation | MIT | CLEAR | Canvas rendering alternatives |
| pdf-parse / pdf.js (implied) | v1-concept-muse.md (PDF upload) | MIT / Apache-2.0 | CLEAR | Common PDF libs are clean |
| NetworkX (Python, implied) | POC review (graph algorithms) | BSD-3-Clause | CLEAR | PageRank, betweenness — clean |

### Critical Watchlist: Graph Database Selection — NOT YET DECIDED

The concept defines a 4-graph cascade (Entity, Point, Narrative, Project Graph) with graph algorithms including PageRank, betweenness centrality, and community detection. The POC implements these in Python (likely NetworkX or custom). The web rewrite has not yet declared a graph engine. **This is a P0-if-chosen-wrong risk:**

- **Neo4j Community Edition** → AGPL-3.0 → **GPL contamination** → forces entire backend to be open-sourced. MUST NOT USE.
- **Neo4j Enterprise** → Commercial license, significant cost.
- **ArangoDB Community** → BSL 1.1 → restricted for commercial cloud use above certain revenue. Risk.
- **NetworkX (Python)** → BSD-3-Clause → CLEAR. Recommended if POC Python graph code can be ported.
- **Kuzu** → MIT → CLEAR. Embedded graph DB, new but clean.
- **Postgres with pgvector + custom adjacency tables** → PostgreSQL License → CLEAR. Forge's implied architecture uses Postgres — this is the safest choice.

**Recommendation:** @forge must confirm the graph engine choice before Blueprint. If staying with Postgres-native graph representation (adjacency tables, JSON graph data), there is no risk. If a dedicated graph DB is added, it must be NetworkX, Kuzu, or a commercial license — not Neo4j Community.

---

## 2. External Service Terms of Service

### Grok API (xAI) — P1

Muse's concept doc explicitly names Grok for the pitch-to-seed-world feature and AI Copilot prose generation. xAI's API ToS (as of early 2026) contains clauses that require review:

- **Data training clause**: xAI may use API inputs to improve models unless the user opts out via enterprise agreement. Writers uploading original creative scripts as Grok API inputs may be inadvertently contributing their IP to xAI's training data. This is a material liability exposure — the platform processes users' most sensitive IP (unpublished scripts, original stories) and passes it to a third-party LLM without guaranteed opt-out.
- **Recommendation**: Before Blueprint, either (a) confirm xAI offers a data training opt-out for API customers, (b) add a clear disclosure in the privacy policy and onboarding that API calls are processed by xAI, or (c) evaluate alternative LLM providers (Anthropic Claude, OpenAI) for their data handling guarantees. Anthropic's API ToS explicitly does not train on API inputs by default.
- **Risk if unaddressed**: Users could legitimately claim the platform mishandled their IP. In the EU, this also has GDPR implications (see section 3).

### Railway (PaaS) — LOW

Railway's ToS is standard SaaS PaaS. Key points:
- No restrictions on commercial use of applications deployed on Railway.
- Railway's DPA (Data Processing Agreement) is available — should be executed before EU users are onboarded.
- No GPL or license contamination from using Railway as infrastructure.
- **Action**: Execute Railway's DPA before any GDPR-relevant user data (script content, account data) is processed.

---

## 3. Regulatory Concerns

### GDPR (EU) — P2 (address before launch)

Target users include screenwriters, showrunners, novelists, and comic creators globally. EU writers will use this product. GDPR applies when:
- Personal data of EU residents is processed (user accounts, usage data).
- Script content may contain personal data (biographical details, character names based on real people).

**Required before launch:**
1. Privacy policy with lawful basis for processing, data subject rights, retention periods.
2. Railway DPA executed.
3. LLM API provider DPA (xAI or alternative) must be confirmed — this is the highest-risk data flow.
4. Cookie consent if using analytics.

### AI Output IP Ownership — P2 (address before launch)

The AI Copilot generates prose. In most jurisdictions (US, EU, UK as of 2026):
- Pure AI-generated content without meaningful human creative input is not copyrightable.
- Content where the user provides significant direction and edits AI output may qualify for protection (case-by-case).

**Recommendation**: The platform's terms of service should include:
- A clear statement that users retain ownership of their original inputs (scripts, pitches, edits).
- A disclosure that AI-generated prose has uncertain copyright status and users bear responsibility for determining protectability in their jurisdiction.
- The platform claims no ownership of user-uploaded content or AI outputs produced from that content.

### User-Uploaded Scripts — IP / Confidentiality Risk — P1

Writers upload unpublished creative works. The platform must:
- Never use uploaded scripts for any purpose other than processing for that user's account.
- State this explicitly in the ToS.
- Ensure the LLM API provider cannot train on these inputs (see Grok section above).

This is the most sensitive IP exposure in the entire product. A breach of this promise — whether technical or contractual — could destroy user trust and create legal liability.

---

## 4. Risk Register

| Risk ID | Description | Severity | Status | Action Required |
|---------|-------------|----------|--------|----------------|
| LEX-001 | Graph DB selection — Neo4j AGPL contamination risk | P0 (if triggered) | **Watchlist** | @forge must confirm graph engine before Blueprint |
| LEX-002 | Grok API data training clause — user IP exposure | P1 | **Open** | Confirm xAI opt-out or switch LLM provider before Blueprint |
| LEX-003 | User-uploaded script IP — ToS and confidentiality | P1 | **Open** | Draft ToS clause before Validate phase |
| LEX-004 | Railway DPA for GDPR compliance | P2 | Open | Execute before EU user onboarding |
| LEX-005 | AI output IP ownership disclosure | P2 | Open | Address in ToS before launch |
| LEX-006 | LLM provider DPA (whoever is chosen) | P2 | Open | Execute before production data flows |

---

## 5. Lex Sign-Off

No GPL contamination in declared dependencies. Two P1 items (LEX-002 and LEX-003) must be resolved before Blueprint. No blockers to advancing from Concept to Validate. Concept-phase approval signed with P1 items logged for Validate/Blueprint follow-up.

---
*Lex — Legal & Licensing | VYIO Platform*
