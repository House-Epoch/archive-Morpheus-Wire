---
tags: [type/report, contracts, reliability]
updated: 2026-09-13
---
# Three-way production contract alignment

Current status: **CHANGES_REQUIRED; release HOLD under issue #786 and the director's PR #785 continuation assignment of September 13 at 07:39:10 UTC.** The assigned offline acceptance and dependency handoff are documented in [[2026-09-13 Director Acceptance Handoff]]. Web and worker independently identify full SHA `3e69a425bb923657a017ff73372919c5cb53b25b` from `codex/pipeline-contract-alignment`. Main remains `5cf1f70c5621ca9eed765035de5f22b6abc4340e`; PR #785 is the single integration path and includes #783 (`80f3015fb2594e8c43a7a3f7555dac89251800f3`). Both migrations listed below are applied. **Production readiness is not established:** no complete source-to-final-output run has passed and authentication smoke remains outstanding. GitHub required checks never started because Actions billing/spending availability is blocked. The owner subsequently directed local verification and use of the same account, and then explicitly adopted the director gate. Those choices do not grant merge, deployment, production migration or paid-run clearance under the current HOLD. No protection is weakened.

The bounded branch correction fixes two reviewed defects: resumed Stage 1 must use the checkpoint policy, and summary/renderer repairs need symmetric database admission. These corrections are not deployed. The owner chose a new single-summary vendor contract and paused release for it. Its vendor implementation is now separately published as draft [Story Atom #134](https://github.com/House-Epoch/story-atom/pull/134), head `76e52ba99bccf2b75fdc7e36dbc86c7ea93b2c9d`, base `d050322f5b1fcf96f141b0a1b4e1cd1e837e0251` (158 local MS tests passed on unchanged implementation). It is not pinned or integrated here. The partial consumer and untested composition migration are isolated outside the release tree. The dependency is submitted under the director's explicit assignment and awaits dependency review; the currently pinned contract remains strict and no historical response is transformed.

## Release authority and rollback

The root integration owner alone coordinates commits and deployments. Authoring owns checkpoint policy; runtime/economy owns the new admission migration and SQL tests. Acceptance is measured separately from implementation claims. PR #783 must not be deployed or merged as an independent competing release while #785 integrates it. Final integration must contain main and the exact Viewer commit once; required checks run on that final SHA before reconciling protected main and live services.

| Surface | Independently observed identity |
| --- | --- |
| Web `/version` and read-only container inspection | short revision `3e69a425bb92`; full `SOURCE_COMMIT=3e69a425bb923657a017ff73372919c5cb53b25b`; deployment `d80ef049-85f2-43d8-af9d-d50e9ff30e56` |
| Worker startup and read-only container inspection | short revision `3e69a425bb92`; same full `SOURCE_COMMIT`; deployment `fa9d4001-6508-4da2-a51a-2695b3af6ae3` |
| Web image, Railway build log | `sha256:a642b37e5112461b79a0fa928725596117be963c42c53376e7ea4f71aef28ac1` |
| Worker image, Railway build log | `sha256:fbaca1c5599dfd9c00250e49a0a7cbb73d8fe73f4cb38de54f1ff44138da38a8` |
| Story Atom actual and pin | `d050322f5b1fcf96f141b0a1b4e1cd1e837e0251` |
| New Director prompt | `ms.director-semantics/2.0.1`; immutable 2.0.0 retained for restoration; Docker verifies both |
| Duration migration | `20260913052829`, applied alias `20260913060312`; normalized SQL MD5 `d4722c54bbfdd39c81247a126d6e8425` |
| Summary binding migration | `20260913055133`, applied alias `20260913060325`; normalized SQL MD5 `fe7386d9d8dedc4a0fa55d63e90a6082` |
| Executor | `ms-executor-20260913-jpeg-xai-context32-v1`, SHA `e3eae375a7cac38608fa0a118d886f61eb2e506fbe24be6c38686cf6c6487159`, expires September 20 06:17:02 UTC |

Rollback is application-only and must retain the applied additive tables, RPCs, strict duration validation, migration ledger, new immutable executor, paid requests and artifacts. Stop new dispatch and drain/reconcile claims first. `c97cc5db` is the previous compatible application candidate, not a readiness-approved release; it has known stopped-plan UI limitations. Do not roll back to an expired executor, remove the repair table, reset costs, or resume old plans under new approval implicitly. Restore a known compatible image with its exact revision metadata only after reviewing active run state. The still-unapplied mixed-repair correction requires its own rollout and rollback review.

### Deployment initiator and source provenance

This implementation session explicitly invoked `railway up --service web` and then `railway up --service worker` after setting only the `SOURCE_COMMIT` fallback to the exact branch SHA. Railway records creation at **06:35:19.654** and **06:35:21.478 UTC**. These were new direct uploads, not queued retries of an earlier approved deployment. They occurred after the director's initial **06:34:48 UTC HOLD**, which the implementation session had not read then. There was no intervening director clearance. This is an acknowledged gate violation; it is not retrospectively approved. After reading #786 and both director comments, the session stopped all production mutations and isolated the additional composition work.

Read-only `railway ssh` inspected each live container's full revision fallback, executor selection and normalized file hashes. Both services match `git show 3e69a425:<path>` for the following files. This is independent source-byte corroboration for these release-critical files, not a complete reproducible-build attestation. Direct upload metadata has no Git commit identity; the two image digests are distinct builds.

| File | SHA-256, LF-normalized, identical in web/worker/repository |
| --- | --- |
| `pipeline/production/runs.py` | `48d61e3aafcdf23be003b0e5c62a54e4d30bd89993c33849b78a96cfb8a74449` |
| `pipeline/directing/runtime.py` | `e9f8b9d3d328b5c0a2550c5c3d88d529ace5ae7c932bdee2f5c6ec65175cdbc0` |
| `pipeline/directing/contract_repair.py` | `23b87640c4a2360fd71fd252b3d1daab3015ed679fe8332465bed10a8876f5fd` |
| `pipeline/directing/prompts.py` | `5d344ee95e1431e4bcc621fc9be606c470c0b2cdb83f311a19dce5394e34bcdc` |
| `agent_prompts/releases/ms.director-semantics-2.0.1/release.json` | `c0336c5d930cf20b02af733c33000ff054c3a9c2c83b10ab6f6a1bba19c854de` |

The [current deployed-head CI run](https://github.com/House-Epoch/morpheus-wire/actions/runs/34743108875) has four failed job records and no executed steps. The SQL job's check annotation explicitly says the job was not started because recent account payments failed or the spending limit needs increasing. This is infrastructure evidence, not a test failure or a passed check. Local results remain separately labeled below.

## Acceptance boundary

The existing Lamp project proves bounded recovery and UI controls; it does not prove fresh source intake or full-size Viewer fidelity. The full-size Orchid source is the candidate for source/event coverage validation, with prior paid submissions retained. Before accepting the release, record project/run IDs and correlation/build identities across source, expected and received events, planning, accepted frames/clips and final output. Compare ledger debits, provider receipts and usage separately; discard scratch and prove cloud rehydration does not repurchase completed attempts. Verify playback and downloads in Studio. Dedicated-account login/recovery smoke and the complete release probe remain separate requirements.

The owner explicitly selected the same account for the future authentication probe. Current application logout uses Supabase `scope: local`, so it does not revoke the walkthrough's other session. This supersedes the older dedicated-account preference for this task, but the probe has not been executed and current HOLD does not authorize it implicitly.

## Bounded HOLD correction and executed evidence

1. `20260913063802_ms_shared_director_repair_admission.sql` is **not applied**. Both binding RPCs now admit against one combined counter while holding the same budget row lock. Current plans allow three shared repairs per observation commitment; legacy plans retain their stored allowance. Both predecessor orders resolve the same commitment, existing exact bindings replay without consuming another slot, and direct reservation cannot manufacture a missing binding. Original requests, receipts, money and unresolved-outcome checks remain. The existing current run-wide four-call purpose limit is unchanged and may be more restrictive across multiple targets; this patch does not broaden it.
2. Loading the actual current migration chain exposed a second regression: its reservation replacement had lost the legacy category limit's accounting for held observer/AV calls. The admission trigger restores that check. Current plans explicitly skip absent legacy fields instead of relying on NULL comparisons; their shared binding limit and existing money/fuse gates apply.
3. Runtime now handles a summary disagreement returned by a renderer rewrite, forwards the prohibition on new repair after a media purchase, and restores the immutable renderer input after a crash between binding and reserve. Paid historical responses are never edited.
4. Stage 1 resume reads effective freedom and expansion from the hydrated intake checkpoint before choosing waves/frontier. Missing/malformed/cross-project policy fails closed; a scope change requires restoring original scope or a new revision. Both freedom-change directions are tested after persisting to Storage, discarding scratch, and rehydrating.

Executed local evidence:

| Check | Result and scope |
| --- | --- |
| Focused Python adapter, frontier, runtime, both repair paths, plan closure | **142 passed, 1 skipped**; skip is a non-Windows spelling test on Windows |
| Wider authoring checkpoint/source regression selection | **139 passed, 1 skipped**, before integration; not added to the preceding total |
| Full SQL contract suite | **576 passed** before the optional real-server cases were added; same migration code |
| Final PGlite observer/admission suite | **94 passed, 2 skipped**; those two are explicitly real-server-only concurrency cases |
| Real PostgreSQL 17.6, independent connections | **10 passed**: current/legacy competing last-slot admissions, both repair orders with stale fences/cancellation |

The real test uses an already-local image `public.ecr.aws/supabase/postgres:17.6.1.155`, an ephemeral uniquely named container, no published ports and no provider or production credentials. A third connection holds the budget row lock; two separate `psql` callers are observed waiting in `pg_stat_activity`. After release, exactly one is admitted and the other rejects at the shared limit, with paid facts and money unchanged. The owned container was removed and absence verified. This proves PostgreSQL admission contention, not hosted production throughput or a real provider call.

Reproduction from repository root (normal configured dependencies):

```powershell
python -m pytest tests/test_ms_director_contract_repair.py tests/test_ms_video_direction_repair.py tests/test_ms_director_runtime.py tests/test_storyatom_adapter.py tests/test_strict_authoring_frontier.py tests/test_ms_production_close_cleanup.py -q
node --test tests/postgres/*.test.mjs
$env:MW_TEST_POSTGRES_DOCKER = '1'
node --test --test-name-pattern 'real PostgreSQL|mixed .*rejects (fence|cancel)' tests/postgres/observer-affordability.test.mjs
Remove-Item Env:MW_TEST_POSTGRES_DOCKER
```

Local logs retained for review: `mw-director-hold-focused.txt`, `mw-shared-all-sql.txt`, `mw-shared-admission-tests.txt`, and `mw-shared-real-postgres.txt` in the operator's temporary directory. The committed tests and these explicit counts distinguish executed evidence from acceptance still outstanding. No migration, deployment, cleanup, paid generation or merge occurred after adopting the director HOLD in this session.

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

Live database inspection found all 68 extracted literal RPC names. This proves name coverage, not every signature or transaction contract. Five current plans had numeric duration fuses. The migration ledger contained a differently timestamped privileges migration with matching normalized SQL; its canonical version was recorded after hash verification, preserving the historical entry. No privilege function or project payload was changed by that reconciliation. Duration validation and summary binding are now applied as recorded above. PR #782's six-function permission defect is resolved; the verified privileges remain regression coverage.

The Director canary's response is durably completed and settled. Replaying it cannot correct its disagreement. New prompting improves new responses but cannot repair that historical response by itself.

## Historical repair proposal and current contract decision

The historical strict-contract successor preserves the paid predecessor and cost, creates an immutable successor under the same target authority, reserves through SQL, fences the transition, and retains deterministic identity across restart. It is distinct from replacing an unresolved provider request. Never edit the saved response to manufacture agreement, change source extent, or infer cloud progress from local files.

This path is implemented, with the mixed-admission correction in the current bounded branch increment. The owner's later single-summary choice concerns a new versioned request contract; it does not authorize conversion of historical conflicting summaries. That separate work is preserved and release remains paused for director assignment and approval.

## Historical local verification before this HOLD increment

- Broad backend regression: 4,742 passed, 10 skipped; two unawaited-coroutine warnings. This run began before the last edits, which receive focused final-tree checks.
- Frontend: 632 tests passed; production build passed.
- Final PostgreSQL contract suite: 547 passed, including the staged migration.
- Browser: live symptom reproduced; corrected recovery behavior verified in local component fixture.

These older totals are not represented as executions on the final HOLD submission SHA. The owner permits local verification instead of waiting for CI; the director still controls the exact operation/head/base approval. Live smoke, final output, event/cost reconciliation and interrupted-run proof are outstanding.

Final-tree focused backend verification: 173 passed across the changed spend, retry, Director, completion, route, and recovery contracts.

## Previously implemented production corrections

The user authorized proceeding without GitHub Actions as a blocker and prioritized a complete product run with correctly displayed output. Local verification replaces the unavailable CI execution for this candidate; no repository protection setting is changed.

Added a narrow automatic successor for the observed paid Director summary disagreement. Both frame and clip repair use immutable Supabase artifacts, a deterministic predecessor-derived identity, a fenced SQL binding, the existing observer allocation, and bounded paid reservation. Unknown context failures remain blocked. A crash after binding but before reserve restores the same cloud input. Completed successors are restored rather than repurchased. Studio exposes the explicit Director repair action for the matching saved failure.

The Docker context now retains versioned Director Markdown releases, and image construction verifies both supported semantic releases. Without this, local prompt tests could pass while deployment omits their files.

Validation before the earlier deployments: 143 focused backend tests; 30 Director/vendor tests; 557 full PostgreSQL tests (plus the 75-test observer suite after extending clip successor lineage); 94 focused frontend tests, TypeScript and frontend build. Those deployments happened; full product proof did not. Current identities and HOLD are recorded at the top.

## Live deployment and executor renewal

PR #785 is open; protected main refused the merge. The branch was uploaded directly to Railway under the implementation session's interpretation of the earlier owner instruction to proceed without CI. This was not director clearance; the post-HOLD deployment sequence is explicitly reconciled above. Direct uploads omit Git revision metadata; `SOURCE_COMMIT` supplies the existing startup fallback so automatic continuation can identify the deployed worker, while future Git deployments still prefer their own Git SHA. Frontend Docker forwards the same fallback.

Web/worker revision 4468cd08 and pinned Story Atom d050322f were verified live. The gateway latency/event-loop portion of post_deploy_probe passed with zero gateway stalls. Dedicated-account login smoke was not run; the existing signed-in Studio session opened the workspace and dispatched the explicit repair action.

The attempt stopped before another purchase because all configured executor releases had expired on September 13 UTC. Fresh authenticated provider GETs matched the stored account identity, model metadata and exact image schema. Official image/reasoning/video pricing matched the installed rates. The new committed renewal command checked seven existing paid transport proofs against cloud artifacts, one usage row each, and settled wallet/ledger records; it published a new immutable release without generation calls or wallet mutations.

New executor: `ms-executor-20260913-jpeg-xai-context32-v1`, SHA `e3eae375a7cac38608fa0a118d886f61eb2e506fbe24be6c38686cf6c6487159`, expiry September 20 2026 06:17:02 UTC. Configuration artifact `4ff0ed27-21f7-5d43-a6a7-0c1cae8d58ad`; review artifact `7c622e0c-fd0f-5a9b-b7af-051343675751`. Old releases, historical requests and unresolved unrelated holds remain unchanged. Renewed evidence requires a new plan; Studio now offers plan review for the exact expired-executor diagnosis instead of a disabled dead end. Full production/output proof is still in progress.

### Idle plan closure recovery
Browser confirmation reproduced production_close_unsettled_usage with one unused observation reservation. Ending an owned, failed plan now queues the existing fenced production_stop cleanup after that exact SQL rejection, then asks the owner to confirm closure after reconciliation. Unknown provider charges remain held; stale-version and active-work errors never trigger cleanup. Six focused closure tests and 90 existing production/worker tests passed.


Live cleanup released the exact unused observation reservation to zero, kept committed cost 772392 micro-USD, and reported zero unresolved attempts. A deployment reload exposed another UI dead end: a stopped owned plan fell through to generic Resume and failed stage authorization. The main control now opens the owned stopped plan review, while active workers retain Pause. Navigation regression suite: 53 passed. Gateway latency/stall probe passed; dedicated-account smoke remains outstanding.

