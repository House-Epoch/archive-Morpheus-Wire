---
aliases: [Contract Spine Audit 2026-09-19]
tags: [type/report, area/contracts, project/morpheus-wire, project/story-atom, status/proposed]
updated: 2026-09-19
---
# Contract Spine Audit

## Status, purpose, and reading order

**Documentation only. Implementation, merge, deployment, production migration, live queue resume, and paid generation are NOT authorized by this document.** This is an evidence-backed architecture proposal for owner/director review, not a claim that the application has been repaired.

Read this audit, then [[Contract Spine Specification]], then [[Contract Spine Agent Execution]]. The specification makes proposed decisions explicit. The execution guide contains bounded work packages, acceptance tests, and coordination instructions. Existing exact-SHA approval requirements in Morpheus issue #786 remain in force [E20].

The initiating conversation supplied a useful design discipline: identify authority before implementation; trace producer -> persistence -> consumer; distinguish completion from admission; keep recovery on the same contracts; leave Studio as a projection. Earlier conversational descriptions of repository defects were hypotheses. The findings below supersede those descriptions only where actual source was inspected.

## 1. Frozen audit baseline

| Surface | Audited revision | Meaning |
|---|---|---|
| Morpheus `main` | `d63104dcdf4c245f4256ea0104187336b8f20b6e` | Current main at read and pre-write recheck |
| Morpheus PR #847 | `7818a4246d282d4516d96ac4c5faaeece427f3e3` | Open implementation candidate, branch `lead/contract-main-20260915` |
| Story Atom `main` | `0fceb83fafe661a5ab72e8e390603585dccf06a4` | Current upstream main at read and pre-write recheck |
| Story Atom pin consumed by Morpheus main | `47f991211042a25283ae89ab93477ff4ec1e0a3f` | Pin file and submodule gitlink agree |

GitHub comparison showed #847 four commits ahead of Morpheus main, zero behind, with main as its merge base. Its metadata reports 90 changed files, 5,364 additions and 546 deletions. It is not a documentation-only PR [E12]. Its changed-file list includes neither the vendor pin nor the gitlink. Story Atom main is one commit ahead of the installed pin; that difference introduces assignment-owned Director content v2 and its documentation/tests.

These SHAs are evidence coordinates, not permanent instructions to ignore newer main. At implementation start, compare fresh refs to this baseline. Record intervening changes and revalidate affected findings before editing.

### Audit coverage and limits

This was a targeted static review of contract registries, readiness/progression, gate helpers, the production-run boundary, the pinned subprocess bridge, source-owned production validation, Director composition, selected #847 diffs, repository instructions, and GitHub PR/CI metadata. Some large files were read in relevant ranges rather than in full. No repository tests, database migrations, browser session, provider calls, production logs, or deployed database checks were executed in this audit.

Consequently:

- A finding marked **verified code behavior** means the named function or diff exhibits that behavior.
- A finding marked **integration risk** needs a caller-path or fault-injection test before attributing a live incident to it.
- A repository report's claimed test result is **reported evidence**, not a test rerun by this audit.
- Existing SQL in Git proves intended migration content, not that the deployed database has applied it.
- This is not a complete inventory of every writer in both repositories. Completing that inventory is the bounded WP0 acceptance task, not permission to redesign the proposed contracts.

## 2. PR route decision

**Use a new documentation-only planning PR from current Morpheus main, with a linked Story Atom documentation-only companion. Keep #847 unchanged as an implementation candidate. Do not append the entire refactor to #847.**

Reasons:

