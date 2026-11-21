# MapCog service API specification for Morpheus Wire

**Status:** implementable contract (v1)  
**Date:** 2026-07-08  
**Audience:** MapCog refactor agents / Railway deploy  
**Consumer:** Morpheus Wire worker + optional Studio (via Morpheus only)

**Related**

| Doc | Role |
|---|---|
| This file | **Wire contract** — paths, JSON shapes, errors, auth |
| `docs/MORPHEUS_RAILWAY_SERVICE_PLAN.md` | Deploy topology, slices M0–M10 |
| Morpheus `docs/REFACTOR_INDEX.md` | Product philosophy + ship order |
| Morpheus `docs/REFACTOR_END_STATE_DATA_FLOW_AND_SCHEMA.md` | Full pipeline hops H0–H14 |
| Morpheus `docs/REFACTOR_GAPS_AND_ROUTES.md` | Locked soft-fail / storage decisions |

---

## 1. Role boundary

### MapCog **is**

- Spatial **world_construct** builder from Morpheus **graph location/world JSON**
- **Act place** solver (cast/props on construct) per **beat**
- **Camera** resolve + **previs render** (plan + POV PNG) per **frame** (camera of a beat)
- Optional **leaf** room solve (`/v1/leaf/*`) for migration
- Version-pinned world store per `project_token`

### MapCog **is not**

- Narrative author (no story spine, dialogue invent, cast identity media)
- Photoreal frame/video generator (Replicate/fal stay on Morpheus)
- Source of truth for durable act artifacts after Morpheus H9  
  → Morpheus **uploads to cloud**; MapCog responses may include temporary URLs or base64 for Morpheus to **copy**

### Morpheus ontology (caller language)

```text
Scene  = continuous place/time block (Gate A unit)
Beat   = atomic story event (place unit)
Frame  = one camera of a beat (camera + gen unit → act_frame on Morpheus)
```

Legacy Morpheus graphs may still send `beat_id` meaning a **scene**. Accept both:

- Prefer `scene_id` when present  
- If only `beat_id` and payload looks scene-scoped (has nested beats or locations list for a block), treat as **scene scope**

---

## 2. Locked consumer decisions (do not reopen)

| Topic | Morpheus decision | MapCog impact |
|---|---|---|
| Gate B MapCog failure | **Skip spatial** — pipeline continues | Return clear errors; never hang; Morpheus will not hard-block |
| Act artifacts after success | **Cloud only on Morpheus** | Prefer `png_base64` and/or short-lived URLs; Morpheus copies then forgets MapCog paths |
| Gate A | **Auto** on every scene approve | `/v1/scope/scene` must be cheap enough for frequent calls |
| Phase 5 without stamp | FCW-only allowed | Missing stamp is OK for Morpheus; still return good stamps when possible |
| Max cameras per beat | default 1, max 3 | Camera batch size ≤ 3 per beat unless Morpheus sends more (reject > 8 hard) |
| Multi-tenant | hard isolation | All ops scoped by `project_token` |

---

## 3. Transport & auth

### Base

- Protocol: HTTPS (Railway public) or HTTP private mesh  
- Base path: `/v1`  
- Content-Type: `application/json; charset=utf-8`  
- Health (no auth required): `GET /health`

### Auth (all `/v1/*` except `/health`)

```http
Authorization: Bearer <MAPCOG_SERVICE_TOKEN>
```

- Accept **current** token and optional **previous** token during rotation (`MAPCOG_SERVICE_TOKEN_PREV`).  
- 401 if missing/invalid.  
- Never log the raw token.

### Correlation headers (required to accept and echo)

| Header | Required | Echo in response body `meta` |
|---|---|---|
| `X-MorpheusWire-Run-Id` | recommended | yes |
| `X-MorpheusWire-Project-Id` | recommended | yes |
| `X-MorpheusWire-Step-Id` | optional | yes |
| `X-MorpheusWire-Correlation-Id` | optional | yes |

### Timeouts (guidance for Morpheus client)

