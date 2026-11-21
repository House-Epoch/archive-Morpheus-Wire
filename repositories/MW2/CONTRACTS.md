# Contracts

Canonical executable contracts live in `packages/contracts`. UI, API, workers, Astra, and MCP must import those types. Do not hand-write a second schema.

## Consume

- Records: `RECORD_REGISTRY`
- Operations: `OPERATION_CATALOG`
- Commands: `CommandEnvelope` / `OperationResult`
- IDs: `mintRecordId` / `OpaqueId`
- Time: `TICKS_PER_SECOND`, `PlaybackInterval`
- Validation vs approval vs publication are separate enums in `lifecycle.ts`

## Story understanding harness (contract version 4)

- Harness manifest: `STORY_UNDERSTANDING_HARNESS` (phases, loop mechanics, MCP capabilities, invariants).
- Typed dossiers: `EntityDossierSchema` (`CastDossierSchema`, `LocationDossierSchema`, `PropDossierSchema`, `GeneralDossierSchema`), `AgeBranchSchema`, `AppearanceStateSchema`, `EntityStateSchema`; `dossierStateKeys`, `validateDossier`, `emptyDossier`.
- Chronology: `EventStateChangeSchema` on every event; `validateKnowledgeSectionV4` checks state keys against the registry.
- The notebook (vault): `KnowledgeNotebookPageSchema`, `KnowledgeNotebookEmitSchema`, `applyNotebookEmit`, `validateNotebook`. Working knowledge, never canon.
- Emits: `KnowledgeIdentityEmitV4Schema` (dossier + `existing_entity_id` for incremental binding), `KnowledgeSectionEmitV4Schema`, `KnowledgeDialogueBindingsSchema` (unchanged, second pass).
- Astra edits: `BibleEditProposalRequestSchema`, `EntityEditEmitSchema`, `BibleEditDecisionSchema`, `describeDossierChanges`.
- Bible approval (G1): `BibleApprovalRequestSchema`, `bibleApprovalBlockers`; the API pins the snapshot hash and reference planning requires an approval covering the exact entity revision.
- Runtime: `apps/api/src/story-understanding.ts` (`StoryUnderstandingRunner`), `story-understanding-plan.ts`, `bible.ts` (approval, proposals, `BibleEditProposalRunner`). Tables: `entities.dossier`, `events.state_changes`, `knowledge_notebook_pages`, `bible_edit_proposals`, `bible_approvals`.

## Staging language and observation (`@morpheus-wire/spatial`)

- Ops: `StagingOpsEmitSchema` (placements, props, one camera), `validateStagingOps`, `anchorsFromBlockout`, `compileStagingOps` → `CompiledStaging` (scene, resolved placements, readiness, `camera_resolution`). Ground props may name an anchor; the compiler keeps people out of tall geometry, the camera inside the subjects' room and its line of sight clear.
- Observation pass: `StagingReviewEmitSchema` (`accept` | `adjust` with one complete ops set), `validateStagingReview` (rejects empty or identical adjustments), `stagingOpsSignature`.
- Runtime: `apps/api/src/staging.ts` (`StagingProposalRunner`, `StagingReviewRunner`, phase checkpoints `StagingCheckpoint`), `apps/api/src/staging-observe.ts` (`StagingObservationWorker` in the render worker), `apps/render-worker/src/renderer.ts` (`renderStill`). Artifacts: `media_artifacts.media_kind = 'staging_observation'`.
- Reference plates: `referenceSlots` in `apps/api/src/reference.ts` assembles prompts from dossier slots (root / age / state). Owner uploads: `reference.upload` → `reference.upload.publish`; `reference_images.origin` (`generated` | `uploaded`), `reference_plans.status` gains `uploaded`.
- Image generation adapter: `ImageGenerationSnapshot` + `generateReference(ctx,{stage,role})` in `reference-provider.ts` serves plates, hero images and covers; `kind` decides text-only (`root`, `cover`) versus one-image edit.
- Story covers: operations `cover.request` (G1, current approval named by the caller), `cover.generate` (usage), `cover.upload`; table `project_covers` (immutable, latest current); routes in `apps/api/src/cover.ts`; `/projects` carries `cover_url`.

## Promotions

- Operations: `promoter.link.create`, `promoter.link.revoke` (promoter or admin by prefix rule), `account.trial.redeem` (once per account), `admin.promotion.reward` (status + note only; credits move through `ledger.grant`).
- Tables: `promotion_links` (code `^[A-Z2-9]{10}$`, trial_days 1–90, max_uses 1–500), `promotion_redemptions` (unique redeemed account, promoter ≠ redeemer, reward decision is the only mutable part).
- Runtime: `apps/api/src/promotions.ts` (`promotionCode`, `promoterSignals`, routes). Share path `#/trial/<code>`.

## Naming

Singular PascalCase record names, plural snake_case tables, snake_case fields. One `Entity` identity with `entity_kind`.

## Change class

This repository was empty at WP00. All current contracts are additive. There is no migrating or breaking consumer yet.
