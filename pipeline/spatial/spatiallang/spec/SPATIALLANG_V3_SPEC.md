# SpatialLang v3.8 Symbolic World Language

> **Wire-language compatibility baseline.** This document specifies the stable
> `0.1.1` ASCII wire envelope. The published v3.8 implementation profile,
> canonical mnemonic migration, current gate evidence, and deliberate horizon
> are controlled by [`SPATIALLANG_V3_8_IMPLEMENTATION.md`](SPATIALLANG_V3_8_IMPLEMENTATION.md).
> Legacy mnemonic examples below remain accepted input, but canonical output
> uses the v3.8 replacements documented there.

Status: Compatibility baseline for published profile `3.8.0`  
Wire revision: 0.1.1  
Source design: `docs/SpatialLang_v3_8.mmap`  
Normative grammar: `spatiallang-v3.ebnf`  
Normative registry: `spatiallang-core.registry.json`  
Default web profile: `spatiallang-web-lowram.profile.json`

This document turns the SpatialLang v3.8 mind map into an implementable contract. The corrected map is a breaking replacement for the earlier Unicode-glyph MTL3 draft. A conforming 0.1.1 authoring tool emits the line-oriented ASCII language specified here; it does not mix the two syntaxes.

The words **MUST**, **MUST NOT**, **SHOULD**, **SHOULD NOT**, and **MAY** are normative.

## 1. Purpose and scope

SpatialLang is a compact, deterministic interchange language between natural-language planning and a procedural 3D engine:

~~~text
natural-language brief
        |
        v
LLM + cached grammar + registry + worked examples
        |
        v
SpatialLang source (.mcg)
        |
        v
strict parser -> validator -> PCG expansion -> canonical Scene IR
        |                                      |
        v                                      v
canonical SpatialLang                         low-RAM web renderer
        |                                      |
        v                                      v
deltas / acts / queries              HTML world + labeled previews
~~~

The language describes spatial intent, explicit placements, deterministic rules, cast, frozen act frames, cameras, material overrides, deltas, and spatial queries. It is not a scripting language and cannot introduce executable code, shaders, arbitrary URLs, or filesystem paths.

## 2. Conformance components

A release has four independently testable components:

1. **Language processor** — UTF-8 decoder, parser, validator, canonical serializer, delta processor, and error-line encoder.
2. **Registry** — immutable ASCII codes, semantic IDs, affordances, material codes, pose codes, camera codes, and PCG rule contracts.
3. **Compiler** — deterministic expansion to provider-neutral Scene IR and Timeline IR.
4. **Execution profile** — concrete algorithms, resource limits, asset bindings, security policy, and degradation order.

A source document conforms only if the processor accepts every line, resolves every code and exact reference, applies deterministic selector rules, satisfies registry affordances, and remains within the selected profile budgets.

## 3. Source and lexical rules

### 3.1 Encoding

- Source MUST be UTF-8 and normalize to Unicode NFC.
- A decoder MAY accept one leading UTF-8 BOM; canonical source MUST omit it.
- NUL, unpaired surrogates, Unicode noncharacters, bidirectional controls, and unescaped C0 controls are errors.
- Grammar tokens and registry codes are ASCII. Non-ASCII text is allowed only inside a quoted string.
- Line endings MAY be LF or CRLF. Canonical source uses LF.

### 3.2 Lines and comments

- One statement occupies one physical line.
- Horizontal whitespace separates tokens and has no semantic value outside strings.
- `#` starts a comment outside a string. Comments end at the physical line end.
- Blank and comment-only lines are allowed but canonical serialization removes them.
- An `A` line MAY contain multiple same-time cast clauses separated by `;`; this is the only multi-clause source line.

### 3.3 Codes and identifiers

- Object, material, rule, pose, relation, and camera codes are lowercase ASCII mnemonics.
- Object codes match `[a-z][a-z0-9]{1,2}` and are two or three characters.
- Codes are case-sensitive and immutable after publication.
- New meanings receive new codes. Published codes are never repurposed.
- Two-character codes SHOULD be reserved for frequent core concepts; three-character codes SHOULD be used for less frequent props and dressing.
- Entity IDs are stable dotted paths such as `city.b3.h2.kit.ch1`. An edit MUST NOT silently renumber an existing ID.
- Key-cast names are bare lowercase identifiers. They MUST NOT collide with entity IDs.
- Extra IDs are `Xt1`, `Xt2`, and so on. Their counter is global to the world and never restarts.

The registry position disambiguates intentional code reuse. For example, object code `wd` means window after `P`, while material code `wd` means wood after `M` or `mt=`.

