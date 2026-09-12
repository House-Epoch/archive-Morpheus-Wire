---
tags: [type/report, project/morpheus-wire, observability]
updated: 2026-09-12
---
# Runtime projection consistency

Orchid's third Chrono attempt exposed three contradictory projections: a ready
artifact mirror while authoring ran, reference-rendering progress during
`atom_outline`, and `dispatch_revision=dev` despite a deployed worker identity.
The authoring result and its failed publication are documented separately in
[[2026-09-12 Orchid Canonical Source Recovery Proof]]. These changes do not
resume Orchid, alter its Story Atom artifacts, or authorize a provider call.

`Projects.fetch_project` derives its returned status from durable job rows.
The Admin agent-query project results apply the same projection using batched
job reads scoped to the returned project IDs.
Active outline execution projects `authoring`; terminal outline failure
projects `needs_repair`. `artifactStatus` retains the old manifest-derived
mirror for diagnostics. The raw `morpheuswire_projects.status` column remains
an artifact mirror and must not be read as execution authority. This does not
replace the separate Studio gate ladder or introduce new workflow states into
`user_projects`.

The phase-one execution progress helper no longer selects later reference
copy from retained artifacts. Retry dispatch preserves the gateway's immutable
build revision and uses the existing `dispatch_revision_pin_released` flag for
cross-deploy worker adoption. SQL already honors this flag; no migration is
needed. Existing historical `dev` values are not retrospectively rewritten.

Project metadata exposes the historical uploaded/derived inventory as
`inputFileInventory`, with `inputFileInventoryAuthority=historical_inventory_only`.
Legacy `metadata.sourceFiles` is renamed in the read projection. New metadata
writes use the new name. No entry in this inventory grants canonical source
authority; only the current Story Atom source index does. The original files
are retained for provenance, including derived pitch documents.

Contradictions detected on project reads emit `project_runtime_inconsistency`
warnings with stable anomaly types through the existing deduplicated persistent
event sink. They do not populate the two separate anomaly tables. This is
read-triggered detection, not a new periodic scanner or a guarantee that raw
SQL-only access triggers detection.

The outline watchdog is one configured Sol response allowance, at least the
adapter timeout, plus two minutes of adapter persistence grace and two minutes
of worker cleanup margin: 2,040 seconds at the 1,800-second provider default.
`MORPHEUSWIRE_WORKER_OUTLINE_WATCHDOG_SECONDS` can raise that bound, but cannot
shorten it below the provider/persistence envelope. Phase-five and media
watchdogs retain their existing separate limits. No timeout is evidence that
an unresolved provider request is safe to repurchase.

Uvicorn logs use the existing structured formatter on stdout, preserving the
actual INFO/ERROR level instead of allowing normal startup stderr to imply an
error. Production concurrency is unchanged: code defaults to four jobs and
the reported twenty is deployment configuration. Lowering that value requires
a workload capacity measurement, not the idle memory reading of one project.

Release validation is pending; local focused contract tests passed. No live
projection, log-severity, watchdog, or capacity change is claimed yet.
