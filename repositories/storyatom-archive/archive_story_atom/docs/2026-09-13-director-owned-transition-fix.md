# Director-authored chained appearance transition correction

Status: authored patch, not published or approved for release.

Target repository: `House-Epoch/story-atom`, draft PR #136.
Reviewed vendor head: `e96a60ec305d6df540ab86e9870c9b663d6de124`.
Original `storyatom/contracts/appearance.py` Git blob:
`a0ed0e49b8d1abd4150dbce99a40332e8c489c41`.

## Defect and correction

The resolver independently selected the before/after endpoint of each applicable
trigger. In a same-event chain A -> B -> C, both `before` selected A and B while
excluding B and C. Both `after` selected B and C while excluding A and B. Valid
instants before the first change and after the last therefore failed.

The correction resolves a cut through each unambiguous authored from/to chain.
A consistent sequence contains zero or more `after` sides followed by zero or
more `before` sides. Exactly the state at that cut is active. Separate condition
chains stay independent, and non-transition conditions remain active. No source
text, story identity, timestamps, trigger order, or semantic content is invented.
The from/to relation provides ordering; lexical IDs and dictionary order do not.

Branching, merging, repeated edges and cycles cannot identify unique occurrence
order under this API. They produce a named input requirement, not a guessed
state. The patch does not claim support for those cases or for condition add/remove
and cross-kind transitions. Existing missing/stale/overlap checks remain active.
Duplicate applicable trigger IDs in different eligible scopes are rejected before
a dictionary can silently replace their meaning.

The response format and direct API signature remain unchanged. Valid no-trigger
and single-transition cases retain their interpretation. Historical provider
responses, accepted results, receipts, source graphs and request policies are not
rewritten. This corrects the unreleased candidate resolver; any existing saved
experimental derived result must still be restored from its retained exact input
and result rather than silently recomputed with different package bytes.

## Executed evidence

A full repository clone was not available in the authoring session. GitHub reads
worked, but write tools were not exposed; the container had no Git credentials and
could not resolve github.com. No remote branch, PR, vendor pin, production data,
or provider request was modified.

The complete resolver source was retrieved through the GitHub connector and
checked against the original Git blob above. The complete ProjectedStore reader
was also checked against blob `15ebf3a4d8fbbd64494f65c67f6096c5655e3e63`.

The local replay loads those production sources with the exact required Node,
scope, ContractError and require definitions extracted from the inspected source
files. Package imports are removed by the replay harness because the full package
is unavailable. These are explicit source-replay boundaries, not installed-package,
SQLite, CLI, subprocess, provider, or production tests. The repository tests
instead import the ordinary public resolver when run in a complete checkout.

Linux/Python 3.13.5:
- Original code: 28 tests ran; 7 assertion-failure records and 21 error records
  including subtests; exit 1. These counts are not 28 independent defects.
- Corrected code: 28 tests passed, zero failures or skips; exit 0.
- Byte compilation of the changed resolver and new test file passed.

Coverage includes all cuts in longer chains, all before/after combinations for a
four-transition chain, wardrobe chains, independent condition chains, lexical
ordering changes, duplicate triggers, cycles/branches/merges, stale or absent
endpoints, cross-kind inputs, voice-only appearances, overlap and adjacent cuts,
and source immutability. Tests do not prove the rendered character's appearance.

## Verification-only local assignment

Apply the director-authored patch unchanged on an owned verification branch only
after its source/base check passes. Do not resolve conflicts by changing the
algorithm. Report conflicts or failures to the director.

Use the full installed repository and supported Python 3.12:

```text
python -m unittest tests.test_appearance_transition_chains -v
python -m unittest tests.test_sequential_consumer_contracts -v
python -m unittest tests.test_body_registry_sqlite tests.test_prefix_stability tests.test_emit_syntax -v
python -m unittest discover -s tests
```

Run baseline and candidate separately. Include the existing actual subprocess
appearance test and the actual SQLite/projection path. Publish raw results with
full candidate/base SHAs, platform, dependencies, exit codes, failure identities,
and this patch's hashes. Do not call baseline failures green or introduce
production workarounds to make tests pass.

After verified publication, a separate director-authored consumer pin change
must bind Morpheus to the exact vendor revision. This patch contains no inferred
new vendor commit and is not permission to alter the consumer pin automatically.
No protected-main merge, production migration, deploy, or paid canary is cleared.