## 4. Document structure

The first executable line MUST be exactly one `W` statement. Subsequent statements use one of twelve uppercase prefixes:

| Prefix | Name | Direction | Meaning |
|---|---|---|---|
| `W` | World | author to engine | Seed, units, scope, and static sky. |
| `P` | Place | author to engine | Explicit entity placement. |
| `R` | Rule | author to engine | Deterministic PCG rule activation. |
| `L` | Link | author to engine | Spatial or actor relation. |
| `C` | Cast | author to engine | Named, full-fidelity person. |
| `X` | Extras | author to engine | Low-weight anonymous people. |
| `A` | Act | author to engine | Frozen cast tableau at a timestamp. |
| `K` | Camera | author to engine | Shot at a timestamp. |
| `M` | Material | author to engine | Material/finish override. |
| `D` | Delta | author to engine | Mutation of a previously materialized world. |
| `Q` | Query | author to engine | Spatial calculation request. |
| `E!` / `E?` | Error | engine to author | Hard repair diagnostic / non-blocking warning. Legacy `E` is accepted as hard. |

An engine MUST reject an `E!`, `E?`, or legacy `E` line in executable authoring input. An authoring agent MAY consume these lines as repair feedback.

## 5. World and placement statements

### 5.1 World header

~~~mcg
W seed=4471 u=m tod=dusk scope=region mn=4 cld=2
~~~

`seed` is a nonnegative safe integer, `u` is `m`, and `tod` is one of `dawn`, `day`, `dusk`, or `night`. Optional `scope=` is a lowercase scope identifier. Static sky uses `mn=0..7` for moon phase and `cld=0..9` for cloud coverage. The same canonical source, registry, profile, and seed MUST produce the same canonical result.

### 5.2 Explicit placement

~~~mcg
P ch c1 @4,0,2 r=90
P bx cratebase @0,0,0 s=4,2,1 mt=mt label="equipment base"
P tr grove @10,0,-5 n=6
~~~

`P` takes an object code, a stable entity ID, and zero or more modifiers:

| Modifier | Meaning |
|---|---|
| `@x,y,z` | Right-handed position; +Y is up and -Z is camera-forward. |
| `@path` | Position by exact entity reference or selector. |
| `r=yaw` | Yaw in degrees. |
| `r=yaw,pitch,roll` | Full rotation in degrees. |
| `s=w,d,h` | Width, depth, and height override. All values are positive. |
| `s!=w,d,h` | Intentional out-of-sanity-range size; the dimensions are preserved with explicit author intent. |
| `n=count` | Deterministic multiplicity. |
| `v=name` | Variant within the same semantic class. |
| `mt=code` | Material override. |
| `dn=0..9` | Density hint. |
| `anchor=name` | Local PCG precedence override. |
| `label="text"` | Human-readable visible label. |
| `*` | Apply the registered deterministic auto-fill behavior. |
| `~(@... @...)` | Spline control points where supported. |

Every materialized entity MUST have a visible label. If `label=` is omitted, the compiler derives a deterministic label from, in order: cast name, explicit entity ID, registry semantic name. A derived label is part of Scene IR but not inserted into canonical source unless explicitly requested.

## 6. Rules and structural operators

An assembly code is any lowercase two- or three-letter code. A call MAY carry an instance ID after the call/story suffix and before external modifiers:

~~~mcg
R stl(pop=200) tn1
~~~

The corrected registry defines three v0.1.1 built-ins. Legacy `city()` and `path()` remain accepted despite their longer names:

~~~mcg
R bld(rm=6,bath=auto,story=2,apt=no) *
R city(hs=24,sy=3,pz=1,dn=6,seed=9912)
R path(rd~sp1 anchor=rd)
~~~

- `bld()` generates a shared building, rooms, shell, connectors, and optional furnishing.
- `city()` distributes declared modules and creates a deterministic road network.
- `path()` creates a precedence-aware route or channel.

`^N` adds N stories above and `vN` adds N stories below. The source form preserves a rule plus seed; canonical serialization MUST NOT replace a rule with thousands of generated `P` lines.

Structural relations use:

- `L a + b` — adjoin and share a boundary where the active solver permits it.
- `L a | b` — force separation with no automatic portal or hallway.
- `~(...)` — a spline or path.
- `.` — a hierarchy separator, not a string character inside one path segment.

The profile defines a default precedence table. `anchor=` overrides it locally. Expansion MUST use a stable PRNG, stable traversal order, and stable tiebreakers.

`L a dep=b` declares an explicit hermetic-solve dependency from `a` to `b`.

