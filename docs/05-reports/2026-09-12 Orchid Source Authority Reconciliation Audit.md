---
tags: [type/report, project/morpheus-wire, recovery]
updated: 2026-09-12
---
# Orchid source authority reconciliation audit

The same Orchid checkpoint remains stopped after authoring call 73. No third
Chrono attempt, Dialogue purchase, checkpoint publication or downstream work
was performed during this audit.

## Source construction and authority

Studio's onboarding wizard concatenated the user's instructions with each
uploaded document's complete extracted text. Concept submission saved that
composite as `source_files/pitch.md`, normalized it and appended it to
`sourceFiles`. Intake then included pitch unconditionally alongside uploaded
sources. This introduced a second authoritative coordinate range for the same
manuscript.

The canonical uploaded revision is `the_orchid_and_the_florist.md`, SHA256
`9a1b7f434c4a41a6ca28785469033c8a8dece73dd8332bbb0f1c58d998dc9b5b`.
Its 55,923 bytes occur exactly once inside the 56,172-byte pitch, starting at
byte offset 249, with no suffix. All 1,382 canonical grid rows match the copied
rows exactly in both text and indentation at row offset 1,388. The pitch's six
wrapper rows have no manuscript authority.

## The eight-unit discrepancy

The eight placed copied-source speech units are `spk_dlg_8083_0001` through
`spk_dlg_8090_0001`. They belong to Min Zhu's speech, canonical rows 402–408:

| Dialogue | Canonical rows | Preserved wording |
|---|---|---|
| dlg_8083 | 402–403 | I want you to keep being someone I have not yet won. |
| dlg_8084 | 403 | I have won everything else. |
| dlg_8085 | 403–404 | I have won the salt commission for three prefectures. |
| dlg_8086 | 404–405 | I have won the silk monopoly for the autumn delivery to the capital. |
| dlg_8087 | 405 | I have won, three times, a wife. |
| dlg_8088 | 406 | Each of those things stopped being interesting the day after I won it. |
| dlg_8089 | 407 | You are the first thing in twenty years that has been interesting |
| dlg_8090 | 407–408 | for two days in a row. |

The current canonical extraction has no records covering these rows. Its last
preceding quoted record, `dlg_1084`, ends at row 401 with “I am going to tell you
what I want from you,” and its next record is narration at row 410.

Two more preserved clauses in that gap were **not** placed by attempt two:
`dlg_8081`, “and you can decide whether it is more or less stupid” (401–402), and
`dlg_8082`, “than what those three men told you.” (402). Therefore neither 396
nor 404 is an established final registry count. Keeping the 396 canonical speech
children plus these ten would produce 406; this remains a proposal until all
duplicate and lineage checks pass.

Current Dialogue lineage: 603 canonical-range records, 623 copied-range records,
and three wrapper records. Current speech: 396 canonical-range children and 407
copied-range children; none has an unknown or wrapper parent extent. There are
803 active children before repair.

## Reconciliation limits

A read-only, exact-text-with-whitespace audit finds 525 copied Dialogue records
fully covered by exact canonical matches, 26 apparent gaps, 13 partial overlaps
and 59 copied records without an exact in-range match. Another 64 canonical
records lack an exact in-range match. These are diagnostic categories, not
permission to delete records: punctuation changes, split clauses, interrupted
speech and existing source-coordinate issues affect exact text matching.

For example, canonical `dlg_5025` ends “There is always a man.” while the
copied-source extraction retains the manuscript's trailing comma. A raw exact
match would incorrectly classify that as a missing line. Mechanical source
authority repair must preserve the canonical semantic choice and resolve copied
aliases using coordinate and content evidence together.

Both failed Chrono responses and the original source/checkpoint evidence remain
preserved. Attempt two remains incomplete. Cloud publication, disposable-scratch
restoration, the final active registry, capacity gate and attempt three have not
yet been verified.

## Preventive change verification

