---
aliases: [live census 0903]
tags: [type/report, project/morpheus-wire]
updated: 2026-09-03
---
# 2026-09-03 Live Census

Read-only PostgREST aggregates over production, taken before any change in this
session. Method: [[Supabase Read-only Queries]].

## Jobs — last 21 days (`morpheuswire_pipeline_jobs`)

| Job | complete | error |
|---|---|---|
| atom_outline | 49 | 3 |
| preproduction_build | 47 | 0 |
| reference_build | 41 | 6 |
| script_generation | 41 | 0 |
| frame_generation | 35 | 2 |
| video_generation | 15 | **15** |
| export | 13 | 1 |
| video_preflight_repair | 0 | 4 |
| **total** | **241** | **31** |

- Distinct projects with jobs: 56. Non-terminal jobs at census time: 0.
- `attempt_count > 1`: 0 — retries are re-enqueued as new rows, so per-row
  attempt counts under-report.
- Error causes on the 31 failed rows: `unknown` 7, blank 7, `dialogue_incomplete`
  3, `xai_api` 3, `dialogue_check_failed` 2, `provider_transient` 2,
  `waiting_for_story_atom` 2, `pipeline_fail` 2, `provider_output_invalid` 1,
  `media_partial_failure` 1, `storyatom_package_incomplete` 1.
  Fourteen of thirty-one carry no usable class — [[Reliability Contract]] rule 3
  says that is a defect in itself.
- 66 distinct `worker_name` values in 21 days. Each worker boot mints a new
  name, so the worker process restarted roughly three times a day (deploys plus
  crashes). Restart tolerance is therefore a hard requirement, not a nicety.

## Projects (`user_projects`)

| Status | Count |
|---|---|
| complete | 29 |
| generating_frames | 28 |
| timeline_review | 23 |
| generating_video | 18 |
| onboarding | 12 |
| generating_references | 12 |
| video_review | 12 |
| skeleton_review | 11 |
| reference_review | 10 |
| generating_assets | 9 |
| script_review | 4 |
| entity_review | 3 |
| generating_export | 1 |
| **total** | **172** (8 owners; 74 touched in the last 21 days) |

**68 projects sit in a `generating_*` status while zero jobs are running.**
The status column is a cached label written by whichever process last looked,
not a derivation from durable facts. That is the wedge users experience as a
project that is "still generating" forever. Fix: [[Project Status Derivation]].

## Conclusions that shaped the redesign

1. Video is the failing stage (50 %). Its failures were verifier failures on
   paid clips — [[ADR-004 Verifiers are advisory]].
2. Half the failures are unclassified — the worker must never persist
   `unknown`/blank.
3. Project status must be derived, not cached — [[Project Status Derivation]].
4. Worker restarts are routine — every job must resume from a durable
   checkpoint in Supabase, never from pod disk — [[Durable State Migration]].