## 7. Addressing and selectors

An exact reference names one stable entity or person. A selector ends its final segment with `*`, for example `kit.ch*`.

Selectors exist because PCG children do not have concrete IDs until rule expansion. They resolve only after world generation:

1. Filter candidates by the selector path and semantic code.
2. If the selector is used by a person, choose the candidate nearest that person.
3. Otherwise choose the candidate nearest the containing scope origin.
4. Break equal-distance ties by the lexicographically lowest canonical ID.

The result MUST be invariant for the same source, registry, profile, and seed. An unresolved selector is an error; an engine MUST NOT invent a target.

The normal authoring pipeline is two-pass:

1. Author world/rules/cast.
2. Engine returns canonical serialization with generated stable IDs.
3. Author emits acts and cameras using exact IDs.

A one-pass document MAY use selectors under the deterministic rules above.

## 8. Cast, extras, acts, and cameras

### 8.1 Cast and extras

~~~mcg
C beth @kit pose=idle label="Beth"
C mark @kit.cn1 pose=lean
X 5 @pz1
D pro Xt3=carla
~~~

- `C` creates named key cast with a camera-focusable, full-fidelity skeleton binding.
- The cast identifier is also the default visible person name.
- `X` creates low-weight representative people named `XtN` from the global extras counter.
- `D pro` promotes one extra to key cast without changing the entity's spatial identity.

Every person MUST have a resolved name label in Scene IR. The web renderer MUST draw that name over the person's body/head projection. It MUST NOT place the name only in a side panel or require selection to reveal it.

### 8.2 Frozen act frames

~~~mcg
A @t=0 beth sit=kit.ch1 face=mark ; mark pose=lean on=kit.cn1
~~~

Each `A` line is a frozen tableau. In wire revision 0.1.1, nothing moves between frames. Pose and relation syntax uses `key=value` consistently. The engine validates the target affordance: for example, `sit=` requires `SIT` and `grb=` requires `HOLD`.

The reserved `~wp(@x,y,z)` form is parsed and preserved but has no motion effect in 0.1.1. A future profile may interpolate paths without changing the source grammar.

### 8.3 Cameras

~~~mcg
K @t=0 close(beth)
K orbit(hs2,a=15) @t=4.5
K cut(hs2,story=1) @t=4.5
K auto(int) @t=0
~~~

The six shot operations are `wide`, `close`, `low`, `high`, `orbit`, and `cut`. `cut(target,story=N)` emits a concrete dollhouse shot and cutaway visibility metadata for the selected story: ceiling, roof, and occluding near walls are hidden. `auto(int)`, `auto(ext)`, and `auto(orb)` are deterministic macros for key-room interiors, key-building exteriors, and landmark orbitals. Angles are numeric.

Multiple `K` lines at one timestamp produce multiple shots of the same frozen tableau.

## 9. Relations, poses, materials, and affordances

The six actor relations are `face`, `on`, `sit`, `lay`, `knl`, and `grb`. Structural `+` and `|` compile to separate spatial relation IDs.

The seven pose operations are `sit`, `run`, `walk`, `lean`, `idle`, `gst(n)`, and `cbt(n)`. Targeted `sit=`, `lay=`, and `knl=` derive the pose; redundant `pose=sit` plus `sit=` is accepted but canonicalizes to `sit=` only. A pose code and relation code may share spelling because grammar position disambiguates them.

The six v0.1.1 materials are:

| Code | Material |
|---|---|
| `wd` | wood |
| `mt` | metal |
| `gl` | glass |
| `br` | brick |
| `cc` | concrete |
| `fb` | fabric |

~~~mcg
M kit.cn1 wd
~~~

Every registry object declares zero or more affordances from `SIT`, `LAY`, `SURF`, `HOLD`, `CONT`, `PORTAL`, `ANCHOR`, and `LIT`. Relations and rule auto-fill MUST be validated against these tags.

## 10. Deltas, queries, and repair errors

### 10.1 Deltas

~~~mcg
D mov c1 @5,0,2
D del Xt2
D add P ch c2 @6,0,2
D add C carla @c2
D add X 3 @c2
D pro Xt3=carla
~~~

A delta targets a stable existing ID. `mov` sets position, `del` tombstones an entity without permitting ID reuse, `add` carries exactly one complete `P`, `C`, or `X` payload, and `pro` promotes an extra. Legacy `D add ch c2 ...` is accepted and canonicalizes to `D add P ch c2 ...`. Deltas are applied in source order and canonical serialization preserves their order.

### 10.2 Queries

