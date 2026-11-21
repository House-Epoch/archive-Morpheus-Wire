# MapCog ↔ Morpheus Wire — Railway Web Service Plan

**Status:** plan (no deploy yet)  
**Date:** 2026-07-08  
**MapCog repo:** `https://github.com/houseepoch/T2PV-LLM-Mapper.git` (this tree)  
**Morpheus repo:** `https://github.com/houseepoch/morpheuse-wire.git`  
**Companion redesign:** `morpheuse-wire/docs/stage1_graph_first_redesign.md` §§8, 16 (Track D)  
**Full hop trace + end-state schemas:** `morpheuse-wire/docs/REFACTOR_END_STATE_DATA_FLOW_AND_SCHEMA.md`  
**Gaps & routes (tenancy, secrets, soft-fail, contracts CI):** `morpheuse-wire/docs/REFACTOR_GAPS_AND_ROUTES.md`  
**Index:** `morpheuse-wire/docs/REFACTOR_INDEX.md`  
**Implementable API spec (v1):** **`docs/MAPCOG_MORPHEUS_API_SPEC.md`** ← MapCog coding agents start here

---

## 0. Goal

Run **MapCog as a separate backend web service** inside the **same Railway project** as Morpheus Wire:

| Railway service | Git source | Role |
|---|---|---|
| `morpheus-web` / `morpheus-worker` (existing) | `morpheuse-wire` | Control plane, pipeline jobs, LLM, media, Studio |
| **`mapcog-spatial` (new)** | **this MapCog git repo** (or a monorepo path — §6) | World BUILD + act place/camera resolve + previs renders |

Morpheus **never** embeds Chromium/three.js for spatial long-term. It sends **graph/world + frame data**, receives **version-pinned world + solved placement + camera previs**, stamps `FrameNode`s, continues media phases.

### What MapCog must give Morpheus

1. **Scoped draft at beat/scene approve** — small-scale MapCog launch when a tree node is approved, so agents can rewrite without a full world pin.  
2. **World from approved graph data** — after full graph approve, `world_construct` from `WorldContext` + all locations → version pin.  
3. **Acts on that world** — place + camera from frame data → **stamp JSON + act PNGs** that Morpheus **stores** durably.

### Product launch sequence (authoritative)

Morpheus ontology end-state: **Scene → Beat → Frame(camera)** (lucid GP1/GP2/GP3).  
Legacy “beat” in older Morpheus docs ≈ **Scene**.

```text
① Stage 1 tree: user/agent approves a SCENE node
      → MapCog S0 scoped call (scene locations + beats under scene)
      → draft previs; agent may rewrite scene/beats and re-run S0

② Stage 1: user approves FULL GRAPH (spine + all scenes + world/locs)
      → POST /v1/worlds/build  { graph }
      → world_version pin + construct_ref_map  (stored on project)

③ World pin → acts
      → POST /v1/acts/place   per BEAT (cast/prop; no cameras)
      → POST /v1/acts/camera  per FRAME (camera of beat) + render
      → Morpheus stores act_frame.json + POV/plan PNG per FrameNode
      → Phase 5 generation LOADS act_frame.json to make the image
```

Gate ① = cheap rewrite loop. Gate ② = expensive lock. Gate ③ = durable **act_frame** artifacts.

---

## 1. Morpheus job / role overlaps (current codebase)

These overlaps matter because MapCog must **absorb or hard-boundary** spatial work, not duplicate it.

### 1.1 Overlapping “who owns space?”

| Role today (Morpheus) | Also done by | Conflict | Target ownership |
|---|---|---|---|
| Phase 1 **floorplan** on locations (`manifest_language` room-intent sidecar) | MapCog world BUILD | Two scenery authors | **Graph seeds** floorplan hints; **MapCog** owns final construct |
| Phase 2 **set_designer_agent** + **spatial_distance_agent** | MapCog place + leaf solve | LLM vs geometry both invent blocking | After MapCog default: agents emit **intent only** or retire spatial agents |
| `pipeline/directional` Node+Chromium + `directional_bridge` | MapCog leaf `/solve` + world3d | Dual solvers in one Dockerfile | **MapCog service**; Morpheus client only |
| Stage 2 **frame_contract_writer** camera/composition fields | MapCog S-CAM camera wave | Both write `camera_facing` / screen pos | **MapCog stamps** win when present; FCW fills non-spatial |
| Phase 5 **frame_director / continuity** same-view | MapCog continuity of place/cam | OK if both read stamps | Continuity checks **stamped** fields |
| Studio / sidecar **internal generation** (regen frame) | pipeline media worker | Two gen entrypoints | Keep both but **same stamp contract** for refs |
| Pipeline **worker** runs full phases 0–7 | Sidecar can trigger jobs | One queue (good) but one fat worker | Later: step queues; MapCog is **external** step |

