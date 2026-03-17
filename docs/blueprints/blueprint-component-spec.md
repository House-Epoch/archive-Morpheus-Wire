# Blueprint — Frontend Component Specification

> Forge | arch-004 | 2026-03-16
> React component hierarchy, prop interfaces, custom hooks, and Recharts integration patterns for Lucid Lines AI.
> Stack: React 19, Vite, TypeScript, Tailwind, shadcn/Radix, Recharts.

---

## 1. Component Hierarchy

```
App
├── AuthProvider (context)
├── Router
│   ├── Landing
│   ├── Login
│   ├── Register
│   ├── Dashboard (protected)
│   │   ├── ProjectGallery
│   │   │   └── ProjectCard
│   │   └── NewProjectModal
│   │         ├── ProjectTypeSelector
│   │         ├── PitchTextArea
│   │         └── FileUploadZone
│   ├── ProjectInit (protected — bootstrap loading screen)
│   │   └── PipelineProgress
│   │         └── PipelineStageRow
│   └── Workspace (protected — main working environment)
│         ├── WorkspaceHeader
│         │   ├── ScopeTypeSwitch
│         │   └── ProjectTypeToggle
│         ├── ScopeBreadcrumb
│         ├── Chronograph                ← primary visualization
│         │   ├── ChronoHeader
│         │   ├── ChronoChart (Recharts)
│         │   ├── ChronoDetailsPanel
│         │   └── DocumentView
│         ├── ScopeView
│         │   ├── CP3View / CP2View      ← summary card grid
│         │   │   └── ScopeCard
│         │   └── CP1WriterView          ← prose editor
│         │         ├── WriterToolbar
│         │         ├── ProseEditor
│         │         └── BeatHighlighter
│         ├── WorldView
│         │   ├── EntityGrid
│         │   │   └── EntityCard
│         │   └── EntityProfileModal
│         │         ├── EntityHeader
│         │         ├── CharacterTabs (General / Tendencies / Language)
│         │         ├── WorldTabs (Principles / Technology / Events / Flora / Clocks)
│         │         └── EntityImageGallery
│         ├── PromptsView
│         │   ├── GeneratePromptsButton
│         │   └── BeatPromptCard
│         ├── LucidboardView
│         │   ├── FramePanelGrid
│         │   └── FrameDetailPanel
│         └── MorpheusModal              ← AI copilot side panel
│               ├── MorpheusChatHistory
│               ├── MorpheusInput
│               └── MorpheusResponseActions
```

---

## 2. Core Component Prop Interfaces

### `<Chronograph>`

The primary narrative visualization component. Renders narrative threads as Recharts `LineChart` lines plotted across point scope positions.

```typescript
interface ChronographProps {
  // Thread data from GET /sources/:id/chronograph
  threads: ChronoThread[]

  // Scope context
  scopePath?: string               // e.g. "Series > Season 1 > Episode 3"
  scopeLevel?: 'beat' | 'episode' | 'season'

  // Playhead — which position is currently selected
  playhead: number
  onPlayheadChange: (position: number) => void

  // Hover events for synced UI panels
  onPointHover?: (position: number | null) => void

  // Drill-down on x-axis segment click
  onDrillDown?: (position: number) => void

  // Optional summary card shown in details panel at playhead
  pointSummary?: { title: string; summary: string } | null

  // For Document view mode
  sourceId?: string

  // Controlled thread selection (null = all visible)
  activeThread?: string | null
  onActiveThreadChange?: (name: string | null) => void
}
```

### `<ScopeCard>`

Used in CP3/CP2 scope views to display a coarse point summary.

```typescript
interface ScopeCardProps {
  point: ScopePoint
  scopeLabel: string               // Display label from projectType mapping
  isActive?: boolean
  onClick: (point: ScopePoint) => void
}
```

### `<EntityCard>`

Card component in World View entity grid.

```typescript
interface EntityCardProps {
  entity: Entity
  isSelected?: boolean
  onClick: (entity: Entity) => void
}
```

### `<EntityProfileModal>`

Full entity detail modal. Character vs World tabs are conditionally rendered based on `entityType`.

```typescript
interface EntityProfileModalProps {
  entity: Entity | null
  worldContext?: WorldContext | null
  onClose: () => void
  onFieldUpdate?: (entityId: string, fieldName: string, value: string) => Promise<void>
}
```

### `<BeatHighlighter>`

Wraps prose content in the Writer View with beat-scoped color background bands.

```typescript
interface BeatHighlighterProps {
  beats: ScopePoint[]              // GP2 grain points for current CP1
  children: React.ReactNode        // Prose content
  activeBeats?: string[]           // IDs of currently highlighted beats
}
```

