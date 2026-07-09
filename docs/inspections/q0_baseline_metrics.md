# Q0 Stage 1 baseline metrics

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

## Benchmark fixture

- Dir: `tests/fixtures/stage1_benchmark/`
- Source: `source.md` (The Orchid and the Stone — inventory freeze)
- Onboarding: `onboarding.json`
- Claim structural row: canned bible/story under `tests/fixtures/claims/` (stable ids)

## Q0 Confirm checklist

| Metric | Status |
|---|---|
| #beats / #frames / cast / loc / prop (claim structural) | recorded in table |
| % empty entry / exit / title (claim) | recorded |
| spine complete (claim) | recorded |
| $ LLM Stage1 / Stage2 | **operator live** (blank until hermetic run) |
| wall time | **operator live** |
| gate violations | record on live run notes |

## Live capture procedure

1. Create project from `tests/fixtures/stage1_benchmark/source.md` + `onboarding.json`.
2. `MORPHEUSWIRE_STAGE1_MODE=manifest` → Phase 1–2 dry run; note `$` and wall.
3. Optional: claim mode on same source; fill second live row.
4. Update this file and `s6_ablation_canned.md`; do **not** flip S6 default until two live rows green.

## S6 readiness

See `docs/inspections/s6_d7_flip_checklist.md`. Production defaults remain:

```text
MORPHEUSWIRE_STAGE1_MODE=manifest
MORPHEUSWIRE_SPATIAL_BACKEND=leaf
```
