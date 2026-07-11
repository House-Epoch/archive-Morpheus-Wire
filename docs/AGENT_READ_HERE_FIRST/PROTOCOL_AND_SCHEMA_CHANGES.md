# Protocol & Schema Changes

> **Priority 0 — Agents read this FIRST.**
>
> Tracks changes to protocols, schemas, external tool behaviors, CLI interfaces,
> and any other dependency that behaves differently from what agents might expect
> based on training data.

---

## 2026-07-10 — Agent outputs are named, schema-validated contracts

### Current contract

- `agent_prompts/contracts.json` registers every output-producing prompt file
  and inline structured agent, including lifecycle and schema source.
- `generate_json` validates the Draft 2020-12 schema before provider contact,
  attaches the named JSON-only contract, and validates the parsed object against
  the same schema before returning it.
- Plain-text agents use the strict `{text: string}` wrapper internally.
- Phase-2 seats have explicit `phase2_*` schema names. The Stage-1 graph healer
  now emits direct JSON Schema output instead of text containing recoverable JSON.
- The conditional Phase-1 weak-provider skeleton DSL remains the sole declared
  raw-output exception and retains its deterministic marker gate.

Details and the change checklist are authoritative in
`docs/Architecture/AGENT_OUTPUT_CONTRACTS.md`.

### Windows checkpoint publication

Phase-2 checkpoints now live in the compact `creative_output/p2cp/` layout with
bounded hashed components and Win32 extended-length paths. Short unique temp
names plus full-source recreation on `FileNotFoundError` cover both MAX_PATH and
genuine temp-loss cases. The former 268-character atomic source path can no
longer recur under the same project root.

Gateway proxy requests treat Starlette `ClientDisconnect` as an expected
informational client outcome (HTTP 499) before runtime startup or lease renewal;
browser navigation cancellation must not emit an ASGI exception trace.

---

## 2026-07-10 — Native 3D is the authoritative spatial product path

### Current contract

- Unset flags resolve to scene construction `full`, backend `native3d`, and
  required spatial references. `bypass` and `mock` are explicit degraded/test
  choices only.
- The engine runs in-process from `pipeline/spatial/native3d/`; remote MapCog,
  Node/Chromium sidecars, subprocess launchers, and sibling repository imports
  are disabled.
- Phase 2 authors a valid floorplan, exact camera intent, and x/z coordinates
  for every visible cast and prop. Native-required mode does not invent missing
  geometry from prose.
- Phase 3 compiles content-addressed location constructs and exact per-frame
  ActFrame v2 records before prompt materialization, then fails closed if any
  prompt lacks valid grounding/previs or a camera facing disagrees.
- Phase 4 location images retain construct/hash lineage. Phase 5 validates or
  rehydrates the ActFrame lineage and attaches the clean native POV first.
  Review-label and top-plan plates remain audit-only.
- Public graph coordinates are `morpheus_world_v1`: meters, +X east, +Y up,
  +Z north. The packaged kernel's private +Z-south convention is converted only
  at its boundary.

Schemas, pipeline ordering, failure policy, artifact roles, benchmark
invariants, and verification commands are authoritative in
`docs/Architecture/NATIVE_3D_ENGINE.md`.

---

## 2026-07-06 — Scene construction defaulted to text-only directional bypass (historical; superseded 2026-07-10)

> This section records the former policy. It is not the active runtime
> contract; use the 2026-07-10 native contract above.

### What changed
`MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE` now defaults to `bypass` again. The
shipping path is text/cardinal directional behavior: no Tier-0 scene-construction
agents, no floorplan attachment, no engine geometry solve, no previs/blocking
render, and no floorplan-conditioned location grid unless `full` is explicitly
selected.

### Current contract
- Default / unset mode: `bypass`.
- Explicit 3D opt-in: set `MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE=full`.
- In bypass mode, `build_engine_inputs()` and `apply_frame_geometry()` return
  `None`; parser floorplan attachment is skipped; location prompts use semantic
  cardinal view descriptions instead of floorplan conditioning.
- The directional system is still active as a text/dict route: normalized
  `camera_facing` plus the deterministic parse-time fallback selects the matching
  cardinal view/image.

### Files
- `pipeline/graph/directional.py` — canonical mode default and helper.
- `pipeline/graph/directional_bridge.py` — engine entry points gated by bypass.
- `pipeline/graph/parser/core.py` — floorplan attachment skipped in bypass.
- `pipeline/handlers/location_grid.py` — floorplan conditioning skipped in bypass.
- `tests/test_scene_construction_bypass.py` — mode contract.

---

## 2026-07-02 — Project observer share links (view-only project sharing)

