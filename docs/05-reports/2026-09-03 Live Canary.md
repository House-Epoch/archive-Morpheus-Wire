---
aliases: [live canary 2026-09-03, first canary after cutover, canary proof]
tags: [type/report, project/morpheus-wire, status/done]
updated: 2026-09-03
---
# 2026-09-03 Live Canary

First full pipeline run on production after [PR #626](https://github.com/houseepoch/morpheuse-wire/pull/626)
merged (main `cacd8d46`, both Railway services `SUCCESS` at 16:02 UTC,
`/version` reports the commit and `storyAtomPinMatches: true`). Driven from
the Studio at `app.morpheuswire.io` as the owner, with read-only PostgREST
queries and Railway logs alongside ([[Supabase Read-only Queries]]).

## Project

- id `canary_0903_clean_cutover_1788451449281_35ernzc5khzhrn00385f8qr40j`
- film scope, style Live Retro Grain, frame budget 6, creativity Strict, no uploads
- authored by Story Atom: 7 moments, 2 cast, 1 location, 1 prop, 6 frames, 2 dialogue lines placed on frames

## Jobs (all attempt 1, no retries, no error rows)

| Stage | Job id | Started | Done | Wall time |
|---|---|---|---|---|
| atom_outline | `4c7c1c5f` | 16:07:24 | 16:10:00 | 2 m 36 s |
| preproduction_build | `c026ee85` | 16:11:06 | 16:11:26 | 20 s |
| reference_build | `432f6ada` | 16:12:16 | 16:14:27 | 2 m 11 s |
| script_generation | `46aa4180` | 16:16:36 | 16:18:35 | 1 m 59 s |
| frame_generation | `61815e22` | 16:19:57 | 16:21:36 | 1 m 39 s |
| video_generation | `6b074ee4` | 16:24:18 | 16:29:14 | 4 m 56 s |
| export | `a6a9c6bb` | 16:30:25 | 16:30:55 | 30 s |

Project created 16:04:22, `complete` at 16:31:01. Six gate approvals from the
Studio header button, every approve `200`, zero `409`, zero toasts, no reload.

## Durable facts

- Asset index: 252 rows after references, 6 `frame_image`, 22 `video_clip`
  (6 clips, one dialogue tail extension with its concat manifest, Whisper
  transcripts and audits). Immutable kinds landed under content-addressed
  keys (`<project>/objects/<kind>/<sha256>.<ext>`) and rendered in the Studio
  through the signed-URL batch.
- Reference plates carry burned-in labels from the Story Atom graph
  (`STATE ADA MORNING ROUTINE…`); zero `reference_label_resolution_failed`.
- Worker: `worker_job_complete` for every stage with `return_code 0`;
  synced 220 / 245 / 479 / 530 / 531 assets per stage; `0 × [ERROR]` in the log window.
- Output tab offers Final film, clips ZIP (6), frames + prompts ZIP (6),
  storyboard PDF (6), script, bible media ZIP (19); project wiki pending.

## Money

| Source | Value |
|---|---|
| `morpheuswire_credit_transactions` for the project | 24 rows, all `job_settle`, sum −91 |
| by reference kind | usage_job −39 (Story Atom authoring), media_item −52 |
| `morpheuswire_media_item_charges` | 20 items settled: references 8 → 12 CR, frames 6 → 6 CR, clips 6 → 34 CR; provider cost $1.71 |
| wallet | 326 → 235 (first debit balance_after 306, last 235) |
| Studio usage badge | "91 credits used across 24 wallet transactions" |

Control totals agree: ledger sum equals the Studio badge, and the media-item
rows equal the media debits.

## Observed, not blocking

- After `script_generation` completed, the header button read "Scripting in
  progress, about 10 minutes, 0 %" for roughly 30 s before the poll caught up.
  This is the stale-snapshot window the [[Gate Flow Contract]] bounds at 3 s
  (WP-1 realtime push).
- The worker still spawns the deleted `scripts/generate_phase_comparison_report.py`
  after each job (`worker_pdf_report_failed`, return code 2). Harmless; WP-2
  "dead report generator" item.
- The gateway logged `assets_hydrate_on_spawn_failed TimeoutError` for older
  projects' sidecars while the dashboard was open, and `event_loop_stall`
  around 1 s — both pre-existing patterns, see [[Incident Playbook]].
- The Script tab renders raw ids (`cast_ada`, `loc_lighthouse_kitchen`) in the
  scene prose; a Story Atom presentation question, not a pipeline fault.
- `morpheuswire_credit_holds` still carries 200 open holds for the owner
  (1 045 credits) from before post-paid billing; WP-7 drain.

## Not applied in this deploy

The two migrations shipped in the PR are not yet applied to production:
`20260903090000_archive_v5_projects.sql` and
`20260903170000_morpheuswire_agent_plan_commits.sql`. Until the second lands,
Morpheus `plan_preview` / `plan_commit` fail closed. The canary did not use
Morpheus chat.

Related: [[Developer Checklist]] · [[Definition of Done]] · [[2026-09-03 Cleanup Report]] · [[Deploy]]
