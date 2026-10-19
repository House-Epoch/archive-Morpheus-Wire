# Project Greenlight — Architecture, UI & Design Audit

**Date:** 2026-03-17  
**Auditor:** Kimi Code CLI  
**Scope:** Full-stack architecture, UI/UX patterns, design system, flow optimization, and reliability

---

## Executive Summary

Project Greenlight is an AI-powered cinematic storyboard generator with a well-structured modern stack (FastAPI + Next.js + Supabase). The codebase shows mature patterns but has several areas requiring attention: architectural coupling, state management complexity, missing error boundaries, inconsistent loading states, and reliability gaps in async operations.

### Risk Assessment

| Area | Status | Risk Level |
|------|--------|------------|
| Architecture | Good foundation, coupling issues | 🟡 Medium |
| UI/UX | Functional but inconsistent | 🟡 Medium |
| Design System | Partial, needs standardization | 🟡 Medium |
| Performance | Several optimization gaps | 🟡 Medium |
| Reliability | Missing error recovery | 🔴 High |
| Accessibility | Not addressed | 🔴 High |

---

## 1. Architecture Analysis

### 1.1 Current Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              CLIENT LAYER                                   │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────────┐ │
│  │   Next.js    │  │   Zustand    │  │   Radix UI   │  │  Tailwind CSS   │ │
│  │   (App Dir)  │  │    Store     │  │   Primitives │  │                 │ │
│  └──────────────┘  └──────────────┘  └──────────────┘  └─────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              API LAYER                                      │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                         FastAPI Application                          │   │
│  │  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐   │   │
│  │  │   Routers   │ │     DAL     │ │   Models    │ │   Pipelines │   │   │
│  │  └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘   │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                           DATA LAYER                                        │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                         Supabase                                    │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐  │   │
│  │  │  PostgreSQL  │  │    Auth      │  │      Storage (S3)        │  │   │
│  │  └──────────────┘  └──────────────┘  └──────────────────────────┘  │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Architectural Strengths

1. **Clean separation of concerns**: API routers → DAL → Supabase
2. **Retry logic**: `with_retry` decorator on Supabase operations
3. **Lifecycle management**: Proper startup checks and graceful shutdown
4. **Cost tracking**: Built-in pipeline cost tracking
5. **Async DAL**: Separate sync/async data access layers

### 1.3 Architectural Issues

#### Issue 1.3.1: God Store (Zustand)

**Problem:** The `useAppStore` has 571 lines and manages:
- Auth state
- Project state  
- Pipeline processes
- Lucidboard state (cards, selection, generation status)
- Playback state
- UI state (modals, sidebar)

**Impact:** 
- Performance: Any state change triggers re-renders in all subscribers
- Maintainability: Difficult to track state mutations
- Testing: Hard to mock specific slices

**Fix Plan:**
```typescript
// Split into domain-specific stores
export const useAuthStore = create<AuthState>()(/* auth only */);
export const useProjectStore = create<ProjectState>()(/* projects only */);
export const useLucidboardStore = create<LucidboardState>()(/* storyboard only */);
export const usePipelineStore = create<PipelineState>()(/* pipelines only */);
export const useUIStore = create<UIState>()(/* UI state only */);

// Composition for components that need multiple
const Component = () => {
  const user = useAuthStore(s => s.user);
  const cards = useLucidboardStore(s => s.cards);
  // ...
};
```

**Priority:** High  
**Effort:** 2-3 days

---

#### Issue 1.3.2: API Route Inconsistency

**Problem:** Router prefixes are inconsistent:
```python
app.include_router(projects_router, prefix="/api/projects", tags=["projects"])
app.include_router(orchestration_router, prefix="/api/projects", tags=["orchestration"])
app.include_router(export_v2_router, prefix="/api/v2/projects", tags=["export-v2"])
app.include_router(storyboard_v2_router, prefix="/api/v2/projects", tags=["storyboard-v2"])
```

Some v2 routes are under `/api/v2/`, others under `/api/`. This creates confusion.

**Fix Plan:**
1. Standardize all new routes under `/api/v2/`
2. Deprecate v1 routes with warning headers
3. Create API versioning middleware
4. Document version migration guide

