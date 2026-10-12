# Story Atom / Morpheus contract-spine handoff

Status: **PROPOSED, DOCUMENTATION ONLY, IMPLEMENTATION HOLD**. Prepared 2026-09-19. No source code, schemas, prompts, databases, vendor pins or production behavior are changed by this note.

## Canonical planning authority

The cross-repository coordination PR is [Morpheus Wire #848](https://github.com/House-Epoch/morpheus-wire/pull/848). The complete specification belongs there, not in a second independently maintained copy here.

Read all three notes at the frozen planning commit `64c15ce9e70f7abd8a9996ff1e3f15cf1ea8d4c9`:

1. [Contract Spine Audit](https://github.com/House-Epoch/morpheus-wire/blob/64c15ce9e70f7abd8a9996ff1e3f15cf1ea8d4c9/docs/02-redesign/contract-spine-20260919/Contract%20Spine%20Audit.md).
2. [Contract Spine Specification](https://github.com/House-Epoch/morpheus-wire/blob/64c15ce9e70f7abd8a9996ff1e3f15cf1ea8d4c9/docs/02-redesign/contract-spine-20260919/Contract%20Spine%20Specification.md).
3. [Contract Spine Agent Execution](https://github.com/House-Epoch/morpheus-wire/blob/64c15ce9e70f7abd8a9996ff1e3f15cf1ea8d4c9/docs/02-redesign/contract-spine-20260919/Contract%20Spine%20Agent%20Execution.md).

If the director approves a later plan revision, record that exact commit in the task manifest and reconcile changes. A moving branch name is not sufficient approval. [Morpheus issue #786](https://github.com/House-Epoch/morpheus-wire/issues/786) requires exact head/base SHA review and prohibits self-approval, auto-merge, production actions and bypass without separate clearance.

## Audited baseline and PR route

- Story Atom main: `0fceb83fafe661a5ab72e8e390603585dccf06a4`.
- Story Atom currently consumed by Morpheus main: `47f991211042a25283ae89ab93477ff4ec1e0a3f`.
- Morpheus main: `d63104dcdf4c245f4256ea0104187336b8f20b6e`.
- Morpheus #847 candidate: `7818a4246d282d4516d96ac4c5faaeece427f3e3`.

Morpheus's pin and gitlink agree. Upstream main is one commit ahead, adding assignment-owned Director content v2. That difference is an available capability, not proof of a broken pin. The recommendation is a new planning pair from each current main, preserving #847 as a bounded implementation candidate instead of adding the whole lifecycle refactor to it. Neither planning PR approves #847 or a production merge.

## Existing source-owned mechanisms to retain

[The subprocess entrypoint](https://github.com/House-Epoch/story-atom/blob/0fceb83fafe661a5ab72e8e390603585dccf06a4/storyatom/contracts/__main__.py) already provides mechanical prepare/accept/compose/validate operations. These need no provider or cloud credentials.

[Production authoring](https://github.com/House-Epoch/story-atom/blob/0fceb83fafe661a5ab72e8e390603585dccf06a4/storyatom/contracts/production_authoring.py), especially `_source_context`, already rejects unfinished authoring, stale required records, ambiguous scoped identity and missing explicit source closure. Reuse those owner rules rather than copying weaker versions into Morpheus.

[Director content](https://github.com/House-Epoch/story-atom/blob/0fceb83fafe661a5ab72e8e390603585dccf06a4/storyatom/contracts/direction_content.py) and [its v2 contract note](https://github.com/House-Epoch/story-atom/blob/0fceb83fafe661a5ab72e8e390603585dccf06a4/docs/director_content_v2.md) already distinguish frozen assignment fields from permitted model-authored content. Content v2 excludes assigned identities and locked design fields from the model response, composes them from frozen context, and then applies ordinary validation. Supplying an excluded field is invalid even if its value is correct.

The composer receipt binds preparation, exact composition-input text, effective decision and composed pointers. Its input-text hash is not automatically the provider-response artifact hash. Consumers must preserve and link both when they differ.

## Story Atom authority boundaries

Story Atom owns narrative/source meaning and its authoring completion rules. It also owns the mechanical SDK's shape/semantic validation and declared response composition. Morpheus owns hosted project identity, lifecycle, production assignment/direction, approvals, spending, execution, acceptance and operational persistence.

A schema located in this repository does not grant it Morpheus scheduling or billing authority. Keep standalone SQLite operation valid; do not add a Morpheus database or cloud credential requirement to the pure SDK. Hosted Morpheus remains responsible for durable checkpoint publication and cold restoration.

Do not rewrite source to fit a downstream frame plan. Do not require later legacy image/video waves to prove Script Review ready. Do not turn a Viewer or media observation into a new independent gate. Do not turn frame-count pacing guidance into an unapproved numeric source-selection policy or change money limits.

## Upstream work package: WP2

**Dependencies:** WP0 current/target evidence and G1 approval of the exact contract package in #848. Implement in a separate, uniquely owned branch/PR after approval. This companion remains docs-only.

### A. Source-owned stage completion

Expose an existing owner operation or implement the proposed `storyatom.authoring_completion/v1` mechanical proof, as specified by CS-C02. First trace the existing accepted-call/frontier/checkpoint readers and freeze their exact mapping. Do not infer completion from a prefix census, process exit, file existence or a Morpheus UI status.

The proof binds source-side identity, input/graph hashes, authoring revision, scope, outline/script stage, producer commit/frontier policy, required calls, accepted receipts, unfinished calls, status and typed issues. Required-stage membership comes from the executable source policy. Cached accepted work is valid only for the exact effective input. Return incomplete/invalid honestly; do not create missing nodes or provider work to make the proof pass.

The operation stays pure. Morpheus publishes the resulting proof and source checkpoint under its own tenant/fence/Storage/Postgres contract. The source SDK does not admit the next production operation.

### B. Composition and compatibility

Retain content v1 behavior and the existing opt-in v2 implementation. Installing a newer commit must not upgrade saved requests. The work may require additional conformance fixtures or receipt documentation rather than new composition code.

Do not weaken validators to accept Morpheus's pre-validation repairs. Assigned fields should be absent from new response schemas; reference choices/constraints, inspection claims and permitted creative content remain authored and must pass strict validation without repair.

Retain duplicate-key/nonfinite/incomplete JSON rejection and full receipts. Blocked responses remain blocked. Shared schema changes are made here once and consumed through the pinned subprocess, not through manually synchronized copies.

### C. Required fixtures and tests

Coordinate exact fixture digests with Morpheus. Required cases include:

- Partial script with at least one beat but unfinished required calls is not complete.
- Complete story-plan frontier is not blocked by absent later media waves.
- Missing/stale closure, duplicate identity and invalid source extent reject with specific owner errors.
- Explicit authored empty-cast/omission is distinguished from missing work.
- Identical preparation and exact archived response text produce identical composition receipts without providers.
- New v2 response includes an assignment-owned field: reject, even if correct.
- Expanded reference authority, fabricated inspection and changed locked semantics are not repaired into success.
- Content v1 and historical no-policy cases preserve their selected behavior or explicitly reject unsupported use; they never become v2 implicitly.
- Duplicate JSON members, NaN/Infinity and truncated JSON reject before lossy parsing.
- Wrong producer/policy tuple cannot be silently accepted by the consumer.

The full test IDs and expected host effects are T01-T36 in #848. These requirements are **not claims that tests were run during this planning audit**.

## Implementation and release ordering

1. Finish the source evidence mapping and approve the contract/fixture package.
2. Implement the minimal source-owned change and prove standalone plus cross-repository compatibility.
3. Submit the source implementation PR with full head/base SHAs, tests actually executed, changed semantics, consumers, rollback and fixture digests. HOLD for director review.
4. Only after an upstream commit is approved and available on the intended integration line may Morpheus update both its pin file and submodule gitlink to the same exact SHA under the existing vendor-bump procedure.
5. Morpheus then selects the new policy only for newly prepared requests; archived request policy is preserved. Cross-repository conformance must pass before new dispatch is enabled.
6. No automatic merge/deployment/paid canary or production data rewrite follows from any of these steps.

## Companion checklist

- [x] Record source-owner evidence and link the canonical Morpheus plan.
- [x] Distinguish existing content v2 capability from proposed authored-completion work.
- [ ] WP0 source frontier/receipt mapping complete and reviewed.
- [ ] G1 exact contract and fixture revision approved.
- [ ] WP2 implementation branch/PR created after authorization.
- [ ] Pure source completion behavior and negative cases verified.
- [ ] Existing v1/new v2 compatibility and complete receipt retention verified.
- [ ] Source tests and consumer conformance tests actually run at exact SHAs.
- [ ] Director approval for any merge/pin integration obtained separately.

The source task is to publish a precise answer to 'what was authored and did this stage finish?', not to guess what Morpheus wants to hear so the next gate turns green.
