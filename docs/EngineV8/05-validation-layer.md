# 05 — Validation Layer

## Overview

The validation layer ensures data quality across the graph and entity records using a three-tier approach: structural checks, field coverage scoring, and LLM-powered correction. The key design principle is that the LLM (Haiku) is only invoked for records that fail the first two tiers, keeping costs low and latency minimal for well-extracted data.

## Three Tiers

```
Tier 1: Structural Validation (deterministic, instant)
  |
  | pass → done
  | fail → flag + continue to Tier 2
  v
Tier 2: Field Coverage Scoring (deterministic, instant)
  |
  | pass → done
  | fail → continue to Tier 3
  v
Tier 3: LLM Validation (Haiku, on failures only)
  |
  | returns JSON corrections
  v
Apply corrections to entity + graph node metadata
```

## Tier 1: Structural Validation

Fast, deterministic checks that catch malformed data before deeper analysis.

### Rules

| Check | Target | Rule | Severity |
|-------|--------|------|----------|
| Non-empty name | All entities | `name.trim().length > 0` | ERROR |
| Valid importance range | graphNodes | `0.0 <= importance <= 1.0` | ERROR |
| Valid tensionScore range | graphEdges | `0.0 <= tensionScore <= 1.0` | ERROR |
| Valid edgeType | graphEdges | Value in allowed enum set | ERROR |
| Non-self-referencing edges | graphEdges | `fromNodeId !== toNodeId` | ERROR |
| Valid sceneIndices | graphEdges | All values are non-negative integers | WARNING |
| Non-empty sceneIndices | graphEdges | At least one scene index (for co-occurrence edges) | WARNING |
| Valid entityType | graphNodes | Value in `[character, location, prop]` | ERROR |
| Referential integrity | graphEdges | `fromNodeId` and `toNodeId` exist in `graphNodes` | ERROR |

### Implementation

```typescript
interface ValidationResult {
  entityId: string;
  entityType: EntityType;
  tier: 1 | 2 | 3;
  status: "pass" | "fail";
  severity: "error" | "warning";
  rule: string;
  message: string;
}

function validateStructural(
  nodes: GraphNode[],
  edges: GraphEdge[]
): ValidationResult[] {
  const results: ValidationResult[] = [];
  const nodeIds = new Set(nodes.map((n) => n.id));

  for (const node of nodes) {
    if (!node.name || node.name.trim().length === 0) {
      results.push({
        entityId: node.entityId,
        entityType: node.entityType,
        tier: 1,
        status: "fail",
        severity: "error",
        rule: "non-empty-name",
        message: `Node ${node.id} has empty name`,
      });
    }
    if (node.importance < 0 || node.importance > 1) {
      results.push({
        entityId: node.entityId,
        entityType: node.entityType,
        tier: 1,
        status: "fail",
        severity: "error",
        rule: "valid-importance-range",
        message: `Node ${node.name}: importance ${node.importance} out of range`,
      });
    }
  }

  for (const edge of edges) {
    if (edge.fromNodeId === edge.toNodeId) {
      results.push({
        entityId: edge.id,
        entityType: "prop", // edge, but needs a type
        tier: 1,
        status: "fail",
        severity: "error",
        rule: "no-self-reference",
        message: `Edge ${edge.id} is self-referencing`,
      });
    }
    if (!nodeIds.has(edge.fromNodeId) || !nodeIds.has(edge.toNodeId)) {
      results.push({
        entityId: edge.id,
        entityType: "prop",
        tier: 1,
        status: "fail",
        severity: "error",
        rule: "referential-integrity",
        message: `Edge ${edge.id} references non-existent node`,
      });
    }
  }

  return results;
}
```

## Tier 2: Field Coverage Scoring

Each entity type has a set of expected fields. Coverage is the ratio of non-empty fields to total expected fields. Entities below the threshold are flagged for LLM correction.

### Coverage Thresholds

| Entity Type | Expected Fields | Minimum Coverage | Min Fields |
|-------------|----------------|------------------|------------|
| Character | `body`, `head_face`, `clothing`, `posture`, `personality`, `role`, `age_range`, `gender`, `distinctive_features`, `voice_quality` (10) | 60% | 6 of 10 |
| Location | `setting_type`, `atmosphere`, `time_of_day`, `architecture`, `sensory_details` (5) | 60% | 3 of 5 |
| Prop | `physical_description`, `symbolic_meaning`, `material`, `size`, `condition` (5) | 60% | 3 of 5 |

