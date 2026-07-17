# Pipeline Stage Contracts

The retained Stage 0-7 renderer uses the executable registry in
`pipeline/contracts/registry.py` as its authority for inputs, outputs,
dependencies, retry limits, and concurrency limits.

Stage 2 has an additional transactional handoff. A valid
`creative_output/stage2_bundle.json`, verified content-addressed objects, a
fenced lease, and one atomic commit are required before Stage 3 can consume the
result. Queue claiming remains owned by `morpheuswire_pipeline_jobs`; the
workflow ledger is a shadow execution record and never claims jobs.

Inspect the registry with:

```powershell
python -m pipeline.contracts list
python -m pipeline.contracts describe --stage 2
python -m pipeline.contracts validate --stage 2 --project <project-dir> --role inputs
python -m pipeline.contracts validate --stage 2 --project <project-dir> --role outputs
```

Missing, changed, or uncommitted handoff artifacts must fail closed. Reports
and optional observability exports may degrade only when the stage contract
itself remains authoritative and records the degradation.
