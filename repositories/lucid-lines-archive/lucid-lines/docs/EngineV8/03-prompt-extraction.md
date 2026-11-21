# 03 — Prompt Extraction

## Overview

Prompt Extraction converts the semantic graph into structured image prompts. For each anchor point (scene), the system queries `pointEntityPresence` to identify which entities are active, loads their `graphNodes` and connecting `graphEdges`, and composes a prompt with five sections: Setting, Characters, Dynamics, Mood, and Glyph suffix.

## Why Graph-Driven Prompts

The current pipeline builds image prompts by reading flat entity rows and presence records independently. This loses relational context: who is allied, who is in conflict, what props are being carried, which location contains the scene. Graph-driven prompts produce more coherent, narratively grounded image descriptions because they read relationships directly from the refined graph.

## Query Pipeline

### Step 1: Identify Active Entities

For a given point (scene index), query all entities present:

```typescript
async function getActiveEntities(
  sourceId: string,
  pointIndex: number
): Promise<GraphNode[]> {
  // Get entity IDs from pointEntityPresence
  const presences = await db
    .select()
    .from(pointEntityPresence)
    .where(
      and(
        eq(pointEntityPresence.sourceId, sourceId),
        eq(pointEntityPresence.pointIndex, pointIndex)
      )
    );

  const entityIds = presences.map((p) => p.entityId);

  // Load corresponding graph nodes
  return db
    .select()
    .from(graphNodes)
    .where(
      and(
        eq(graphNodes.sourceId, sourceId),
        inArray(graphNodes.entityId, entityIds)
      )
    );
}
```

### Step 2: Load Active Edges

Retrieve all edges where both endpoints are in the active node set:

```typescript
async function getActiveEdges(
  sourceId: string,
  activeNodeIds: string[],
  pointIndex: number
): Promise<GraphEdge[]> {
  const allEdges = await db
    .select()
    .from(graphEdges)
    .where(
      and(
        eq(graphEdges.sourceId, sourceId),
        inArray(graphEdges.fromNodeId, activeNodeIds),
        inArray(graphEdges.toNodeId, activeNodeIds)
      )
    );

  // Filter to edges active in this scene
  return allEdges.filter(
    (e) => e.sceneIndices.length === 0 || e.sceneIndices.includes(pointIndex)
  );
}
```

### Step 3: Compose Prompt Sections

The prompt is assembled deterministically from graph data. No LLM call is needed at this stage.

## Prompt Structure

### Setting

Derived from location nodes active in the scene.

```typescript
function composeSetting(locationNodes: GraphNode[]): string {
  if (locationNodes.length === 0) return "";

  return locationNodes
    .map((node) => {
      const meta = node.metadata as LocationMetadata;
      const parts = [
        meta.setting_type,
        meta.atmosphere ? `atmosphere: ${meta.atmosphere}` : null,
        meta.time_of_day ? `time: ${meta.time_of_day}` : null,
        meta.architecture,
        meta.sensory_details,
      ].filter(Boolean);
      return `${node.name}: ${parts.join(", ")}`;
    })
    .join(". ");
}
```

**Example output:**
```
Victorian study: indoor, atmosphere: tense and claustrophobic, time: evening,
oak-paneled walls with gas lamps, smell of pipe tobacco and old leather
```

### Characters

Derived from character nodes. Each character block includes body, head/face, clothing, and posture from the node metadata.

```typescript
function composeCharacters(characterNodes: GraphNode[]): string {
  return characterNodes
    .map((node) => {
      const meta = node.metadata as CharacterMetadata;
      const fields = [
        meta.body ? `body: ${meta.body}` : null,
        meta.head_face ? `face: ${meta.head_face}` : null,
        meta.clothing ? `clothing: ${meta.clothing}` : null,
        meta.posture ? `posture: ${meta.posture}` : null,
      ].filter(Boolean);
      return `[${node.name}] ${fields.join("; ")}`;
    })
    .join("\n");
}
```

**Example output:**
```
[Detective Harlow] body: tall, lean, mid-40s; face: sharp jaw, deep-set eyes,
thin scar on left cheek; clothing: rumpled trench coat, loosened tie;
posture: leaning forward, hands on desk
[Mrs. Ashworth] body: petite, early 60s; face: silver hair pinned up, reading
glasses on nose chain; clothing: dark mourning dress with pearl brooch;
posture: seated upright, hands folded
```

