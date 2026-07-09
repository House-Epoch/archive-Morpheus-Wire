# Stage 1 benchmark (Q0)

Frozen source used for redesign baseline metrics and S6 ablation.

| File | Role |
|------|------|
| `source.md` | Story prose (orchid short — fixed inventory) |
| `onboarding.json` | Minimal project onboarding stub |
| `metrics_template.json` | Schema for committed Q0 metrics rows |

**Canonical metrics doc:** `docs/inspections/q0_baseline_metrics.md`

Regenerate structural rows (no live LLM $)::

```text
py -3 scripts/run_q0_baseline.py
```

Live `$ LLM` / wall time remain operator-filled after hermetic Stage 1–2 dry runs.