1. #847 contains useful, targeted changes and should not be discarded merely because the wider system still has authority problems.
2. Its 90-file scope combines paid Director behavior, retry identity, observation evidence, story presentation, export transport, fixtures, and historical reports. Adding a full lifecycle migration would make independent verification harder.
3. The key main-branch readiness/progression functions identified here are not changed by #847. Merging that PR would not by itself settle the gate-authority disagreements.
4. Upstream Story Atom already provides a newer composition policy that #847 does not select. It needs a compatibility-controlled follow-up, not an implicit policy upgrade.
5. The latest exact-head CI run retrieved, `35040677004`, completed with failure and four jobs with empty `steps` arrays. This does not establish code-test failures, but it supplies no passing execution evidence [E19]. The PR body cites an earlier run and reports billing/spending availability; that explanation is a report, not a fresh account diagnosis [E12].

### Implementation route after review

The default recommendation is to preserve #847's independently verified corrections, review it as a bounded candidate, and put the wider contract migration in dependent work packages. **This document does not approve #847.** Before selecting it as the implementation baseline, the director must resolve its review-policy changes, raw/composed response handling, and exact-head test availability.

If #847 cannot satisfy its bounded acceptance criteria without absorbing the wider rebuild, use a new implementation branch from then-current main and port only reviewed dependency-complete change groups. Record original commits, selected hunks, omitted behavior, and regression evidence. Do not casually cherry-pick isolated validators without their request preparation, restoration, and fixtures. Do not close old PRs or delete their branches as part of planning.

### #847 disposition ledger

| Change group | Disposition | Required proof before adoption |
|---|---|---|
| Exact cloud CoveragePlan event-to-slot retry mapping | Preserve candidate | Unknown/ambiguous IDs fail closed; empty scope does not become unscoped; same run/revision after cold restore |
| Mechanical `ms.production_assignment/v1` attention projection | Preserve candidate | Field-for-field lineage from validated intent; no new narrative or spend authority |
| Catalog survey and clean renderer originals | Preserve candidate | Delivered survey evidence and selected original bytes are distinguishable, immutable, and capacity-bound |
| Removal of automatically invented inspection claims | Preserve correction | Missing required claims fail without adding claims on behalf of the model |
| Source-owned single-summary content v1 | Transitional candidate | Exact policy restoration and complete composition receipt retention; follow with explicit v2 for new requests |
| Existing locked-field/reference/version repair before validation | Replace in new protocol path | Assignment fields excluded from response schema; creative/reference/evidence violations rejected, not silently repaired |
| Automatic frame continuation changes | Review explicitly | New-run product policy versus saved historical policy behavior is documented and tested; no silent widening of an old authorization |
| Project document projection and authenticated exports | Retain as separately testable scope | Tenant/project identity, explicit lineage, transport cleanup, UI-only projection |
| Saved intake recovery | Preserve candidate | Original settings restored from exact cloud checkpoint, not current defaults |
| Reports and reported test counts | Keep dated, attributed | Do not promote historical claims to current release proof |

## 3. What is already structurally sound

Do not rebuild these simply to create a new architectural vocabulary.

- `pipeline/storyatom/operation_contracts.py` already names operation identity and authored/production requirements. Numeric phases are explicitly compatibility metadata [E02].
- `pipeline/ensemble/spec.py` already declares the gate ladder and producer/continuation relationships [E03].
- `ProductionRuns` validates exact cloud references, revision stamps, ownership, budget binding, context version, current worker claim and usage-job association. `stage_grant_matches` explicitly prevents moving a grant between plans. `load_claimed_run` rehydrates persisted context and calls a fenced SQL validation RPC [E09].
- `pipeline/storyatom/contracts.py` verifies the installed vendor pin before using a credential-stripped mechanical subprocess. It preserves contract error code and JSON pointer [E10].
- Story Atom already has strict source closure, unfinished-authoring, stale-source, identity, and source-coordinate validation in its production-authoring contract [E16].
- Story Atom already supports a prepared response contract and a composition receipt. Content v2 separates assigned fields from model-authored fields [E15, E23].
- The pin file and gitlink match at the audited baseline. Being behind upstream by one commit is not itself a broken pin or proof of runtime failure [E11].