### `<MorpheusModal>`

Controlled side panel for the AI copilot.

```typescript
interface MorpheusModalProps {
  isOpen: boolean
  onClose: () => void
  projectId: string
  sourceId: string
  activePointId?: string | null    // Current scope context
  onInsertToScript?: (content: string) => void
}

interface MorpheusMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp: string
  actions?: Array<'insert' | 'revise' | 'dismiss'>
}
```

### `<BeatPromptCard>`

Card in Prompts View. One card per GP2 beat.

```typescript
interface BeatPromptCardProps {
  beat: ScopePoint
  generatedPrompt: string | null
  mediaTypes: MediaType[]
  isEditing: boolean
  onPromptEdit: (beatId: string, prompt: string) => void
  onSendToBoard: (beatId: string) => void
}

type MediaType = 'image' | 'video' | 'dialogue' | 'sfx' | 'music'
```

### `<PipelineProgress>`

Bootstrap loading screen. Displays stages with live status updates via job polling.

```typescript
interface PipelineProgressProps {
  job: Job
  onComplete: (sourceId: string) => void
  onError: (error: string) => void
}

interface PipelineStageRowProps {
  stage: string
  label: string
  status: 'pending' | 'running' | 'completed' | 'failed'
  durationMs?: number
}
```

---

## 3. Custom Hooks

### `usePointGraph`

Manages the full point hierarchy for a source. Provides scope navigation state and data fetching.

```typescript
interface UsePointGraphOptions {
  sourceId: string
  initialScope?: { pointClass: PointClass; level?: number; parentId?: string }
}

interface UsePointGraphReturn {
  // Data
  points: ScopePoint[]
  currentScope: ScopeState
  isLoading: boolean
  error: string | null

  // Navigation
  drillDown: (pointId: string) => void
  drillUp: () => void
  resetScope: () => void

  // Derived
  breadcrumb: string
  scopeLabel: { cp3: string; cp2: string; cp1: string }
  coarseLevel: number | null
  grainLevel: number | null
}

interface ScopeState {
  pointClass: PointClass
  coarseLevel?: number
  grainLevel?: number
  parentId?: string
  breadcrumbPath: string[]
}

function usePointGraph(options: UsePointGraphOptions): UsePointGraphReturn
```

**Implementation notes:**
- Uses React `useReducer` with a `ScopeState` action queue to manage drill-down history
- Calls `getPointsByScope(sourceId, pointClass, level, parentId)` on scope change
- Memoizes `scopeLabel` from `getScopeLabels(projectType)`
- `drillDown` pushes the new scope to history stack; `drillUp` pops

### `useChronograph`

Manages chronograph state: thread data fetching, playhead, and active thread selection.

```typescript
interface UseChronographOptions {
  sourceId: string
  autoRefreshOnJob?: boolean       // Re-fetch when a job completes
}

interface UseChronographReturn {
  // Data
  threads: ChronoThread[]
  isLoading: boolean
  error: string | null

  // Playhead
  playhead: number
  setPlayhead: (position: number) => void

  // Thread selection
  activeThread: string | null
  setActiveThread: (name: string | null) => void

  // Point detail at playhead
  hoveredPoint: ScopePoint | null
  setHoveredPosition: (position: number | null) => void

  // Actions
  refresh: () => Promise<void>
}

function useChronograph(options: UseChronographOptions): UseChronographReturn
```

**Implementation notes:**
- Fetches from `getChronograph(sourceId)` on mount and on `refresh()`
- `playhead` defaults to the first available position in threads data
- `hoveredPoint` is derived by matching `position` against `getPointsByScope` cache
- `autoRefreshOnJob` sets up a polling interval when `job.status === 'running'`

### `useAutoSave`

Manages the Writer View 10-second debounced auto-save with version snapshot creation.

```typescript
interface UseAutoSaveOptions {
  sourceId: string
  debounceMs?: number              // Default: 10_000 (10s)
  onSave?: (result: UpdateSourceResult) => void
  onError?: (error: Error) => void
}

interface UseAutoSaveReturn {
  isDirty: boolean
  isSaving: boolean
  lastSavedAt: Date | null
  trigger: (content: string) => void  // Call on every keystroke
  forceFlush: () => Promise<void>     // Immediate save
}

function useAutoSave(options: UseAutoSaveOptions): UseAutoSaveReturn
```

**Implementation notes:**
- Uses `useDebouncedCallback` from `use-debounce` (or inline `setTimeout` ref)
- Each successful save calls `updateSource(sourceId, rawText)` which returns lightweight parse results
- Parse results (beat highlights, entity mentions) are forwarded via `onSave` to update BeatHighlighter state
- `forceFlush` cancels the pending debounce timer and saves immediately (triggered on unmount)