```python
# Standardized routing
v1_router = APIRouter(prefix="/api/v1")
v2_router = APIRouter(prefix="/api/v2")

# v2 is default, v1 for legacy
app.include_router(v2_router, tags=["v2"])
app.include_router(v1_router, tags=["v1", "deprecated"])
```

**Priority:** Medium  
**Effort:** 1 day

---

#### Issue 1.3.3: Missing API Response Standardization

**Problem:** API responses have inconsistent shapes:
```python
# Some return dicts
return {"success": True, "message": "..."}

# Some return models
return PipelineResponse(success=True, message="...")

# Some return raw data
return frames  # list
```

**Fix Plan:**
```python
# Standard API response wrapper
class APIResponse(BaseModel, Generic[T]):
    success: bool
    data: T | None = None
    error: ErrorDetail | None = None
    meta: ResponseMeta | None = None

class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict | None = None

# Usage
return APIResponse(success=True, data=frames, meta={"total": len(frames)})
return APIResponse(success=False, error=ErrorDetail(code="NOT_FOUND", message="..."))
```

**Priority:** Medium  
**Effort:** 2 days

---

#### Issue 1.3.4: Background Task Management

**Problem:** Background tasks have dual implementation:
- ARQ (Redis-based) when available
- Fallback to `asyncio.Task` with global set

This creates inconsistent behavior and potential memory leaks.

**Fix Plan:**
```python
# Unified task queue abstraction
class TaskQueue(ABC):
    @abstractmethod
    async def enqueue(self, task: Callable, *args, **kwargs) -> str: ...
    
    @abstractmethod
    async def get_status(self, task_id: str) -> TaskStatus: ...

class ARQQueue(TaskQueue): ...
class InMemoryQueue(TaskQueue): ...

# Factory with clear priority
def get_task_queue() -> TaskQueue:
    if settings.redis_url:
        return ARQQueue()
    return InMemoryQueue()  # With clear limitations documented
```

**Priority:** Medium  
**Effort:** 2 days

---

## 2. UI/UX Analysis

### 2.1 Current UI Structure

```
┌────────────────────────────────────────────────────────────┐
│                         Header                             │
├──────────┬─────────────────────────────────────────────────┤
│          │                                                 │
│ Sidebar  │              Workspace                          │
│          │                                                 │
│          │  ┌───────────────────────────────────────────┐  │
│          │  │           World View / Produce View       │  │
│          │  └───────────────────────────────────────────┘  │
│          │                                                 │
├──────────┴─────────────────────────────────────────────────┤
│                    Assistant Panel                         │
└────────────────────────────────────────────────────────────┘
```

### 2.2 UI Strengths

1. **Clean visual hierarchy** with Tailwind
2. **Consistent use of Radix UI** for accessible primitives
3. **Modal system** with proper layering
4. **Loading states** for async operations
5. **MiniMap** for timeline navigation

### 2.3 UI Issues

#### Issue 2.3.1: Inconsistent Loading Patterns

**Problem:** Multiple loading patterns across the app:
- Global spinner in `page.tsx`
- Local spinners in components
- Skeleton screens (partial)
- No loading states for some operations

**Fix Plan:**
```typescript
// Standardized loading components
<SkeletonCard />       // For card/grid layouts
<SkeletonList />       // For list layouts  
<SkeletonTimeline />   // For timeline
<LoadingOverlay />     // For blocking operations
<LoadingInline />      // For inline operations

// Loading state machine
type LoadingState = 'idle' | 'loading' | 'success' | 'error' | 'retrying';

// Hook for async operations with loading states
const useAsyncOperation = <T>(operation: () => Promise<T>) => {
  const [state, setState] = useState<LoadingState>('idle');
  // ... standard handling
};
```

**Priority:** High  
**Effort:** 2 days

---

#### Issue 2.3.2: Error Handling Gaps

**Problem:** 
- `error.tsx` exists but is basic
- No error boundaries around specific features
- API errors show generic messages
- No retry mechanisms in UI