The target is to make existing mechanisms agree, not to replace them with a third runner, a second story store, another status engine, or a generic adapter layer.

## 4. Finding ledger

Priority describes implementation attention, not a measured production incident severity. P1 means establish a regression and address before enabling the new contract path. P2 means complete the specified dependency or policy review before claiming end-to-end readiness.

### CS-01. Script readiness and downstream source acceptance enforce different completeness tests

**P1. Verified code behavior; incident causality unproven.**

On Morpheus main, `readiness.script_shape` determines script completeness from the presence of the required CID prefixes. `GraphReadiness.as_facts` exposes that result as `script_authored`, `stage3_authored`, `beats_authored`, and `beats_compiled`. `inspect_sandbox` applies an unfinished-authorship override for `OUTLINE_WAVES`, but this inspected file does not apply an equivalent whole-script completion override [E04]. `require_authoring_gate` accepts the script readiness result [E06].

By contrast, Story Atom `production_authoring._source_context` rejects unfinished authoring calls, stale required source, duplicate scoped identities, and incomplete explicit source closure [E16]. A graph can therefore satisfy a weak shape observation without satisfying the downstream production input contract. A caller may add other checks; those guards must be traced rather than assumed absent.

**Required correction:** move authoritative authored completion proof to a source-owned, revision-bound contract backed by the existing accepted-call/frontier evidence. Keep CID census as diagnostics. Reuse the same stage-specific acceptance predicate at publication and downstream admission. Do not make Script Review depend on later legacy media waves.

**Required regression:** a partial script containing a valid `beat_` prefix but an unfinished required authoring call must not publish a complete script or admit frame work. A completed required frontier must not be blocked by an unrelated later media wave.

### CS-02. Packaged image leaves can stand in for rendered comic output

**P1. Verified helper behavior; native-path reachability must be proven.**

`progression._stage_completion('frames', ...)` accepts `stage4_packaged` as an alternative to pages-ready/pages-rendered for comic/page-primary paths [E05]. `GraphReadiness.as_facts` derives `stage4_packaged` from `pictures.complete`, where `pictures_shape` checks `image_<picture>` graph leaves, not accepted rendered page artifacts [E04]. `sidecar_pipeline_jobs.consumer_producer_fact_ready` has a corresponding comic video prerequisite using `stage4_packaged` [E07].

**Required correction:** authoring/package facts cannot certify rendered media. New-contract completion uses accepted production records and exact required output coverage. Historical alias handling must be fenced to its legacy protocol and cannot authorize new work.

**Required regression:** packaged comic image leaves with no accepted page output remain incomplete. Film frame counts must not substitute for comic page completion.

### CS-03. Later approval stamps imply earlier approval inside progression

**P1. Verified helper behavior; current command-path impact requires tracing.**

`progression._approved` checks the requested gate and all later gates for any nonempty timestamp [E05]. The helper itself does not require a matching run, source revision, plan revision, or explicit approval of that exact gate. This may be intentional compatibility behavior, but it is not the desired authorization contract for a new revision.

**Required correction:** approve one exact gate and input revision set. A historic later timestamp remains audit history, not retrospective authorization. Where existing approval rows lack binding, classify them as legacy/unknown and require an explicit migration decision rather than fabricating approvals.

**Required regression:** an old video approval does not authorize a newly revised script. A changed upstream dependency invalidates only the dependent approvals and outputs, preserving unaffected history.

### CS-04. Queue success has inconsistent meaning between helpers

**P1. Verified predicate disagreement; not a proven gate bypass.**

`progression.classify_job` treats a successful queue row without the durable completion fact as incomplete. `sidecar_pipeline_jobs.producer_job_blocks_approval` returns false for successful queue statuses even when `fact_true` is false [E05, E07]. A caller may separately require the fact, so this audit does not claim a confirmed authorization bypass.

**Required correction:** one operation-completion evaluator must return a typed decision consumed by both callers. Attempts report execution outcomes; only validated durable publication proves operation completion.

