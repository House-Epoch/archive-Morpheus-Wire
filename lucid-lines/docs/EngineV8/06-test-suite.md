# 06 — Test Suite

## Overview

The EngineV8 test suite uses an LLM-as-evaluator methodology. Rather than hand-writing assertions for every entity and edge, the system dumps the full graph into a compact representation, sends it to Opus for evaluation, and receives a structured JSON report with pass/fail per entity plus aggregate quality metrics.

## Why LLM-Based Testing

Traditional unit tests can verify structural correctness (non-null fields, valid ranges) — and we do that in the [validation layer](05-validation-layer.md). But the harder question is **semantic correctness**: Does the graph accurately represent the script? Are character descriptions faithful? Do edge types match the narrative? Do tension scores track the story arc?

These require a model that has read the script and can reason about narrative fidelity. Opus serves as the evaluator.

## Test Pipeline

```
1. Query all graphNodes, graphEdges, pointEntityPresence, thread data
2. Compact into hierarchical representation (CP → GP1 → GP2)
3. Send to Opus with evaluation rubric
4. Parse JSON report
5. Output pass/fail per entity + aggregate scores
```

## Step 1: Query All Data

```typescript
async function loadTestData(sourceId: string): Promise<TestData> {
  const nodes = await db.select().from(graphNodes)
    .where(eq(graphNodes.sourceId, sourceId));
  const edges = await db.select().from(graphEdges)
    .where(eq(graphEdges.sourceId, sourceId));
  const presences = await db.select().from(pointEntityPresence)
    .where(eq(pointEntityPresence.sourceId, sourceId));
  const threads = await db.select().from(threads)
    .where(eq(threads.sourceId, sourceId));

  return { nodes, edges, presences, threads };
}
```

## Step 2: Compact Representation

The graph data is compressed into three levels to fit within context windows while preserving evaluability.

### Level CP — Compact Points

One line per point with active entity names and tension score:

```
P003: [Harlow, Ashworth, Study, Revolver] tension=0.72
P004: [Harlow, Butler, Hallway] tension=0.31
P005: [Ashworth, Dr. Finch, Garden, Letter] tension=0.58
```

### Level GP1 — Graph Nodes Summary

One block per node with key metadata fields:

```
NODE: Harlow (character) importance=0.9 scenes=12 dialogue=34
  body=tall lean mid-40s | face=sharp jaw deep-set eyes scar |
  clothing=trench coat | posture=varies | role=protagonist detective

NODE: Study (location) importance=0.6 scenes=4
  type=indoor | atmosphere=tense claustrophobic | time=evening
```

### Level GP2 — Graph Edges Summary

One line per edge with type, context, and tension:

```
EDGE: Harlow → Ashworth [conflict] w=5 tension=0.78
  "Harlow suspects Ashworth of concealing evidence about her husband's death"
EDGE: Ashworth → Pearl Brooch [possession] w=3 tension=0.35
  "The brooch was her husband's last gift, worn as armor"
EDGE: Harlow → Revolver [possession] w=2 tension=0.55
  "Service weapon, kept holstered but prominently visible"
```

### Compaction Function

```typescript
function compactGraphForEval(data: TestData): string {
  const sections: string[] = [];

  // CP level
  sections.push("# COMPACT POINTS");
  const pointMap = groupBy(data.presences, (p) => p.pointIndex);
  for (const [idx, presences] of Object.entries(pointMap)) {
    const names = presences.map((p) => {
      const node = data.nodes.find((n) => n.entityId === p.entityId);
      return node?.name ?? "?";
    });
    const tension = computePointTension(parseInt(idx), data);
    sections.push(`P${idx.padStart(3, "0")}: [${names.join(", ")}] tension=${tension.toFixed(2)}`);
  }

  // GP1 level
  sections.push("\n# GRAPH NODES");
  for (const node of data.nodes) {
    const meta = node.metadata as Record<string, string>;
    const metaStr = Object.entries(meta)
      .filter(([, v]) => v && String(v).trim())
      .map(([k, v]) => `${k}=${v}`)
      .join(" | ");
    sections.push(
      `NODE: ${node.name} (${node.entityType}) importance=${node.importance} scenes=${node.sceneCount} dialogue=${node.dialogueCount}\n  ${metaStr}`
    );
  }

  // GP2 level
  sections.push("\n# GRAPH EDGES");
  for (const edge of data.edges) {
    const from = data.nodes.find((n) => n.id === edge.fromNodeId);
    const to = data.nodes.find((n) => n.id === edge.toNodeId);
    sections.push(
      `EDGE: ${from?.name} → ${to?.name} [${edge.edgeType}] w=${edge.weight} tension=${edge.tensionScore?.toFixed(2) ?? "0.00"}\n  "${edge.narrativeContext ?? "no context"}"`
    );
  }

  return sections.join("\n");
}
```