**Fix Plan:**
```typescript
// Feature-level error boundaries
<ErrorBoundary fallback={<WorldViewError />}>
  <WorldView />
</ErrorBoundary>

// API error with retry
const useAPI = () => {
  const fetchWithRetry = async (endpoint: string, retries = 3) => {
    for (let i = 0; i < retries; i++) {
      try {
        return await fetchAPI(endpoint);
      } catch (e) {
        if (i === retries - 1) throw e;
        await delay(1000 * Math.pow(2, i)); // Exponential backoff
      }
    }
  };
};

// User-friendly error messages
const ERROR_MESSAGES: Record<string, string> = {
  'RATE_LIMIT': 'Too many requests. Please wait a moment.',
  'GENERATION_FAILED': 'Image generation failed. Please try again.',
  'STORAGE_FULL': 'Storage limit reached. Please delete old projects.',
};
```

**Priority:** High  
**Effort:** 2 days

---

#### Issue 2.3.3: Modal Proliferation

**Problem:** 11 modals in `components/modals/`:
- `director-modal.tsx` (643 lines)
- `writer-modal.tsx` (534 lines)
- `storyboard-modal.tsx` (456 lines)
- `settings-modal.tsx` (282 lines)
- etc.

Each modal is self-contained, causing code duplication.

**Fix Plan:**
```typescript
// Modal system with shared foundation
interface ModalConfig {
  id: string;
  title: string;
  size: 'sm' | 'md' | 'lg' | 'xl' | 'full';
  content: React.ComponentType<ModalProps>;
  onClose?: () => void;
}

// Use modal manager
const { openModal, closeModal } = useModalManager();

openModal({
  id: 'writer',
  title: 'Writer Pipeline',
  size: 'lg',
  content: WriterModalContent,
});
```

**Priority:** Medium  
**Effort:** 2 days

---

#### Issue 2.3.4: Missing Empty States

**Problem:** Many views show blank screens when no data exists.

**Fix Plan:**
Create standardized empty state components:
```typescript
<EmptyState
  icon={FolderOpen}
  title="No projects yet"
  description="Create your first project to get started"
  action={{
    label: "Create Project",
    onClick: () => openNewProjectModal()
  }}
/>
```

**Priority:** Medium  
**Effort:** 1 day

---

## 3. Design System Analysis

### 3.1 Current State

**Partial Design System:**
- Tailwind config exists
- Color tokens in `globals.css`
- No component documentation
- Inconsistent spacing/sizing

### 3.2 Design System Gaps

#### Issue 3.2.1: No Component Documentation

**Problem:** Components are not documented; developers must read source.

**Fix Plan:**
Set up Storybook or similar:
```bash
npm install --save-dev @storybook/nextjs
```

Document each component with:
- Props table
- Usage examples
- Variants
- Do/Don't guidelines

**Priority:** Medium  
**Effort:** 3-4 days (setup + initial stories)

---

#### Issue 3.2.2: Inconsistent Spacing Scale

**Problem:** Hardcoded spacing values throughout:
```tsx
// Various patterns found
className="p-3"      // 12px
className="p-4"      // 16px  
className="gap-2"    // 8px
className="space-y-3"
className="mb-4"
```

**Fix Plan:**
```typescript
// Standardized spacing tokens
type Spacing = 'none' | 'xs' | 'sm' | 'md' | 'lg' | 'xl' | '2xl';

const spacingMap: Record<Spacing, string> = {
  none: '0',
  xs: '0.25rem',   // 4px
  sm: '0.5rem',    // 8px
  md: '1rem',      // 16px
  lg: '1.5rem',    // 24px
  xl: '2rem',      // 32px
  '2xl': '3rem',   // 48px
};

// Components use tokens
<Stack spacing="lg">
<Box padding="md">
```

**Priority:** Low  
**Effort:** 2 days

---

#### Issue 3.2.3: Typography Not Standardized

**Problem:** Font sizes and weights are inconsistent.

**Fix Plan:**
```css
/* Standardized typography */
.text-display { @apply text-4xl font-bold tracking-tight; }
.text-title { @apply text-2xl font-semibold; }
.text-subtitle { @apply text-lg font-medium; }
.text-body { @apply text-sm leading-relaxed; }
.text-caption { @apply text-xs text-muted-foreground; }
.text-label { @apply text-xs font-medium uppercase tracking-wide; }
```

**Priority:** Low  
**Effort:** 1 day

---

## 4. Flow & User Experience

### 4.1 User Flow Analysis

```
Landing → Login → Project List → Select/Create Project
                                     ↓
                              ┌──────┴──────┐
                              ↓             ↓
                          World Tab    Produce Tab
                              ↓             ↓
                    ┌─────────┴─────────┐   └─→ Lucidboard Editor
                    ↓       ↓         ↓
                World    Outline   Script
                Builder  Generator
```