| Endpoint class | Suggested client timeout |
|---|---|
| `/health` | 5s |
| `/v1/scope/*` | 60–120s |
| `/v1/worlds/build` | 300–900s |
| `/v1/acts/place` | 120–300s |
| `/v1/acts/camera` | 180–600s (includes render) |
| `/v1/leaf/*` | 30–60s |

---

## 4. Common envelopes

### Success

```json
{
  "ok": true,
  "meta": {
    "run_id": "…",
    "project_id": "…",
    "step_id": "…",
    "service": "mapcog-spatial",
    "version": "<git-sha or semver>"
  }
}
```

Endpoint-specific fields sibling to `ok` / `meta`.

### Error

```json
{
  "ok": false,
  "error_class": "validation|retryable|terminal|dependency",
  "code": "MACHINE_CODE",
  "message": "human readable",
  "where": {
    "service": "mapcog-spatial",
    "route": "/v1/acts/place",
    "project_token": "mw_…"
  },
  "details": {},
  "meta": { "run_id": "…", "project_id": "…", "step_id": "…" }
}
```

### Standard codes

| code | class | When |
|---|---|---|
| `UNAUTHORIZED` | terminal | bad/missing bearer |
| `VALIDATION_ERROR` | validation | schema / business rule (e.g. camera in place) |
| `CAMERA_IN_PLACE_FORM` | validation | place payload contains camera |
| `WORLD_VERSION_NOT_FOUND` | validation | `?v=` or body version missing |
| `PROJECT_TOKEN_MISMATCH` | validation | token path vs body |
| `CROSS_TENANT_FORBIDDEN` | terminal | attempted access other token |
| `BUILD_FAILED` | terminal or retryable | world build failed |
| `PLACE_FAILED` | retryable/terminal | place resolve failed |
| `RENDER_FAILED` | retryable/terminal | PNG render failed |
| `BUDGET_EXCEEDED` | terminal | too many frames/cameras in one call |
| `INTERNAL_ERROR` | terminal | unexpected |

HTTP status: 400 validation, 401 auth, 404 not found, 409 conflict, 422 semantic validation, 429 rate limit, 500/503 dependency/internal.

---

## 5. Endpoints

### 5.0 Health

```http
GET /health
```

```json
{
  "status": "ok",
  "service": "mapcog-spatial",
  "version": "…"
}
```

Railway healthcheck path: `/health`.

---

### 5.1 Scope draft — Gate A (scene or beat)

Called when Morpheus **approves a scene** (auto). Cheap rewrite loop; **must not** set or bump project `world_version` pin semantics for Morpheus (return `status: "draft"` only).

#### Scene scope (preferred)

```http
POST /v1/scope/scene
```

**Request**

```json
{
  "project_token": "mw_<morpheus_project_id>",
  "run_id": "uuid-or-ulid",
  "scene_id": "beat_001",
  "mode": "draft",
  "world_slice": {
    "era": "string",
    "culture": "string",
    "architecture_style": "string",
    "technology_level": "string",
    "principles": "string",
    "style_tags": ["string"]
  },
  "locations": [
    {
      "id": "loc_teahouse",
      "label": "Tea House",
      "kind_hint": "building|room|exterior|unknown",
      "parent_id": null,
      "description": "string",
      "atmosphere": "string",
      "floorplan_seed": null,
      "sublocations": [
        {
          "id": "loc_teahouse_room",
          "label": "Tea Room",
          "kind_hint": "room",
          "description": "string"
        }
      ]
    }
  ],
  "beats": [
    {
      "beat_id": "b_f001",
      "ordinal": 1,
      "kind_hint": "establish|character|dialogue|action|reaction|weight|transition",
      "line": "Mei sets the lantern on the table.",
      "event": "optional longer",
      "location_id": "loc_teahouse_room",
      "cast": [
        {
          "id": "cast_mei",
          "name": "Mei",
          "posture": "standing",
          "facing_intent": "south",
          "anchor_hint": "table",
          "role": "subject"
        }
      ],
      "props": [
        { "id": "prop_lantern", "name": "Lantern", "anchor_hint": "table" }
      ],
      "has_dialogue": false,
      "cam_direction_hint": "north|south|east|west|above|low|null"
    }
  ],
  "frames": [
    {
      "frame_id": "scene_001__f001",
      "beat_id": "b_f001",
      "rank": 1,
      "shot_kind_hint": "medium|wide|close_up|null"
    }
  ],
  "options": {
    "render_draft": true,
    "include_cameras": "optional_draft",
    "max_frames": 24
  }
}
```