### Dynamics

Derived from active edges. Each edge's `narrativeContext` is included, grouped by relationship type.

```typescript
function composeDynamics(
  edges: GraphEdge[],
  nodeMap: Map<string, GraphNode>
): string {
  const grouped = groupBy(edges, (e) => e.edgeType);
  const sections: string[] = [];

  for (const [type, typeEdges] of Object.entries(grouped)) {
    const lines = typeEdges
      .filter((e) => e.narrativeContext)
      .map((e) => {
        const from = nodeMap.get(e.fromNodeId)!.name;
        const to = nodeMap.get(e.toNodeId)!.name;
        return `${from} ↔ ${to}: ${e.narrativeContext}`;
      });
    if (lines.length > 0) {
      sections.push(`[${type}]\n${lines.join("\n")}`);
    }
  }

  return sections.join("\n\n");
}
```

**Example output:**
```
[conflict]
Detective Harlow <-> Mrs. Ashworth: Harlow suspects Ashworth of concealing
evidence about her husband's death; she deflects with practiced composure.

[possession]
Mrs. Ashworth -> Pearl Brooch: The brooch was her husband's last gift,
now worn as armor against grief and suspicion.
```

### Mood

Computed from aggregate tension scores of active edges plus location atmosphere.

```typescript
function composeMood(
  edges: GraphEdge[],
  locationNodes: GraphNode[]
): string {
  const tensions = edges
    .map((e) => e.tensionScore)
    .filter((t) => t > 0);

  const avgTension =
    tensions.length > 0
      ? tensions.reduce((a, b) => a + b, 0) / tensions.length
      : 0;

  const tensionLabel =
    avgTension > 0.7 ? "high tension" :
    avgTension > 0.4 ? "moderate tension" :
    avgTension > 0.1 ? "low tension" : "neutral";

  const atmospheres = locationNodes
    .map((n) => (n.metadata as LocationMetadata).atmosphere)
    .filter(Boolean);

  const parts = [tensionLabel, ...atmospheres].filter(Boolean);
  return `Mood: ${parts.join(", ")}`;
}
```

**Example output:**
```
Mood: high tension, tense and claustrophobic
```

### Glyph Suffix

A fixed suffix appended to every prompt for consistent style control. The suffix is configurable per project but defaults to:

```
Style: cinematic illustration, detailed character rendering, dramatic lighting,
narrative composition. No text overlays.
```

## Full Prompt Assembly

```typescript
function assemblePrompt(
  pointIndex: number,
  locationNodes: GraphNode[],
  characterNodes: GraphNode[],
  edges: GraphEdge[],
  nodeMap: Map<string, GraphNode>,
  glyphSuffix: string
): string {
  const sections = [
    `# Scene ${pointIndex}`,
    "",
    "## Setting",
    composeSetting(locationNodes),
    "",
    "## Characters",
    composeCharacters(characterNodes),
    "",
    "## Dynamics",
    composeDynamics(edges, nodeMap),
    "",
    composeMood(edges, locationNodes),
    "",
    glyphSuffix,
  ];

  return sections.filter((s) => s !== undefined).join("\n");
}
```

## Output Format

The assembled prompt is stored back into the point's `imagePrompt` field and is ready for consumption by an image generation API (DALL-E, Midjourney, Flux, etc.).

```typescript
interface PointImagePrompt {
  pointIndex: number;
  sourceId: string;
  prompt: string;
  activeNodeIds: string[];
  activeEdgeIds: string[];
  avgTensionScore: number;
}
```

## Edge Cases

| Scenario | Handling |
|----------|----------|
| No location nodes in scene | Setting section is omitted |
| No character nodes (establishing shot) | Characters section is omitted; Dynamics reduced to prop/location edges |
| No edges between active nodes | Dynamics section is omitted; Mood defaults to location atmosphere only |
| Edge has null narrativeContext | Edge is skipped in Dynamics but still contributes to Mood tension |
| Multiple locations in one scene | All locations listed in Setting, comma-separated |
