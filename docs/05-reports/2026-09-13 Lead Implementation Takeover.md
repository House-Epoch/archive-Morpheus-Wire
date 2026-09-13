# Lead implementation takeover and verification packet

The owner's 2026-09-13 instruction changes collaboration, not release criteria:
the lead implements PR changes; local agents verify, reproduce and report; the
lead corrects reported defects. Main merge and live-runtime proof follow separate
exact-operation approvals. Read [[Lead Implementation and Local Verification]].
This supersedes earlier A/B/C/D implementation delegation and pending interface
acknowledgment, while retaining the full Q01-Q22 quality register and product intent.

## Preserved work

Consumer parent: 1eb0bc8a12f68fd26a2bcacb551a5461eb2c185b. All previously published
#788 work, including the newer CI, reference tests and acceptance material, is
preserved. No other branch or worktree is rewritten. Vendor parent:
e96a60ec305d6df540ab86e9870c9b663d6de124; corrected vendor:
d9438e1f2ca211553c9360845e029eedeb173814 on existing draft #136.

## Code correction

The actual vendor appearance resolver now calls a mechanical transition-chain
algorithm. The prior A -> B -> C implementation accepted only the middle instant;
its endpoint choices contradicted each other before both or after both changes.
The new implementation resolves independent directed nonbranching chains, preserves
unrelated conditions, rejects inconsistent side ordering and ambiguous topology,
and changes neither graph nor request bytes. Source/trigger input row order is
not used as a story clock. No LLM, scene, reference image, certification step,
migration or historical-response conversion is added.

Morpheus's pin text and gitlink both reference the published vendor candidate.
Five new consumer test cases exercise the actual pinned subprocess, not a mock.
This pin is explicitly for the nondeployable offline integration candidate;
production still follows the vendor-main-first release protocol.

## Evidence boundaries

The original appearance source was reconstructed from the full connected read
and matched blob a0ed0e49b8d1abd4150dbce99a40332e8c489c41 before editing.
Local pure transition tests: 14 passed, Python 3.13.5, Linux, with all 126 side
combinations for chains of length 1..6, permutation cases and a 2,000-edge chain.
The exact old selection block separately reproduced both endpoint failures.
All modified/new Python files pass byte compilation.

The lead environment could not resolve GitHub from the shell and contains only
selected verified source, not full installed checkouts. The 13 added public
resolver/subprocess tests and five consumer subprocess cases were not executed
here. Local verifiers must run them under supported Python 3.12 and compare the
full relevant suites. Prior test counts belong to their historical commits.

Source identities for the implementation and tests:

| Path | Git blob |
| --- | --- |
| SA storyatom/graph/state_transitions.py | 71999771d8fabdc7bfb8360da07bbb9ed4ef9afa |
| SA storyatom/contracts/appearance.py | 6be485b4af8b3bf86cf1e07dfd51e5b488da4099 |
| SA tests/test_state_transition_chains.py | 40629b87dc24fcff4799d1585a7aeb00573eacfc |
| SA tests/test_appearance_transition_chains.py | 217832636f653dd031dc5b57cc32e5fa7bc1d27d |
| MW tests/test_appearance_chain_vendor_boundary.py | cccf6c34b659a959992872278318782aec2abcbd |

## Limitations and disposition

Cycles/repeated occurrences, forks/merges, condition add/remove and cross-kind
changes require explicit richer occurrence contracts and remain input issues.
Resolving a declared appearance does not prove all clip entrants were declared,
that plates were attached or that output pixels are correct. This patch does not
implement the scene-independent bootstrap, pre-spend frame reservation, complete
rolling Directors or revision-safe Studio. Those remain lead-owned work.

CURRENT MODE: local component verification. RELEASE: HOLD.
No protected-main merge, branch protection bypass, production migration, runtime
mutation, deployment, live provider purchase or monitoring activation occurred.
The PR comments and handoff coordinate people/agents; they do not themselves
start or stop an unattended process.
