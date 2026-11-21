# Governance and deletion implementation

This package implements explicit reviewed training contributions, immutable dataset lineage, deterministic dataset checks, publication evidence, notification read receipts, and story retirement with a server-bound deletion impact plan.

## Integration

Apply these migrations in order after the platform, MCP, operation-control and provider migrations:

- `20260919200155_training_governance_deletion_plans.sql`
- `20260919202426_governance_consent_publication_notifications.sql`

Register `registerTrainingGovernanceRoutes` and `registerDeletionPlanRoutes` in the authenticated API context. `registerPlatformRoutes` contains the account consent, current policies, library and announcement read endpoints. `AccountPanels` integrates training and deletion-request views under Privacy and the governance administration view under Admin. `ProjectDeletionPanel` belongs in story settings with `{api, project, onDeleted}`.

## Behavior

- Training consent does not collect data. A contributor chooses a succeeded source interpretation, provides rights and redaction review notes, inspects a separate literal-redacted snapshot, and confirms its exact hash. Only that reviewed example is stored. Raw redaction terms are excluded from generic operation/audit inputs. Source canon is unchanged.
- Examples pin operation, project, source revisions/hashes, outputs, consent receipt, rights notes, redaction manifest and a canonical JSON checksum. Private model reasoning, provider response dumps and telemetry are not collected by this flow. Persisted canon is identified as such; it is not labeled visually evaluated.
- Materialization serializes against contributor consent changes, rechecks current eligibility, and pins example revisions, consent receipts, checksums and split assignments. Complete projects, exact shared sources and lexical near duplicates share a split. The lexical check uses word-trigram Jaccard similarity of at least 0.8 over at most the first 2,000 words per source; semantic duplication still requires review.
- Dataset evaluation verifies current eligibility, both splits, item/manifest correspondence, split reproducibility, hashes and known credential markers. Its report explicitly excludes model performance, visual quality, provider compatibility and semantic duplicate review.
- Provider training requests persist as `blocked` with `training_provider_adapter_unavailable`. They neither reserve money nor dispatch a provider call. There is no active model publication path; an existing evaluated candidate still receives `model_deployment_adapter_unavailable`. No candidate or successful training outcome is fabricated.
- Withdrawal excludes future use and invalidates affected datasets and unstarted runs. Running/completed runs preserve evidence and receive a withdrawal flag; candidates/publications require governed review. A new consent receipt never reactivates an old withdrawn snapshot. Account closure and project retirement also propagate exclusions. Removing model influence is not promised.
- Required legal gates use the latest effective published version per kind. Future versions do not prematurely replace current terms. Historical documents and acceptances remain intact. Publishing requires staff authority, a draft, explicit confirmation, and recorded review basis. No legal text is seeded.
- Product announcement notification delivery uses the recorded publication event and the account's preference. What's New read receipts persist independently of notification opt-in. Only actual publication causes notifications.
- Deletion plans pin exact record IDs/revisions, active jobs, training references, scoped grants, retained independent library resources and financial evidence including terminal uncertain outcomes. The random nonce is stored hashed, expires after 10 minutes and is not included in operation snapshots. The typed name, project revision and full manifest are rechecked while holding the account lock.
- Confirmed retirement fences the project, requests cancellation, detaches its remote-access grants and triggers training exclusions. The UI reports `pending_retention_review`, with `physically_deleted: false`. No database records or storage bytes are purged while retention policy and reference/hold handling remain undefined.

## Evidence and boundaries

Isolated test command:

```text
npx vitest run packages/contracts/src/training-governance.test.ts apps/api/src/training-governance.test.ts apps/api/src/operation-controls.test.ts apps/api/src/mcp.test.ts apps/api/src/platform.database.test.ts
```

Result on 2026-09-19: 40 tests passed across five files. Tests use embedded PGlite and explicitly isolated unit data, never the live project database. Coverage includes redaction/hash confirmation, role denial, lineage leakage, immutable evidence, current consent epochs, withdrawal propagation, tenant RLS, manifest invalidation, retained library/financial state, latest-effective legal gates, publication preferences and persistent read receipts. Web TypeScript passed. A concurrent unrelated API test typing issue was reported to the owning agent.

Live native-browser validation must be performed against the running DB-connected application before calling the UI verified. No live contributions, policies, updates, training runs, grants, fabricated balances or provider outcomes were created by these tests.

Provider training/deployment, semantic/model evaluation, beta conditional-consent enrollment, scoped support-content access, physical purge, legal retention periods, account recovery/closure and model-remediation policy require their own completed adapters or approved product policies; these screens do not imply those capabilities exist.
