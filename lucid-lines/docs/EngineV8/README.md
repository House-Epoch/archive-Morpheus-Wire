# EngineV8 — Formal Specification

## Overview

EngineV8 is the graph-centric processing core of the VYIO multi-agent orchestration platform. It replaces the current flat-entity pipeline with an architecture where the **semantic graph is the canonical data store**. Every downstream operation — image prompt generation, chronograph mapping, validation, and thread intensity scoring — reads from and writes back to the graph.

## Motivation

The current pipeline has three structural problems:

1. **Graph is disposable.** Entity extraction builds a co-occurrence graph, but the graph is discarded after initial processing. Downstream stages re-derive relationships from flat DB rows.
2. **Entities are flat rows.** Characters, locations, and props live as independent database records with no first-class relationship model. Edge metadata (tension, narrative context) is lost.
3. **No graph traversal for prompts.** Image prompt composition queries `pointEntityPresence` and entity tables independently, missing the relational context that makes prompts coherent (who is in conflict, what objects are possessed, which locations contain which props).

EngineV8 fixes all three by making the graph persistent, queryable, and the single source of truth for all downstream consumers.

## Data Flow

```
Script (raw text)
  |
  v
Entity Extraction (Opus)
  |  Extracts characters, locations, props with full field coverage
  v
Graph Build
  |  Creates graphNodes + graphEdges in SQLite via Drizzle ORM
  v
Graph Walk (Opus refinement)
  |  Batches ~20 edges per call, refines edgeType, narrativeContext, tensionScore
  v
Validation (Haiku)
  |  Three-tier: structural, field coverage, LLM correction on failures
  v
Thread Intensity Scoring
  |  Computes per-point tension from graph edge data
  v
Image Prompts + Chronograph
     Reads graph for scene composition; maps tension to timeline
```

## Pipeline Stages

| Stage | Model | Input | Output | Spec |
|-------|-------|-------|--------|------|
| Entity Extraction | claude-opus-4-6 | Raw script text | Entities with full fields | (existing) |
| Graph Build | deterministic | Entities + co-occurrence data | `graphNodes` + `graphEdges` | [01-graph-schema](01-graph-schema.md) |
| Graph Walk | claude-opus-4-6 | Edge batches + node metadata + RAG | Refined edges with context | [02-graph-walker](02-graph-walker.md) |
| Prompt Extraction | deterministic + template | Graph subgraph per point | Structured image prompts | [03-prompt-extraction](03-prompt-extraction.md) |
| Chronograph Tension | deterministic | Graph edges + point data | Enriched thread data points | [04-chronograph-tension](04-chronograph-tension.md) |
| Validation | claude-haiku-3.5 (failures only) | Entities + graph data | Corrections JSON | [05-validation-layer](05-validation-layer.md) |
| Test Suite | claude-opus-4-6 | Full graph dump | Pass/fail report per entity | [06-test-suite](06-test-suite.md) |
| Breadcrumb RAG | deterministic | Script text + entity positions | Compressed context windows | [07-breadcrumb-rag](07-breadcrumb-rag.md) |

## Technology Stack

- **Database:** better-sqlite3 (per-project SQLite file)
- **ORM:** Drizzle ORM (TypeScript schema, type-safe queries)
- **LLM Calls:** Claude API via Anthropic SDK
  - Opus (claude-opus-4-6) — extraction, graph walk, test evaluation
  - Haiku (claude-haiku-3.5) — validation corrections only
- **Runtime:** Node.js, invoked from the VYIO Electron app

## Design Principles

1. **Graph-first.** If data exists in the graph, read it from the graph. Never re-derive what the graph already stores.
2. **Batch LLM calls.** Group edges/entities to minimize API round-trips. Target ~20 edges per Opus call.
3. **Fail narrow.** Validation escalates to LLM only on structural failures. Most data passes through without an LLM call.
4. **Breadcrumb context everywhere.** Every LLM call receives compressed RAG windows from the source script, grounding responses in textual evidence.
5. **Idempotent stages.** Re-running any stage with the same input produces the same graph state. Graph Walk upserts edges, Validation patches fields.

## File Index

| File | Contents |
|------|----------|
| [01-graph-schema.md](01-graph-schema.md) | `graphNodes` and `graphEdges` table definitions, Drizzle schema |
| [02-graph-walker.md](02-graph-walker.md) | Opus-powered edge refinement process |
| [03-prompt-extraction.md](03-prompt-extraction.md) | Graph-to-image-prompt composition |
| [04-chronograph-tension.md](04-chronograph-tension.md) | Thread intensity formula and enriched data points |
| [05-validation-layer.md](05-validation-layer.md) | Three-tier validation pipeline |
| [06-test-suite.md](06-test-suite.md) | LLM-evaluated test methodology |
| [07-breadcrumb-rag.md](07-breadcrumb-rag.md) | Context extraction and compression for RAG |
