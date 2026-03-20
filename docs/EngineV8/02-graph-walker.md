# 02 — Graph Walker

## Overview

The Graph Walker is an Opus-powered refinement pass that transforms raw co-occurrence edges into semantically typed, context-rich relationships. It loads the full graph from the database, groups edges by shared scenes, batches them into LLM calls (~20 edges per call), and upserts the refined results back to `graphEdges`.

## Why Opus

Edge refinement requires deep narrative reasoning — distinguishing `conflict` from `aversion`, assigning tension scores that reflect story arc, and writing narrative context sentences that capture relationship dynamics. This is a task where model quality directly impacts downstream prompt composition and chronograph accuracy. We use `claude-opus-4-6` with adaptive thinking enabled.

## Process

### Step 1: Load Graph

```typescript
async function loadGraph(sourceId: string): Promise<{
  nodes: GraphNode[];
  edges: GraphEdge[];
}> {
  const nodes = await db
    .select()
    .from(graphNodes)
    .where(eq(graphNodes.sourceId, sourceId));
  const edges = await db
    .select()
    .from(graphEdges)
    .where(eq(graphEdges.sourceId, sourceId));
  return { nodes, edges };
}
```

### Step 2: Group Edges by Shared Scenes

Edges that share scene indices are grouped together because Opus needs scene context to reason about relationships. Grouping reduces redundant context in prompts.

```typescript
function groupEdgesByScene(edges: GraphEdge[]): Map<string, GraphEdge[]> {
  const groups = new Map<string, GraphEdge[]>();
  for (const edge of edges) {
    const key = edge.sceneIndices.sort().join(",");
    const group = groups.get(key) ?? [];
    group.push(edge);
    groups.set(key, group);
  }
  return groups;
}
```

### Step 3: Build Batches

Target approximately 20 edges per batch. Merge scene groups until the batch reaches the target size.

```typescript
function buildBatches(
  groups: Map<string, GraphEdge[]>,
  targetSize: number = 20
): GraphEdge[][] {
  const batches: GraphEdge[][] = [];
  let current: GraphEdge[] = [];

  for (const [, group] of groups) {
    if (current.length + group.length > targetSize && current.length > 0) {
      batches.push(current);
      current = [];
    }
    current.push(...group);
  }
  if (current.length > 0) batches.push(current);

  return batches;
}
```

### Step 4: Opus Refinement Call

Each batch is sent to Opus with:
- The edges to refine (fromNode name, toNode name, current edgeType, weight, sceneIndices)
- Node metadata for all nodes referenced in the batch
- Breadcrumb RAG context for each edge pair (see [07-breadcrumb-rag](07-breadcrumb-rag.md))

#### Prompt Template

```
You are refining relationship edges in a narrative graph extracted from a script.

## Nodes in this batch
{{#each batchNodes}}
- {{name}} ({{entityType}}): {{JSON.stringify(metadata)}}
{{/each}}

## Source text context
{{breadcrumbContext}}

## Edges to refine
{{#each batchEdges}}
{{@index}}. {{fromNode.name}} → {{toNode.name}}
   Current type: {{edgeType}} | Weight: {{weight}} | Scenes: {{sceneIndices}}
{{/each}}

For each edge, return a JSON array with one object per edge:
{
  "edgeIndex": <number>,
  "edgeType": "<confirmed or corrected type>",
  "narrativeContext": "<1-2 sentence description of this relationship>",
  "tensionScore": <float 0.0-1.0>,
  "suggestedNewEdges": [
    {
      "fromNodeName": "<name>",
      "toNodeName": "<name>",
      "edgeType": "<type>",
      "narrativeContext": "<description>",
      "tensionScore": <float>
    }
  ]
}

Rules:
- edgeType must be one of: co-occurrence, dialogue, possession, containment, authority, conflict, kinship, alliance, aversion
- tensionScore 0.0 = completely neutral, 1.0 = peak narrative conflict
- narrativeContext should ground the relationship in specific script events
- Only suggest new edges for relationships clearly evidenced in the source text
- suggestedNewEdges may be empty
```

#### API Call Configuration

```typescript
const response = await anthropic.messages.create({
  model: "claude-opus-4-6",
  max_tokens: 16000,
  thinking: {
    type: "enabled",
    budget_tokens: 10000,
  },
  messages: [
    { role: "user", content: batchPrompt },
  ],
});
```

### Step 5: Parse and Upsert

Parse the Opus response JSON array. For each refined edge:

1. **Update existing edge** — set `edgeType`, `narrativeContext`, `tensionScore` via upsert on `(sourceId, fromNodeId, toNodeId, edgeType)`.
2. **Insert suggested new edges** — resolve node names to IDs, create new `graphEdge` records. If the suggested edge already exists (same source + from + to + type), skip it.

```typescript
async function upsertRefinedEdge(
  sourceId: string,
  edge: GraphEdge,
  refinement: RefinedEdge
): Promise<void> {
  await db
    .update(graphEdges)
    .set({
      edgeType: refinement.edgeType,
      narrativeContext: refinement.narrativeContext,
      tensionScore: refinement.tensionScore,
    })
    .where(eq(graphEdges.id, edge.id));
}

async function insertSuggestedEdge(
  sourceId: string,
  suggestion: SuggestedEdge,
  nodeMap: Map<string, string> // name → nodeId
): Promise<void> {
  const fromNodeId = nodeMap.get(suggestion.fromNodeName);
  const toNodeId = nodeMap.get(suggestion.toNodeName);
  if (!fromNodeId || !toNodeId) return; // skip unresolvable

  await db.insert(graphEdges).values({
    sourceId,
    fromNodeId,
    toNodeId,
    edgeType: suggestion.edgeType,
    weight: 1.0,
    sceneIndices: [],
    narrativeContext: suggestion.narrativeContext,
    tensionScore: suggestion.tensionScore,
  }).onConflictDoNothing();
}
```

## Error Handling

| Scenario | Behavior |
|----------|----------|
| Opus returns malformed JSON | Retry once with a stricter prompt suffix. If still invalid, log and skip the batch. |
| Opus suggests an edge type not in the enum | Fall back to `co-occurrence`. |
| Node name in suggested edge doesn't match any node | Skip that suggested edge. |
| API rate limit / timeout | Exponential backoff, max 3 retries per batch. |
| Batch too large for context window | Split batch in half and retry both halves. |

## Performance Estimates

| Metric | Value |
|--------|-------|
| Edges per batch | ~20 |
| Avg tokens per batch prompt | ~3,000–5,000 |
| Avg tokens per response | ~2,000–4,000 |
| Thinking budget | 10,000 tokens |
| Batches for a 100-entity graph | ~15–25 |
| Total Opus calls for a typical script | 15–25 |

## Idempotency

Re-running the Graph Walker on the same graph is safe. Existing edges are updated in place (upsert), and suggested edges use `onConflictDoNothing`. The only side effect of a re-run is potentially different `narrativeContext` and `tensionScore` values if the model produces different outputs — this is expected and acceptable.