### 1.2 Overlaps to **merge** (same job family)

| Merge | Why |
|---|---|
| **Spatial solve paths** → single client `pipeline/spatial/mapcog_client.py` | Today: bridge + engine + optional 3D previs all in worker image |
| **Room-intent sidecar + location floorplan fields** → one **export** to MapCog BUILD | Stop parallel “floorplan JSON” and “full world” without a pin |
| **Set designer round + MapCog BUILD** | Prefer MapCog BUILD for multi-scale; keep set designer only if MapCog off |
| **S-CAM agents vs FCW camera invent** | One camera author when `SPATIAL_BACKEND=mapcog` |

### 1.3 Overlaps to **keep separate but coordinated**

| Pair | Coordination |
|---|---|
| **Narrative graph** (Supabase/graph snapshot) vs **MapCog SQLite world** | Link by `mapcog_world_token` + `version` on ProjectNode — never merge DBs |
| **Pipeline jobs** (`morpheuswire_pipeline_jobs`) vs **MapCog HTTP** | Morpheus worker enqueues step → HTTP call → write artifacts back to job/graph |
| **Prose / dialogue / identity media** vs **spatial** | Prose after stamps preferred; media Phase 4–7 never invents µu |
| **Gateway/sidecar** vs **worker** | Control plane enqueues; worker calls MapCog (no long MapCog work in HTTP request) |

### 1.4 Roles that should **not** call MapCog

- Bible/Story claim LLMs  
- Economy / admin console  
- Auth / gateway proxy  
- Photoreal Replicate/fal (unless optional `mapcog photo` for previs polish only)

---

## 2. Target runtime topology (Railway)

```text
                    Railway project: morpheus (or houseepoch prod)
┌──────────────────────────────────────────────────────────────────┐
│  Service: morpheus-web          Service: morpheus-worker         │
│  Dockerfile (morpheuse-wire)    same image, SERVICE_ROLE=worker  │
│  PORT=8000 /health              claims pipeline_jobs             │
└───────────────┬────────────────────────────┬─────────────────────┘
                │ private HTTP               │
                │ MORPHEUSWIRE_MAPCOG_URL=   │
                │   http://mapcog-spatial.railway.internal:8080
                ▼                            ▼
┌──────────────────────────────────────────────────────────────────┐
│  Service: mapcog-spatial                                         │
│  Git: houseepoch/T2PV-LLM-Mapper  (or monorepo subdir — §6)    │
│  Dockerfile (new) · PORT=8080 · GET /health                      │
│  Persistent volume: /data (SQLite worlds + render artifacts)     │
└──────────────────────────────────────────────────────────────────┘
                │
                ▼ optional object storage (R2/S3) for large PNGs
```

**Auth:** shared secret `MAPCOG_SERVICE_TOKEN` — Morpheus sends `Authorization: Bearer …`. MapCog rejects unauthenticated public traffic (Railway private networking preferred).

**Correlation:** Morpheus propagates `X-MorpheusWire-Run-Id`, `X-MorpheusWire-Project-Id`, `X-MorpheusWire-Step-Id` on every call; MapCog logs and returns them in envelopes.

---

## 3. Morpheus-facing HTTP API (MapCog refactor target)

Unify today’s split surfaces (`directional_engine.server`, `worldagent.server`, CLI-only act/worldloom) into **one FastAPI app**:

```text
mapcog_service/
  app.py                 # FastAPI entry
  auth.py
  envelopes.py           # ResultEnvelope
  routes/
    health.py
    worlds.py            # BUILD + get versioned world
    acts.py              # place + camera + resolve
    render.py            # previs PNGs
    leaf.py              # optional legacy room solve (compat)
  adapters/
    from_morpheus_graph.py   # graph JSON → BUILD source
    from_morpheus_frames.py  # FrameNodes → place forms / cam merge
    to_morpheus_stamp.py     # solve → FrameNode stamp payload
  storage/
    worlds_sqlite.py         # existing mapcog store
    artifacts.py             # PNG paths / signed URLs
```

