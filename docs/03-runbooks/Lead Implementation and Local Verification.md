---
tags: [type/runbook, project/morpheus-wire, verification, lead-implementation]
updated: 2026-09-13
status: active-workflow
---
# Lead Implementation and Local Verification

## Owner decision and precedence

The owner explicitly changed the workflow on 2026-09-13: the chat technical lead
writes the code and makes the PR changes. Local-machine agents independently
pull, test, reproduce failures and report. The lead fixes reported defects in the
PRs and supplies another exact candidate. This replaces the earlier A/B/C/D
implementation assignments, not the owner product contract or Q01-Q22 obligations.

This workflow applies to the sequential-director work in Morpheus #788 and
StoryAtom #136. Preserve all existing work. Do not delete local changes; preserve
and report their branch/diff before testing in a separate clean checkout. There
is no need to wait for the old A/B/C interface-acknowledgment ceremony. The lead
owns interface, migration, prompt, code and pin changes as one coordinated set.
Earlier handoffs remain product and evidence references, not permission for
local agents to resume autonomous coding.

## Roles

The lead inspects source and runtime evidence, implements changes directly on
owned/explicitly reassigned PR branches, supplies regression tests and a bounded
verification packet, assesses local reports, and corrects defects. Every update
must preserve concurrent published work or stop on a conflict; no force pushes.

Local agents are independent verifiers. They may install documented dependencies
in isolated environments, run tests/builds/security checks, create disposable
local services, rehearse merges without pushing, and prepare separate minimal
reproductions. They may not modify candidate source, prompts, schemas, lockfiles,
migrations, vendor pins or tests to produce a pass, weaken checks, push to the
implementation branches, or resolve merge conflicts by editing code. Return the
failure and smallest reproducer to the lead. Reproducer code is allowed only as
separate evidence, not an undisclosed change to the candidate under test.

Merge and live execution are operator roles granted separately for exact
operations after the report is reviewed. Passing tests alone is not release
permission. Morpheus #786 remains the record for exact-head/base clearance.

## Repeated cycle

1. Lead publishes a bounded code increment with exact consumer/vendor revisions,
   change scope, expected behaviors, tests, limits and current release blockers.
2. Verifier fetches the specified PR refs and checks their heads, bases, clean
   working trees and both vendor-pin authorities. Freeze those identities for
   the test run. A branch changing during testing does not change what was tested.
3. Verifier runs independently against a complete checkout and the actual
   supported environment. Compare baseline and candidate in separate checkouts.
   Report setup problems without editing application semantics to bypass them.
4. Verifier returns raw evidence and a verdict for the stated scope. The lead
   examines failures, adds corrections in the PR and returns the next packet.
5. Only a complete release candidate may receive merge clearance. Rehearse the
   actual intended dependency/stack/main combination and test that result. A
   content or base change invalidates evidence for the previous candidate.
6. After separate merge clearance, the operator rechecks exact heads and branch
   protections and merges only the named PRs by the named method. No admin bypass,
   auto-merge, inferred permission or independent pin correction.
7. After separate deployment/migration clearance, establish web/worker/vendor/
   prompt/schema/migration/executor provenance and run the nonspending probes.
8. After separate finite live-canary clearance, execute only the named test cohort,
   spend ceiling and recovery steps. Return output, accounting and runtime proof.
   A main merge does not itself authorize a deployment or a provider purchase.

## Local proof requirements

Follow current AGENTS/docs and checked workflow versions. The reviewed environment
uses Python 3.12, frontend Node 22, SQL Node 24 and FFmpeg. Record actual versions
and dependency manifests. Do not treat the lead's Python 3.13 selected-module
checks as this supported-environment proof. Do not depend on a particular browser
agent tool: a functioning isolated Playwright/browser runner is acceptable when
it exercises the real application. Missing tooling must be reported honestly.

Use no production/provider secrets for offline fixtures; deny provider network
access while exercising application paths. Local databases/storage fixtures
support narrower claims than real cloud restoration. No separate hosted staging
project is required by this workflow. Test the same production interfaces without
adding a local-only business-logic branch or treating disk as durable authority.

Run the packet's focused regressions plus impacted repository suites. For release
qualification, run the full supported backend/vendor, SQL, frontend, browser,
security, concurrency/recovery and media acceptance requirements. Keep actual
commands, exit codes, full logs, test IDs and counts. Classify introduced failures,
pre-existing failures, environment blocks, skips and unexecuted tests separately.
A passing component test does not close an unimplemented production requirement.

Supabase is durable authority. Prove cloud recovery by persisting, discarding
scratch, restoring and continuing. A screenshot, HTTP 200, mocked provider,
StorageDouble or metadata manifest cannot substitute for stronger evidence.
Read-only Railway/Supabase diagnosis is permitted. Redact tokens, signed URLs,
private source and raw media base64 from operational reports.

## Product invariants remain unchanged

