# Chronograph Feature Analysis
## Narrative & Character Arc Tracking System

**Date:** 2026-03-17  
**Analyst:** Kimi Code CLI  
**Status:** Production (Active Development)  
**Scope:** Narrative visualization, story threading, character arc tracking

---

## Executive Summary

The **Chronograph** is Lucid Lines AI's flagship narrative visualization system. It transforms linear script content into a multi-dimensional visual timeline showing:

- **Story Threads:** Main plots, subplots, thematic arcs
- **Character Arcs:** Individual character journeys through scenes
- **Intensity Mapping:** Dramatic tension across narrative beats
- **Structural Boundaries:** Season/Act/Episode demarcation

**Current Grade:** B+ — Feature-rich with room for architectural refinement

---

## 1. System Architecture

### 1.1 Data Flow Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         CHRONOGRAPH DATA PIPELINE                           │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   INPUT LAYER                                                               │
│   ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐            │
│   │   Parsed Script │  │   Extracted     │  │   User-Created  │            │
│   │   (Scenes)      │  │   Entities      │  │   Threads       │            │
│   └────────┬────────┘  └────────┬────────┘  └────────┬────────┘            │
│            │                    │                    │                     │
│            ▼                    ▼                    ▼                     │
│   ┌─────────────────────────────────────────────────────────────────┐      │
│   │                    PIPELINE: THREADING STAGE                     │      │
│   │                                                                  │      │
│   │   • Identify narrative threads from scene content                │      │
│   │   • Map entity appearances to thread participation               │      │
│   │   • Calculate intensity scores per thread-point intersection     │      │
│   │   • Tag narrative type (character_arc | story_narrative | main)  │      │
│   └──────────────────────────────┬──────────────────────────────────┘      │
│                                  │                                          │
│                                  ▼                                          │
│   ┌─────────────────────────────────────────────────────────────────┐      │
│   │                    DATABASE: NARRATIVE LAYER                     │      │
│   │                                                                  │      │
│   │   narrative_threads          thread_points                       │      │
│   │   ─────────────────          ─────────────                       │      │
│   │   id (PK)                    id (PK)                             │      │
│   │   sourceId (FK)              threadId (FK)                       │      │
│   │   name                       pointId (FK)                        │      │
│   │   description                intensity (0-1)                     │      │
│   │   threadType                 position                            │      │
│   │   color                      (scene/beat ordinal)                │      │
│   │   isMainPlot                                                       │      │
│   └──────────────────────────────┬──────────────────────────────────┘      │
│                                  │                                          │
│                                  ▼                                          │
│   ┌─────────────────────────────────────────────────────────────────┐      │
│   │                 API: CHRONOGRAPH ENDPOINT                        │      │
│   │                                                                  │      │
│   │   GET /sources/:id/chronograph                                   │      │
│   │   ├── Returns: ThreadTrack[]                                     │      │
│   │   ├── Returns: CP2Container[] (Seasons/Acts/Issues)              │      │
│   │   └── Filter: ?narrativeType=character_arc|story_narrative|main  │      │
│   └──────────────────────────────┬──────────────────────────────────┘      │
│                                  │                                          │
│                                  ▼                                          │
│   ┌─────────────────────────────────────────────────────────────────┐      │
│   │              FRONTEND: CHRONOGRAPH COMPONENT                     │      │
│   │                                                                  │      │
│   │   • Recharts line visualization (all threads overlaid)           │      │
│   │   • Interactive playhead for scene navigation                    │      │
│   │   • Multi-scope views (Series → Season → Episode → Scene)        │      │
│   │   • Thread selection (highlight/fade)                            │      │
│   │   • Bounce Analytics panel (thread health, convergence)          │      │
│   │   • Document view (script text with beat shots)                  │      │
│   └─────────────────────────────────────────────────────────────────┘      │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Database Schema Analysis

