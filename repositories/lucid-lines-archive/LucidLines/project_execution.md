# Lucid Lines AI - Development Execution Guide

## Document Purpose

This document serves as the comprehensive build specification for the Lucid Lines AI development team. It contains all architectural decisions, component specifications, data flows, and implementation directives required to construct the platform. All team members should reference this document as the authoritative source for system design.

---

## Table of Contents

1. [Product Overview](#1-product-overview)
2. [System Architecture](#2-system-architecture)
3. [Context Engine (Core System)](#3-context-engine-core-system)
4. [Data Layer](#4-data-layer)
5. [Backend Components](#5-backend-components)
6. [Frontend Components](#6-frontend-components)
7. [AI Pipeline Specifications](#7-ai-pipeline-specifications)
8. [Integration Patterns](#8-integration-patterns)
9. [File Structure](#9-file-structure)
10. [Build Sequence](#10-build-sequence)
11. [Technical Requirements](#11-technical-requirements)

---

## 1. Product Overview

### 1.1 What We're Building

Lucid Lines AI is an AI-powered narrative development and visual pre-production platform. Users develop stories from initial concept through to storyboard-ready visual scripts, with AI assistance at every stage.

### 1.2 Core Value Propositions

| Feature | Description |
|---------|-------------|
| Unified Narrative Tracking | Track all story threads across series/season/episode/beat levels in one visual interface |
| Intelligent Context | The system understands story relationships and delivers relevant context to all operations |
| Adaptive Story Evolution | Changes propagate logically through interconnected story elements |
| Visual Pre-Production | Generate storyboards directly from scripts with AI-powered frame composition |
| LLM-Assisted Writing | Write with full story context, maintaining coherence across complex narratives |

### 1.3 User Entry Points

Users enter the system via one of two paths:

**Path A: Pitch Ingestion**
```
User provides story pitch → World Bible generated → Narrative Outline created → Ready for development
```

**Path B: Script Ingestion**
```
User uploads existing script → Script parsed → World Bible extracted → Narrative Outline created → Ready for development
```

---

## 2. System Architecture

### 2.1 High-Level Architecture

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                              LUCID LINES AI                                  │
├──────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ENTRY LAYER                                                                 │
│  ┌─────────────────┐         ┌─────────────────┐                            │
│  │  Pitch Input    │         │ Script Upload   │                            │
│  │  (pitch.tsx)    │         │ (ingestion.tsx) │                            │
│  └────────┬────────┘         └────────┬────────┘                            │
│           │                           │                                      │
│           ▼                           ▼                                      │
│  ┌─────────────────────────────────────────────────────────────┐            │
│  │                     CONTEXT ENGINE                          │            │
│  │  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐           │            │
│  │  │  Symbolic   │ │   Graph     │ │Mathematical │           │            │
│  │  │  Layer      │ │   Layer     │ │   Layer     │           │            │
│  │  └─────────────┘ └─────────────┘ └─────────────┘           │            │
│  └─────────────────────────────────────────────────────────────┘            │
│           │                                                                  │
│           ├──────────────────┬──────────────────┬───────────────┐           │
│           ▼                  ▼                  ▼               ▼           │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐ ┌─────────────┐     │
│  │ World Bible │    │  Narrative  │    │   Ripple    │ │   Lucid     │     │
│  │ Generator   │    │  Outline    │    │ Adaptation  │ │   Lines     │     │
│  └──────┬──────┘    └──────┬──────┘    └──────┬──────┘ └──────┬──────┘     │
│         │                  │                  │               │             │
│         ▼                  ▼                  ▼               ▼             │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                         DATA LAYER                                   │   │
│  │  world_bible.json │ narrative_outlines.json │ script.json │ graph.db │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│           │                                                                  │
│           ├──────────────────┬──────────────────┐                           │
│           ▼                  ▼                  ▼                           │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐                     │
│  │   Story     │    │   Visual    │    │ Storyboard  │                     │
│  │   Writer    │    │   Script    │    │  Generator  │                     │
│  │  (Claude)   │    │  Pipeline   │    │ (Replicate) │                     │
│  └─────────────┘    └─────────────┘    └─────────────┘                     │
│                                                                              │
│  UI LAYER                                                                    │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ World Bible │ Character │ Lucid Lines │ Script Page │ Storyboard   │   │
│  │    View     │  Creator  │    Graph    │    Editor   │    View      │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                                                              │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Data Flow Principle

All content flows through the Context Engine. This is non-negotiable. The Context Engine:
- Parses all incoming text (user input, LLM output, uploaded scripts)
- Maintains the relationship graph
- Delivers context to all components that need it
- Triggers ripple adaptation when changes occur

```
ANY CONTENT CHANGE → Context Engine Parse → Graph Update → Affected Components Notified
```

---

## 3. Context Engine (Core System)

The Context Engine is the heart of Lucid Lines AI. Build this first and build it right.

### 3.1 Three-Layer Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        CONTEXT ENGINE                               │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│   LAYER 1: SYMBOLIC NOTATION (Token Optimization)                   │
│   ┌─────────────────────────────────────────────────────────────┐   │
│   │  • Symbol Registry: String constants mapping to Unicode     │   │
│   │  • Symbolic Parser: Converts LLM output to structured data  │   │
│   │  • Symbolic Formatter: Compresses context for LLM delivery  │   │
│   │  • NEVER exposed to users - internal optimization only      │   │
│   └─────────────────────────────────────────────────────────────┘   │
│                              │                                      │
│   LAYER 2: GRAPH STRUCTURE (Relationship Management)                │
│   ┌─────────────────────────────────────────────────────────────┐   │
│   │  • Node Registry: HashMap for O(1) element lookup           │   │
│   │  • Edge Registry: Relationship storage with metadata        │   │
│   │  • Adjacency Index: Fast neighbor traversal                 │   │
│   │  • Temporal Index: Timeline-based queries                   │   │
│   │  • Reverse Index: "Where is X referenced?" queries          │   │
│   └─────────────────────────────────────────────────────────────┘   │
│                              │                                      │
│   LAYER 3: MATHEMATICAL OPERATIONS (Analysis & Scoring)             │
│   ┌─────────────────────────────────────────────────────────────┐   │
│   │  • Sparse Adjacency Matrix: scipy for efficiency            │   │
│   │  • PageRank Scoring: Determine element importance           │   │
│   │  • Embedding Vectors: Semantic similarity via Qwen          │   │
│   │  • BFS/DFS Traversal: Impact propagation                    │   │
│   │  • Cosine Similarity: Context relevance ranking             │   │
│   └─────────────────────────────────────────────────────────────┘   │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

### 3.2 Symbol Registry Specification

Symbols are string constants stored in a Python dictionary. They are values, not variable names.

```python
# symbol_registry.py

ELEMENT_TYPES = {
    "char_major": "◉",      # Protagonist, antagonist, major character
    "char_support": "◎",    # Supporting character
    "char_minor": "○",      # Minor/background character
    "loc_major": "▣",       # Major location
    "loc_minor": "▢",       # Minor location
    "plot_critical": "◆",   # Critical plot point
    "plot_minor": "◇",      # Minor plot point
    "arc_main": "★",        # Main narrative arc
    "arc_sub": "☆",         # Subplot / character arc
    "prop_major": "⬢",      # Significant prop
    "prop_minor": "⬡",      # Common prop
    "scene": "▶",           # Scene marker
    "faction": "⬟",         # Faction / organization
}

RELATIONSHIPS = {
    "rel_acts": ("→", 1.0),         # Acts upon / causes
    "rel_receives": ("←", 1.0),     # Receives / affected by
    "rel_mutual": ("↔", 2.0),       # Mutual relationship (bidirectional)
    "rel_contains": ("⊃", 0.5),     # Contains
    "rel_within": ("⊂", 0.5),       # Contained within
    "rel_member": ("∈", 0.8),       # Member of
    "rel_conflict": ("⊗", -1.0),    # Conflict with (negative weight)
    "rel_ally": ("⊕", 1.5),         # Alliance with
    "rel_owns": ("⊛", 0.7),         # Possesses / owns
    "rel_knows": ("⊙", 0.3),        # Knows / aware of
}

STATES = {
    "state_open": "⟨",
    "state_close": "⟩",
    "tension_up": "↑",
    "tension_down": "↓",
    "critical": "⚡",
    "absent": "∅",
    "unknown": "?",
}

# Reverse lookup for parsing
SYMBOL_TO_KEY = {}
for registry in [ELEMENT_TYPES, {k: v[0] for k, v in RELATIONSHIPS.items()}, STATES]:
    for key, symbol in registry.items():
        SYMBOL_TO_KEY[symbol] = key
```

### 3.3 Node ID Format

Every story element receives a unique ID combining type symbol and hash:

```
{type_symbol}:{6-character-hash}

Examples:
◉:a4f2b1    →  Major character with hash a4f2b1
▣:8c3d2e    →  Major location with hash 8c3d2e
◆:12ab4f    →  Critical plot point with hash 12ab4f
```

The hash is derived from the element name using MD5, truncated to 6 characters. The color hex for UI display is derived directly from this hash: `#a4f2b1`.

### 3.4 Node Data Structure

```python
NodeData = {
    "id": str,                      # "◉:a4f2b1"
    "type": str,                    # "char_major"
    "name": str,                    # "Marcus"
    "display_name": str,            # "Marcus Thorne" (shown in UI)
    "color_hex": str,               # "#a4f2b1"
    "created_at": datetime,
    "updated_at": datetime,
    "temporal_range": {
        "first_appearance": str,    # "S1E1B5"
        "last_appearance": str,     # "S2E4B15" or null
    },
    "states": {
        "S1E1B5": ["young", "naive"],
        "S2E4B15": ["desperate", "wounded"],
    },
    "importance_score": float,      # PageRank derived, 0.0-1.0
    "embedding": list[float],       # Vector from Qwen
    "world_bible_ref": str,         # JSON path in world_bible.json
    "source_locations": [
        {
            "file": str,            # "script.json"
            "path": str,            # "episodes[0].scenes[2].content"
            "span": [int, int],     # [45, 52] character positions
        }
    ],
}
```

### 3.5 Edge Data Structure

```python
EdgeData = {
    "source": str,              # "◉:a4f2b1"
    "target": str,              # "◆:12ab4f"
    "relation": str,            # "rel_acts"
    "relation_symbol": str,     # "→"
    "weight": float,            # 1.0
    "label": str,               # "discovers" (human readable)
    "temporal_range": {
        "start": str,           # "S2E4B15"
        "end": str,             # null if ongoing
    },
    "bidirectional": bool,      # True for ↔ relations
    "metadata": dict,           # Additional context as needed
}
```

### 3.6 On-Save Parsing Pipeline

When any content file is saved, execute this pipeline:

```
┌─────────────────────────────────────────────────────────────────────┐
│                     ON-SAVE PARSING PIPELINE                        │
└─────────────────────────────────────────────────────────────────────┘

STEP 1: DIFF DETECTION
────────────────────────────────────────────────────────────────────────
Input:  New file content, File path
Output: List of changed segments

Process:
  1. Load previous content hash map for this file
  2. Segment new content (by paragraph, scene, or logical unit)
  3. Hash each segment
  4. Compare to previous hashes
  5. Return only segments where hash differs

Optimization: Store hashes in memory, persist to disk periodically
────────────────────────────────────────────────────────────────────────

STEP 2: QWEN ENTITY EXTRACTION
────────────────────────────────────────────────────────────────────────
Input:  Changed text segments
Output: Symbolic notation strings

Process:
  1. For each changed segment, send to Qwen with extraction prompt
  2. Qwen returns symbolic notation identifying:
     - Entities present (characters, locations, props, etc.)
     - Relationships between entities
     - States of entities at this point
     - Temporal position
  3. Collect all symbolic outputs

Prompt Template:
  "Extract story elements from this text and return as symbolic notation.
   Use the defined symbol set for entities and relationships.

   TEXT: {segment_text}
   TEMPORAL CONTEXT: {temporal_position}

   Return format:
   ENTITIES: [list of type:name pairs]
   RELATIONS: [list of source→target[label] pairs]
   STATES: [list of entity⟨state⟩ pairs]"
────────────────────────────────────────────────────────────────────────

STEP 3: SYMBOL PARSING
────────────────────────────────────────────────────────────────────────
Input:  Symbolic notation strings from Qwen
Output: Structured entity and relationship data

Process:
  1. Tokenize symbolic string
  2. Match tokens against symbol registry
  3. Extract entity names, types, relationships, states
  4. Build structured data objects
────────────────────────────────────────────────────────────────────────

STEP 4: NODE RESOLUTION
────────────────────────────────────────────────────────────────────────
Input:  Parsed entities
Output: Node IDs (existing or newly created)

Process:
  1. For each entity, compute hash from name
  2. Check if node ID exists in Node Registry
  3. If exists: Update node metadata, add source location
  4. If not exists: Create new node, generate full NodeData
  5. Return mapping of entity names to node IDs
────────────────────────────────────────────────────────────────────────

STEP 5: GRAPH UPDATE
────────────────────────────────────────────────────────────────────────
Input:  Node IDs, Parsed relationships
Output: Updated graph state

Process:
  1. Add/update nodes in Node Registry
  2. Add/update edges in Edge Registry
  3. Update Adjacency Index for affected nodes
  4. Update Temporal Index with new temporal positions
  5. Update Reverse Index with new source locations
  6. Track list of all affected node IDs
────────────────────────────────────────────────────────────────────────

STEP 6: MATRIX REBUILD (Partial)
────────────────────────────────────────────────────────────────────────
Input:  List of affected node IDs
Output: Updated sparse matrix

Process:
  1. For each affected node, get matrix index
  2. Rebuild only rows and columns for affected nodes
  3. Convert to CSR format for mathematical operations

Note: Full matrix rebuild only needed on major structural changes
────────────────────────────────────────────────────────────────────────

STEP 7: EMBEDDING UPDATE
────────────────────────────────────────────────────────────────────────
Input:  List of changed/new nodes
Output: Updated embedding vectors

Process:
  1. Batch nodes for embedding (max 32 per batch)
  2. Send node summaries to Qwen for embedding
  3. Store vectors in node data
  4. Update embedding index (FAISS/Annoy if used)
────────────────────────────────────────────────────────────────────────

STEP 8: IMPACT ANALYSIS
────────────────────────────────────────────────────────────────────────
Input:  List of changed nodes
Output: Impact set with scores

Process:
  1. For each changed node, run BFS with decay
  2. Parameters: max_depth=3, decay_factor=0.7, threshold=0.1
  3. Calculate impact score: parent_impact × edge_weight × decay
  4. Stop branch when score < threshold
  5. Collect all impacted nodes with their scores
────────────────────────────────────────────────────────────────────────

STEP 9: NOTIFY RIPPLE ADAPTATION
────────────────────────────────────────────────────────────────────────
Input:  Impact set with scores
Output: Trigger to Ripple Adaptation system

Process:
  1. Filter impact set by score (only significant impacts)
  2. Package changed nodes + impact set
  3. Send to Ripple Adaptation queue
  4. Ripple Adaptation runs asynchronously
────────────────────────────────────────────────────────────────────────
```

### 3.7 Context Retrieval System

Components request context through the Context Engine. Never access data files directly.

**Retrieval Modes:**

| Mode | Use Case | Algorithm | Typical Budget |
|------|----------|-----------|----------------|
| `pinpoint` | Get single element | Direct hash lookup O(1) | 100 tokens |
| `radial` | Element + connections | BFS to depth N | 500-2000 tokens |
| `temporal` | Everything at a time | Temporal index query | 1000-3000 tokens |
| `narrative` | Follow story thread | Filter by arc membership | 500-1500 tokens |
| `impact` | What would change affect | BFS + decay | 200-500 tokens |
| `similar` | Find related elements | Cosine similarity | 500-1000 tokens |

**Context Assembly Process:**

```
REQUEST: get_context(focus, mode, depth, budget, format)
         │
         ▼
┌─────────────────────────────────────────────────────────────────────┐
│  1. EXPAND CONTEXT                                                  │
│     Based on mode, gather candidate nodes:                          │
│     - pinpoint: Just the focus node                                 │
│     - radial: BFS from focus to depth                               │
│     - temporal: Query temporal index                                │
│     - narrative: Filter by arc membership                           │
│     - similar: Cosine similarity search                             │
└─────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────┐
│  2. RANK BY RELEVANCE                                               │
│     Score each candidate:                                           │
│     - Edge weight to focus (if connected)                           │
│     - Importance score (PageRank)                                   │
│     - Embedding similarity to focus                                 │
│     - Temporal proximity to current scope                           │
│     Sort by combined score descending                               │
└─────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────┐
│  3. TOKEN BUDGETING                                                 │
│     For each ranked node:                                           │
│     - Estimate tokens for this node's representation                │
│     - If tokens_used + estimate <= budget: include, add to used     │
│     - Else: stop                                                    │
└─────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────┐
│  4. FORMAT OUTPUT                                                   │
│     Based on format parameter:                                      │
│     - "symbolic": Compact symbolic notation (for LLM injection)     │
│     - "structured": JSON structure (for internal processing)        │
│     - "prose": Natural language (for complex LLM operations)        │
│     - "display": Human-readable (for UI - NO SYMBOLS)               │
└─────────────────────────────────────────────────────────────────────┘
```

### 3.8 Output Format Specifications

**Symbolic Format (Internal/LLM only - never shown to users):**
```
▶S2E4₁₅
◉:a4f2b1⟨desperate,wounded⟩ ⊂▣:8c3d2e
⬢:c7d8e9⟨sealed⟩ ⊂▣:8c3d2e
◉:a4f2b1→⬢:c7d8e9[discovers]
◆:12ab4f₁₅ ∈★:main01
↑5→↑7
```

**Structured Format (Internal processing):**
```json
{
  "temporal": "S2E4B15",
  "focus": "◉:a4f2b1",
  "elements": [
    {
      "id": "◉:a4f2b1",
      "name": "Marcus",
      "display_name": "Marcus Thorne",
      "type": "char_major",
      "states": ["desperate", "wounded"],
      "location": "▣:8c3d2e"
    }
  ],
  "relationships": [
    {
      "source": "◉:a4f2b1",
      "source_name": "Marcus",
      "relation": "discovers",
      "target": "⬢:c7d8e9",
      "target_name": "The Letter"
    }
  ],
  "tension": {
    "previous": 5,
    "current": 7,
    "direction": "rising",
    "category": "psychological"
  }
}
```

**Display Format (UI - what users see):**
```
Scene: Season 2, Episode 4, Beat 15
Location: The Tavern

Characters Present:
  - Marcus Thorne (desperate, wounded)

Active Events:
  - Marcus discovers The Letter

Tension: Rising (5 → 7) - Psychological

Related Arcs:
  - Redemption Arc (main)
```

### 3.9 Mathematical Operations

**PageRank Importance Scoring:**
```
importance(node) = (1 - d) + d × Σ(importance(neighbor) / out_degree(neighbor))

Parameters:
  - d = 0.85 (damping factor)
  - iterations = 20 (or until convergence < 0.0001)
  - initial score = 1/N for all nodes

Run PageRank:
  - On initial graph build
  - After significant graph changes (>10 nodes affected)
  - On demand for specific queries
```

**Impact Propagation (BFS with Decay):**
```python
def calculate_impact(changed_node, max_depth=3, decay=0.7, threshold=0.1):
    impact_set = {changed_node: 1.0}
    queue = [(changed_node, 1.0, 0)]

    while queue:
        node, score, depth = queue.pop(0)
        if depth >= max_depth:
            continue

        for neighbor, edge in get_neighbors(node):
            new_score = score * edge.weight * decay
            if new_score >= threshold:
                if neighbor not in impact_set or impact_set[neighbor] < new_score:
                    impact_set[neighbor] = new_score
                    queue.append((neighbor, new_score, depth + 1))

    return impact_set
```

**Cosine Similarity for Context Relevance:**
```python
def similarity(embedding_a, embedding_b):
    dot = sum(a * b for a, b in zip(embedding_a, embedding_b))
    norm_a = sqrt(sum(a * a for a in embedding_a))
    norm_b = sqrt(sum(b * b for b in embedding_b))
    return dot / (norm_a * norm_b)
```

### 3.10 Context Engine File Structure

```
src/backend/engines/context_engine/
├── __init__.py
├── context_engine.py          # Main engine class, public API
├── symbol_registry.py         # Symbol constants and reverse lookups
├── graph/
│   ├── __init__.py
│   ├── graph_core.py          # Node/Edge registries, adjacency
│   ├── temporal_index.py      # Timeline-based queries
│   └── reverse_index.py       # Source location tracking
├── math/
│   ├── __init__.py
│   ├── matrix_ops.py          # Sparse matrix operations
│   ├── pagerank.py            # Importance scoring
│   └── similarity.py          # Embedding similarity
├── parsing/
│   ├── __init__.py
│   ├── diff_detector.py       # Change detection on save
│   ├── qwen_extractor.py      # Entity extraction with Qwen
│   └── symbol_parser.py       # Parse symbolic notation
├── query/
│   ├── __init__.py
│   ├── query_engine.py        # Context retrieval logic
│   └── budget_manager.py      # Token budgeting
├── formatters/
│   ├── __init__.py
│   ├── symbolic_formatter.py  # Compact LLM format
│   ├── structured_formatter.py # JSON format
│   ├── prose_formatter.py     # Natural language
│   └── display_formatter.py   # UI format (no symbols)
└── embeddings/
    ├── __init__.py
    └── embedding_manager.py   # Vector storage and similarity
```

---

## 4. Data Layer

### 4.1 Project Data Structure

Each project is a self-contained directory:

```
data/projects/{project_name}/
├── world_bible.json           # Authoritative story element data
├── narrative_outlines.json    # Arc and plot point definitions
├── script.json                # Written story content
├── visual_script.json         # Frame-by-frame visual descriptions
├── context_graph.json         # Serialized graph state
├── embeddings.bin             # Serialized embedding vectors
└── assets/
    ├── characters/            # Character images
    │   ├── {name}_sheet.png   # Multi-angle character sheet
    │   └── {name}_portrait.png
    ├── locations/             # Location images (N/S/E/W)
    │   └── {name}/
    │       ├── north.png
    │       ├── south.png
    │       ├── east.png
    │       └── west.png
    └── storyboard/            # Generated storyboard frames
        └── S{x}E{x}/
            └── {scene}_{frame}_{camera}.png
```

### 4.2 World Bible Schema

```json
{
  "metadata": {
    "version": "1.0",
    "project_name": "string",
    "created_at": "datetime",
    "updated_at": "datetime"
  },

  "world": {
    "title": "string",
    "logline": "string",
    "genre": ["string"],
    "tone": ["string"],

    "cosmology": {
      "magic_system": "string",
      "planes_of_existence": ["string"],
      "divine_entities": ["string"],
      "creation_myth": "string"
    },

    "geography": {
      "world_type": "string",
      "regions": [
        {
          "id": "string",
          "name": "string",
          "climate": "string",
          "terrain": "string",
          "resources": ["string"],
          "dangers": ["string"]
        }
      ]
    },

    "politics": {
      "power_structures": ["string"],
      "major_factions": ["string"],
      "current_conflicts": ["string"]
    },

    "culture": {
      "religions": ["string"],
      "social_classes": ["string"],
      "customs": ["string"]
    },

    "history": {
      "ages": ["string"],
      "major_events": ["string"],
      "recent_history": "string"
    }
  },

  "characters": [
    {
      "id": "string",
      "name": "string",
      "full_name": "string",
      "role": "protagonist|antagonist|supporting|minor",

      "core_identity": {
        "age": "number",
        "life_stage": "string",
        "voice": "string",
        "physical_presence": "string"
      },

      "psychology": {
        "surface": {
          "demeanor": "string",
          "affect": "string",
          "social_style": "string"
        },
        "driving": {
          "core_desire": "string",
          "core_fear": "string",
          "wound": "string",
          "coping_pattern": "string"
        },
        "values": {
          "moral_framework": "string",
          "worldview": "string",
          "sacred_things": ["string"],
          "blind_spots": ["string"]
        }
      },

      "relationships": [
        {
          "target_id": "string",
          "target_name": "string",
          "relationship_type": "string",
          "description": "string",
          "status": "string"
        }
      ],

      "appearance": {
        "summary": "string",
        "body": "string",
        "face": "string",
        "hair": "string",
        "distinguishing_features": ["string"],
        "typical_attire": "string",
        "image_refs": {
          "character_sheet": "string",
          "portrait": "string"
        }
      },

      "history": {
        "formative_experiences": ["string"],
        "skills_origin": "string",
        "previous_identities": ["string"]
      }
    }
  ],

  "locations": [
    {
      "id": "string",
      "name": "string",
      "type": "region|city|district|building|room",
      "parent_id": "string|null",
      "description": "string",
      "atmosphere": "string",
      "cardinal_details": {
        "north": "string",
        "south": "string",
        "east": "string",
        "west": "string"
      },
      "image_refs": {
        "north": "string",
        "south": "string",
        "east": "string",
        "west": "string"
      }
    }
  ],

  "factions": [
    {
      "id": "string",
      "name": "string",
      "type": "string",
      "description": "string",
      "goals": ["string"],
      "members": ["string"],
      "allies": ["string"],
      "enemies": ["string"]
    }
  ],

  "props": [
    {
      "id": "string",
      "name": "string",
      "description": "string",
      "significance": "string",
      "current_owner": "string|null",
      "location": "string|null"
    }
  ]
}
```

### 4.3 Narrative Outlines Schema

```json
{
  "metadata": {
    "version": "1.0",
    "updated_at": "datetime"
  },

  "structure": {
    "total_seasons": "number",
    "episodes_per_season": "number",
    "beats_per_episode": "number"
  },

  "narratives": [
    {
      "id": "string",
      "name": "string",
      "type": "main_arc|act_arc|subplot|character_arc",
      "description": "string",
      "status": "active|resolved|abandoned",

      "span": {
        "start": {
          "season": "number",
          "episode": "number",
          "beat": "number"
        },
        "end": {
          "season": "number|null",
          "episode": "number|null",
          "beat": "number|null"
        }
      },

      "related_characters": ["string"],
      "related_locations": ["string"],

      "plot_points": [
        {
          "id": "string",
          "temporal_position": {
            "season": "number",
            "episode": "number",
            "beat": "number"
          },
          "title": "string",
          "description": "string",
          "tension": {
            "value": "number (1-10)",
            "category": "mortal|social|psychological|resource|mystery|stakes",
            "direction": "rising|falling|plateau"
          },
          "relief": {
            "flavor": "relief|triumph|grief|peace|joy|bittersweet|hollow|null",
            "cost": "free|fair|costly|pyrrhic|null"
          },
          "status": "inferred|confirmed|broken",
          "related_characters": ["string"],
          "related_locations": ["string"],
          "causes": ["plot_point_id"],
          "effects": ["plot_point_id"]
        }
      ]
    }
  ]
}
```

### 4.4 Script Schema

```json
{
  "metadata": {
    "version": "1.0",
    "updated_at": "datetime"
  },

  "series": {
    "title": "string",
    "format": "series|feature|short"
  },

  "seasons": [
    {
      "season_number": "number",
      "title": "string",

      "episodes": [
        {
          "episode_number": "number",
          "title": "string",
          "logline": "string",

          "scenes": [
            {
              "scene_id": "string",
              "scene_number": "number",
              "location_id": "string",
              "time_of_day": "string",
              "characters_present": ["string"],

              "beats": [
                {
                  "beat_number": "number",
                  "type": "action|dialogue|description|transition",
                  "content": "string",
                  "character_id": "string|null",
                  "parenthetical": "string|null",
                  "tension_value": "number"
                }
              ]
            }
          ]
        }
      ]
    }
  ]
}
```

### 4.5 Visual Script Schema

```json
{
  "metadata": {
    "version": "1.0",
    "updated_at": "datetime"
  },

  "scenes": [
    {
      "scene_id": "string",
      "source_scene_ref": "string",

      "frames": [
        {
          "frame_id": "string",
          "frame_number": "number",
          "beat_refs": ["string"],

          "cameras": [
            {
              "camera_id": "string",
              "shot_type": "wide|medium|close|extreme_close|over_shoulder|pov",
              "movement": "static|pan|tilt|dolly|crane|handheld",

              "image_prompt": "string",
              "character_refs": [
                {
                  "character_id": "string",
                  "character_sheet_path": "string",
                  "position": "string",
                  "action": "string",
                  "expression": "string"
                }
              ],
              "location_ref": {
                "location_id": "string",
                "direction": "north|south|east|west",
                "location_image_path": "string"
              },
              "props": ["string"],
              "lighting": "string",
              "mood": "string",

              "generated_image_path": "string|null",
              "motion_prompt": "string|null"
            }
          ]
        }
      ]
    }
  ]
}
```

---

## 5. Backend Components

### 5.1 Component Overview

```
src/backend/
├── handlers/                  # External API interfaces
│   ├── llm_handler.py         # All LLM API calls
│   ├── image_handler.py       # All image generation calls
│   └── json_wrapper.py        # JSON compliance utility
│
├── engines/                   # Core processing systems
│   ├── context_engine/        # (See Section 3)
│   ├── narrative_outline.py   # Plot point generation
│   ├── story_writer.py        # Script generation
│   ├── visual_script.py       # Frame generation
│   └── ripple_adaptation.py   # Change propagation
│
├── generators/                # Content creation
│   ├── world_bible_generator.py
│   └── pitch_processor.py
│
├── parsers/                   # Content ingestion
│   └── script_ingestion.py
│
└── api/                       # REST API layer
    ├── routes/
    └── websocket/
```

### 5.2 LLM Handler Specification

All LLM calls go through this handler. Never call APIs directly from other components.

```python
# llm_handler.py

class LLMHandler:
    """
    Centralized LLM API management.
    All requests are logged, rate-limited, and error-handled here.
    """

    MODELS = {
        "qwen_local": {
            "type": "local",
            "model": "qwen2.5-7b",  # Or appropriate variant
            "use_cases": ["entity_extraction", "embedding", "summarization"]
        },
        "claude_opus": {
            "type": "api",
            "provider": "anthropic",
            "model": "claude-opus-4-5-20251101",
            "use_cases": ["story_writing", "complex_narrative"]
        },
        "gemini_flash": {
            "type": "api",
            "provider": "google",
            "model": "gemini-2.0-flash",
            "use_cases": ["narrative_outline", "plot_inference"]
        },
        "gemini_pro": {
            "type": "api",
            "provider": "google",
            "model": "gemini-2.0-flash",
            "use_cases": ["video_prompts", "motion_description"]
        }
    }

    def request(self, model_key: str, prompt: str, context: str = "",
                max_tokens: int = 4096, temperature: float = 0.7) -> str:
        """
        Send request to specified model.

        Args:
            model_key: Key from MODELS dict
            prompt: The instruction/question
            context: Additional context (from Context Engine)
            max_tokens: Maximum response length
            temperature: Creativity parameter

        Returns:
            Model response as string
        """
        pass

    def request_json(self, model_key: str, prompt: str, schema: dict,
                     context: str = "") -> dict:
        """
        Request with guaranteed JSON output.
        Uses json_wrapper for compliance.
        """
        pass

    def embed(self, text: str) -> list[float]:
        """
        Get embedding vector from Qwen.
        """
        pass

    def batch_embed(self, texts: list[str]) -> list[list[float]]:
        """
        Batch embedding for efficiency.
        Max 32 texts per batch.
        """
        pass
```

### 5.3 Image Handler Specification

```python
# image_handler.py

class ImageHandler:
    """
    Centralized image generation management.
    Handles Replicate API calls for all image models.
    """

    MODELS = {
        "nano_banana_pro": {
            "model_id": "...",  # Replicate model ID
            "use_cases": ["scene_generation", "storyboard"],
            "supports_reference": True
        },
        "nano_banana": {
            "model_id": "...",
            "use_cases": ["quick_generation", "thumbnails"],
            "supports_reference": True
        },
        "seedream_4_5": {
            "model_id": "...",
            "use_cases": ["high_quality", "hero_shots"],
            "supports_reference": True,
            "requires_blank_input": True,  # IMPORTANT
            "blank_input_spec": {
                "resolution": "2560x1440",
                "aspect": "16:9",
                "size_param": "matchinput"
            }
        }
    }

    def generate(self, model_key: str, prompt: str,
                 reference_images: list[str] = None,
                 negative_prompt: str = "") -> str:
        """
        Generate single image.

        Args:
            model_key: Key from MODELS dict
            prompt: Image description
            reference_images: Paths to reference images (character sheets, etc.)
            negative_prompt: What to avoid

        Returns:
            Path to generated image
        """
        pass

    def generate_character_sheet(self, character_data: dict,
                                 input_images: list[str] = None) -> str:
        """
        Generate multi-angle character sheet.
        Uses character_sheet_template.png as final input layer.

        Returns:
            Path to generated character sheet
        """
        pass

    def generate_location_set(self, location_data: dict) -> dict:
        """
        Generate 4-directional location images.

        Process:
        1. Generate North view first
        2. Use North as input reference for South, East, West
        3. Describe directional changes in prompts

        Returns:
            {"north": path, "south": path, "east": path, "west": path}
        """
        pass

    def generate_storyboard_frame(self, frame_data: dict,
                                  character_refs: list[str],
                                  location_ref: str) -> str:
        """
        Generate single storyboard frame with character and location references.
        """
        pass
```

### 5.4 Narrative Outline Engine

```python
# narrative_outline.py

class NarrativeOutlineEngine:
    """
    Generates and maintains narrative arc plot points.
    Uses Gemini Flash for inference.
    """

    def __init__(self, context_engine: ContextEngine, llm_handler: LLMHandler):
        self.context = context_engine
        self.llm = llm_handler

    def generate_initial_outline(self, world_bible: dict) -> dict:
        """
        From a new world bible, generate initial narrative arcs and plot points.

        Process:
        1. Extract main characters, conflicts, goals from world bible
        2. Infer main arc question
        3. Generate act-level structure
        4. Populate with inferred plot points (orange cards)
        5. Calculate tension curves

        Returns:
            narrative_outlines.json structure
        """
        pass

    def infer_missing_points(self, narrative_id: str,
                             temporal_range: tuple) -> list[dict]:
        """
        For a narrative with gaps, infer connecting plot points.

        Returns:
            List of inferred plot points (status: "inferred")
        """
        pass

    def calculate_tension_curve(self, plot_points: list[dict]) -> list[dict]:
        """
        Given plot points, calculate/validate tension values and directions.

        Considers:
        - Pacing (tension shouldn't stay high/low too long)
        - Category variety
        - Build to climax
        - Relief placement
        """
        pass

    def validate_narrative(self, narrative_id: str) -> list[dict]:
        """
        Check narrative for breaks/conflicts.

        Returns:
            List of issues found (empty if valid)
        """
        pass
```

### 5.5 Story Writer Engine

```python
# story_writer.py

class StoryWriterEngine:
    """
    Generates written story content from outlines.
    Uses Claude Opus for quality writing.
    """

    def __init__(self, context_engine: ContextEngine, llm_handler: LLMHandler):
        self.context = context_engine
        self.llm = llm_handler

    def write_episode(self, season: int, episode: int,
                      plot_points: list[dict]) -> dict:
        """
        Write full episode script.

        Process:
        1. Gather context: world bible, past events, character states
        2. Review plot points scheduled for this episode
        3. Request scene breakdown from Claude
        4. For each scene, request full beat-by-beat writing
        5. Assemble into script.json structure

        Returns:
            Episode structure for script.json
        """
        pass

    def write_scene(self, scene_outline: dict, context: str) -> dict:
        """
        Write single scene with all beats.
        """
        pass

    def expand_beat(self, beat_summary: str, context: str) -> str:
        """
        Expand a summary beat into full prose/dialogue.
        """
        pass

    def edit_section(self, section: str, edit_prompt: str,
                     context: str) -> str:
        """
        Apply user's edit prompt to a section.
        """
        pass
```

### 5.6 Visual Script Engine

```python
# visual_script.py

class VisualScriptEngine:
    """
    Transforms written script into visual frame descriptions.
    """

    def __init__(self, context_engine: ContextEngine, llm_handler: LLMHandler):
        self.context = context_engine
        self.llm = llm_handler

    def process_scene(self, scene: dict) -> dict:
        """
        Convert scene to frames.

        Process:
        1. Send scene to 3 LLM passes for frame count consensus
        2. Divide scene into that many frames
        3. For each frame, generate image prompt
        4. Evaluate visual feasibility
        5. Add camera cuts if action requires multiple angles

        Returns:
            Scene structure for visual_script.json
        """
        pass

    def generate_frame_prompt(self, frame_content: dict,
                              characters: list[dict],
                              location: dict) -> str:
        """
        Generate detailed image prompt for a frame.

        Includes:
        - Character positions and actions
        - Character reference image tags
        - Location description with direction
        - Lighting, mood, atmosphere
        - Camera angle specification
        """
        pass

    def evaluate_visual_feasibility(self, frame_prompt: str) -> dict:
        """
        Check if frame can be rendered as single image.

        Returns:
            {
                "feasible": bool,
                "reason": str if not feasible,
                "suggested_cameras": int
            }
        """
        pass

    def generate_motion_prompts(self, frames: list[dict]) -> list[str]:
        """
        Process 5 frames at a time to generate video motion prompts.
        Uses Gemini for context-aware motion description.
        """
        pass
```

### 5.7 Ripple Adaptation Engine

```python
# ripple_adaptation.py

class RippleAdaptationEngine:
    """
    Propagates story changes through interconnected elements.
    """

    def __init__(self, context_engine: ContextEngine, llm_handler: LLMHandler):
        self.context = context_engine
        self.llm = llm_handler

    def process_change(self, changed_nodes: list[str],
                       impact_set: dict[str, float]) -> list[dict]:
        """
        Given changed nodes and their impact set, determine adaptations.

        Process:
        1. Filter impact set by significance threshold
        2. For each impacted element, analyze what needs to change
        3. Generate adaptation suggestions
        4. Return list of proposed changes for review

        Returns:
            List of adaptation proposals
        """
        pass

    def analyze_impact(self, original_node: dict,
                       impacted_node: dict,
                       relationship: dict) -> dict:
        """
        Analyze how change to original affects impacted node.

        Returns:
            {
                "needs_adaptation": bool,
                "severity": "minor|moderate|major",
                "suggested_change": str,
                "auto_apply": bool  # Can this be auto-applied?
            }
        """
        pass

    def apply_adaptations(self, adaptations: list[dict]) -> None:
        """
        Apply approved adaptations to story data.
        Triggers Context Engine re-parse for affected content.
        """
        pass

    def detect_conflicts(self) -> list[dict]:
        """
        Scan for narrative conflicts/contradictions.

        Returns:
            List of detected conflicts with locations
        """
        pass
```

---

## 6. Frontend Components

### 6.1 Component Architecture

```
src/frontend/
├── app/                       # Next.js app directory
│   ├── layout.tsx
│   ├── page.tsx               # Landing/project selection
│   ├── project/[id]/
│   │   ├── page.tsx           # Project dashboard
│   │   ├── world-bible/
│   │   ├── lucid-lines/
│   │   ├── script/
│   │   └── storyboard/
│   └── api/                   # API routes
│
├── components/
│   ├── common/                # Shared components
│   │   ├── Button.tsx
│   │   ├── Modal.tsx
│   │   ├── Card.tsx
│   │   └── ColorBadge.tsx     # Shows element's color
│   │
│   ├── WorldBible/
│   │   ├── WorldBibleView.tsx
│   │   ├── CharacterCreator.tsx
│   │   ├── LocationEditor.tsx
│   │   ├── FactionEditor.tsx
│   │   └── PropEditor.tsx
│   │
│   ├── LucidLines/
│   │   ├── LucidLinesGraph.tsx
│   │   ├── NarrativeLine.tsx
│   │   ├── PlotPointCard.tsx
│   │   ├── TensionScale.tsx
│   │   └── ScopeSelector.tsx
│   │
│   ├── Script/
│   │   ├── ScriptPage.tsx
│   │   ├── SceneEditor.tsx
│   │   ├── BeatEditor.tsx
│   │   ├── DialogueView.tsx
│   │   └── VisualScriptView.tsx
│   │
│   └── Storyboard/
│       ├── StoryboardView.tsx
│       ├── FrameCard.tsx
│       ├── FrameEditor.tsx
│       ├── GenerationPanel.tsx
│       └── ZoomController.tsx
│
├── hooks/
│   ├── useContextEngine.ts    # Context Engine interface
│   ├── useProject.ts
│   ├── useWebSocket.ts
│   └── useLLM.ts
│
├── stores/                    # State management
│   ├── projectStore.ts
│   ├── uiStore.ts
│   └── selectionStore.ts
│
├── types/
│   ├── worldBible.ts
│   ├── narrative.ts
│   ├── script.ts
│   ├── visualScript.ts
│   └── context.ts
│
└── utils/
    ├── formatters.ts          # Format context for display
    ├── colorUtils.ts          # Color from hash
    └── temporalUtils.ts       # S1E2B3 parsing
```

### 6.2 World Bible View

**Purpose:** Encyclopedia-style browsing and editing of all story elements.

**Layout:**
```
┌──────────────────────────────────────────────────────────────────────┐
│  WORLD BIBLE                                           [Search] [+]  │
├──────────────────────────────────────────────────────────────────────┤
│  ┌──────────┐                                                        │
│  │ World    │  ┌────────────────────────────────────────────────┐   │
│  │ Characters│  │                                                │   │
│  │ Locations │  │         SELECTED ELEMENT VIEW                  │   │
│  │ Factions  │  │                                                │   │
│  │ Props     │  │  (Character Creator / Location Editor / etc)   │   │
│  └──────────┘  │                                                │   │
│                │                                                │   │
│  Element List  │                                                │   │
│  ┌──────────┐  │                                                │   │
│  │ ● Marcus │  │                                                │   │
│  │ ○ Elena  │  │                                                │   │
│  │ ○ Guard  │  │                                                │   │
│  └──────────┘  └────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────────┘
```

**Key Features:**
- Category navigation sidebar
- Element list with color badges (derived from node hash)
- Search across all elements
- Add new element button
- Selected element opens appropriate editor

### 6.3 Character Creator

**Purpose:** Comprehensive character editing with tabbed interface.

**Tabs:**
1. **Summary** - Profile image, character overview, timeline of events
2. **Appearance** - Character sheet, physical attributes, visual details
3. **Psychology** - Demeanor, motivations, fears, coping patterns
4. **Narratives** - Which arcs this character is involved in
5. **Relationships** - Visual relationship map, connection editing

**Layout (Appearance Tab Example):**
```
┌──────────────────────────────────────────────────────────────────────┐
│  ← Back    MARCUS THORNE                                             │
├──────────────────────────────────────────────────────────────────────┤
│  [Summary] [Appearance] [Psychology] [Narratives] [Relationships]    │
├──────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌─────────────────────────────────┐  ┌─────────────────────────┐   │
│  │                                 │  │  PHYSICAL               │   │
│  │     CHARACTER SHEET             │  │  ┌─────────┐ ┌────────┐ │   │
│  │     (Multi-angle view)          │  │  │Height   │ │Build   │ │   │
│  │                                 │  │  │6'1"     │ │Athletic│ │   │
│  │     [Upload] [Generate] [Edit]  │  │  └─────────┘ └────────┘ │   │
│  │                                 │  │  ┌─────────┐ ┌────────┐ │   │
│  └─────────────────────────────────┘  │  │Age      │ │Hair    │ │   │
│                                       │  │34       │ │Black   │ │   │
│                                       │  └─────────┘ └────────┘ │   │
│                                       └─────────────────────────┘   │
│                                                                      │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  DISTINGUISHING FEATURES                                     │   │
│  │  • Scar across left eyebrow                                   │   │
│  │  • Calloused hands                                            │   │
│  │  • [+ Add]                                                    │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                      │
└──────────────────────────────────────────────────────────────────────┘
```

**Character Sheet Modal:**
- Upload existing images
- Generate new images with AI
- Edit/regenerate individual angles
- Confirm to save as reference for scene generation

### 6.4 Lucid Lines Graph

**Purpose:** Visual narrative tracking with tension/relief curves.

**Scope Selector:**
- Series View: X-axis = Seasons
- Season View: X-axis = Episodes
- Episode View: X-axis = Beats

**Layout:**
```
┌──────────────────────────────────────────────────────────────────────┐
│  LUCID LINES                    [Series ▼]  [Season 2 ▼]  [+ Arc]    │
├──────────────────────────────────────────────────────────────────────┤
│  Tension                                                             │
│  10 ┤                                              ●                 │
│   9 ┤                                             /                  │
│   8 ┤                              ●─────────────●                   │
│   7 ┤                             / ╲           /                    │
│   6 ┤                    ●───────●   ╲         /                     │
│   5 ┤                   / ╲           ╲───────●                      │
│   4 ┤          ●───────●   ╲                                         │
│   3 ┤         / ╲                                                    │
│   2 ┤    ●───●   ╲                                                   │
│   1 ┤   /                                                            │
│   0 ┼───┼───┼───┼───┼───┼───┼───┼───┼───┼───┼───┼───┼───┼───┼───►   │
│       E1  E2  E3  E4  E5  E6  E7  E8  E9  E10 E11 E12                │
├──────────────────────────────────────────────────────────────────────┤
│  ARCS DISPLAYED:                                                     │
│  [●] Main Arc - Redemption    [Color: Blue]                          │
│  [●] Subplot - Romance        [Color: Pink]                          │
│  [ ] Character Arc - Elena    [Color: Purple]                        │
└──────────────────────────────────────────────────────────────────────┘
```

**Interactions:**
- Click point → Open plot point card
- Drag point → Adjust temporal position
- Hover → Show plot point summary
- Toggle arc visibility
- Zoom in/out changes scope level

### 6.5 Plot Point Card

**Purpose:** Display and edit individual plot points.

**Card States:**
- **Orange border**: LLM-inferred, not yet reviewed
- **Green border**: User has confirmed/edited
- **Red border**: Has conflicts, needs attention

**Layout:**
```
┌────────────────────────────────────────┐
│  S2E4B15                    [●] [Edit] │  ← Orange/Green/Red border
├────────────────────────────────────────┤
│  The Betrayal Revealed                 │
│                                        │
│  Marcus discovers the letter proving   │
│  Elena's involvement in his father's   │
│  death.                                │
│                                        │
│  Tension: 7 ↑ (Psychological)          │
│                                        │
│  Characters: Marcus, Elena             │
│  Location: The Tavern                  │
│                                        │
│  Arc: Redemption                       │
└────────────────────────────────────────┘
```

**Edit Modal:**
- Full description editing
- Tension value adjustment
- Category selection
- Character/location association
- Cause/effect linking

### 6.6 Script Page

**Purpose:** Script viewing and AI-assisted editing.

**View Tabs:**
- Script (full narrative with action/dialogue)
- Dialogues (dialogue only, character names highlighted)
- Visual Script (frame descriptions)
- Combined (script with frame markers)

**Layout:**
```
┌──────────────────────────────────────────────────────────────────────┐
│  SCRIPT                    [Script] [Dialogues] [Visual] [Combined]  │
├──────────────────────────────────────────────────────────────────────┤
│  S2E4: The Revelation                                                │
├──────────────────────────────────────────────────────────────────────┤
│  Scene 3 - INT. TAVERN - NIGHT                                       │
│  ─────────────────────────────────────────────────────────────       │
│  │ Marcus enters, scanning the room. Rain drips from his cloak.     │
│  │ He spots the BARTENDER, who nods toward a back corner.           │
│  │                                                                   │
│  │             MARCUS                                                │
│  │     Is she here?                                                  │
│  │                                                                   │
│  │             BARTENDER                                             │
│  │     Back room. Been waiting an hour.                              │
│  │                                                                   │
│  │ Marcus moves through the crowd, hand on his sword hilt.          │
│  ─────────────────────────────────────────────────────────────       │
│                                                                      │
│  [Write Out]  [Edit]                              Selected: 3 lines  │
└──────────────────────────────────────────────────────────────────────┘
```

**Tools:**
- **Write Out**: Select sparse outline → AI expands to full prose
- **Edit**: Select section + provide prompt → AI rewrites
- **Direct Edit**: Type directly (triggers parse on save)

### 6.7 Storyboard View

**Purpose:** Visual frame-by-frame storyboard with generation controls.

**Zoom-Based Layout:**
- 100%-51%: Horizontal linear, single frame focus at 100%
- 50%: 9 frames visible, horizontal scroll
- 49%-0%: Grid view, 4-12 columns

**Layout (Grid View):**
```
┌──────────────────────────────────────────────────────────────────────┐
│  STORYBOARD     [S2E4 ▼]     Zoom: [────●────] 35%     [Generate All]│
├──────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐        │
│  │  3.01   │ │  3.02   │ │  3.03   │ │  3.04   │ │  3.05   │        │
│  │ [Image] │ │ [Image] │ │ [Image] │ │ [Prompt]│ │ [Prompt]│        │
│  │         │ │         │ │         │ │  Only   │ │  Only   │        │
│  └─────────┘ └─────────┘ └─────────┘ └─────────┘ └─────────┘        │
│                   [+]         [+]         [+]         [+]            │
│  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐        │
│  │  3.06   │ │  3.07   │ │  3.08   │ │  3.09   │ │  3.10   │        │
│  │ [Prompt]│ │ [Prompt]│ │ [Prompt]│ │ [Prompt]│ │ [Prompt]│        │
│  │  Only   │ │  Only   │ │  Only   │ │  Only   │ │  Only   │        │
│  └─────────┘ └─────────┘ └─────────┘ └─────────┘ └─────────┘        │
│                                                                      │
├──────────────────────────────────────────────────────────────────────┤
│  Tools: [Split] [Connect] [Edit Selected] [Generate Selected]       │
└──────────────────────────────────────────────────────────────────────┘
```

**Frame Card States:**
- Prompt only (no image generated yet)
- Generated image visible
- Selected for batch operations

**Tools:**
- **Split**: Divide one frame into multiple
- **Connect [+]**: Insert frame between existing
- **Edit**: Multi-select + prompt → regenerate
- **Generate**: Generate images for selected frames

**Post-Generation:**
- Motion prompt icon appears on generated frames
- Click to copy video prompt to clipboard

---

## 7. AI Pipeline Specifications

### 7.1 Model Usage Matrix

| Task | Model | Reason |
|------|-------|--------|
| Entity Extraction | Qwen (local) | Speed, privacy, no API cost |
| Embedding Generation | Qwen (local) | Consistency, local processing |
| Summarization | Qwen (local) | Fast, good enough quality |
| Narrative Outline | Gemini Flash | Fast, good at structure |
| Plot Point Inference | Gemini Flash | Fast, creative |
| Story Writing | Claude Opus | Best prose quality |
| Complex Narrative | Claude Opus | Best reasoning |
| Visual Frame Division | Gemini Flash | Fast consensus |
| Motion Prompts | Gemini Pro | Visual understanding |
| Image Generation | Nano Banana Pro | Character reference support |
| High-Quality Images | Seedream 4.5 | Best quality (with blank input) |

### 7.2 Context Injection Patterns

When calling external LLMs, inject context from Context Engine:

**For Story Writing (Claude):**
```
Context Budget: 4000 tokens
Mode: radial
Depth: 3
Format: prose (Claude handles natural language best)

Injected Context:
- Current scene location details
- Characters present with current states
- Recent events (last 2-3 scenes)
- Active plot points
- Relevant relationship tensions
```

**For Narrative Outline (Gemini):**
```
Context Budget: 2000 tokens
Mode: narrative
Format: structured (JSON for Gemini)

Injected Context:
- Arc definition
- Existing plot points in arc
- Character arcs intersecting
- World state constraints
```

**For Entity Extraction (Qwen):**
```
Context Budget: 500 tokens
Mode: temporal
Format: symbolic (Qwen trained on our symbols)

Injected Context:
- Known entities in current scene
- Active states
- Temporal position
```

### 7.3 Background Processing

These operations run asynchronously:

1. **On Save Parse** - Debounced 500ms, runs in background thread
2. **Embedding Updates** - Batched, runs every 5 seconds if queue non-empty
3. **Ripple Adaptation** - Queued, processes one change set at a time
4. **Image Generation** - Job queue with progress tracking

**Progress Indicator:**
- Bottom of screen shows active background jobs
- "Parsing changes..." / "Updating embeddings..." / "Generating images (3/12)..."

---

## 8. Integration Patterns

### 8.1 WebSocket Events

Real-time updates between backend and frontend:

| Event | Direction | Payload |
|-------|-----------|---------|
| `graph.updated` | Server → Client | `{affected_nodes: [...]}` |
| `parse.started` | Server → Client | `{file: "..."}` |
| `parse.completed` | Server → Client | `{file: "...", changes: [...]}` |
| `generation.progress` | Server → Client | `{job_id: "...", progress: 0.5}` |
| `generation.completed` | Server → Client | `{job_id: "...", result: "..."}` |
| `conflict.detected` | Server → Client | `{conflicts: [...]}` |

### 8.2 API Endpoints

```
POST   /api/project                    Create new project
GET    /api/project/:id                Get project data
PUT    /api/project/:id                Update project

GET    /api/project/:id/world-bible    Get world bible
PUT    /api/project/:id/world-bible    Update world bible

GET    /api/project/:id/narratives     Get narrative outlines
PUT    /api/project/:id/narratives     Update narratives
POST   /api/project/:id/narratives/infer   Infer missing plot points

GET    /api/project/:id/script         Get script
PUT    /api/project/:id/script         Update script
POST   /api/project/:id/script/write   AI write section
POST   /api/project/:id/script/edit    AI edit section

GET    /api/project/:id/visual-script  Get visual script
POST   /api/project/:id/visual-script/generate   Generate from script

POST   /api/project/:id/storyboard/generate   Generate images
GET    /api/project/:id/storyboard/status     Get generation status

GET    /api/project/:id/context        Query context engine
```

### 8.3 Context Engine API (Internal)

```python
# Used by all backend components

context_engine.get_context(
    focus: str,              # Node ID or temporal position
    mode: str,               # pinpoint|radial|temporal|narrative|impact|similar
    depth: int = 2,          # For radial mode
    budget: int = 2000,      # Token budget
    format: str = "display"  # symbolic|structured|prose|display
) -> ContextResult

context_engine.notify_change(
    file: str,
    content: str
) -> None  # Triggers parse pipeline

context_engine.get_node(
    node_id: str
) -> NodeData

context_engine.get_relationships(
    node_id: str,
    direction: str = "both"  # in|out|both
) -> list[EdgeData]

context_engine.search(
    query: str,
    limit: int = 10
) -> list[NodeData]  # Uses embeddings
```

---

## 9. File Structure

```
lucid-lines-ai/
│
├── src/
│   ├── backend/
│   │   ├── __init__.py
│   │   ├── main.py                    # FastAPI app entry
│   │   ├── config.py                  # Configuration
│   │   │
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── routes/
│   │   │   │   ├── project.py
│   │   │   │   ├── world_bible.py
│   │   │   │   ├── narratives.py
│   │   │   │   ├── script.py
│   │   │   │   ├── storyboard.py
│   │   │   │   └── context.py
│   │   │   └── websocket/
│   │   │       └── handlers.py
│   │   │
│   │   ├── handlers/
│   │   │   ├── __init__.py
│   │   │   ├── llm_handler.py
│   │   │   ├── image_handler.py
│   │   │   └── json_wrapper.py
│   │   │
│   │   ├── engines/
│   │   │   ├── __init__.py
│   │   │   ├── context_engine/        # See Section 3.10
│   │   │   ├── narrative_outline.py
│   │   │   ├── story_writer.py
│   │   │   ├── visual_script.py
│   │   │   └── ripple_adaptation.py
│   │   │
│   │   ├── generators/
│   │   │   ├── __init__.py
│   │   │   ├── world_bible_generator.py
│   │   │   └── pitch_processor.py
│   │   │
│   │   └── parsers/
│   │       ├── __init__.py
│   │       └── script_ingestion.py
│   │
│   ├── frontend/                      # Next.js application
│   │   ├── app/                       # See Section 6.1
│   │   ├── components/
│   │   ├── hooks/
│   │   ├── stores/
│   │   ├── types/
│   │   ├── utils/
│   │   ├── package.json
│   │   └── tsconfig.json
│   │
│   └── shared/
│       └── types/
│           └── schemas.ts             # Shared type definitions
│
├── data/
│   ├── projects/                      # User project data
│   │   └── {project_name}/
│   │       ├── world_bible.json
│   │       ├── narrative_outlines.json
│   │       ├── script.json
│   │       ├── visual_script.json
│   │       ├── context_graph.json
│   │       ├── embeddings.bin
│   │       └── assets/
│   │           ├── characters/
│   │           ├── locations/
│   │           └── storyboard/
│   │
│   └── templates/
│       ├── character_sheet_template.png
│       └── blank_16x9_2k.png          # For Seedream 4.5
│
├── config/
│   ├── api_keys.yaml                  # API keys (gitignored)
│   └── models.yaml                    # Model configurations
│
├── tests/
│   ├── backend/
│   └── frontend/
│
├── docs/
│   ├── project_execution.md           # This document
│   └── collab.md                       # Collaboration log
│
├── requirements.txt                    # Python dependencies
├── package.json                        # Root package.json
└── README.md
```

---

## 10. Build Sequence

### Phase 1: Foundation

**Objective:** Establish core infrastructure and the Context Engine foundation.

**Tasks:**

1. **Project Setup**
   - Initialize Python backend with FastAPI
   - Initialize Next.js frontend
   - Set up project structure as defined
   - Configure development environment

2. **Handler Implementation**
   - Build `llm_handler.py` with Qwen local integration
   - Build `llm_handler.py` with Claude API integration
   - Build `llm_handler.py` with Gemini API integration
   - Build `json_wrapper.py`
   - Test all LLM connections

3. **Context Engine Core**
   - Implement `symbol_registry.py`
   - Implement `graph_core.py` with Node/Edge structures
   - Implement adjacency and temporal indexes
   - Implement basic context retrieval (pinpoint, radial)
   - Implement `display_formatter.py` (UI format)

4. **Data Layer**
   - Define all JSON schemas
   - Implement project file management
   - Create sample project for testing

**Deliverables:**
- Working LLM connections
- Context Engine that can store nodes/edges and retrieve context
- Basic API endpoints for project management

---

### Phase 2: Parsing & World Bible

**Objective:** Complete the parse pipeline and world bible generation.

**Tasks:**

1. **Parsing Pipeline**
   - Implement `diff_detector.py`
   - Implement `qwen_extractor.py` with entity extraction prompts
   - Implement `symbol_parser.py`
   - Implement node resolution logic
   - Connect full parse pipeline (save → parse → graph)

2. **Mathematical Layer**
   - Implement `matrix_ops.py` with sparse matrix
   - Implement PageRank scoring
   - Implement `embedding_manager.py`
   - Implement similarity search

3. **World Bible Generator**
   - Implement `pitch_processor.py`
   - Implement `world_bible_generator.py`
   - Build character, location, faction generation pipelines

4. **World Bible UI**
   - Build `WorldBibleView.tsx`
   - Build `CharacterCreator.tsx` with all tabs
   - Build `LocationEditor.tsx`
   - Connect to backend API

**Deliverables:**
- Full parse pipeline working on save
- World Bible generation from pitch
- World Bible UI for browsing and editing

---

### Phase 3: Narrative System

**Objective:** Build narrative tracking and Lucid Lines visualization.

**Tasks:**

1. **Narrative Outline Engine**
   - Implement `narrative_outline.py`
   - Build initial outline generation
   - Build plot point inference
   - Build tension curve calculation

2. **Lucid Lines UI**
   - Build `LucidLinesGraph.tsx` with D3 or similar
   - Build `NarrativeLine.tsx`
   - Build `PlotPointCard.tsx` with status colors
   - Implement zoom/scope switching
   - Implement drag-to-reposition

3. **Ripple Adaptation**
   - Implement impact analysis (BFS with decay)
   - Implement `ripple_adaptation.py`
   - Build adaptation proposal system
   - Connect to Context Engine notifications

4. **Conflict Detection**
   - Implement narrative validation
   - Build conflict UI indicators
   - Build resolution workflow

**Deliverables:**
- Narrative outline generation working
- Lucid Lines graph fully interactive
- Ripple adaptation proposing changes

---

### Phase 4: Script Writing

**Objective:** Build the story writing pipeline and script editor.

**Tasks:**

1. **Story Writer Engine**
   - Implement `story_writer.py`
   - Build episode writing pipeline
   - Build scene writing with context injection
   - Build beat expansion

2. **Script Page UI**
   - Build `ScriptPage.tsx`
   - Build `SceneEditor.tsx`
   - Implement view tabs (Script/Dialogue/Visual/Combined)
   - Implement selection + AI tools (Write Out, Edit)

3. **Script Ingestion**
   - Implement `script_ingestion.py`
   - Build parser for common script formats
   - Connect to world bible extraction

4. **Context Integration**
   - Tune context budgets for writing
   - Optimize context relevance ranking
   - Test writing quality with various context levels

**Deliverables:**
- Story writing from outline
- Script editing with AI assistance
- Script import working

---

### Phase 5: Visual Production

**Objective:** Build visual script generation and storyboard.

**Tasks:**

1. **Image Handler**
   - Implement `image_handler.py`
   - Integrate Replicate API
   - Implement character sheet generation
   - Implement location set generation (4 directions)

2. **Visual Script Engine**
   - Implement `visual_script.py`
   - Build frame division logic
   - Build image prompt generation
   - Build camera cut detection

3. **Storyboard UI**
   - Build `StoryboardView.tsx` with zoom morph
   - Build `FrameCard.tsx`
   - Build `FrameEditor.tsx`
   - Implement frame tools (Split, Connect, Edit)
   - Implement batch generation

4. **Motion Prompts**
   - Implement motion prompt generation with Gemini
   - Build clipboard copy UI

**Deliverables:**
- Visual script generation from script
- Storyboard with image generation
- Motion prompts for video workflow

---

### Phase 6: Polish & Optimization

**Objective:** Optimize performance, error handling, and user experience.

**Tasks:**

1. **Performance**
   - Optimize Context Engine for large projects
   - Implement lazy loading for UI
   - Optimize WebSocket updates
   - Add caching layers

2. **Error Handling**
   - Comprehensive error handling in all engines
   - User-friendly error messages
   - Recovery mechanisms

3. **Background Jobs**
   - Build job queue system
   - Build progress UI
   - Handle job failures gracefully

4. **Testing**
   - Unit tests for Context Engine
   - Integration tests for pipelines
   - E2E tests for critical flows

5. **Documentation**
   - User documentation
   - API documentation
   - Deployment guide

**Deliverables:**
- Production-ready application
- Full test coverage
- Complete documentation

---

## 11. Technical Requirements

### 11.1 Backend Dependencies

```
# requirements.txt

# Web Framework
fastapi>=0.100.0
uvicorn>=0.22.0
websockets>=11.0

# LLM
anthropic>=0.25.0
google-generativeai>=0.5.0
transformers>=4.35.0  # For Qwen
torch>=2.0.0

# Image Generation
replicate>=0.15.0
pillow>=10.0.0

# Data & Math
numpy>=1.24.0
scipy>=1.11.0
faiss-cpu>=1.7.4  # Or faiss-gpu if available

# Utilities
pyyaml>=6.0
python-dotenv>=1.0.0
aiofiles>=23.0.0
```

### 11.2 Frontend Dependencies

```json
{
  "dependencies": {
    "next": "^14.0.0",
    "react": "^18.2.0",
    "react-dom": "^18.2.0",
    "typescript": "^5.0.0",
    "zustand": "^4.4.0",
    "d3": "^7.8.0",
    "@tanstack/react-query": "^5.0.0",
    "tailwindcss": "^3.3.0",
    "lucide-react": "^0.300.0"
  }
}
```

### 11.3 Environment Requirements

- Python 3.10+
- Node.js 18+
- GPU recommended for local Qwen (but not required)
- 16GB+ RAM recommended
- SSD for project storage

### 11.4 API Keys Required

- Anthropic API key (Claude)
- Google AI API key (Gemini)
- Replicate API key (Image generation)

---

## 12. Refinements & Addenda (Session 2)

The following specifications refine and extend the base architecture defined above.

### 12.1 External Prompt Template System

**Critical Design Decision:** All LLM prompts are stored as external `.md` files for refinement without code changes.

#### Prompt Directory Structure

```
prompts/
├── README.md                           # Documentation on prompt format and variables
│
├── extraction/                          # Context Engine parsing prompts
│   ├── entity_extraction.md            # Main entity extraction prompt
│   ├── relationship_inference.md       # Relationship detection
│   ├── state_detection.md              # Character/element state parsing
│   └── symbol_definitions.md           # Symbol reference for Qwen
│
├── generation/                          # Content generation prompts
│   ├── world_bible/
│   │   ├── world_from_pitch.md         # Generate world details from pitch
│   │   ├── character_generator.md      # Generate character profiles
│   │   ├── location_generator.md       # Generate location details
│   │   └── faction_generator.md        # Generate faction details
│   │
│   ├── narrative/
│   │   ├── initial_outline.md          # First pass narrative structure
│   │   ├── plot_point_inference.md     # Fill in missing plot points
│   │   ├── tension_evaluation.md       # Assess tension levels
│   │   └── conflict_detection.md       # Find narrative conflicts
│   │
│   └── story/
│       ├── episode_structure.md        # Break episode into scenes
│       ├── scene_writer.md             # Write full scene
│       ├── beat_expansion.md           # Expand summary to prose
│       ├── dialogue_writer.md          # Character dialogue
│       └── edit_section.md             # Apply user edits
│
├── visual/                              # Image generation prompts
│   ├── style_presets/
│   │   ├── live_action.md              # Photorealistic style base
│   │   ├── anime.md                    # Anime style base
│   │   ├── 3d_animation.md             # 3D render style base
│   │   └── 2d_animation.md             # 2D animation style base
│   │
│   ├── frame_prompt_compiler.md        # How to compile frame prompts
│   ├── character_sheet.md              # Character sheet generation
│   ├── location_directions.md          # N/S/E/W location generation
│   ├── motion_prompt.md                # Video motion descriptions
│   └── negative_prompts.md             # What to avoid in generation
│
├── analysis/                            # Analysis prompts
│   ├── appearance_from_image.md        # Gemini image analysis
│   ├── script_ingestion.md             # Parse uploaded scripts
│   └── temporal_inference.md           # Infer time progression
│
└── system/                              # System-level prompts
    ├── json_wrapper.md                 # Ensure JSON compliance
    └── error_recovery.md               # Handle malformed outputs
```

#### Prompt Template Format

Each `.md` file follows this standard format:

```markdown
# Prompt: [Name]

## Metadata
- **ID**: category.prompt_name
- **Model**: qwen_local | claude_opus | gemini_flash
- **Version**: 1.0
- **Last Updated**: YYYY-MM-DD

## Description
What this prompt does.

## Variables
| Variable | Type | Description | Required |
|----------|------|-------------|----------|
| `{variable_name}` | string | Description | Yes/No |

## System Prompt
```
The system prompt content with {variable} placeholders
```

## User Prompt
```
The user prompt content with {variable} placeholders
```

## Expected Output Format
```
Example of expected output
```

## Notes
Additional guidance for prompt refinement.
```

#### Prompt Loader Implementation

```python
# prompt_loader.py

class PromptLoader:
    """Loads and processes external prompt templates."""

    PROMPTS_DIR = Path("prompts")

    def __init__(self):
        self.cache = {}
        self._load_all_prompts()

    def get(self, prompt_id: str) -> dict:
        """Get prompt by ID (e.g., 'extraction.entity_extraction')"""
        return self.cache[prompt_id]

    def render(self, prompt_id: str, **variables) -> tuple[str, str]:
        """Render prompt with variables, returns (system, user)"""
        prompt = self.get(prompt_id)
        system = prompt["system_prompt"]
        user = prompt["user_prompt"]

        for var_name, var_value in variables.items():
            system = system.replace(f"{{{var_name}}}", str(var_value))
            user = user.replace(f"{{{var_name}}}", str(var_value))

        return system, user

    def reload(self, prompt_id: str = None):
        """Hot-reload prompts without restart"""
        pass
```

---

### 12.2 Qwen Symbol Definition Source

**How Qwen learns the symbolic notation:**

The symbol definitions are loaded from `prompts/extraction/symbol_definitions.md` and injected into Qwen's context at extraction time.

```
EXTRACTION REQUEST CONTEXT ASSEMBLY:
├── System Prompt (from prompt template)
│   └── Includes: {symbol_definitions} variable
│       └── Loaded from: prompts/extraction/symbol_definitions.md
├── Known entities in current scope
├── Temporal position
└── Text to parse
```

**symbol_definitions.md contains:**
- Element type symbols with meanings
- Relationship symbols with meanings
- State notation rules
- Output format examples

---

### 12.3 Image Reference Handling System

#### Auto-Labeler (`auto_labeler.py`)

Watches reference folders for new images and auto-labels them with subject ID and name.

```python
class AutoLabeler(FileSystemEventHandler):
    """
    Watches: assets/characters/, assets/locations/, assets/props/
    On new image: Adds label bar at bottom
    Label format: "{node_id} | {display_name}"
    Style: Black text, red background, single line
    """

    LABEL_STYLE = {
        "background": (255, 0, 0),      # Red
        "text_color": (0, 0, 0),         # Black
        "font_size": 24,
        "position": "bottom"
    }
```

#### Reference Resolution for Storyboard

```python
def resolve_frame_references(frame_data: dict) -> dict:
    """
    For each frame, resolve:
    - Character sheet paths (labeled versions)
    - Location image path (correct direction, labeled)
    - Prop image paths (labeled)

    Returns dict ready for image generation API.
    """
```

#### Image Generation Rules

All image generation prompts MUST include:
- Reference images for characters, locations, props present in frame
- Negative prompt preventing: "text, labels, tags, dialogue bubbles, speech bubbles, captions, watermarks, signatures, borders, frames, UI elements"

---

### 12.4 Temporal State Tracking System

#### Problem
Characters and elements change over time (aging, growth, injuries). Need to track state at different temporal positions.

#### Enhanced Node Data Structure

```python
NodeData = {
    # ... existing fields ...

    "temporal_states": {
        "S1E1B1": {
            "timestamp": "Year 1, Day 1",
            "age": 40,
            "height": "5'8\"",
            "appearance_notes": ["young", "unburdened"],
            "status": "healthy"
        },
        "S3E1B1": {
            "timestamp": "Year 61, Day 1",
            "age": 100,
            "height": "7'2\"",
            "appearance_notes": ["mature", "battle-scarred"],
            "status": "wounded"
        }
    },

    "temporal_formulas": {
        "height": {
            "type": "linear",
            "start_value": 68,
            "rate": 0.4,
            "max_value": 92,
            "unit": "inches"
        },
        "age": {
            "type": "linear",
            "start_value": 40,
            "rate": 1,
            "unit": "years"
        }
    }
}
```

#### Episode Time Tracking

```json
{
  "temporal_scope": {
    "in_world_start": "Year 40, Month 1, Day 1",
    "in_world_end": "Year 61, Month 6, Day 20",
    "duration": {"value": 21.5, "unit": "years"},
    "time_jumps": [
      {
        "after_scene": 3,
        "skip": {"value": 10, "unit": "years"},
        "narrative_reason": "Training montage"
      }
    ]
  }
}
```

#### Temporal Tracker

```python
class TemporalTracker:
    def get_state_at(self, node_id: str, temporal_position: str) -> dict:
        """Get interpolated state at any temporal position"""
        pass

    def format_for_prompt(self, node_id: str, temporal_position: str) -> str:
        """Format state for LLM/image prompt injection"""
        # "Kira (Year 61): 100 years old, 7'2\" tall, mature, battle-scarred"
        pass
```

---

### 12.5 Style System (World Bible Addition)

**Critical for visual consistency across all generated images.**

#### Style Schema (Added to world_bible.json)

```json
{
  "world": {
    "style": {
      "visual_type": "live_action|anime|3d_animation|2d_animation|comic|mixed",

      "style_preset": {
        "live_action": {
          "base_prompt": "photorealistic, cinematic lighting, film grain...",
          "camera_style": "handheld|steady|documentary",
          "color_grade": "natural|warm|desaturated"
        }
      },

      "custom_style_notes": "User-edited additional style details",

      "style_references": {
        "inspiration_works": ["Blade Runner", "Ghost in the Shell"],
        "color_palette": ["#1a1a2e", "#16213e", "#0f3460"],
        "mood_keywords": ["cyberpunk", "neon-noir"],
        "reference_images": ["style_ref_1.png"]
      },

      "generation_rules": {
        "always_include": "cinematic composition, detailed textures",
        "never_include": "cartoon, chibi, deformed, blurry",
        "aspect_ratio": "16:9",
        "lighting_preference": "dramatic side lighting, volumetric"
      }
    }
  }
}
```

#### Style Injection

All image prompts are compiled as:
```
{style_prefix} + {scene_content} + {style_suffix}
```

With negative prompts from `generation_rules.never_include`.

---

### 12.6 Retroactive Appearance Sync

**When reference images change, appearance data must update.**

#### Appearance Sync System

```python
class AppearanceSync:
    def sync_from_image(self, node_id: str, image_path: str) -> dict:
        """
        1. Send image to Gemini Flash for analysis
        2. Extract: height, build, race/species, age, features
        3. Compare to existing appearance data
        4. Update world_bible if changes detected
        5. Trigger ripple adaptation for dependent elements
        """
        pass
```

Uses prompt: `prompts/analysis/appearance_from_image.md`

---

### 12.7 Enhanced Appearance Schema

**Added fields for comprehensive character description:**

```json
{
  "appearance": {
    "physical": {
      "height": {"value": 68, "unit": "inches", "display": "5'8\""},
      "build": "athletic",
      "weight_class": "medium"
    },

    "species": {
      "type": "alien|human|hybrid|other",
      "species_name": "Kethrani",
      "subspecies": null
    },

    "race_ethnicity": {
      "primary": "Northern Kethrani",
      "skin_tone": "blue-gray",
      "cultural_markers": ["facial ridges", "bioluminescent markings"]
    },

    "age": {
      "chronological": 40,
      "apparent": 25,
      "lifespan_context": "Kethrani live ~300 years"
    },

    "face": {
      "shape": "angular",
      "eyes": {"color": "violet", "shape": "almond", "special": "vertical pupils"},
      "features": ["high cheekbones", "pointed chin"]
    },

    "distinguishing_features": [
      "Bioluminescent spots along temples",
      "Scar across right shoulder (acquired S2E4)"
    ],

    "image_refs": {
      "character_sheet": "path/to/sheet_labeled.png",
      "portrait": "path/to/portrait_labeled.png",
      "expressions": ["neutral.png", "angry.png"]
    },

    "last_synced": "2024-12-20T10:30:00Z",
    "sync_source": "character_sheet"
  }
}
```

---

### 12.8 Visual Script Full Prompt Structure

**Frames contain complete, image-ready prompt data:**

```json
{
  "frames": [
    {
      "frame_id": "1.03.cA",

      "image_prompt": {
        "scene_description": "Interior of dimly lit alien tavern",

        "character_placement": [
          {
            "character": "Kira",
            "position": "center-left, seated at bar",
            "action": "turning head sharply toward entrance",
            "expression": "suspicious, alert",
            "temporal_state": "S1E3 - age 42, height 5'9\""
          }
        ],

        "location_details": {
          "setting": "Nexus Station Cantina",
          "direction": "north",
          "lighting": "neon purple and blue, backlit smoke"
        },

        "camera": {
          "shot_type": "medium",
          "angle": "slight low angle",
          "movement": "static"
        },

        "mood": "tension building, anticipation"
      }
    }
  ]
}
```

#### Prompt Compiler

Compiles frame data + style + temporal states into final image prompt string.

---

### 12.9 Mathematical Tempo Projection

**Narrative rhythm is formula-driven for natural pacing.**

#### Tempo Projector

```python
class TempoProjector:
    STRUCTURES = {
        "three_act": {"climax_position": 0.85},
        "five_act": {"climax_position": 0.60},
        "hero_journey": {"stages": 12, "climax_position": 0.75}
    }

    def generate_tension_curve(self, num_episodes: int,
                               structure: str,
                               num_seasons: int) -> np.ndarray:
        """
        Generate mathematical tension curve combining:
        - Rising action (sigmoid)
        - Episode oscillation (per-episode mini-arcs)
        - Season oscillation (season builds to climax)

        Returns array of tension values (1-10) for each beat.
        """
        pass

    def place_plot_points(self, tension_curve: np.ndarray) -> list[dict]:
        """
        Determine optimal placement for:
        - Inciting incident (first significant rise)
        - Midpoint (peak near middle)
        - Climax (highest peak in final quarter)
        - Additional beats at other peaks
        """
        pass
```

Plot point POSITIONS and TENSION VALUES are mathematically determined.
Plot point CONTENT is LLM-generated to fit those positions.

---

### 12.10 Lucid Lines UI Clarification

**Single page with layered visualization, NOT multiple separate pages.**

```
┌──────────────────────────────────────────────────────────────────────┐
│                       LUCID LINES (Single Page)                      │
├──────────────────────────────────────────────────────────────────────┤
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │                    GRAPH CANVAS                                 │ │
│  │  All narrative lines rendered on ONE canvas, layered            │ │
│  │  - Non-selected lines: muted (low opacity, thin)               │ │
│  │  - Selected line: highlighted (full opacity, thick, points)    │ │
│  │                                                                 │ │
│  │  [Hover point] → Inline PlotPointCard appears                  │ │
│  │  [Click point] → Opens PlotPointEditor modal                   │ │
│  └────────────────────────────────────────────────────────────────┘ │
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │ NARRATIVE SELECTOR (toggle visibility/highlight)               │ │
│  │ [●] Main Arc: Redemption (Blue) [Selected/Highlighted]         │ │
│  │ [○] Subplot: Romance (Pink) [Visible/Muted]                    │ │
│  │ [○] Character Arc: Elena (Purple) [Visible/Muted]              │ │
│  └────────────────────────────────────────────────────────────────┘ │
│  Scope: [Series] [Season ▼] [Episode]     Zoom: [────●────]        │
└──────────────────────────────────────────────────────────────────────┘
```

**Component Structure:**
```
LucidLinesPage.tsx              # Single page container
├── GraphCanvas.tsx             # D3/Canvas - renders ALL lines
│   ├── (internal) NarrativeLine rendering
│   └── (internal) PlotPointMarker rendering
├── PlotPointCard.tsx           # Popup on hover
├── NarrativeSelector.tsx       # Bottom toggle panel
├── ScopeControls.tsx           # Scope and zoom
└── PlotPointEditor.tsx         # Full modal for editing
```

---

### 12.11 Updated File Structure

```
lucid-lines-ai/
├── prompts/                            # NEW: External prompt templates
│   ├── extraction/
│   ├── generation/
│   ├── visual/
│   ├── analysis/
│   └── system/
│
├── src/
│   ├── backend/
│   │   ├── handlers/
│   │   │   ├── llm_handler.py
│   │   │   ├── image_handler.py
│   │   │   ├── json_wrapper.py
│   │   │   └── prompt_loader.py        # NEW
│   │   │
│   │   ├── engines/
│   │   │   ├── context_engine/
│   │   │   ├── narrative_outline.py
│   │   │   ├── story_writer.py
│   │   │   ├── visual_script.py
│   │   │   ├── ripple_adaptation.py
│   │   │   ├── tempo_projector.py      # NEW
│   │   │   └── temporal_tracker.py     # NEW
│   │   │
│   │   ├── services/
│   │   │   ├── auto_labeler.py         # NEW
│   │   │   ├── appearance_sync.py      # NEW
│   │   │   └── prompt_compiler.py      # NEW
│   │   │
│   │   └── ...
│   │
│   └── frontend/
│       └── components/
│           └── LucidLines/
│               ├── LucidLinesPage.tsx  # Single page (renamed)
│               ├── GraphCanvas.tsx
│               ├── PlotPointCard.tsx
│               ├── NarrativeSelector.tsx
│               ├── ScopeControls.tsx
│               └── PlotPointEditor.tsx
│
└── ...
```

---

## Document Control

**Version:** 3.0
**Last Updated:** 2024-12-20
**Status:** Development Specification (Refined)
**Author:** Development Team Lead

### Revision History
| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2024-12-20 | Initial architecture |
| 2.0 | 2024-12-20 | Context Engine three-layer system |
| 3.0 | 2024-12-20 | External prompts, temporal tracking, style system, appearance sync, tempo projection, UI clarification |

---

*This document is the authoritative source for Lucid Lines AI system design. All implementation decisions should align with the specifications herein. Deviations require documentation in the collaboration log (collab.md) with rationale.*
