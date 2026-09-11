---
aliases: [ADR-013, sequential director, no creative budget plan]
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-10
---
# ADR-013 Sequential Director production without creative budget plans

## Decision

Frame and Video Directors work sequentially and autonomously. Each media
intent aims for **one** provider generation. Retry exists only for exceptional
failure or correction. Users do not fill a production-budget form, allocate
attempts, allocate frames per scene, allocate repair reserves, or approve a
generation allotment during frame/video production.

The project-level frame target from initialization is **creative pacing
guidance only**. It is not a hard production allocation and does not create
scene-level quotas.

Local and hosted execution follow the same contract ([[ADR-011 One runtime architecture]]).

## Invariants

1. No user-authored frame/video production budget.
2. No AI-authored production budget.
3. No scene-level frame quotas.
4. Project frame target is guidance only.
5. One generation per media intent is the normal path.
6. Retry is exceptional.
7. One canonical retry policy: `DEFAULT_MAX_RETRIES = 3` means **three
   retries after the first attempt** (`MAX_ATTEMPTS = 4` total). The first
   attempt is not a retry. Worker restart must not reset the durable retry
   index.
8. Wallet, provider metering, reservation, settlement, and insufficient-credit
   stops remain runtime infrastructure. They are not Director-facing plans.
9. The Director is a creator, not a reviewer. Observation and optional human
   accept/reject stay separate.
10. Generation is sequential and adaptive. There is no immutable renderer-prompt
    list that blocks using accepted Frame N as continuity for N+1.
11. Accepted/current media is continuity authority. Failed or rejected takes
    never silently become continuity.
12. Comics reuse the same principle: one panel intent → one generation;
    Page Director then composer; no comic budget form ([[ADR-012 Comic panel and page direction]]).

## Retry reasons (non-exhaustive)

`provider_transport_failure`, `provider_timeout`, `malformed_director_response`,
`schema_validation_failure`, `invalid_renderer_output`, `media_missing`,
`hard_visual_failure`. Do not regenerate because the Director wants another
optional look.

## Financial model

```text
Director decides next operation
    → runtime prices expected maximum provider charge
    → wallet authorization / reservation
    → provider request
    → settle actual amount
    → release unused reservation
```

Insufficient funds stop **before** the provider purchase. No scene allocation
table is required.

`morpheuswire_production_budgets` and related RPCs may remain as **financial
authorization / attempt-lineage** storage. They must not be filled from a
user BudgetPlan. A later rename (`production_run_authorization`) is P1.

Vendor `BudgetPlan` validation in Story Atom is a compatibility envelope the
server may still populate internally until the pin drops scene quotas. That
envelope is not creative authority and must not appear in Studio or in
Director output.

## Forbidden

Create-budget → approve budget → start frames. Director proposes frame plan →
user approves plan → generate. `ProductionRunModal` allotment fields.
Client-supplied `scene_allocations`, attempt caps, repair reserves, coverage
replan allowances.

Story/script/reference gates remain separate product decisions. Once frame or
video production is invoked, the agent does its job.

Related: [[MS Comic Panel and Page Direction]] · [[Media Layer]] · [[MS Production Run Approval]]