### 4.2 Flow Issues

#### Issue 4.2.1: No Undo/Redo System

**Problem:** Users cannot undo accidental changes (deletions, edits).

**Fix Plan:**
```typescript
// Command pattern for undo/redo
interface Command {
  execute(): void;
  undo(): void;
  redo(): void;
  description: string;
}

// Usage with zustand temporal middleware
export const useLucidboardStore = create<LucidboardState>()(
  temporal(
    (set, get) => ({ ... }),
    {
      partialize: (state) => ({ cards: state.cards }),
      limit: 50,
    }
  )
);

// Keyboard shortcuts
useEffect(() => {
  const handler = (e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'z') {
      if (e.shiftKey) redo();
      else undo();
    }
  };
  // ...
}, []);
```

**Priority:** Critical  
**Effort:** 3 days

---

#### Issue 4.2.2: No Progress Persistence for Long Operations

**Problem:** Pipeline operations can take minutes. If user refreshes, progress is lost.

**Fix Plan:**
```typescript
// Enhanced pipeline tracking
interface PipelineProgress {
  runId: string;
  projectId: string;
  status: 'running' | 'paused' | 'completed' | 'failed';
  stages: PipelineStageProgress[];
  currentStage: string;
  percentComplete: number;
  estimatedTimeRemaining: number;
  startedAt: string;
  lastUpdatedAt: string;
}

// Poll for progress
const usePipelineProgress = (runId: string) => {
  return useQuery({
    queryKey: ['pipeline', runId],
    queryFn: () => fetchAPI(`/api/pipelines/${runId}/status`),
    refetchInterval: (data) => 
      data?.status === 'running' ? 2000 : false,
  });
};
```

**Priority:** High  
**Effort:** 2 days

---

#### Issue 4.2.3: Confusing Navigation State

**Problem:** Tab state (world/produce/export) persists but may not reflect actual data availability.

**Fix Plan:**
```typescript
// Dynamic navigation based on data state
const useNavigationState = () => {
  const project = useProjectStore(s => s.currentProject);
  
  const availableTabs = useMemo(() => {
    const tabs = ['world'];
    if (project?.has_world_config) tabs.push('produce');
    if (project?.has_storyboard) tabs.push('export');
    return tabs;
  }, [project]);
  
  const tabStatuses = useMemo(() => ({
    world: project?.has_world_config ? 'complete' : 'active',
    produce: project?.has_storyboard ? 'complete' : 
             project?.has_world_config ? 'active' : 'locked',
    export: project?.has_storyboard ? 'active' : 'locked',
  }), [project]);
  
  return { availableTabs, tabStatuses };
};
```

**Priority:** Medium  
**Effort:** 1 day

---

#### Issue 4.2.4: Missing Keyboard Shortcuts Discovery

**Problem:** Shortcuts exist but users don't know about them.

**Fix Plan:**
```typescript
// Keyboard shortcuts help modal
const SHORTCUT_CATEGORIES = [
  {
    name: 'Navigation',
    shortcuts: [
      { key: 'Ctrl+1', description: 'World tab' },
      { key: 'Ctrl+2', description: 'Produce tab' },
      { key: 'Ctrl+3', description: 'Export tab' },
    ]
  },
  {
    name: 'Timeline',
    shortcuts: [
      { key: 'Space', description: 'Play/Pause' },
      { key: '←/→', description: 'Previous/Next frame' },
      { key: 'Delete', description: 'Delete selected frame' },
    ]
  },
];

// Show with ? key
```

**Priority:** Low  
**Effort:** 1 day

---

## 5. Optimization Analysis

### 5.1 Performance Issues

#### Issue 5.1.1: Store Subscription Over-subscription

**Problem:** Components subscribe to entire store instead of specific slices.

**Fix Plan:**
```typescript
// Bad - re-renders on any store change
const { cards, selectedId, setCards } = useAppStore();

// Good - only re-renders when cards change
const cards = useAppStore(s => s.lucidboardCards);

// Better - use selectors
const cards = useAppStore(useShallow(s => s.lucidboardCards));
```

**Priority:** High  
**Effort:** 1 day (incremental refactoring)

