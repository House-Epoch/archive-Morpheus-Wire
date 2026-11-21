# 07 — Breadcrumb RAG

## Overview

Breadcrumb RAG provides compressed, entity-relevant context windows from the source script to every downstream LLM call in the pipeline. Rather than sending the full script (which may exceed context limits or dilute focus), we extract small windows around entity mentions, deduplicate overlapping windows, and compress to a token budget. Two core functions serve all consumers: `grabGraphContext` for single-entity context and `grabCoMentionContext` for relationship context between two entities.

## Design Principles

1. **Small windows, high relevance.** 200-char windows centered on entity mentions capture the immediate narrative context without noise.
2. **Deduplication.** Overlapping windows (within 100 chars) are merged to avoid redundant content.
3. **Token budget.** Output is compressed to 500–2,000 tokens depending on the consumer, ensuring it fits alongside other prompt content.
4. **Universal.** Every LLM call in EngineV8 receives breadcrumb context — Graph Walker, Validation (Haiku), Test Suite, and any future stages.

## grabGraphContext

Extracts context windows for a single entity from the source text.

### Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `scriptText` | `string` | required | Full source script text |
| `entityName` | `string` | required | Entity name to search for |
| `windowSize` | `number` | `200` | Characters to extract around each mention |
| `dedupDistance` | `number` | `100` | Minimum distance between window centers to keep both |
| `maxWindows` | `number` | `8` | Maximum number of windows to return |

### Algorithm

```
1. Find all occurrences of entityName in scriptText (case-insensitive)
2. For each occurrence, extract a window of windowSize chars centered on the match
3. Sort windows by position in text
4. Deduplicate: if two consecutive window centers are within dedupDistance, keep only the first
5. If more than maxWindows remain, select evenly spaced windows across the text
6. Return array of context windows
```

### Implementation

```typescript
interface ContextWindow {
  text: string;
  startPos: number;
  endPos: number;
  matchPos: number;
}

function grabGraphContext(
  scriptText: string,
  entityName: string,
  windowSize: number = 200,
  dedupDistance: number = 100,
  maxWindows: number = 8
): ContextWindow[] {
  const regex = new RegExp(escapeRegex(entityName), "gi");
  const matches: number[] = [];
  let match: RegExpExecArray | null;

  while ((match = regex.exec(scriptText)) !== null) {
    matches.push(match.index);
  }

  if (matches.length === 0) return [];

  // Extract windows
  const halfWindow = Math.floor(windowSize / 2);
  let windows: ContextWindow[] = matches.map((pos) => {
    const start = Math.max(0, pos - halfWindow);
    const end = Math.min(scriptText.length, pos + halfWindow);
    return {
      text: scriptText.slice(start, end),
      startPos: start,
      endPos: end,
      matchPos: pos,
    };
  });

  // Deduplicate overlapping windows
  windows = deduplicateWindows(windows, dedupDistance);

  // Cap at maxWindows, evenly spaced
  if (windows.length > maxWindows) {
    windows = selectEvenlySpaced(windows, maxWindows);
  }

  return windows;
}
```

### Deduplication

```typescript
function deduplicateWindows(
  windows: ContextWindow[],
  dedupDistance: number
): ContextWindow[] {
  if (windows.length <= 1) return windows;

  const sorted = [...windows].sort((a, b) => a.matchPos - b.matchPos);
  const result: ContextWindow[] = [sorted[0]];

  for (let i = 1; i < sorted.length; i++) {
    const prev = result[result.length - 1];
    if (sorted[i].matchPos - prev.matchPos >= dedupDistance) {
      result.push(sorted[i]);
    }
  }

  return result;
}
```

### Even Spacing

```typescript
function selectEvenlySpaced(
  windows: ContextWindow[],
  count: number
): ContextWindow[] {
  if (windows.length <= count) return windows;

  const step = (windows.length - 1) / (count - 1);
  const result: ContextWindow[] = [];

  for (let i = 0; i < count; i++) {
    const idx = Math.round(i * step);
    result.push(windows[idx]);
  }

  return result;
}
```

## grabCoMentionContext

Finds windows where two entities appear within close proximity, capturing relationship evidence.

### Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `scriptText` | `string` | required | Full source script text |
| `entityA` | `string` | required | First entity name |
| `entityB` | `string` | required | Second entity name |
| `proximityChars` | `number` | `500` | Maximum distance between two mentions to count as co-mention |
| `windowSize` | `number` | `200` | Window size around the midpoint of co-mention |
| `maxWindows` | `number` | `8` | Maximum windows to return |

### Algorithm

```
1. Find all occurrences of entityA and entityB independently
2. For each occurrence of entityA, find the nearest occurrence of entityB
3. If distance <= proximityChars, record a co-mention at the midpoint
4. Extract windows centered on co-mention midpoints
5. Deduplicate (same 100-char rule)
6. Cap at maxWindows
```

