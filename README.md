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
npm start
~~~

Open `http://localhost:4173`.

The application reads `.env.txt` server-side. Do not expose or commit secret values. The browser receives only an ephemeral same-origin request token.

## Current slice

The reference compiler implements all twelve line types, the complete corrected-map registry inventory, deterministic representative geometry, three bounded PCG previews, stable labels, frozen timeline validation, material overrides, deltas, and basic spatial queries. Production assets, a full building solver, animated path interpolation, binary bundle export, and automated PNG capture remain later milestones.
