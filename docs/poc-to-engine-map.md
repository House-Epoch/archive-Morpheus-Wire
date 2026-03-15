# POC → TS Engine Map

Tracks porting status from two Python research codebases into the TypeScript `context_engine`.

**Sources:**
- `POC` = `/home/nikoles16/Documents/context_engine_poc/product/`
- `RAG` = `/home/nikoles16/Documents/Glyphic_breadcrumb_rag/src/` (includes `enrichment_lab/` refactor)

**Target:** `src/context_engine/` in this repo

---

## 1. PORTED

Capabilities fully translated into TypeScript with equivalent behavior.

| Python Source | TS Target | Description |
|---|---|---|
| `POC/glyph_schema.py` | `glyphs/schema.ts` | `GlyphGraph` class — nodes/edges, XML serialization, zlib+base64 compression, query methods |
| `POC/glyph_prompter.py` | `glyphs/prompter.ts` | Pure symbolic prompt builders using Unicode operators (→ ⊃ ∈ ↔ ◉) — no NL |
| `POC/glyph_library.py` | `glyphs/library.ts` | Standing glyph library (~400+ assignments): COLOR, MATERIAL, COMPOSITION, EMOTION, POSTURE, etc. |
| `POC/glyph_auto_prompter.py` | `glyphs/auto-prompter.ts` | 20+ glyph lookup tables (hair, build, env, time, etc.) → `buildFramePrompt()` |
| `POC/glyph_scene_parser.py` | `extraction/scene-parser.ts` | 5-format script parsing (screenplay, markdown_script, prose, document, lore) → `SceneFrame[]` |
| `POC/glyph_entity_extractor.py` | `extraction/entity-extractor.ts` | Keyword-based field extraction (16+ vocabularies: appearance, location, props, era) — no LLM |
| `POC/glyph_resolve_pipeline.py` | `extraction/resolve-pipeline.ts` | Type scoring (9+ signals) + alias detection + noise filtering between extraction and enrichment |
| `POC/glyph_graph_builder.py` | `enrichment/graph-builder.ts` | Entity relationship graph with co-occurrence/dialogue edges and importance scoring |
| `POC/glyph_entity_enricher.py` | `enrichment/entity-enricher.ts` | 3-stage enrichment: (1) world context via LLM, (2) per-entity structured fields, (3) field→glyph mapping |
| `POC/glyph_composition_engine.py` | `structure/composition-engine.ts` | Infers 10 composition categories (shot, angle, grouping, blocking, etc.) from structural signals |
| `POC/glyph_point_engine.py` | `structure/point-engine.ts` | Hierarchical narrative points: tiers (series/season/episode) + grains (scene/beat/frame), summary bubbling |

---

## 2. PARTIAL

Capabilities present in TS but with scope or behavior gaps vs. Python.

| Python Source | TS Target | What's Missing |
|---|---|---|
| `POC/glyph_dialogue_parser.py` | `extraction/scene-parser.ts` (integrated) | Python's dialogue parser is standalone with its own `classify_emotion()` (7-category keyword lexicon: hostile, tense, fearful, warm, playful, reverent, neutral) and `build_dialogue_edges()`. In TS it is folded into `scene-parser.ts`. Emotion classification exists but the standalone `DialogueLine[]` emission and edge-building is not separately exported — it's only usable as part of full scene parsing. |
| `POC/glyph_enrichment_db.py` | `types.ts` (`PointDB` interface only) | Python has a full SQLite schema (7 tables: sources, world_context, entities, entity_fields, entity_evidence, entity_glyphs, points) with read/write methods. TS defines the `PointDB` interface in types.ts but no concrete implementation — the host app is expected to provide it via Drizzle/Prisma. |
| `RAG/enrichment_lab/auto_prompter.py` | `glyphs/auto-prompter.ts` | RAG has `glyph_auto_prompter_v2.py` with additional glyph tables beyond the v1 POC. TS port is based on v1. Newer glyph assignments from v2 are not yet reflected. |

---

## 3. UNPORTED

Python capabilities with no equivalent in the TS `context_engine`.

| Python Source | TS Target | Description |
|---|---|---|
| `POC/glyph_renderer.py` | — | PNG rendering of glyph definitions as text blocks on image via PIL. Output is a visual prompt artifact (legend printed on PNG) for image gen pipelines. Requires PIL — no TS equivalent implemented. |
| `POC/run_pipeline.py` | — | End-to-end demo orchestrator: parse → extract → resolve → enrich → map → compose → prompt. Entry point for running the full POC. Orchestration logic lives in host-app routes/jobs in the TS project, not in `context_engine/` itself. |
| `RAG/glyph_batch_test_v2.py` + test suite | — | Batch processing harness and stress-test suite (mall scenario, wide inputs, multi-source comparison). TS has no equivalent test fixtures yet — `test/` directory exists at repo root but is empty. |
| `RAG/results/` (precomputed outputs) | — | 5 pre-computed enrichment result sets (entities.json, glyph_chains.json, world_context.json, summary.json per source). Serve as golden-output references. Not yet replicated as TS test fixtures. |

---

## 4. NEW

TS capabilities introduced in the port that have no equivalent in either Python codebase.

| TS File | Description |
|---|---|
| `types.ts` | Canonical TypeScript type definitions for every concept in the pipeline (30+ exported interfaces). Python relied on loose dicts/dataclasses scattered across modules — the TS port centralizes all contracts. |
| `index.ts` | Barrel export file providing a clean `import { ... } from 'context_engine'` public API. Python packages had no unified public API surface. |
| `engine.ts` | `ContextEngine` orchestrator class wrapping the full pipeline as a single injectable unit with `ContextEngineOptions`. Python's orchestration was procedural (`run_pipeline.py` script), not a reusable class. |
| `glyphs/schema.ts` | Uses native Node `zlib` (deflateSync/inflateSync) and regex-based XML parsing with no external dependencies — avoids Python's `xml.etree` and stdlib `zlib` quirks. More portable across runtimes. |
| `enrichment/entity-enricher.ts` | Targets xAI Grok via OpenAI-compatible client (`baseURL: 'https://api.x.ai/v1'`). Python POC also used Grok but the TS port makes this explicit and configurable via `ContextEngineOptions`. |
