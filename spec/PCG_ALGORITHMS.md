# Mapcog 0.1.1 PCG algorithms (published)

Status: **normative for SpatialLang wire 0.1.1**  
Implements MCG-GATE-05 / ND-005 / ND-006 / ND-007.

## PRNG — MapcogPRNG-0.1.1

| Item | Value |
|---|---|
| ID | `MapcogPRNG-0.1.1` |
| Module | `src/pcg/prng.mjs` |
| Stream | Mulberry-style 32-bit → `[0,1)` via `seeded(seed)` |
| Derive | `deriveSeed(parent, ...salts)` = chained FNV-1a style `hash32` |
| Rule | Identical seeds MUST yield identical float sequences across platforms |

## Building solver — `bld()`

Module: `src/pcg/building.mjs` · contract: `spec/rule-contracts.json` → `bld`

1. Resolve story totals per **ND-001** (`^N` / `story=` total above-ground; `vN` basements).
2. Emit shell AABB, per-floor room modules, exterior walls, doors, hallways, stairs.
3. Room-type mix from call parameters (`rm`, `kit`, `liv`, `bath=auto`, …).
4. `*` autofill places furniture with affordances on room anchors.
5. Generated IDs: stable ordinals under rule root (`ruleId` + `stableOrdinal`); independent of JS object key order.

## City solver — `city()`

Module: `src/pcg/city.mjs` · contract: `city`

1. Place houses (`hs`), towers (`sy`), plazas (`pz`) with density (`dn`).
2. Road graph spine between clusters; modules tagged `road` / `plaza`.
3. Child seeds: `deriveSeed(worldSeed, 'city', ordinal, kind)`.

## Path spline — `path()`

1. Parse control points; optional `anchor=rd|geo`.
2. Emit route polyline (`pathPoints`) and path mesh proxy.
3. Geometry is deterministic for the same controls + seed.

## Precedence (default)

1. Explicit `P` / `C` / `X` placements.
2. Structural `L +` adjoin / `L |` separate (see `src/world/structural.mjs`).
3. Rule expansions (`R`) in source order; local `anchor=` overrides placement origin.
4. Deltas (`D`) apply last; tombstones never reuse IDs (**MCG305**).

## Generated ID rules

- Canonical source **preserves** `R` lines (ND-002); expansion lives in resolution manifest only.
- IDs are stable for fixed seed + registry + profile when author deltas do not tombstone them.
- Provenance fields: `origin`, `ruleId`, `stableOrdinal`, `semanticId`.
