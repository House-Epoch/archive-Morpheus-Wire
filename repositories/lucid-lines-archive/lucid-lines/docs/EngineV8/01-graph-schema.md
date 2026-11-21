# 01 — Graph Schema

## Overview

EngineV8 introduces two new tables — `graphNodes` and `graphEdges` — that form the persistent semantic graph. These tables live alongside the existing entity tables (`characters`, `locations`, `props`) and reference them via foreign keys. The graph is stored in a per-project SQLite database managed by Drizzle ORM with better-sqlite3.

## Tables

### graphNodes

Each node represents a single extracted entity anchored to a specific source (script).

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `text` (UUID) | PK | Unique node identifier |
| `sourceId` | `text` (UUID) | FK → `sources.id`, NOT NULL | The script/source this node belongs to |
| `entityId` | `text` (UUID) | FK → entity table, NOT NULL | Reference to the entity record (character, location, or prop) |
| `entityType` | `text` | NOT NULL, enum: `character` \| `location` \| `prop` | Discriminator for the entity table |
| `name` | `text` | NOT NULL | Display name (denormalized from entity for fast graph queries) |
| `importance` | `real` | NOT NULL, default 0.0 | Normalized importance score (0.0–1.0) |
| `sceneCount` | `integer` | NOT NULL, default 0 | Number of scenes/points this entity appears in |
| `dialogueCount` | `integer` | NOT NULL, default 0 | Number of dialogue lines attributed to this entity |
| `metadata` | `text` (JSON) | NOT NULL, default `'{}'` | Snapshot of entity-specific fields (see below) |
| `createdAt` | `text` | NOT NULL, default `CURRENT_TIMESTAMP` | Row creation time |

**Indexes:**
- `idx_graphNodes_sourceId` on `sourceId`
- `idx_graphNodes_entityId` on `entityId`
- `idx_graphNodes_entityType` on `entityType`
- Unique constraint on `(sourceId, entityId)`

**Metadata field contents by entityType:**

| entityType | Fields snapshotted |
|------------|--------------------|
| `character` | `body`, `head_face`, `clothing`, `posture`, `personality`, `role`, `age_range`, `gender`, `distinctive_features`, `voice_quality` |
| `location` | `setting_type`, `atmosphere`, `time_of_day`, `architecture`, `sensory_details` |
| `prop` | `physical_description`, `symbolic_meaning`, `material`, `size`, `condition` |

### graphEdges

Each edge represents a typed relationship between two nodes, scoped to specific scenes.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `text` (UUID) | PK | Unique edge identifier |
| `sourceId` | `text` (UUID) | FK → `sources.id`, NOT NULL | The script/source this edge belongs to |
| `fromNodeId` | `text` (UUID) | FK → `graphNodes.id`, NOT NULL | Origin node |
| `toNodeId` | `text` (UUID) | FK → `graphNodes.id`, NOT NULL | Target node |
| `edgeType` | `text` | NOT NULL | Relationship type (see enum below) |
| `weight` | `real` | NOT NULL, default 1.0 | Co-occurrence or relationship strength |
| `sceneIndices` | `text` (JSON int[]) | NOT NULL, default `'[]'` | Array of scene/point indices where this edge is active |
| `narrativeContext` | `text` | default `NULL` | 1–2 sentence description of the relationship in narrative terms |
| `tensionScore` | `real` | default 0.0 | Tension level of this relationship (0.0 = neutral, 1.0 = peak conflict) |
| `createdAt` | `text` | NOT NULL, default `CURRENT_TIMESTAMP` | Row creation time |

**Indexes:**
- `idx_graphEdges_sourceId` on `sourceId`
- `idx_graphEdges_fromNodeId` on `fromNodeId`
- `idx_graphEdges_toNodeId` on `toNodeId`
- `idx_graphEdges_edgeType` on `edgeType`
- Unique constraint on `(sourceId, fromNodeId, toNodeId, edgeType)`

### Edge Type Enum

