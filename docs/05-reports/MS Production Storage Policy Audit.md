---
tags: [type/report, project/morpheus-wire, security, storage]
updated: 2026-09-06
---

# Production Storage policy audit

The attachment's Storage write finding is reproducible from the shipped
migrations at main `3e26bb0c`. This is a code and PostgreSQL-engine audit;
no live Supabase connection, provider call, browser action, or permanent
production change was made. The attachment's reported live facts were not
independently rechecked in this audit.

## Reserved production evidence

`20260523010000_project_storage_write_policies.sql` permits authenticated
Screenwire project members to insert, update and delete every key beneath
their project prefix in `project-assets` and `project-exports`. Its membership
helper checks `screenwire_projects` and `screenwire_project_memberships`;
Morpheus's server-side artifact authorization instead checks the exact owner
in `user_projects`. Create-only worker uploads cannot constrain a client's
separate Storage request. The legacy admin insert/update policies are also
permissive, so editing only the member policy would not close every overlap.

The proposed additive migration `20260907044000` adds three **restrictive**
Storage policies for insert, update and delete. They exclude only the exact
`{project}/ms/production` prefix, including its child objects, in the two
private project buckets. Update constrains both old and new keys, preventing
rename-out, rename-in and bucket moves. Insert also prevents a client from
precreating a worker evidence key. Existing read policies, membership rules,
unrelated paths, other buckets, and service-role grants remain unchanged.
Service-role workers retain their existing PostgreSQL `BYPASSRLS` behavior;
their ownership, create-only upload and checksum checks still apply in code.

This policy is not a retention API and does not authorize deletion. Any
future privileged retention operation must separately preserve the run's
required receipts and recovery references. Reconciling legacy membership
read authority with Morpheus owner authority is outside this write-only change.

`tests/postgres/production-storage.test.mjs` executes the actual membership
helper, legacy admin policy section, project Storage policies and additive
migration in PGlite. Synthetic metadata rows reproduce successful member
update/delete/insert before the change. The same engine then checks denied
owner/member/admin mutations, precreation, upsert, rename and bucket moves;
unchanged reads and unrelated CRUD; overlapping permissive-policy resistance;
anonymous/foreign-user denial; and service-role access. These are policy
results, not downloaded object-byte, Storage API, hosted-role, or signed-URL
proof. Central evidence is `20260906-production-storage-rls.log`.

## Separate identical-output provenance edge

`CloudArtifacts.put` derives identity from project, namespace, role, MIME
and content SHA, preserving the first index row's `source_request_id`.
Two synthetic paid request IDs returning identical bytes therefore reuse one
object/reference and retain the first ID in metadata. A fresh-client Storage
double reproduction confirms one object upload and unchanged first metadata.

The concrete failure is in the legacy missing-usage attribution repair:
`20260907041000` requires output metadata's `source_request_id` to equal that
attempt's provider ID. An actual-engine reproduction of a second exact paid
identity with the first request's output metadata raises
`production_media_attribution_output_required`, retaining the wallet and
budget unchanged. Ordinary `20260905181000` settlement succeeds with the same
content-addressed output when its exact wallet/usage relationship is already
present. New creation-time usage binding from `20260907042000` avoids this
legacy repair branch. This audit does not establish a general new-render
failure or an affected live record.

A separate correction should preserve content deduplication and the first
artifact row, while proving each request-to-output relationship through an
immutable attempt/receipt/diagnostic binding. It must not overwrite metadata,
retroactively invent provenance, relax cross-attempt checks, or buy another
output to evade the collision. No provenance behavior is changed in the
Storage policy migration. The offline reproductions are recorded under
`20260906-artifact-dedup-readonly-code-repro.json` and
`20260906-artifact-dedup-sql-repro.log` in central logs.
