---
tags: [type/architecture, project/morpheus-wire, story-atom]
updated: 2026-09-12
---
# Pipeline Integrity

Nothing downstream may consume state that cannot prove which revision produced
it. No evidence-backed Story Atom node without valid source lineage. No
preparation from an invalid graph. No paid media from unverified preparation.

## Source coordinates (`cho_` and every `extent`)

One logical source revision contributes authoritative coordinates once. Uploaded
manuscripts are canonical source; project pitches, notes and other derived
documents do not gain source authority by containing manuscript text. A
prompt-only project's submitted pitch is its canonical seed. An additional
document participates only when its source-index record explicitly declares
canonical authority. Legacy composite pitches accompanying manuscript uploads
are derived by provenance, regardless of text equality.

Derived project documents may quote or contain canonical source text, but
textual duplication never grants source authority. Authority comes from source
identity, not content presence.

The source-index `authority` field distinguishes `canonical` from `derived`.
Intake reports document hashes, authority and complete-body containment before
authoring. Multiple authoritative documents containing the same complete body
stop the purchase. A preserved grid containing material now identified as
derived stops with `SOURCE_AUTHORITY_REPAIR`; selecting the right files on a
new intake does not repair an existing checkpoint.

Semantic artifact changes may invalidate semantic dependents. A stale mechanical
artifact is reconciled from its current semantic parent; it does not by itself
authorize regenerating that parent. Source-authority reconciliation preserves
paid responses and history, proves each retained record's canonical revision and
range, and requires a cloud checkpoint publication and fresh restoration before
recovery. A failed Chrono response remains failed even if a later source repair
would make some of its placements usable.

Story Atom intake writes a 1-based, width-72 `source/grid.json`. Agents emit
integer row pairs. Those numbers are never clamped.

`choreography_agent` historically wrote `cho_` extents without a write-time
bounds check. Dialogue tags were gated. Preparation already refused any node
whose end row exceeds `len(grid.rows)` (`SOURCE_EXTENT_BOUNDS`). That refusal
is correct and stays.

A live class of failure is an LLM emitting rows past the grid (for example
`cho_0006` citing `2782–2790` against a 2765-row source). That is
`invalid_source_span` / `agent_output_invalid_lineage`, not a media fault and
not a guessed coordinate repair.

Current gates:

1. Vendor write path validates **every** extent-bearing node against the
   intake grid before `write_node` (dialogue still also requires an extent).
2. Morpheus `pipeline/storyatom/source_lineage.py` re-checks the projected
   graph after hydrating `ms.production_source/v1` and **before**
   `prepare_production_authoring`. Failure is `DirectorInputError` →
   `authored_input_invalid` / `needs_input`.
3. Vendor `_check_source` remains the last closed contract at prepare.

Replacement coordinates are accepted only when they sit inside the
authoritative grid. Optional `fields.source.revision` and `excerpt_sha256`
bind the claim to the source SHA and the exact cited rows.

> [!todo] Bounded choreography repair (retry with authoritative line count),
> content-anchored provenance on every new node, hydration manifests,
> dispatch/worker `BUILD_REVISION` claim pairing, canonical `pipeline_run`
> before Story Atom, durable agent telemetry, transactional wave commit, and
> obsolete workflow-ledger table removal remain later phases of this contract.

## Spend authorization (preserve, not P0)

The live spending-contract issue is already fixed around `74a40e1f`. Studio
does not implement compatibility. Progress Approve only triggers the server
route that mints **current** `ms.spend_authorization/v1`.

```text
NEW WRITES
    → Python validate_spend_authorization
    → ms.spend_authorization/v1 only

OLD PERSISTED ROWS
    → SQL compatibility reader
    → continue safely
```

Do not broaden `ProductionBudget.create()` or `.revise()` to accept legacy
BudgetPlan. SQL may still create/assert a persisted legacy shape so in-flight
rows keep working. Missing and malformed contracts fail closed with:

- `production_plan_missing`
- `production_plan_current_invalid`
- `production_plan_legacy_invalid`
- `production_plan_unsupported_format`

This is unrelated to Story Atom source lineage. Invalid `cho_` extents still
block preparation and must not be clamped.

Live `morpheus-wire` history records the spend helpers twice (repo
`20260910180000` and dashboard apply `20260911055406`). Classification is
`20260911070000`. Earlier rate-card/ledger timestamp twins are the same
SQL under both the git names and the remote apply names.

Related: [[Story Atom Runner]] · [[Source Extent Repair]] · [[MS Production Run Approval]] · [[ADR-013 Sequential Director production without creative budget plans]]
