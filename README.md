# SpatialLang

SpatialLang is a compact, deterministic symbolic world language and low-memory web runtime. Natural-language intent is compiled into line-oriented SpatialLang, expanded by deterministic procedural rules, serialized as round-trip world memory, and rendered as an explorable labeled 3D scene.

The project northstar is [`docs/SpatialLang_v3_8.mmap`](docs/SpatialLang_v3_8.mmap). Section 15 of that map is the controlling execution plan and supersedes its historical section 9 roadmap. The implementation contract and current evidence are documented in [`spec/SPATIALLANG_V3_8_IMPLEMENTATION.md`](spec/SPATIALLANG_V3_8_IMPLEMENTATION.md) and the generated [`spec/v38-conformance-matrix.json`](spec/v38-conformance-matrix.json).

## Version model

SpatialLang intentionally separates product/profile evolution from syntax compatibility:

- **Design and execution profile:** `3.8.0`, published.
- **Wire revision:** `0.1.1`, the stable twelve-prefix, one-statement-per-line ASCII syntax.
- **Language major:** `3`.

The v3.8 implementation adds catalog, solver, prompt, scope, renderer, and evidence behavior without needlessly breaking the `0.1.1` wire format. The canonical registry contains 117 catalog entries and 13 assembly rules.

The pre-freeze tokenizer migration also preserves compatibility: old mnemonic spellings remain accepted, are never repurposed, and canonicalize to their target-tokenizer-verified replacements. The complete mapping is in the [v3.8 implementation contract](spec/SPATIALLANG_V3_8_IMPLEMENTATION.md#canonical-mnemonics-and-legacy-input).

## Implemented northstar slice

- Strict parsing and canonical serialization for all twelve statement prefixes: `W P R L C X A K M D Q E`.
- Deterministic Scene IR, Timeline IR, stable world hashes, selectors, two-pass exact-ID authoring, deltas, queries, and bounded three-attempt `E!` repair.
- Registry-owned M0–M9 prompt modules, fixed BUILD/ACTS profiles, generated hash-stamped prompt artifacts, and a staging-only contribution valve.
- Anchor-first 0.25 m interior placement, room arrangements, kitchen work-triangle checks, floor adjacency, wet-wall constraints, named assemblies, disclosures, and hermetic dependencies.
- Vehicle sockets and mobile-room interiors, transform parenting, and seeded mile-scale `stl()` settlements with density-sensitive occupancy, natural street hierarchies, frontage-aware buildings, barren land, vegetation, and infrastructure; legacy `city()` expansion remains frozen for serialized-world and Gate 4 compatibility.
- WebGL 2 representative rendering with exact-scale unit instancing, scene-scale ground/fog/camera fitting, soft directional shadows, adaptive pixel density, cutaway metadata, visible labels, orbit and first-person walk modes, previews/storyboards, and portable bundles.
- Continuous parser, solver, repair-loop, security, and deterministic-regression coverage.

## Northstar gates

The measurements below are recorded artifacts, not estimates:

| Gate | Status | Current evidence |
|---|---|---|
| Gate 1 — Room | Verified | 23 target-model tokens, below the `<150` budget; integer-grid, overlap, clearance, and eager/lazy identity assertions pass. |
| Gate 2 — Building | Verified | 54 target-model tokens, below the `<800` budget; adjacency, wet-wall, disclosure, hermeticity, and lazy-order assertions pass. |
| Gate 3 — Round trip | Verified | Canonical/world-hash identity plus exact-ID and selector-based act references pass. |
| Gate 4 — Headline | **Certified** | 30 SpatialLang tokens versus 3,871 prose tokens for the pinned 40-object fixture: **129.033333×** compression on the real Grok 4.3 tokenizer. |

The current canonical mnemonic inventory is **171/171 single-token** on the same target tokenizer, with zero multi-token canonical codes. Gate 1/2 certificates live under [`evidence/v38/`](evidence/v38/); Gate 4 and mnemonic evidence live under [`generated/bench/`](generated/bench/). Proxy tokenizer runs are useful locally but cannot certify a gate.

The generated matrix reports 18 verified operative requirements and exactly three northstar-deferred horizon requirements:

1. Auto-path interpolation that activates reserved waypoints.
2. Continuous render-displaced terrain heightfields and complete biome palettes; settlements currently emit deterministic relief samples, representative terrain geometry, land-cover zones, and vegetation.
3. The full ten-rung assembly solve including planet and sol.

Weather is not a fourth gap. The northstar permanently rejects a dynamic weather system; sky remains static through `mn=` moon phase and `cld=` cloud coverage.

## Run

```powershell
npm install
npm start
```

Open `http://localhost:4173`.

## Verify

```powershell
# Complete local northstar verification
npm run northstar

# Focused v3.8 tests and generated-evidence integrity
npm run test:v38
npm run conformance

# Inspect the non-certifying local compression harness
npm run bench:gate4
```

Live target-tokenizer capture commands are available as `npm run bench:gate4:xai`, `npm run bench:mnemonics:xai`, and `npm run bench:v38-budgets:xai`. They require the server-side `XAI_API_KEY`; never expose, log, or commit its value. The application likewise keeps credentials server-side and gives the browser only an ephemeral same-origin request token.

Use `npm run conformance:legacy` only when maintaining the older lower-level implementation ledger. `npm run conformance` is the authoritative v3.8 northstar check.

## Key paths

| Purpose | Path |
|---|---|
| Northstar design | `docs/SpatialLang_v3_8.mmap` |
| v3.8 implementation contract | `spec/SPATIALLANG_V3_8_IMPLEMENTATION.md` |
| Wire-language compatibility baseline | `spec/SPATIALLANG_V3_SPEC.md` |
| Grammar | `spec/spatiallang-v3.ebnf` |
| Canonical registry | `spec/spatiallang-core.registry.json` |
| Low-memory profile | `spec/spatiallang-web-lowram.profile.json` |
| Generated v3.8 conformance matrix | `spec/v38-conformance-matrix.json` |
| Generated BUILD/ACTS prompts | `generated/prompts/` |
| Parser, compiler, PCG, and world runtime | `src/` |
| Browser renderer and UI | `public/` |
| Regression and conformance tests | `test/` |