**Required regression:** successful exit with missing publication never opens a gate. A failed historical attempt cannot override a later valid completion for the same operation/revision.

### CS-05. Fact-read failure is projected as onboarding

**P1. Verified code behavior.**

`evaluate_progression` catches failures while gathering facts and returns `workspace_status='onboarding'`, `progress=2`, empty stages, and `readable=True`, with a diagnostic [E05]. That result can make an unavailable mature project look like a new project to consumers of those fields.

**Required correction:** represent unavailable/degraded projection explicitly; preserve the last known canonical snapshot with a stale marker where safe. Unknown is not incomplete, failed, approved, or onboarding. No mutation may be triggered by this read failure.

**Required regression:** failed graph/storage read leaves lifecycle unchanged, disables unsafe commands until refreshed, and shows an explicit refresh/availability state rather than restarting onboarding.

### CS-06. Prerequisite refusal is converted to an unproven wait narrative

**P1. Verified projection behavior; indefinite-wait incidence unproven.**

`apply_classifications_to_workers` converts a failed prerequisite refusal to nonblocking waiting and the message 'An earlier stage finished. Waiting to continue this step.' The branch does not establish that upstream completion is true or that an actual recovery operation is scheduled [E05]. Other helpers separately decide catch-up eligibility [E07].

**Required correction:** waiting must name the exact unresolved dependency, responsible owner, durable recovery action if one exists, and a bounded next check. A contract violation is not a promise that time alone will repair it. Keep human action distinct from machine/operator repair.

**Required regression:** unresolved producer, completed producer with queued recovery, permanent contract rejection, and transient unavailable reads produce different typed outcomes. There is no anonymous perpetual wait.

### CS-07. The Director consumer rewrites constrained output before validation

**P1. Verified on the #847 candidate, with the relevant repair helpers already present on main.**

`decision._sync_locked_baseline_fields` restores locked shot/design fields. Video validation restores a nested contract version and `_retain_authored_reference_constraints` unions/clamps reference constraints before validation. #847 retains these repairs before calling source-owned content composition [E13]. The patch correctly removes another repair that previously added inspection claims on behalf of the model.

**Required correction:** for newly prepared content v2 requests, assignment-owned fields belong to the frozen preparation and source-owned composer, not the model response. Reject authored reference/inspection violations instead of rewriting them. Never implement this by weakening the validator. Historical request behavior is a separate, versioned compatibility policy.

**Required regression:** v2 rejects a supplied assigned identity even when its value happens to be correct; the composer inserts the frozen value. Changed locked meaning, expanded reference authority, and fabricated inspection claims cannot be repaired into a ready decision.

### CS-08. Composition input and provider response are not the same evidence object

**P1. Verified at the #847 composition wrapper; global raw-response persistence was not exhaustively audited.**

`direction_content.compose_content` takes a dictionary, serializes it with `json.dumps`, calls the Story Atom composer, and returns only `result.decision` [E14]. Validation has already mutated some fields [E13]. Story Atom returns a receipt binding prepared content, exact composition-input text, effective decision, and composed pointers [E15, E23].

Thus the composition hash in this call path hashes a serialized derivative, not necessarily the original provider response. Duplicate JSON members cannot be recovered after ordinary parsing has collapsed them. The wrapper also discards the composition receipt at this return boundary. This does **not** mean the wider paid subsystem never retained the provider response.

**Required correction:** persist and link the original provider artifact, exact extracted model text, frozen preparation, full composition receipt, and effective decision. Prefer exact text as composition input. An intentional pre-composition transform requires its own named policy, input/output hashes and retained receipt; it cannot masquerade as raw evidence.

**Required regression:** duplicate members and nonfinite values reject before lossy parsing. Replaying identical archived inputs yields the same receipt without a provider call. A stored provider hash cannot be replaced by a normalized decision hash.

