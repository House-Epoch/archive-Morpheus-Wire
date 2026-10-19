# Storyboard v2 Integration Guide

## Overview

Storyboard v2 is a complete rewrite of the storyboard system, providing:

- **Hierarchical Scene-Frame Layout** - Scenes contain frames with proper ordering
- **Composition Control Panel** - Structured camera, lens, lighting, framing settings
- **Prompt Versioning** - Git-like version history with branching
- **Visual Timeline** - Drag-adjustable durations with playhead
- **Quick Preview Generation** - 256x144 previews in 2-3 seconds
- **Smart Reference Management** - Detect stale references when entities change
- **Undo/Redo Stack** - Persistent action history per user

## Architecture

### New Components

```
greenlight/
├── core/
│   ├── storyboard_models.py      # Pydantic models for all v2 data
│   ├── storyboard_dal.py         # Data access layer for v2 tables
│   └── storyboard_integration.py # Bridge between old/new systems
├── api/
│   └── storyboard_v2.py          # REST API endpoints
└── supabase/migrations/
    └── 013_storyboard_v2.sql     # Database schema
```

### Database Schema

Seven new tables:

| Table | Purpose |
|-------|---------|
| `storyboard_scenes` | Scene containers with title, location, timing |
| `storyboard_frames_v2` | Enhanced frames with composition JSONB |
| `prompt_versions` | Version history with snapshots |
| `undo_stacks` | Persistent undo/redo per user |
| `reference_usage_cache` | Frame-to-reference mapping |
| `timeline_data` | Visual timeline configuration |
| `composition_templates` | Reusable presets + user templates |

## API Endpoints

### Base URL
```
/api/v2/projects/{project_id}/runs/{run_id}
```

### Scenes
```
GET    /{project_id}/runs/{run_id}/storyboard           # Full package
POST   /{project_id}/runs/{run_id}/scenes              # Create scene
PUT    /{project_id}/runs/{run_id}/scenes/{scene_id}   # Update scene
POST   /{project_id}/runs/{run_id}/scenes/reorder      # Reorder scenes
DELETE /{project_id}/runs/{run_id}/scenes/{scene_id}   # Delete scene
```

### Frames
```
POST   /{project_id}/runs/{run_id}/scenes/{scene_id}/frames        # Create frame
PUT    /{project_id}/runs/{run_id}/frames/{frame_uuid}             # Update frame
DELETE /{project_id}/runs/{run_id}/frames/{frame_uuid}             # Delete frame
PUT    /{project_id}/runs/{run_id}/frames/{frame_uuid}/composition # Update composition
```

### Generation
```
POST   /{project_id}/runs/{run_id}/frames/{frame_uuid}/preview     # Quick preview (2-3s)
POST   /{project_id}/runs/{run_id}/frames/{frame_uuid}/generate    # Full generation
```

### Versioning
```
GET    /{project_id}/runs/{run_id}/frames/{frame_uuid}/versions              # List versions
POST   /{project_id}/runs/{run_id}/frames/{frame_uuid}/versions/{n}/restore  # Restore version
POST   /{project_id}/runs/{run_id}/frames/{frame_uuid}/compare-versions      # Compare two versions
```

### Batch Operations
```
POST   /{project_id}/runs/{run_id}/batch    # Batch regenerate/update/duplicate/delete
```

### Timeline
```
GET    /{project_id}/runs/{run_id}/timeline    # Get timeline
PUT    /{project_id}/runs/{run_id}/timeline    # Update frame timings
```

### Undo/Redo
```
GET    /{project_id}/runs/{run_id}/undo-state  # Check undo/redo availability
POST   /{project_id}/runs/{run_id}/undo        # Undo last action
POST   /{project_id}/runs/{run_id}/redo        # Redo last undone action
```

### Reference Management
```
GET    /{project_id}/runs/{run_id}/reference-check  # Get stale references
```

## Composition Settings

```json
{
  "shot_type": "CU",           // ECU, CU, MCU, MS, WS, EWS, OTS, TWO_SHOT, INS
  "angle": "EL",               // EL, LA, HA, DA, BEL
  "movement": "static",        // static, handheld, tracking, dolly, steadicam
  "subject_position": "center", // left-third, center, right-third, rule-of-thirds
  "lens": {
    "focal_length_mm": 85,
    "depth_of_field": "shallow" // shallow, medium, deep
  },
  "lighting": {
    "time_of_day": "day",      // day, golden_hour, blue_hour, night
    "key_light_direction": "front" // front, side, back, top, under
  },
  "color_grade": "natural"     // natural, warm, cool, desaturated, noir, vibrant
}
```

## Backward Compatibility

