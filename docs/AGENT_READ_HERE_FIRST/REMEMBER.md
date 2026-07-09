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
- **Scene construction defaults to text-only bypass.** With
  `MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE` unset, the runtime skips Tier-0
  scene-construction agents, floorplan attachment, engine geometry solves, previs
  renders, and floorplan-conditioned location grids. Directional behavior remains
  the text/cardinal path: authored `camera_facing`/deterministic fallback selects
  the matching semantic direction view and cardinal location image. Set
  `MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE=full` only when intentionally testing or
  using the retained in-process 3D layer.
- Distinct per-sub grids in explicit `full` mode require per-sub floorplans
  (Phase-2 set-designer authors them per scene-(sub)location;
  `_attach_location_floorplans` attaches to subs too).
