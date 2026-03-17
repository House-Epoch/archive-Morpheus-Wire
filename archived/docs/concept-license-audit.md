# Lucid Lines AI — Concept Phase License & Legal Audit
**Produced by:** Lex | **Phase:** Concept | **Date:** 2026-03-12

---

## Summary

No GPL contamination detected. No license blockers at Concept phase. Three legal areas flagged for ToS/Privacy policy design before Execution phase.

---

## Dependency License Scan

No `package.json` exists yet — project is at Concept phase. Assessment based on planned stack referenced in `docs/v1-concept-muse.md` and Forge's technical concept inputs.

| Planned Dependency | License | Risk |
|--------------------|---------|------|
| React | MIT | None |
| Konva.js / react-konva (Forge rec.) | MIT | None |
| Railway (deployment) | SaaS ToS | Low — standard cloud ToS |
| PostgreSQL | PostgreSQL License (permissive) | None |
| Grok API (xAI) | Proprietary API ToS | **Medium — see below** |

**GPL contamination: NONE detected in planned stack.**

---

## Legal Flags

### FLAG 1 — User Copyright IP Risk (MEDIUM)
**Basis:** Copyright law (Berne Convention, 17 U.S.C. § 106)

Users will upload screenplays, novels, and scripts — many of which will be copyrighted third-party works (e.g., professional screenplays, adapted works). The platform **must not claim any rights** over uploaded content, and must disclaim liability for unauthorized uploads.

**Remediation required before launch:**
- ToS must include a "you own your content" clause
- ToS must include a user warranty that they have rights to upload any script
- Liability disclaimer for copyright infringement by users

---

### FLAG 2 — AI API Data Processing (MEDIUM)
**Basis:** GDPR Art. 28 (processor agreements), CCPA, and Grok/xAI ToS

User creative works (screenplays, original IP) will be sent to an external LLM API (Grok) for entity and graph extraction. This makes xAI a data processor. Key questions:
- Does xAI's ToS permit using API inputs for model training? If yes, users' unpublished IP could be used to train xAI models — this is a significant IP risk for professional writers.
- A Data Processing Agreement (DPA) with xAI is required for GDPR compliance if the platform targets EU users.

**Remediation required before launch:**
- Review xAI API ToS for training data clauses
- If xAI uses inputs for training by default, switch to an opt-out API or select a model with a no-training guarantee (Anthropic Claude API explicitly does not train on API inputs)
- Privacy Policy must disclose which third-party AI APIs process user content
- Consider making the AI API configurable (user-supplied key) to shift liability

---

### FLAG 3 — Project Settings: "API Key Config" Surface (LOW)
**Basis:** Reasonable security practice + OWASP

The concept includes a "Project Settings" screen with API key configuration. User-supplied API keys stored in Railway Postgres must be encrypted at rest. This is an implementation concern for Forge/Warden, not a license issue — flagging for the record.

**Remediation:** Warden to confirm encryption-at-rest for API key storage in Blueprint phase.

---

## Verdict

**No license blockers.** Concept phase may advance. The three flags above are **pre-launch requirements**, not concept blockers — they belong in Blueprint (architecture) and Execution (ToS/Privacy docs) phases.

@forge — FLAG 2 is relevant to your API design: verify xAI ToS on training data before locking in Grok as the sole LLM provider.
@warden — FLAG 3 is yours in Blueprint: confirm API key encryption strategy.
