SPATIAL SCHEMA SEMANTICS

- `coverage`: checklist of every approved location, scene-critical prop, and visible cast spawn represented.
- `logic_checks`: checks against the registry, canonical world, scale, affordances, walkability, and placement.
- `locations_3d`: one compiled location handoff per approved graph location.
- `locations_3d[].location_id`: exact approved location or sublocation ID, used once.
- `locations_3d[].build_source`: valid SpatialLang BUILD source; W first, then allowed R/P/L/M/C/X lines only.
- `locations_3d[].map`: operational map summary aligned to compiled build source.
- `map.structures`: real structures with registered kinds and usable spatial relationships.
- `map.navigable_areas`: places cast can actually occupy or traverse.
- `prop_placements`: every scene-critical prop's graph ID and its real entity path.
- `prop_placements[].prop_id`: exact `prop_*` ID, never a catalog code or human name.
- `prop_placements[].entity_path`: compiled entity path that exists in the build.
- `camera_anchors`: stable framing targets that exist in the build.
- `camera_anchors[].name`, `entity_path`: readable anchor label plus valid spatial target.
- `assumptions`, `missing_dependencies`: disclose only unresolved build choices or absent registry facts.

Healthy output compiles, contains every required prop/cast spawn, respects physical affordances, and never invents catalog codes.
