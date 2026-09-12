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

## Release proof

PR #773 merged exact tested head `bd43b8519cce5dbe7bf97b470ce09a956e930b1f`
as `cd21a88ddf232fcc219951f1e925cdd6124160b2` at 17:19:40 UTC. CI
`34706887405` passed all four jobs: 4,704 backend tests, five skips, one
deselection, and ten frozen package/Studio checks. Production had zero running
or stopping jobs immediately before merge. The merged tree matches the tested
head.

Web deployment `b4ee6199-16b5-4a1f-a431-3991b977d099` and worker deployment
`20821c03-6df3-44f0-8293-863fe7c61bef` both run that exact merged commit.
Direct inspection on both services confirms Story Atom actual and pinned equal
to `6a9c9d2ad162a2c8fcbead985dd1cd0894fed90a`, Sol allowance 1,800 seconds,
adapter timeout 1,920 seconds, output ceiling 128,000, and outline watchdog
2,040 seconds.

The signed-in owner read-only Admin query for the same Orchid project returns
`status=needs_repair`, with `artifactStatus=ready` preserving the diagnostic
mirror. It dispatched no work. The resulting durable pipeline event at
17:21:51.545589 UTC is `project_runtime_inconsistency`, level `warning`, with
`details.anomaly_type=ready_with_failed_authoring`. The separate anomaly tables
are still outside this read-triggered detector.

Orchid's legacy metadata inventory was subsequently renamed in one guarded
Postgres update, requiring the exact owner, expected metadata hash, and no
active project jobs. All three original entries remain under
`inputFileInventory`; `sourceFiles` is absent. The authority marker is
`historical_inventory_only`, with migration tag `morpheus-wire#773`. The metadata
hash changed from `d2d762725bc8512e383ca882081e2c4d` to
`814cbb68537c79b779a810cab2f55405`. This is display/inventory housekeeping; it
does not publish or modify a Story Atom checkpoint or source-authority pointer.

Railway now records the Uvicorn startup entry at 17:21:06 UTC as `level=info`
with `logger=uvicorn.error`, demonstrating that the logger name and stream no
longer misclassify normal startup as an error.

Required post-deploy probe `34707895490` passed: gateway p95 87–364 ms against
the 1,500 ms budget, zero gateway event-loop stalls in 23 scanned log lines,
and all three signed-in browser checks passed in 61.7 seconds. A final database
check found zero active Orchid jobs and zero new provider usage rows after the
release. The configured worker concurrency remains twenty; no capacity change
or load-test result is claimed. Chrono's replacement-publication repair remains
separate and no additional authoring call was authorized or purchased.
# Follow-up live Studio recovery probe

The signed-in owner reopened the existing **Orchid — Fresh Director V2 —
2026-09-12** through the live Studio project list after the release. The loaded
workspace displays **story needs repair**, disables Frames and Video, and
shows **0 project credits used** and **8,018 wallet credits**. Project and World
surfaces expose no saved-response repair action. No retry, reference purchase,
or new project was submitted during this probe.

Residual UI defects remain: the World tab says **Creating**, non-speaking
chronology cards say **Dialogue is still being written**, and the project-list
tooltip retains **Making reference images · 50%** before the terminal failure
explanation. The terminal banner is correct; these subordinate labels are not.

A separate authenticated read of this project's `/workers` endpoint returns
HTTP 409 `authoring_incomplete`, with `gate=entity_review`,
`required_fact=outline_authored`, and `resolutionAction=repair_authoring`.
This is API evidence, not browser network instrumentation. The browser probe
does not establish progression past authoring or any media proof. Progression
still requires the supported, audited publication of the preserved attempt-three
response described in [[2026-09-12 Orchid Canonical Source Recovery Proof]],
without a fourth Chrono purchase.
