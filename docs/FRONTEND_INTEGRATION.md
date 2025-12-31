# Frontend Integration Guide

## Overview
This document describes how to integrate a Next.js frontend with the World Bible Builder FastAPI backend.

## Quick Start

### 1. Environment Setup
Create `.env.local` in your Next.js project:
```env
NEXT_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-anon-key
NEXT_PUBLIC_API_URL=http://localhost:8000
```

### 2. Install Dependencies
```bash
npm install @supabase/supabase-js @supabase/auth-helpers-nextjs
```

### 3. Supabase Client Setup
```typescript
// lib/supabase.ts
import { createClientComponentClient } from '@supabase/auth-helpers-nextjs'

export const supabase = createClientComponentClient()
```

## Authentication Flow

### Login/Signup
```typescript
// Use Supabase Auth directly
const { data, error } = await supabase.auth.signInWithPassword({
  email: 'user@example.com',
  password: 'password'
})
```

### API Requests with Auth
```typescript
// lib/api.ts
import { supabase } from './supabase'

const API_URL = process.env.NEXT_PUBLIC_API_URL

export async function apiRequest(
  endpoint: string,
  options: RequestInit = {}
) {
  const { data: { session } } = await supabase.auth.getSession()
  
  if (!session) {
    throw new Error('Not authenticated')
  }

  const response = await fetch(`${API_URL}${endpoint}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${session.access_token}`,
      ...options.headers,
    },
  })

  if (!response.ok) {
    const error = await response.json()
    throw new Error(error.detail || 'API request failed')
  }

  return response.json()
}
```

## API Endpoints Reference

### Projects
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/projects` | List user's projects |
| POST | `/api/v1/projects` | Create new project |
| GET | `/api/v1/projects/{id}` | Get project with stats |
| PATCH | `/api/v1/projects/{id}` | Update project |
| DELETE | `/api/v1/projects/{id}` | Delete project |

### Entities
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/entities/project/{id}` | List entities in project |
| POST | `/api/v1/entities/project/{id}` | Create entity |
| GET | `/api/v1/entities/{id}` | Get entity with fields |
| PATCH | `/api/v1/entities/{id}` | Update entity |
| DELETE | `/api/v1/entities/{id}` | Delete entity |

### Extraction
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/extraction/extract` | Extract entities from text |
| GET | `/api/v1/extraction/pending/{id}` | Get pending extractions |
| POST | `/api/v1/extraction/accept/{id}` | Accept extraction |
| POST | `/api/v1/extraction/reject/{id}` | Reject extraction |

### Proposals & Synthesis
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/proposals/generate` | Generate 3 proposals |
| GET | `/api/v1/proposals/{entity_id}` | Get current proposals |
| POST | `/api/v1/synthesis/lock-in` | Lock in foundation |

### Inference
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/inference/infer` | Infer fields |
| POST | `/api/v1/inference/infer-all/{id}` | Infer all empty fields |

### Cascades
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/cascades/pending/{id}` | Get pending cascades |
| GET | `/api/v1/cascades/summary/{id}` | Get cascade summary |
| POST | `/api/v1/cascades/action` | Apply/dismiss cascade |

## TypeScript Types
Generate types from OpenAPI schema:
```bash
npx openapi-typescript http://localhost:8000/openapi.json -o types/api.ts
```

## Error Handling
All API errors return:
```typescript
interface APIError {
  detail: string
  status_code?: number
}
```

## CORS Configuration
Backend allows:
- Origins: `localhost:3000`, `localhost:3001`, `127.0.0.1:3000`
- Methods: GET, POST, PUT, PATCH, DELETE, OPTIONS
- Credentials: Enabled
- Headers: All allowed

## Real-time Updates (Optional)
Use Supabase real-time for cascade notifications:
```typescript
supabase
  .channel('cascades')
  .on('postgres_changes', {
    event: 'INSERT',
    schema: 'public',
    table: 'gaia_bible_cascade_notifications',
    filter: `project_id=eq.${projectId}`
  }, (payload) => {
    // Handle new cascade notification
  })
  .subscribe()
```

