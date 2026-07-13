# SpatialLang

Low-RAM web reference implementation for the corrected Mapcog v3.1 symbolic world language — compiler, Grok agent, and camera-visible labeled 3D viewer.

The corrected source design is `Mapcog_v3_1_corrected.mmap`. The previous Unicode-glyph MTL3 draft is superseded by wire revision 0.1.1: one ASCII statement per line, twelve statement prefixes, stable dotted IDs, deterministic PCG rules, canonical round trips, frozen act frames, deltas, queries, and machine-readable `E` repair lines.

## Included

- Formal specification, EBNF grammar, execution profile, and generated 117-code ASCII registry under `spec/`.
- Strict deterministic parser, canonical serializer, compiler, selector resolver, PCG preview, delta/query processing, and Scene IR under `src/`.
- Grok 4.3 generation agent using server-side `XAI_API_KEY`, strict structured output, local validation, and a maximum of two attempts.
- WebGL 2 representative renderer with instancing and one low-memory 2D label canvas.
- Camera-visible labels only: frustum + raycast ownership (ported from MapCog viewer). Each label shows name **and** description.
- Adaptive layout: sparse direct panels with leaders, or numbered dense rail when anchors crowd.
- Semantic mesh registry (entity-owned instances) for pick/inspect and label association.
- Regression and conformance tests under `test/`.

## Run

~~~powershell
npm install
npm test
npm run conformance
npm start
~~~

Open `http://localhost:4173`.

The application reads `.env.txt` server-side. Do not expose or commit secret values. The browser receives only an ephemeral same-origin request token.

## 100% delivery tracking

Phase 0 is active. Machine-readable completion ledger:

| Artifact | Path |
|---|---|
| Conformance matrix | `spec/conformance-matrix.json` |
| Normative decisions | `spec/NORMATIVE_DECISIONS.md` |
| Rule contracts | `spec/rule-contracts.json` |
| Resolution manifest schema | `spec/resolution-manifest.schema.json` |
| Coverage report | `npm run conformance` |
| Known-gap red tests | `npm run test:gaps` |

Default `npm test` stays green. `npm run test:gaps` tracks the sprint-1 gap suite (now green for vis/clr/poses/path/round-trip).

## Current slice

The reference compiler implements all twelve line types, registry inventory, deterministic geometry, **bld() / city() PCG**, **structural L + / | layout**, **K camera shots**, labels, materials, deltas, **real dist/vis/clr**, poses, path anchors, resolution manifests, stable worldHash, staged pipeline, resource planner, runtime degradation/context-loss, **soft PNG storyboards**, **portable bundles** (`POST /api/bundle`), a **five-example agent prompt**, **offline multi-proxy mnemonic tokenizer inventory** (`npm run bench:tokens`), **room/building/city context benches** with stable canonical outputs, **agent adversarial scan** (MCG501 before compile), **server CSP/origin/log-redaction policy**, **two-pass authoring**, and **spatial-cell LRU streaming** helpers.

Ledger-weighted completeness is refreshed with `npm run conformance` (see `spec/conformance-matrix.json` summary). Gate C world-state emission, provenance, tombstone non-reuse, registry freeze (edit-distance), published `spec/PCG_ALGORITHMS.md`, and engine-only spatial queries are implemented. Remaining work is mostly partial→certified (production meshes, deeper language surface, WebGL streamer attach, live vendor tokenizers, release stamp).