### 3.1 Health

```http
GET /health
→ 200 {"status":"ok","service":"mapcog-spatial","version":"<git sha>"}
```

Railway healthcheck path: `/health` (match Morpheus pattern).

### 3.1b Scoped beat/scene launch (Gate A — before full world)

Called when Morpheus **approves a beat/scene node** in the Stage 1 tree. Small scale only — agents rewrite here.

```http
POST /v1/scope/beat
Authorization: Bearer <token>

{
  "project_token": "mw_<morpheus_project_id>",
  "run_id": "…",
  "beat_id": "beat_003",
  "mode": "draft",
  "world_slice": { "era": "", "style_tags": [] },
  "locations": [ /* only locs used by this beat */ ],
  "frames": [
    {
      "frame_id": "beat_003__f001",
      "event": "…",
      "cast": [{ "id": "cast_mei", "posture": "standing", "anchor_hint": "window" }],
      "props": [],
      "kind_hint": "establish"
    }
  ],
  "options": { "render_draft": true, "include_cameras": "optional_draft" }
}
```

**Response (draft — not a project world pin):**

```json
{
  "ok": true,
  "scope_ref": "scope/mw_…/beat_003/draft-12",
  "beat_id": "beat_003",
  "status": "draft",
  "frames": [
    {
      "frame_id": "beat_003__f001",
      "draft_stamp": {},
      "previs": { "plan_png_url": "…", "pov_png_url": "…" }
    }
  ]
}
```

Morpheus stores under `BeatNode.mapcog_scope_ref` + `spatial/draft/{beat_id}/`. Re-approve/edit beat → new draft; does **not** set `world_version`.

```http
POST /v1/scope/scene   # same contract, scene_id + all beats in scene
```

### 3.2 World from graph data (BUILD) — Gate B only

**Only after full graph approve.** Supersedes all scope drafts.

```http
POST /v1/worlds/build
Authorization: Bearer <token>
Content-Type: application/json

{
  "project_token": "mw_<morpheus_project_id>",
  "run_id": "…",
  "graph": {
    "world": { "era": "", "principles": [], "culture": "", "architecture_style": "", "…": "WorldContext fields" },
    "locations": [
      {
        "id": "loc_teahouse",
        "label": "Tea House",
        "kind_hint": "building|room|exterior",
        "parent_id": null,
        "description": "",
        "atmosphere": "",
        "floorplan_seed": null,
        "sublocations": [{ "id": "loc_teahouse_room", "…": "…" }]
      }
    ],
    "style_tags": [],
    "visual_direction": {}
  },
  "options": {
    "scope": "auto|room_only|beat_locations_only",
    "rep_rounds": 2,
    "provider": "deepseek|mock",
    "force_rebuild": false,
    "supersede_scopes": true
  }
}
```

**Response (Morpheus stores on ProjectNode / snapshot):**

```json
{
  "ok": true,
  "project_token": "mw_…",
  "world_version": 3,
  "world_url": "worlds/mw_…?v=3",
  "construct_ref_map": {
    "loc_teahouse": "node://bld_teahouse",
    "loc_teahouse_room": "room_tea"
  },
  "catalog": { "nodes": [], "anchors_sample": [] },
  "previs": {
    "plan_png_url": "/v1/artifacts/…/plan.png",
    "view3d_png_url": "/v1/artifacts/…/3d.png"
  },
  "run_id": "…"
}
```

```http
GET /v1/worlds/{project_token}?v=3
→ canonical world.json (exact version or 404 — no silent floor)
```

**MapCog refactor work:**

| Today | Change |
|---|---|
| `POST /api/chat` free text BUILD | Add **structured** `POST /v1/worlds/build` from graph |
| Worldagent architect from prose only | `from_morpheus_graph` maps locations → construct seeds; LLM only fills gaps |
| SQLite per project token | Keep; key = `mw_<project_id>` |
| Artifacts local disk | Serve via `/v1/artifacts/…` or upload to Morpheus-accessible storage |

### 3.3 Act place from frame data (no cameras)

```http
POST /v1/acts/place
{
  "project_token": "mw_…",
  "world_version": 3,
  "run_id": "…",
  "frames": [
    {
      "frame_id": "beat_003__f002",
      "marker": "beat_003__f002",
      "location_id": "loc_teahouse_room",
      "event": "Mei sets the lantern on the table.",
      "cast": [
        { "id": "cast_mei", "name": "Mei", "posture": "standing",
          "facing_intent": "south", "anchor_hint": "table", "role": "subject" }
      ],
      "props": [
        { "id": "prop_lantern", "name": "Lantern", "anchor_hint": "table" }
      ],
      "kind_hint": "action"
    }
  ],
  "options": { "resolve": true, "reject_cameras": true }
}
```