```sql
-- Narrative Thread (Story Arc Container)
CREATE TABLE narrative_threads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id UUID NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,           -- "Main Plot", "John's Redemption"
    description TEXT,                      -- Thread summary/purpose
    thread_type VARCHAR(255),              -- 'character_arc' | 'story_narrative' | 'main_plot'
    color VARCHAR(32),                     -- Hex for visualization
    narrative_type VARCHAR(64),            -- Classification
    is_main_plot BOOLEAN DEFAULT FALSE     -- Primary storyline flag
);

-- Thread Points (Thread-Scene Intersections)
CREATE TABLE thread_points (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id UUID NOT NULL REFERENCES narrative_threads(id) ON DELETE CASCADE,
    point_id UUID NOT NULL REFERENCES points(id) ON DELETE CASCADE,
    intensity REAL,                        -- 0.0 to 1.0 (dramatic weight)
    position REAL                          -- Scene/beat ordinal for sorting
);
```

**Key Insights:**
- Threads are scoped to `source` (script), not `project` (allows multi-script projects)
- Intensity is pre-calculated during pipeline threading stage
- Position allows fractional values (beats within scenes: 1.1, 1.2, etc.)
- No direct entity-to-thread link — inferred through point presence

---

## 2. Feature Capabilities

### 2.1 Visualization Modes

| Mode | Description | Use Case |
|------|-------------|----------|
| **Chart View** | Multi-line intensity graph overlaid on timeline | Story rhythm analysis, pacing issues |
| **Document View** | Script text with beat-level generation triggers | Writing, beat shot generation |
| **Analytics View** | Thread health, convergence density, episode suggestions | Structural editing, season planning |

### 2.2 Scope Levels (Medium-Polymorphic)

The Chronograph adapts labels based on `projectType`:

| Project Type | CP3 Label | CP2 Label | CP1 Label | GP1 Label |
|--------------|-----------|-----------|-----------|-----------|
| **series** | Series | Season | Episode | Scene |
| **feature** | Feature | Act | Sequence | Scene |
| **novel** | Novel | Part | Chapter | Panel |
| **comic_book** | Comic | Arc | Issue | Page |

**Technical Implementation:**
```typescript
const SCOPE_LABELS: Record<string, string> = {
  series: 'Season',
  feature: 'Act',
  comic_book: 'Issue',
  novel: 'Chapter',
  book: 'Chapter',
  short_film: 'Act',
};
```

### 2.3 Thread Types

```typescript
type NarrativeType = 
  | 'character_arc'      // Individual character journeys
  | 'story_narrative'    // Plot-driven threads
  | 'main_plot';         // Primary storyline
```

**Character Arc Tracking:**
- Threads tagged with `character_arc` track individual character development
- Intensity reflects emotional/dramatic significance to that character
- Convergence analytics show when multiple character arcs intersect

---

## 3. Bounce Analytics (◈BOUNCE + ◈CONV)

A sophisticated analysis panel providing structural insights:

### 3.1 Thread Health Metrics

```typescript
interface ThreadActivity {
  name: string;
  color: string;
  avgIntensity: number;      // Mean intensity across scenes
  maxIntensity: number;      // Peak dramatic moment
  active: boolean;           // avg > 0.3 threshold
  sceneCount: number;        // Number of appearances
}
```

**Silent Thread Detection:**
- Identifies threads with `avgIntensity < 0.3`
- Warns of abandoned subplots or character arcs

### 3.2 Convergence Analysis

```typescript
interface ConvergencePoint {
  position: number;          // Scene number
  activeCount: number;       // Threads with intensity > 0.3
  peakCount: number;         // Threads with intensity > 0.6
  threads: string[];         // Active thread names
}
```

**Visual Output:**
- Density bar showing thread intersection per scene
- Overcrowding warning (amber) when >60% threads active
- Episode peak suggestions (green) based on convergence maxima

### 3.3 Episode Boundary Suggestions (◈CONV)