### What it is
A project owner can mint a **view-only share link** (`/?share=<token>`) from the
Home screen's manage-mode Share button. Anyone with the link — no account, no
whitelist — opens the project in **observer mode**: the full workspace renders
(outline, script, cast, timeline, media, live WS updates) but every mutation is
blocked server-side.

### Schema
New table `public.morpheuswire_project_share_links`
(`supabase/migrations/20260702090000_project_share_links.sql`):
`id uuid PK`, `project_id → user_projects(id) on delete cascade`,
`owner_user_id → auth.users`, `token_hash text unique` (SHA-256 — the visible
token is returned exactly once at create and never stored), `status
('active'|'revoked')`, `view_count`, `last_viewed_at`, `expires_at` (nullable),
`revoked_at`, `created_at`. RLS: owner select only; the gateway does all
reads/writes with the service-role key. The table is also swept by project
cascade-delete and the orphan cleanup (`web/routes/gateway_bridge_projects.py`).

### Endpoints
- Owner (bearer): `POST/GET /bridge/projects/{id}/share-links`,
  `DELETE /bridge/projects/{id}/share-links/{link_id}` (revoke) —
  `web/routes/gateway_share_links.py`.
- Public (token is the capability, per-IP rate-limited like diagnostic links):
  `GET /share/projects/{token}` (metadata), `POST /share/projects/{token}/select`
  (rehydrate + spawn runtime; mirrors owner select minus last-opened bookkeeping).

### Observer credential (how read-only is enforced)
A validated share token rides on requests as `X-Share-Token` header or
`share_token` query param (media `<img>`/WS URLs). The runtime proxies
(`web/proxy.py`, `web/ws.py`) and the media signed-URL routes
(`web/routes/gateway_bridge_media.py`) accept it via the optional
`resolve_share_access` context dep (`web/routes/gateway_share_links.py`):
GET/HEAD/OPTIONS only (403 otherwise), forwards the OWNER's identity headers to
the sidecar plus `X-Morpheuswire-Observer: 1`, never claims/renews write leases.
Pure helpers live in `web/project_share_links.py` (`mwview_` token prefix).

### Frontend
`/?share=<token>` boots `ObserverView` (`apps/morpheus-studio/src/components/ObserverView.tsx`)
before any auth gating; `setApiShareToken` in `services/api.ts` threads the
token through fetch/media/WS; store gains a non-persisted `isObserver` flag that
hides chat composers, checkpoint actions, timeline tools, uploads, and export.
Share modal: `components/ProjectShareModal.tsx`.

---

## 2026-05-30 — Sub-location DIRECTION VARIANTS (canonical, persisted, first-class)

### What it is
A `(sub)location`'s four cardinal directional views (`north | east | west | south`)
are now FIRST-CLASS, PERSISTED node state — `LocationDirectionVariant` records stored
on `LocationNode.direction_variants` / `SubLocationNode.direction_variants`
(`dict[facing -> LocationDirectionVariant]`). This mirrors the proven
`CastNode.state_variants` / `PropNode.state_variants` pointing pattern.

Each record's `media_path` is the canonical dissected cell
`locations/variants/{(sub)location_id}_{facing}.png` (via
`media.paths.location_variant_path`). It is the SAME image the directional 2x2 grid
tagger cuts — but recorded ON THE NODE so it is durable (survives the
asset unlink-after-sync) and addressable, instead of an ephemeral on-disk crop that
the resolver has to re-cut on demand.

### The full pointing contract (5 tiers — identical to cast/prop)
1. **STORE** — `node.direction_variants[facing] = LocationDirectionVariant(parent_node_id, state_tag=facing, media_path, image_path)` (`pipeline/graph/schema_support.py:LocationDirectionVariant`; field on `schema.py` LocationNode + SubLocationNode).
2. **CANONICAL PATH** — `media.paths.location_variant_path(location_id, facing)` (normalized via `safe_state_tag`). Single source of truth shared by writer + readers.
3. **POINT (per frame)** — `ReferenceImageCollector._resolve_location()` resolves the frame's `camera_facing` (directional-engine solve, else authored), then **prefers** `node.direction_variants[facing].media_path` over the ephemeral grid-cut lookup; records `CP_CARDINAL_LOCATION` with `note="persisted direction_variant"`. Falls through to the grid-cut chain when absent.
4. **PERSIST** — `pipeline.graph.runtime_state.mark_location_direction_variant_asset(graph, location_id, direction)` stamps the pointer. Called in Phase-4 (`pipeline/phases/phase_4_references.py::_build_directional_location_variants`) right after `extract_directional_location_variants` cuts the grid; the graph is then saved.
5. **SURFACE** — `web/workspace_entities.py::_build_location_directional_cells` prefers `direction_variants[facing].media_path` and marks the cell `available` when a record exists (so cloud/cold-pod cells stay visible). The studio Locations tab renders the dissected cells ALONE.

