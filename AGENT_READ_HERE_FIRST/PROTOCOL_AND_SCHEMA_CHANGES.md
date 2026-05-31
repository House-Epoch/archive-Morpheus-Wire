# Protocol & Schema Changes

> **Priority 0 — Agents read this FIRST.**
>
> Tracks changes to protocols, schemas, external tool behaviors, CLI interfaces,
> and any other dependency that behaves differently from what agents might expect
> based on training data.

---

## 2026-05-31 — Per-run report PDFs now embed thumbnails + a consolidated bundle

### What changed
The worker's per-run report stack gained imagery and a single-file bundle:

1. **Frame Outputs Contact Sheet** — `scripts/generate_full_pipeline_outputs_log_report.py`
   (the `full_pipeline_outputs_log` report the worker emits) is no longer
   text-only. It now embeds a mechanical table — one row per project-run frame:
   **`[frame_id | generated-output thumbnail | exact prompt | input/reference
   image thumbnails]`**. Sourced per frame from `frames/prompts/<id>_image.json`
   (`prompt` + `reference_images`) and `frames/composed/<id>_gen.png` (output).
   Thumbnails are deliberately LOW-resolution JPEGs so a hundreds-of-frames
   project stays a few-MB artifact. New summary keys:
   `frame_contact_sheet_count` / `_with_output` / `_with_inputs`.

2. **Consolidated bundle** — new `scripts/consolidate_project_reports.py` merges a
   completed job's report PDFs (phase audit = *progress*, full pipeline log =
   *operations*) into ONE navigable PDF (generated cover/contents page + one
   pypdf outline bookmark per source). Auto-discovers `<project>/reports/*.pdf`
   (excludes `archive/` + prior bundles) or takes explicit `--inputs`.

3. **Shared thumbnail helpers** — `core/pdf_report.py` now exports
   `make_thumbnail()` + `compose_contact_strip()` (lazy Pillow import). Any new
   image-embedding report should use these to keep embedded pixels low-res.

### What an agent should expect
- New `report_kind` value: **`consolidated_report`** (rows upsert on
  `(project_id, job_key, report_kind)`, so it is its own row in the Reports hub;
  the studio renders unknown kinds generically — no frontend change required).
- New env flag **`MORPHEUSWIRE_CONSOLIDATED_REPORTS`** (default **on**;
  `0/false/no/off` disables), mirroring `MORPHEUSWIRE_FULL_PIPELINE_OUTPUTS_REPORTS`.
- Both report scripts run as isolated worker subprocesses; a render failure
  degrades to a note / skip and never fails the pipeline job.
- `reportlab` is still NOT a project dependency. These reports use **fpdf2 +
  Pillow + pypdf** (all declared). `scripts/generate_frame_prompt_pdf.py` (the
  reportlab one) remains an unwired manual tool that won't run without reportlab.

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