**Algorithm:**
1. Kernel-smooth convergence density (window=3)
2. Find local maxima with value ≥ 45% of global max
3. Apply minimum spacing constraint (max 8 episodes, min 3 scenes apart)
4. Map to CP2 containers (Season/Act) for context

**Value:** Automated structural suggestions for season/episode breaks

---

## 4. Character Arc Tracking Deep Dive

### 4.1 Current Character Arc Implementation

Character arcs are currently implemented as **narrative threads** with:

```
narrative_threads
├── name: "Lyra's Redemption"
├── threadType: "character_arc"
├── color: "#a3a300"
└── description: "Lyra's journey from isolation to trust"
```

**Thread Points** connect character arc to specific scenes:

```
thread_points
├── threadId → "Lyra's Redemption"
├── pointId → Scene 23 (confrontation with mentor)
├── intensity: 0.85 (high emotional weight)
└── position: 23
```

### 4.2 Character Arc Visualization

```
┌────────────────────────────────────────────────────────────────┐
│                    Character Arc Example                        │
├────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Lyra's Redemption (Gold Line)                                 │
│  ─────────────────────────────                                 │
│                                                                 │
│  Intensity                                                     │
│     ▲                                                          │
│  1.0┤                    ●────●                                 │
│     │                 ╱         ╲                                │
│  0.8┤              ●              ●  ◄── Climax (Scene 45)     │
│     │           ╱                                                  │
│  0.6┤        ●     ◄── Turning Point (Scene 23)                 │
│     │      ╱                                                     │
│  0.4┤   ●      ◄── Introduction (Scene 5)                       │
│     │ ╱                                                          │
│  0.2┤●                                                           │
│     └┬────┬────┬────┬────┬────┬────┬────┬────┬────┬──► Scene   │
│      1    10   20   30   40   50   60   70   80   90            │
│                                                                 │
│  Main Plot (Green) intersects at Scene 45 ────●                │
│                                                                 │
└────────────────────────────────────────────────────────────────┘
```

### 4.3 Arc-Scene Correlation

The system correlates character presence with arc intensity:

| Scene | Character Present | Arc Intensity | Narrative Event |
|-------|------------------|---------------|-----------------|
| 5 | Lyra | 0.35 | Arc introduction (isolation established) |
| 23 | Lyra, Mentor | 0.72 | Turning point (confrontation) |
| 45 | Lyra, Antagonist | 0.91 | Climax (chooses trust over isolation) |
| 67 | Lyra | 0.45 | Resolution (new equilibrium) |

---

## 5. Story Line Tracking

### 5.1 Multi-Thread Narrative Visualization

```
┌────────────────────────────────────────────────────────────────────────┐
│                    Story Thread Convergence Map                         │
├────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  Thread                S1  S5 S10 S15 S20 S25 S30 S35 S40 S45 S50      │
│  ────────────────────────────────────────────────────────────────      │
│  Main Plot (Green)     ██░░░░░███░░░░░░███░░░░░████░░░░░█████          │
│  Romance (Yellow)      ░░██░░░░░██░░██░░░░██░░░░░██░░██░░░░██          │
│  Finances (Pink)       ████░░░░░░░░░░░░░░░░░░░░░███░░░░░░░░██          │
│  Betrayal (Red)        ░░░░░░░░░░░░░░░░░░░░░░░░░░░░███░░░░░░░          │
│                                                                         │
│  Convergence Density:                                                   │
│  ▁▃▅▇██▇▅▃▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁     │
│                                                                         │
│  ▓ = High Intensity  ░ = Low Intensity                                  │
│                                                                         │
│  Peak Convergence: Scene 45 (4 threads active) ◈CONV                    │
│                                                                         │
└────────────────────────────────────────────────────────────────────────┘
```

### 5.2 Thread Interaction Analysis

**Simultaneous Peaks Detection:**
- Identifies scenes where ≥2 threads have intensity ≥ 0.6
- These are high-drama convergence points
- Suggests key structural moments

---

## 6. Strengths Analysis