### How to use (for agents/devs)
- To get a frame's location reference image: it is resolved automatically by
  `_resolve_location` — do NOT hand-pick a path. The canonical tag is
  `location_variant_path((sub)location_id, facing)`.
- To (re)record a cardinal cell after generating/cutting it: call
  `mark_location_direction_variant_asset(graph, location_id, direction)` then save the
  graph. Never write `node.direction_variants` ad-hoc — go through the mark helper so
  the path stays canonical.
- ADDITIVE + FAIL-SAFE: graphs without `direction_variants` resolve exactly as before
  (deterministic grid-cut → default cardinal → grid composite → primary fallback).

### Upstream dependency (the distinct grids that feed this)
Distinct per-sub-location grids require per-sub floorplans. The Phase-2 set-designer
authors a floorplan per scene keyed to the scene's `location_id` (the sub); the
aggregation in `phase2_node_rep.py` now keys `floorplan_by_location` off the
set-designer payload's `location_id` (not the often-empty `scene.location`), and
`parser/core.py::_attach_location_floorplans` attaches floorplans to SUB-location
nodes too. Without those, sub-locations have no geometry and their grids/cells
collapse to the parent room.

### Files
- `pipeline/graph/schema_support.py` — `LocationDirectionVariant`
- `pipeline/graph/schema.py` — `direction_variants` on LocationNode + SubLocationNode
- `pipeline/graph/runtime_state.py` — `mark_location_direction_variant_asset`
- `pipeline/phases/phase_4_references.py` — persist after cut
- `pipeline/graph/reference_collector.py::_resolve_location` — prefer persisted pointer
- `web/workspace_entities.py` — surface persisted cells
- `media/paths.py::location_variant_path` — canonical tag (since commit 226039f)

---

## 2026-05-30 — Per-frame camera_facing is now FLOOR-GUARANTEED (no directional drops)

### What changed
`FrameNode.camera_facing` is now **never empty** at the parse boundary. Previously
the parser set it via `normalize_camera_facing(cam)` (parser/core.py), which returns
`""` for a missing/unrecognized `cam:` marker. An empty `camera_facing` is exactly
what made a frame **drop**: `ReferenceImageCollector._resolve_location` had no cardinal
to select and fell back to the root grid composite instead of the targeted
sub-location direction cell. Mechanical audit (37 real graphs) showed only the two
directional-engine trace projects achieved per-frame direction; legacy/non-engine
frames carried `camera_facing=''` and dropped.

### The fix (3 levels — additive, fail-safe)
1. **Deterministic floor (the no-drops guarantee).** New
   `pipeline/graph/directional.py::resolve_camera_facing(value, fallback_index)` —
   wraps `normalize_camera_facing` and, when nothing is authored, returns a stable
   horizontal cardinal (`north→east→south→west`) chosen by the frame's sequence
   index. Mirrors `phase2_node_rep._normalize_cam_direction`'s index fallback. The
   parser (`parser/core.py`, the single `camera_facing` birthplace) now calls this
   with `frame_counter - 1`. Every frame therefore resolves a real direction cell.
2. **Engine still wins.** When a frame carries `scene_intent`, the directional bridge
   (`directional_bridge.py`) overwrites `camera_facing` with its deterministic solve.
   The floor is only the value for frames the engine can't solve. UNCHANGED ordering.
3. **Prompt reinforcement.** `agent_prompts/manifest_hermetic_frame.md` Final
   Self-Check now requires (a) sublocation selection when subs exist, and (b) room-intent
   authoring per frame (so the engine solves the camera instead of using the floor).

### Observability
The parse-time contact record (`record_contact("camera_facing", …)`) now tags
`source="deterministic_fallback"` (vs `"llm"`) when the floor supplied the value — so
frames that *would have dropped* stay visible in the continuity ledger.

### Deliberately NOT done (decision for the maintainer)
`camera_facing` / `location_id` were **not** made hard-required Pydantic fields. That
would break the build-then-solve ordering (the bridge populates `camera_facing` in
Phase 4, after FrameNode construction in Phase 3) and would reject legacy graphs that
legitimately load with empty facings. The equivalent guarantee now lives at the parse
boundary (the safe process-gate location). Add a stricter post-solve assertion only if
a hard fail is wanted.

### Files
- `pipeline/graph/directional.py::resolve_camera_facing` — the deterministic floor
- `pipeline/graph/parser/core.py` — calls it at the camera_facing birthplace + tags obs
- `agent_prompts/manifest_hermetic_frame.md` — Final Self-Check reinforcement
- `tests/test_directional_engine.py` — `test_resolve_camera_facing_never_empty_falls_back_by_index`, `test_parser_backfills_camera_facing_when_marker_omits_cam`
