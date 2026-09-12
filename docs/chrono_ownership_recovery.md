# Chrono ownership and exact recovery

Chrono's current thinking, emit, and final ask already include the one-spk-per-chr
intent from draft PR #90. This repair changes enforcement, not that semantic rule.

Speech placement is structural completeness. Missing, repeated, combined, unknown,
or malformed speech claims block completion even if the model says has_more=false.
Both the received answer and the resulting current graph are checked, so retained
nodes from an older attempt cannot silently duplicate an otherwise valid answer.
Paid answers and authored nodes remain preserved. Creative verifiers remain advisory.

Wave 3 runs Chrono before buying its independent siblings. A structural failure
stops immediately, records the stopped wave, and prevents sibling/downstream calls.
The usage artifact records expected/unclaimed/multiply-claimed speech counts,
malformed happenings, and unknown claims for the answer and persisted graph.

`run --resume-incomplete` enables a narrow recovery rule. If the latest Chrono
subject is incomplete, completed relation/faction/lore main subjects are retained
only when their latest calls completed, no upstream call intervened, and no input
or wave-3 node is stale. These agents' declared inputs do not include chr_. Missing
siblings still execute. Any changed upstream frontier invalidates the shortcut.
Other agents/fanouts are not granted a new general cache by this change.

Morpheus supplies cloud-hydrated checkpoints and chooses the earliest incomplete
wave from the durable ledger. This standalone repository's SQLite is execution
scratch when embedded in Morpheus; it does not create a second durable authority.

Validation includes 907 missing speech units with a false completion claim,
exact Chrono recovery, upstream-change invalidation, preserved outputs and package
blocking. Existing test_wave_runner baseline failures are compared by failing
test identity, not treated as new regressions or waived by count alone.