**Response:**

```json
{
  "ok": true,
  "world_version": 3,
  "acts": [
    {
      "frame_id": "beat_003__f002",
      "act_place_ref": "acts/mw_…/beat_003__f002/place.json",
      "resolved": {
        "cast": { "cast_mei": { "world_pos": {}, "world_facing": 180, "posture": "standing" } },
        "props": {}
      },
      "validation": { "problems": [] }
    }
  ]
}
```

**Hard rule:** request/response place layer **must not** include camera items; return `422` + code `CAMERA_IN_PLACE_FORM` if present.

### 3.4 Camera takes + renders from frame data

```http
POST /v1/acts/camera
{
  "project_token": "mw_…",
  "world_version": 3,
  "run_id": "…",
  "frames": [
    {
      "frame_id": "beat_003__f002",
      "act_place_ref": "acts/…/place.json",
      "beat_intent": "…",
      "kind_hint": "action",
      "speaker_cast_id": null,
      "neighbor_frame_ids": ["beat_003__f001", "beat_003__f003"],
      "cameras": [
        {
          "id": "cam_a",
          "rank": 1,
          "shot_kind": "medium",
          "look": "cast_mei",
          "eye_hint": "door",
          "fov": 40
        }
      ]
    }
  ],
  "options": {
    "render_primary": true,
    "render_plan": true,
    "labels": true
  }
}
```

**Cameras may be:**

- Fully specified by Morpheus (S-CAM agents ran in Morpheus llm-worker), **or**  
- Omitted → MapCog optional default camera agent (flag) — prefer Morpheus-owned agents for cost control.

**Response (stamp-ready):**

```json
{
  "ok": true,
  "stamps": [
    {
      "frame_id": "beat_003__f002",
      "mapcog_world_version": 3,
      "act_place_ref": "…",
      "camera_take_id": "take_primary",
      "camera_facing": "south",
      "camera": { "eye_uu": {}, "look_uu": {}, "fov": 40 },
      "cast": { "cast_mei": { "world_pos": {}, "world_facing": 180, "screen": {} } },
      "props": {},
      "previs": {
        "plan_png_url": "/v1/artifacts/…/plan.png",
        "pov_png_url": "/v1/artifacts/…/pov.png",
        "labels_json_url": "/v1/artifacts/…/labels.json"
      },
      "provenance": "spatial:mapcog:place+cam"
    }
  ]
}
```

### 3.5 Leaf compat (migration D1–D2)

```http
POST /v1/leaf/solve
POST /v1/leaf/render/capture
```

Wrap existing `directional_engine.server` routes under `/v1/leaf/*` so Morpheus `directional_bridge` can flip transport without world/act yet.

### 3.6 Error envelope (all routes)

```json
{
  "ok": false,
  "error_class": "validation|retryable|terminal|dependency",
  "code": "WORLD_VERSION_NOT_FOUND",
  "message": "…",
  "where": { "service": "mapcog-spatial", "route": "/v1/acts/place", "project_token": "mw_…" },
  "run_id": "…"
}
```

---

## 4. MapCog internal refactor slices (confirmable)

| ID | Goal | Land in MapCog repo | Confirm |
|---|---|---|---|
| **M0** | Baseline: leaf server + worldagent chat work locally | existing | `/ping`, build mock world |
| **M1** | Single app entry `mapcog_service.app:app` + `/health` | `mapcog_service/` | uvicorn boots; health 200 |
| **M2** | Bearer auth + correlation headers | `auth.py` | 401 without token |
| **M3a** | `POST /v1/scope/beat` (and `/scope/scene`) draft at tree-node scale | scope routes + from_morpheus_graph (subset) | Re-run same beat_id → new draft; no world_version bump |
| **M3** | `POST /v1/worlds/build` from full approved graph | `from_morpheus_graph.py` + worlds route | Fixture graph → world_version + construct_ref_map; scopes superseded |
| **M4** | Exact `GET /v1/worlds/{token}?v=N` | worlddoc pin | wrong v → 404 |
| **M5** | `POST /v1/acts/place` batch frames; reject cameras | acts route + act_instance | 422 on camera; resolve cast pos |
| **M6** | `POST /v1/acts/camera` + render primary POV/plan | render_world3d + artifacts | stamp JSON + PNG URLs (Morpheus stores) |
| **M7** | Leaf routes under `/v1/leaf/*` | wrap directional_engine | golden room parity |
| **M8** | Dockerfile + Railway config | `Dockerfile`, `railway.toml` | deploy health green |
| **M9** | Artifact strategy: volume and/or presigned upload to Morpheus bucket | `artifacts.py` | worker can fetch PNG without public MapCog |
| **M10** | OpenAPI export + contract tests vs Morpheus fixtures | `tests/test_morpheus_contract.py` | CI green |