| Strength | Evidence | Value |
|----------|----------|-------|
| **Multi-scope Navigation** | CP3→GP1 drill-down with adaptive labels | Writers can view story at any granularity |
| **Thread Isolation** | Click to highlight, others fade | Focus on single arc without losing context |
| **Bounce Analytics** | Thread health + convergence density | Identifies structural issues automatically |
| **Medium Polymorphism** | Labels adapt to project type | Single UI works for TV, film, novels, comics |
| **Beat-level Precision** | Fractional positions (1.1, 1.2) | Sub-scene narrative tracking |
| **Playhead Integration** | Syncs with scene navigation | Seamless visual-to-text correlation |

---

## 7. Limitations & Gaps

### 7.1 Architecture Limitations

| Issue | Current State | Impact |
|-------|--------------|--------|
| **No Thread Hierarchy** | Flat list of threads | Can't model subplot relationships |
| **Static Intensity** | Calculated at pipeline time | Doesn't reflect writer's evolving understanding |
| **No Thread Dependencies** | Threads are independent | Can't model "arc A triggers arc B" |
| **Limited Entity-Arc Link** | Through points only | No direct "character owns arc" relationship |
| **No Arc Templates** | Each arc created from scratch | No "Hero's Journey" or "Redemption" templates |

### 7.2 Visualization Limitations

| Issue | Description | User Impact |
|-------|-------------|-------------|
| **Overlapping Lines** | Many threads = visual clutter | Hard to read dense narratives |
| **No Arc Comparison** | Can't overlay two character arcs | Difficult to see relationship arcs |
| **Limited Color Palette** | Fixed colors per thread | Color blindness accessibility issues |
| **No Pattern Recognition** | System doesn't identify tropes | Missed opportunities for structural suggestions |

### 7.3 Functional Gaps

| Gap | Current | Needed |
|-----|---------|--------|
| **Arc Stage Labels** | Intensity only | Setup → Confrontation → Resolution markers |
| **Arc Milestones** | None | User-defined checkpoints ("First Kiss", "Betrayal") |
| **Arc Velocity** | Static | Rate of change (rising/falling action detection) |
| **Thread Entanglement** | Manual | Automatic detection of dependent arcs |
| **Arc Export** | None | Beat sheet export per thread |

---

## 8. Comparative Analysis

### 8.1 vs. Traditional Beat Sheets

| Feature | Traditional Beat Sheet | Chronograph |
|---------|----------------------|-------------|
| Format | Tabular (Excel/Cards) | Visual timeline |
| Multi-thread | Separate sheets | Overlay visualization |
| Intensity | Binary (present/absent) | Continuous (0-1) |
| Character Arcs | Separate tracking | Integrated with plot |
| Analytics | Manual inspection | Automated detection |

### 8.2 vs. Screenwriting Software

| Tool | Narrative Viz | Character Arcs | Multi-thread | Analytics |
|------|--------------|----------------|--------------|-----------|
| **Final Draft** | Index cards only | No | No | No |
| **WriterSolo** | Outline view | Tags only | No | No |
| **Scrivener** | Corkboard | Keywords | No | No |
| **Lucid Lines** | ✓ Chronograph | ✓ Thread-based | ✓ Overlay | ✓ Bounce |

**Competitive Advantage:** Lucid Lines is the only tool with quantitative narrative analytics and multi-thread visualization.

---

## 9. Recommendations

### 9.1 Short-Term (1-2 weeks)

1. **Thread Grouping**
   - Add `parentThreadId` to enable subplot hierarchy
   - Visual: Collapsible thread groups in legend

2. **Arc Stage Markers**
   - Allow users to label thread points as:
     - `inciting_incident`
     - `rising_action`
     - `climax`
     - `resolution`
   - Display as icons on the timeline

3. **Intensity Override**
   - Allow manual intensity adjustment post-pipeline
   - Rationale: Writer's intent evolves during drafting

### 9.2 Medium-Term (1-2 months)

