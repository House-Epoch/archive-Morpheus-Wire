# 0K0DE Activity Log

## 2026-03-03 14:00 — M1: Project Scaffold & API Wrapper
- TypeScript CLI scaffolded with Commander.js
- Grok API wrapper (src/api/grok.ts) with Zod schemas
- dotenv configuration, .env.example
- Verified: npx tsx src/index.ts --help works

## 2026-03-03 15:00 — M2: Script Ingestion & Chunking
- Script parser for .md/.txt/.pdf formats
- Smart chunker with token counting (tiktoken)
- PDF support via pdf-parse
- Verified: All 3 test scripts parsed, chunks respect scene boundaries

## 2026-03-03 16:00 — M3: 7-Phase Trickle-Down Extraction
- Sequential extraction: WorldParams, Locations, Factions, Characters, Props, Narratives, Structure
- Trickle-down context propagation between phases
- Verified: Batman Begins 32 entities, Inter/Knotted 19, Pitch 3

## 2026-03-03 18:00 — M4: Manifest & Budget Packer
- Entity manifest with token tier system
- Priority waterfall packer for context window management
- Verified: Packs correctly at 8K/32K/200K windows, P1 entities never cut

## 2026-03-03 19:00 — M5: Test Suite & LLM Judge
- LLM sanity check pipeline
- Human pass/fail judgment integration
- Verified: All 3 scripts produce accurate World Bible output

## 2026-03-03 20:00 — M6: Story Graph Algorithms
- 8 graph modules: PageRank, betweenness centrality, Louvain communities, temporal presence, scene co-presence, importance composite, graph signals, graph CLI
- Verified: graph command works on all 3 scripts

## 2026-03-03 22:00 — M7: Wash Pipeline
- Script linter, LLM lint verification, dialogue parser, scene normalizer
- Entity roster extraction, CAPS entity tagging
- Outputs: .clean.txt, .tagged.txt, .roster.json, .verification.json
- Verified: wash CLI command operational

## 2026-03-04 00:00 — M8: Audit Pipeline
- 6-dimension type scorer
- 4-signal alias detector with Jaccard scene similarity
- Batch grouper using graph-closeness
- Verified: Splits confirmed/ambiguous/noise/partials. Batman: 32 entities

## 2026-03-04 01:00 — M9: Polish Pipeline
- Batched LLM entity enrichment via Grok
- Type verification, alias confirmation, field extraction, rubric validation
- Verified: Batman 32 entities 13 corrections \.35, Inter/Knotted 19 entities \/usr/bin/bash.94

## 2026-03-04 02:00 — M10: Centralized Patterns
- src/patterns.ts — 8 pattern categories, single source of truth
- Scoring fixes: connection empty-Map, preposition neutral baseline
- Verified: All modules import from patterns.ts, no duplicate regex

## 2026-03-04 06:00 — M11: Local LLM Foundation
- @huggingface/transformers v3.8.1 integration
- local-llm.ts (initModel, localChat, localChatJSON, localClassify)
- model-manager.ts (warmUp, tearDown, cache)
- Verified: Model loads 3.3s, generates 21.9 tok/s, classification works

## 2026-03-04 08:00 — M12: DB Schema Extension
- 4 new tables: entity_profiles, emotion_edges, entity_actions, reference_chains
- Insert/query helpers for all tables
- Verified: All tables created, helpers compile and work

## 2026-03-04 09:00 — M13: Profile Pipeline (Grok API + Wave)
- Switched from local Qwen to Grok 4-1-Fast API
- 50 concurrent requests, wave-based execution
- Wave 1: foundational fields (role, race, age, etc.)
- Wave 2: derived fields (appearance, arcs) enriched by wave 1
- cleanFieldOutput (50-char cap), field-prompts.ts rubric system
- Verified: 32 entities, 337 fields, 128.8s, 382ms/field avg

## 2026-03-04 09:00 — M14: Enrichment Modules
- emotion-tagger.ts (7-label dialogue emotion classification)
- verb-extractor.ts (SVO action triples)
- reference-resolver.ts (LLM pronoun resolution)
- Verified: All 3 modules compile clean, TypeScript strict mode

## 2026-03-04 16:00 — M15: Schema-Driven Entity Template System
- db.ts: entity_registry table, knowledge_state/graph_phase columns, migrateSchema()
- field-prompts.ts: getFieldNames() export
- entity-templates.ts: initEntityTemplates() — pure DB, no LLM, 67ms
- profiler.ts: template-aware skip logic, potential/fuzzy state tracking
- index.ts: template-init wired into profile command + standalone CLI
- Fixed: idempotency counting bug, legacy migration for 26 old API rows
- Verified: 32 entities registered, 337 fields created, idempotent re-run 0 created

## 2026-03-04 20:30 — State File Population
- Project context audit revealed all agent state files EMPTY
- Updated project-instructions.txt with explicit file paths and viewer mappings
- Updated .claude/instructions.md with project anchoring
- Backfilling all agent state files with historical milestone data