**Do not block M1–M7 on:** articulated figures in world3d (capsules OK); full worldloom viewer HTML in prod; MCP.

---

## 5. Morpheus client + job integration (companion slices)

Mirror Track D in redesign §16; wire to this API:

| Morpheus slice | Calls MapCog | Writes |
|---|---|---|
| D1 | `GET /health` | readiness |
| D2 | `/v1/leaf/*` | bridge transport |
| **D2b / Gate A** | `POST /v1/scope/beat` on beat/scene approve | `BeatNode.mapcog_scope_ref`, draft PNGs under `spatial/draft/` |
| D3 / Gate B | `POST /v1/worlds/build` on **full graph** approve | token, version, construct_ref_map; mark scopes superseded |
| D4 | `POST /v1/acts/place` | act_place_ref, resolved place |
| D5 | `POST /v1/acts/camera` | FrameNode stamps + **download/store** act PNGs to project media |
| R3 | worker steps tied to Gate A/B/C | job `spatial.scope_*` / `spatial.world_build` / `spatial.act_*` |

**Worker rule:** MapCog HTTP runs **inside pipeline worker steps**, not gateway request threads. Timeouts: BUILD long (minutes); place/camera batch moderate; leaf short.

**New env (Morpheus):**

```text
MORPHEUSWIRE_MAPCOG_URL=http://mapcog-spatial.railway.internal:8080
MORPHEUSWIRE_MAPCOG_TOKEN=<shared>
MORPHEUSWIRE_SPATIAL_BACKEND=leaf|leaf_http|mapcog
```

**New env (MapCog service):**

```text
PORT=8080
MAPCOG_SERVICE_TOKEN=<shared>
MAPCOG_DATA_DIR=/data
MAPCOG_LLM_PROVIDER=deepseek   # BUILD gap-fill only
MAPCOG_LLM_API_KEY=…
# optional: S3 for artifacts
```

---

## 6. Git + Railway deploy options

### Option A — Separate git repo, second Railway service (recommended)

MapCog stays `houseepoch/T2PV-LLM-Mapper` (this repo).

1. Railway project (same as Morpheus) → **New Service** → Deploy from GitHub repo `T2PV-LLM-Mapper`.  
2. Root Dockerfile in MapCog (M8).  
3. Private networking: Morpheus services set `MORPHEUSWIRE_MAPCOG_URL` to internal DNS.  
4. Deploys decouple: spatial ship without rebuilding Studio.

**Git CLI (operator checklist):**

```bash
# MapCog side — land service code on main
cd /path/to/MapCog.ai
git checkout -b feat/morpheus-railway-service
# … implement M1–M8 …
git add Dockerfile railway.toml mapcog_service docs/MORPHEUS_RAILWAY_SERVICE_PLAN.md
git commit -m "Add MapCog spatial HTTP service for Morpheus Railway deploy"
git push -u origin feat/morpheus-railway-service
# open PR → merge to main → Railway auto-deploy mapcog-spatial

# Morpheus side — client only
cd /path/to/morpheuse-wire
git checkout -b feat/mapcog-client
# pipeline/spatial/* + env docs
git push -u origin feat/mapcog-client
```

### Option B — Submodule / subtree inside morpheuse-wire

```bash
cd morpheuse-wire
git submodule add https://github.com/houseepoch/T2PV-LLM-Mapper.git services/mapcog
# Railway service root directory = services/mapcog
```

Pros: one monorepo PR for contract changes. Cons: submodule pain; MapCog CI still separate ideally.

### Option C — Vendor copy

Copy MapCog into `morpheuse-wire/services/mapcog` without git link. **Not recommended** (divergence from T2PV-LLM-Mapper).

