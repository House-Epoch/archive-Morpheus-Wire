---
tags: [type/report, area/pipeline, project/morpheus-wire]
updated: 2026-09-11
---
# 2026-09-11 Pipeline Repair Release

The Blue Door sample stopped in preparation with
`automatic_look_repair_budget_exhausted` on application `048f8b07`.
Its current spend authorization does not have a legacy repair reserve. Treating
that absent field as a zero allowance prevented authorized schema repair.

Current-contract repairs now use the authorized wallet envelope. Database
reservation still enforces spend, attempts and request limits. Legacy budgets
retain their repair reserve requirement. Migration `20260911180000` requires
the canonical four attempts and rejects legacy allocation fields on new-format
authorizations. The pre-migration census found two current budgets at four
attempts and nine legacy budgets.

Visual append-schema faults retain exact paid drafts and classified diagnostics.
Capability and owner-decision faults stop without buying schema repair. Automatic
repair cannot clear unresolved owner decisions or change locks, even when the
replacement passes structural validation. An exhausted allowance does not mint
a retry action merely because the original defect was machine-repairable.

Story Atom pin `a4d7c06a03d6b18f3eb839532e17f7690b5f584f` extends source-bound
write validation to every extent-bearing node, including choreography. No
coordinates are invented or clamped.

Validation before release: 486 SQL contracts, 151 focused pipeline tests, 26
vendor tests, Studio type checking and changed-file lint passed. Cloud recovery
tests use Storage doubles; they do not prove live generated output quality.

Public production readiness remains unproven: existing main backend CI is red.
A focused broader baseline check reproduced 29 failures in legacy worker-bridge
expectations, authoring fixtures, reuse direction, event registration, module
boundaries and documentation links. These failures are not waived or hidden.
The live post-deploy probe and one coherent source-to-export/restart canary
remain required by [[Deploy]].

## Live continuation — diagnostic read contract

The Blue Door live resume on 2026-09-11 exposed a second boundary mismatch:
`production_prepare` stores machine look verdicts as observation artifacts, but
the run read route required every diagnostic to be a manifest. The UI therefore
reported an artifact identity error before it could show the saved verdict.
The route now reads the three machine look stop reasons using their observation
role and retains exact cloud identity validation.

The retired repair-hold stop has an explicit resume action only when the current
budget is authorized, revisions and candidate match, renderer capacity is clear,
there are no unresolved decisions, and every recorded defect is LOOK_APPEND.
Worker validation and SQL reservations still enforce paid receipt identity,
creative locks, remaining funds, and attempts. This does not approve a look.

Validation: 105 backend recovery/route tests and 38 review modal tests passed.
The full live pipeline proof remains in progress.

The first live retry then exposed `machine_look_replay_conflict`: runtime repair
classification had been added to the immutable v1 verdict even though SQL
compares its complete original shape. Removed those extra verdict fields;
classification remains on runtime repair/results. This preserves historical
verdict bytes and the database's exact evidence checks. The recovery display can
also recover this recorded machine-verdict replay failure only by reading its
original owned observation and applying the same current-budget, candidate,
revision, schema-only and capacity checks. No queue rows or verdicts were edited.

Validation: 135 backend tests pass, including strict v1 shape and replay recovery.

## Coverage failure exposed by both live projects

Blue Door and the new Lantern Relay canary both returned `needs_replan` because
the vendor compatibility adapter advertised exactly one frame per scene. That
contradicted ADR-013 and even Lantern Relay's explicit two-shot source. The paid
responses are retained. Current owner requests now carry a versioned sequential
coverage policy and pacing guidance; legacy request validation stays unchanged.

A settled old coverage response with the recognized one-frame allocation errors
can create one deterministic semantic-replan successor. It retains original
attempt/output references and uses the existing spend reservation. Restart finds
the same successor; another rejection cannot recursively mint new targets.
Unknown source/authoring errors remain blocked. The authenticated recovery UI
checks the saved paid input/output and current authorized budget before offering
this action. No migration or manual production-state edit is required.

## Live execution evidence — 11:34 UTC

Current deployed application: `0a23005fd31712087ac6be5fdd8822f2b2189324`.
Vendor: `bd93638d480f32a6b9d5c458dd88e0ff00d9acce`. Both Railway services
report this application revision. The live post-deploy probe passed all three
signed-in smoke checks, with gateway probe p95 below 800 ms and zero gateway
event-loop stalls. Supabase migration dry-run reports up to date.

