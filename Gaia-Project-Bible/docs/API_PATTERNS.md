# API Patterns for Frontend Development

## Core User Flows

### Flow 1: Project Creation & Input
```
1. POST /api/v1/projects
   → Creates empty project, returns project_id

2. POST /api/v1/extraction/analyze-richness
   → Quick analysis of input text, returns richness score and mode

3. POST /api/v1/extraction/extract
   → Full extraction, returns list of discovered entities
```

### Flow 2: Entity Discovery
```
1. GET /api/v1/extraction/pending/{project_id}
   → List of pending extracted entities

2. For each entity, user can:
   - POST /api/v1/extraction/accept/{id} → Creates entity
   - POST /api/v1/extraction/reject/{id} → Discards
   - POST /api/v1/extraction/merge/{id}?target_tag=CHR_Marcus → Merges
```

### Flow 3: Foundation Building
```
1. POST /api/v1/proposals/generate
   Body: { entity_id, user_guidance? }
   → Returns 3 proposals (A, B, C)

2. User selects/merges/customizes

3. POST /api/v1/synthesis/lock-in
   Body: { entity_id, selection, selection_type }
   → Validates consistency, locks foundation
```

### Flow 4: Profile Building
```
1. GET /api/v1/entities/{id}
   → Entity with all fields by tab

2. User edits field:
   PUT /api/v1/fields/{entity_id}/tab/{n}/{field_path}
   → Updates field, triggers cascade analysis

3. AI inference:
   POST /api/v1/inference/infer-section/{entity_id}?tab_number=2
   → Fills empty fields in section
```

### Flow 5: Cascade Management
```
1. GET /api/v1/cascades/summary/{project_id}
   → { total_pending, by_entity, high_priority }

2. GET /api/v1/cascades/pending/{project_id}
   → Full list of cascade notifications

3. POST /api/v1/cascades/action
   Body: { notification_id, action: "apply"|"dismiss"|"re_infer" }
```

## Request/Response Examples

### Create Project
```typescript
// Request
POST /api/v1/projects
{
  "name": "Sci-Fi Epic",
  "description": "Space opera set in 3000 AD"
}

// Response
{
  "id": "uuid",
  "user_id": "uuid",
  "name": "Sci-Fi Epic",
  "status": "input",
  "created_at": "2024-01-15T..."
}
```

### Extract Entities
```typescript
// Request
POST /api/v1/extraction/extract
{
  "project_id": "uuid",
  "input_text": "Captain Marcus leads the starship...",
  "input_type": "synopsis"
}

// Response
{
  "project_id": "uuid",
  "extraction_run_id": "uuid",
  "entities": [
    {
      "id": "uuid",
      "suggested_tag": "CHR_Marcus",
      "category_prefix": "CHR",
      "suggested_name": "Captain Marcus",
      "confidence_tier": "explicit",
      "source_quote": "Captain Marcus leads..."
    }
  ],
  "richness_score": 0.72,
  "richness_breakdown": { "CHR": 0.8, "LOC": 0.6 }
}
```

### Generate Proposals
```typescript
// Request
POST /api/v1/proposals/generate
{
  "entity_id": "uuid",
  "user_guidance": "Make him morally ambiguous"
}

// Response
{
  "id": "uuid",
  "entity_id": "uuid",
  "proposals": [
    {
      "id": "A",
      "fields": {
        "name": "Captain Marcus Vance",
        "role": "Protagonist",
        "concept": "War-weary commander...",
        "archetype": "Reluctant Hero",
        "core_trait": "Pragmatic loyalty"
      },
      "reasoning": "Classic hero with moral weight"
    },
    { "id": "B", ... },
    { "id": "C", ... }
  ]
}
```

### Lock In Foundation
```typescript
// Request - Select proposal A
POST /api/v1/synthesis/lock-in
{
  "entity_id": "uuid",
  "selection": { /* fields from proposal A */ },
  "selection_type": "select"
}

// Request - Merge proposals
POST /api/v1/synthesis/lock-in
{
  "entity_id": "uuid",
  "selection": {
    "name": "from A",
    "role": "from B",
    "concept": "from A",
    "archetype": "from C",
    "core_trait": "from B"
  },
  "selection_type": "merge"
}

// Response
{
  "id": "uuid",
  "entity_id": "uuid",
  "synthesized_data": { ... },
  "consistency_notes": ["Aligns with world tech level"],
  "warnings": []
}
```

## Pagination Pattern
```typescript
// List endpoints support pagination
GET /api/v1/entities/project/{id}?limit=20&offset=0&category=CHR&status=building
```

## Error Responses
```typescript
// 400 Bad Request
{ "detail": "Invalid entity tag format" }

// 401 Unauthorized
{ "detail": "Not authenticated" }

// 403 Forbidden
{ "detail": "Access denied" }

// 404 Not Found
{ "detail": "Entity not found" }

// 422 Validation Error
{
  "detail": [
    { "loc": ["body", "name"], "msg": "field required", "type": "value_error" }
  ]
}

// 500 Internal Error
{ "detail": "Internal server error" }
```

## Headers
```
Request:
  Authorization: Bearer <supabase_jwt>
  Content-Type: application/json

Response:
  X-Process-Time: 123.45  (milliseconds)
  X-Request-ID: uuid
```