### `usePipeline`

Manages job lifecycle: triggering bootstrap/rerun, polling status, and exposing stage progress.

```typescript
interface UsePipelineOptions {
  projectId: string
  sourceId?: string
  onComplete?: (job: Job) => void
  onAwaitingConfirmation?: (job: Job) => void
}

interface UsePipelineReturn {
  job: Job | null
  isRunning: boolean
  currentStage: string | null
  progress: number

  bootstrap: () => Promise<Job>
  rerun: (stages: RerunStage[], force?: boolean) => Promise<Job>
  pollUntilDone: (jobId: string) => void
}

function usePipeline(options: UsePipelineOptions): UsePipelineReturn
```

**Implementation notes:**
- Polling interval: 1500ms while `job.status === 'running'`
- Clears interval on `'completed'`, `'failed'`, `'awaiting_confirmation'`
- `'awaiting_confirmation'` triggers `onAwaitingConfirmation` callback which opens the entity confirmation gate modal

---

## 4. Recharts Integration Patterns

### ChronoChart Structure

The Chronograph uses `LineChart` with one `<Line>` per narrative thread. Data is pre-transformed into a flat chart-data array.

```typescript
// Chart data row — one entry per unique position across all threads
type ChartRow = {
  position: number                 // X-axis value
  [threadName: string]: any        // Dynamic intensity keys per thread
  [threadLabelKey: string]: string // `${threadName}_label` — tooltip text
}

// Build chart data from threads
function buildChartData(threads: ChronoThread[]): ChartRow[] {
  const positionSet = new Set<number>()
  threads.forEach(t => t.data.forEach(p => positionSet.add(p.position)))
  const positions = Array.from(positionSet).sort((a, b) => a - b)

  const threadMaps = new Map(
    threads.map(t => [t.name, new Map(t.data.map(p => [p.position, p]))])
  )

  return positions.map(pos => {
    const row: ChartRow = { position: pos }
    threads.forEach(t => {
      const point = threadMaps.get(t.name)?.get(pos)
      if (point?.label) row[`${t.name}_label`] = point.label
    })
    return row
  })
}
```

### dataKey Pattern

Each `<Line>` uses a function dataKey to independently look up intensity, avoiding `null` gaps breaking line continuity:

```typescript
<Line
  key={thread.name}
  type="monotone"
  dataKey={(row: ChartRow) => {
    const point = threadMap.get(row.position)
    return point ? point.intensity : null
  }}
  connectNulls    // ← draws line through absent positions
  name={thread.name}
  stroke={thread.color}
  strokeWidth={isActive ? 3 : isFaded ? 0.5 : 2.5}
  strokeOpacity={isFaded ? 0.04 : isActive ? 1 : 0.7}
  dot={<DotRenderer thread={thread} activeThread={activeThread} playhead={playhead} />}
  activeDot={<ActiveDotRenderer thread={thread} activeThread={activeThread} />}
  isAnimationActive={false}   // ← disable for performance at high thread count
/>
```

### Custom Dot Renderer

Dots render differently based on selection state:

| State                        | Appearance                              |
|-----------------------------|-----------------------------------------|
| No thread selected           | Medium dot, 50% opacity                 |
| This thread is active        | Glowing dot with drop-shadow filter     |
| Different thread is active   | Tiny dot (r=1.5), 5% opacity (faded)   |
| Playhead position            | Large halo + bright neon dot            |

```typescript
function DotRenderer(props: DotProps & { thread: ChronoThread; activeThread: string | null; playhead: number }) {
  const { cx, cy, payload, thread, activeThread, playhead } = props
  const isFaded = activeThread !== null && activeThread !== thread.name
  const isPlayhead = payload?.position === playhead

  if (isFaded) return <circle cx={cx} cy={cy} r={1.5} fill={thread.color} opacity={0.05} />
  if (isPlayhead) return (
    <g>
      <circle cx={cx} cy={cy} r={17} fill="#facc15" opacity={0.4} />
      <circle cx={cx} cy={cy} r={10} fill={thread.color} stroke="#111" strokeWidth={2}
        style={{ filter: `drop-shadow(0 0 10px ${thread.color})` }} />
    </g>
  )
  if (activeThread !== null) return (
    <circle cx={cx} cy={cy} r={8} fill={thread.color} stroke="#111" strokeWidth={2}
      style={{ filter: `drop-shadow(0 0 6px ${thread.color})` }} />
  )
  return <circle cx={cx} cy={cy} r={4} fill={thread.color} opacity={0.5} />
}
```