The existing `/api/projects/{id}/produce/...` endpoints remain unchanged. Storyboard v2:

1. **Coexists** with the existing `staged_prompts` table
2. **Auto-imports** CinePro output into v2 structure after generation
3. **Provides migration utilities** for existing projects

### Migration Path

```python
from greenlight.core.storyboard_integration import StoryboardIntegration

# Check status
status = integration.check_migration_status(project_id, run_id)
# { "has_v2_data": false, "has_legacy_data": true, "needs_migration": true }

# Migrate
result = integration.migrate_staged_prompts_to_v2(project_id, run_id)
# { "success": true, "migrated": { "scenes_created": 3, "frames_created": 24 } }
```

## Quick Preview Generation

Quick previews use a fast model at 256x144 resolution:

```python
# Request
POST /api/v2/projects/{id}/runs/{run_id}/frames/{frame_uuid}/preview

# Background task generates:
# - Rough sketch style
# - 256x144 resolution
# - ~2-3 seconds generation time
# - Saved to preview_image_url
```

## Batch Operations

```json
{
  "operation": "regenerate",  // regenerate, update_field, duplicate, delete
  "target": "filter",         // selected, scene, all, filter
  "frame_ids": [],            // For "selected"
  "scene_ids": [],            // For "scene"
  "filter_criteria": {        // For "filter"
    "shot_type": "CU",
    "has_image": false
  },
  "field_updates": {          // For "update_field"
    "duration_seconds": 3.0
  },
  "preserve_existing": true   // For regenerate: skip frames with images
}
```

## Integration with CinePro

When CinePro generates a staged prompt package, it now automatically imports into Storyboard v2:

```python
# In cinepro/engine.py
try:
    from greenlight.core.storyboard_integration import StoryboardIntegration
    integration = StoryboardIntegration(dal)
    sb_result = integration.import_cinepro_package(project_id, run_id, package, format)
    dal.add_production_log(
        run_id,
        f"Imported to Storyboard v2: {sb_result['scenes_created']} scenes"
    )
except Exception as sb_err:
    # Non-fatal - v2 import is additive
    dal.add_production_log(run_id, f"Storyboard v2 import skipped: {sb_err}")
```

## Frontend Integration

### Getting the Storyboard Package

```javascript
const package = await fetch(`/api/v2/projects/${projectId}/runs/${runId}/storyboard`).then(r => r.json());

// Returns:
{
  project_id: "...",
  run_id: "...",
  format: "storyboard",
  scenes: [
    {
      id: "...",
      scene_number: 1,
      title: "Opening Scene",
      frames: [
        { id: "...", frame_id: "S01.F01", composition: {...}, ... }
      ]
    }
  ],
  total_frames: 24,
  total_duration: 96.0
}
```

### Updating Composition

```javascript
await fetch(`/api/v2/projects/${id}/runs/${runId}/frames/${frameUuid}/composition`, {
  method: 'PUT',
  body: JSON.stringify({
    composition: {
      shot_type: 'CU',
      angle: 'LA',
      movement: 'handheld'
    },
    regenerate: true  // Mark for regeneration
  })
});
```

### Quick Preview

```javascript
// Start preview generation (async)
await fetch(`/api/v2/projects/${id}/runs/${runId}/frames/${frameUuid}/preview`, {
  method: 'POST'
});

// Poll for preview_image_url update
```

## Default Composition Templates

Built-in templates available at `/api/v2/projects/{id}/composition-templates`:

| ID | Name | Shot Type | Description |
|----|------|-----------|-------------|
| `est_wide` | Wide Establishing | WS | Establish location context |
| `dialogue_ots` | Dialogue OTS | OTS | Over-shoulder dialogue |
| `emotional_cu` | Emotional Close-Up | CU | Emotional beats with shallow DOF |
| `action_tracking` | Action Tracking | MS | Following movement |
| `power_low` | Power Low Angle | MWS | Convey power/dominance |

## Testing

Run the test suite:

```bash
# Unit tests
pytest tests/test_storyboard_v2.py -v

# Integration tests
pytest tests/test_storyboard_integration.py -v
```

## Performance Considerations

1. **Lazy Loading**: Frame images loaded via signed URLs on demand
2. **Pagination**: Timeline tracks paginated for large projects
3. **Caching**: Reference checksums cached to detect staleness
4. **Batch Operations**: Updates batched in groups of 50
5. **Preview Images**: Separate 256x144 previews from full-resolution images

## Migration Checklist

- [ ] Run migration `013_storyboard_v2.sql`
- [ ] Verify RLS policies are active
- [ ] Test with new project
- [ ] Test migration of existing project
- [ ] Verify backward compatibility
- [ ] Update frontend to use v2 endpoints (optional)