**Recommendation:** **Option A** for production; use **contract fixtures** shared as JSON in both repos (`contracts/morpheus_v1/*.json`) kept in sync by CI path tests.

---

## 7. Dockerfile sketch (MapCog service)

```dockerfile
FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml README.md ./
COPY directional_engine mapcog worldagent worldloom mapcog_service ./
# adjust COPY once mapcog_service exists
RUN pip install --no-cache-dir -e .
ENV PORT=8080 MAPCOG_DATA_DIR=/data
EXPOSE 8080
CMD uvicorn mapcog_service.app:app --host 0.0.0.0 --port ${PORT}
```

**Volume:** mount `/data` for SQLite + renders (Railway volume).

**No Chromium required** if using softgl world3d path only (prefer for slim service). Leaf 3D capture via softgl already in MapCog — avoid puppeteer in this service.

---

## 8. Data flow (end-to-end)

```text
① BEAT/SCENE node approved in Stage 1 tree (Gate A)
        │
        ▼
Worker step spatial.scope_beat
        │  POST /v1/scope/beat  { beat_id, locations[], frames[] }
        ▼
MapCog: small-scale draft construct + optional draft previs
        │
        ▼
Morpheus stores draft on BeatNode; agent may rewrite → re-run ①

② FULL GRAPH approved (Gate B)
        │
        ▼
Worker step spatial.world_build
        │  POST /v1/worlds/build  { full graph.world + locations }
        ▼
MapCog: world_construct @ v=N  (scopes superseded)
        │  construct_ref_map → ProjectNode
        ▼
③ ACTS on pinned world
        │
Worker spatial.place_frames → POST /v1/acts/place
Worker spatial.camera_frames → POST /v1/acts/camera  (render_primary=true)
        │
        ▼
MapCog returns stamps[] + PNG URLs
        │
        ▼
Morpheus: download PNGs → project media storage
          write stamp JSON → FrameNode
          persist act_place_ref
        │
        ▼
Stage 2 / Phase 4–7 (consume stored stamps + optional draft history)
```

---

## 9. Security & SSRF

- World pointers: **token + version only**, no arbitrary URL fetch (WORLDAGENT plan).  
- Artifacts: private network or short-lived signed URLs; not public anonymous.  
- LLM keys for BUILD live **only** on MapCog service.  
- Morpheus never sends full cast appearance essays if not needed for labels (cost/PII).

---

## 10. Success criteria

1. Railway project runs **mapcog-spatial** healthy alongside Morpheus.  
2. **Gate A:** approving one beat launches scoped MapCog; agent rewrite re-runs without `world_version` change.  
3. **Gate B:** full graph BUILD returns `world_version` + `construct_ref_map` covering all location ids; prior scopes marked superseded.  
4. **Acts:** place batch for N frames returns N `act_place_ref`s with zero cameras.  
5. Camera batch returns stamps; Morpheus **persists** POV/plan PNGs under project media (not MapCog-only).  
6. Soft-fail to leaf only when flagged if MapCog down.  
7. OpenAPI + contract fixtures for scope + build + act.

---

## 11. Immediate next actions (ordered)

1. **M1+M2+M8** in MapCog: service skeleton + Docker + health (deploy empty shell).  
2. **M3a**: `/v1/scope/beat` (tree-node launch — agent rewrite loop).  
3. **M3+M4**: full graph BUILD pin.  
4. **Morpheus D1 + D2b**: health client + Gate A hook on beat approve.  
5. **M5+M6**: place + camera + PNG URLs.  
6. **Morpheus D3–D5**: Gate B build + act steps + **store PNGs/stamps**.  
7. **M7**: leaf compat; strip Chromium from Morpheus image (D7).  

---

## 12. Document ownership

| Doc | Repo |
|---|---|
| This plan | MapCog `docs/MORPHEUS_RAILWAY_SERVICE_PLAN.md` |
| **Full data-flow + end-state schema** | Morpheus `docs/REFACTOR_END_STATE_DATA_FLOW_AND_SCHEMA.md` |
| Product spatial sequence | Morpheus `docs/stage1_graph_first_redesign.md` §8 |
| Confirmable D slices | Morpheus redesign §16.3 |
| Worldagent I/O theory | MapCog `docs/WORLDAGENT_EXECUTION_PLAN.md` |

When M1 lands, keep README pointer to this file. Schema field changes must update the Morpheus end-state doc in the same effort.