### Custom Tooltip

Tooltip renders at hovered position, showing thread name + label for any threads with data at that position:

```typescript
function ChronoTooltip({ active, payload, label }: TooltipProps) {
  if (!active || !payload?.length) return null
  const visibleItems = payload.filter(item => item.value != null)
  if (!visibleItems.length) return null

  return (
    <TooltipContainer>
      <PositionLabel>{Number.isInteger(label) ? `Scene ${label}` : `Beat ${label}`}</PositionLabel>
      {visibleItems.map(item => (
        <ThreadRow key={item.name} color={item.color}>
          <ColorDot color={item.color} />
          <ThreadName>{item.name}</ThreadName>
          {item.payload?.[`${item.name}_label`] && (
            <PointLabel>{item.payload[`${item.name}_label`]}</PointLabel>
          )}
          <IntensityLabel>intensity {Number(item.value).toFixed(2)}</IntensityLabel>
        </ThreadRow>
      ))}
    </TooltipContainer>
  )
}
```

### Axes Configuration

```typescript
// X-axis: show only integer positions (scene boundaries)
<XAxis
  dataKey="position"
  ticks={integerPositions}           // integer subset of allPositions
  tickFormatter={(v) => String(v)}
  stroke="#444"
  tick={{ fill: '#666', fontSize: 12 }}
/>

// Y-axis: intensity range 0–1.5
<YAxis
  domain={[0.1, 1.5]}
  ticks={[0.25, 0.5, 0.75, 1.0]}
  tickFormatter={(v) => v.toFixed(2)}
  width={40}
/>

// Playhead reference line
<ReferenceLine x={playhead} stroke="#ffffff" strokeWidth={2} strokeOpacity={0.55} />
```

---

## 5. State Architecture

### Global State (Zustand or React Context)

```typescript
interface WorkspaceStore {
  // Auth
  user: User | null
  setUser: (user: User | null) => void

  // Active project
  project: Project | null
  source: Script | null
  setProject: (project: Project, source: Script) => void

  // Scope navigation
  scopeState: ScopeState
  setScopeState: (state: ScopeState) => void

  // Chronograph
  playhead: number
  setPlayhead: (pos: number) => void
  activeThread: string | null
  setActiveThread: (name: string | null) => void

  // Pipeline
  activeJob: Job | null
  setActiveJob: (job: Job | null) => void

  // UI
  morpheusOpen: boolean
  setMorpheusOpen: (open: boolean) => void
  activeView: WorkspaceView
  setActiveView: (view: WorkspaceView) => void
}

type WorkspaceView = 'chronograph' | 'world' | 'prompts' | 'board'
```

### Component-Local State

- `ProseEditor`: draft content (string), `isDirty` (boolean)
- `EntityProfileModal`: active tab (string), editing field (string | null)
- `Chronograph`: `viewMode` ('chart' | 'document'), `scope` ('scene' | 'beat' | 'full')
- `NewProjectModal`: form field values, upload progress

---

## 6. Performance Considerations

- **Chronograph**: `isAnimationActive={false}` on all `<Line>` components — critical at 10+ threads
- **Thread maps**: memoized via `useMemo` (position Map per thread) to avoid O(n²) lookups in dataKey functions
- **Point tree**: `usePointGraph` caches fetched scope levels; only re-fetches on scope change
- **Writer View**: debounce auto-save at 10s; parse results applied as overlay, not content mutations
- **Entity grid**: virtualised list (react-window) for large entity sets (>50 entities)

---

## 7. Tailwind Theme Conventions

Lucid Lines uses a dark-mode-first design system:

| Token              | Value                          | Usage                             |
|-------------------|-------------------------------|-----------------------------------|
| `bg-[#0a0a0a]`    | Near-black                    | Page/panel backgrounds            |
| `bg-[#111]`       | Dark charcoal                 | Card/input backgrounds            |
| `border-[#2a2a2a]`| Subtle border                 | All component borders             |
| `text-green-400`  | `#4ade80`                     | Primary accent, active states     |
| `text-green-500`  | `#22c55e`                     | Section headings, breadcrumbs     |
| `text-gray-400`   | `#9ca3af`                     | Body text                         |
| `text-gray-600`   | `#4b5563`                     | Labels, timestamps, metadata      |
| `text-white`      | `#ffffff`                     | Point titles, primary headings    |
| `#facc15`         | Amber                         | Playhead halo glow                |

Beat background alternation pattern (Writer View):
- Even beats: `#0a0f0a` (very slight green tint)
- Odd beats: `#0a0a0a` (neutral black)