---

#### Issue 5.1.2: Image Loading Not Optimized

**Problem:** Full-resolution images loaded immediately; no lazy loading or progressive loading.

**Fix Plan:**
```typescript
// Use Next.js Image component with blur placeholder
<Image
  src={imageUrl}
  alt={card.label}
  width={1920}
  height={1080}
  placeholder="blur"
  blurDataURL={thumbnailUrl}
  loading="lazy"
  sizes="(max-width: 768px) 100vw, 50vw"
/>

// Or implement progressive loading
const ProgressiveImage = ({ src, thumbnailSrc, alt }) => {
  const [loaded, setLoaded] = useState(false);
  return (
    <div className="relative">
      <img src={thumbnailSrc} className={cn("blur-lg", loaded && "hidden")} />
      <img 
        src={src} 
        className={cn(!loaded && "opacity-0")}
        onLoad={() => setLoaded(true)}
      />
    </div>
  );
};
```

**Priority:** Medium  
**Effort:** 1 day

---

#### Issue 5.1.3: Timeline Re-renders

**Problem:** Timeline component re-renders entire card list on every selection change.

**Fix Plan:**
```typescript
// Memoize timeline cards
const TimelineCard = memo(({ card, isSelected, onSelect }) => {
  // Component body
}, (prev, next) => {
  return prev.card.id === next.card.id &&
         prev.isSelected === next.isSelected;
});

// Virtualize for large timelines
import { Virtuoso } from 'react-virtuoso';

<Virtuoso
  data={cards}
  itemContent={(index, card) => (
    <TimelineCard card={card} ... />
  )}
/>
```

**Priority:** Medium  
**Effort:** 1 day

---

#### Issue 5.1.4: No Request Caching/Debouncing

**Problem:** API calls not cached; rapid user actions trigger duplicate requests.

**Fix Plan:**
```typescript
// Use React Query for caching
const useProject = (id: string) => {
  return useQuery({
    queryKey: ['project', id],
    queryFn: () => fetchAPI(`/api/projects/${id}`),
    staleTime: 5 * 60 * 1000, // 5 minutes
  });
};

// Debounce rapid changes
const useDebouncedSave = (value, delay = 800) => {
  const [debouncedValue, setDebouncedValue] = useState(value);
  
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedValue(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  
  return debouncedValue;
};
```

**Priority:** Medium  
**Effort:** 2 days

---

## 6. Reliability Analysis

### 6.1 Reliability Issues

#### Issue 6.1.1: Missing Input Validation

**Problem:** User inputs not properly validated before API calls.

**Fix Plan:**
```typescript
// Zod schemas for all inputs
const projectSchema = z.object({
  name: z.string().min(1).max(100),
  visualStyle: z.enum(['live_action', 'anime', 'animation_2d']),
  genre: z.string().optional(),
});

const CreateProjectModal = () => {
  const form = useForm({
    resolver: zodResolver(projectSchema),
  });
  // ...
};
```

**Priority:** High  
**Effort:** 2 days

---

#### Issue 6.1.2: No Offline Handling

**Problem:** App crashes or hangs when connection is lost.

**Fix Plan:**
```typescript
// Connection state monitoring
const useConnectionStatus = () => {
  const [isOnline, setIsOnline] = useState(navigator.onLine);
  
  useEffect(() => {
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);
    
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, []);
  
  return isOnline;
};

// Queue mutations when offline
const useOfflineMutation = (mutationFn) => {
  const isOnline = useConnectionStatus();
  const queue = useRef([]);
  
  const mutate = async (data) => {
    if (!isOnline) {
      queue.current.push(data);
      // Persist to localStorage
      return { queued: true };
    }
    return mutationFn(data);
  };
  
  // Process queue when back online
  useEffect(() => {
    if (isOnline && queue.current.length > 0) {
      processQueue();
    }
  }, [isOnline]);
  
  return { mutate, queueLength: queue.current.length };
};
```

**Priority:** Medium  
**Effort:** 3 days

---

#### Issue 6.1.3: Missing Health Checks

**Problem:** No frontend health monitoring; users don't know if services are down.

