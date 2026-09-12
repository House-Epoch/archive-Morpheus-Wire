---
tags: [type/architecture, area/production]
updated: 2026-09-12
---
# Coverage Identity Ownership

Coverage content belongs to Story Atom's coverage author. The server owns
`coverage_revision`, `parent_revision`, `budget_revision` and `scene_allocations`.
These values come from the frozen production assignment, not model output.

New coverage owner requests opt into `storyatom.server_owned_coverage/v1`.
Their model schema omits the four fields. Story Atom composes them and then
runs full schema, source, chronology, allocation, look and editing-authority
validation. Model-supplied identity copies have no authority. Unknown semantic
fields and unauthorized changes remain rejected.

Morpheus uses the pure `compose_coverage_content` command for coverage acceptance
and for validating retained paid output. Archived request preparation and the
legacy strict acceptance command remain unchanged. Explicit composition verifies
the original request digest/schema and retains the exact raw response, its hash,
assigned server fields and composition policy in a separate receipt. The original
provider attempt, request ID, response artifacts and settlement remain intact.
An identity mismatch alone requires no new reservation or paid repair call.

Existing truncation and legacy coverage-policy repair paths retain their own
evidence and eligibility checks. Composition does not make malformed JSON,
incomplete source coverage or unsupported rendering acceptable. Existing worker
and Story Atom promotion checks still run before coverage is attached to the run.

## Evidence and release dependency

Fresh production run `91eaae1f-da6a-400c-8fed-1be6206111ea` stopped after its
coverage call settled. Its exact saved response changes only the assigned
coverage revision: `coverage-8dc01ce2-e5c8-5a89-bba4-1f3d5bc4704f` became
`coverage-776eb9bd-d26b-5b0a-9e72-848b7d7d84dc`. The strict SDK returns
`ASSIGNMENT_CHANGED`; server composition of the same retained text passes all
coverage acceptance checks with three frames. This was read-only local validation
of Supabase Storage evidence; it does not prove live frame acceptance or downstream
continuation, and it made no new provider request.

The upstream contract is [Story Atom PR #124](https://github.com/House-Epoch/story-atom/pull/124).
It merged on upstream main at `4979f1218f7fa6cc63f6c021487e20b7140982ac`.
The consumer pins that published commit under [[Vendor Pin Bump]]. Full hosted
CI and [[Deploy]] gates still precede resuming the affected run through the real
stage API and fence lifecycle. Build provenance PR #766 was released separately.
