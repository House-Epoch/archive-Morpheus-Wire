# CineProAgent Implementation Plan

> **Version:** 1.0
> **Created:** 2025-12-28
> **Status:** Ready for Implementation
> **Architecture:** FastAPI + Next.js 16 + Supabase

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [System Architecture](#2-system-architecture)
3. [Database Schema](#3-database-schema)
4. [API Specification](#4-api-specification)
5. [Core Engine](#5-core-engine)
6. [Staging Processor](#6-staging-processor)
7. [Generator Clients](#7-generator-clients)
8. [Cost Tracking System](#8-cost-tracking-system)
9. [Frontend Components](#9-frontend-components)
10. [JSON Input Schema](#10-json-input-schema)
11. [Implementation Phases](#11-implementation-phases)
12. [Deployment](#12-deployment)
13. [Risk Mitigation](#13-risk-mitigation)

---

## 1. Executive Summary

### 1.1 What CineProAgent Does

CineProAgent transforms narrative content into production-ready creative prompts for audiovisual content generation:

```
INPUT                           OUTPUT
─────                           ──────
Text prompt or JSON    ───►     Image prompts (visual poetry)
describing a scene              Video prompts (motion choreography)
                                Dialogue prompts (voice performance scores)
                                Sound prompts (sonic landscapes)
```

### 1.2 Key Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| **Staging Model** | Claude Haiku 4.5 | Fast, cheap pre-processing |
| **Generator Model** | Grok 4.1 Fast | Cost-effective creative output |
| **Database** | Supabase PostgreSQL | Shared with parent app, full platform |
| **Backend** | FastAPI (async) | Matches existing stack |
| **Frontend** | Next.js 16 + React 19 | Matches existing stack |
| **Tag System** | `[scene.frame.camera]` | Breaks complex shots into achievable images |

### 1.3 Access Patterns

1. **Direct Access**: Users visit `cinepro.domain.com` for full UI
2. **Pipeline Feed**: Parent app POSTs to `/api/generate` for programmatic use
3. **Shared Data**: All apps use same Supabase for unified user/cost data

---

## 2. System Architecture

### 2.1 High-Level Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         CINEPRO SYSTEM                                   │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  FRONTEND (Next.js 16 + React 19)                                       │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │  • Input Form (text/JSON toggle)                                   │ │
│  │  • Generator Selection (checkboxes)                                │ │
│  │  • Cost Estimator (pre-run)                                        │ │
│  │  • Progress Indicator (realtime)                                   │ │
│  │  • Output Viewer (tabbed)                                          │ │
│  │  • Cost Dashboard                                                   │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│                                    │                                     │
│                                    ▼                                     │
│  API LAYER (FastAPI)                                                    │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │  POST /api/cinepro/generate     - Run full pipeline                │ │
│  │  POST /api/cinepro/stage        - Run staging only (preview)       │ │
│  │  POST /api/cinepro/estimate     - Get cost estimate                │ │
│  │  GET  /api/cinepro/session/{id} - Get session status/results       │ │
│  │  GET  /api/cinepro/costs        - Get cost summary                 │ │
│  │  GET  /api/cinepro/costs/invoice- Generate invoice                 │ │
│  │  GET  /api/cinepro/history      - Get past generations             │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│                                    │                                     │
│                                    ▼                                     │
│  CORE ENGINE (Python)                                                   │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │                                                                     │ │
│  │  ┌─────────────┐    ┌─────────────┐    ┌─────────────────────────┐│ │
│  │  │   INPUT     │    │   STAGING   │    │      GENERATORS         ││ │
│  │  │  HANDLER    │───►│  PROCESSOR  │───►│  (Parallel Execution)   ││ │
│  │  │             │    │  (Haiku)    │    │                         ││ │
│  │  │ • Text      │    │             │    │  ┌─────┐ ┌─────┐       ││ │
│  │  │ • JSON      │    │ • Scene     │    │  │Image│ │Video│       ││ │
│  │  │ • Validate  │    │   Split     │    │  └─────┘ └─────┘       ││ │
│  │  │             │    │ • Frame     │    │  ┌─────┐ ┌─────┐       ││ │
│  │  │             │    │   Direction │    │  │Dial.│ │Sound│       ││ │
│  │  │             │    │ • Shot      │    │  └─────┘ └─────┘       ││ │
│  │  │             │    │   Design    │    │                         ││ │
│  │  └─────────────┘    └─────────────┘    └─────────────────────────┘│ │
│  │                                                                     │ │
│  │  ┌─────────────────────────────────────────────────────────────┐   │ │
│  │  │                    COST TRACKER                              │   │ │
│  │  │  • Logs every API call                                       │   │ │
│  │  │  • Calculates costs                                          │   │ │
│  │  │  • Writes to Supabase                                        │   │ │
│  │  └─────────────────────────────────────────────────────────────┘   │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│                                    │                                     │
│                                    ▼                                     │
│  SUPABASE                                                               │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │  • PostgreSQL: sessions, api_calls, outputs                       │ │
│  │  • Storage: generated files (JSON, Markdown)                      │ │
│  │  • Auth: shared with parent app                                   │ │
│  │  • Realtime: live progress updates                                │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│                                                                          │
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Data Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           DATA FLOW                                      │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  MODE A: TEXT INPUT                                                      │
│  ──────────────────                                                      │
│                                                                          │
│  User Input (prose)                                                      │
│       │                                                                  │
│       ▼                                                                  │
│  ┌─────────────────────────────────────────────────────────────────┐    │
│  │  STAGING PROCESSOR (Claude Haiku 4.5)                           │    │
│  │                                                                  │    │
│  │  Input: "A woman sits at her vanity, brushing her hair..."      │    │
│  │                                                                  │    │
│  │  Output:                                                         │    │
│  │  {                                                               │    │
│  │    "scenes": [{                                                  │    │
│  │      "id": 1,                                                    │    │
│  │      "title": "Morning Ritual",                                  │    │
│  │      "frames": [{                                                │    │
│  │        "id": 1,                                                  │    │
│  │        "cameras": [{                                             │    │
│  │          "ref": "[1.1.cA]",                                      │    │
│  │          "shot_type": "MS",                                      │    │
│  │          "angle": "EL",                                          │    │
│  │          "description": "Woman at vanity, mid-stroke..."        │    │
│  │        }]                                                        │    │
│  │      }]                                                          │    │
│  │    }]                                                            │    │
│  │  }                                                               │    │
│  └─────────────────────────────────────────────────────────────────┘    │
│       │                                                                  │
│       ▼                                                                  │
│  SCENE GRAPH JSON (unified format)                                      │
│       │                                                                  │
│       └──────────────────────────────────────────────────────────────►  │
│                                                                          │
│  MODE B: JSON INPUT                                                      │
│  ──────────────────                                                      │
│                                                                          │
│  User Input (pre-structured JSON)                                       │
│       │                                                                  │
│       ▼                                                                  │
│  Validation (Pydantic)                                                  │
│       │                                                                  │
│       ▼                                                                  │
│  SCENE GRAPH JSON ◄──────────────────────────────────────────────────   │
│       │                                                                  │
│       ▼                                                                  │
│  ┌─────────────────────────────────────────────────────────────────┐    │
│  │  GENERATORS (Grok 4.1 Fast × 4, parallel)                       │    │
│  │                                                                  │    │
│  │  ┌───────────┐ ┌───────────┐ ┌───────────┐ ┌───────────┐       │    │
│  │  │   IMAGE   │ │   VIDEO   │ │ DIALOGUE  │ │   SOUND   │       │    │
│  │  │  ~$0.0045 │ │  ~$0.0035 │ │  ~$0.0028 │ │  ~$0.0035 │       │    │
│  │  └─────┬─────┘ └─────┬─────┘ └─────┬─────┘ └─────┬─────┘       │    │
│  │        │             │             │             │              │    │
│  │        ▼             ▼             ▼             ▼              │    │
│  │     JSON          JSON          JSON          JSON              │    │
│  │   + Markdown    + Markdown    + Markdown    + Markdown          │    │
│  └─────────────────────────────────────────────────────────────────┘    │
│       │                                                                  │
│       ▼                                                                  │
│  ┌─────────────────────────────────────────────────────────────────┐    │
│  │  OUTPUT ASSEMBLY                                                 │    │
│  │                                                                  │    │
│  │  • Combine all generator outputs                                │    │
│  │  • Save to Supabase Storage                                     │    │
│  │  • Log costs to PostgreSQL                                      │    │
│  │  • Return to client                                              │    │
│  └─────────────────────────────────────────────────────────────────┘    │
│                                                                          │
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.3 Camera Notation System

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    CANONICAL CAMERA NOTATION                             │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  FORMAT: [scene.frame.camera]                                           │
│                                                                          │
│  [1.1.cA]                                                                │
│   │ │  │                                                                 │
│   │ │  └─── Camera: Coverage angle (cA, cB, cC...)                      │
│   │ │        Multiple cameras = multiple angles for same moment         │
│   │ │                                                                    │
│   │ └────── Frame: Visual moment within scene (1, 2, 3...)             │
│   │                                                                      │
│   └──────── Scene: Scene number (1, 2, 3...)                            │
│                                                                          │
│  PURPOSE:                                                                │
│  ─────────                                                               │
│  Break complex moments into ACHIEVABLE shots.                           │
│                                                                          │
│  EXAMPLE: Two people doing different things                             │
│  ┌─────────────────────────────────────────────────────────────────┐    │
│  │  Frame 1.3: "Mei pours tea while General studies the board"    │    │
│  │                                                                  │    │
│  │  [1.3.cA] (CU) - Mei's hands pouring tea, steam rising          │    │
│  │  [1.3.cB] (MCU) - General's face, eyes on Go stones             │    │
│  │                                                                  │    │
│  │  One moment, two achievable images                              │    │
│  └─────────────────────────────────────────────────────────────────┘    │
│                                                                          │
│  EXAMPLE: Physically impossible single shot                             │
│  ┌─────────────────────────────────────────────────────────────────┐    │
│  │  Frame 2.1: "Mei watches Lin from balcony above"                │    │
│  │                                                                  │    │
│  │  IMPOSSIBLE: Behind Mei, seeing Lin's face below                │    │
│  │                                                                  │    │
│  │  [2.1.cA] (MS) - Behind Mei, looking down at Lin's back        │    │
│  │  [2.1.cB] (LA) - Lin's face looking up toward balcony          │    │
│  │                                                                  │    │
│  │  Complex geometry → simple achievable shots                     │    │
│  └─────────────────────────────────────────────────────────────────┘    │
│                                                                          │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Database Schema

### 3.1 Supabase Tables

```sql
-- ============================================================================
-- CINEPRO DATABASE SCHEMA
-- Run this in Supabase SQL Editor
-- ============================================================================

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================================
-- SESSIONS TABLE
-- Tracks each generation request
-- ============================================================================
CREATE TABLE cinepro_sessions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE,

    -- Input
    input_type VARCHAR(10) NOT NULL CHECK (input_type IN ('text', 'json')),
    input_content TEXT NOT NULL,
    input_hash VARCHAR(64),  -- SHA256 for caching/deduplication

    -- Configuration
    generators_requested TEXT[] NOT NULL,  -- ['image', 'video', 'dialogue', 'sound']
    staged_json JSONB,  -- Output from staging processor

    -- Status
    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'staging', 'generating', 'completed', 'failed')),
    error_message TEXT,

    -- Costs
    total_input_tokens INT DEFAULT 0,
    total_output_tokens INT DEFAULT 0,
    total_cost DECIMAL(10, 6) DEFAULT 0,

    -- Timestamps
    created_at TIMESTAMPTZ DEFAULT NOW(),
    completed_at TIMESTAMPTZ,

    -- Metadata
    metadata JSONB DEFAULT '{}'
);

-- Index for user queries
CREATE INDEX idx_sessions_user_id ON cinepro_sessions(user_id);
CREATE INDEX idx_sessions_created_at ON cinepro_sessions(created_at DESC);
CREATE INDEX idx_sessions_status ON cinepro_sessions(status);

-- ============================================================================
-- API CALLS TABLE
-- Tracks every LLM API call for cost accounting
-- ============================================================================
CREATE TABLE cinepro_api_calls (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_id UUID REFERENCES cinepro_sessions(id) ON DELETE CASCADE,

    -- Call details
    call_type VARCHAR(20) NOT NULL
        CHECK (call_type IN ('staging', 'image', 'video', 'dialogue', 'sound')),
    model_provider VARCHAR(20) NOT NULL,  -- 'anthropic', 'xai'
    model_id VARCHAR(50) NOT NULL,        -- 'claude-3-5-haiku-20241022', 'grok-4-1-fast'

    -- Token usage
    input_tokens INT NOT NULL,
    output_tokens INT NOT NULL,

    -- Cost calculation
    input_cost_per_m DECIMAL(10, 4) NOT NULL,
    output_cost_per_m DECIMAL(10, 4) NOT NULL,
    total_cost DECIMAL(10, 6) NOT NULL,

    -- Performance
    latency_ms INT,

    -- Status
    success BOOLEAN NOT NULL DEFAULT true,
    error_message TEXT,

    -- Timestamp
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for cost queries
CREATE INDEX idx_api_calls_session_id ON cinepro_api_calls(session_id);
CREATE INDEX idx_api_calls_created_at ON cinepro_api_calls(created_at DESC);
CREATE INDEX idx_api_calls_call_type ON cinepro_api_calls(call_type);

-- ============================================================================
-- OUTPUTS TABLE
-- Stores generated content with references to Storage
-- ============================================================================
CREATE TABLE cinepro_outputs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_id UUID REFERENCES cinepro_sessions(id) ON DELETE CASCADE,

    -- Output type
    generator_type VARCHAR(20) NOT NULL
        CHECK (generator_type IN ('image', 'video', 'dialogue', 'sound')),

    -- Content (stored inline for smaller outputs)
    content_json JSONB NOT NULL,
    content_markdown TEXT,

    -- Storage references (for larger files)
    storage_path_json TEXT,      -- e.g., 'outputs/{session_id}/image.json'
    storage_path_markdown TEXT,  -- e.g., 'outputs/{session_id}/image.md'

    -- Metadata
    frame_count INT,
    char_count INT,

    -- Timestamp
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for session queries
CREATE INDEX idx_outputs_session_id ON cinepro_outputs(session_id);

-- ============================================================================
-- COST SUMMARY VIEW
-- Aggregated view for invoice generation
-- ============================================================================
CREATE OR REPLACE VIEW cinepro_cost_summary AS
SELECT
    user_id,
    DATE_TRUNC('month', created_at) AS month,
    DATE_TRUNC('day', created_at) AS day,
    call_type,
    model_provider,
    model_id,
    COUNT(*) AS call_count,
    SUM(input_tokens) AS total_input_tokens,
    SUM(output_tokens) AS total_output_tokens,
    SUM(total_cost) AS total_cost
FROM cinepro_api_calls ac
JOIN cinepro_sessions s ON ac.session_id = s.id
GROUP BY user_id, month, day, call_type, model_provider, model_id;

-- ============================================================================
-- ROW LEVEL SECURITY
-- Users can only see their own data
-- ============================================================================
ALTER TABLE cinepro_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE cinepro_api_calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE cinepro_outputs ENABLE ROW LEVEL SECURITY;

-- Sessions: users see only their own
CREATE POLICY "Users can view own sessions" ON cinepro_sessions
    FOR SELECT USING (auth.uid() = user_id);

CREATE POLICY "Users can insert own sessions" ON cinepro_sessions
    FOR INSERT WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can update own sessions" ON cinepro_sessions
    FOR UPDATE USING (auth.uid() = user_id);

-- API Calls: users see calls from their sessions
CREATE POLICY "Users can view own api calls" ON cinepro_api_calls
    FOR SELECT USING (
        session_id IN (SELECT id FROM cinepro_sessions WHERE user_id = auth.uid())
    );

-- Outputs: users see outputs from their sessions
CREATE POLICY "Users can view own outputs" ON cinepro_outputs
    FOR SELECT USING (
        session_id IN (SELECT id FROM cinepro_sessions WHERE user_id = auth.uid())
    );

-- ============================================================================
-- STORAGE BUCKET
-- Run this separately or via Supabase dashboard
-- ============================================================================
-- Create bucket for generated outputs
-- INSERT INTO storage.buckets (id, name, public)
-- VALUES ('cinepro-outputs', 'cinepro-outputs', false);
```

### 3.2 Storage Structure

```
cinepro-outputs/                    (Supabase Storage Bucket)
└── {user_id}/
    └── {session_id}/
        ├── staged.json             (Staging processor output)
        ├── image_prompts.json
        ├── image_prompts.md
        ├── video_prompts.json
        ├── video_prompts.md
        ├── dialogue_prompts.json
        ├── dialogue_prompts.md
        ├── sound_prompts.json
        └── sound_prompts.md
```

---

## 4. API Specification

### 4.1 Endpoints Overview

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/cinepro/generate` | Run full generation pipeline |
| `POST` | `/api/cinepro/stage` | Run staging only (preview) |
| `POST` | `/api/cinepro/estimate` | Get cost estimate without running |
| `GET` | `/api/cinepro/session/{id}` | Get session status and results |
| `GET` | `/api/cinepro/costs` | Get cost summary |
| `GET` | `/api/cinepro/costs/invoice` | Generate invoice |
| `GET` | `/api/cinepro/history` | Get past generations |

### 4.2 Endpoint Details

#### POST /api/cinepro/generate

Run the full generation pipeline.

**Request:**
```json
{
  "input_type": "text",
  "content": "A young woman sits at her vanity in a candlelit chamber...",
  "generators": ["image", "video", "sound"]
}
```

Or with JSON input:
```json
{
  "input_type": "json",
  "content": {
    "scenes": [...]
  },
  "generators": ["image", "video", "dialogue", "sound"]
}
```

**Response:**
```json
{
  "session_id": "uuid",
  "status": "completed",
  "staged": {
    "scenes": [...]
  },
  "outputs": {
    "image": {
      "json": {...},
      "markdown": "..."
    },
    "video": {
      "json": {...},
      "markdown": "..."
    },
    "sound": {
      "json": {...},
      "markdown": "..."
    }
  },
  "costs": {
    "staging": {
      "input_tokens": 1234,
      "output_tokens": 2345,
      "cost": 0.0012
    },
    "image": {
      "input_tokens": 5234,
      "output_tokens": 7102,
      "cost": 0.0046
    },
    "total": {
      "input_tokens": 15000,
      "output_tokens": 18000,
      "cost": 0.0120
    }
  }
}
```

#### POST /api/cinepro/stage

Run staging only to preview scene breakdown before committing to generation.

**Request:**
```json
{
  "content": "A young woman sits at her vanity..."
}
```

**Response:**
```json
{
  "session_id": "uuid",
  "staged": {
    "scenes": [
      {
        "id": 1,
        "title": "Morning Ritual",
        "frames": [
          {
            "id": 1,
            "cameras": [
              {
                "ref": "[1.1.cA]",
                "shot_type": "MS",
                "angle": "EL",
                "description": "Woman at vanity, mid-stroke with comb"
              }
            ]
          }
        ]
      }
    ]
  },
  "estimate": {
    "image": 0.0045,
    "video": 0.0035,
    "dialogue": 0.0028,
    "sound": 0.0035,
    "total": 0.0143
  },
  "costs": {
    "staging": {
      "input_tokens": 500,
      "output_tokens": 1200,
      "cost": 0.0008
    }
  }
}
```

#### POST /api/cinepro/estimate

Get cost estimate without running anything.

**Request:**
```json
{
  "input_type": "text",
  "content": "...",
  "generators": ["image", "video"]
}
```

**Response:**
```json
{
  "estimated_costs": {
    "staging": 0.0008,
    "image": 0.0045,
    "video": 0.0035,
    "total": 0.0088
  },
  "estimated_tokens": {
    "input": 10000,
    "output": 12000
  }
}
```

#### GET /api/cinepro/session/{id}

Get session status and results (for async polling or realtime).

**Response:**
```json
{
  "session_id": "uuid",
  "status": "generating",
  "progress": {
    "staging": "completed",
    "image": "completed",
    "video": "running",
    "dialogue": "pending",
    "sound": "pending"
  },
  "outputs": {
    "image": {...}
  },
  "costs": {...}
}
```

#### GET /api/cinepro/costs

Get cost summary for the authenticated user.

**Query Parameters:**
- `period`: `day`, `week`, `month`, `all` (default: `month`)

**Response:**
```json
{
  "period": "month",
  "period_start": "2025-12-01",
  "period_end": "2025-12-31",
  "summary": {
    "total_sessions": 47,
    "total_cost": 0.5234,
    "by_generator": {
      "staging": {"calls": 47, "cost": 0.0376},
      "image": {"calls": 42, "cost": 0.1890},
      "video": {"calls": 38, "cost": 0.1330},
      "dialogue": {"calls": 35, "cost": 0.0980},
      "sound": {"calls": 40, "cost": 0.1400}
    },
    "by_day": [
      {"date": "2025-12-28", "cost": 0.0210, "sessions": 3}
    ]
  }
}
```

#### GET /api/cinepro/costs/invoice

Generate a formatted invoice.

**Query Parameters:**
- `month`: `2025-12` (default: current month)
- `format`: `json`, `markdown` (default: `json`)

**Response (JSON):**
```json
{
  "invoice": {
    "id": "CPA-2025-12",
    "period": "December 2025",
    "generated_at": "2025-12-31T23:59:59Z",
    "line_items": [
      {
        "generator": "Image Prompter",
        "model": "grok-4-1-fast",
        "calls": 42,
        "input_tokens": 218916,
        "output_tokens": 297684,
        "cost": 0.1890
      }
    ],
    "totals": {
      "calls": 178,
      "input_tokens": 873103,
      "output_tokens": 940015,
      "cost": 0.5234
    },
    "metrics": {
      "cost_per_session": 0.0111,
      "avg_tokens_per_session": 9644
    }
  }
}
```

#### GET /api/cinepro/history

Get past generation sessions.

**Query Parameters:**
- `limit`: number (default: 20)
- `offset`: number (default: 0)

**Response:**
```json
{
  "sessions": [
    {
      "id": "uuid",
      "created_at": "2025-12-28T16:45:00Z",
      "input_type": "text",
      "input_preview": "A young woman sits at her vanity...",
      "generators_run": ["image", "video", "sound"],
      "status": "completed",
      "total_cost": 0.0115,
      "frame_count": 8
    }
  ],
  "pagination": {
    "total": 47,
    "limit": 20,
    "offset": 0
  }
}
```

---

## 5. Core Engine

### 5.1 Project Structure

```
cinepro/
├── __init__.py
├── engine.py              # Main CineProEngine class
├── models.py              # Pydantic models
├── staging.py             # Staging processor (Haiku)
├── generators/
│   ├── __init__.py
│   ├── base.py            # Base generator class
│   ├── image.py           # Image prompter
│   ├── video.py           # Video prompter
│   ├── dialogue.py        # Dialogue prompter
│   └── sound.py           # Sound prompter
├── prompts/
│   ├── __init__.py
│   ├── staging.py         # Staging system prompt
│   ├── image.py           # Image system prompt
│   ├── video.py           # Video system prompt
│   ├── dialogue.py        # Dialogue system prompt
│   └── sound.py           # Sound system prompt
├── cost_tracker.py        # Cost tracking and logging
├── output_formatter.py    # JSON/Markdown formatting
├── db.py                  # Supabase client
└── config.py              # Configuration
```

### 5.2 Core Engine Class

```python
# cinepro/engine.py

import asyncio
from typing import Optional
from .models import (
    GenerateRequest,
    GenerateResponse,
    SessionStatus,
    CostBreakdown
)
from .staging import StagingProcessor
from .generators import ImageGenerator, VideoGenerator, DialogueGenerator, SoundGenerator
from .cost_tracker import CostTracker
from .db import SupabaseClient

class CineProEngine:
    """Main orchestrator for CineProAgent pipeline."""

    def __init__(self, db: SupabaseClient):
        self.db = db
        self.staging = StagingProcessor()
        self.generators = {
            "image": ImageGenerator(),
            "video": VideoGenerator(),
            "dialogue": DialogueGenerator(),
            "sound": SoundGenerator()
        }
        self.cost_tracker = CostTracker(db)

    async def generate(
        self,
        request: GenerateRequest,
        user_id: str
    ) -> GenerateResponse:
        """
        Run the full generation pipeline.

        1. Create session
        2. Stage input (if text)
        3. Run selected generators in parallel
        4. Assemble outputs
        5. Log costs
        """
        # Create session
        session = await self.db.create_session(
            user_id=user_id,
            input_type=request.input_type,
            input_content=request.content,
            generators_requested=request.generators
        )

        try:
            # Update status
            await self.db.update_session_status(session.id, SessionStatus.STAGING)

            # Stage input if text
            if request.input_type == "text":
                staged = await self.staging.process(
                    content=request.content,
                    session_id=session.id,
                    cost_tracker=self.cost_tracker
                )
            else:
                # JSON input - validate and use directly
                staged = self._validate_json_input(request.content)

            # Save staged output
            await self.db.update_session_staged(session.id, staged)

            # Update status
            await self.db.update_session_status(session.id, SessionStatus.GENERATING)

            # Run generators in parallel
            outputs = await self._run_generators(
                staged=staged,
                generators=request.generators,
                session_id=session.id
            )

            # Calculate total costs
            costs = await self.cost_tracker.get_session_costs(session.id)

            # Update session as completed
            await self.db.complete_session(
                session_id=session.id,
                total_cost=costs.total
            )

            return GenerateResponse(
                session_id=session.id,
                status=SessionStatus.COMPLETED,
                staged=staged,
                outputs=outputs,
                costs=costs
            )

        except Exception as e:
            await self.db.fail_session(session.id, str(e))
            raise

    async def _run_generators(
        self,
        staged: dict,
        generators: list[str],
        session_id: str
    ) -> dict:
        """Run selected generators in parallel."""

        tasks = []
        for gen_name in generators:
            generator = self.generators[gen_name]
            task = generator.generate(
                scene_graph=staged,
                session_id=session_id,
                cost_tracker=self.cost_tracker
            )
            tasks.append((gen_name, task))

        # Run all in parallel
        results = await asyncio.gather(
            *[task for _, task in tasks],
            return_exceptions=True
        )

        outputs = {}
        for (gen_name, _), result in zip(tasks, results):
            if isinstance(result, Exception):
                outputs[gen_name] = {"error": str(result)}
            else:
                outputs[gen_name] = result

        return outputs

    def _validate_json_input(self, content: dict) -> dict:
        """Validate JSON input matches expected schema."""
        # Pydantic validation happens here
        from .models import SceneGraph
        scene_graph = SceneGraph(**content)
        return scene_graph.model_dump()
```

### 5.3 Pydantic Models

```python
# cinepro/models.py

from pydantic import BaseModel, Field
from typing import Optional, Literal
from enum import Enum

class SessionStatus(str, Enum):
    PENDING = "pending"
    STAGING = "staging"
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"

class GeneratorType(str, Enum):
    IMAGE = "image"
    VIDEO = "video"
    DIALOGUE = "dialogue"
    SOUND = "sound"

# ============================================================================
# REQUEST MODELS
# ============================================================================

class GenerateRequest(BaseModel):
    input_type: Literal["text", "json"]
    content: str | dict
    generators: list[GeneratorType] = Field(
        default=[GeneratorType.IMAGE, GeneratorType.VIDEO,
                 GeneratorType.DIALOGUE, GeneratorType.SOUND]
    )

class StageRequest(BaseModel):
    content: str

class EstimateRequest(BaseModel):
    input_type: Literal["text", "json"]
    content: str | dict
    generators: list[GeneratorType]

# ============================================================================
# SCENE GRAPH MODELS
# ============================================================================

class CameraSetup(BaseModel):
    ref: str  # [1.1.cA]
    shot_type: str  # MS, CU, WS, etc.
    angle: str  # EL, HA, LA, etc.
    description: str
    movement: Optional[str] = None

class Frame(BaseModel):
    id: int
    cameras: list[CameraSetup]
    action: Optional[str] = None
    dialogue: Optional[list[dict]] = None
    duration: Optional[float] = None

class Scene(BaseModel):
    id: int
    title: str
    frames: list[Frame]
    environment: Optional[str] = None

class SceneGraph(BaseModel):
    scenes: list[Scene]
    metadata: Optional[dict] = None

# ============================================================================
# RESPONSE MODELS
# ============================================================================

class CostItem(BaseModel):
    input_tokens: int
    output_tokens: int
    cost: float

class CostBreakdown(BaseModel):
    staging: Optional[CostItem] = None
    image: Optional[CostItem] = None
    video: Optional[CostItem] = None
    dialogue: Optional[CostItem] = None
    sound: Optional[CostItem] = None
    total: CostItem

class GeneratorOutput(BaseModel):
    json: dict
    markdown: str

class GenerateResponse(BaseModel):
    session_id: str
    status: SessionStatus
    staged: dict
    outputs: dict[str, GeneratorOutput | dict]  # dict for errors
    costs: CostBreakdown

class StageResponse(BaseModel):
    session_id: str
    staged: dict
    estimate: dict[str, float]
    costs: CostBreakdown

class SessionProgress(BaseModel):
    staging: SessionStatus
    image: Optional[SessionStatus] = None
    video: Optional[SessionStatus] = None
    dialogue: Optional[SessionStatus] = None
    sound: Optional[SessionStatus] = None
```

---

## 6. Staging Processor

### 6.1 Overview

The Staging Processor uses Claude Haiku 4.5 to transform prose into structured scene graphs with canonical camera notation.

### 6.2 Implementation

```python
# cinepro/staging.py

import anthropic
from .config import settings
from .models import SceneGraph
from .cost_tracker import CostTracker

class StagingProcessor:
    """
    Transforms prose input into structured scene graph.
    Uses Claude Haiku 4.5 for fast, cheap processing.
    """

    MODEL_ID = "claude-3-5-haiku-20241022"
    INPUT_COST_PER_M = 0.80   # $0.80 per million input tokens
    OUTPUT_COST_PER_M = 4.00  # $4.00 per million output tokens

    def __init__(self):
        self.client = anthropic.AsyncAnthropic(
            api_key=settings.ANTHROPIC_API_KEY
        )

    async def process(
        self,
        content: str,
        session_id: str,
        cost_tracker: CostTracker
    ) -> dict:
        """
        Process prose content into scene graph.

        Steps:
        1. Scene Splitting - Identify scene boundaries
        2. Frame Direction - Break into visual moments
        3. Shot Design - Assign [scene.frame.camera] notation
        """

        response = await self.client.messages.create(
            model=self.MODEL_ID,
            max_tokens=8192,
            system=STAGING_SYSTEM_PROMPT,
            messages=[
                {"role": "user", "content": content}
            ]
        )

        # Log costs
        await cost_tracker.log_call(
            session_id=session_id,
            call_type="staging",
            model_provider="anthropic",
            model_id=self.MODEL_ID,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            input_cost_per_m=self.INPUT_COST_PER_M,
            output_cost_per_m=self.OUTPUT_COST_PER_M
        )

        # Parse response
        result = self._parse_response(response.content[0].text)

        return result

    def _parse_response(self, text: str) -> dict:
        """Extract JSON from response."""
        import json
        import re

        # Try to find JSON in code block
        json_match = re.search(r'```json?\s*([\s\S]*?)\s*```', text)
        if json_match:
            return json.loads(json_match.group(1))

        # Try to parse entire response as JSON
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Find JSON object
        json_match = re.search(r'\{[\s\S]*\}', text)
        if json_match:
            return json.loads(json_match.group())

        raise ValueError("Could not parse staging response as JSON")


STAGING_SYSTEM_PROMPT = """You are a CINEMATOGRAPHIC DIRECTOR that transforms prose into structured scene breakdowns.

Your job is to:
1. SPLIT the narrative into discrete SCENES (based on location, time, or significant shifts)
2. BREAK each scene into FRAMES (distinct visual moments)
3. ASSIGN CAMERA SETUPS using [scene.frame.camera] notation

## CAMERA NOTATION: [scene.frame.camera]

Format: [1.1.cA], [1.1.cB], [1.2.cA], etc.

- Scene: The scene number (1, 2, 3...)
- Frame: Visual moment within scene (1, 2, 3...)
- Camera: Coverage angle (cA, cB, cC...)

USE MULTIPLE CAMERAS when:
- Two subjects doing different things simultaneously
- Complex geometry (can't see both faces in one shot)
- Need for reaction shots / reverse angles
- OTS dialogue coverage

## SHOT TYPES

| Code | Name | Usage |
|------|------|-------|
| EWS | Extreme Wide | Establishing, scope |
| WS | Wide Shot | Full environment + characters |
| MWS | Medium Wide | Characters in environment |
| MS | Medium Shot | Waist-up framing |
| MCU | Medium Close-Up | Chest-up framing |
| CU | Close-Up | Face/detail focus |
| ECU | Extreme Close-Up | Isolated detail |
| INS | Insert | Object/action detail |
| OTS | Over-the-Shoulder | Dialogue coverage |
| POV | Point-of-View | Character perspective |

## CAMERA ANGLES

| Code | Name | Usage |
|------|------|-------|
| EL | Eye Level | Neutral, objective |
| HA | High Angle | Vulnerability, scope |
| LA | Low Angle | Power, dominance |
| DA | Dutch Angle | Unease, disorientation |
| OTS | Over-the-Shoulder | Dialogue, relationship |

## OUTPUT FORMAT

Return ONLY valid JSON:

```json
{
  "scenes": [
    {
      "id": 1,
      "title": "Scene Title",
      "frames": [
        {
          "id": 1,
          "cameras": [
            {
              "ref": "[1.1.cA]",
              "shot_type": "MS",
              "angle": "EL",
              "description": "What this camera captures",
              "movement": "static"
            },
            {
              "ref": "[1.1.cB]",
              "shot_type": "CU",
              "angle": "LA",
              "description": "Alternate angle for same moment"
            }
          ],
          "action": "What happens in this frame",
          "dialogue": [
            {"speaker": "Character", "line": "What they say"}
          ],
          "duration": 3.0
        }
      ]
    }
  ]
}
```

## RULES

1. Every frame gets at least one camera [X.X.cA]
2. Add cB, cC when ONE shot cannot capture the moment
3. Shot type must be appropriate for what needs to be visible
4. Include dialogue if present in the source
5. Estimate duration in seconds
6. Keep descriptions concise but specific"""
```

---

## 7. Generator Clients

### 7.1 Base Generator

```python
# cinepro/generators/base.py

from abc import ABC, abstractmethod
import aiohttp
from ..config import settings
from ..cost_tracker import CostTracker

class BaseGenerator(ABC):
    """Base class for all generators."""

    MODEL_ID = "grok-4-1-fast"
    BASE_URL = "https://api.x.ai/v1"
    INPUT_COST_PER_M = 0.20   # $0.20 per million
    OUTPUT_COST_PER_M = 0.50  # $0.50 per million
    MAX_TOKENS = 16384
    TEMPERATURE = 0.7
    TOP_P = 0.9

    @property
    @abstractmethod
    def generator_type(self) -> str:
        """Return generator type: 'image', 'video', 'dialogue', 'sound'"""
        pass

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        """Return the system prompt for this generator."""
        pass

    async def generate(
        self,
        scene_graph: dict,
        session_id: str,
        cost_tracker: CostTracker
    ) -> dict:
        """Generate prompts from scene graph."""

        import json

        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{self.BASE_URL}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.XAI_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": self.MODEL_ID,
                    "max_tokens": self.MAX_TOKENS,
                    "temperature": self.TEMPERATURE,
                    "top_p": self.TOP_P,
                    "messages": [
                        {"role": "system", "content": self.system_prompt},
                        {"role": "user", "content": json.dumps(scene_graph, indent=2)}
                    ]
                }
            ) as response:
                result = await response.json()

        # Extract content
        content = result["choices"][0]["message"]["content"]
        usage = result.get("usage", {})

        # Log costs
        await cost_tracker.log_call(
            session_id=session_id,
            call_type=self.generator_type,
            model_provider="xai",
            model_id=self.MODEL_ID,
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            input_cost_per_m=self.INPUT_COST_PER_M,
            output_cost_per_m=self.OUTPUT_COST_PER_M
        )

        # Parse and format output
        parsed = self._parse_response(content)
        markdown = self._format_markdown(parsed)

        return {
            "json": parsed,
            "markdown": markdown
        }

    def _parse_response(self, text: str) -> dict:
        """Extract JSON from response."""
        import json
        import re

        # Try code block
        json_match = re.search(r'```json?\s*([\s\S]*?)\s*```', text)
        if json_match:
            return json.loads(json_match.group(1))

        # Try direct JSON
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Find JSON object
        json_match = re.search(r'\{[\s\S]*\}', text)
        if json_match:
            return json.loads(json_match.group())

        raise ValueError(f"Could not parse {self.generator_type} response as JSON")

    @abstractmethod
    def _format_markdown(self, parsed: dict) -> str:
        """Format parsed output as Markdown."""
        pass
```

### 7.2 Image Generator

```python
# cinepro/generators/image.py

from .base import BaseGenerator
from ..prompts.image import IMAGE_PROMPTER_SYSTEM_PROMPT

class ImageGenerator(BaseGenerator):
    """Generates visual poetry prompts for image generation."""

    @property
    def generator_type(self) -> str:
        return "image"

    @property
    def system_prompt(self) -> str:
        return IMAGE_PROMPTER_SYSTEM_PROMPT

    def _format_markdown(self, parsed: dict) -> str:
        """Format image prompts as Markdown."""
        lines = ["# Image Prompts\n"]

        if "style_tag" in parsed:
            lines.append(f"**Style Tag:** {parsed['style_tag']}\n")

        for prompt in parsed.get("image_prompts", []):
            lines.append(f"## {prompt.get('frame_id', 'Unknown')}\n")
            lines.append(f"**Scene:** {prompt.get('scene_number', '?')}\n")
            lines.append(f"**Subjects:** {', '.join(prompt.get('subjects', []))}\n")

            if comp := prompt.get("composition"):
                lines.append(f"**Shot:** {comp.get('shot_type', '?')} @ {comp.get('camera_angle', '?')}\n")
                lines.append(f"**Camera Position:** {comp.get('camera_position', '?')}\n")

            lines.append(f"\n### Prompt\n\n{prompt.get('prompt', '')}\n")
            lines.append(f"\n**Character Count:** {prompt.get('char_count', len(prompt.get('prompt', '')))}\n")
            lines.append("\n---\n")

        return "\n".join(lines)
```

### 7.3 Video, Dialogue, Sound Generators

Follow same pattern as ImageGenerator with their respective system prompts from `shared/config.py`.

---

## 8. Cost Tracking System

### 8.1 Cost Tracker Implementation

```python
# cinepro/cost_tracker.py

from decimal import Decimal
from .db import SupabaseClient
from .models import CostBreakdown, CostItem

class CostTracker:
    """Tracks and logs all API costs to Supabase."""

    def __init__(self, db: SupabaseClient):
        self.db = db

    async def log_call(
        self,
        session_id: str,
        call_type: str,
        model_provider: str,
        model_id: str,
        input_tokens: int,
        output_tokens: int,
        input_cost_per_m: float,
        output_cost_per_m: float,
        latency_ms: int = None,
        error: str = None
    ) -> None:
        """Log a single API call."""

        # Calculate cost
        input_cost = (input_tokens / 1_000_000) * input_cost_per_m
        output_cost = (output_tokens / 1_000_000) * output_cost_per_m
        total_cost = input_cost + output_cost

        await self.db.client.table("cinepro_api_calls").insert({
            "session_id": session_id,
            "call_type": call_type,
            "model_provider": model_provider,
            "model_id": model_id,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "input_cost_per_m": input_cost_per_m,
            "output_cost_per_m": output_cost_per_m,
            "total_cost": total_cost,
            "latency_ms": latency_ms,
            "success": error is None,
            "error_message": error
        }).execute()

        # Update session totals
        await self._update_session_totals(session_id)

    async def _update_session_totals(self, session_id: str) -> None:
        """Update session with aggregated costs."""

        result = await self.db.client.table("cinepro_api_calls")\
            .select("input_tokens, output_tokens, total_cost")\
            .eq("session_id", session_id)\
            .execute()

        total_input = sum(r["input_tokens"] for r in result.data)
        total_output = sum(r["output_tokens"] for r in result.data)
        total_cost = sum(float(r["total_cost"]) for r in result.data)

        await self.db.client.table("cinepro_sessions")\
            .update({
                "total_input_tokens": total_input,
                "total_output_tokens": total_output,
                "total_cost": total_cost
            })\
            .eq("id", session_id)\
            .execute()

    async def get_session_costs(self, session_id: str) -> CostBreakdown:
        """Get cost breakdown for a session."""

        result = await self.db.client.table("cinepro_api_calls")\
            .select("*")\
            .eq("session_id", session_id)\
            .execute()

        breakdown = {}
        total_input = 0
        total_output = 0
        total_cost = 0

        for call in result.data:
            call_type = call["call_type"]
            breakdown[call_type] = CostItem(
                input_tokens=call["input_tokens"],
                output_tokens=call["output_tokens"],
                cost=float(call["total_cost"])
            )
            total_input += call["input_tokens"]
            total_output += call["output_tokens"]
            total_cost += float(call["total_cost"])

        return CostBreakdown(
            staging=breakdown.get("staging"),
            image=breakdown.get("image"),
            video=breakdown.get("video"),
            dialogue=breakdown.get("dialogue"),
            sound=breakdown.get("sound"),
            total=CostItem(
                input_tokens=total_input,
                output_tokens=total_output,
                cost=total_cost
            )
        )

    async def get_user_costs(
        self,
        user_id: str,
        period: str = "month"
    ) -> dict:
        """Get aggregated costs for a user."""

        # Use the view for aggregation
        result = await self.db.client.rpc(
            "get_user_cost_summary",
            {"p_user_id": user_id, "p_period": period}
        ).execute()

        return result.data

    async def generate_invoice(
        self,
        user_id: str,
        month: str  # "2025-12"
    ) -> dict:
        """Generate invoice for a month."""

        # Get all calls for the month
        start_date = f"{month}-01"

        result = await self.db.client.table("cinepro_api_calls")\
            .select("*, cinepro_sessions!inner(user_id)")\
            .eq("cinepro_sessions.user_id", user_id)\
            .gte("created_at", start_date)\
            .execute()

        # Aggregate by generator
        line_items = {}
        for call in result.data:
            gen = call["call_type"]
            if gen not in line_items:
                line_items[gen] = {
                    "generator": gen,
                    "model": call["model_id"],
                    "calls": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cost": 0
                }
            line_items[gen]["calls"] += 1
            line_items[gen]["input_tokens"] += call["input_tokens"]
            line_items[gen]["output_tokens"] += call["output_tokens"]
            line_items[gen]["cost"] += float(call["total_cost"])

        # Calculate totals
        totals = {
            "calls": sum(li["calls"] for li in line_items.values()),
            "input_tokens": sum(li["input_tokens"] for li in line_items.values()),
            "output_tokens": sum(li["output_tokens"] for li in line_items.values()),
            "cost": sum(li["cost"] for li in line_items.values())
        }

        return {
            "invoice": {
                "id": f"CPA-{month}",
                "period": month,
                "line_items": list(line_items.values()),
                "totals": totals,
                "metrics": {
                    "cost_per_session": totals["cost"] / max(totals["calls"] / 5, 1),
                    "avg_tokens_per_call": (totals["input_tokens"] + totals["output_tokens"]) / max(totals["calls"], 1)
                }
            }
        }
```

---

## 9. Frontend Components

### 9.1 Component Structure

```
app/cinepro/
├── page.tsx                    # Main page
├── layout.tsx                  # Layout with navigation
├── components/
│   ├── InputForm.tsx           # Text/JSON input toggle
│   ├── GeneratorSelector.tsx   # Checkbox selection
│   ├── CostEstimator.tsx       # Pre-run cost display
│   ├── ProgressIndicator.tsx   # Realtime progress
│   ├── OutputViewer.tsx        # Tabbed output display
│   ├── OutputTab.tsx           # Single generator output
│   ├── CostDashboard.tsx       # Cost summary page
│   ├── InvoiceViewer.tsx       # Invoice display
│   └── HistoryList.tsx         # Past generations
├── hooks/
│   ├── useCinepro.ts           # Main API hook
│   ├── useCosts.ts             # Cost data hook
│   └── useSession.ts           # Session polling/realtime
├── lib/
│   ├── api.ts                  # API client
│   └── types.ts                # TypeScript types
└── stores/
    └── cineproStore.ts         # Zustand store
```

### 9.2 Main Page Component

```tsx
// app/cinepro/page.tsx

'use client';

import { useState } from 'react';
import { InputForm } from './components/InputForm';
import { GeneratorSelector } from './components/GeneratorSelector';
import { CostEstimator } from './components/CostEstimator';
import { ProgressIndicator } from './components/ProgressIndicator';
import { OutputViewer } from './components/OutputViewer';
import { useCinepro } from './hooks/useCinepro';

export default function CineProPage() {
  const [inputType, setInputType] = useState<'text' | 'json'>('text');
  const [content, setContent] = useState('');
  const [generators, setGenerators] = useState(['image', 'video', 'dialogue', 'sound']);

  const {
    generate,
    stage,
    isLoading,
    progress,
    result,
    error
  } = useCinepro();

  const handleGenerate = async () => {
    await generate({
      input_type: inputType,
      content: inputType === 'json' ? JSON.parse(content) : content,
      generators
    });
  };

  const handleStagePreview = async () => {
    await stage({ content });
  };

  return (
    <div className="container mx-auto p-6 max-w-6xl">
      <h1 className="text-3xl font-bold mb-8">CineProAgent</h1>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column: Input */}
        <div className="lg:col-span-2 space-y-6">
          <InputForm
            inputType={inputType}
            onInputTypeChange={setInputType}
            content={content}
            onContentChange={setContent}
          />

          <GeneratorSelector
            selected={generators}
            onChange={setGenerators}
          />

          <div className="flex gap-4">
            {inputType === 'text' && (
              <button
                onClick={handleStagePreview}
                disabled={isLoading || !content}
                className="px-4 py-2 border rounded hover:bg-gray-50"
              >
                Preview Staging
              </button>
            )}

            <button
              onClick={handleGenerate}
              disabled={isLoading || !content || generators.length === 0}
              className="px-6 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
            >
              {isLoading ? 'Generating...' : 'Generate'}
            </button>
          </div>
        </div>

        {/* Right Column: Cost & Progress */}
        <div className="space-y-6">
          <CostEstimator
            inputType={inputType}
            content={content}
            generators={generators}
          />

          {isLoading && (
            <ProgressIndicator progress={progress} />
          )}
        </div>
      </div>

      {/* Output */}
      {result && (
        <div className="mt-8">
          <OutputViewer
            outputs={result.outputs}
            costs={result.costs}
          />
        </div>
      )}

      {error && (
        <div className="mt-8 p-4 bg-red-50 border border-red-200 rounded">
          <p className="text-red-700">{error}</p>
        </div>
      )}
    </div>
  );
}
```

### 9.3 Key Components

```tsx
// app/cinepro/components/InputForm.tsx

'use client';

import { Tabs, TabsList, TabsTrigger, TabsContent } from '@radix-ui/react-tabs';

interface InputFormProps {
  inputType: 'text' | 'json';
  onInputTypeChange: (type: 'text' | 'json') => void;
  content: string;
  onContentChange: (content: string) => void;
}

export function InputForm({
  inputType,
  onInputTypeChange,
  content,
  onContentChange
}: InputFormProps) {
  return (
    <div className="border rounded-lg p-4">
      <Tabs value={inputType} onValueChange={(v) => onInputTypeChange(v as 'text' | 'json')}>
        <TabsList className="mb-4">
          <TabsTrigger value="text" className="px-4 py-2">
            Text Prompt
          </TabsTrigger>
          <TabsTrigger value="json" className="px-4 py-2">
            JSON Input
          </TabsTrigger>
        </TabsList>

        <TabsContent value="text">
          <textarea
            value={content}
            onChange={(e) => onContentChange(e.target.value)}
            placeholder="Describe your scene...

Example: A young woman sits at her vanity in a candlelit chamber, brushing her long black hair. She pauses mid-stroke, gazing toward the latticed window where dawn light filters through..."
            className="w-full h-64 p-3 border rounded font-mono text-sm"
          />
          <p className="mt-2 text-sm text-gray-500">
            Enter a prose description. CineProAgent will automatically break it into scenes,
            frames, and camera setups.
          </p>
        </TabsContent>

        <TabsContent value="json">
          <textarea
            value={content}
            onChange={(e) => onContentChange(e.target.value)}
            placeholder='Paste your scene graph JSON...

{
  "scenes": [
    {
      "id": 1,
      "title": "Morning Ritual",
      "frames": [
        {
          "id": 1,
          "cameras": [
            {
              "ref": "[1.1.cA]",
              "shot_type": "MS",
              "angle": "EL",
              "description": "Woman at vanity"
            }
          ]
        }
      ]
    }
  ]
}'
            className="w-full h-64 p-3 border rounded font-mono text-sm"
          />
          <p className="mt-2 text-sm text-gray-500">
            Paste a pre-structured scene graph. Staging will be skipped.
          </p>
        </TabsContent>
      </Tabs>
    </div>
  );
}
```

```tsx
// app/cinepro/components/GeneratorSelector.tsx

'use client';

import { Checkbox } from '@radix-ui/react-checkbox';
import { Image, Video, MessageSquare, Volume2 } from 'lucide-react';

const GENERATORS = [
  { id: 'image', label: 'Image Prompts', icon: Image, description: 'Visual poetry for image generation' },
  { id: 'video', label: 'Video Prompts', icon: Video, description: 'Motion choreography' },
  { id: 'dialogue', label: 'Dialogue Prompts', icon: MessageSquare, description: 'Voice performance scores' },
  { id: 'sound', label: 'Sound Prompts', icon: Volume2, description: 'Sonic landscapes' },
];

interface GeneratorSelectorProps {
  selected: string[];
  onChange: (selected: string[]) => void;
}

export function GeneratorSelector({ selected, onChange }: GeneratorSelectorProps) {
  const toggle = (id: string) => {
    if (selected.includes(id)) {
      onChange(selected.filter(s => s !== id));
    } else {
      onChange([...selected, id]);
    }
  };

  return (
    <div className="border rounded-lg p-4">
      <h3 className="font-semibold mb-3">Generators</h3>
      <div className="grid grid-cols-2 gap-3">
        {GENERATORS.map(gen => (
          <label
            key={gen.id}
            className={`flex items-start gap-3 p-3 border rounded cursor-pointer transition
              ${selected.includes(gen.id) ? 'border-blue-500 bg-blue-50' : 'hover:bg-gray-50'}`}
          >
            <Checkbox
              checked={selected.includes(gen.id)}
              onCheckedChange={() => toggle(gen.id)}
              className="mt-1"
            />
            <div>
              <div className="flex items-center gap-2">
                <gen.icon className="w-4 h-4" />
                <span className="font-medium">{gen.label}</span>
              </div>
              <p className="text-xs text-gray-500">{gen.description}</p>
            </div>
          </label>
        ))}
      </div>
    </div>
  );
}
```

```tsx
// app/cinepro/components/OutputViewer.tsx

'use client';

import { useState } from 'react';
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@radix-ui/react-tabs';
import { Download, Copy, Check } from 'lucide-react';
import { CostBreakdown, GeneratorOutput } from '../lib/types';

interface OutputViewerProps {
  outputs: Record<string, GeneratorOutput>;
  costs: CostBreakdown;
}

export function OutputViewer({ outputs, costs }: OutputViewerProps) {
  const [activeTab, setActiveTab] = useState(Object.keys(outputs)[0]);
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    const output = outputs[activeTab];
    await navigator.clipboard.writeText(
      JSON.stringify(output.json, null, 2)
    );
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleDownloadJson = () => {
    const output = outputs[activeTab];
    const blob = new Blob([JSON.stringify(output.json, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${activeTab}_prompts.json`;
    a.click();
  };

  const handleDownloadMarkdown = () => {
    const output = outputs[activeTab];
    const blob = new Blob([output.markdown], { type: 'text/markdown' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${activeTab}_prompts.md`;
    a.click();
  };

  return (
    <div className="border rounded-lg">
      <Tabs value={activeTab} onValueChange={setActiveTab}>
        <div className="flex items-center justify-between border-b px-4">
          <TabsList>
            {Object.keys(outputs).map(key => (
              <TabsTrigger
                key={key}
                value={key}
                className="px-4 py-3 capitalize"
              >
                {key}
              </TabsTrigger>
            ))}
          </TabsList>

          <div className="flex gap-2">
            <button
              onClick={handleCopy}
              className="p-2 hover:bg-gray-100 rounded"
              title="Copy JSON"
            >
              {copied ? <Check className="w-4 h-4 text-green-600" /> : <Copy className="w-4 h-4" />}
            </button>
            <button
              onClick={handleDownloadJson}
              className="p-2 hover:bg-gray-100 rounded"
              title="Download JSON"
            >
              <Download className="w-4 h-4" />
            </button>
            <button
              onClick={handleDownloadMarkdown}
              className="px-3 py-1 text-sm border rounded hover:bg-gray-50"
            >
              Download .md
            </button>
          </div>
        </div>

        {Object.entries(outputs).map(([key, output]) => (
          <TabsContent key={key} value={key} className="p-4">
            <div className="prose prose-sm max-w-none">
              <pre className="bg-gray-50 p-4 rounded overflow-auto max-h-[500px]">
                {JSON.stringify(output.json, null, 2)}
              </pre>
            </div>
          </TabsContent>
        ))}
      </Tabs>

      {/* Cost summary footer */}
      <div className="border-t px-4 py-3 bg-gray-50 text-sm">
        <span className="font-medium">Total Cost: </span>
        <span className="text-green-700">${costs.total.cost.toFixed(4)}</span>
        <span className="text-gray-500 ml-4">
          ({costs.total.input_tokens.toLocaleString()} in / {costs.total.output_tokens.toLocaleString()} out)
        </span>
      </div>
    </div>
  );
}
```

---

## 10. JSON Input Schema

### 10.1 Full Schema Documentation

```typescript
// JSON Input Schema for CineProAgent

interface SceneGraph {
  scenes: Scene[];
  metadata?: {
    title?: string;
    genre?: string;
    style_tag?: string;
  };
}

interface Scene {
  id: number;                    // Scene number (1, 2, 3...)
  title: string;                 // Scene title
  environment?: string;          // Location description
  frames: Frame[];
}

interface Frame {
  id: number;                    // Frame number within scene
  cameras: CameraSetup[];        // One or more camera angles
  action?: string;               // What happens in this frame
  dialogue?: DialogueLine[];     // Spoken lines
  duration?: number;             // Estimated duration in seconds
}

interface CameraSetup {
  ref: string;                   // [scene.frame.camera] e.g., "[1.1.cA]"
  shot_type: ShotType;           // MS, CU, WS, etc.
  angle: CameraAngle;            // EL, HA, LA, etc.
  description: string;           // What this camera captures
  movement?: CameraMovement;     // static, dolly, pan, etc.
  subjects?: string[];           // Characters in frame
  props?: string[];              // Notable objects
}

interface DialogueLine {
  speaker: string;               // Character name
  line: string;                  // What they say
  verbatim?: boolean;            // If true, cannot be altered
}

// Shot Types
type ShotType =
  | 'EWS'   // Extreme Wide Shot
  | 'WS'    // Wide Shot
  | 'MWS'   // Medium Wide Shot
  | 'MS'    // Medium Shot
  | 'MCU'   // Medium Close-Up
  | 'CU'    // Close-Up
  | 'ECU'   // Extreme Close-Up
  | 'INS'   // Insert
  | 'OTS'   // Over-the-Shoulder
  | 'POV';  // Point-of-View

// Camera Angles
type CameraAngle =
  | 'EL'    // Eye Level
  | 'HA'    // High Angle
  | 'LA'    // Low Angle
  | 'DA'    // Dutch Angle
  | 'OTS';  // Over-the-Shoulder

// Camera Movements
type CameraMovement =
  | 'static'
  | 'dolly_in'
  | 'dolly_out'
  | 'pan_left'
  | 'pan_right'
  | 'tilt_up'
  | 'tilt_down'
  | 'track_left'
  | 'track_right'
  | 'arc'
  | 'crane_up'
  | 'crane_down'
  | 'handheld'
  | 'steadicam';
```

### 10.2 Example JSON Input

```json
{
  "scenes": [
    {
      "id": 1,
      "title": "Dawn Watching",
      "environment": "Private chamber at dawn, latticed windows, bronze mirrors, silk tapestries",
      "frames": [
        {
          "id": 1,
          "cameras": [
            {
              "ref": "[1.1.cA]",
              "shot_type": "MS",
              "angle": "EL",
              "description": "Mei kneels at her vanity, jade comb paused mid-stroke through long black hair",
              "movement": "static",
              "subjects": ["Mei"],
              "props": ["jade comb", "bronze mirror"]
            }
          ],
          "action": "Mei at her morning ritual, contemplative",
          "duration": 3.0
        },
        {
          "id": 2,
          "cameras": [
            {
              "ref": "[1.2.cA]",
              "shot_type": "WS",
              "angle": "HA",
              "description": "Mei rises, silk robes trailing, moves toward the latticed window",
              "movement": "dolly_out",
              "subjects": ["Mei"]
            },
            {
              "ref": "[1.2.cB]",
              "shot_type": "MCU",
              "angle": "EL",
              "description": "Mei's face in profile, dawn light catching her features, gazing outward",
              "movement": "static",
              "subjects": ["Mei"]
            }
          ],
          "action": "Mei drawn to the window, watching something below",
          "duration": 4.0
        }
      ]
    },
    {
      "id": 2,
      "title": "The Florist's Morning",
      "environment": "Flower shop, ceramic pots, bamboo screens, filtered sunlight",
      "frames": [
        {
          "id": 1,
          "cameras": [
            {
              "ref": "[2.1.cA]",
              "shot_type": "WS",
              "angle": "EL",
              "description": "Lin moves between rows of orchids, watering vessel in hand",
              "movement": "track_right",
              "subjects": ["Lin"],
              "props": ["watering vessel", "orchid pots"]
            }
          ],
          "action": "Lin tends to his flowers with gentle care",
          "duration": 3.5
        },
        {
          "id": 2,
          "cameras": [
            {
              "ref": "[2.2.cA]",
              "shot_type": "MS",
              "angle": "OTS",
              "description": "Over Lin's shoulder, Mei appears in the doorway",
              "subjects": ["Lin", "Mei"]
            },
            {
              "ref": "[2.2.cB]",
              "shot_type": "MCU",
              "angle": "EL",
              "description": "Mei's face, hesitant smile, hands clasped nervously",
              "subjects": ["Mei"]
            }
          ],
          "action": "Mei arrives at the shop",
          "dialogue": [
            {"speaker": "Lin", "line": "The morning orchids are blooming well."},
            {"speaker": "Mei", "line": "I came to... I wanted to see them."}
          ],
          "duration": 4.0
        }
      ]
    }
  ],
  "metadata": {
    "title": "The Virtuous Courtesan",
    "genre": "Historical Romance Drama",
    "style_tag": "cinematic still, feudal China, golden hour lighting, 35mm film grain"
  }
}
```

---

## 11. Implementation Phases

### Phase 1: Core Engine (Week 1-2)

| Task | Priority | Dependencies |
|------|----------|--------------|
| Set up project structure | P0 | None |
| Implement Pydantic models | P0 | None |
| Create Supabase schema | P0 | None |
| Implement cost tracker | P0 | Supabase schema |
| Port system prompts | P0 | None |
| Implement staging processor | P0 | Models, cost tracker |
| Implement base generator | P0 | Models, cost tracker |
| Implement all 4 generators | P0 | Base generator |
| Create engine orchestrator | P0 | All above |
| Add JSON parsing with fallbacks | P1 | Generators |
| Add retry logic | P1 | Generators |

### Phase 2: API Layer (Week 2-3)

| Task | Priority | Dependencies |
|------|----------|--------------|
| Set up FastAPI app | P0 | Core engine |
| Implement /generate endpoint | P0 | Engine |
| Implement /stage endpoint | P0 | Staging processor |
| Implement /estimate endpoint | P1 | Engine |
| Implement /session endpoint | P0 | Supabase |
| Implement /costs endpoints | P0 | Cost tracker |
| Implement /history endpoint | P1 | Supabase |
| Add authentication middleware | P0 | Supabase Auth |
| Add error handling | P0 | All endpoints |
| Add request validation | P0 | Pydantic |

### Phase 3: Frontend (Week 3-4)

| Task | Priority | Dependencies |
|------|----------|--------------|
| Set up Next.js page | P0 | None |
| Create InputForm component | P0 | None |
| Create GeneratorSelector | P0 | None |
| Create CostEstimator | P1 | API |
| Create ProgressIndicator | P1 | Supabase Realtime |
| Create OutputViewer | P0 | API |
| Create CostDashboard | P1 | API |
| Create InvoiceViewer | P2 | API |
| Create HistoryList | P2 | API |
| Add Zustand store | P1 | Components |
| Add API hooks | P0 | API |

### Phase 4: Polish & Deploy (Week 4-5)

| Task | Priority | Dependencies |
|------|----------|--------------|
| End-to-end testing | P0 | All above |
| Error handling polish | P0 | All above |
| Loading states | P1 | Frontend |
| Mobile responsiveness | P2 | Frontend |
| Documentation | P1 | All above |
| Deployment setup | P0 | All above |
| Environment configuration | P0 | Deployment |
| Monitoring/logging | P1 | Deployment |

---

## 12. Deployment

### 12.1 Environment Variables

```env
# .env.local (Frontend)
NEXT_PUBLIC_SUPABASE_URL=https://xxx.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=xxx
NEXT_PUBLIC_API_URL=http://localhost:8000

# .env (Backend)
SUPABASE_URL=https://xxx.supabase.co
SUPABASE_SERVICE_KEY=xxx
ANTHROPIC_API_KEY=xxx
XAI_API_KEY=xxx
```

### 12.2 Deployment Options

| Platform | Frontend | Backend | Database |
|----------|----------|---------|----------|
| **Vercel + Railway** | Vercel | Railway | Supabase |
| **Vercel + Fly.io** | Vercel | Fly.io | Supabase |
| **Self-hosted** | Docker | Docker | Supabase |

### 12.3 Docker Setup

```dockerfile
# Dockerfile (Backend)
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

---

## 13. Risk Mitigation

### 13.1 Identified Risks

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| **LLM returns malformed JSON** | Medium | High | Robust parsing with fallbacks, retry logic |
| **API rate limits** | Low | Medium | Implement backoff, queue requests |
| **Haiku staging quality** | Medium | High | Allow manual override, validation step |
| **Cost creep during testing** | High | Medium | Budget warnings, confirmation dialogs |
| **Long generation times** | Medium | Medium | Parallel execution, progress indicators |
| **Supabase free tier limits** | Low | Low | Monitor usage, upgrade path clear |

### 13.2 Fallback Strategies

1. **JSON Parsing Failures**
   - Try extracting from code blocks
   - Try finding JSON object in text
   - Retry with explicit formatting instruction
   - Return raw text with error flag

2. **API Failures**
   - Exponential backoff retry (3 attempts)
   - Log failure for debugging
   - Return partial results if some generators succeed
   - Clear error messaging to user

3. **Staging Quality Issues**
   - Preview staging output before generation
   - Allow user to edit staged JSON
   - Provide manual JSON input as fallback

---

## Appendix A: Cost Reference

| Model | Provider | Input $/M | Output $/M |
|-------|----------|-----------|------------|
| Claude Haiku 4.5 | Anthropic | $0.80 | $4.00 |
| Grok 4.1 Fast | xAI | $0.20 | $0.50 |

**Estimated costs per full pipeline run:**

| Stage | Tokens (in/out) | Cost |
|-------|-----------------|------|
| Staging (Haiku) | ~1,000 / ~2,000 | ~$0.009 |
| Image (Grok) | ~5,000 / ~7,000 | ~$0.0045 |
| Video (Grok) | ~5,000 / ~5,000 | ~$0.0035 |
| Dialogue (Grok) | ~4,000 / ~4,000 | ~$0.0028 |
| Sound (Grok) | ~5,000 / ~5,000 | ~$0.0035 |
| **Total** | | **~$0.023** |

---

## Appendix B: Checklist

### Pre-Implementation
- [ ] Supabase project created
- [ ] Database schema applied
- [ ] Storage bucket created
- [ ] API keys in .env
- [ ] Dependencies installed

### Core Engine
- [ ] Models defined
- [ ] Cost tracker working
- [ ] Staging processor working
- [ ] All generators working
- [ ] Engine orchestrator working

### API
- [ ] All endpoints implemented
- [ ] Authentication working
- [ ] Error handling complete
- [ ] Request validation working

### Frontend
- [ ] All components built
- [ ] API integration working
- [ ] State management working
- [ ] Responsive design

### Deployment
- [ ] Environment configured
- [ ] Build successful
- [ ] Database connected
- [ ] End-to-end test passing

---

**Document Version:** 1.0
**Last Updated:** 2025-12-28
**Status:** Ready for Implementation
