# Commands and results

All dates below are 2026-09-13. Logs preserve their original counts and diagnostic
output. Suites overlap; do not sum them. Application tests used no live provider
or Supabase credentials and Docker network denial. Dependency installation was a
separate preparatory step. The complete Python suites are not release-green.

## Execution wrapper

Python commands below run as:

```text
docker run --rm --pull never --network none -v CHECKOUT:/repo mw-sequential-tests:20260913 python COMMAND
```

Native PostgreSQL probe:

```text
python tests/postgres/sequential_frame_position_probe.py
```

It creates/removes only its own disposable postgres:17-alpine container, with no
host port or volume and a synthetic fixture password. It runs the actual new
migration against minimal tables, not the complete deployed schema.

## Python and database results

| Checkout / boundary | Command after `python` | Exit / result | Raw log |
| --- | --- | --- | --- |
| SA baseline d050322, #135 reproduction fixture | `-m unittest tests.test_body_registry_visibility tests.test_prefix_stability tests.test_emit_syntax` | 1; 13 tests, 10 failure records | Vendor PR: baseline-linux.txt.gz |
| SA e96a60e focused | `-m unittest tests.test_body_registry_visibility tests.test_body_registry_sqlite tests.test_prefix_stability tests.test_emit_syntax tests.test_ms_direction_content tests.test_sequential_consumer_contracts tests.test_semantic_single_call -v` | 0; 58 passed | Vendor PR: focused-final.txt.gz |
| SA d050322 full | `-m unittest discover -s tests` | 1; 1860 tests, 167 failure records, 20 errors, 5 skips | Vendor PR baseline full log |
| SA 322d7db full | `-m unittest discover -s tests` | 1; 1899 tests, 166 failure records, 20 errors, 5 skips | Vendor PR full-final-candidate.txt.gz |
| MW aa801f2 portable recovery/adapter baseline | `-m pytest tests/test_checkpoint_policy_vendor_boundary.py tests/test_storyatom_adapter.py tests/test_story_atom_vendor_pin.py tests/test_ms_production_runs.py tests/test_ms_director_contract_repair.py tests/test_ms_paid_recovery.py tests/test_ms_runtime_recovery_guards.py -q -p no:cacheprovider` | 0; 115 passed | baseline-portable-python.txt.gz |
| MW 59b5372 portable adapter candidate | Same seven modules plus `tests/test_semantic_profile_vendor_boundary.py` | 0; 123 passed | candidate-portable-python.txt.gz |
| MW new run policy | `-m pytest tests/test_sequential_run_policy.py -q -p no:cacheprovider` | 0; 3 passed | run-policy.txt.gz |
| MW dfb0048 final foundation and profile | `-m pytest tests/test_sequential_direction_contract.py tests/test_director_cache_layout_v2.py tests/test_state_reference_closure.py tests/test_director_foundation_self_audit.py tests/test_semantic_profile_vendor_boundary.py tests/test_sequential_run_policy.py -q -p no:cacheprovider` | 0; 71 passed, 32 subtests | final-head-focused-corrected-env.txt.gz |
| MW cc3053c latest owner catalog contract | Previous six modules plus `tests/test_catalog_reference_inputs.py` | 0; 108 passed, 35 subtests | final-catalog-focused.txt.gz |
| Real PostgreSQL frame guard | `tests/postgres/sequential_frame_position_probe.py` | 0; 9 passed | postgres-frame-position.txt.gz |
| MW existing immutable prompt generation | `docs/02-redesign/ms-handoff/checks/build_director_prompts.py --check` | 0; no drift | prompt-build.txt.gz |
| MW existing prompt validation | `docs/02-redesign/ms-handoff/checks/validate_director_prompts.py` | 0 | prompt-validate.txt.gz |

The full consumer baseline at aa801f2/d050322 and frozen candidate at
002dc288/ecb2f65 use `-m pytest tests -q -p no:cacheprovider`. They precede the two
later #787 updates. Their final counts and comparison are recorded in
`full-suite-results.json` when complete. The final vendor e96a60e full repeat is
also recorded there. A frozen earlier full run is not a final-head full pass.

## SQL job and frontend

SQL baseline and candidate separately:

```text
cd tests/postgres
npm ci --ignore-scripts --no-audit --no-fund
npm test
```

Both exit 0: 579 tests, 577 passed, two skipped, zero failures. Native Windows
ARM64 Node 24 follows the SQL job major version. These are local PGlite fixtures;
the new trigger's concurrency evidence is the separate PostgreSQL probe.
Logs: `sql-baseline.txt.gz`, `sql-candidate.txt.gz` and install logs.

Frontend dependency image uses Node 22, the exact package-lock and application
source from the candidate. Git diff confirms the complete Studio tree is
identical to the aa801f2 baseline. Separate baseline and candidate test containers
mount their respective backend route sources, which a source-inspection test
reads:

```text
docker run --rm --pull never --network none -v C:/mw-sequential-baseline/web:/web:ro mw-sequential-studio-tests:20260913 npm test
docker run --rm --pull never --network none -v C:/mw-sequential/web:/web:ro mw-sequential-studio-tests:20260913 npm test
docker run --rm --pull never --network none mw-sequential-studio-tests:20260913 npm run build
```

Both test executions exit 0: 88 files, 635 tests passed. Candidate production
build exits 0 (TypeScript and Vite). Logs: `studio-baseline-unit.txt.gz`,
`studio-unit-corrected-env.txt.gz`, `studio-build.txt.gz`. These are component
tests and compilation, not browser journeys. The first image-only test lacked
`/web/routes/frame_review.py`: one suite failed to collect, 617 tests passed;
`studio-unit.txt.gz` retains that environment failure.

## Classification and missing evidence

SA baseline/candidate failure-identity comparison at 322d7db found no newly
failing method identity and one resolved frame-presence prefix case. Failure
records include subtests; they are not numbers of unique failed methods.
The final e96a60e run must be compared separately. None of the full red suites
is silently accepted as green.

Initial Windows native dependency failures, Linux mounts with Windows Git
pointers, the stale vendor stamp, and the missing frontend route fixture are
environment failures. Their corrected executions are identified above; no
production local-path fallback or relaxed pin validation was added.

Unexecuted: complete final-head backend suite after the final catalog merge;
complete deployed-schema acceptance/fence/ledger migration suite; new-profile
Supabase cold restore; browser/Playwright signed-in journeys; two-account API/
Storage acceptance; provider request and output media proof; final playback and
listening; numeric latency/cost/scale acceptance; dependency vulnerability audit;
independent reviewer acceptance. No paid request or release operation occurred.