### CS-09. Upstream capability exists but consumer selection remains older

**P2. Verified version split; not inherently a compatibility defect.**

Morpheus main's installed Story Atom pin is `47f9912...`; upstream `0fceb83...` adds `storyatom.director_content/v2`. #847's wrapper accepts only `storyatom.director_content/v1` [E11, E14, E15, E23]. Director semantics v2, content composition v2, the handoff schema version, the prompt release, and the Git SHA are different identifiers.

**Required correction:** publish a tested compatibility tuple and intentionally select content v2 for new requests after the upstream pin is approved. Preserve old requests' recorded policy. Installation alone must never upgrade saved requests. Keep pin/gitlink agreement and forbid runtime environment overrides.

### CS-10. #847 changes frame review semantics beyond normalization

**P1 policy review. Verified diff; intended product migration needs explicit disposition.**

In `pipeline/directing/runtime.py`, #847 changes frame lane registration to `automatic_clear`, makes frame automatic continuation independent of the prior review policy, and broadens the pending-frame continuation branch [E24]. Main already contains a migration removing machine observation as an independent acceptance veto [E21]. These are related but not identical decisions.

**Required correction:** retain the intended autonomous new-frame workflow, but explicitly decide how saved runs with other review policies are handled. The default in this proposal is no silent policy widening: keep the archived policy or require an owner-authorized, revisioned migration. Do not add a new human gate or reinstate an observer veto simply to solve this issue.

**Required regression:** new automatic runs continue without per-frame approvals; older differently authorized runs cannot change review semantics merely because a new worker image starts.

### CS-11. Architecture documentation contains older competing target rules

**P2. Verified document content; runtime adoption not assumed.**

The earlier `Gate Flow Contract` proposes useful one-writer/read-only ideas, but also describes completion by export artifact existence, a fixed short silence-to-retry rule, and a migration away from older fields [E22]. These must not be copied blindly into the new contract spine. The present operation registry and production-run code are more specific in several areas [E02, E09].

**Required correction:** record a supersession/deletion ledger. Supersede precise incompatible rules after review; do not duplicate whole architecture notes or claim old migrations are complete. Missing heartbeat, unknown provider outcome, missing artifact, and missing publication require different recovery behavior.

### CS-12. Scope/pacing policy remains an explicit unresolved owner boundary

**P2. Documented gap, not an independently reproduced runtime defect.**

#847's normalized-handoff note says frame target is pacing guidance and that the vendor Scene Agent numeric-selection policy is still a separate policy to reconcile [E18]. Do not make schema normalization silently decide this creative policy.

**Required correction:** preserve current authored selection in historical runs. For new production, keep money/call limits as hard authority and desired frame count as pacing guidance. Any change to source selection/omission obligations must be an explicit Story Atom policy revision with fixtures for carried dialogue, required chronology, and source completeness.

## 5. Authority conclusions

The repositories do not simply lack contracts. They already contain several strong contracts, plus overlapping interpretations and compatibility paths that answer similar questions differently.

The immediate architectural distinction is:

| Question | Target authority |
|---|---|
| What story and source meaning were authored? | Story Atom's accepted source records and validators |
| Did required authoring for this stage finish? | Story Atom's stage-specific completion proof, published durably by the host |
| May the next operation start? | Morpheus command/transition authority using exact proof, approval, policy and financial authorization |
| Which frame/clip is assigned and how should it be directed? | Morpheus production planning/director domain, constrained by source-owned semantics |
| Was an output accepted for this run/revision? | Morpheus fenced production commit, not file existence or a free-standing observer recommendation |
| What is owed/settled? | Existing financial ledger/settlement authority, not UI or execution status |
| What should Studio show? | A derived, revisioned read projection; no independent admission authority |

A schema living in Story Atom does not give Story Atom ownership of Morpheus scheduling or spending. A Morpheus worker executing a transaction under a valid fence is not a second authority: it is an authorized writer for the owning domain. One logical owner does not require one physical process.

