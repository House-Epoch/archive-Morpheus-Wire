---
tags: [type/report, area/reliability, area/production]
updated: 2026-09-12
---
# Orchid recovery repair

## Diagnosis

Draft Story Atom PR #90's invariant is already present in deployed thinking
lines 522–527, emit dialogue[] contract, final ask, and speech validator at
pin cb2d530a925207399036ee53aa3b7d855b1a05ae. Merging the old prompt-only PR
would not fix the observed failure.

The second preserved Chrono response contains one lane_1 and no chr_ nodes,
has_more=true, normal finish_reason=stop. Its recorded model is gpt-5.6-sol,
provider OpenAI, input_tokens=281735, output_tokens=1105. It was incomplete,
not an accepted chronology. The ownership findings were advisory; the separate
has_more completeness barrier stopped the wave. Root cause of the model's
severe under-answer is not yet proven; large context is a contributing hypothesis.

The earlier failure triggered a broad checkpoint retry, replaying previously
paid authoring. The cloud ledger still contains an older unparsed Viewer subject
chr_0049__chr_0072 at wave 3.5 as well as current incomplete Chrono main at wave 3.
Recovery must not lose either obligation.

Studio/backend projection explicitly rewrote terminal revision errors with a
supported retry action into non-retryable active refreshes. Navigation also
allowed an inferred review gate to outrank incomplete authoring.

## Implemented locally

- Story Atom makes speech ownership structurally blocking, preserving output.
  Both the answer and effective current chronology are checked; counts are saved.
- Chrono is checked before buying independent Wave 3 sibling work; a failed wave
  records stopped_at. No automatic paid structural repair loop is introduced.
- Morpheus selects the earliest incomplete wave from the cloud-hydrated ledger.
  New resume-incomplete mode can retain proven completed independent Chrono
  siblings; intervening upstream work or stale nodes invalidates reuse.
- Approval and direct preproduction/reference dispatch require complete authoring
  and a packaged authored revision before approval, pricing, or queue writes.
  Casting also requires complete preparation. Preproduction receives that exact
  accepted revision. Readiness/graph reads execute off the gateway loop in scope.
- Terminal revision actions survive server/browser projection. Incomplete story
  authoring outranks downstream replanning and stale review gates. Resume story
  uses the existing authenticated worker retry API for atom_outline.
- Project-list attention prefers incomplete authoring over its failed consumer;
  a terminal replan is described as needing a plan, not active refreshing.

## Evidence and validation

Same project: orchid__fresh_director_v2__20260912_1789198112557_48wptyg0gy2nzfer91f8n7832a.
No further paid production work or workflow mutation was performed during diagnosis.

Read-only cloud store asset cea1a51c-982d-4f10-95c9-1a77eb17e721 has SHA-256
ecdf51e507c93ce26a588000868bea15813e7b97dc658a0213181ba8b150d01f. Inspecting a
fresh downloaded copy with scope feature-length selects waves 3,3.2,3.4,3.5 and
proves all three independent Chrono siblings reusable. This proves checkpoint
selection, not successful paid recovery. Supabase/Storage remain canonical.

Local provider-mocked regressions prove immediate structural stop, preserved
outputs, exact recovery, and upstream-change invalidation. A storage transport
test uses real CloudArtifacts and Store interfaces to persist/index a checkpoint,
discard original scratch, read it with a fresh artifact client, hydrate a new
worker directory, and recover the same frontier. It is a deterministic transport
double, not a claim of live write/restart success.

Affected backend group: 138 passed; two additional direct-dispatch guard tests
passed afterward (23 total in the recovery file). Package and dispatch group:
111 passed. Full frontend suite: 619 passed. Navigation includes stale casting
plus terminal Chrono and preproduction errors; clicking Resume story calls
atom_outline retry and neither approval nor production start. TypeScript and
production build passed. Lint passed with one existing TimelineBar hook warning.
All 508 SQL budget contract tests passed. The full backend run was stopped after
confirming the published-pin guard rejects the paired-but-unmerged vendor
checkout (`Story Atom installed revision does not match vendors/STORY_ATOM_REF`).
It is not an all-green backend result; rerun against the upstream main pin.
Vendor focused completeness/speech group: 33 passed, 4 subtests. Broader vendor
runner has the same 19 failing test identities on untouched pinned main; includes
pre-existing fake-provider signature and prompt/roster drift. Release checks remain
required; these baseline results are not a claim of all-green vendor tests.

Visible browser verification used the actual ProgressButton and worker projection
with a clearly labeled synthetic fixture. It displayed Resume story, retained
atom_outline, and changed to active outlining after selecting recovery; console
warnings/errors were empty. Screenshot:
C:/Users/thriv/.codex/visualizations/2026/09/12/01a09481-bfaa-7132-b916-3dfec391f9fe/orchid-repair-control-local.png.

## Remaining release and live proof

Story Atom [PR #126](https://github.com/House-Epoch/story-atom/pull/126)
contains commit 73d8e11. GitHub requires one approving review; the normal merge
attempt remains blocked. User authorization to commit/push/merge is recorded,
but does not constitute a GitHub approving review. The paired Morpheus draft
deliberately keeps the published vendor pin unchanged until upstream lands.
Its recovery flag and integration test depend on that pending pin update.
Paired draft: [Morpheus PR #769](https://github.com/House-Epoch/morpheus-wire/pull/769).

Land the reviewed Story Atom change on main, update both Morpheus pin authorities,
pass applicable vendor/backend/frontend/CI checks, deploy matching web and worker
builds, and pass the mandatory post-deploy probe. Resume this exact Orchid project
through the supported action. Verify preserved prior calls, new call counts,
cloud checkpoint/settlement, complete chronology and package, then explicit v2
opt-in and the accepted-frame → next-context → accepted-clip → continuation proof.
No completed film, production repair, deployment, or live recovery is claimed yet.
