# S6 / D7 default flip checklist

**Do not flip production defaults until every row is green.**

Current code defaults (**S6 + D7 flipped**):

```text
MORPHEUSWIRE_STAGE1_MODE=claim
MORPHEUSWIRE_SPATIAL_BACKEND=mapcog
```

**Rollback:**

```text
MORPHEUSWIRE_STAGE1_MODE=manifest
MORPHEUSWIRE_SPATIAL_BACKEND=leaf
```

Worker needs `MORPHEUSWIRE_MAPCOG_URL` + `MORPHEUSWIRE_MAPCOG_TOKEN`. Soft-fail
still skips spatial when MapCog is down (never hard-blocks).

## S6 — claim Stage 1 default

| # | Gate | Status |
|---|---|---|
| 1 | Q0 structural metrics committed (`docs/inspections/q0_baseline_metrics.md`) | structural row green |
| 2 | Live manifest $ LLM + wall on benchmark | **open** |
| 3 | Live claim $ LLM + wall on benchmark | **open** |
| 4 | Two benchmarks green (ablation table) | **open** |
| 5 | G-C3 ship order checklist | process lock DONE |
| 6 | Ops allow: `MORPHEUSWIRE_S6_ALLOW_CLAIM_DEFAULT=1` | only after 2–4 |
| 7 | PR flips `stage1_flags.stage1_mode()` default string to `claim` | **DONE** |

**Rollback:** `MORPHEUSWIRE_STAGE1_MODE=manifest`

Readiness API: `pipeline.phases.default_flip.s6_claim_default_readiness()`.

## D7 — mapcog spatial default

| # | Gate | Status |
|---|---|---|
| 1 | MapCog URL + token on worker | ops set |
| 2 | Live wire code deployed (mapcog client branch) | **deploy pending** |
| 3 | Live Gate A/B + place/camera soak | **open** |
| 4 | Soft-fail matrix green with MapCog stopped | H8 DONE; re-verify on soak |
| 5 | Ops allow: `MORPHEUSWIRE_D7_ALLOW_MAPCOG_DEFAULT=1` | only after 3–4 |
| 6 | PR / env default `MORPHEUSWIRE_SPATIAL_BACKEND=mapcog` | **DONE** (soft-fail retained) |

**Rollback:** `MORPHEUSWIRE_SPATIAL_BACKEND=leaf`

Soft-fail must remain after D7 — MapCog outage never hard-blocks pipeline.

Readiness API: `pipeline.phases.default_flip.d7_mapcog_default_readiness()`.

## Env opt-in (safe today)

```text
# claim path without changing code default
MORPHEUSWIRE_STAGE1_MODE=claim

# remote spatial without D7 code default
MORPHEUSWIRE_SPATIAL_BACKEND=mapcog
# or leaf_http for MapCog leaf only
```
