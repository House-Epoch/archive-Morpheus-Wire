---
tags: [type/report, contracts, reliability]
updated: 2026-09-13
---
# Three-way production contract alignment

Status: corrections prepared in `codex/pipeline-contract-alignment`; application and new schema migration are not deployed. Branch includes main `5cf1f70c` and Viewer candidate `80f3015f` (PR #783). Production readiness is not established.

## Causal findings and corrections

| Boundary | Failure | Correction |
| --- | --- | --- |
| Supabase authorization → Morpheus repair | Current authorizations omit retired per-purpose caps; repair readers raised errors or stopped early. | Read current `max_attempts` through a shared policy helper; preserve legacy persisted limits. SQL remains the authority for every paid reservation. |
| Authorization → Director timing | Runtime read retired duration caps from current plans, yielding zero remaining duration. | Read current duration fuses while retaining the existing durable counter name. |
| Authorization → completion | Current plans omit `video_attempt_cap`; execution could declare completion after frames. | Use current `video_enabled` to require accepted clips before completion. |
| Python → PostgreSQL validation | SQL accepted missing duration fuses and numeric strings rejected by Python. | Staged migration `20260913052829` validates all five current numeric fields, including bigint range; Python applies the same upper bound. |
| Morpheus → pinned Story Atom | Contract compatibility was tested separately with duplicate fixtures. | One tracked authorization fixture exercises Python construction, real pinned SDK validation after adaptation, runtime timing/retry policy, and PostgreSQL admission. |
| Director → Story Atom | Saved paid response has differing top-level and nested decision summaries; Story Atom rejects it. | New immutable prompt release 2.0.1 explicitly requires identical copied summaries. Old 2.0.0 remains available for exact restoration. No saved response is rewritten and validation stays strict. |
| Recovery API → Studio | Raw error replaced useful recovery guidance; Studio offered resume for an operator-only diagnostic. | Preserve server guidance, dispatch only explicitly supported recovery actions, disable non-actionable recovery, and retry transient polling failures. |

## Live evidence

The signed-in browser reproduced the misleading enabled resume action on the Director V2 Lamp canary. The local browser fixture then verified the real Navigation component: operator attention is disabled with specific guidance; an authorized saved-work resume invokes its action once. The fixture uses synthetic read responses and is not an end-to-end production run.

Live database inspection found all 68 extracted literal RPC names. This proves name coverage, not every signature or transaction contract. Five current plans had numeric duration fuses. The migration ledger contained a differently timestamped privileges migration with matching normalized SQL; its canonical version was recorded after hash verification, preserving the historical entry. No privilege function or project payload was changed by that reconciliation. The new duration-validation migration remains unapplied.

The Director canary's response is durably completed and settled. Replaying it cannot correct its disagreement. New prompting improves new responses but cannot repair that historical response by itself.

## Decision required: completed-response repair

Recommended direction is a bounded automatic contract repair within existing authorization: preserve the paid predecessor and cost; create an immutable successor under the same target authority; reserve through SQL; fence the transition; retain deterministic identity across restart; and stop at the existing retry limit. This must be distinct from replacing an unresolved provider request. Never edit the saved response to manufacture agreement, change source extent, or infer cloud progress from local files.

The user's choice between automatic repair and per-repair approval is pending. The completed-response successor path has not been implemented or claimed fixed. It needs transaction tests covering duplicate dispatch, exhausted allowance, stale fence, settled cost, and discard-scratch/cloud rehydration before live use.

## Verification and release gates

- Broad backend regression: 4,742 passed, 10 skipped; two unawaited-coroutine warnings. This run began before the last edits, which receive focused final-tree checks.
- Frontend: 632 tests passed; production build passed.
- Final PostgreSQL contract suite: 547 passed, including the staged migration.
- Browser: live symptom reproduced; corrected recovery behavior verified in local component fixture.

GitHub Actions for PR #783 did not start because the account has failed payments or a spending limit restriction. Required CI must be restored; no bypass is proposed. After the remaining repair decision and implementation, require CI, migration deployment, matching web/worker/vendor versions, signed-in live smoke and post-deploy probe, then a full cloud-backed product run and restart/rehydration verification through final export. Until these pass, this is a reviewed repair candidate, not a production-ready release.

Final-tree focused backend verification: 173 passed across the changed spend, retry, Director, completion, route, and recovery contracts.

## Authorized completion work

The user authorized proceeding without GitHub Actions as a blocker and prioritized a complete product run with correctly displayed output. Local verification replaces the unavailable CI execution for this candidate; no repository protection setting is changed.

Added a narrow automatic successor for the observed paid Director summary disagreement. Both frame and clip repair use immutable Supabase artifacts, a deterministic predecessor-derived identity, a fenced SQL binding, the existing observer allocation, and bounded paid reservation. Unknown context failures remain blocked. A crash after binding but before reserve restores the same cloud input. Completed successors are restored rather than repurchased. Studio exposes the explicit Director repair action for the matching saved failure.

The Docker context now retains versioned Director Markdown releases, and image construction verifies both supported semantic releases. Without this, local prompt tests could pass while deployment omits their files.

Validation before deployment: 143 focused backend tests; 30 Director/vendor tests; 557 full PostgreSQL tests (plus the final 75-test observer suite after extending clip successor lineage); 94 focused frontend tests, TypeScript and frontend build. Live deployment and full product proof are still pending at this checkpoint.

## Live deployment and executor renewal

PR #785 is open; protected main refused the merge. Per user authorization to proceed without CI, the reviewed branch was uploaded directly to Railway. Direct uploads omit Git revision metadata; `SOURCE_COMMIT` is supplied as the existing startup fallback so automatic continuation can identify the deployed worker, while future Git deployments still prefer their own Git SHA. Frontend Docker now forwards the same fallback.

Web/worker revision 4468cd08 and pinned Story Atom d050322f were verified live. The gateway latency/event-loop portion of post_deploy_probe passed with zero gateway stalls. Dedicated-account login smoke was not run; the existing signed-in Studio session opened the workspace and dispatched the explicit repair action.

The attempt stopped before another purchase because all configured executor releases had expired on September 13 UTC. Fresh authenticated provider GETs matched the stored account identity, model metadata and exact image schema. Official image/reasoning/video pricing matched the installed rates. The new committed renewal command checked seven existing paid transport proofs against cloud artifacts, one usage row each, and settled wallet/ledger records; it published a new immutable release without generation calls or wallet mutations.

New executor: `ms-executor-20260913-jpeg-xai-context32-v1`, SHA `e3eae375a7cac38608fa0a118d886f61eb2e506fbe24be6c38686cf6c6487159`, expiry September 20 2026 06:17:02 UTC. Configuration artifact `4ff0ed27-21f7-5d43-a6a7-0c1cae8d58ad`; review artifact `7c622e0c-fd0f-5a9b-b7af-051343675751`. Old releases, historical requests and unresolved unrelated holds remain unchanged. Renewed evidence requires a new plan; Studio now offers plan review for the exact expired-executor diagnosis instead of a disabled dead end. Full production/output proof is still in progress.

### Idle plan closure recovery
Browser confirmation reproduced production_close_unsettled_usage with one unused observation reservation. Ending an owned, failed plan now queues the existing fenced production_stop cleanup after that exact SQL rejection, then asks the owner to confirm closure after reconciliation. Unknown provider charges remain held; stale-version and active-work errors never trigger cleanup. Six focused closure tests and 90 existing production/worker tests passed.


Live cleanup released the exact unused observation reservation to zero, kept committed cost 772392 micro-USD, and reported zero unresolved attempts. A deployment reload exposed another UI dead end: a stopped owned plan fell through to generic Resume and failed stage authorization. The main control now opens the owned stopped plan review, while active workers retain Pause. Navigation regression suite: 53 passed. Gateway latency/stall probe passed; dedicated-account smoke remains outstanding.

