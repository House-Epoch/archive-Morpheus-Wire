# Refactor index — single entrypoint

**Status:** living index  
**Date:** 2026-07-09  

**Code tracks (Morpheus):** O*, Q0–Q4, S1–S5, D0–D6, R1–R3, G-H* (except H5/H6 MapCog-side) **landed** on branch `feat/g-h8-soft-fail-matrix`.  
**Still blocked / deferred:** S6/D7 **code defaults** (live $ ablation + MapCog soak; readiness checklist in `docs/inspections/s6_d7_flip_checklist.md`), R4 arch report after merge, G-H5/H6 MapCog tenancy.  



Start here. Other redesign docs hang off this file. If two docs disagree, **this index states which wins**, then open a PR to align the loser.

---

## 1. Frozen philosophy

1. **Deterministic extract first** (lucid-lines): entities, **scenes**, **beats**, dialogue, counts.  
2. **LLMs correct and enrich** (Bible arbitration, Story spine/scene entry–exit, field strings). They do **not** invent blank topology that ignores extract counts without a gate waiver.  
3. **Ontology:** `Scene → Beat → Frame(camera)`. Frames are generation instances (`act_frame.json` + image prompt), not a second story layer.  
4. **MapCog** owns spatial ground: Gate A scene draft → Gate B world pin → place **per beat** → camera **per frame** → Morpheus stores act artifacts.  
5. **Heavy model** = extract arbitration + spine. **Light model** = plain field strings. **Code** = graph build, dirty, projection, MapCog client.
6. **Stage 1 mode** = `MORPHEUSWIRE_STAGE1_MODE=manifest` (default) | `claim` (S1–S5 + Phase 1 wire opt-in; S6 flips default after ablation).

---

## 2. Document map (authority)

| Concern | Authoritative doc |
|---|---|
| Philosophy / ontology | `stage1_graph_first_redesign.md` §4.6 + this file §1 |
| Full hop + phase schema R/W | `REFACTOR_END_STATE_DATA_FLOW_AND_SCHEMA.md` |
| **All gaps + routes** | **`REFACTOR_GAPS_AND_ROUTES.md`** |
| Shipping Confirm slices | `stage1_graph_first_redesign.md` **§16** (tracks O, Q, S, D, R, **G**) |
| MapCog **API contracts for implementers** | `../0.creation_engine/MapCog.ai/docs/MAPCOG_MORPHEUS_API_SPEC.md` |
| MapCog Railway deploy plan | `../0.creation_engine/MapCog.ai/docs/MORPHEUS_RAILWAY_SERVICE_PLAN.md` |
| Drift why-spine | `stage1_stage2_prompt_pipeline_review.md` |
| Live schema | `pipeline/graph/schema.py` |
| Canonical node set | `AGENT_READ_HERE_FIRST/CANONICAL_REBUILD_ARCHITECTURE.md` |

---

## 3. Ship order (hard gates)

```text
O1 graph_schema_version + Scene dual-read     ─┐
O2 lucid det extract                            ├ foundation
O3 act_frame path + Phase 5 load                ─┘
G-crit (migration tests, hermetic role, regen API) in parallel with O*
        │
Q0 → Q1 → Q2 → Q2c → Q3 → Q4
        │
S1 → … → S6   (needs O1+Q1)
        │
D0 → … → D7   (needs O3 for default acts)
        │
G-high / G-med  as listed in REFACTOR_GAPS_AND_ROUTES
```

**Hard gates**

- No O1 merge without migrator + dual-read tests.  
- No S6 claim default without O1 + Q1.  
- No mapcog default without O3 + leaf soft-fail matrix signed off.  
- Spatial contract fixtures: `docs/contracts/morpheus_spatial_v1/` (G-H3); breaking changes → v2.  


---

## 4. Owner decisions (locked 2026-07-08)

See `REFACTOR_GAPS_AND_ROUTES.md` §0 for full matrix. Summary:

| Topic | Locked |
|---|---|
| Gate B MapCog down | **Skip spatial**; continue pipeline |
| act_frame + PNG storage | **Cloud only** |
| Id rename | **Keep ids**; type/kind |
| Gate A S0 | **Auto** on every scene approve |
| Phase 5 without stamp | **Always allow** FCW-only gen |
| Max cameras/beat | default 1, max 3 (`MORPHEUSWIRE_MAX_CAMERAS_PER_BEAT`, G-H4) |
| Creative frame budget | prefer `frameBudget=auto` (story density) |
| Test gen stop | `MORPHEUSWIRE_TEST_MAX_FRAMES` / `testMaxFrames` caps compose only (not hard budget) |
