# SQL repair admission evidence — f82 working tree

Base branch: `codex/pipeline-contract-alignment`.
Base commit: `f82f020a0a0d74e74f306dbfe841038283ce6a2c`.
Executed September 13, 2026, with the additional multi-target characterization test in the working tree. These results are local evidence, not hosted CI or production acceptance.

## Results

- Full SQL suite: **577 passed, 2 skipped, 0 failed; exit 0** (579 collected). The two skips are explicitly Docker-only concurrency cases. Complete output: [sql-full-f82-repair-cap.log](sql-full-f82-repair-cap.log).
- Real PostgreSQL selection: **11 passed, 0 skipped, 0 failed; exit 0**. Complete output: [sql-real-pg17-f82-repair-cap.log](sql-real-pg17-f82-repair-cap.log).
- The Docker selection includes those two concurrency cases, eight mixed-repair stale-fence/cancellation cases, and the new multi-target run-wide limit case.

The new case preserves and characterizes the existing current-plan limit: two target commitments each settle two repairs. A third binding on the second target remains within that target's three-repair allowance, but reserving this fifth paid repair is rejected with `production_run_purpose_limit`. Funds remain sufficient for its maximum charge. All four settled calls replay at the exhausted limit without changing paid facts or money. No production limit or runtime behavior was changed for this characterization.

The real concurrency cases use three independent PostgreSQL connections: one holds the budget row; two admission calls are observed waiting on PostgreSQL locks; releasing the row permits exactly one last-slot admission. The other call receives the retry-limit rejection. These cases exercise the shared per-commitment limit for current and legacy plans. They do not separately race the run-wide fourth reservation across two targets; the multi-target run-wide case is sequential.

## Reproduction

Run from the repository root in PowerShell. The Docker image must already be local. No install or pull is performed.

```powershell
Remove-Item Env:MW_TEST_POSTGRES_DOCKER -ErrorAction SilentlyContinue
node --test tests/postgres/*.test.mjs > 'docs/05-reports/evidence/2026-09-13-director-review/sql-full-f82-repair-cap.log' 2>&1
$testExit = $LASTEXITCODE
# Observed: 0
```

```powershell
$env:MW_TEST_POSTGRES_DOCKER = '1'
node --test --test-name-pattern 'real PostgreSQL|mixed .*rejects (fence|cancel)|current run-wide four' tests/postgres/observer-affordability.test.mjs > 'docs/05-reports/evidence/2026-09-13-director-review/sql-real-pg17-f82-repair-cap.log' 2>&1
$testExit = $LASTEXITCODE
# Observed: 0
Remove-Item Env:MW_TEST_POSTGRES_DOCKER
```

Dependencies observed: Node `v24.14.1`; `@electric-sql/pglite` `0.5.8`; Docker `29.6.2` (build `dfc4efb`); PostgreSQL `17.6` from local image `public.ecr.aws/supabase/postgres:17.6.1.155`, image ID `sha256:3866d94d8426927e8db3f1c5d790752292bfbe27b5f1f46e199ae1b7d3c1710b`.

Docker mode initializes a disposable database and applies the relevant migration chain from the fixture. Connections use `docker exec` and a private Unix socket. No ports, production credentials, provider requests, hosted migrations, or deployments are involved. Test owner/project identifiers and receipts are synthetic. Container `mw-repair-test-c1528a61-fd17-43e0-b17a-5efe5ae90561` was removed by the test cleanup; an exact-name `docker ps -a` check returned no container afterward.

Working file SHA-256 values at execution:

| File | SHA-256 |
| --- | --- |
| `tests/postgres/observer-affordability.test.mjs` | `e9e4f49a9c2ddd2af9644975490e779924e839511ef5bf80a6dc5ff12c8c250b` |
| `tests/postgres/docker-postgres.mjs` | `6e3360f7344e402475bedf0b5d353ac2d4ec334dce355c90ffdc67551f29421d` |
| `supabase/migrations/20260913063802_ms_shared_director_repair_admission.sql` | `6a1e58313905050141357edd29d52fdd5f6ca37de9cd491a7aec4045625954fa` |

Production behavior, real provider outputs, cloud checkpoint recovery, customer-visible output, and release readiness are not established by this SQL evidence. The existing run-wide four-call policy is preserved; whether that policy should change requires a separate decision.
