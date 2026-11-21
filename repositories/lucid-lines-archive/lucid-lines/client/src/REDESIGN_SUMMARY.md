# Lucid Lines Frontend Redesign - Implementation Summary

## Overview

This document summarizes the massive frontend changes made to adapt the new operations from the master spec.

## New Files Created

### 1. Types & API Layer

```
src/lib/types/new-operations.ts     # 600+ lines of comprehensive types
src/lib/api-new-operations.ts       # 900+ lines of new API endpoints
```

**Key Types Added:**
- `Beat` - Complete beat structure with 5 operators (ACTION, DIALOGUE, SETTING, RELATION, STATE)
- `TaggedProseIR` - Auto-tagger output format
- `Thread` - User-created narrative threads
- `Scene` - GP1 scenes with thread tags
- `CharacterProfile` - 3-page profile structure (Profile, Arc, State)
- `AskActorMessage`, `InlineOpinionResponse` - Ask Actor system
- `BoardFrame`, `BoardDialogue` - Board media pipeline
- `WorkspaceState` - Central workspace state management

### 2. Hooks

```
src/hooks/useWorkspace.ts           # Central workspace state hook
```

**Features:**
- Scope navigation (cp3 → cp2 → cp1 → scene → beat)
- Ask Actor state management (sidebar + inline modes)
- Thread filtering
- Selection tracking
- Tagger configuration
- Staged prose management
- Session persistence

### 3. Writer Stage Components

```
src/components/writer-stage/
├── index.tsx                       # Main Writer Stage container
├── ScriptView/
│   ├── index.tsx                   # ProseMirror-based editor
│   ├── FloatingToolbar.tsx         # Selection toolbar with Ask Actor
│   ├── StagingArea.tsx             # LLM prose staging UI
│   └── PendingQueue.tsx            # Low-confidence beat review
└── Chronograph/
    └── index.tsx                   # Drag-drop scene management
```

### 4. Ask Actor Components

```
src/components/ask-actor/
├── MorpheusSidebar.tsx             # Sidebar chat interface
└── InlinePopover.tsx               # Inline opinion popover
```

### 5. Integration

```
src/components/WorkspaceRedesigned.tsx   # Full integration component
src/ARCHITECTURE.md                      # Architecture documentation
src/REDESIGN_SUMMARY.md                  # This file
```

## New Operations Supported

### 1. Beat System (GP2)

**5 Operators:**
- `ACTION` (→) - Entity does something (22 verbs)
- `DIALOGUE` (◈) - Entity speaks (10 verbs)
- `SETTING` (◆) - Location described (5 verbs)
- `RELATION` (⊕) - Relationship shifts (10 verbs)
- `STATE` (∅) - Internal state changes (9 verbs)

**Features:**
- Beat decorations in ProseMirror
- Confidence-gated visual feedback (>0.7 shows, <0.5 goes to pending)
- Pending review queue UI
- Beat type color coding
- Shorthand is INVISIBLE (backend only)

### 2. Thread Engine

**Features:**
- User-created threads (not auto-generated)
- Thread filter in left sidebar
- Color-coded thread lanes
- Scene tagging with thread tags
- Thread card stacks in Chronograph sidebar
- Scene completeness tracking (RED=outline, GREEN=prose)

### 3. Chronograph

**Features:**
- Drag-drop scenes between episodes (CP1 containers)
- @dnd-kit integration
- Location conflict detection on move
- Thread filtering
- Scene cards with completion status
- Zoom levels (Series → Season → Episode)

### 4. Ask Actor (Morpheus)

**Two Modes:**

**Sidebar Chat Mode:**
- Conversational roleplay
- Full chat history
- Character selection
- Timeline restriction (character only knows up to current point)

**Inline Opinion Mode:**
- Highlight text → floating toolbar
- Character's unfiltered reaction
- Non-modal (writer can keep typing)
- Pin to margin option
- Three actions: Insert to Draft, Move to Sidebar, Dismiss

### 5. Prose Generation

**Features:**
- Staging area UI (distinct background)
- Accept/Reject/Edit workflow
- Style anchoring (last 3-5 user beats)
- Context chain assembly
- Tone matching

### 6. Scene Operations

**Supported:**
- Move scene between episodes
- Split scene at beat boundary
- Location conflict validation
- Scene reordering within episode

## Integration Steps

### 1. Install Dependencies