**Fix Plan:**
```typescript
// Health check hook
const useSystemHealth = () => {
  return useQuery({
    queryKey: ['health'],
    queryFn: async () => {
      const [api, supabase] = await Promise.all([
        fetch('/api/health'),
        supabase.from('projects').select('count', { count: 'exact', head: true }),
      ]);
      return {
        api: api.ok,
        database: !supabase.error,
        timestamp: Date.now(),
      };
    },
    refetchInterval: 30000,
  });
};

// Status indicator in header
<SystemStatusIndicator 
  status={health}
  onIssueClick={() => showDiagnostics()}
/>
```

**Priority:** Medium  
**Effort:** 1 day

---

#### Issue 6.1.4: Error Recovery Missing

**Problem:** When operations fail, users must retry manually.

**Fix Plan:**
```typescript
// Auto-retry with exponential backoff
const useAutoRetry = (operation, maxRetries = 3) => {
  const [state, setState] = useState({ status: 'idle', retries: 0 });
  
  const execute = async () => {
    setState({ status: 'running', retries: 0 });
    
    for (let i = 0; i <= maxRetries; i++) {
      try {
        const result = await operation();
        setState({ status: 'success', retries: i });
        return result;
      } catch (e) {
        if (i === maxRetries) {
          setState({ status: 'error', retries: i });
          throw e;
        }
        await delay(1000 * Math.pow(2, i));
        setState({ status: 'retrying', retries: i + 1 });
      }
    }
  };
  
  return { execute, ...state };
};
```

**Priority:** High  
**Effort:** 1 day

---

## 7. Implementation Roadmap

### Phase 1: Critical Fixes (Week 1)

| Task | Effort | Impact |
|------|--------|--------|
| Split Zustand store | 3 days | High |
| Add undo/redo system | 3 days | High |
| Standardize error handling | 2 days | High |
| Add input validation | 2 days | High |

### Phase 2: UX Improvements (Week 2)

| Task | Effort | Impact |
|------|--------|--------|
| Standardize loading states | 2 days | Medium |
| Add progress persistence | 2 days | High |
| Create empty state components | 1 day | Medium |
| Add keyboard shortcuts help | 1 day | Low |

### Phase 3: Performance (Week 3)

| Task | Effort | Impact |
|------|--------|--------|
| Optimize store subscriptions | 1 day | High |
| Implement React Query caching | 2 days | Medium |
| Timeline virtualization | 1 day | Medium |
| Image optimization | 1 day | Medium |

### Phase 4: Reliability (Week 4)

| Task | Effort | Impact |
|------|--------|--------|
| Add health monitoring | 1 day | Medium |
| Implement offline queue | 3 days | Medium |
| API response standardization | 2 days | Medium |

---

## 8. Quick Wins (Immediate)

These can be implemented immediately with minimal risk:

1. **Add skeleton loading components** (2 hours)
2. **Fix store selectors** to use `useShallow` (1 hour)
3. **Add error retry to fetchAPI** (1 hour)
4. **Create keyboard shortcuts modal** (2 hours)
5. **Add connection status indicator** (1 hour)
6. **Standardize API error messages** (1 hour)

---

## 9. Long-term Recommendations

### 9.1 Technical Debt

1. **Migrate to tRPC** for type-safe API calls
2. **Add E2E tests** with Playwright
3. **Implement feature flags** for gradual rollouts
4. **Add analytics** for user behavior tracking

### 9.2 Architecture Evolution

1. **Micro-frontend architecture** for Lucidboard
2. **WebSocket integration** for real-time collaboration
3. **Edge caching** for generated images
4. **CDN optimization** for static assets

---

## Appendix A: File Locations

### Key Backend Files
- `/greenlight/api/main.py` - FastAPI entry point
- `/greenlight/core/dal.py` - Data access layer
- `/greenlight/core/supabase_client.py` - Database client
- `/greenlight/core/lifecycle.py` - App lifecycle management
- `/greenlight/api/pipelines.py` - Pipeline endpoints

### Key Frontend Files
- `/web/src/lib/store.ts` - Zustand store
- `/web/src/lib/utils.ts` - API utilities
- `/web/src/app/page.tsx` - Main page
- `/web/src/components/views/` - View components
- `/web/src/components/lucidboard/` - Storyboard editor

### Key Configuration
- `/web/tailwind.config.ts` - Tailwind configuration
- `/pyproject.toml` - Python dependencies
- `/web/package.json` - Node dependencies