### Implementation

```typescript
interface CoMentionWindow extends ContextWindow {
  entityAPos: number;
  entityBPos: number;
  distance: number;
}

function grabCoMentionContext(
  scriptText: string,
  entityA: string,
  entityB: string,
  proximityChars: number = 500,
  windowSize: number = 200,
  maxWindows: number = 8
): CoMentionWindow[] {
  const positionsA = findAllPositions(scriptText, entityA);
  const positionsB = findAllPositions(scriptText, entityB);

  if (positionsA.length === 0 || positionsB.length === 0) return [];

  const coMentions: CoMentionWindow[] = [];

  for (const posA of positionsA) {
    // Find nearest B
    let nearestB = positionsB[0];
    let nearestDist = Math.abs(posA - positionsB[0]);

    for (const posB of positionsB) {
      const dist = Math.abs(posA - posB);
      if (dist < nearestDist) {
        nearestDist = dist;
        nearestB = posB;
      }
    }

    if (nearestDist <= proximityChars) {
      const midpoint = Math.floor((posA + nearestB) / 2);
      const halfWindow = Math.floor(windowSize / 2);
      const start = Math.max(0, midpoint - halfWindow);
      const end = Math.min(scriptText.length, midpoint + halfWindow);

      coMentions.push({
        text: scriptText.slice(start, end),
        startPos: start,
        endPos: end,
        matchPos: midpoint,
        entityAPos: posA,
        entityBPos: nearestB,
        distance: nearestDist,
      });
    }
  }

  // Deduplicate and cap
  const deduped = deduplicateWindows(coMentions, 100);
  return deduped.length > maxWindows
    ? selectEvenlySpaced(deduped, maxWindows) as CoMentionWindow[]
    : deduped;
}

function findAllPositions(text: string, term: string): number[] {
  const regex = new RegExp(escapeRegex(term), "gi");
  const positions: number[] = [];
  let match: RegExpExecArray | null;
  while ((match = regex.exec(text)) !== null) {
    positions.push(match.index);
  }
  return positions;
}
```

## Compression

Context windows are concatenated and compressed to fit the token budget for each consumer.

### Token Budgets by Consumer

| Consumer | Budget | Rationale |
|----------|--------|-----------|
| Graph Walker (per batch) | 2,000 tokens | Needs rich context for edge refinement |
| Validation (Haiku) | 500 tokens | Only needs enough to verify/correct fields |
| Test Suite (Opus) | 1,500 tokens | Script excerpt handles most context; breadcrumbs supplement |

### Compression Strategy

```typescript
function compressContext(
  windows: ContextWindow[],
  maxTokens: number
): string {
  // Rough estimate: 1 token ≈ 4 chars
  const maxChars = maxTokens * 4;

  const joined = windows
    .map((w, i) => `[${i + 1}] ...${w.text.trim()}...`)
    .join("\n\n");

  if (joined.length <= maxChars) return joined;

  // Truncate: keep first N windows that fit
  let result = "";
  for (const w of windows) {
    const entry = `[...${w.text.trim()}...]\n\n`;
    if (result.length + entry.length > maxChars) break;
    result += entry;
  }

  return result.trim();
}
```

## Integration Points

Every LLM call in EngineV8 includes breadcrumb context. The integration follows a consistent pattern:

```typescript
// Graph Walker: edge refinement
const edgePairContext = grabCoMentionContext(
  scriptText, fromNode.name, toNode.name
);
const compressed = compressContext(edgePairContext, 2000);

// Validation: entity correction
const entityContext = grabGraphContext(scriptText, node.name);
const compressed = compressContext(entityContext, 500);

// Test Suite: evaluation grounding
// Uses script excerpt directly; breadcrumbs supplement for specific entities
```

## Example Output

For entity "Detective Harlow" in a mystery script:

```
[1] ...HARLOW steps through the doorway, his trench coat dripping onto the marble floor.
He surveys the room with practiced calm, but his jaw tightens when he sees the overturned
chair near the window. "Who found the body?" he asks, not looking at anyone in particular...

[2] ...ASHWORTH stares at HARLOW from across the study. "You have no right to be here,
Detective." HARLOW pulls a folded warrant from his breast pocket and sets it on the desk
without a word. The gas lamp flickers between them...

[3] ...HARLOW kneels beside the fireplace, running a gloved finger along the ash. He pulls
out a half-burned photograph — two figures on a pier, faces obscured by flame damage. He
pockets it before the Butler can see...
```

## Performance Notes

- `grabGraphContext` is O(n) where n is script length (single regex pass)
- `grabCoMentionContext` is O(n * m) where m is the number of mentions of entity A; in practice both n and m are small
- For a 100K-char script with ~50 mentions per entity, execution is under 10ms
- Windows are computed on-demand per LLM call; no caching is needed at this scale