### Implementation

```typescript
const FIELD_REQUIREMENTS: Record<EntityType, { fields: string[]; minCount: number }> = {
  character: {
    fields: [
      "body", "head_face", "clothing", "posture", "personality",
      "role", "age_range", "gender", "distinctive_features", "voice_quality",
    ],
    minCount: 6,
  },
  location: {
    fields: ["setting_type", "atmosphere", "time_of_day", "architecture", "sensory_details"],
    minCount: 3,
  },
  prop: {
    fields: ["physical_description", "symbolic_meaning", "material", "size", "condition"],
    minCount: 3,
  },
};

function validateFieldCoverage(node: GraphNode): ValidationResult | null {
  const req = FIELD_REQUIREMENTS[node.entityType];
  const meta = node.metadata as Record<string, unknown>;

  const filledCount = req.fields.filter((f) => {
    const val = meta[f];
    return val !== null && val !== undefined && String(val).trim().length > 0;
  }).length;

  if (filledCount < req.minCount) {
    return {
      entityId: node.entityId,
      entityType: node.entityType,
      tier: 2,
      status: "fail",
      severity: "warning",
      rule: "field-coverage",
      message: `${node.name} (${node.entityType}): ${filledCount}/${req.fields.length} fields filled, need ${req.minCount}`,
    };
  }
  return null;
}
```

## Tier 3: LLM Validation (Haiku)

Entities that fail Tier 1 or Tier 2 are batched and sent to `claude-haiku-3.5` for correction. Haiku receives the entity's current fields, the validation failures, and breadcrumb RAG context from the source script.

### When Haiku is Called

- Only for entities with Tier 1 errors or Tier 2 coverage failures
- Entities that pass both tiers are **never** sent to Haiku
- This keeps LLM costs proportional to extraction quality — good extractions cost nothing

### Prompt Template

```
You are a script analysis validator. Fix the following entity data based on the
source text context provided.

## Entity
Name: {{name}}
Type: {{entityType}}
Current fields:
{{#each fields}}
  {{@key}}: {{this}}
{{/each}}

## Validation failures
{{#each failures}}
- [{{rule}}] {{message}}
{{/each}}

## Source text context
{{breadcrumbContext}}

Return a JSON object with corrections only for fields that need fixing:
{
  "corrections": {
    "<field_name>": "<corrected_value>",
    ...
  },
  "notes": "<brief explanation of what was wrong and why>"
}

Rules:
- Only include fields that need correction
- Base corrections on the source text context
- If a field cannot be determined from context, use "unspecified" rather than guessing
- Do not invent information not supported by the source text
```

### API Call

```typescript
const response = await anthropic.messages.create({
  model: "claude-haiku-3.5",
  max_tokens: 2000,
  messages: [{ role: "user", content: validationPrompt }],
});
```

### Applying Corrections

```typescript
async function applyCorrections(
  node: GraphNode,
  corrections: Record<string, string>
): Promise<void> {
  // Update entity table
  const entityTable = getEntityTable(node.entityType);
  await db
    .update(entityTable)
    .set(corrections)
    .where(eq(entityTable.id, node.entityId));

  // Update graph node metadata snapshot
  const updatedMetadata = { ...node.metadata, ...corrections };
  await db
    .update(graphNodes)
    .set({ metadata: updatedMetadata })
    .where(eq(graphNodes.id, node.id));
}
```

## Validation Report

After all three tiers run, a summary report is generated:

```typescript
interface ValidationReport {
  sourceId: string;
  timestamp: string;
  totalEntities: number;
  tier1: { passed: number; failed: number; errors: ValidationResult[] };
  tier2: { passed: number; failed: number; warnings: ValidationResult[] };
  tier3: { corrected: number; uncorrectable: number; corrections: CorrectionRecord[] };
}
```

## Cost Analysis

| Scenario | Haiku calls | Estimated cost |
|----------|-------------|----------------|
| 90% pass rate (good extraction) | ~10 entities out of 100 | ~$0.02 |
| 70% pass rate (mediocre extraction) | ~30 entities out of 100 | ~$0.06 |
| 50% pass rate (poor extraction) | ~50 entities out of 100 | ~$0.10 |

Haiku calls are cheap. The three-tier design is primarily about **latency**, not cost — skipping LLM calls for passing entities shaves seconds off the pipeline.
