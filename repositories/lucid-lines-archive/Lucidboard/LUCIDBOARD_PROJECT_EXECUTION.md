# LUCIDBOARD — Complete Project Execution Document

> **AI-Powered Storyboard Visualization & Generation System**  
> Version 2.0 | December 2024

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Tech Stack Overview](#2-tech-stack-overview)
3. [Frontend Architecture](#3-frontend-architecture)
4. [Backend Architecture (FastAPI)](#4-backend-architecture-fastapi)
5. [Database Schema](#5-database-schema)
6. [AI Model Documentation](#6-ai-model-documentation)
7. [Cost Tracking System](#7-cost-tracking-system)
8. [API Reference](#8-api-reference)
9. [Deployment & Environment](#9-deployment--environment)

---

## 1. Executive Summary

### What is Lucidboard?

Lucidboard is a production storyboard visualization and generation tool that transforms narrative scripts into visual storyboards with AI-powered image, video, and audio generation. It integrates with the Morpheus ecosystem (CineProAgent, StoryForge IDE) to provide end-to-end creative production capabilities.

### Core Capabilities

| Feature | Description |
|---------|-------------|
| **Timeline Viewport** | 16:9 cards with flip prompt panel, DaVinci-style navigation |
| **Multi-Model Generation** | Flux 2 Pro, SeedDream 4.5, Nano Banana Pro for images |
| **Video Generation** | Veo 3.1 Fast, Kling O1, Luma Ray 3, Wan 2.6 |
| **Audio Generation** | ElevenLabs 3 for dialogue, ElevenLabs SFX for effects |
| **Frame Analysis** | Grok 4.1 Fast + Isaac 0.1 for quality control |
| **Tween System** | AI-powered frame interpolation and transitions |
| **Cost Transparency** | Pre-generation estimates with detailed ledger |
| **Entity System** | Canonical tag extraction and reference linking |

### System Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           LUCIDBOARD SYSTEM                                  │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌─────────────┐     ┌─────────────┐     ┌─────────────────────────────┐   │
│  │   Next.js   │────▶│   FastAPI   │────▶│         Supabase            │   │
│  │  Frontend   │◀────│   Backend   │◀────│  (PostgreSQL + Storage)     │   │
│  └─────────────┘     └──────┬──────┘     └─────────────────────────────┘   │
│                             │                                               │
│                             ▼                                               │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                      AI GENERATION LAYER                             │   │
│  │  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────────┐   │   │
│  │  │  BFL    │ │ Google  │ │ Kling   │ │  Luma   │ │ ElevenLabs  │   │   │
│  │  │ Flux 2  │ │Veo/Gemini│ │   O1   │ │  Ray 3  │ │   3 / SFX   │   │   │
│  │  └─────────┘ └─────────┘ └─────────┘ └─────────┘ └─────────────┘   │   │
│  │  ┌─────────┐ ┌─────────┐ ┌─────────┐                               │   │
│  │  │ByteDance│ │Replicate│ │   xAI   │                               │   │
│  │  │SeedDream│ │ Wan 2.6 │ │  Grok   │                               │   │
│  │  └─────────┘ └─────────┘ └─────────┘                               │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Tech Stack Overview

### Frontend Stack

| Component | Technology | Version | Purpose |
|-----------|------------|---------|---------|
| Framework | Next.js | 16.x | React framework with App Router |
| UI Library | React | 19.x | Component library |
| Language | TypeScript | 5.x | Type safety |
| Styling | Tailwind CSS | 4.x | Utility-first CSS |
| Components | Radix UI | latest | Accessible primitives |
| State | Zustand | 5.x | Global state management |
| Icons | Lucide React | latest | Icon library |
| Data Fetching | TanStack Query | 5.x | Server state management |
| Forms | React Hook Form | 7.x | Form handling |
| Validation | Zod | 3.x | Schema validation |

### Backend Stack

| Component | Technology | Version | Purpose |
|-----------|------------|---------|---------|
| Framework | FastAPI | 0.115.x | Async Python API |
| Server | Uvicorn | 0.32.x | ASGI server |
| Validation | Pydantic | 2.x | Data validation |
| HTTP Client | aiohttp | 3.x | Async HTTP requests |
| Task Queue | Celery | 5.x | Background jobs |
| Caching | Redis | 7.x | Cache layer |

### Database & Storage

| Component | Technology | Purpose |
|-----------|------------|---------|
| Database | Supabase (PostgreSQL 15) | Primary data store |
| Auth | Supabase Auth | User authentication |
| Storage | Supabase Storage | File/image storage |
| Realtime | Supabase Realtime | Live updates |

---

## 3. Frontend Architecture

### Directory Structure

```
frontend/
├── src/
│   ├── app/                          # Next.js App Router
│   │   ├── (auth)/                   # Auth routes group
│   │   │   ├── login/page.tsx
│   │   │   └── signup/page.tsx
│   │   ├── (dashboard)/              # Main app routes
│   │   │   ├── projects/page.tsx
│   │   │   ├── storyboard/[id]/page.tsx
│   │   │   └── settings/page.tsx
│   │   ├── api/                      # API routes (BFF)
│   │   │   └── [...proxy]/route.ts
│   │   ├── layout.tsx
│   │   └── page.tsx
│   │
│   ├── components/
│   │   ├── ui/                       # Radix-based primitives
│   │   │   ├── button.tsx
│   │   │   ├── dialog.tsx
│   │   │   ├── dropdown-menu.tsx
│   │   │   └── ...
│   │   ├── storyboard/               # Storyboard-specific
│   │   │   ├── FrameCard.tsx
│   │   │   ├── FrameCardBack.tsx
│   │   │   ├── Timeline.tsx
│   │   │   ├── SnapNavBar.tsx
│   │   │   ├── ThumbnailTimeline.tsx
│   │   │   ├── TweenButton.tsx
│   │   │   ├── TransitionEditor.tsx
│   │   │   └── EntityFilter.tsx
│   │   ├── generation/               # AI generation UI
│   │   │   ├── GenerationModal.tsx
│   │   │   ├── CostEstimate.tsx
│   │   │   ├── ModelSelector.tsx
│   │   │   └── ProgressTracker.tsx
│   │   └── layout/
│   │       ├── Header.tsx
│   │       ├── Sidebar.tsx
│   │       └── Footer.tsx
│   │
│   ├── lib/
│   │   ├── supabase/
│   │   │   ├── client.ts             # Browser client
│   │   │   ├── server.ts             # Server client
│   │   │   └── middleware.ts         # Auth middleware
│   │   ├── api/
│   │   │   ├── client.ts             # FastAPI client
│   │   │   └── types.ts              # API types
│   │   ├── pricing.ts                # Cost calculation constants
│   │   └── utils.ts
│   │
│   ├── stores/
│   │   ├── storyboardStore.ts        # Main storyboard state
│   │   ├── timelineStore.ts          # Timeline/viewport state
│   │   ├── generationStore.ts        # Generation queue state
│   │   └── selectionStore.ts         # Multi-select state
│   │
│   ├── hooks/
│   │   ├── useStoryboard.ts
│   │   ├── useFrames.ts
│   │   ├── useGeneration.ts
│   │   └── useCostEstimate.ts
│   │
│   └── types/
│       ├── storyboard.ts
│       ├── frame.ts
│       ├── generation.ts
│       └── canonical.ts
│
├── public/
├── tailwind.config.ts
├── next.config.ts
└── package.json
```

### Key Components

#### FrameCard Component

```tsx
// components/storyboard/FrameCard.tsx
interface FrameCardProps {
  frame: Frame;
  isSelected: boolean;
  onSelect: (id: string) => void;
  onFlip: () => void;
  onContextMenu: (e: React.MouseEvent) => void;
}

export function FrameCard({ frame, isSelected, onSelect, onFlip }: FrameCardProps) {
  const [isFlipped, setIsFlipped] = useState(false);
  
  return (
    <div 
      className={cn(
        "relative w-80 aspect-video rounded-lg overflow-hidden",
        "transition-transform duration-300 preserve-3d",
        isSelected && "ring-2 ring-primary",
        isFlipped && "rotate-y-180"
      )}
      onClick={() => onSelect(frame.id)}
    >
      {/* Front - Image View */}
      <div className="absolute inset-0 backface-hidden">
        <FrameCardFront frame={frame} onFlip={() => setIsFlipped(true)} />
      </div>
      
      {/* Back - Prompt Panel */}
      <div className="absolute inset-0 backface-hidden rotate-y-180">
        <FrameCardBack frame={frame} onFlip={() => setIsFlipped(false)} />
      </div>
    </div>
  );
}
```

#### Timeline Store (Zustand)

```typescript
// stores/timelineStore.ts
interface TimelineState {
  // Viewport
  viewportStart: number;
  viewportEnd: number;
  zoomLevel: number;
  
  // Selection
  selectedFrameIds: string[];
  activeFrameId: string | null;
  
  // Actions
  setViewport: (start: number, end: number) => void;
  setZoom: (level: number) => void;
  selectFrame: (id: string) => void;
  selectMultiple: (ids: string[]) => void;
  clearSelection: () => void;
  jumpToFrame: (index: number) => void;
}

export const useTimelineStore = create<TimelineState>((set, get) => ({
  viewportStart: 0,
  viewportEnd: 10,
  zoomLevel: 1.0,
  selectedFrameIds: [],
  activeFrameId: null,
  
  setViewport: (start, end) => set({ viewportStart: start, viewportEnd: end }),
  setZoom: (level) => set({ zoomLevel: Math.max(0.25, Math.min(4, level)) }),
  
  selectFrame: (id) => set({ 
    selectedFrameIds: [id], 
    activeFrameId: id 
  }),
  
  selectMultiple: (ids) => set({ 
    selectedFrameIds: ids,
    activeFrameId: ids[0] || null
  }),
  
  clearSelection: () => set({ 
    selectedFrameIds: [], 
    activeFrameId: null 
  }),
  
  jumpToFrame: (index) => {
    const { zoomLevel } = get();
    const visibleFrames = Math.floor(10 / zoomLevel);
    set({
      viewportStart: Math.max(0, index - Math.floor(visibleFrames / 2)),
      viewportEnd: index + Math.ceil(visibleFrames / 2),
    });
  },
}));
```

### UI Layout Specification

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│ HEADER                                                                          │
│ Project: Jade Pavilion │ Scene: S01 "Dawn Watching" │ 14 frames │ 38.5s        │
│ [Entity Filter ▾] [Model: Flux 2 Pro ▾] [Export ▾]           [Cost: $12.34]   │
├─────────────────────────────────────────────────────────────────────────────────┤
│ SNAP NAVIGATION BAR                                                             │
│ ┌─────────────────────────────────────────────────────────────────────────────┐ │
│ │▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░│ │
│ │ S01 ┃ S02 ┃ S03 ┃ S04                                                      │ │
│ └─────────────────────────────────────────────────────────────────────────────┘ │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│ CARD VIEWPORT                                                                   │
│                                                                                 │
│  ┌─────────────────┐   ┌─────────────────┐   ┌─────────────────┐              │
│  │[MEI]            │   │[MEI][ZHANG]     │   │[MEI]            │              │
│  ├─────────────────┤   ├─────────────────┤   ├─────────────────┤              │
│  │                 │   │                 │   │                 │              │
│  │   16:9 IMAGE    │   │   16:9 IMAGE    │   │   16:9 IMAGE    │              │
│  │                 │   │                 │   │                 │              │
│  ├─────────────────┤   ├─────────────────┤   ├─────────────────┤              │
│  │S01.01│3.0s│[LOC]│   │S01.02│2.5s│[LOC]│   │S01.03│2.0s│[LOC]│              │
│  └─────────────────┘   └─────────────────┘   └─────────────────┘              │
│           │                     │                     │                        │
│           └──[+ TWEEN]──────────┴──[+ TRANSITION]─────┘                        │
│                                                                                 │
├─────────────────────────────────────────────────────────────────────────────────┤
│ THUMBNAIL TIMELINE                                                              │
│ ┌─────────────────────────────────────────────────────────────────────────────┐ │
│ │ [■][■][■] │ [■][■][■] │ [■][■][■] │ [■][■][■][■]                           │ │
│ │    S01    │    S02    │    S03    │      S04                                │ │
│ └─────────────────────────────────────────────────────────────────────────────┘ │
│ Zoom: [━━━━━━━━●━━━━━━━━━] 75%                                                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## 4. Backend Architecture (FastAPI)

### Directory Structure

```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py                       # FastAPI application
│   ├── config.py                     # Settings & env vars
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── deps.py                   # Dependencies (auth, db)
│   │   └── v1/
│   │       ├── __init__.py
│   │       ├── router.py             # Main router
│   │       ├── storyboards.py        # Storyboard endpoints
│   │       ├── frames.py             # Frame endpoints
│   │       ├── generation.py         # AI generation endpoints
│   │       ├── transitions.py        # Transition endpoints
│   │       └── costs.py              # Cost tracking endpoints
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   ├── storyboard.py             # Pydantic models
│   │   ├── frame.py
│   │   ├── generation.py
│   │   └── cost.py
│   │
│   ├── services/
│   │   ├── __init__.py
│   │   ├── supabase.py               # Supabase client
│   │   ├── generation/
│   │   │   ├── __init__.py
│   │   │   ├── base.py               # Base generator class
│   │   │   ├── image_generator.py    # Flux, SeedDream, Nano Banana
│   │   │   ├── video_generator.py    # Veo, Kling, Luma, Wan
│   │   │   ├── audio_generator.py    # ElevenLabs
│   │   │   └── analysis_service.py   # Grok, Isaac
│   │   ├── cost_tracker.py           # Cost calculation & logging
│   │   ├── tween_service.py          # Frame interpolation
│   │   └── transition_service.py     # Video transitions
│   │
│   ├── workers/
│   │   ├── __init__.py
│   │   ├── celery_app.py             # Celery configuration
│   │   └── tasks/
│   │       ├── __init__.py
│   │       ├── generation_tasks.py   # Async generation jobs
│   │       └── analysis_tasks.py     # Quality analysis jobs
│   │
│   └── utils/
│       ├── __init__.py
│       ├── canonical.py              # Tag parsing utilities
│       └── pricing.py                # Python pricing constants
│
├── tests/
├── requirements.txt
├── Dockerfile
└── docker-compose.yml
```

### Main Application

```python
# app/main.py
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from app.config import settings
from app.api.v1.router import api_router
from app.services.supabase import init_supabase

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await init_supabase()
    yield
    # Shutdown
    pass

app = FastAPI(
    title="Lucidboard API",
    description="AI-powered storyboard generation system",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routes
app.include_router(api_router, prefix="/api/v1")

@app.get("/health")
async def health_check():
    return {"status": "healthy", "version": "2.0.0"}
```

### Configuration

```python
# app/config.py
from pydantic_settings import BaseSettings
from functools import lru_cache

class Settings(BaseSettings):
    # App
    APP_NAME: str = "Lucidboard"
    DEBUG: bool = False
    
    # Supabase
    SUPABASE_URL: str
    SUPABASE_ANON_KEY: str
    SUPABASE_SERVICE_KEY: str
    
    # AI Providers
    BFL_API_KEY: str                    # Black Forest Labs (Flux 2 Pro)
    BYTEDANCE_API_KEY: str              # SeedDream 4.5
    GOOGLE_API_KEY: str                 # Nano Banana Pro, Veo 3.1
    KLING_API_KEY: str                  # Kling O1
    LUMA_API_KEY: str                   # Luma Ray 3
    REPLICATE_API_TOKEN: str            # Wan 2.6
    ELEVENLABS_API_KEY: str             # ElevenLabs 3, SFX
    XAI_API_KEY: str                    # Grok 4.1 Fast
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379"
    
    # CORS
    CORS_ORIGINS: list[str] = ["http://localhost:3000"]
    
    # Cost tracking
    PLATFORM_FEE_PERCENT: float = 0.05  # 5%
    
    class Config:
        env_file = ".env"

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
```

### Generation Service Example

```python
# app/services/generation/image_generator.py
from abc import ABC, abstractmethod
from typing import Optional
import aiohttp

from app.config import settings
from app.models.generation import ImageGenerationRequest, ImageGenerationResult
from app.services.cost_tracker import CostTracker

class BaseImageGenerator(ABC):
    def __init__(self):
        self.cost_tracker = CostTracker()
    
    @abstractmethod
    async def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        pass

class Flux2ProGenerator(BaseImageGenerator):
    """Black Forest Labs Flux 2 Pro - Megapixel-based pricing"""
    
    BASE_URL = "https://api.bfl.ai/v1"
    COST_PER_MEGAPIXEL = 0.03
    
    async def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        # Calculate cost
        megapixels = (request.width * request.height) / 1_000_000
        estimated_cost = megapixels * self.COST_PER_MEGAPIXEL
        
        # Pre-log estimate
        job_id = await self.cost_tracker.start_job(
            model_id="flux-2-pro",
            estimated_cost=estimated_cost,
            metadata={"width": request.width, "height": request.height}
        )
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.BASE_URL}/generate",
                    headers={"Authorization": f"Bearer {settings.BFL_API_KEY}"},
                    json={
                        "prompt": request.prompt,
                        "width": request.width,
                        "height": request.height,
                        "num_inference_steps": request.steps or 30,
                    }
                ) as response:
                    result = await response.json()
                    
            # Finalize cost
            await self.cost_tracker.complete_job(job_id, actual_cost=estimated_cost)
            
            return ImageGenerationResult(
                success=True,
                image_url=result["output"]["url"],
                cost=estimated_cost,
                model="flux-2-pro",
                job_id=job_id,
            )
            
        except Exception as e:
            await self.cost_tracker.fail_job(job_id, error=str(e))
            raise

class SeedDream45Generator(BaseImageGenerator):
    """ByteDance SeedDream 4.5 - Flat rate pricing"""
    
    COST_PER_IMAGE = 0.025
    COST_2K = 0.03
    
    async def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        is_2k = request.width >= 2048 or request.height >= 2048
        estimated_cost = self.COST_2K if is_2k else self.COST_PER_IMAGE
        
        # ... implementation similar to Flux2Pro

class NanoBananaProGenerator(BaseImageGenerator):
    """Google Gemini 3 Image - Token-based pricing"""
    
    BASE_URL = "https://generativelanguage.googleapis.com/v1"
    TOKENS_PER_IMAGE = 1290
    COST_PER_MILLION_TOKENS = 30
    COST_PER_IMAGE = (TOKENS_PER_IMAGE / 1_000_000) * COST_PER_MILLION_TOKENS  # ~$0.039
    
    async def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        # ... implementation
```

### Video Generation Service

```python
# app/services/generation/video_generator.py
from typing import Optional
import aiohttp

from app.config import settings
from app.models.generation import VideoGenerationRequest, VideoGenerationResult
from app.services.cost_tracker import CostTracker

class Veo31FastGenerator:
    """Google Veo 3.1 Fast - Per-second pricing with audio toggle"""
    
    BASE_URL = "https://generativelanguage.googleapis.com/v1"
    COST_PER_SECOND_SILENT = 0.10
    COST_PER_SECOND_AUDIO = 0.15
    
    def __init__(self):
        self.cost_tracker = CostTracker()
    
    async def generate(self, request: VideoGenerationRequest) -> VideoGenerationResult:
        cost_per_second = (
            self.COST_PER_SECOND_AUDIO if request.with_audio 
            else self.COST_PER_SECOND_SILENT
        )
        estimated_cost = cost_per_second * request.duration_seconds
        
        job_id = await self.cost_tracker.start_job(
            model_id="veo-3.1-fast",
            estimated_cost=estimated_cost,
            metadata={
                "duration": request.duration_seconds,
                "with_audio": request.with_audio
            }
        )
        
        # ... API call implementation

class KlingO1Generator:
    """Kuaishou Kling O1 - First/last frame interpolation"""
    
    COST_PER_SECOND = 0.112
    
    async def generate_transition(
        self, 
        first_frame_url: str,
        last_frame_url: str,
        duration_seconds: float,
        style_prompt: Optional[str] = None
    ) -> VideoGenerationResult:
        estimated_cost = self.COST_PER_SECOND * duration_seconds
        
        # ... implementation for keyframe interpolation

class Wan26Generator:
    """Alibaba Wan 2.6 via Replicate - Multi-modal video with audio sync"""
    
    BASE_URL = "https://api.replicate.com/v1"
    COST_PER_SECOND_720P = 0.04
    COST_PER_SECOND_1080P = 0.06
    
    async def generate_t2v(self, request: VideoGenerationRequest) -> VideoGenerationResult:
        """Text-to-video with native audio"""
        cost_per_second = (
            self.COST_PER_SECOND_1080P if request.resolution == "1080p"
            else self.COST_PER_SECOND_720P
        )
        estimated_cost = cost_per_second * request.duration_seconds
        
        # ... implementation
    
    async def generate_i2v(
        self,
        image_url: str,
        prompt: str,
        duration_seconds: float,
        resolution: str = "1080p"
    ) -> VideoGenerationResult:
        """Image-to-video with lip sync support"""
        # ... implementation
```

---

## 5. Database Schema

### Schema Overview

All Lucidboard tables use the `lucidboard_` prefix to distinguish from shared Morpheus ecosystem tables.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              SUPABASE DATABASE                               │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  SHARED TABLES (Morpheus Ecosystem)                                         │
│  ├── projects                        # Parent projects                       │
│  ├── cineproagent_outputs            # Staging data from CineProAgent       │
│  └── project_references              # Entity reference images              │
│                                                                              │
│  LUCIDBOARD TABLES                                                          │
│  ├── lucidboard_storyboards          # Main storyboard container            │
│  ├── lucidboard_scenes               # Scene groupings                      │
│  ├── lucidboard_frames               # Individual frames                    │
│  ├── lucidboard_frame_prompts        # Multi-modal prompts                  │
│  ├── lucidboard_frame_tags           # Canonical tags                       │
│  ├── lucidboard_transitions          # AI-generated transitions             │
│  ├── lucidboard_generation_jobs      # Generation queue                     │
│  ├── lucidboard_cost_ledger          # Cost tracking                        │
│  ├── lucidboard_edit_history         # Audit log                            │
│  └── lucidboard_timeline_markers     # User annotations                     │
│                                                                              │
│  STORAGE BUCKETS                                                            │
│  ├── lucidboard-frames               # Generated storyboard images          │
│  ├── lucidboard-videos               # Generated video clips                │
│  ├── lucidboard-audio                # Generated audio files                │
│  └── lucidboard-thumbnails           # Auto-generated thumbnails            │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Table Definitions

#### lucidboard_storyboards

```sql
CREATE TABLE lucidboard_storyboards (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    project_id UUID REFERENCES projects(id) ON DELETE SET NULL,
    
    -- Core metadata
    title TEXT NOT NULL,
    description TEXT,
    slug TEXT UNIQUE,
    
    -- Source data
    source_json JSONB NOT NULL,
    source_type TEXT DEFAULT 'cineproagent',  -- cineproagent, manual, import
    morpheus_version TEXT DEFAULT '2.0',
    
    -- Settings
    settings JSONB DEFAULT '{
        "default_aspect_ratio": "16:9",
        "default_frame_duration": 3,
        "default_image_model": "flux-2-pro",
        "default_video_model": "veo-3.1-fast-audio",
        "default_audio_model": "elevenlabs-3",
        "timeline_zoom": 1.0
    }'::jsonb,
    
    -- Stats (denormalized)
    total_frames INTEGER DEFAULT 0,
    total_scenes INTEGER DEFAULT 0,
    total_duration_seconds DECIMAL(10,2) DEFAULT 0,
    total_cost_usd DECIMAL(10,4) DEFAULT 0,
    
    -- Version control
    version INTEGER DEFAULT 1,
    parent_version_id UUID REFERENCES lucidboard_storyboards(id),
    status TEXT DEFAULT 'active',  -- active, archived, staging
    
    -- Timestamps
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_storyboards_user ON lucidboard_storyboards(user_id);
CREATE INDEX idx_storyboards_project ON lucidboard_storyboards(project_id);
CREATE INDEX idx_storyboards_status ON lucidboard_storyboards(status);
```

#### lucidboard_scenes

```sql
CREATE TABLE lucidboard_scenes (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    storyboard_id UUID NOT NULL REFERENCES lucidboard_storyboards(id) ON DELETE CASCADE,
    
    -- Scene identification
    scene_number INTEGER NOT NULL,
    scene_id TEXT NOT NULL,  -- "S01", "S02", etc.
    scene_title TEXT,
    scene_description TEXT,
    
    -- Location context
    primary_location_tag TEXT,  -- [LOC_THRONE_ROOM]
    location_reference_id UUID,
    
    -- Frame range
    start_frame_index INTEGER NOT NULL,
    end_frame_index INTEGER NOT NULL,
    
    -- Visual style
    lighting_notes TEXT,
    mood_notes TEXT,
    color_palette JSONB,  -- {"primary": "#1a1a2e", "secondary": "#16213e"}
    
    -- UI
    scene_color TEXT DEFAULT '#6366f1',
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(storyboard_id, scene_number)
);

CREATE INDEX idx_scenes_storyboard ON lucidboard_scenes(storyboard_id, scene_number);
```

#### lucidboard_frames

```sql
CREATE TABLE lucidboard_frames (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    storyboard_id UUID NOT NULL REFERENCES lucidboard_storyboards(id) ON DELETE CASCADE,
    scene_id UUID REFERENCES lucidboard_scenes(id) ON DELETE SET NULL,
    
    -- Frame identification (Morpheus Shot Notation)
    shot_id TEXT NOT NULL,  -- "1.2a" (scene.beat + variant)
    scene_number INTEGER NOT NULL,
    beat_number INTEGER NOT NULL,
    variant_letter CHAR(1),  -- a, b, c...
    
    -- Shot metadata
    shot_type TEXT NOT NULL,  -- KF, DLG, RXN, BRL, INS, ACT
    shot_size TEXT NOT NULL,  -- ELS, VLS, LS, MLS, MS, MCU, CU, ECU
    camera_angle TEXT,        -- EL, HA, LA, DA, OTS
    camera_movement TEXT,     -- STATIC, PAN, TILT, DOLLY, CRANE
    
    -- Timeline position
    frame_index INTEGER NOT NULL,
    start_time_seconds DECIMAL(10,3) DEFAULT 0,
    duration_seconds DECIMAL(10,3) DEFAULT 3.0,
    
    -- Generated assets
    thumbnail_url TEXT,
    image_url TEXT,
    video_url TEXT,
    audio_url TEXT,
    
    -- Generation status
    image_status TEXT DEFAULT 'pending',  -- pending, generating, complete, error
    video_status TEXT DEFAULT 'pending',
    audio_status TEXT DEFAULT 'pending',
    
    -- Tags (denormalized for fast display)
    character_tags TEXT[] DEFAULT '{}',
    location_tags TEXT[] DEFAULT '{}',
    prop_tags TEXT[] DEFAULT '{}',
    other_tags TEXT[] DEFAULT '{}',
    
    -- Cost tracking
    generation_cost_usd DECIMAL(10,4) DEFAULT 0,
    
    -- Raw data
    raw_frame_data JSONB,
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(storyboard_id, shot_id),
    UNIQUE(storyboard_id, frame_index)
);

CREATE INDEX idx_frames_timeline ON lucidboard_frames(storyboard_id, frame_index);
CREATE INDEX idx_frames_scene ON lucidboard_frames(storyboard_id, scene_number);
CREATE INDEX idx_frames_status ON lucidboard_frames(image_status, video_status);
CREATE INDEX idx_frames_char_tags ON lucidboard_frames USING GIN(character_tags);
CREATE INDEX idx_frames_loc_tags ON lucidboard_frames USING GIN(location_tags);
```

#### lucidboard_frame_prompts

```sql
CREATE TABLE lucidboard_frame_prompts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    frame_id UUID NOT NULL REFERENCES lucidboard_frames(id) ON DELETE CASCADE,
    
    -- Prompt type
    prompt_type TEXT NOT NULL,  -- image, video, dialogue, sound, ambient
    
    -- Content
    prompt_text TEXT NOT NULL,
    negative_prompt TEXT,
    
    -- Target model
    target_model TEXT,  -- flux-2-pro, veo-3.1-fast, elevenlabs-3, etc.
    target_platform TEXT,  -- bfl, google, replicate, elevenlabs
    
    -- Model-specific parameters
    parameters JSONB DEFAULT '{}',  -- steps, guidance, seed, etc.
    
    -- Generation
    generation_status TEXT DEFAULT 'pending',
    generated_asset_url TEXT,
    generation_cost_usd DECIMAL(10,4),
    generation_job_id UUID,
    
    -- Versioning
    version INTEGER DEFAULT 1,
    is_active BOOLEAN DEFAULT TRUE,
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(frame_id, prompt_type, target_model, version)
);

CREATE INDEX idx_prompts_frame ON lucidboard_frame_prompts(frame_id);
CREATE INDEX idx_prompts_type ON lucidboard_frame_prompts(prompt_type);
CREATE INDEX idx_prompts_status ON lucidboard_frame_prompts(generation_status);
```

#### lucidboard_frame_tags

```sql
CREATE TABLE lucidboard_frame_tags (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    frame_id UUID NOT NULL REFERENCES lucidboard_frames(id) ON DELETE CASCADE,
    
    -- Tag info
    canonical_tag TEXT NOT NULL,  -- [CHAR_MEI], [LOC_THRONE_ROOM]
    tag_category TEXT NOT NULL,   -- CHAR, LOC, PROP, VFX, SND, etc.
    display_name TEXT,            -- "Mei", "Throne Room"
    
    -- Reference link
    reference_id UUID,  -- FK to project_references
    reference_image_url TEXT,
    
    -- Extraction metadata
    extraction_source TEXT DEFAULT 'prompt',  -- prompt, subjects, manual
    confidence_tier TEXT DEFAULT 'explicit',  -- explicit, implied, speculated
    confidence_score DECIMAL(3,2) DEFAULT 1.0,
    
    -- Display
    display_position TEXT,  -- top, bottom
    display_order INTEGER DEFAULT 0,
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(frame_id, canonical_tag)
);

CREATE INDEX idx_tags_frame ON lucidboard_frame_tags(frame_id);
CREATE INDEX idx_tags_canonical ON lucidboard_frame_tags(canonical_tag);
CREATE INDEX idx_tags_category ON lucidboard_frame_tags(tag_category);
```

#### lucidboard_transitions

```sql
CREATE TABLE lucidboard_transitions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    storyboard_id UUID NOT NULL REFERENCES lucidboard_storyboards(id) ON DELETE CASCADE,
    
    -- Frames involved
    from_frame_id UUID NOT NULL REFERENCES lucidboard_frames(id) ON DELETE CASCADE,
    to_frame_id UUID NOT NULL REFERENCES lucidboard_frames(id) ON DELETE CASCADE,
    
    -- Transition config
    transition_type TEXT NOT NULL,  -- cut, dissolve, morph, wipe, custom
    duration_seconds DECIMAL(5,3) DEFAULT 1.0,
    
    -- For AI-generated transitions
    model_used TEXT,  -- kling-o1, veo-3.1-fast, luma-ray-3
    style_prompt TEXT,
    
    -- Generated asset
    video_url TEXT,
    thumbnail_url TEXT,
    
    -- Status
    generation_status TEXT DEFAULT 'pending',
    generation_cost_usd DECIMAL(10,4),
    generation_job_id UUID,
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(storyboard_id, from_frame_id, to_frame_id)
);

CREATE INDEX idx_transitions_storyboard ON lucidboard_transitions(storyboard_id);
CREATE INDEX idx_transitions_frames ON lucidboard_transitions(from_frame_id, to_frame_id);
```

#### lucidboard_generation_jobs

```sql
CREATE TABLE lucidboard_generation_jobs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES auth.users(id),
    storyboard_id UUID REFERENCES lucidboard_storyboards(id) ON DELETE SET NULL,
    
    -- Job type
    job_type TEXT NOT NULL,  -- image, video, audio, transition, analysis
    
    -- Target
    frame_id UUID REFERENCES lucidboard_frames(id) ON DELETE SET NULL,
    prompt_id UUID REFERENCES lucidboard_frame_prompts(id) ON DELETE SET NULL,
    transition_id UUID REFERENCES lucidboard_transitions(id) ON DELETE SET NULL,
    
    -- Model config
    model_id TEXT NOT NULL,  -- flux-2-pro, veo-3.1-fast, etc.
    model_provider TEXT NOT NULL,  -- bfl, google, kling, luma, replicate, elevenlabs, xai
    
    -- Input
    input_data JSONB NOT NULL,  -- prompt, parameters, etc.
    
    -- Status
    status TEXT DEFAULT 'pending',  -- pending, queued, processing, complete, error, cancelled
    progress_percent INTEGER DEFAULT 0,
    
    -- Output
    output_url TEXT,
    output_metadata JSONB,
    
    -- Cost
    estimated_cost_usd DECIMAL(10,4),
    actual_cost_usd DECIMAL(10,4),
    
    -- Error handling
    error_message TEXT,
    retry_count INTEGER DEFAULT 0,
    max_retries INTEGER DEFAULT 3,
    
    -- Timing
    queued_at TIMESTAMPTZ,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_jobs_user ON lucidboard_generation_jobs(user_id);
CREATE INDEX idx_jobs_status ON lucidboard_generation_jobs(status);
CREATE INDEX idx_jobs_storyboard ON lucidboard_generation_jobs(storyboard_id);
CREATE INDEX idx_jobs_created ON lucidboard_generation_jobs(created_at DESC);
```

#### lucidboard_cost_ledger

```sql
CREATE TABLE lucidboard_cost_ledger (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES auth.users(id),
    storyboard_id UUID REFERENCES lucidboard_storyboards(id) ON DELETE SET NULL,
    job_id UUID REFERENCES lucidboard_generation_jobs(id) ON DELETE SET NULL,
    
    -- Transaction type
    transaction_type TEXT NOT NULL,  -- generation, refund, credit, platform_fee
    
    -- Model info
    model_id TEXT,
    model_provider TEXT,
    
    -- Amount
    amount_usd DECIMAL(10,4) NOT NULL,
    platform_fee_usd DECIMAL(10,4) DEFAULT 0,
    total_usd DECIMAL(10,4) NOT NULL,
    
    -- Balance tracking
    balance_before_usd DECIMAL(10,4),
    balance_after_usd DECIMAL(10,4),
    
    -- Details
    description TEXT,
    metadata JSONB DEFAULT '{}',
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_ledger_user ON lucidboard_cost_ledger(user_id);
CREATE INDEX idx_ledger_storyboard ON lucidboard_cost_ledger(storyboard_id);
CREATE INDEX idx_ledger_created ON lucidboard_cost_ledger(created_at DESC);
CREATE INDEX idx_ledger_type ON lucidboard_cost_ledger(transaction_type);
```

#### lucidboard_edit_history

```sql
CREATE TABLE lucidboard_edit_history (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES auth.users(id),
    storyboard_id UUID NOT NULL REFERENCES lucidboard_storyboards(id) ON DELETE CASCADE,
    
    -- Target
    target_type TEXT NOT NULL,  -- frame, prompt, tag, scene, transition
    target_id UUID NOT NULL,
    
    -- Change
    action TEXT NOT NULL,  -- create, update, delete, reorder
    field_changed TEXT,
    old_value JSONB,
    new_value JSONB,
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_history_storyboard ON lucidboard_edit_history(storyboard_id, created_at DESC);
CREATE INDEX idx_history_target ON lucidboard_edit_history(target_type, target_id);
```

#### lucidboard_timeline_markers

```sql
CREATE TABLE lucidboard_timeline_markers (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    storyboard_id UUID NOT NULL REFERENCES lucidboard_storyboards(id) ON DELETE CASCADE,
    
    marker_type TEXT NOT NULL,  -- scene_start, beat, note, bookmark, cue
    frame_index INTEGER NOT NULL,
    time_seconds DECIMAL(10,3),
    
    label TEXT,
    description TEXT,
    color TEXT DEFAULT '#f59e0b',
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_markers_storyboard ON lucidboard_timeline_markers(storyboard_id, frame_index);
```

### Row Level Security Policies

```sql
-- Enable RLS on all Lucidboard tables
ALTER TABLE lucidboard_storyboards ENABLE ROW LEVEL SECURITY;
ALTER TABLE lucidboard_scenes ENABLE ROW LEVEL SECURITY;
ALTER TABLE lucidboard_frames ENABLE ROW LEVEL SECURITY;
ALTER TABLE lucidboard_frame_prompts ENABLE ROW LEVEL SECURITY;
ALTER TABLE lucidboard_frame_tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE lucidboard_transitions ENABLE ROW LEVEL SECURITY;
ALTER TABLE lucidboard_generation_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE lucidboard_cost_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE lucidboard_edit_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE lucidboard_timeline_markers ENABLE ROW LEVEL SECURITY;

-- Storyboards: Users can only access their own
CREATE POLICY "Users can CRUD own storyboards" ON lucidboard_storyboards
    FOR ALL USING (auth.uid() = user_id);

-- Frames: Inherit from parent storyboard
CREATE POLICY "Users can access frames of own storyboards" ON lucidboard_frames
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM lucidboard_storyboards s
            WHERE s.id = lucidboard_frames.storyboard_id 
            AND s.user_id = auth.uid()
        )
    );

-- Similar policies for all child tables...
```

---

## 6. AI Model Documentation

### Model Overview

| Category | Model | Provider | Model ID | Cost | Best For |
|----------|-------|----------|----------|------|----------|
| **Image** | Flux 2 Pro | BFL | `flux-2-pro` | $0.03/MP | Production images, text rendering |
| **Image** | SeedDream 4.5 | ByteDance | `seeddream-4.5` | $0.025/img | Fast drafts, <2s generation |
| **Image** | Nano Banana Pro | Google | `gemini-3.0-pro-image` | $0.039/img | Photorealism |
| **Video** | Veo 3.1 Fast | Google | `veo-3.1-fast-generate-preview` | $0.10-0.15/s | Quick clips, audio sync |
| **Video** | Kling O1 | Kuaishou | `kling-o1` | $0.112/s | Transitions, keyframe interp |
| **Video** | Luma Ray 3 | Luma | `ray3-1080p-sdr` | $0.066/s | Dreamlike motion |
| **Video** | Wan 2.6 | Replicate | `wan-video/wan-2.6-*` | $0.06/s | Talking heads, lip sync |
| **Audio** | ElevenLabs 3 | ElevenLabs | `eleven_multilingual_v3` | $0.06/min | Dialogue |
| **Audio** | ElevenLabs SFX | ElevenLabs | `eleven_text_to_sound_v2` | $0.01/s | Sound effects |
| **Analysis** | Grok 4.1 Fast | xAI | `grok-4-1-fast` | $0.002/frame | Quality analysis |
| **Analysis** | Isaac 0.1 | Internal | `isaac-0.1-blur-detect` | $0.001/frame | Blur detection |

### Image Generation Models

#### Flux 2 Pro (Black Forest Labs)

```yaml
Model: flux-2-pro
Provider: Black Forest Labs
API Base: https://api.bfl.ai/v1

Pricing:
  type: megapixel
  cost_per_megapixel: $0.03
  examples:
    - 1024×1024 (1.0 MP): $0.030
    - 1920×1080 (2.07 MP): $0.062
    - 3840×2160 (8.3 MP): $0.249

Capabilities:
  - Multi-reference conditioning (up to 6 images)
  - State-of-the-art text rendering
  - Best-in-class prompt adherence
  - Resolution up to 4K

Parameters:
  prompt: string (required)
  width: int (default: 1024)
  height: int (default: 1024)
  num_inference_steps: int (default: 30)
  guidance_scale: float (default: 7.5)
  seed: int (optional)

Generation Time: ~2-3s
Quality Rating: ★★★★★
```

#### SeedDream 4.5 (ByteDance)

```yaml
Model: seeddream-4.5
Provider: ByteDance / BytePlus
API Base: https://api.byteplus.com/v1

Pricing:
  type: flat
  cost_per_image: $0.025
  cost_2k: $0.030

Capabilities:
  - Ultra-fast generation (<2s for 2K)
  - Natural-language editing
  - Up to 6 reference images
  - Bilingual support (EN/CN)

Parameters:
  prompt: string (required)
  width: int (default: 1024)
  height: int (default: 1024)
  reference_images: list[string] (optional, max 6)

Generation Time: ~1.5-2s
Quality Rating: ★★★★☆
```

#### Nano Banana Pro (Google Gemini 3)

```yaml
Model: gemini-3.0-pro-image
Provider: Google
API Base: https://generativelanguage.googleapis.com/v1

Pricing:
  type: token
  tokens_per_image: 1290
  cost_per_million_tokens: $30
  effective_cost_per_image: $0.039

Capabilities:
  - Multimodal native generation
  - Excellent photorealism
  - Strong text rendering
  - Native integration with Veo

Parameters:
  prompt: string (required)
  aspect_ratio: string (default: "1:1")

Generation Time: ~2-3s
Quality Rating: ★★★★★
```

### Video Generation Models

#### Veo 3.1 Fast (Google)

```yaml
Model: veo-3.1-fast-generate-preview
Provider: Google
API Base: https://generativelanguage.googleapis.com/v1

Pricing:
  without_audio: $0.10/second
  with_audio: $0.15/second
  examples:
    - 8s silent: $0.80
    - 8s with audio: $1.20
    - 60s with audio: $9.00

Capabilities:
  - Base: 8s generation
  - Extensions: +7s per extension (up to 20x)
  - Max duration: ~60s
  - Resolution: Up to 1080p
  - Native audio sync
  - Aspect ratios: 16:9, 9:16

Parameters:
  prompt: string (required)
  duration: float (default: 8)
  resolution: string (default: "1080p")
  aspect_ratio: string (default: "16:9")
  with_audio: bool (default: true)

Generation Time: ~30-45s
Quality Rating: ★★★★☆
```

#### Kling O1 (Kuaishou)

```yaml
Model: kling-o1
Provider: Kuaishou
API Base: https://api.klingai.com/v1

Pricing:
  cost_per_second: $0.112
  examples:
    - 5s: $0.56
    - 10s: $1.12

Capabilities:
  - First-frame-to-last-frame interpolation
  - Text-guided style control
  - Perfect for transitions
  - Character consistency

Parameters:
  first_frame_url: string (required)
  last_frame_url: string (required)
  duration: float (default: 5)
  style_prompt: string (optional)

Generation Time: ~60s
Quality Rating: ★★★★★

Best For:
  - Scene transitions
  - Morph effects
  - Timelapse animations
  - Narrative scene transitions
```

#### Luma Ray 3 with Reasoning

```yaml
Model: ray3-1080p-sdr
Provider: Luma Labs
API Base: https://api.lumalabs.ai/v1

Pricing:
  credits_per_5s_720p: 320
  credits_per_5s_1080p: 330
  estimated_cost_per_second: $0.066

Capabilities:
  - Reasoning mode for enhanced physics
  - Camera motion concepts (dolly, orbit)
  - Improved narrative coherence
  - Dreamlike motion quality
  - Max duration: 20s

Parameters:
  prompt: string (required)
  image_url: string (optional)
  duration: float (default: 5)
  resolution: string (default: "1080p")
  reasoning: bool (default: true)

Generation Time: ~40-50s
Quality Rating: ★★★★☆
```

#### Wan 2.6 (Alibaba via Replicate)

```yaml
Models:
  - wan-video/wan-2.6-t2v  # Text-to-video
  - wan-video/wan-2.6-i2v  # Image-to-video
  - wan-video/wan-2.6-r2v  # Reference-to-video

Provider: Alibaba (via Replicate)
API Base: https://api.replicate.com/v1

Pricing:
  720p: $0.04/second
  1080p: $0.06/second
  examples:
    - 5s @ 1080p: $0.30
    - 10s @ 1080p: $0.50
    - 15s @ 1080p: $0.70

Capabilities:
  - Native audio-visual sync
  - Accurate lip-sync
  - Multi-shot storytelling
  - Scene continuity
  - Character consistency (R2V)
  - Max duration: 15s (T2V/I2V), 10s (R2V)

T2V Parameters:
  prompt: string (required)
  duration: int (5, 10, or 15)
  resolution: string (720p, 1080p)
  aspect_ratio: string (16:9, 9:16, 1:1)
  multi_shots: bool (default: true)

I2V Parameters:
  image_url: string (required)
  prompt: string (required)
  duration: int
  resolution: string

R2V Parameters:
  reference_video_url: string (required)
  prompt: string (required)
  duration: int (max 10)

Generation Time: ~60-90s
Quality Rating: ★★★★★

Best For:
  - Talking head videos
  - UGC-style content
  - Social media (TikTok, Reels)
  - Educational content
```

### Audio Generation Models

#### ElevenLabs 3 (Text-to-Speech)

```yaml
Model: eleven_multilingual_v3
Provider: ElevenLabs
API Base: https://api.elevenlabs.io/v1

Pricing by Tier:
  creator: $0.15/minute
  pro: $0.12/minute
  scale: $0.09/minute (default)
  business: $0.06/minute

Character Conversion: ~150 chars = 1 minute

Capabilities:
  - 32+ languages
  - Enhanced emotional awareness
  - Voice cloning
  - Low latency (75-150ms)

Parameters:
  text: string (required)
  voice_id: string (required)
  model_id: string (default: "eleven_multilingual_v3")
  voice_settings:
    stability: float (0-1)
    similarity_boost: float (0-1)
    style: float (0-1)

Quality Rating: ★★★★★
```

#### ElevenLabs SFX (Sound Effects)

```yaml
Model: eleven_text_to_sound_v2
Provider: ElevenLabs
API Base: https://api.elevenlabs.io/v1

Pricing:
  with_duration: $0.01/second
  auto_duration: $0.02/generation

Capabilities:
  - Text-to-sound effects
  - Ambient generation
  - Customizable duration

Parameters:
  text: string (required)
  duration_seconds: float (optional)

Quality Rating: ★★★★☆
```

### Analysis Models

#### Grok 4.1 Fast (xAI)

```yaml
Model: grok-4-1-fast
Provider: xAI
API Base: https://api.x.ai/v1

Pricing:
  cost_per_frame: $0.002
  batch_10_frames: $0.018

Capabilities:
  - Frame quality analysis
  - Blur detection
  - Composition scoring
  - Motion stability analysis
  - Anchor frame selection
  - Continuity checking

Output Schema:
  blur_score: float (0-1, lower is better)
  stability_score: float (0-1, higher is better)
  composition_score: float (0-1, higher is better)
  recommended_as_anchor: bool
  issues: list[string]

Response Time: ~200ms
Quality Rating: ★★★★★
```

#### Isaac 0.1 (Internal)

```yaml
Model: isaac-0.1-blur-detect
Provider: Internal
API Base: N/A (local inference)

Pricing:
  cost_per_frame: $0.001

Capabilities:
  - Fast blur detection
  - Stability scoring
  - Pre-filter for expensive generation

Thresholds:
  blur_acceptable: < 0.3
  stability_good: > 0.7
  combined_excellent: > 0.8

Response Time: ~50ms
Quality Rating: ★★★★☆
```

---

## 7. Cost Tracking System

### Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           COST TRACKING FLOW                                 │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  1. PRE-GENERATION                                                          │
│  ┌──────────────────────────────────────────────────────────────────────┐   │
│  │ User selects frames → CostEstimator calculates → Show estimate modal │   │
│  │ User confirms → Create job with estimated_cost                        │   │
│  └──────────────────────────────────────────────────────────────────────┘   │
│                                                                              │
│  2. DURING GENERATION                                                        │
│  ┌──────────────────────────────────────────────────────────────────────┐   │
│  │ Job status: processing → Track progress → Update UI                   │   │
│  └──────────────────────────────────────────────────────────────────────┘   │
│                                                                              │
│  3. POST-GENERATION                                                          │
│  ┌──────────────────────────────────────────────────────────────────────┐   │
│  │ API returns → Calculate actual_cost → Add platform_fee (5%)          │   │
│  │ Write to lucidboard_cost_ledger → Update storyboard.total_cost_usd   │   │
│  └──────────────────────────────────────────────────────────────────────┘   │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Cost Calculation Service

```python
# app/services/cost_tracker.py
from decimal import Decimal
from typing import Optional
from datetime import datetime
import uuid

from app.config import settings
from app.services.supabase import supabase

class CostTracker:
    PLATFORM_FEE_PERCENT = Decimal("0.05")  # 5%
    
    # Model pricing constants
    PRICING = {
        # Image models
        "flux-2-pro": {"type": "megapixel", "cost_per_mp": Decimal("0.03")},
        "seeddream-4.5": {"type": "flat", "cost_1k": Decimal("0.025"), "cost_2k": Decimal("0.03")},
        "nano-banana-pro": {"type": "flat", "cost": Decimal("0.039")},
        
        # Video models
        "veo-3.1-fast-silent": {"type": "per_second", "cost": Decimal("0.10")},
        "veo-3.1-fast-audio": {"type": "per_second", "cost": Decimal("0.15")},
        "kling-o1": {"type": "per_second", "cost": Decimal("0.112")},
        "luma-ray-3": {"type": "per_second", "cost": Decimal("0.066")},
        "wan-2.6-720p": {"type": "per_second", "cost": Decimal("0.04")},
        "wan-2.6-1080p": {"type": "per_second", "cost": Decimal("0.06")},
        
        # Audio models
        "elevenlabs-3": {"type": "per_minute", "cost": Decimal("0.06")},
        "elevenlabs-sfx": {"type": "per_second", "cost": Decimal("0.01")},
        
        # Analysis models
        "grok-4.1-fast": {"type": "per_frame", "cost": Decimal("0.002")},
        "isaac-0.1": {"type": "per_frame", "cost": Decimal("0.001")},
    }
    
    def calculate_image_cost(
        self, 
        model_id: str, 
        width: int, 
        height: int,
        count: int = 1
    ) -> dict:
        """Calculate cost for image generation"""
        pricing = self.PRICING.get(model_id)
        if not pricing:
            raise ValueError(f"Unknown model: {model_id}")
        
        if pricing["type"] == "megapixel":
            megapixels = Decimal(width * height) / Decimal(1_000_000)
            base_cost = megapixels * pricing["cost_per_mp"] * count
        elif pricing["type"] == "flat":
            is_2k = width >= 2048 or height >= 2048
            unit_cost = pricing.get("cost_2k") if is_2k else pricing.get("cost_1k", pricing.get("cost"))
            base_cost = unit_cost * count
        else:
            base_cost = pricing["cost"] * count
        
        platform_fee = base_cost * self.PLATFORM_FEE_PERCENT
        total = base_cost + platform_fee
        
        return {
            "subtotal": float(base_cost.quantize(Decimal("0.0001"))),
            "platform_fee": float(platform_fee.quantize(Decimal("0.01"))),
            "total": float(total.quantize(Decimal("0.01"))),
        }
    
    def calculate_video_cost(
        self, 
        model_id: str, 
        duration_seconds: float,
        with_audio: bool = False
    ) -> dict:
        """Calculate cost for video generation"""
        # Handle Veo audio toggle
        if model_id == "veo-3.1-fast":
            model_id = "veo-3.1-fast-audio" if with_audio else "veo-3.1-fast-silent"
        
        pricing = self.PRICING.get(model_id)
        if not pricing:
            raise ValueError(f"Unknown model: {model_id}")
        
        base_cost = Decimal(str(duration_seconds)) * pricing["cost"]
        platform_fee = base_cost * self.PLATFORM_FEE_PERCENT
        total = base_cost + platform_fee
        
        return {
            "subtotal": float(base_cost.quantize(Decimal("0.0001"))),
            "platform_fee": float(platform_fee.quantize(Decimal("0.01"))),
            "total": float(total.quantize(Decimal("0.01"))),
        }
    
    def calculate_audio_cost(
        self,
        model_id: str,
        duration_seconds: Optional[float] = None,
        character_count: Optional[int] = None
    ) -> dict:
        """Calculate cost for audio generation"""
        pricing = self.PRICING.get(model_id)
        if not pricing:
            raise ValueError(f"Unknown model: {model_id}")
        
        if pricing["type"] == "per_minute" and character_count:
            # TTS: ~150 chars per minute
            minutes = Decimal(character_count) / Decimal(150)
            base_cost = minutes * pricing["cost"]
        elif pricing["type"] == "per_second" and duration_seconds:
            base_cost = Decimal(str(duration_seconds)) * pricing["cost"]
        else:
            base_cost = pricing["cost"]
        
        platform_fee = base_cost * self.PLATFORM_FEE_PERCENT
        total = base_cost + platform_fee
        
        return {
            "subtotal": float(base_cost.quantize(Decimal("0.0001"))),
            "platform_fee": float(platform_fee.quantize(Decimal("0.01"))),
            "total": float(total.quantize(Decimal("0.01"))),
        }
    
    async def start_job(
        self,
        user_id: str,
        storyboard_id: str,
        model_id: str,
        estimated_cost: float,
        metadata: dict = None
    ) -> str:
        """Create a generation job with estimated cost"""
        job_id = str(uuid.uuid4())
        
        await supabase.table("lucidboard_generation_jobs").insert({
            "id": job_id,
            "user_id": user_id,
            "storyboard_id": storyboard_id,
            "model_id": model_id,
            "model_provider": self._get_provider(model_id),
            "job_type": self._get_job_type(model_id),
            "input_data": metadata or {},
            "estimated_cost_usd": estimated_cost,
            "status": "pending",
            "queued_at": datetime.utcnow().isoformat(),
        }).execute()
        
        return job_id
    
    async def complete_job(
        self,
        job_id: str,
        actual_cost: float,
        output_url: str,
        output_metadata: dict = None
    ) -> None:
        """Mark job complete and log to cost ledger"""
        platform_fee = actual_cost * float(self.PLATFORM_FEE_PERCENT)
        total_cost = actual_cost + platform_fee
        
        # Update job
        job = await supabase.table("lucidboard_generation_jobs").update({
            "status": "complete",
            "actual_cost_usd": actual_cost,
            "output_url": output_url,
            "output_metadata": output_metadata,
            "completed_at": datetime.utcnow().isoformat(),
        }).eq("id", job_id).execute()
        
        job_data = job.data[0]
        
        # Log to cost ledger
        await supabase.table("lucidboard_cost_ledger").insert({
            "user_id": job_data["user_id"],
            "storyboard_id": job_data["storyboard_id"],
            "job_id": job_id,
            "transaction_type": "generation",
            "model_id": job_data["model_id"],
            "model_provider": job_data["model_provider"],
            "amount_usd": actual_cost,
            "platform_fee_usd": platform_fee,
            "total_usd": total_cost,
            "description": f"{job_data['job_type']} generation via {job_data['model_id']}",
        }).execute()
        
        # Update storyboard total cost
        await supabase.rpc("increment_storyboard_cost", {
            "storyboard_id": job_data["storyboard_id"],
            "amount": total_cost,
        }).execute()
    
    async def fail_job(self, job_id: str, error: str) -> None:
        """Mark job as failed"""
        await supabase.table("lucidboard_generation_jobs").update({
            "status": "error",
            "error_message": error,
            "completed_at": datetime.utcnow().isoformat(),
        }).eq("id", job_id).execute()
    
    def _get_provider(self, model_id: str) -> str:
        """Get provider name from model ID"""
        providers = {
            "flux-2-pro": "bfl",
            "seeddream-4.5": "bytedance",
            "nano-banana-pro": "google",
            "veo-3.1-fast": "google",
            "kling-o1": "kling",
            "luma-ray-3": "luma",
            "wan-2.6": "replicate",
            "elevenlabs": "elevenlabs",
            "grok-4.1-fast": "xai",
            "isaac-0.1": "internal",
        }
        for key, provider in providers.items():
            if model_id.startswith(key):
                return provider
        return "unknown"
    
    def _get_job_type(self, model_id: str) -> str:
        """Get job type from model ID"""
        if model_id in ["flux-2-pro", "seeddream-4.5", "nano-banana-pro"]:
            return "image"
        elif model_id.startswith(("veo", "kling", "luma", "wan")):
            return "video"
        elif model_id.startswith("elevenlabs"):
            return "audio"
        elif model_id in ["grok-4.1-fast", "isaac-0.1"]:
            return "analysis"
        return "unknown"
```

### Frontend Cost Estimate Component

```tsx
// components/generation/CostEstimate.tsx
import { useMemo } from 'react';
import { useStoryboardStore } from '@/stores/storyboardStore';
import { calculateImageCost, calculateVideoCost, calculateDialogueCost } from '@/lib/pricing';

interface CostEstimateProps {
  selectedFrameIds: string[];
  imageModel: string;
  videoModel: string;
  audioModel: string;
  withAudio: boolean;
  videoDuration: number;
}

export function CostEstimate({
  selectedFrameIds,
  imageModel,
  videoModel,
  audioModel,
  withAudio,
  videoDuration,
}: CostEstimateProps) {
  const frames = useStoryboardStore((s) => s.frames);
  const selectedFrames = frames.filter((f) => selectedFrameIds.includes(f.id));
  
  const estimate = useMemo(() => {
    // Images
    const imageCost = calculateImageCost(
      imageModel,
      1920, 1080, // Default 2K
      selectedFrames.length
    );
    
    // Videos
    const totalVideoSeconds = selectedFrames.length * videoDuration;
    const videoCost = calculateVideoCost(videoModel, totalVideoSeconds, withAudio);
    
    // Dialogue (estimate from prompts)
    const totalChars = selectedFrames
      .flatMap((f) => f.prompts.filter((p) => p.type === 'dialogue'))
      .reduce((sum, p) => sum + p.text.length, 0);
    const dialogueCost = calculateDialogueCost(totalChars, 'scale');
    
    const subtotal = imageCost.subtotal + videoCost.subtotal + dialogueCost.subtotal;
    const platformFee = subtotal * 0.05;
    const total = subtotal + platformFee;
    
    return {
      images: { count: selectedFrames.length, cost: imageCost.subtotal },
      videos: { count: selectedFrames.length, seconds: totalVideoSeconds, cost: videoCost.subtotal },
      dialogue: { chars: totalChars, cost: dialogueCost.subtotal },
      subtotal,
      platformFee,
      total,
    };
  }, [selectedFrames, imageModel, videoModel, audioModel, withAudio, videoDuration]);
  
  return (
    <div className="bg-zinc-900 rounded-lg p-4 border border-zinc-800">
      <h3 className="text-lg font-semibold mb-4">Cost Estimate</h3>
      
      <div className="space-y-2 text-sm">
        <div className="flex justify-between">
          <span className="text-zinc-400">Images ({estimate.images.count} frames)</span>
          <span>${estimate.images.cost.toFixed(2)}</span>
        </div>
        
        <div className="flex justify-between">
          <span className="text-zinc-400">Videos ({estimate.videos.seconds}s total)</span>
          <span>${estimate.videos.cost.toFixed(2)}</span>
        </div>
        
        <div className="flex justify-between">
          <span className="text-zinc-400">Dialogue ({estimate.dialogue.chars} chars)</span>
          <span>${estimate.dialogue.cost.toFixed(2)}</span>
        </div>
        
        <hr className="border-zinc-700 my-2" />
        
        <div className="flex justify-between">
          <span className="text-zinc-400">Subtotal</span>
          <span>${estimate.subtotal.toFixed(2)}</span>
        </div>
        
        <div className="flex justify-between">
          <span className="text-zinc-400">Platform Fee (5%)</span>
          <span>${estimate.platformFee.toFixed(2)}</span>
        </div>
        
        <hr className="border-zinc-700 my-2" />
        
        <div className="flex justify-between text-lg font-bold">
          <span>Total</span>
          <span className="text-green-400">${estimate.total.toFixed(2)}</span>
        </div>
      </div>
      
      <p className="text-xs text-zinc-500 mt-4">
        ⚠️ Actual costs may vary based on API pricing at runtime
      </p>
    </div>
  );
}
```

### User-Facing Cost Display Template

```
┌─────────────────────────────────────────────────────────────────┐
│  GENERATION COST ESTIMATE                                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  PROJECT: "Dawn Watching" (12 scenes, 47 frames)                │
│                                                                  │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ IMAGES                                                   │    │
│  │ Model: Flux 2 Pro @ 2K (2.07 MP)                        │    │
│  │ 47 frames × $0.062 = $2.91                              │    │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                  │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ VIDEO CLIPS                                              │    │
│  │ Model: Veo 3.1 Fast (with audio)                        │    │
│  │ 47 clips × 5s × $0.15/s = $35.25                        │    │
│  │ Extensions: 8 clips × 3s × $0.15/s = $3.60              │    │
│  │ Subtotal: $38.85                                         │    │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                  │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ TRANSITIONS                                              │    │
│  │ Model: Kling O1 (keyframe interpolation)                │    │
│  │ 11 transitions × 1s × $0.112/s = $1.23                  │    │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                  │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ AUDIO                                                    │    │
│  │ Model: ElevenLabs 3                                     │    │
│  │ Dialogue: 23 lines (~1,150 chars) = $0.46               │    │
│  │ SFX: 18 effects × 2s avg = $0.36                        │    │
│  │ Ambient: 4 beds × 30s avg = $1.20                       │    │
│  │ Subtotal: $2.02                                          │    │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                  │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ ANALYSIS                                                 │    │
│  │ Grok 4.1 Fast: 47 frames × $0.002 = $0.09               │    │
│  │ Isaac 0.1: 47 frames × $0.001 = $0.05                   │    │
│  │ Subtotal: $0.14                                          │    │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                  │
│  ─────────────────────────────────────────────────────────────  │
│                                                                  │
│  Generation Subtotal:          $45.15                           │
│  Platform Fee (5%):            $2.26                            │
│  ─────────────────────────────────────────────────────────────  │
│  ESTIMATED TOTAL:              $47.41                           │
│                                                                  │
│  Est. Generation Time: ~35 minutes                              │
│                                                                  │
│  [Cancel]                              [Confirm & Generate]     │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## 8. API Reference

### Storyboards

```
GET    /api/v1/storyboards              # List user's storyboards
POST   /api/v1/storyboards              # Create new storyboard
GET    /api/v1/storyboards/{id}         # Get storyboard by ID
PUT    /api/v1/storyboards/{id}         # Update storyboard
DELETE /api/v1/storyboards/{id}         # Delete storyboard
POST   /api/v1/storyboards/import       # Import from CineProAgent
```

### Frames

```
GET    /api/v1/storyboards/{id}/frames           # List frames
POST   /api/v1/storyboards/{id}/frames           # Create frame
GET    /api/v1/frames/{id}                       # Get frame
PUT    /api/v1/frames/{id}                       # Update frame
DELETE /api/v1/frames/{id}                       # Delete frame
POST   /api/v1/frames/{id}/duplicate             # Duplicate frame
POST   /api/v1/storyboards/{id}/frames/reorder   # Reorder frames
```

### Prompts

```
GET    /api/v1/frames/{id}/prompts      # List prompts for frame
POST   /api/v1/frames/{id}/prompts      # Create prompt
PUT    /api/v1/prompts/{id}             # Update prompt
DELETE /api/v1/prompts/{id}             # Delete prompt
```

### Generation

```
POST   /api/v1/generate/image           # Generate image
POST   /api/v1/generate/video           # Generate video
POST   /api/v1/generate/audio           # Generate audio
POST   /api/v1/generate/transition      # Generate transition
POST   /api/v1/generate/batch           # Batch generation
GET    /api/v1/generate/jobs            # List generation jobs
GET    /api/v1/generate/jobs/{id}       # Get job status
DELETE /api/v1/generate/jobs/{id}       # Cancel job
```

### Cost Tracking

```
GET    /api/v1/costs/estimate           # Get cost estimate
GET    /api/v1/costs/ledger             # Get cost ledger
GET    /api/v1/costs/summary            # Get cost summary
```

### Analysis

```
POST   /api/v1/analyze/frame            # Analyze single frame
POST   /api/v1/analyze/batch            # Batch analyze frames
GET    /api/v1/analyze/results/{id}     # Get analysis results
```

---

## 9. Deployment & Environment

### Environment Variables

```env
# =============================================================================
# LUCIDBOARD ENVIRONMENT CONFIGURATION
# =============================================================================

# App
APP_NAME=Lucidboard
NODE_ENV=production
DEBUG=false

# =============================================================================
# DATABASE (Supabase)
# =============================================================================
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_ANON_KEY=eyJhbGciOiJI...
SUPABASE_SERVICE_KEY=eyJhbGciOiJI...
DATABASE_URL=postgresql://postgres:password@db.your-project.supabase.co:5432/postgres

# =============================================================================
# AI PROVIDERS - IMAGE GENERATION
# =============================================================================
BFL_API_KEY=your-black-forest-labs-key           # Flux 2 Pro
BYTEDANCE_API_KEY=your-bytedance-key             # SeedDream 4.5
GOOGLE_API_KEY=your-google-api-key               # Nano Banana Pro, Veo 3.1

# =============================================================================
# AI PROVIDERS - VIDEO GENERATION
# =============================================================================
# Google API key shared with image (above)
KLING_API_KEY=your-kling-api-key                 # Kling O1
LUMA_API_KEY=your-luma-api-key                   # Luma Ray 3
REPLICATE_API_TOKEN=your-replicate-token         # Wan 2.6

# =============================================================================
# AI PROVIDERS - AUDIO GENERATION
# =============================================================================
ELEVENLABS_API_KEY=your-elevenlabs-api-key       # ElevenLabs 3, SFX

# =============================================================================
# AI PROVIDERS - ANALYSIS
# =============================================================================
XAI_API_KEY=your-xai-api-key                     # Grok 4.1 Fast

# =============================================================================
# INFRASTRUCTURE
# =============================================================================
REDIS_URL=redis://localhost:6379
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/1

# =============================================================================
# CORS & SECURITY
# =============================================================================
CORS_ORIGINS=["https://lucidboard.app","http://localhost:3000"]
SECRET_KEY=your-secret-key-here

# =============================================================================
# COST TRACKING
# =============================================================================
PLATFORM_FEE_PERCENT=0.05
```

### Docker Compose

```yaml
# docker-compose.yml
version: '3.8'

services:
  frontend:
    build:
      context: ./frontend
      dockerfile: Dockerfile
    ports:
      - "3000:3000"
    environment:
      - NEXT_PUBLIC_SUPABASE_URL=${SUPABASE_URL}
      - NEXT_PUBLIC_SUPABASE_ANON_KEY=${SUPABASE_ANON_KEY}
      - NEXT_PUBLIC_API_URL=http://backend:8000
    depends_on:
      - backend

  backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    ports:
      - "8000:8000"
    environment:
      - SUPABASE_URL=${SUPABASE_URL}
      - SUPABASE_SERVICE_KEY=${SUPABASE_SERVICE_KEY}
      - BFL_API_KEY=${BFL_API_KEY}
      - GOOGLE_API_KEY=${GOOGLE_API_KEY}
      - KLING_API_KEY=${KLING_API_KEY}
      - LUMA_API_KEY=${LUMA_API_KEY}
      - REPLICATE_API_TOKEN=${REPLICATE_API_TOKEN}
      - ELEVENLABS_API_KEY=${ELEVENLABS_API_KEY}
      - XAI_API_KEY=${XAI_API_KEY}
      - REDIS_URL=redis://redis:6379
    depends_on:
      - redis

  worker:
    build:
      context: ./backend
      dockerfile: Dockerfile
    command: celery -A app.workers.celery_app worker --loglevel=info
    environment:
      - CELERY_BROKER_URL=redis://redis:6379/0
      - CELERY_RESULT_BACKEND=redis://redis:6379/1
    depends_on:
      - redis
      - backend

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    volumes:
      - redis_data:/data

volumes:
  redis_data:
```

---

## Quick Reference — Model Pricing Summary

| Model | Provider | Cost | Unit |
|-------|----------|------|------|
| Flux 2 Pro | BFL | $0.03 | /MP |
| SeedDream 4.5 | ByteDance | $0.025 | /image |
| Nano Banana Pro | Google | $0.039 | /image |
| Veo 3.1 Fast (silent) | Google | $0.10 | /second |
| Veo 3.1 Fast (audio) | Google | $0.15 | /second |
| Kling O1 | Kuaishou | $0.112 | /second |
| Luma Ray 3 | Luma | $0.066 | /second |
| Wan 2.6 | Replicate | $0.06 | /second |
| ElevenLabs 3 | ElevenLabs | $0.06 | /minute |
| ElevenLabs SFX | ElevenLabs | $0.01 | /second |
| Grok 4.1 Fast | xAI | $0.002 | /frame |
| Isaac 0.1 | Internal | $0.001 | /frame |

**Platform Fee**: 5% on all generation costs

---

## Document History

| Version | Date | Changes |
|---------|------|---------|
| 2.0.0 | Dec 2024 | Complete rewrite with agreed model stack |
| — | — | Added Wan 2.6 via Replicate |
| — | — | Updated to Flux 2 Pro megapixel pricing |
| — | — | Added Veo 3.1 Fast with audio toggle |
| — | — | Added Kling O1 for transitions |
| — | — | Added comprehensive cost tracking system |
| — | — | Full database schema with `lucidboard_` prefix |

---

*End of Document*