The focused backend suite passed 121 tests with two skips. The six-test Studio
wizard suite and TypeScript compilation passed. A native in-app browser probe
used the production wizard against isolated fixture boundaries: one manuscript
upload, submitted pitch containing only the adaptation instructions, and
`manuscriptCopiedIntoPitch=false`. This proves the new submission behavior, not
a deployed recovery or a live cloud mutation.

A production read at 14:56:24 UTC confirmed that both Orchid jobs remain in
their previous error states, the only recovery-two usage row is unchanged,
customer project transactions and holds are empty, project credits remain zero,
and the owner's wallet remains 8,018 credits.

## Disposable reconciliation rehearsal

The proposed repair was subsequently exercised against a disposable copy of the
exact cloud checkpoint through Story Atom's audited Store API. It produced:

| Measurement | Rehearsal result |
|---|---:|
| Active Dialogue records | 613 |
| Active speech units | 406 |
| Canonical-source speech units | 406 |
| Orphan speech units | 0 |
| Derived-source speech units | 0 |
| Original canonical Dialogue records unchanged | 603 |
| Authoring-call records unchanged | 73 |
| Retired Dialogue aliases/wrapper records | 616 |
| Retired mechanical speech children | 397 |
| Additional provider calls | 0 |
| Estimated next Chrono output tokens | 60,067 |
| Existing safety allowance | 102,400 |

The ten retained clauses were remapped through audited extent patches. Their
wording and speakers were preserved. The existing host recovery frontier is
`3 → 3.2 → 3.4 → 3.5`; it excludes Dialogue. Dependent stale records are confined
to waves 3, 3.4 and 3.5. The original cloud checkpoint remains unchanged.

A secondary source-alias audit found a speaker disagreement at canonical row
1097: copied `dlg_12039` assigns “One thousand.” to Commander Zhao, while
canonical `dlg_5043` assigns it to Min Zhu. The proposal preserves the canonical
record's existing interpretation. Word-inventory comparison is supporting
evidence for alias review, not a general semantic deduplication algorithm.

Story Atom #128 merged at `6a9c9d2ad162a2c8fcbead985dd1cd0894fed90a` with the narrow
audited retirement operation; its four focused tests and 81 existing Store tests
passed. Morpheus #771 at `bd4a09da` passed its full CI: 4,689 backend tests, five
skips, one deselection, ten frozen package/Studio checks, frontend, Playwright,
SQL contracts and dependency audit. Updating the host pin requires a new CI run.

The seven-pointer publication migration has nine passing PostgreSQL contract
tests. These cover atomic Store/graph/manifest/grid/index/config publication,
each individual pointer conflict, immutable source changes, stale fences,
owner Stop, permissions, replay and incorrect media types.

## Cloud operator release checkpoint

The additive publication migration was applied to production on September 12.
Execution was verified as denied to `anon` and `authenticated` and allowed to
`service_role`. Installing the function changed no Orchid pointers.

The separate recovery operator in Morpheus #772 hydrates the seven pointers and
five immutable source inputs, binds the exact reviewed checkpoint and source
hashes, claims the durable execution fence, preserves immutable before/after
artifacts, and publishes through that transaction. Six cloud orchestration
tests pass, including publication failure without visible pointer changes,
changed checkpoint, active owner work, corrupted cloud bytes and receipt replay.

A second rehearsal downloaded current production inputs read-only, used the
actual published SDK with a Storage/queue test double, discarded applied
scratch, restored from the newly published test pointers, and replayed the
receipt without applying twice. It verified 613 Dialogue, 406 speech, zero
orphan or derived-source speech, and 60,067 estimated output tokens. The digest
of all 73 authoring-call rows remained
`592007bed0c7bf46af210dcfa489ab61e9d6e7b6ec200a6773e3f08e7192a1e9`;
the digest of the 603 canonical Dialogue field records remained
`2b4902c5dc841c190e7d8ceaa4714829b5de0ae654f1e2a45a2f736681f8fb63`.

This is a Storage test-double rehearsal, not live publication. Preventive
deployment, signed-in verification, live reconciliation and a fresh-worker
restoration proof remain required before attempt three.