**Notes**

- `frames` may be omitted → MapCog creates **one default camera per beat**.  
- `include_cameras`: `none` | `optional_draft` — draft cams only, not final stamps.  
- Reject if `locations` empty.  
- Reject if total frames > `options.max_frames` (default 24) with `BUDGET_EXCEEDED`.

**Response**

```json
{
  "ok": true,
  "meta": {},
  "project_token": "mw_…",
  "scope_ref": "scope/mw_…/beat_001/draft-12",
  "scene_id": "beat_001",
  "status": "draft",
  "beats": [
    {
      "beat_id": "b_f001",
      "draft_place": {
        "cast": {
          "cast_mei": {
            "world_pos": { "x": 0, "y": 0, "z": 0 },
            "world_facing": 180,
            "posture": "standing"
          }
        },
        "props": {}
      }
    }
  ],
  "frames": [
    {
      "frame_id": "scene_001__f001",
      "beat_id": "b_f001",
      "draft_stamp": {
        "camera_facing": "south",
        "camera": { "fov": 50 },
        "cast": {},
        "props": {}
      },
      "previs": {
        "plan_png_base64": "…optional…",
        "pov_png_base64": "…optional…",
        "plan_png_url": "…optional short-lived…",
        "pov_png_url": "…optional short-lived…"
      }
    }
  ]
}
```

#### Beat scope (optional alias)

```http
POST /v1/scope/beat
```

Same body with `beat_id` required and single-beat `beats` array (or inline fields). Prefer scene route for Morpheus Gate A.

---

### 5.2 World BUILD — Gate B

```http
POST /v1/worlds/build
```

**Only after full graph approve.** Creates/updates locked construct and returns **pin**.

**Request**

```json
{
  "project_token": "mw_<morpheus_project_id>",
  "run_id": "…",
  "graph": {
    "world": {
      "era": "string",
      "culture": "string",
      "technology_level": "string",
      "world_description": "string",
      "visuals": "string",
      "architecture_style": "string",
      "principles": "string",
      "clothing_norms": "string",
      "biome": "string",
      "climate": "string",
      "color_palette": "string",
      "lighting_style": "string"
    },
    "locations": [
      {
        "id": "loc_teahouse",
        "label": "Tea House",
        "kind_hint": "building|room|exterior|unknown",
        "parent_id": null,
        "description": "string",
        "atmosphere": "string",
        "floorplan_seed": {
          "grid_width": 6,
          "grid_depth": 8,
          "walls": {},
          "objects": []
        },
        "sublocations": [
          {
            "id": "loc_teahouse_room",
            "label": "Tea Room",
            "kind_hint": "room",
            "description": "string",
            "parent_id": "loc_teahouse"
          }
        ]
      }
    ],
    "style_tags": ["period", "intimate"],
    "visual_direction": {
      "media_style": "live_clear",
      "style_prefix": "string"
    }
  },
  "options": {
    "scope": "auto|room_only|beat_locations_only",
    "rep_rounds": 2,
    "provider": "deepseek|mock|…",
    "force_rebuild": false,
    "supersede_scopes": true
  }
}
```

**Rules**

- Build geometry **from** `graph.locations` (+ world rules). Do not invent unrelated cities.  
- Every location **and sublocation** `id` MUST appear in `construct_ref_map` or list under `unmapped_location_ids` with reason.  
- Prefer mapping: `loc_*` → `node://…` or internal room id string.  
- `force_rebuild: false` may return existing latest version if inputs hash match (optional).  
- On failure return `BUILD_FAILED` — Morpheus will **skip spatial** and continue.

