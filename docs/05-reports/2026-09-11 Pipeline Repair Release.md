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
