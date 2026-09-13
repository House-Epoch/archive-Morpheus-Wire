---
tags: [type/report, area/release, project/morpheus-wire]
updated: 2026-09-13
---
# Intent fixes and browser proof

**Status: partial implementation; release HOLD. This is not proof that all review findings are fixed.**

Candidate base: consumer `68705f3a67b19c71532ceb7ff1e89e57ac713bf4`
(PR #788); unchanged vendor `d9438e1f2ca211553c9360845e029eedeb173814`.
Branch: `codex/intent-alignment-fixes-20260913`. Changes were made in an isolated
worktree; the original working directory's changes were preserved.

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

[Studio tests/build](2026-09-13-intent-fix-proof/studio-fixed.txt),
[lint](2026-09-13-intent-fix-proof/studio-lint.txt),
[consumer run including timeout](2026-09-13-intent-fix-proof/components-fixed.txt),
[isolated rerun](2026-09-13-intent-fix-proof/renderer-rerun.txt),
[PostgreSQL](2026-09-13-intent-fix-proof/frame-dispatch.txt).

The in-app Browser exercised `e2e/fixtures/intent-alignment.html` using the real
Studio store, export wizard, and API download helper. It observed progress
50→75 while story, frame and selection remained visible; rejected an incomplete
fallback; explicitly cleared content when requested; and downloaded through
the wizard with a synthetic bearer. The loopback endpoint recorded authorized
GETs with HTTP 200. No browser warnings or errors were returned by the console
inspection. The downloaded bytes are a labeled synthetic transport payload,
**not a generated film or a Supabase authentication proof**.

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
2. Connect the new catalog-reference policy, authored frame-prompt release,
   context-cache layout, appearance resolver and evolving coverage/completion
   checks to that actual loop, with trusted cloud provenance and saved contracts.
3. Establish a durable workspace publication protocol binding the database
   revision to the corresponding Storage artifacts, shared by HTTP and sockets.
   This patch does **not** reject an older complete same-project snapshot.
   An experimental broad database revision trigger was removed because its
   counter could not establish that a read contained matching Storage bytes.
4. Reconcile observer advisory versus blocking behavior, whole-clip/audio
   evidence, and the conflicting portions of older export/project-document and
   audiovisual PRs. They were not blindly merged.
5. Identify a non-production Supabase configuration and test account, then
   prove sign-in, project open, actual production progress, explicit stop,
   scratch discard/restart, rehydration, no repeated purchase, and export.
   The requested non-production configuration has not yet been supplied.
6. Run the complete release checks on the assembled revision. Deployment still
   requires the live post-deploy probe, latency budget, gateway stall-log check,
   and signed-in workspace smoke specified in [[Deploy]]. No release approval
   or hosted deployment is represented by this report.