```bash
cd client
npm install @floating-ui/react  # For floating toolbar positioning
```

### 2. Wire Up New API Endpoints

The `api-new-operations.ts` file defines all new endpoints. Wire these to the backend routes:

```typescript
// Threads
GET/POST /sources/:id/threads
PUT/DELETE /threads/:id

// Scene tags
GET /scenes/:id/tags
POST /scenes/:id/tags
DELETE /scenes/:id/tags/:threadId

// Scene operations
GET /cp1/:id/scenes
PUT /scenes/:id
POST /scenes/:id/move
POST /scenes/:id/split
GET /scenes/:id/location-conflicts

// Beat operations
GET /scenes/:id/beats
PUT /beats/:id
POST /beats/:id/confirm
GET /sources/:id/pending-review

// Ask Actor
POST /ask-actor/:characterId/chat
POST /ask-actor/:characterId/opinion

// Prose generation
POST /beats/:id/generate-prose
POST /staged-prose/:id/accept
POST /staged-prose/:id/reject
```

### 3. Replace Workspace Component

Replace the existing `Workspace.tsx` with the new `WorkspaceRedesigned.tsx`:

```typescript
// In App.tsx or router
import WorkspaceRedesigned from './components/WorkspaceRedesigned'

// Replace:
// <Workspace /> 
// With:
<WorkspaceRedesigned />
```

### 4. Migrate Existing Data

**Entity Types:**
- Map existing entities to new `CharacterProfile` structure
- Populate 3-page profile layout

**Points → Scenes/Beats:**
- CP2 containers stay as-is
- GP1 scenes from grainLevel=1 points
- GP2 beats from grainLevel=2 points

**Threads:**
- Import existing threads or create defaults
- Tag scenes with thread associations

### 5. Configure ProseMirror

Install ProseMirror dependencies:
```bash
npm install prosemirror-state prosemirror-view prosemirror-model prosemirror-schema-basic prosemirror-schema-list
```

The ScriptView component includes ProseMirror foundation with:
- EditorState/EditorView setup
- Beat decorations (to be implemented)
- Selection tracking for Ask Actor

## Visual Changes

### Color System

**Beat Types:**
- Action: Blue (#3b82f6)
- Dialogue: Yellow (#eab308)
- Setting: Green (#22c55e)
- Relation: Purple (#a855f7)
- State: Orange (#f97316)

**Scene Completion:**
- Incomplete (outline only): Red border/text
- Complete (has prose): Green border/text

**Ask Actor:**
- Amber accent color (#f59e0b)
- Character avatar with state indicators

### Layout

**Three-Column Layout:**
1. Left: Thread filter + entity list
2. Center: Writer Stage (Script/Chronograph/Summary)
3. Right: Context panel + Ask Actor

## Remaining Work

### Phase 1: Backend Wiring
- [ ] Implement all new API endpoints
- [ ] Beat storage with shorthand lines
- [ ] Thread database schema
- [ ] Scene tag join table
- [ ] Character state table (beat ID anchoring)

### Phase 2: ProseMirror Integration
- [ ] Complete beat decoration system
- [ ] Tagger plugin integration
- [ ] Dirty region tracking
- [ ] Confidence-gated highlights

### Phase 3: Auto-Tagger
- [ ] Client-side rule-based NLP
- [ ] Verb dictionary mapper
- [ ] Entity fuzzy matching
- [ ] IR generation

### Phase 4: Boards
- [ ] Draft board implementation
- [ ] Production board with media pipelines
- [ ] Frame timeline
- [ ] Dialogue timeline
- [ ] Continuity system

### Phase 5: Advanced Features
- [ ] Location conflict detection
- [ ] Context chain caching
- [ ] Stale summary UI
- [ ] Full Ask Actor integration
- [ ] Board media generation

## Backward Compatibility

The existing API and types are preserved. To migrate:

1. Keep existing `api.ts` for legacy operations
2. Add new `api-new-operations.ts` for new features
3. Gradually migrate views to new components
4. Maintain existing data until full migration

## Testing Checklist

- [ ] Thread creation and filtering
- [ ] Scene drag-drop between episodes
- [ ] Beat highlighting in Script View
- [ ] Ask Actor sidebar chat
- [ ] Ask Actor inline opinion
- [ ] Pending review queue
- [ ] Prose generation staging
- [ ] Scope navigation (drill down/up)
- [ ] Selection persistence
- [ ] Session storage recovery
