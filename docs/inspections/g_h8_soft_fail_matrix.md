# G-H8 — Leaf soft-fail matrix (admin / implementer)

**Status:** DONE  
**Code:** `pipeline/spatial/soft_fail.py`  
**Locked to:** `docs/REFACTOR_GAPS_AND_ROUTES.md` §0 + end-state §13.5  

## Matrix

| Situation | Action | Blocks Phase 2+? | Phase 5 |
|---|---|---|---|
| Gate A S0 fail / MapCog down | `skip_draft` | **No** | n/a |
| Gate B BUILD fail / MapCog down | `skip_spatial` (no pin) | **No** | FCW for unstamped |
| MapCog /health down | same as spatial fail | **No** | FCW |
| place fails | fail that frame stamp; continue batch; **no fake µu** | **No** | FCW for that frame |
| camera fails | fail that frame stamp; continue batch; **no fake µu** | **No** | FCW for that frame |
| Phase 5 no act_frame | `fcw_only` (Q-E) | **No** | always allow gen |
| leaf / leaf_http | alternate spatial (optional) | **No** | per path |
| After H9 | cloud keys only; MapCog may be offline | **No** | resolve keys |

## API

```python
from pipeline.spatial.soft_fail import (
    soft_fail_matrix,
    decide,
    phase2_allowed_after_gate_b,
    phase5_without_act_frame,
    place_or_camera_failure,
    apply_stamp_failure_to_batch,
)
```

## Wired callers

| Caller | Behavior |
|---|---|
| `pipeline/spatial/gates.py` Gate A S0 | annotates `softFail`, `blocking=False` |
| `pipeline/spatial/gates.py` Gate B | `phase2Allowed=True` even when `skipped_spatial` |
| `pipeline/spatial/act_frame.py` Phase 5 load | `softFail` on `fcw_only` |
| `pipeline/media/regen_frame.py` | notes for FCW + place/camera soft skip |

## Confirm evidence

- Tests: `tests/test_soft_fail_g_h8.py`
- Gate B MapCog down → `phase2Allowed` true
- Phase 5 missing act_frame → `mode=fcw_only`, `blocking=False`
