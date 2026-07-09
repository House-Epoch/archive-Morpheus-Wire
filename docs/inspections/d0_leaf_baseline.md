# D0 — In-process directional leaf baseline

**Status:** documented (no new golden render in this slice)  
**Date:** 2026-07-09  

## Golden solve paths (existing)

| Suite | What it proves |
|---|---|
| `tests/test_directional_engine.py` | leaf room solve + text3d path |
| `tests/test_directional_frame_wiring_e2e.py` | frame → directional wiring |
| `tests/test_directional_location_reference_wiring.py` | location refs / cardinals |
| `tests/test_grid_blocking_e2e.py` | grid blocking consumption |

## Runtime entry

- In-process: `pipeline/graph/directional_bridge.py` + Node leaf (prod image)
- HTTP target (D1+): `MORPHEUSWIRE_MAPCOG_URL` → MapCog `/health`, later `/v1/leaf/*`

## Soft-fail

When MapCog/leaf HTTP is down, G-H8 skips spatial; Phase 2+ continues; Phase 5 uses FCW-only without act stamps.
