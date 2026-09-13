# Lead implementation and independent local verification

Owner-directed change, 2026-09-13: the chat technical lead owns implementation,
PR edits, test changes, vendor pin updates and corrections. Local-machine agents
pull exact candidates, test independently, produce reproductions and report. They
must not silently implement fixes or rewrite these branches. Earlier A/B/C/D
implementation handoffs are superseded as assignments, not as product requirements.
Keep existing local work intact and report its branch/diff instead of deleting it.

This applies to the sequential-director work in StoryAtom #136 and Morpheus #788.
Morpheus issue #786 still separates protected-main merge, production migration,
deployment and paid live proof. No such operation is approved by a test pass.
The canonical verification workflow and report format live in Morpheus:
`docs/03-runbooks/Lead Implementation and Local Verification.md`.

## This patch: complete state-transition chains

Base reviewed: e96a60ec305d6df540ab86e9870c9b663d6de124.
The original appearance module was recovered through the connected GitHub read
and verified against Git blob a0ed0e49b8d1abd4150dbce99a40332e8c489c41.
Its exact selection block rejects both before/before and after/after for the
ordered A -> B -> C chain. The intermediate instant alone succeeds.

`storyatom/graph/state_transitions.py` now resolves independent nonbranching
chains using only explicit from/to identities and declared trigger sides.
`resolve_appearances` calls it directly and retains unrelated conditions. This
is runtime code wiring, not only a disconnected helper or prompt change.

No timestamps or narrative facts are invented. Row and trigger-name ordering do
not establish time. Valid instants have an after-prefix followed by a before-
suffix along each chain. Cycles, forks, merges, repeated transition edges and
inconsistent sides remain named input errors because occurrence ordering is not
represented by this contract. Condition add/remove and cross-kind transitions
remain outside this bounded patch. The graph and request are not mutated.
No new image, state schema, reviewer, prompt release, provider call, or stored
receipt conversion is introduced. Saved paid inputs/results must remain exact.

## Evidence scope

Executed here on Linux/Python 3.13.5: 14 pure transition tests passed, including
all 126 before/after combinations across chain lengths one through six, input
permutations, independent chains and a 2,000-transition nonrecursive case.
The exact old selection block reproduced the two endpoint failures. Python
byte compilation passed for the modified resolver and new test files.

This environment could not resolve GitHub from the shell and had no complete
installed repository. The pure module tests ran from a selected-source namespace
checkout; this is not a full-package test. Thirteen public-resolver/subprocess
integration tests were added but NOT executed here. Local verification must run
them and the full existing relevant tests under supported Python 3.12. The new
consumer tests likewise require the exact installed vendor and are not claimed
as executed. Prior 58-test/full-suite results refer to their old revisions only.

Run in the complete StoryAtom checkout with isolated dependencies and no live
provider credentials:

```sh
python -m unittest tests.test_state_transition_chains tests.test_appearance_transition_chains tests.test_sequential_consumer_contracts -v
python -m unittest discover -s tests
```

Return command lines, environment, exact head/base, logs, exit codes and failure
identities. Compare against the exact baseline without modifying candidate code.
If a test fails, provide a minimal reproducer and let the lead change the PR.
A local verification pass for this patch does not close the scene-independent
bootstrap, paid dispatch, UI, media-quality or other release gaps.
