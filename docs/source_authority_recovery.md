# Source authority retirement

An uploaded manuscript and a derived pitch containing a copy of it are not two
independent source revisions. The host must establish canonical source identity,
prove coordinate equivalence, preserve paid responses and history, and publish
the reconciled source/grid/checkpoint together under its durable execution fence.

`Store.retire_source_dialogue` is a narrow SDK write for an explicitly reviewed
duplicate-source alias or derived wrapper. It requires the exact current fields,
a canonical source SHA256 and a typed per-record authority proof. It refuses
locked or changed records and non-Dialogue authors. It leaves historical node
rows and paid call records intact, writes two audit patches, and never creates
an accepted authoring receipt. The caller owns the source proof; supplying a
typed proof does not itself validate text equivalence or authorize publication.

Retained Dialogue records whose source coordinates refer to the copied body can
be remapped through the existing audited field-patch operation. Their semantic
wording and speakers remain as preserved. Canonical records take precedence over
conflicting copied-source interpretations. Unique uncovered source clauses must
be retained, not discarded to reach a convenient speech count.

Retired parents' mechanical speech children are retired through
`retire_speech_tag`; retained children are reconciled through
`assemble_speech_tags`. Mark dependent work stale and verify the resulting
execution frontier before resuming. A stale mechanical child does not authorize
repurchasing its semantic parent. A failed chronology remains failed and must be
replaced completely under the existing bounded recovery contract.

The Store operation has four focused tests plus the existing 81 Store tests.
An offline Orchid proposal preserved all 73 paid-call records and all 603
original-source Dialogue records, remapped ten unique preserved clauses,
retired 616 Dialogue aliases/wrapper records and 397 obsolete speech children,
and produced 613 active Dialogue records and 406 speech units. The host's
recovery frontier remained waves 3, 3.2, 3.4 and 3.5. This rehearsal does not prove
cloud publication or recovery after worker loss.