| Value | Meaning | Typical node pairs |
|-------|---------|--------------------|
| `co-occurrence` | Entities appear in the same scene | any ↔ any |
| `dialogue` | One entity speaks to or about another | character ↔ character |
| `possession` | Entity owns or carries another | character → prop |
| `containment` | Entity is located within another | prop → location, character → location |
| `authority` | One entity has power over another | character → character |
| `conflict` | Active opposition or antagonism | character ↔ character |
| `kinship` | Family or blood relationship | character ↔ character |
| `alliance` | Cooperative or supportive bond | character ↔ character |
| `aversion` | Dislike, fear, or avoidance (non-active) | character ↔ any |

## Drizzle ORM Schema

```typescript
// src/db/schema/graph.ts
import { sqliteTable, text, real, integer } from "drizzle-orm/sqlite-core";
import { sql } from "drizzle-orm";
import { v4 as uuid } from "uuid";

export const graphNodes = sqliteTable("graphNodes", {
  id: text("id").primaryKey().$defaultFn(() => uuid()),
  sourceId: text("sourceId").notNull(),
  entityId: text("entityId").notNull(),
  entityType: text("entityType", {
    enum: ["character", "location", "prop"],
  }).notNull(),
  name: text("name").notNull(),
  importance: real("importance").notNull().default(0.0),
  sceneCount: integer("sceneCount").notNull().default(0),
  dialogueCount: integer("dialogueCount").notNull().default(0),
  metadata: text("metadata", { mode: "json" }).notNull().default("{}"),
  createdAt: text("createdAt")
    .notNull()
    .default(sql`CURRENT_TIMESTAMP`),
});

export const graphEdges = sqliteTable("graphEdges", {
  id: text("id").primaryKey().$defaultFn(() => uuid()),
  sourceId: text("sourceId").notNull(),
  fromNodeId: text("fromNodeId")
    .notNull()
    .references(() => graphNodes.id),
  toNodeId: text("toNodeId")
    .notNull()
    .references(() => graphNodes.id),
  edgeType: text("edgeType", {
    enum: [
      "co-occurrence",
      "dialogue",
      "possession",
      "containment",
      "authority",
      "conflict",
      "kinship",
      "alliance",
      "aversion",
    ],
  }).notNull(),
  weight: real("weight").notNull().default(1.0),
  sceneIndices: text("sceneIndices", { mode: "json" }).notNull().default("[]"),
  narrativeContext: text("narrativeContext"),
  tensionScore: real("tensionScore").default(0.0),
  createdAt: text("createdAt")
    .notNull()
    .default(sql`CURRENT_TIMESTAMP`),
});
```

## TypeScript Types

```typescript
// src/db/types/graph.ts
export type EdgeType =
  | "co-occurrence"
  | "dialogue"
  | "possession"
  | "containment"
  | "authority"
  | "conflict"
  | "kinship"
  | "alliance"
  | "aversion";

export type EntityType = "character" | "location" | "prop";

export interface GraphNode {
  id: string;
  sourceId: string;
  entityId: string;
  entityType: EntityType;
  name: string;
  importance: number;
  sceneCount: number;
  dialogueCount: number;
  metadata: Record<string, unknown>;
  createdAt: string;
}

export interface GraphEdge {
  id: string;
  sourceId: string;
  fromNodeId: string;
  toNodeId: string;
  edgeType: EdgeType;
  weight: number;
  sceneIndices: number[];
  narrativeContext: string | null;
  tensionScore: number;
  createdAt: string;
}
```

## Graph Build Process

1. **After entity extraction completes**, iterate over all extracted entities for the source.
2. **Create a `graphNode`** for each entity. Populate `metadata` with the entity's current field values.
3. **Compute `sceneCount` and `dialogueCount`** from `pointEntityPresence` records.
4. **Create `graphEdge` records** for every pair of entities that co-occur in at least one scene. Initial `edgeType` is `co-occurrence`, `weight` is the count of shared scenes, `sceneIndices` is the list of shared point indices.
5. **Pass edges to Graph Walker** (see [02-graph-walker](02-graph-walker.md)) for Opus refinement.

## Migration Notes

- Tables are additive. No existing tables are modified.
- The `metadata` JSON field is a denormalized snapshot — it is populated at graph build time and may become stale if entity records are later edited. Re-running Graph Build refreshes it.
- SQLite JSON functions (`json_extract`, `json_each`) can be used for ad-hoc queries on `metadata` and `sceneIndices`.
