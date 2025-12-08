# PROMETHEUS DIRECTOR: Integration with Prometheus Writer Pipeline
## How Refinement Fits Into the 4-Step System

---

## Pipeline Overview

```
Step 1: Prometheus Writer
        pitch.md → STORY_DOCUMENT.md

Step 2: Beat Writer
        STORY_DOCUMENT.md → Beat_Up.md

Step 2.5: DIRECTOR REFINEMENT ← NEW
          Beat_Up.md → Refined Prompts + Registry

Step 3: Shot List Generator
        Beat_Up.md + STORY_DOCUMENT.md → SHOT_LIST.md

Step 4: Prompt Configurator
        SHOT_LIST.md → Storyboard_Prompts.txt
```

---

## What Changed

### Before (3-Step)
Beat Writer → Shot List Generator → Prompt Configurator

**Problem:** Inconsistent tagging, missing location tags, stateful references between shots

### After (4-Step with Refinement)
Beat Writer → **Director Refinement** → Shot List Generator → Prompt Configurator

**Benefit:** Validated registry, enforced continuity, stateless prompts, quality gates

---

## Integration Points

### 1. Input: Beat_Up.md
**Source:** Beat Writer output  
**Format:** Numbered shots with tags and composition hints  
**Required:** Scene headers, shot numbers, [CHAR_], [LOC_], [PROP_] tags

### 2. Processing: Director Refinement Engine
**Steps:**
1. Normalize registry (extract all tags)
2. Map scene spines (identify Genesis Frames)
3. Expand shots (transform beats into full prompts)
4. Enforce continuity (validate tag consistency)
5. Quality pass (self-score against rubric)

**Output:** Refined prompts + registry report + continuity checklist

### 3. Output: Refined Prompts
**Format:** Stateless, camera-ready prompts  
**Content:** Shot type, camera, location, lighting, characters, action, props, composition, mood, style, aspect ratio

**Feeds Into:** Shot List Generator (Step 3)

---

## Workflow Integration

### Option A: Automated Pipeline
```bash
# Step 1: Generate story
python prometheus_writer.py my_project

# Step 2: Generate beats
python beat_writer.py my_project

# Step 2.5: Refine beats (NEW)
python director_refinement_engine.py my_project

# Step 3: Generate shot list
python shot_list_generator.py my_project

# Step 4: Generate prompts
python prompt_configurator.py my_project
```

### Option B: Manual Refinement
```bash
# After Beat Writer:
1. Review Beat_Up.md
2. Run Director Refinement Engine
3. Review REGISTRY_REPORT.md
4. Fix any continuity issues
5. Proceed to Shot List Generator
```

---

## Data Flow

### Beat_Up.md → Director Refinement
```
Input:
- Scene headers (## Scene 1: Kitchen)
- Shot numbers (### 1.1, ### 1.2)
- Tags ([CHAR_ALICE], [LOC_KITCHEN], [PROP_MUG])
- Composition hints (wide establishing, medium close-up)

Processing:
- Extract all tags → Registry
- Identify Genesis Frames → Scene Spines
- Expand beats → Full Prompts
- Validate tags → Continuity Report
- Score quality → Quality Report

Output:
- REGISTRY_REPORT.md
- SCENE_SPINES.md
- REFINED_PROMPTS.md
- CONTINUITY_REPORT.md
- QUALITY_REPORT.md
```

### Refined Prompts → Shot List Generator
```
Input:
- REFINED_PROMPTS.md (stateless, validated)
- STORY_DOCUMENT.md (narrative context)

Processing:
- Combine prompts with story context
- Add event details
- Group concurrent shots
- Prepare for parallel generation

Output:
- SHOT_LIST.md (ready for Prompt Configurator)
```

---

## Key Improvements

### 1. Registry Validation
**Before:** Tags scattered, inconsistent naming  
**After:** Centralized registry, validated naming, first-appearance tracking

### 2. Continuity Enforcement
**Before:** Stateful references, missing tags, inconsistent descriptions  
**After:** Stateless prompts, mandatory location tags, full character descriptions per shot

### 3. Quality Gates
**Before:** No quality checks  
**After:** Automated quality scoring (target ≥75/100)

### 4. Scene Structure
**Before:** Flat shot list  
**After:** Scene spines with Genesis Frames and emotional arcs

---

## Configuration

### In prometheus_director.py
```python
# Enable refinement pipeline
director = PrometheusDirector(
    project=project,
    enable_refinement=True,
    refinement_quality_threshold=75,
    enforce_continuity=True
)
```

### In director_refinement_engine.py
```python
# Configure refinement
engine = DirectorRefinementEngine(
    beat_up_content=beat_up,
    verbose=True,
    quality_threshold=75,
    enforce_stateless=True
)
```

---

## Backward Compatibility

**Existing projects:** Can skip refinement step
```bash
# Old workflow still works
python beat_writer.py my_project
python shot_list_generator.py my_project
python prompt_configurator.py my_project
```

**New projects:** Should use refinement
```bash
# New workflow with refinement
python beat_writer.py my_project
python director_refinement_engine.py my_project  # NEW
python shot_list_generator.py my_project
python prompt_configurator.py my_project
```

---

## Testing

### Unit Tests
- Registry extraction accuracy
- Scene spine identification
- Continuity validation
- Quality scoring

### Integration Tests
- Full pipeline with sample Beat_Up.md
- Output format validation
- Tag consistency across all outputs

### Regression Tests
- Existing projects still work
- No breaking changes to downstream steps

---

## Next Steps

1. **Integrate into prometheus_director.py** - Add refinement as optional step
2. **Add CLI flag** - `--enable-refinement` for director command
3. **Create sample outputs** - Show before/after refinement
4. **Document in README** - Update pipeline documentation
5. **Test with real projects** - Validate with production Beat_Up.md files

---

**Status:** Ready for integration  
**Compatibility:** Backward compatible, optional feature  
**Impact:** Improves prompt quality and consistency