## Step 3: Opus Evaluation

### Prompt Template

```
You are evaluating the quality of a narrative graph extracted from a script.

## Source Script (first 3000 chars for reference)
{{scriptExcerpt}}

## Extracted Graph Data
{{compactGraph}}

Evaluate across these dimensions and return a JSON report:

1. **Field Coverage** — For each entity, what percentage of expected fields are filled
   and substantive (not generic placeholders)?
2. **Contradictions** — Are any entity fields or edge descriptions contradicted by
   the source text? List each contradiction.
3. **Tension Alignment** — Do tension scores track the narrative arc? Identify any
   points where tension is obviously wrong (e.g., high tension in a calm scene).
4. **Edge-Action Mapping** — Do edge types match what happens in the script?
   Flag any mistyped edges (e.g., "alliance" where characters are clearly in conflict).

Return this exact JSON structure:
{
  "summary": {
    "overallScore": <float 0-100>,
    "fieldCoverageAvg": <float 0-100>,
    "contradictionCount": <int>,
    "tensionAlignmentScore": <float 0-100>,
    "edgeMappingScore": <float 0-100>
  },
  "entities": [
    {
      "name": "<entity name>",
      "entityType": "<type>",
      "status": "pass" | "fail",
      "fieldCoverage": <float 0-100>,
      "issues": ["<issue description>", ...]
    }
  ],
  "contradictions": [
    {
      "entity": "<name>",
      "field": "<field>",
      "currentValue": "<what the graph says>",
      "expectedValue": "<what the script says>",
      "evidence": "<quote from script>"
    }
  ],
  "tensionFlags": [
    {
      "pointIndex": <int>,
      "currentTension": <float>,
      "expectedRange": "<low|mid|high>",
      "reason": "<why it's wrong>"
    }
  ],
  "edgeFlags": [
    {
      "from": "<name>",
      "to": "<name>",
      "currentType": "<type>",
      "suggestedType": "<type>",
      "reason": "<why>"
    }
  ]
}
```

### API Call

```typescript
const response = await anthropic.messages.create({
  model: "claude-opus-4-6",
  max_tokens: 16000,
  thinking: {
    type: "enabled",
    budget_tokens: 12000,
  },
  messages: [{ role: "user", content: evalPrompt }],
});
```

## Step 4: Parse Report

```typescript
interface TestReport {
  summary: {
    overallScore: number;
    fieldCoverageAvg: number;
    contradictionCount: number;
    tensionAlignmentScore: number;
    edgeMappingScore: number;
  };
  entities: EntityResult[];
  contradictions: Contradiction[];
  tensionFlags: TensionFlag[];
  edgeFlags: EdgeFlag[];
}

function parseTestReport(response: string): TestReport {
  const jsonMatch = response.match(/\{[\s\S]*\}/);
  if (!jsonMatch) throw new Error("No JSON found in Opus response");
  return JSON.parse(jsonMatch[0]) as TestReport;
}
```

## Step 5: Output

The test report is written to `projects/<name>/test-reports/<sourceId>-<timestamp>.json` and a human-readable summary is printed:

```
=== EngineV8 Test Report ===
Overall Score: 82/100
Field Coverage: 78% avg
Contradictions: 3 found
Tension Alignment: 85/100
Edge Mapping: 88/100

FAILURES:
  [FAIL] Mrs. Ashworth (character) — 50% coverage, missing: posture, voice_quality, distinctive_features, personality
  [FAIL] Garden (location) — contradiction: time_of_day="evening" but script says "noon sun"

EDGE FLAGS:
  Harlow → Butler: currently "alliance", should be "authority" — Harlow gives orders to Butler

TENSION FLAGS:
  P007: tension=0.82 but scene is a quiet breakfast — expected low
```

## When to Run

- After every full pipeline execution (extraction + graph build + graph walk + validation)
- Manually triggered via the UI test panel
- Can be scoped to a single source or run across all sources in a project

## Limitations

- Opus evaluations are non-deterministic. Running the same test twice may produce slightly different scores.
- The 3000-char script excerpt may miss relevant context for long scripts. Consider expanding for scripts over 50K chars.
- Entity pass/fail is advisory. The test suite does not auto-fix; use the [validation layer](05-validation-layer.md) for corrections.