**Response**

```json
{
  "ok": true,
  "meta": {},
  "project_token": "mw_…",
  "world_version": 3,
  "world_url": "worlds/mw_…?v=3",
  "input_hash": "optional-sha256",
  "construct_ref_map": {
    "loc_teahouse": "node://bld_teahouse",
    "loc_teahouse_room": "room_tea"
  },
  "unmapped_location_ids": [],
  "catalog_summary": {
    "node_count": 12,
    "room_ids": ["room_tea"]
  },
  "previs": {
    "plan_png_base64": "…",
    "view3d_png_base64": "…",
    "plan_png_url": "…",
    "view3d_png_url": "…"
  }
}
```

#### Get pinned world

```http
GET /v1/worlds/{project_token}?v={N}
```

- Exact version or **404** `WORLD_VERSION_NOT_FOUND` (no silent floor to older).  
- Body: canonical world JSON (existing MapCog worldgraph serialization).

```http
GET /v1/worlds/{project_token}
```

- Optional: latest version metadata only, or 400 if `v` required (prefer require `v` for acts).

---

### 5.3 Acts place — per beat (no cameras)

```http
POST /v1/acts/place
```

**Request**

```json
{
  "project_token": "mw_…",
  "world_version": 3,
  "run_id": "…",
  "beats": [
    {
      "beat_id": "b_f001",
      "marker": "b_f001",
      "location_id": "loc_teahouse_room",
      "event": "Mei sets the lantern on the table.",
      "kind_hint": "action",
      "cast": [
        {
          "id": "cast_mei",
          "name": "Mei",
          "posture": "standing",
          "facing_intent": "south",
          "anchor_hint": "table",
          "role": "subject"
        }
      ],
      "props": [
        { "id": "prop_lantern", "name": "Lantern", "anchor_hint": "table", "attach": null }
      ]
    }
  ],
  "options": {
    "resolve": true,
    "reject_cameras": true
  }
}
```

**Hard validation**

- If any item has `kind: "camera"` or body contains `cameras` / `camera` fields → **422** `CAMERA_IN_PLACE_FORM`.  
- `world_version` must exist for token.  
- `location_id` should resolve via construct_ref_map or be a known room id.

**Response**

```json
{
  "ok": true,
  "meta": {},
  "project_token": "mw_…",
  "world_version": 3,
  "results": [
    {
      "beat_id": "b_f001",
      "act_place_ref": "acts/mw_…/v3/place/b_f001.json",
      "resolved": {
        "cast": {
          "cast_mei": {
            "world_pos": { "x": 0, "y": 0, "z": 1000 },
            "world_facing": 180,
            "posture": "standing"
          }
        },
        "props": {
          "prop_lantern": {
            "world_pos": { "x": 0, "y": 800, "z": 1000 },
            "holder_cast_id": null
          }
        }
      },
      "validation": { "problems": [] }
    }
  ]
}
```

`act_place_ref` is MapCog-side id; Morpheus stores it on the beat/frame linkage for camera calls.

---

### 5.4 Acts camera + render — per frame

```http
POST /v1/acts/camera
```

**Request**

```json
{
  "project_token": "mw_…",
  "world_version": 3,
  "run_id": "…",
  "frames": [
    {
      "frame_id": "scene_001__f001",
      "beat_id": "b_f001",
      "act_place_ref": "acts/mw_…/v3/place/b_f001.json",
      "rank": 1,
      "beat_intent": "optional",
      "kind_hint": "action",
      "speaker_cast_id": null,
      "neighbor_frame_ids": ["scene_001__f000", "scene_001__f002"],
      "cameras": [
        {
          "id": "cam_a",
          "rank": 1,
          "shot_kind": "medium",
          "look": "cast_mei",
          "eye_hint": "door",
          "fov": 40,
          "cam_direction_hint": "south"
        }
      ]
    }
  ],
  "options": {
    "render_primary": true,
    "render_plan": true,
    "labels": true,
    "max_cameras_per_frame": 3
  }
}
```