1. **Arc Relationship Mapping**
   ```typescript
   interface ThreadRelationship {
     sourceThreadId: string;
     targetThreadId: string;
     relationshipType: 'triggers' | 'opposes' | 'mirrors' | 'parallel';
     triggerPoint?: number;  // Scene where relationship activates
   }
   ```

2. **Arc Templates**
   - Pre-defined narrative structures:
     - Hero's Journey (12 stages)
     - Redemption Arc
     - Tragic Fall
     - Coming of Age
   - Auto-suggest template application based on entity traits

3. **Pattern Recognition**
   - Detect common patterns:
     - "Three-act structure compliance"
     - "Parallel arc opportunities"
     - "Dropped thread warnings" (thread goes silent then returns)

### 9.3 Long-Term (3+ months)

1. **Predictive Analytics**
   - Train model on successful scripts
   - Predict thread intensity patterns that correlate with engagement
   - Suggest intensity adjustments for optimal pacing

2. **Collaborative Arc Editing**
   - Real-time thread editing with conflict resolution
   - Thread ownership (writer assignments per arc)

3. **Cross-Project Arc Library**
   - Save successful arcs to library
   - Reuse arcs across projects
   - Compare arc performance metrics

---

## 10. Technical Debt Assessment

| Issue | Location | Severity | Recommendation |
|-------|----------|----------|----------------|
| **N+1 Query** | `chronograph.ts:61-72` | Medium | Batch thread point queries |
| **No Pagination** | Thread retrieval | Low | Add limit for 50+ threads |
| **Hardcoded Thresholds** | Bounce Analytics | Low | Make INTENSITY_THRESHOLD configurable |
| **No Caching** | Chronograph endpoint | Medium | Cache thread data (5min TTL) |
| **Component Size** | `Chronograph.tsx` (983 lines) | Medium | Split into sub-components |

---

## 11. Success Metrics

| Metric | Current | Target | Measurement |
|--------|---------|--------|-------------|
| Thread creation rate | Unknown | 5+ per source | Track in analytics |
| Thread interaction | Unknown | 3+ thread selections/session | Frontend telemetry |
| Bounce Analytics usage | Unknown | 30% of sessions | Feature toggle tracking |
| Episode suggestion adoption | N/A | Manual validation | User feedback |
| Character arc coverage | Unknown | 80% of major characters | Automated check |

---

## 12. Appendix: API Reference

### GET /sources/:id/chronograph

**Query Parameters:**
- `narrativeType` (optional): Filter by `'character_arc' | 'story_narrative' | 'main_plot'`

**Response:**
```typescript
{
  threadTracks: [
    {
      threadId: string;
      threadName: string;
      color: string;
      narrativeType: 'character_arc' | 'story_narrative' | 'main_plot';
      isMainPlot: boolean;
      dataPoints: [
        {
          pointId: string;
          position: number;     // Scene or beat ordinal
          intensity: number;    // 0.0 to 1.0
          title: string;        // Scene title
        }
      ]
    }
  ],
  cp2Containers: [  // Seasons/Acts/Issues
    {
      id: string;
      label: string;           // "Season 1"
      mediumLabel: string;     // "Season" (project-type specific)
      ordinal: number;
      startPosition: number;   // First scene
      endPosition: number;     // Last scene
    }
  ],
  pointCount: number  // Total points for scaling
}
```

---

## Conclusion

The Chronograph represents a **significant innovation** in narrative visualization, offering capabilities unavailable in traditional screenwriting tools. Its multi-thread overlay, Bounce Analytics, and medium-polymorphic design provide genuine value for story planning and structural analysis.

**Key Priorities:**
1. Enable thread hierarchy for complex narratives
2. Add manual intensity override for writer control
3. Implement arc relationship mapping
4. Develop arc template library

**Overall Assessment:** A compelling feature that differentiates Lucid Lines from competitors, with clear pathways for enhancement.

---

*Analysis completed: 2026-03-17*  
*Next review: Post-Phase 2 recommendations implementation*
