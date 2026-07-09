# Stage 1 ablation — manifest vs claim

Generated: `2026-07-09T07:39Z`

Default production mode remains **`manifest`** until this table is green
on two benchmarks and G-C3 checklist is satisfied (S6).

| mode | beats | frames | cast | loc | prop | %empty entry | %empty exit | %empty title | spine | findings | enrich fail% | $ LLM | wall s | notes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|
| manifest | 0 | 0 | 0 | 0 | 0 | 0.0 | 0.0 | 0.0 | no | 0 | 0.0 |  |  | mode=manifest — operator live hermetic Stage 1→2 |
| claim | 2 | 4 | 2 | 2 | 1 | 0.0 | 0.0 | 0.0 | yes | 0 | 0.0 |  |  | canned claim structural baseline (mock enrich; $ blank) |

## How to complete live cells

1. Run hermetic Stage 1 on the benchmark project (`mode=manifest`); record $ and wall time.
2. Run claim path: census + Bible/Story claims (grok) + `claim_pipeline` + enrich (DeepSeek).
3. Fill `$ LLM` and `wall s` for both rows; commit under `docs/inspections/`.
4. Only then flip `MORPHEUSWIRE_STAGE1_MODE` default to `claim` (S6).

## Rollback

```text
MORPHEUSWIRE_STAGE1_MODE=manifest
```