**Rules**

- If `cameras` empty → synthesize one default camera from place + `cam_direction_hint`.  
- `max_cameras_per_frame` default 3; reject more with `BUDGET_EXCEEDED`.  
- Must not add cast/prop ids not present in place resolve.  
- Primary take = lowest `rank` (1).

**Response (stamp-ready for Morpheus `act_frame.json`)**

```json
{
  "ok": true,
  "meta": {},
  "project_token": "mw_…",
  "world_version": 3,
  "stamps": [
    {
      "frame_id": "scene_001__f001",
      "beat_id": "b_f001",
      "mapcog_world_version": 3,
      "act_place_ref": "acts/mw_…/v3/place/b_f001.json",
      "camera_take_id": "cam_a",
      "rank": 1,
      "camera_facing": "south",
      "camera": {
        "eye_uu": { "x": 0, "y": 1600, "z": -2000 },
        "look_uu": { "x": 0, "y": 1400, "z": 1000 },
        "fov": 40
      },
      "cast": {
        "cast_mei": {
          "world_pos": { "x": 0, "y": 0, "z": 1000 },
          "world_facing": 180,
          "posture": "standing",
          "screen": {
            "position": "frame_center",
            "depth": "midground",
            "body_facing": "body_facing_camera"
          }
        }
      },
      "props": {},
      "previs": {
        "pov_png_base64": "iVBOR…",
        "plan_png_base64": "iVBOR…",
        "labels_json": { "items": [] },
        "pov_png_url": null,
        "plan_png_url": null
      },
      "provenance": "spatial:mapcog:place+cam"
    }
  ]
}
```

**Artifact delivery preference (for Morpheus cloud-only storage)**

1. **Preferred:** `pov_png_base64` / `plan_png_base64` (Morpheus uploads to its cloud, discards).  
2. **Allowed:** short-lived HTTPS URLs (≤15 min) Morpheus downloads then stores.  
3. **Not sufficient alone:** MapCog-local file paths Morpheus cannot fetch.

---

### 5.5 Leaf compatibility (migration D1–D2)

```http
POST /v1/leaf/solve
POST /v1/leaf/validate
POST /v1/leaf/render/capture
POST /v1/leaf/location
```

Bodies match existing `directional_engine.server` SceneIn / EnvIn:

```json
{
  "env": {},
  "entities": [],
  "camera": {},
  "opts": null,
  "return_base64": true
}
```

Wrap existing engine; no world pin required.

---

## 6. What Morpheus will store after each call

| Call | Morpheus stores |
|---|---|
| scope | draft keys optional; `scope_ref` on scene; **not** world_version |
| build | `world_token`, `world_version`, `construct_ref_map` on project/graph |
| place | `act_place_ref` per beat |
| camera | **cloud** `act_frame.json` + POV/plan keys on Frame; denormalize `camera_facing` |

MapCog may keep SQLite copies for rebuild; **not** Morpheus SoT after copy.

### Suggested Morpheus `act_frame.json` shape (consumer)

MapCog does not write this file; Morpheus composes it from stamp + graph:

```json
{
  "schema": "morpheus.act_frame.v1",
  "frame_id": "…",
  "beat_id": "…",
  "scene_id": "…",
  "mapcog_world_version": 3,
  "act_place_ref": "…",
  "stamp": { "...": "from /v1/acts/camera stamps[] entry without huge base64" },
  "previs_keys": {
    "pov": "storage-key…",
    "plan": "storage-key…"
  },
  "prompt_refs": {
    "cast_ref_keys": [],
    "location_ref_keys": [],
    "shot_description": ""
  }
}
```

Strip base64 from stored stamp; keep numeric geometry.

---

## 7. Multi-tenant & security

