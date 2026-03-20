# 04 — Chronograph Tension

## Overview

The chronograph maps narrative tension across the timeline of a script. EngineV8 replaces the current heuristic-based thread intensity scoring with a graph-derived formula that reads tension directly from refined edge data. Each data point on the chronograph is enriched with a composite tension score, a list of active edges, and an anchor point reference.

## Thread Intensity Formula

```
threadIntensity = graphTension * 0.5 + dialogueRatio * 0.3 + mentionDensity * 0.2
```

### Components

| Component | Weight | Definition | Range |
|-----------|--------|------------|-------|
| `graphTension` | 0.5 | Average `tensionScore` of all active edges at this point | 0.0–1.0 |
| `dialogueRatio` | 0.3 | Fraction of the point's text that is dialogue (vs. action/description) | 0.0–1.0 |
| `mentionDensity` | 0.2 | Count of entity mentions in the point normalized by point text length | 0.0–1.0 |

### graphTension Calculation

```typescript
function computeGraphTension(
  sourceId: string,
  pointIndex: number,
  activeNodeIds: string[],
  edges: GraphEdge[]
): number {
  // Filter edges: both endpoints active, edge covers this scene
  const activeEdges = edges.filter(
    (e) =>
      activeNodeIds.includes(e.fromNodeId) &&
      activeNodeIds.includes(e.toNodeId) &&
      (e.sceneIndices.length === 0 || e.sceneIndices.includes(pointIndex))
  );

  if (activeEdges.length === 0) return 0;

  const sum = activeEdges.reduce((acc, e) => acc + e.tensionScore, 0);
  return sum / activeEdges.length;
}
```

### dialogueRatio Calculation

```typescript
function computeDialogueRatio(pointText: string): number {
  const lines = pointText.split("\n").filter((l) => l.trim().length > 0);
  if (lines.length === 0) return 0;

  // Dialogue lines typically start with a character name in caps followed by ':'
  // or are enclosed in quotes. Adjust regex to match script format.
  const dialoguePattern = /^[A-Z][A-Z\s]+:|^"/;
  const dialogueLines = lines.filter((l) => dialoguePattern.test(l.trim()));

  return dialogueLines.length / lines.length;
}
```

### mentionDensity Calculation

```typescript
function computeMentionDensity(
  pointText: string,
  entityNames: string[]
): number {
  const textLength = pointText.length;
  if (textLength === 0) return 0;

  let mentionCount = 0;
  for (const name of entityNames) {
    const regex = new RegExp(escapeRegex(name), "gi");
    const matches = pointText.match(regex);
    mentionCount += matches ? matches.length : 0;
  }

  // Normalize: assume ~1 mention per 200 chars is density 1.0
  const raw = mentionCount / (textLength / 200);
  return Math.min(raw, 1.0);
}
```

## Enriched Data Point

Each point on the chronograph timeline produces an enriched data point:

```typescript
interface ChronographDataPoint {
  /** Index of the point/scene in the script */
  pointIndex: number;

  /** Source ID (script) */
  sourceId: string;

  /** Thread ID this point belongs to */
  threadId: string;

  /** Composite tension score (0.0–1.0) */
  tensionScore: number;

  /** Individual components for debugging / UI breakdown */
  components: {
    graphTension: number;
    dialogueRatio: number;
    mentionDensity: number;
  };

  /** IDs of graphEdges active at this point */
  activeEdges: string[];

  /** The anchor point ID linking to pointEntityPresence */
  anchorPointId: string;

  /** Timestamp or position for timeline rendering */
  position: number;
}
```

## Computation Pipeline

```
For each thread:
  For each point in thread:
    1. Load active entities from pointEntityPresence
    2. Map entities → graphNodes → activeNodeIds
    3. Query graphEdges where both endpoints in activeNodeIds
    4. Filter edges to those covering this pointIndex
    5. Compute graphTension = avg(tensionScore)
    6. Compute dialogueRatio from point text
    7. Compute mentionDensity from point text + entity names
    8. threadIntensity = graphTension*0.5 + dialogueRatio*0.3 + mentionDensity*0.2
    9. Store enriched data point
```

```typescript
async function computeChronograph(
  sourceId: string,
  thread: Thread,
  allEdges: GraphEdge[],
  nodeMap: Map<string, GraphNode>
): Promise<ChronographDataPoint[]> {
  const dataPoints: ChronographDataPoint[] = [];

  for (const point of thread.points) {
    const activeNodeIds = await getActiveNodeIds(sourceId, point.index);
    const activeEdges = filterActiveEdges(allEdges, activeNodeIds, point.index);
    const entityNames = activeNodeIds
      .map((id) => nodeMap.get(id)?.name)
      .filter(Boolean) as string[];

    const graphTension = computeGraphTension(
      sourceId, point.index, activeNodeIds, allEdges
    );
    const dialogueRatio = computeDialogueRatio(point.text);
    const mentionDensity = computeMentionDensity(point.text, entityNames);

    const tensionScore =
      graphTension * 0.5 + dialogueRatio * 0.3 + mentionDensity * 0.2;

    dataPoints.push({
      pointIndex: point.index,
      sourceId,
      threadId: thread.id,
      tensionScore,
      components: { graphTension, dialogueRatio, mentionDensity },
      activeEdges: activeEdges.map((e) => e.id),
      anchorPointId: point.id,
      position: point.index,
    });
  }

  return dataPoints;
}
```

## Visualization Notes

The chronograph renders as a line chart with:

- **X-axis:** Point index (scene position in script)
- **Y-axis:** Composite tension score (0.0–1.0)
- **Line color:** Mapped from tension — green (< 0.3), amber (0.3–0.6), red (> 0.6)
- **Hover tooltip:** Shows component breakdown (graphTension, dialogueRatio, mentionDensity) and lists active edge descriptions
- **Click action:** Opens the point detail view with full entity presence and edge list

## Edge Cases

| Scenario | Handling |
|----------|----------|
| Point has no active entities | All components are 0; tensionScore = 0 |
| Point has entities but no edges between them | graphTension = 0; dialogueRatio and mentionDensity still computed |
| Thread has a single point | Data point is computed normally; no interpolation needed |
| Edge tensionScore is null/undefined | Treated as 0.0 in the average |
| Entity name is a common word (e.g., "Rose") | mentionDensity may be inflated; mitigated by normalization cap at 1.0 |

## Comparison with Previous Approach

| Aspect | Previous | EngineV8 |
|--------|----------|----------|
| Tension source | Heuristic keyword counting | Graph edge tensionScore from Opus |
| Relationship awareness | None | Full edge context (conflict, alliance, etc.) |
| Debugging | Opaque score | Component breakdown + active edge IDs |
| Re-computability | Requires re-processing text | Read graph, compute deterministically |