~~~mcg
Q dist(beth,dr1)
Q vis(beth,mark)
Q clr(beth,dr1)
~~~

`dist` returns metric distance, `vis` returns profile-defined line-of-sight, and `clr` returns path-clearance information. Spatial truth is computed from compiled geometry; an LLM answer is never accepted as the query result.

### 10.3 Error lines

~~~mcg
E! P:c9 unknown-mesh sugg=ch
E? P:c10 size-warning msg=outside-sanity-range
~~~

`E!` is a hard error requiring repair; `E?` is a warning and the world remains buildable. Legacy `E` parses as hard and canonicalizes to `E!`. An error line contains a source site, stable error code, and machine-readable fields. Error text is auxiliary. A repair loop MAY send the original brief plus the bounded `E!` line to an authoring model. It MUST still reparse and revalidate the returned source locally, and it MUST cap attempts.

## 11. Registry contract

`spatiallang-core.registry.json` is normative. Its enumerated tables override approximate counts in the design map. The current draft contains:

- 12 statement prefixes.
- 117 object codes: 7 primitives, 37 Tier A codes, and 73 Tier B codes.
- 6 material codes.
- 6 actor-relation codes plus 2 structural relations.
- 7 pose codes.
- 5 registry-backed direct camera codes, the `cut` surface operation, and the `auto` macro.
- 3 PCG rules.

The design map labels Tier A as 36 and Tier B as approximately 60, but enumerates 37 and 73 respectively. This specification resolves that contradiction by making the actual enumerated code list authoritative. Published counts MUST be generated from the registry rather than copied into independent prose.

A registry resolver MUST reject duplicate object codes, duplicate semantic IDs, invalid mnemonic lengths, and collisions within the same grammar namespace. Cross-namespace reuse is allowed only when grammar position is unambiguous and documented.

Registry entries include a preview binding. A production profile MAY replace representative geometry with a pinned asset, but it MUST preserve semantic ID, stable entity ID, dimensions within declared tolerances, affordances, and labels.

## 12. Canonical serialization and round trip

Canonical source:

1. Uses UTF-8 NFC, LF, and no BOM.
2. Removes comments, blank lines, and trailing whitespace.
3. Uses one ASCII space between tokens.
4. Uses the shortest round-trippable decimal form and writes negative zero as zero.
5. Writes the `W` line first with fields ordered `seed`, `u`, `tod`, `scope`, `mn`, `cld`, omitting absent optional fields.
6. Sorts base rules by canonical rule ID, placements by entity ID, cast by name, links by subject/relation/target, materials by target, acts and cameras by timestamp then canonical text, and queries by canonical text.
7. Preserves `X` allocation order and `D` mutation order.
8. Preserves rules as rules plus seeds rather than expanded placements.

Parsing canonical output and serializing it again MUST be byte-idempotent. Source to world to canonical source to world MUST preserve all author-controlled semantics. Profile-generated geometry is represented by its rule, seed, and stable generated IDs rather than raw mesh data.

## 13. Compile and render pipeline

A conforming compiler performs these stages in order:

1. Decode, normalize, strip comments, and enforce source byte/line limits.
2. Parse every line mechanically according to `spatiallang-v3.ebnf`.
3. Resolve registry, material, pose, camera, relation, and rule codes.
4. Validate unique IDs, cast-name collisions, numeric ranges, and affordances.
5. Allocate the global extras counter.
6. Expand PCG rules with stable seeds, traversal, and IDs.
7. Resolve exact references and then selectors.
8. Apply base relations, materials, and deltas.
9. Compile frozen act frames and camera shots.
10. Execute spatial queries against compiled spatial data.
11. Produce canonical SpatialLang, Scene IR, Timeline IR, query results, labels, diagnostics, and a resource plan.
12. Reject the output before browser allocation if any hard profile budget is exceeded.

The browser receives precompiled IR. It MUST NOT retain a source AST, rerun PCG, or invoke an LLM during ordinary rendering.

### 13.1 Label pipeline

Scene IR contains one label record per materialized entity:

~~~json
{"id":"beth","text":"Beth","kind":"person","position":[2,2.05,-1]}
~~~

- The compiler MUST deduplicate multi-part geometry into one entity label.
- Person label positions MUST be above the head or centered over the upper body.
- Other object labels MUST be placed above their representative bounds.
- The low-RAM web renderer SHOULD draw labels into one transparent 2D canvas overlay rather than create one DOM element per object.
- Labels MUST update on camera orbit, zoom, resize, and scene load.
- Labels behind the camera or outside the viewport MUST not be drawn.
- When labels collide, person names have first priority, key targets second, and other objects stable-ID order third. A renderer MAY reduce opacity or offset non-person labels, but MUST NOT suppress person names.
- Label drawing MUST not create a per-frame allocation proportional to scene size.

