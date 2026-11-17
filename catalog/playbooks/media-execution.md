---
skillId: storyhouse/media-execution
version: 1.0.0
role: engine
lifecycleState: external-seat-qualified
mediums:
  - comic_book
  - storyboard
  - film_cut
  - trailer
  - music_video
  - animated_flipbook
compatibleContracts:
  - media.prepared_job/1
  - media.job_receipt/1
  - media.retry_episode/1
  - media.asset_receipt/1
next: storyhouse/review-correction
---

# media-execution

Execute prepared Higgsfield-only media jobs (`nano_banana_2_1`, `seedance_2_5`, `text2speech_v2`) using the user's BYO `studio.user_connection/1` credentials inside isolated server/worker adapters with split dispatch/collect queue controls and cumulative `RetryEpisode` caps.

## Layer 1 · Entry Orientation

Read frozen `media.prepared_job/1` payload (`inputFingerprintSha256`), queue policy (`allowNewDispatch` vs `allowReconcileAndCollect`), cumulative `media.retry_episode/1` count (`initial + 2` max), and masked BYO Higgsfield connection status.

## Layer 2 · Task Procedure

1. As `engine`, validate Tier 1 `contract.validation.structural/1` pre-spend gates (`Nano Banana 2.1` for images, `Seedance 2.5` for video, `text2speech_v2` for TTS; zero retired-provider fallback; zero banned prompt words or leaked IDs).
2. Respect split queue controls: when `allowNewDispatch` is `false` and `allowReconcileAndCollect` is `true`, block new submissions while reconciling and collecting already-dispatched in-flight jobs.
3. Inject the user's decrypted BYO Higgsfield key exclusively inside the authenticated `MediaProviderPort` adapter—never place keys in prompts, job receipts, telemetry spans, or error strings.
4. Persist `providerJobId` immediately on submit; record `needs_check_at` & `uncertainty_reason` on uncertain acceptance; verify downloaded bytes via SHA-256 (`media.asset_receipt/1`), saving `collected_unlinked` via outbox if `story-atom` is temporarily unreachable.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`media.job.prepare`, `media.job.reconcile`, `media.job.collect`, `media.asset.verify`).

## Layer 4 · Deep Context Handles

Fetch `context.prepared_job`, `context.retry_episode`, and `context.outbox_links` via bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** Never blindly resubmit after a timeout or uncertain dispatch; reconcile by `requestId` first (`allowReconcileAndCollect`). Respect cumulative `RetryEpisode` ceiling (`initial + 2`).
- **Handoff:** Return `media.job_receipt/1` + `media.asset_receipt/1` and load `storyhouse/review-correction`.
