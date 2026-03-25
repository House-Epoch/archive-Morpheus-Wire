# Lucid Lines Frontend Architecture Redesign

## Overview

This document outlines the massive frontend redesign to support the new operations defined in the master spec.

## New Core Operations

### 1. Writer Stage (Main Workspace)
- **Script View**: ProseMirror-based editor with live auto-tagger
- **Chronograph**: Drag-drop scene management across episodes
- **Point Summary View**: Hierarchical shorthand summaries
- **Entity Profile View**: 3-page character profiles

### 2. Auto-Tagger System
- Rule-based NLP (NOT LLM) running client-side
- Confidence-gated visual highlights
- Debounced at ~300ms (200 chars OR 2s idle OR save OR newline)
- Emits TaggedProseIR for compiler

### 3. Ask Actor (Morpheus)
- **Sidebar Chat**: Conversational roleplay mode
- **Inline Opinion**: Highlight text → floating popover with character reaction
- Universal system prompt with timeline restriction

### 4. Thread Engine
- User-created threads first (not auto)
- Narrative tags on scenes
- Chronograph sidebar with card stacks
- Scene completeness tracking (RED=outline, GREEN=prose)

### 5. Board System
- **Draft Board**: Storyboard planning (no generation cost)
- **Production Board**: Full media suite with pipelines
- Frame, Dialogue, Video timelines
- Continuity system (Grok-powered)

## Component Hierarchy

```
Workspace (redesigned)
├── Left Sidebar (Navigation)
│   ├── World View
│   ├── Writer Stage
│   └── Boards
├── Center Stage
│   ├── WriterStage
│   │   ├── ScriptView (ProseMirror + Tagger)
│   │   ├── Chronograph (DnD + Thread Lanes)
│   │   └── PointSummaryView
│   ├── EntityProfileView
│   └── BoardView
│       ├── DraftBoard
│       └── ProductionBoard
├── Right Sidebar (Context)
│   ├── Thread Panel
│   ├── Entity List
│   └── Selection Context
└── Floating
    ├── AskActorInlinePopover
    └── MorpheusChat
```

## Key Type Changes

### Beat System (GP2)
```typescript
interface Beat {
  id: string;                    // b_{scene_id}_{sequence}
  sceneId: string;
  sequence: number;
  type: BeatType;                // ACTION | DIALOGUE | SETTING | RELATION | STATE
  proseSpan: { start: number; end: number };
  item: {
    entityId: string;
    name: string;
    confidence: number;
  };
  verb: {
    canonical: ControlledVerb;
    original: string;
  };
  object?: {
    entityId?: string;
    text: string;
    confidence: number;
  };
  attempted?: boolean;           // true = failed action
  rawProse: string;              // Original prose chunk
  shorthandLine: string;         // Compiled beat line
}
```

### Thread System
```typescript
interface Thread {
  id: string;
  name: string;
  color: string;
  narrativeType: 'main_plot' | 'story_narrative' | 'character_arc' | 'subplot' | 'thematic_arc';
  description?: string;
  isUserCreated: boolean;
}

interface SceneTag {
  sceneId: string;
  threadId: string;
  addedBy: 'USER' | 'AUTO' | 'IMPORT';
  addedAt: string;
}
```

### Character Profile (3 Pages)
```typescript
interface CharacterProfile {
  // Page 1: Profile (sub-entries)
  identity: IdentityFields;
  appearance: AppearanceFields;
  personality: PersonalityFields;
  vocal: VocalFields;
  
  // Page 2: Arc (Chronograph scoped to character)
  arcEvents: ArcEvent[];
  
  // Page 3: State (highlightable ranges)
  states: CharacterState[];
}

interface CharacterState {
  id: string;
  type: 'outfit' | 'mood' | 'injury' | 'transformation';
  description: string;
  triggerBeatId: string;
  resolutionBeatId: string | null;  // null = ongoing
}
```

## New API Operations

### Auto-Tagger (Client-side)
- `tagger.process(text: string, context: TaggerContext): TaggedProseIR[]`
- `tagger.validateEntity(name: string): EntityMatch | null`
- `tagger.mapVerb(verb: string): ControlledVerb | null`

### Thread Operations
- `GET /threads` - List all threads
- `POST /threads` - Create new thread
- `PUT /threads/:id` - Update thread
- `POST /scenes/:id/tags` - Tag scene with thread
- `DELETE /scenes/:id/tags/:threadId` - Remove tag

### Ask Actor
- `POST /ask-actor/chat` - Sidebar chat mode
- `POST /ask-actor/opinion` - Inline opinion mode

### Scene Operations
- `PUT /scenes/:id/move` - Move scene between CP1s
- `POST /scenes/:id/split` - Split scene at position
- `GET /scenes/:id/conflicts` - Location conflict detection