StoryAtom: one complete output per enabled semantic agent, one pass through Wave
3.5 for the new film profile, no semantic continuation/truncation acceptance or
scene fan-out. Preserve full traceable context, symbolic source-grid references,
creative policy, canonical IDs and other vendor consumer profiles.

Frame Director: whole-story visual adaptation within the initialized frame budget,
one cinematic still at a time, exact authored renderer prompts, actual output
inspection, eligible tools and reference-material preparation. Video Director:
rolling motion/performance/speech direction, a correct opening anchor and complete
intended-clip references. Neither role is merely a grader or prompt formatter.

Use existing cast plates, location and prop images, and optional eligible prior
frames. Resolve cast -> age -> state from the relevant event/lane/instant. Use
existing catalog variant/component bindings, not ancestor unions or a new image
certification workflow. Later entrants need their cast plates; voice-only speakers
do not need fabricated visual appearance. Do not trim required references to fit
a route. Boards retain exact source mappings and require qualified conditioning.

Cinematic output is 16:9. Prefer qualified economical generation and selected-take
1080p finishing where total quality/cost justify it. Reference preparation, retakes
and upscales are not extra story-frame positions. Never repurchase a good clip
because finishing failed. Frame-position admission must occur before paid dispatch.

Preserve Project/World/Frames/Video/Pages, useful progressive publication,
revision-safe hydration and authorized edit/recovery actions. No new budget form,
per-frame human approval or browser-dependent autonomous execution. All Q01-Q22
remain tracked. The lead, not a local verifier, owns implementing outstanding gaps.

## Verification report schema

Return one of LOCAL_VERIFICATION_PASS, LOCAL_VERIFICATION_FAIL or
VERIFICATION_BLOCKED_ENVIRONMENT, scoped to the packet. None authorizes release.

Include:
- Packet ID and tested consumer/vendor/target-base SHAs, clean status and pin check.
- Branch/PR IDs, relevant contract and migration hashes, effective dependency versions.
- Commands, platform, exit codes, counts and paths to raw logs and reproductions.
- Independent adversarial checks, source-to-subprocess captures, baseline comparison.
- Every failure with observed/expected behavior and minimal reproducible steps.
- Q01-Q22: implemented/wired/tested/observed/missing/out-of-scope with evidence.
- Merge rehearsal result; conflicts are reported, never fixed silently.
- Production changes and paid calls performed: normally NONE in verification mode.
- Explicit remaining gaps, risks and NOT_READY_FOR_RELEASE when the packet is partial.

For an authorized live proof, add deployment/source identities, post-deploy probe,
run/artifact/provider-request lineage, actual playback/audio/download evidence,
usage reconciliation, recovery observations and rollout/rollback results.

## Current packet: lead-chain-20260913-v1

This is a COMPONENT verification packet, not a release candidate. It corrects
chained appearance instants in the already exposed vendor resolver, pins the
published candidate dependency in both consumer authorities, and adds real
vendor/consumer subprocess regression tests. Scene-free startup, pre-spend frame
reservation, rolling tool execution and other audited product gaps remain open.

Vendor pre-patch head: e96a60ec305d6df540ab86e9870c9b663d6de124.
Vendor candidate: d9438e1f2ca211553c9360845e029eedeb173814.
Consumer pre-patch head: 1eb0bc8a12f68fd26a2bcacb551a5461eb2c185b.
The consumer candidate is the commit containing this packet, recorded exactly in
the PR handoff comment. Do not silently replace it with a moving branch head.

For cross-repository OFFLINE integration only, the consumer references the
published immutable vendor PR commit before main merge. This is not approval
to deploy an unpublished vendor release or bypass the Vendor Pin Bump runbook.
For production, land the reviewed dependency on vendor main first; the lead
reconciles the final immutable pin and consumer tests before consumer merge.

Focused commands in complete isolated checkouts:

StoryAtom:
```sh
python -m unittest tests.test_state_transition_chains tests.test_appearance_transition_chains tests.test_sequential_consumer_contracts -v
```
Morpheus:
```sh
python scripts/bump_story_atom.py --check
python -m pytest tests/test_appearance_chain_vendor_boundary.py tests/test_semantic_profile_vendor_boundary.py tests/test_sequential_run_policy.py tests/test_catalog_reference_inputs.py tests/test_sequential_integration_references.py -q
```

Then run the impacted broader vendor/consumer suites using the checked repository
commands and independently reproduce A -> B -> C before, between and after;
independent conditions; reversed projection order; impossible ordering; cycles;
branches; overlapping and adjacent clip intervals; exact graph preservation.
Do not require provider access to prove this mechanical correction.

Lead-executed evidence: 14 pure module tests passed on Python 3.13.5, including
126 enumerated side combinations for chains of one through six transitions, plus
byte compilation. The old exact selection block was verified against its Git
blob and reproduced the two endpoint failures. The 13 public-resolver/subprocess
and five consumer subprocess cases are WRITTEN BUT UNEXECUTED in the lead's
selected-source environment; full installed-repository proof is your assignment.
No new cloud/DB/browser/provider/live result is claimed here.
