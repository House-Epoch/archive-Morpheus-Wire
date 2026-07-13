# SpatialLang 0.1.1 normative decisions

Status: **frozen for wire revision 0.1.1**  
Date: 2026-07-13  
Project: SpatialLang  

These decisions resolve contradictions between `SpatialLang_v3_1_corrected.mmap`, `SPATIALLANG_V3_SPEC.md`, and the current reference implementation. They are normative for SpatialLang until wire revision increments.

## ND-001 — Story operators (`^N` / `vN` / `story=`)

**Decision:** `^N` means **N total above-ground stories**, not “add N stories to a default of 1.”

| Form | Above-ground stories | Basement levels | Shell height (m) |
|---|---:|---:|---:|
| `R bld()` | 1 | 0 | 3 |
| `R bld()^3` | 3 | 0 | 9 |
| `R bld(story=3)` | 3 | 0 | 9 |
| `R bld()^2v1` | 2 | 1 | 9 |
| `R bld(story=2)^3` | **reject** | — | conflict |

Rules:

1. Default above-ground count is **1** when neither `story=` nor `^` appears.
2. `story=N` and `^N` are equivalent total above-ground counts.
3. Combining `story=` with `^` is a hard error (`MCG310`) unless both encode the same integer (then one may be dropped in canonical form as `^N` only).
4. `vN` always means **N basement levels** (below grade), independent of above-ground count.
5. Storey height for the low-RAM profile is **3.0 m** until a profile override is published.
6. Shell height = `(aboveGround + basement) * storeyHeightM`.

**Rationale:** Corrected map UX (“three total stories”); avoids silent double-counting when authors write both `story=` and caret forms.

## ND-002 — Generated IDs vs canonical source

**Decision:** Canonical `.mcg` **preserves** `R` rules and explicit author statements. It **MUST NOT** expand PCG into thousands of `P` lines.

Generated IDs are exposed only through a separate **resolution manifest** (see `spec/resolution-manifest.schema.json`):

- Pass 1: compile → canonical source + resolution manifest + Scene IR.
- Pass 2: author may cite exact generated IDs from the manifest in `A` / `K` / `L` / `Q` lines.
- Recompilation with the same seed/registry/profile MUST keep the same generated IDs when author deltas do not tombstone them.

## ND-003 — Coordinate and rotation ordering

**Decision:**

- Positions: `@x,y,z` in meters, **right-handed, Y-up, −Z forward**.
- Rotations: `r=yaw[,pitch[,roll]]` in **degrees**, applied in order **yaw (Y) → pitch (X) → roll (−Z)** to match the reference renderer.
- Canonical numbers: shortest round-trippable decimal; integers without fraction; no scientific notation.

## ND-004 — Rule parameter contracts

**Decision:** Each rule has a closed parameter set (`spec/rule-contracts.json`). Any unknown named parameter (e.g. `foo=bar`) is a hard error (`MCG310`). Extension keys MUST use the `x-` prefix and are profile-optional; the low-RAM profile rejects unknown `x-` keys unless listed.

Allowed rule modifiers outside the call: `*`, `anchor=`, `dn=`, `seed=`, and listed `x-*` keys.

## ND-005 — Numeric PCG thresholds (v0.1.1 low-RAM)

Published until algorithms are fully specified:

| Threshold | Value | Unit |
|---|---:|---|
| Storey height | 3.0 | m |
| Room module footprint | 4.5 × 4.5 | m |
| Corridor / hall min width | 1.2 | m |
| Door clear width | 0.9 | m |
| Wall thickness (proxy) | 0.15 | m |
| Actor clearance radius (clr) | 0.35 | m |
| Face/vis ray height | 1.55 | m |
| Separation (`\|`) min center distance | 6.0 | m |
| City density spacing base | `5 + sqrt(i+1)*5` | m (preview; city solver may refine) |
| Path default corridor width | 3.0 | m |

## ND-006 — PCG precedence table

Default collision precedence (higher wins):

1. Explicit `P` placements  
2. `anchor=geo` path geometry  
3. Building shells / rooms from `bld()`  
4. `path()` routes with `anchor=rd`  
5. City modules / roads from `city()`  
6. Autofill furniture  

Local `anchor=` on a statement overrides the global table only for that expansion unit.

## ND-007 — Stable PRNG and generated-ID rules

- PRNG: 32-bit mulberry-style seed mix already used in the reference compiler (`seeded` / `hash32`), documented as **SpatialLangPRNG-0.1.1**.
- Seed sources: world `seed`, optional per-rule `seed=`, then deterministic salts: `ruleCode|ruleOrdinal|entityOrdinal`.
- Generated IDs: `bld{n}`, `bld{n}.{room}`, `bld{n}.{room}.{furn}`, `city.{code}{n}`, `path{n}` — ordinals are 1-based in **source rule order**, then module declaration order, then nested child order. Lexicographic sort is used only for **selector ties**, never for primary generation order.

## ND-008 — Tier A / Tier B inventory

**Decision:** Registry inventory is authoritative:

- 117 object codes  
- Tier primitive: 7  
- Tier A: 37  
- Tier B: 73  
- Materials: 6 · Poses: 7 · Relations: 8 · Cameras: 6 · Rules: 3  

Headline counts in design maps that disagree are non-normative.

## ND-009 — Spatial queries

Until full mesh collision lands:

- `dist(a,b)` — Euclidean distance between entity **anchor** positions (ground-projected centers for multi-primitive entities use the entity label anchor).
- `vis(a,b)` — line-of-sight at face height **1.55 m**; opaque occupancy proxies from walls/shells with `opacity >= 0.99` and non-wireframe geometry occlude. Translucent shells (`opacity < 0.99`) do not occlude.
- `clr(a,b)` — straight corridor of width `2 * actorRadius` (default 0.7 m) between anchors at ground; any opaque proxy intersecting the capsule fails.

Query results MUST include structured evidence (`blocker` id when applicable). LLM-authored answers are never accepted.

## ND-010 — Camera macros and review gate #4

`auto` remains a **camera code** in the registry (count includes it). Documented macros: `auto(int)`, `auto(ext)`, `auto(orb)`. Shot primitives are still the five non-auto operations plus auto expansion.

## ND-011 — Silent no-ops forbidden

Any accepted grammar feature MUST either:

1. Change compiled world/timeline/query output, or  
2. Be explicitly rejected, or  
3. Be listed here as **reserved-with-preservation** (currently only `~wp(...)` waypoints: parse + preserve, no motion in 0.1.1).

Unknown rule parameters, unimplemented variants, and fake `vis`/`clr` always-true results are nonconforming.