- Blue Door run `1c06fe8d-8c19-496f-a69b-23bdde272bba`: corrected visual
  preparation passed. Its sequential coverage response ended mid-JSON at the
  old 8,192-token ceiling. The exact response and charge are preserved. One
  bounded contract-repair successor, `owner_9ea71866-567f-56fa-88af-130d2a960f7f`,
  was submitted with a 32,768-token ceiling under the existing spend envelope.
  It subsequently completed: coverage preparation is complete and frame
  generation is running. The response used 22,593 output tokens and its actual
  provider invoice was $1.556704.
- Lantern Relay run `fd255721-e07a-4bf6-9882-1c1086116f9a`: source, outline,
  casting, references and scripting completed through Studio. Coverage
  accounts for all seven source moments in three frames with no omissions.
  The approved-look lock handoff was corrected before frame purchases. Its
  first director response and first image completed; the image is visible in
  Studio. Its mandatory observer request was interrupted by deployment. The
  new worker retrieves the saved observer ID but receives HTTP 404; this is
  **not successful recovery**. The original director/image charges and unresolved
  observer hold remain intact. No replacement observation has been submitted.

Remaining proof: accepted frames, clips and audiovisual observations, final cloud
export, then successful rehydration/retrieval after restart. Neither project has
completed the full source-to-export pipeline at this checkpoint.

## Local parity validation — September 11

Further main pushes are paused while fixes are tested on `codex/pipeline-local-parity`.
The existing dev Supabase branch `srnruvuqzwnqlrwjivmq` was missing migrations
after August 13. All shipped migrations through `20260911180000` were applied
there; a subsequent dry run reports up to date. The local frontend/backend now
target dev, with `local-dev` queue origin and fresh disposable scratch. Idle
local services previously pointed at production and have been replaced.

The launchers did not set a real build revision. The local worker reported
`dev`, which automatic continuation explicitly rejects. Both launchers now
derive the shared revision from Git; the Windows launcher also rejects stale
worker/gateway listeners. Actual local health and gateway version agree on
`0a23005fd317`, with the expected vendor pin. Sixteen existing revision tests,
both launcher syntax checks, and the frontend production build pass.

The Vite smoke missed the 15-second sign-in limit. A first gateway-served smoke
overlapped a frontend rebuild; another run selected an unfinished dev project.
After the build, the explicit existing Orchid workspace passed all three signed-in
smoke checks through `http://127.0.0.1:3000` in 63.9 seconds: login, workspace
opening and chat-panel rendering. No test timeout or application guard was loosened.
The local log also contains an earlier 1.016-second gateway event-loop stall;
this is not a clean production readiness probe. These checks do not prove the
paid pipeline: dev has no active executor registry release. Provider evidence
must be established there before enabling paid runs.

The hosted paid-director crash probe could not start: its pinned psycopg binary
has no Windows ARM wheel, and the existing Docker Linux engine remains unavailable
after starting Docker Desktop. No cloud recovery result is claimed from that probe.

### Interrupted reasoning: observed cause and remaining correction

Lantern observer `fead03e1-ca2e-55d0-a84c-b6076e1eb1a1` saved provider ID
`40f4ba5b-437e-9930-b407-6596a1ad1647` at 11:28:05 UTC. A worker deployment
interrupted it before a terminal response was persisted. Repeated GETs with the
same provider credentials return 404. In contrast, the uninterrupted completed
Blue Door coverage response can be retrieved. This supports, but does not alone
prove, connection interruption as the provider-side cause.

The worker shutdown handler immediately requeues then cancels active jobs;
the container entrypoint also terminates worker and sidecar together. The paid
transport treats any saved ID as recoverable, mapping even repeated 404 to
`awaiting_same_response`. A saved streaming creation event does not establish
durable completion. The correction must cover planned shutdown, bounded missing
response handling, and retained financial liability after unexpected interruption.
Replacing the missing response alone would not establish resilience.

[xAI Responses documentation](https://docs.x.ai/developers/rest-api-reference/inference/responses)
marks `background` as compatibility-only and unused. It must not be assumed to
provide durable background execution. [Railway teardown](https://docs.railway.com/deployments/deployment-teardown)
supports an explicit drain interval, but extending it alone cannot cover sudden
pod loss. No transport or shutdown change is claimed as implemented here.
