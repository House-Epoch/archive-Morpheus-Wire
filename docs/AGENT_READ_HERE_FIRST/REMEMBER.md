# Remember

> **Priority 0 — Agents read this FIRST.**
>
> Persistent project-level notes every agent should know — lessons, gotchas,
> critical context, and decisions that affect how work is done on this project.

---

- **Sub-location direction views are FIRST-CLASS persisted node state.** Each
  (sub)location carries `direction_variants[facing] -> LocationDirectionVariant`
  (`media_path` = `locations/variants/{id}_{facing}.png`). The frame's location
  reference is resolved by `ReferenceImageCollector._resolve_location`, which PREFERS
  the persisted node pointer over the ephemeral grid-cut. Record cells via
  `mark_location_direction_variant_asset` (never write `direction_variants` ad-hoc).
  Full contract: see `PROTOCOL_AND_SCHEMA_CHANGES.md` (2026-05-30).
- **Native 3D is the required default.** Unset runtime flags resolve to
  `MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE=full`,
  `MORPHEUSWIRE_SPATIAL_BACKEND=native3d`, and required frame spatial
  references. `bypass` and `mock` are explicit degraded/test pins only.
- Phase 2 must author a valid floorplan plus an exact camera and non-zero x/z
  placement for every visible cast and prop. An environment-only frame may have
  zero placements, but still requires its camera. Do not infer geometry from
  prose or synthesize fallback grids when native spatial is required.
- Phase 3 compiles/persists the location construct and exact ActFrame **before**
  prompts. Phase 5 uses the clean native POV as the first spatial reference;
  labeled review and top-plan images are audit-only.
- The engine is packaged under `pipeline/spatial/native3d/`. Do not add MapCog
  HTTP, Node/Chromium, subprocess, or sibling-checkout runtime dependencies.
