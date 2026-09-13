# Sequential consumer integration (HOLD)

This owned branch combines #135 and #134 once, then adds an opt-in
`storyatom.semantic_only/v1` boundary. Base is
`d050322f5b1fcf96f141b0a1b4e1cd1e837e0251`. Implementation commit is
`322d7dbbc3c4888a8138f0e20453f96360d59444`; a later resolver correction also rejects incompatible overlapping appearances. Morpheus #786 controls release operations.

## Implemented and tested

- `intake --story-profile storyatom.semantic_only/v1` saves profile and output
  contract in the initial status write. Re-intake cannot change its freedom,
  scope, expansion, frame target or profile. Historical intake stays unchanged.
- `semantic_profile` on the JSON contracts subprocess exports the installed
  executable roster. New creative runs honor explicit expansion false; historical
  creative film policy retains implicit expansion. The wave runner rejects
  excluded, repeated and reversed waves before dispatch and blocks direct calls
  to excluded agents. Default CLI waves stop at 3.5 for the saved profile.
- `resolve_appearances` consumes an actual graph projection and explicit clip
  intervals. It resolves cast/age ownership, lane, wardrobe and condition states,
  including late entrants and voice-only intervals. Applicable mid-event triggers
  require explicit before/after positions. Duplicate identities, stale states,
  contradictory ownership and ambiguous bases fail closed. No graph is written.
- Three SQLite tests exercise actual downstream context assembly, same-wave
  isolation and frozen context. The runner fixtures count real dispatches through
  a fake provider; they are not authored-story quality or completed-story proof.

The appearance API currently supports exact `from`/`to` transitions between
states of the same kind whose applies include the event. It rejects ambiguous
cross-kind/add/remove transitions rather than guessing. It does not prove that
the Director declared every visible entrant, that a chosen image shows the state,
or that the provider actually received each required image. Consumer runtime
selection, material preparation and final attachment verification remain required.

## Evidence

Linux ARM64, Python 3.12, full checkouts, installed requirements in disposable
Docker. Test containers used `--network none` and received no host credentials.
Resolved dependency versions are recorded with the Morpheus integration evidence;
the repositories use version ranges rather than complete Python lockfiles.

Commands:

```sh
python -m unittest tests.test_body_registry_visibility tests.test_prefix_stability tests.test_emit_syntax
python -m unittest tests.test_body_registry_visibility tests.test_body_registry_sqlite tests.test_prefix_stability tests.test_emit_syntax tests.test_ms_direction_content tests.test_sequential_consumer_contracts tests.test_semantic_single_call -v
python -m unittest discover -s tests
```

Baseline registry reproduction: 13 tests, 10 failure records. Focused candidate:
58 tests passed after the overlap correction, including adversarial appearance tests.
Full baseline: 1,860 tests, 167 failure records, 20 errors, 5 skips.
Full implementation candidate at 322d7dbb (before the final overlap check): 1,899 tests, 166 failure records, 20 errors,
5 skips, exit 1. Failure identity comparison found no introduced failures and
one resolved frame-presence prefix failure. Failure counts include subtests and
are not interchangeable with numbers of failed test methods. The suite remains
red; this is not a pass or release approval.

Raw full logs and focused logs are retained as gzip files in
`docs/sequential-integration-evidence/`. They contain synthetic offline fixture
output. Native Windows ARM64 dependency installation could not build httptools;
supported Linux execution replaced that environment attempt.

## Still missing

Consumer intake activation and cloud checkpoint lineage; scene-independent
production bootstrap; rolling treatment/cursor; full acceptance/fence/ledger
integration; actual reference attachment; provider qualification; finishing;
progressive Studio; source-to-final-delivery and cloud interruption proof.
SQLite reopen is vendor durability evidence, not Supabase recovery evidence.
No production migration, deployment, protected merge or generation occurred.
