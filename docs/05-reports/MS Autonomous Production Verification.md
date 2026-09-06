---
tags: [type/report, area/media, project/morpheus-wire]
updated: 2026-09-06
---
# MS Autonomous Production Verification

Implementation: [[MS Autonomous Sequential Production]]. Release branch:
`codex/autonomous-sequential-media`, based on `d4c2b248` from current main.

## Automated evidence

- Entire PostgreSQL contract suite: 432 passed, including 57 automatic-policy
  tests executing the additive migration. The new cases cover clip machine
  acceptance, retained differences, exact provider/usage/frame/delivery binding,
  stale human decisions, bounded repairs, frame-to-video continuation,
  production AV reservation replay and fenced submission.
- Initial expanded Python media suite: 1,001 passed, nine failures. Four
  failures reproduced on main (gateway projection fixtures omitted
  `media_status`; historical recovery fixtures expected new input preparation).
  Those fixtures were corrected. The other failures were updated test doubles
  for the newly required AV service, consolidated budget projection and
  historical policy routing. Focused reruns and final release results follow.
- Full frontend suite initially had 579 passes and one obsolete expectation
  for the removed review-policy selector; its corrected component suite passes.
- TypeScript build passes. ESLint has zero errors and one existing
  `TimelineBar.tsx` hook dependency warning.
- Production AV cold replay test passes with one intercepted POST, one settled
  usage identity and retained malformed-response evidence. Recovery works after
  authorization closes; new submission does not.
- Worker assembly test uses actual FFmpeg, persists four export kinds, discards
  temporary directories and re-reads their exact cloud manifests. The focused
  output/runtime suite passes 26 tests.

These tests use synthetic provider and cloud adapters or an isolated local
Postgres engine. They do not attest hosted visual quality, real provider
understanding, charges or browser-closed cloud execution.

## Hosted release evidence

PR 709 deployed web and worker revision `9d7cd2a69613`. Native Studio testing
found the inherited continuation function used `claim_count`, while the live
queue has `attempt_count`. The first amendment rolled back without charges or
policy changes. Additive migration `20260907051000` corrects the exact live
function; the SQL fixture now matches that column and all 57 policy tests pass.
The websocket route also now binds its authenticated identity before spawning
the shared feed (HTTP middleware does not bind websocket scope); eight focused
identity/feed tests pass.

The native Studio retry recorded amendment
`54bfc541-4908-4a61-b985-72852a48abd9` at `2026-09-06T19:35:24Z`, from version
6 to 7, preserving prior context and accounting. The frame job became running.
The native Studio tab was then closed to test worker-owned continuation.
These observations establish admission, not yet completed media production.

The exact migration from commit `b1e92034` was applied successfully to the
Morpheus Supabase project on 2026-09-06. Its migration-history version was
aligned to the repository version `20260907050000` after the connector assigned
an execution timestamp. Anonymous execution is denied and worker execution is
granted for the new AV reservation RPC. Security advisors report no findings
for the new functions. Brass Key remains version 6 with its prior policy.

GitHub Actions did not start because GitHub reported account billing/spending
restrictions. The owner explicitly instructed that Actions be ignored. Local
and hosted checks remain required; no Actions pass is claimed. The full
frontend suite now passes all 580 tests and the production build passes.

Pending deployment and live verification. No generation or policy transition
has been performed as of this pre-release report. The Brass Key run is
`b1c71e04-fd7f-4c5b-95e7-7bec27800e82`; its pre-transition version is 6,
policy `human_every_frame`, committed cost 3,115,536 microUSD and held cost
2,598,304 microUSD. The authorized maximum is 40,000,000 microUSD including
10,000,000 microUSD repair allowance. Its existing image count is one.

The release must record migration application, identical web/worker revisions,
post-deploy probe, native Studio verification, the exact policy amendment,
first-frame reuse, updated second-frame storyboard context, machine clip
evaluation, browser-closed continuation and final export. Do not interpret
this pre-release section as a live-generation claim.
