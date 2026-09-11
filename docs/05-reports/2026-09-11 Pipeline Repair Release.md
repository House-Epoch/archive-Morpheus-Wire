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