1. Every read/write path includes `project_token`.  
2. Reject path/body token mismatch.  
3. No directory escape; no `../` in artifact ids.  
4. No arbitrary URL fetch of foreign worlds (SSRF): only token+version.  
5. Rate-limit expensive routes per token (optional, recommended).  
6. LLM keys for BUILD stay **only** on MapCog service env.

---

## 8. Package layout (MapCog refactor target)

```text
mapcog_service/
  app.py                 # FastAPI app factory
  auth.py                # bearer + dual token
  envelopes.py
  routes/
    health.py
    scope.py             # /v1/scope/scene, /v1/scope/beat
    worlds.py            # /v1/worlds/build, GET
    acts.py              # /v1/acts/place, /v1/acts/camera
    leaf.py              # /v1/leaf/*
  adapters/
    from_morpheus_graph.py
    from_morpheus_acts.py
    to_morpheus_stamp.py
  storage/
    worlds.py            # existing sqlite/worldgraph
    artifacts.py         # temp PNG encode base64
```

Reuse: `directional_engine`, `worldgraph`, `act_instance`, `render_world3d`, worldagent build internals.

---

## 9. Implement slices (MapCog-side)

| ID | Deliverable | Confirm |
|---|---|---|
| **M1** | App + `/health` + uvicorn entry | health 200 |
| **M2** | Bearer + dual token + correlation echo | 401 without token |
| **M3a** | `/v1/scope/scene` draft | re-run same scene_id → new draft; no world_version required |
| **M3** | `/v1/worlds/build` + construct_ref_map | all loc+subloc mapped or listed unmapped |
| **M4** | `GET /v1/worlds/{token}?v=N` exact | wrong v → 404 |
| **M5** | `/v1/acts/place` | 422 on cameras; resolved cast pos |
| **M6** | `/v1/acts/camera` + base64 PNG | stamp JSON + previs base64 |
| **M7** | `/v1/leaf/*` | parity with old leaf server |
| **M8** | Dockerfile + Railway | deploy health |
| **M9** | Artifact base64 path reliable | Morpheus can upload without MapCog disk |
| **M10** | Contract fixtures (from Morpheus `contracts/morpheus_spatial_v1/` when present) | CI green |

---

## 10. Minimal OpenAPI path list

```text
GET  /health
POST /v1/scope/scene
POST /v1/scope/beat
POST /v1/worlds/build
GET  /v1/worlds/{project_token}
GET  /v1/worlds/{project_token}?v={n}
POST /v1/acts/place
POST /v1/acts/camera
POST /v1/leaf/solve
POST /v1/leaf/validate
POST /v1/leaf/render/capture
POST /v1/leaf/location
```

---

## 11. Example end-to-end (Morpheus worker)

```text
1. Scene approved
   → POST /v1/scope/scene  { scene_id, locations, beats, frames? }
   → store draft thumbs optional

2. Full graph approved
   → POST /v1/worlds/build { graph.world, graph.locations }
   → save world_version + construct_ref_map on project

3. For each beat:
   → POST /v1/acts/place { beats: [one or batch] }

4. For each frame (camera):
   → POST /v1/acts/camera { frames: [...] }
   → upload previs base64 to Morpheus cloud
   → write act_frame.json key on FrameNode

5. Phase 5:
   → download act_frame + refs from Morpheus cloud (MapCog may be offline)
```

---

## 12. Out of scope for MapCog v1

- Photoreal image gen  
- Story/dialogue authoring  
- Durable multi-year archive for Morpheus (Morpheus cloud owns that)  
- Puppeteer/Chromium if softgl suffices  
- Breaking changes to leaf dict without `/v1/leaf` versioning  

---

## 13. Agent one-liner

> Implement `mapcog_service` FastAPI per `docs/MAPCOG_MORPHEUS_API_SPEC.md`: auth, scope draft, world build pin, place-without-cameras, camera+base64 previs stamps, leaf wrap, tenant isolation. Morpheus is the only durable store for act PNGs after copy.