## 6. Required remaining evidence, with bounded scope

WP0 must complete these checks before production-affecting changes:

1. Enumerate every caller/writer of the named gate helpers and canonical facts, including API approval paths, worker transitions, SQL RPCs/triggers, project state projection, recovery and any tool/API surfaces. Prove which legacy paths can reach modern runs.
2. Trace the full raw provider response -> paid archive -> Director validation -> composition -> acceptance chain, including failure and restore paths. Do not assume CS-08 proves all archival storage is absent.
3. Inspect deployed-version and migration evidence only when separately authorized. Repository code is not live runtime evidence.
4. Identify which existing storage/operation/checkpoint records can carry the specified proof without creating parallel truth. Produce a field/RPC mapping; introduce new columns or tables only where the reviewed mapping proves a gap.
5. Run differential tests against main and #847 in isolated checkouts. Record inherited failures versus candidate regressions, exact commands, exit codes and revisions.
6. Resolve the docs' local test-environment guidance versus issue #786's production-only release scope before using credentials. This plan creates no new staging product or environment and authorizes no live mutation.

## 7. Commit-pinned evidence index

Links identify source inspected for this audit. Function names above locate the relevant sections; line numbers are intentionally not invented.

[E01]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/AGENTS.md
[E02]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/pipeline/storyatom/operation_contracts.py
[E03]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/pipeline/ensemble/spec.py
[E04]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/pipeline/storyatom/readiness.py
[E05]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/pipeline/storyatom/progression.py
[E06]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/web/authoring_gate.py
[E07]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/web/sidecar_pipeline_jobs.py
[E08]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/web/sidecar_pipeline_gates.py
[E09]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/pipeline/production/runs.py
[E10]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/pipeline/storyatom/contracts.py
[E11]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/vendors/STORY_ATOM_REF
[E12]: https://github.com/House-Epoch/morpheus-wire/pull/847
[E13]: https://github.com/House-Epoch/morpheus-wire/blob/7818a4246d282d4516d96ac4c5faaeece427f3e3/pipeline/directing/decision.py
[E14]: https://github.com/House-Epoch/morpheus-wire/blob/7818a4246d282d4516d96ac4c5faaeece427f3e3/pipeline/directing/direction_content.py
[E15]: https://github.com/House-Epoch/story-atom/blob/0fceb83fafe661a5ab72e8e390603585dccf06a4/storyatom/contracts/direction_content.py
[E16]: https://github.com/House-Epoch/story-atom/blob/0fceb83fafe661a5ab72e8e390603585dccf06a4/storyatom/contracts/production_authoring.py
[E17]: https://github.com/House-Epoch/story-atom/blob/0fceb83fafe661a5ab72e8e390603585dccf06a4/storyatom/contracts/__main__.py
[E18]: https://github.com/House-Epoch/morpheus-wire/blob/7818a4246d282d4516d96ac4c5faaeece427f3e3/docs/01-architecture/MS%20Normalized%20Production%20Handoff.md
[E19]: https://github.com/House-Epoch/morpheus-wire/actions/runs/35040677004
[E20]: https://github.com/House-Epoch/morpheus-wire/issues/786
[E21]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/supabase/migrations/20260913220000_remove_frame_acceptance_gate.sql
[E22]: https://github.com/House-Epoch/morpheus-wire/blob/d63104dcdf4c245f4256ea0104187336b8f20b6e/docs/02-redesign/Gate%20Flow%20Contract.md
[E23]: https://github.com/House-Epoch/story-atom/blob/0fceb83fafe661a5ab72e8e390603585dccf06a4/docs/director_content_v2.md
[E24]: https://github.com/House-Epoch/morpheus-wire/blob/7818a4246d282d4516d96ac4c5faaeece427f3e3/pipeline/directing/runtime.py
