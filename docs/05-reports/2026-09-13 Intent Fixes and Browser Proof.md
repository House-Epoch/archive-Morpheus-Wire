---
tags: [type/report, area/release, project/morpheus-wire]
updated: 2026-09-13
---
# Intent fixes and browser proof

**Status: implementation in progress under owner reassignment; not deployed.
This is not proof that all review findings are fixed.**

Candidate base: consumer `68705f3a67b19c71532ceb7ff1e89e57ac713bf4`
(PR #788); unchanged vendor `d9438e1f2ca211553c9360845e029eedeb173814`.
Branch: `codex/intent-alignment-fixes-20260913`. Changes were made in an isolated
worktree; the original working directory's changes were preserved.

Owner follow-up on 2026-09-13 authorizes continued implementation despite the
absent leads' workflow STOPs. This report's remaining-work list is an engineering
status, not a requirement to wait for those leads. Cloud authority, preserved
requests, ownership, and spending controls remain binding.

## Implemented

- The authored frame-prompt response schema now selects AgentEnvelopeV2 from
  the actual vendor definitions bundle. It preserves the original definitions,
  rejects incompatible roots, and requires the existing exact renderer prompt.
- The new semantic profile checks every enabled agent's shipped role and emit
  file before dispatch. Missing, empty, and whitespace-only emits cannot fall
  through to the vendor's generic mandate. Historical profile selection is
  unchanged; the vendor's general fallback outside this consumer remains.
- The export wizard uses the existing authenticated output download helper,
  including its trusted-origin routing and external credential isolation.
- Partial workspace publications preserve omitted story/media/workflow fields.
  Explicit empty values still clear content. Incomplete snapshots cannot erase
  the current workspace or its project card. API normalization preserves the
  distinction between omitted collections and explicit empty collections.
- New migration `20260913195258_ms_frame_dispatch_positions.sql` consumes a
  frame position at the submission boundary, under the run budget lock and
  execution fence. Frame Director and image calls share a position. Uncertain
  submissions retain it; replay does not authorize resubmission. Clip Directors
  do not consume still positions. Old runs without the saved policy are inert.
- CI now runs real PostgreSQL acceptance/submission concurrency probes. A
  migration-version test prevents older PRs introducing duplicate timestamps.
- New v2 production runs persist `ms.direction_request_policy/v1`. Actual worker
  request construction selects the authored frame-prompt release, catalog-backed
  references, and stable-story/separate-catalog context layout. Creation retries
  preserve the original saved policy, including historical absence.
- Image and video preparation now build reference authority from the exact
  authorized run, frozen cloud catalog bytes, and accepted-frame board. Restoring
  a saved request repeats those reads instead of trusting a serialized authority
  object. Current/future/unaccepted selectable frames fail preparation. Rejected
  takes with no selectable roles remain available as observation evidence.
- Board revision advancement is separate from the run's frozen semantic/catalog
  revision. Saved image/video input restoration can reconstruct the exact old
  frame and clip slots from immutable acceptance transitions, including retake
  invalidation. It rejects missing, ambiguous, cyclic, or inconsistent history.
  This read-only projection grants no fresh dispatch or spending authority;
  fresh preparation still requires the current board. No new database tables
  or local persistence were introduced for this projection.
- Both production compilers consume that reference authority. Required catalog
  variants and cast-state components come from the authored intent; a prior
  frame's ancestry cannot substitute for a required plate. This does not yet
  implement the temporal appearance resolver or discover clip-wide entrants.

The new migration has **not** been applied to any hosted database.

## Evidence

All evidence below is local and uses synthetic data, without provider calls.

| Check | Observed result |
| --- | --- |
| Studio, Node 22.23.2 | 90 test files, 640 tests passed; TypeScript and Vite production build passed |
| Studio lint | Zero errors; one existing TimelineBar hook-dependency warning |
| Selected consumer/vendor boundaries, Python 3.12 | 127 passed, 20 subtests passed; one 30-second mechanical subprocess timeout |
| Isolated rerun of invalid renderer-text cases | All 4 passed; initial timeout remains recorded |
| Real PostgreSQL 17 dispatch probe | 4 cases passed, including concurrent read-committed/repeatable-read admission, replay, shared Director/image position, old runs, paused budget and stale fence |
| Migration versions | Passed |
| Vendor pin check | Committed gitlink, installed HEAD and pin file agree |
| Owner-authorized follow-up, Python 3.12 | 133 policy/media/runtime/history tests passed; 39 frame/clip acceptance and paid-Director tests passed |

[Studio tests/build](2026-09-13-intent-fix-proof/studio-fixed.txt),
[lint](2026-09-13-intent-fix-proof/studio-lint.txt),
[consumer run including timeout](2026-09-13-intent-fix-proof/components-fixed.txt),
[isolated rerun](2026-09-13-intent-fix-proof/renderer-rerun.txt),
[PostgreSQL](2026-09-13-intent-fix-proof/frame-dispatch.txt).

Follow-up evidence: [133 runtime and recovery tests](2026-09-13-intent-fix-proof/catalog-runtime-tests.txt),
[39 acceptance and paid-request tests](2026-09-13-intent-fix-proof/catalog-acceptance-tests.txt).
The recovery cases discard the prepared request, advance the board, and restore
from exact cloud artifacts plus persisted acceptance history. Their persistence
adapter is synthetic; this is not a hosted Supabase restart certification.

The in-app Browser exercised `e2e/fixtures/intent-alignment.html` using the real
Studio store, export wizard, and API download helper. It observed progress
50→75 while story, frame and selection remained visible; rejected an incomplete
fallback; explicitly cleared content when requested; and downloaded through
the wizard with a synthetic bearer. The loopback endpoint recorded authorized
GETs with HTTP 200. No browser warnings or errors were returned by the console
inspection. The downloaded bytes are a labeled synthetic transport payload,
**not a generated film or a Supabase authentication proof**.
The follow-up repeated the incomplete-update and export flow successfully;
the endpoint again recorded an authorized GET with HTTP 200, and the browser
console returned no warning/error entries.

[Authorized request log](2026-09-13-intent-fix-proof/browser-download.txt)

![Preserved workspace](2026-09-13-intent-fix-proof/preserved-workspace.png)
![Real export wizard](2026-09-13-intent-fix-proof/export-wizard.png)

Reproduce the browser fixture with Vite on loopback port 5283 and
`python tests/browser_download_fixture.py` on loopback 5284. Open
`http://127.0.0.1:5283/e2e/fixtures/intent-alignment.html` in the in-app Browser.
The fixture starts no gateway or worker and has no cloud credentials.

## Still required

1. Implement a scene-independent bootstrap and rolling production loop. The
   route still requires authored scenes; the runtime uses scene-indexed looks
   and a preauthored coverage plan. Merely saving the semantic profile does not
   deliver the owner's intended experience.
2. Connect the temporal appearance resolver and evolving coverage/completion
   checks to that actual loop. The catalog-reference policy, authored frame-prompt
   release and context-cache layout are now wired into new v2 requests on the
   existing scene-based loop; that is not the scene-independent product path.
3. Establish a durable workspace publication protocol binding the database
   revision to the corresponding Storage artifacts, shared by HTTP and sockets.
   This patch does **not** reject an older complete same-project snapshot.
   An experimental broad database revision trigger was removed because its
   counter could not establish that a read contained matching Storage bytes.
4. Reconcile observer advisory versus blocking behavior, whole-clip/audio
   evidence, and the conflicting portions of older export/project-document and
   audiovisual PRs. They were not blindly merged.
5. Use an isolated disposable Supabase setup or supplied non-production
   configuration and test account, then
   prove sign-in, project open, actual production progress, explicit stop,
   scratch discard/restart, rehydration, no repeated purchase, and export.
   A separate hosted staging deployment is not required by the implementation
   runbook. No supplied non-production account has yet been used in this proof.
6. Run the complete release checks on the assembled revision. Deployment still
   requires the live post-deploy probe, latency budget, gateway stall-log check,
   and signed-in workspace smoke specified in [[Deploy]]. No release approval
   or hosted deployment is represented by this report.