## 14. Mandatory low-RAM web profile

The default profile is ahead-of-time compiled, same-origin, CSP-restricted WebGL 2 with a static fallback. Its hard limits are defined by `spatiallang-web-lowram.profile.json` and include source, AST, expanded entity, heap, GPU, triangle, draw-call, actor, output, and transfer budgets.

The renderer MUST:

- Instance identical geometry and materials.
- Merge static geometry by spatial cell and material when profitable.
- Use representative primitives until a pinned asset is available.
- Cap device pixel ratio and texture dimensions.
- Pause when hidden and handle WebGL context loss without duplicating resources.
- Dispose buffers, textures, object URLs, listeners, and caches on eviction.
- Use one label canvas and reuse projection vectors and text-measure caches.
- Apply the profile degradation order deterministically.
- Never remove person labels, explicit labels, relationship endpoints, doors, stairs, or key camera targets as a degradation step.

If a scene cannot fit after permitted degradation, compilation fails. Silent unbounded allocation is nonconforming.

## 15. Outputs and security

The host execution request chooses one or more outputs without adding a thirteenth source prefix:

- Explorable same-origin HTML 3D world.
- PNG previews of key rooms, buildings, landmarks, and requested cameras.
- One rendered frame per act timestamp and camera shot.
- Canonical `.mcg`, Scene IR, Timeline IR, query results, manifest, hashes, and diagnostics.

All ordinary asset paths come from the pinned registry/profile manifest. Source cannot introduce scripts, shaders, external network origins, or arbitrary paths. API keys remain server-side. Logs contain trace IDs, semantic IDs, stable entity IDs, error codes, sizes, and key names, never secret values.

## 16. Error classes

| Range | Class |
|---|---|
| `MCG1xx` | Decode, lexical, and syntax errors. |
| `MCG2xx` | Unknown statement, object, material, pose, relation, camera, or rule code. |
| `MCG3xx` | Duplicate IDs, unresolved references/selectors, affordance failures, and invalid deltas. |
| `MCG4xx` | Determinism, expansion, and profile-budget failures. |
| `MCG5xx` | Bundle, asset, hash, and security-policy failures. |

Every rejection includes a human message and SHOULD include one bounded `E!` repair line.

## 17. Required conformance tests

A processor and web slice are not conforming until tests cover:

1. All twelve statement prefixes and comment/whitespace behavior.
2. Every registry code and namespace collision rule.
3. Invalid mnemonic case/length and unknown codes.
4. Duplicate IDs, cast/entity collisions, global extras allocation, promotion, and tombstones.
5. Exact references, selector resolution, nearest/tiebreak behavior, and unresolved selectors.
6. Same source/seed byte-equivalent canonical source and Scene IR.
7. Canonical parse/serialize idempotence.
8. Rule preservation instead of expansion into canonical `P` lines.
9. Affordance acceptance and rejection for all actor relations.
10. Frozen act frames, multiple cameras per frame, and reserved waypoint preservation.
11. Delta ordering and query results computed from geometry.
12. One visible label per entity and one over-person name per person.
13. Label collision priority and no per-label DOM-node growth.
14. Hard limits at, below, and one unit above each budget.
15. Instancing, hidden-page pause, context-loss recovery, and resource disposal.
16. CSP, same-origin fetch, malformed assets, manifest hashes, and no secret values in logs.

## 18. Historical pre-publication review gates

The following list records the checks that originally guarded the `0.1.1`
draft. Live status is now generated in `v38-conformance-matrix.json`; this
historical list does not downgrade the published `3.8.0` profile or certify a
gate on its own.

Before 0.1.1 is frozen:

1. Tokenizer-test every mnemonic against each target model. Character length alone is not a token-cost claim.
2. Benchmark the stated room/building/city context targets with real canonical outputs.
3. Confirm default dimensions and affordance assignments with representative scenes.
4. Decide whether the `auto` camera macro belongs in the camera count or is documented only as a macro.
5. Publish exact PCG algorithms, stable PRNG, default precedence table, and generated-ID rules.
6. Freeze the registry only after collision, edit-distance, and category reviews.

The v3.8 implementation closes the tokenizer, context-budget, deterministic-PCG,
and registry publication checks with recorded evidence. Exact current results
and the three beyond-Gate-4 deferrals are maintained in the generated v3.8
matrix and the implementation contract, not in this historical checklist.