### Beat Operations
- `GET /beats?sceneId=:id` - Get beats for scene
- `PUT /beats/:id` - Update beat (type, entity, etc)
- `POST /beats/:id/regenerate-prose` - Generate prose from shorthand

## State Management

### Workspace State
```typescript
interface WorkspaceState {
  // Navigation
  activeView: 'writer' | 'world' | 'boards';
  writerSubView: 'script' | 'chronograph' | 'summary';
  
  // Scope
  scope: {
    cp3?: string;
    cp2?: string;
    cp1?: string;
    scene?: string;
    beat?: string;
  };
  
  // Selection
  selection: {
    type: 'point' | 'entity' | 'beat';
    id: string;
  } | null;
  
  // Thread filter
  activeThread: string | null;
  
  // Ask Actor
  askActor: {
    mode: 'sidebar' | 'inline' | null;
    selectedCharacter: string | null;
    highlightedBeatIds: string[];
  };
}
```

## Styling Architecture

### Color System (Tailwind)
```css
/* Beat Type Colors */
--beat-action: #3b82f6;      /* blue-500 */
--beat-dialogue: #eab308;    /* yellow-500 */
--beat-setting: #22c55e;     /* green-500 */
--beat-relation: #a855f7;    /* purple-500 */
--beat-state: #f97316;       /* orange-500 */

/* Thread Colors (dynamic) */
--thread-main: #22c55e;      /* green */
--thread-romance: #ec4899;   /* pink */
--thread-conflict: #ef4444;  /* red */
--thread-mystery: #8b5cf6;   /* violet */

/* Completion States */
--incomplete: #ef4444;       /* red - outline only */
--complete: #22c55e;         /* green - has prose */
```

## File Structure

```
src/
├── components/
│   ├── writer-stage/
│   │   ├── WriterStage.tsx
│   │   ├── ScriptView/
│   │   │   ├── index.tsx
│   │   │   ├── ProseMirrorEditor.tsx
│   │   │   ├── TaggerPlugin.ts
│   │   │   ├── BeatDecorations.ts
│   │   │   ├── FloatingToolbar.tsx
│   │   │   └── StagingArea.tsx
│   │   ├── Chronograph/
│   │   │   ├── index.tsx
│   │   │   ├── SceneCard.tsx
│   │   │   ├── ThreadLane.tsx
│   │   │   ├── DragDropProvider.tsx
│   │   │   └── SidebarThreadPanel.tsx
│   │   └── PointSummary/
│   │       └── index.tsx
│   ├── ask-actor/
│   │   ├── MorpheusSidebar.tsx
│   │   ├── InlinePopover.tsx
│   │   └── CharacterSelector.tsx
│   ├── entity-profile/
│   │   ├── index.tsx
│   │   ├── ProfilePage.tsx
│   │   ├── ArcPage.tsx
│   │   ├── StatePage.tsx
│   │   └── SubEntryManager.tsx
│   ├── boards/
│   │   ├── BoardView.tsx
│   │   ├── DraftBoard.tsx
│   │   └── ProductionBoard/
│   │       ├── index.tsx
│   │       ├── FrameTimeline.tsx
│   │       ├── DialogueTimeline.tsx
│   │       └── ContinuityPanel.tsx
│   └── world-view/
│       └── index.tsx
├── lib/
│   ├── api.ts (expanded)
│   ├── tagger/
│   │   ├── index.ts
│   │   ├── entity-matcher.ts
│   │   ├── verb-mapper.ts
│   │   └── types.ts
│   ├── compiler/
│   │   ├── index.ts
│   │   └── types.ts
│   └── types/
│       └── index.ts (expanded)
└── hooks/
    ├── useWorkspace.ts
    ├── useTagger.ts
    ├── useThreads.ts
    └── useScenes.ts
```

## Implementation Phases

### Phase 1: Foundation
1. Redesign type system
2. Expand API layer
3. Create new component structure
4. Implement ProseMirror foundation

### Phase 2: Core Views
1. Script View with beat decorations
2. Chronograph with basic drag-drop
3. Thread sidebar
4. Entity profile 3-page layout

### Phase 3: Advanced Features
1. Auto-tagger integration
2. Ask Actor (sidebar + inline)
3. Scene move/split operations
4. Location conflict detection

### Phase 4: Boards
1. Draft board
2. Production board with media pipelines
3. Continuity system
4. Full playback

## Critical Implementation Notes

1. **ProseMirror is REQUIRED** - Not optional. Beat spans as Decorations.
2. **Shorthand is INVISIBLE** - Never show beat lines to users
3. **Tagger is rule-based** - No LLM calls per keystroke
4. **Threads are user-created first** - Auto-threading is experimental
5. **All media is user-triggered** - Never auto-generate
6. **States anchored to beat IDs** - Not sequence numbers
