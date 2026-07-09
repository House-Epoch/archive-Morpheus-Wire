# Production / staging test runbook — graph-first refactor

**Date:** 2026-07-09  
**Branch:** `feat/g-h8-soft-fail-matrix`  
**Default:** hermetic manifest Stage 1; MapCog optional (soft-fail)

## Goals

1. Prove claim-mode Stage 1 can build a graph without live MapCog.  
2. Prove Gate A/B spatial soft path writes world pin + act_frame stamps.  
3. Prove Phase 5 can lock geometry from act_frame (G-M5).  
4. Keep production default safe: `MORPHEUSWIRE_STAGE1_MODE=manifest`.

---

## A. Local unit / soft e2e (no secrets)

```powershell
cd C:\Users\Nikoles\Documents\0.Blackbox\morpheuse-wire
py -3 -m pytest tests/test_spatial_track_d_e2e.py tests/test_phase_1_claim_wire.py tests/test_spatial_medium_g_m.py tests/test_soft_fail_g_h8.py tests/test_claim_s2_s3.py -q
```

Expected: all pass.

---

## B. Claim-mode project smoke (fixtures, no LLM)

```powershell
$env:MORPHEUSWIRE_STAGE1_MODE = "claim"
$env:MORPHEUSWIRE_STAGE1_ENRICH_MOCK = "1"
# Seed a project:
#   source_files/story.txt
#   creative_output/claims/bible_claim.json  (copy tests/fixtures/claims/canned_bible.json)
#   creative_output/claims/story_claim.json  (copy tests/fixtures/claims/canned_story.json)
py -3 -c "
from pathlib import Path
from pipeline.phases.phase_1_claim import run_claim_mode_phase1
from pipeline.spatial.gates import approve_graph_gate_b
from pipeline.graph.store import GraphStore
p = Path('PATH/TO/PROJECT')
run_claim_mode_phase1(p, allow_llm=False)
g = GraphStore(p).load()
print(approve_graph_gate_b(p, graph=g, run_acts=True))
"
```

Checks:

- `graph/narrative_graph.json` exists, spine non-empty  
- `spatial/world_pin.json` has `construct_ref_map`  
- `spatial/acts/**/act_frame.json` + `pov.png` placeholders  
- Gate B `phase2Allowed: true`

---

## C. Staging with hermetic default (production-like)

| Env | Value |
|---|---|
| `MORPHEUSWIRE_STAGE1_MODE` | `manifest` (default) |
| `MORPHEUSWIRE_STAGE1_BEAT_ONLY` | `1` |
| `MORPHEUSWIRE_MAPCOG_URL` | production worker: set → `https://mapcog-spatial-production.up.railway.app` (local CI: unset = soft-mock) |
| `MORPHEUSWIRE_MAPCOG_TOKEN` | production worker: set (same as MapCog `MAPCOG_SERVICE_TOKEN`; never commit) |
| `MORPHEUSWIRE_SPATIAL_BACKEND` | **leave unset/`leaf` until D7** — Gate A/B still dial MapCog when URL+token present; flag only flips global default spatial |
| `MORPHEUSWIRE_MAPCOG_FORCE_MOCK` | `1` to force mock BUILD even when URL set |
| `MORPHEUSWIRE_PRIOR_FRAME_REF` | `1` |

**Ops checklist 1 (2026-07):** production worker has URL + token. D7 (`MORPHEUSWIRE_SPATIAL_BACKEND=mapcog`) still optional after soak confidence. Soft-fail stays on — MapCog outage must not hard-block Phase 2+.

Run a short project through Phase 1–2. Gate A/B UI should not block if MapCog down.

### MapCog live smoke (worker host)

Call **mapcog-spatial**, not delivery. Headers: `Authorization: Bearer $MORPHEUSWIRE_MAPCOG_TOKEN`, `X-MorpheusWire-Run-Id`, `X-MorpheusWire-Project-Id`.

```bash
curl -sS "$MORPHEUSWIRE_MAPCOG_URL/health"
curl -sS -H "Authorization: Bearer $MORPHEUSWIRE_MAPCOG_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"project_token":"mw_smoke","graph":{"locations":[{"id":"loc_a","label":"A","kind_hint":"room"}]},"options":{"render_previs":false}}' \
  "$MORPHEUSWIRE_MAPCOG_URL/v1/worlds/build"
```

Pipeline paths: Gate A → `POST /v1/scope/scene`; Gate B → `POST /v1/worlds/build` + place/camera wave; regen_act_* re-stamps when healthy.

---

## D. Claim-mode staging (opt-in)

| Env | Value |
|---|---|
| `MORPHEUSWIRE_STAGE1_MODE` | `claim` |
| `MORPHEUSWIRE_STAGE1_ENRICH_MOCK` | `0` + DeepSeek key for live enrich |
| Grok structured claims | uses `MORPHEUSWIRE_MANIFEST_AGENT_MODEL` / xAI |

Or pre-seed claim JSON under `creative_output/claims/` to skip LLM.

---

## E. APIs for Studio / Morpheus testing

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects/{id}/outline-tree` | Scenes→Beats→Cameras |
| POST | `/api/projects/{id}/gates/scenes/{scene}/approve` | Gate A + S0 |
| POST | `/api/projects/{id}/gates/graph/approve` | Gate B + world pin + acts wave |
| GET | `/api/projects/{id}/mapcog/health` | MapCog probe |
| GET | `/api/projects/{id}/spatial/dirty` | dirty banners |
| POST | `/api/projects/{id}/gate-ops/apply` | typed edits + optional lease |
| GET | Admin ops overview | MapCog card + `spatial_jobs` |

---

## F. S6 default flip checklist (do not flip until green)

- [ ] Two live ablation rows: manifest vs claim ($ + wall + empty-field %)  
- [ ] Update `docs/inspections/s6_ablation_canned.md`  
- [ ] G-C3 PR checklist on the flip PR  
- [ ] Then set default `MORPHEUSWIRE_STAGE1_MODE=claim` with manifest rollback documented  

---

## G. Rollback

```text
MORPHEUSWIRE_STAGE1_MODE=manifest
MORPHEUSWIRE_SPATIAL_BACKEND=leaf
MORPHEUSWIRE_STAGE1_BEAT_ONLY=1
```
