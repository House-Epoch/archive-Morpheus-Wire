# Semantic registry visibility correction

Status: proposed dependency; not a release approval.

Base: `d050322f5b1fcf96f141b0a1b4e1cd1e837e0251`.

## Finding and change

`canon.py` and the executable agent roster assign `xtr_` and `crd_` to
`body_roster_agent` at Wave 2.2. `context/registries.py` grouped entity
namespaces only with `_minted_at("2")`; no later segment included Wave 2.2.
This excluded body declarations from the ordinary downstream registry payload.

The entity group now includes the 2.2 namespaces. `_available` still enforces
strictly-earlier-wave availability, so the body roster cannot read its own
output and earlier waves do not receive future declarations. Completed results
remain available to later standalone frame/video consumers as well.

This does not change agent dispatch count, semantic ownership, source
coordinates, namespaces, output schemas, provider settings, or saved responses.
Prompt philosophy now agrees with the existing checker: complete-call examples
must not contain `has_more`; compact formats use their declared envelope.

## Executed verification and limitations

The local environment had Python 3.13.5 and no direct network access to clone
private repositories. The exact original registry module was reconstructed from
the connected GitHub read and checked against Git blob SHA
`7e7a0eed3ee5ba01c2157cf9cc73542e98cdca6f` before editing.

The submitted eight-test regression suite was run against that complete module
with isolated package-import/namespace/Segment/storage fixture boundaries.
The same fixture roster was corroborated against `canon.py`, `spec.py`, and
`protocol_alignment.py`. Before the fix: 8 tests ran, 10 failure records
including subtests. After the fix: 8 tests passed. This is unit/source replay,
not a full installed-package, SQLite, provider, or hosted CI run. No paid calls,
cloud writes, migrations, merges, or deployments occurred.

## Required integration proof

Run from a complete checkout with its configured dependencies:

```sh
python -m unittest tests.test_body_registry_visibility tests.test_prefix_stability tests.test_emit_syntax
```

Also run the existing registry/context suite and an actual Store/CLI fixture:
write a featured cast, an extra, and a crowd; build Dialogue, Choreography,
Chrono, and Presence contexts; prove the exact declarations arrive once,
source coordinates and state lineage remain intact, and sibling inputs remain
frozen while completed artifacts are published to the UI.

Inspect full-suite failures against the exact base; do not suppress existing
failures or relabel this bounded evidence as a complete suite pass.

## Consumer and historical compatibility

This corrects newly assembled downstream context, so its request hash can differ
from older context that omitted bodies. Integrate through an explicit reviewed
vendor pin. Preserve saved effective inputs, raw responses, receipts, and old
request interpretation. A pin change is not permission to repurchase completed
semantic work or reinterpret an unresolved request. Test cold recovery before
any release.

Story Atom PR #134 is separate single-summary composition work. Neither PR
supersedes the other. Morpheus integration must combine only reviewed exact
revisions and preserve its director gate under issue #786.
