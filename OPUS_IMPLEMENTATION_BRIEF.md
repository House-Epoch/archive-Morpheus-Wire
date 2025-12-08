# Opus Implementation Brief
## Task-Based Document Generation System

---

## EXECUTIVE SUMMARY

**Goal:** Enable Prometheus Director to build large documents (like Storyboard_Prompts.txt) by breaking them into specialized, chainable tasks that build on each other.

**Key Innovation:** Context Engine that relays information between tasks, allowing each task to access previous results and contribute to a shared metadata registry.

**Scope:** 5 document types × 5 task phases = 25 specialized tasks

---

## WHAT YOU'RE BUILDING

### Core System (3 Components)

1. **TaskContext** - Encapsulates all data for a single task
   - Input/output data
   - Metadata and dependencies
   - Quality scores and validation

2. **MetadataRegistry** - Shared registry of discovered entities
   - Characters, locations, props
   - Relationships and patterns
   - Color palettes, moods, textures

3. **TaskExecutor** - Manages task execution and context flow
   - Dependency checking
   - Sequential/parallel execution
   - Context persistence

### Task Framework (5 Phases)

**Phase 1: Extraction** (5 tasks)
- Extract style rules, shots, entities, relationships, keywords

**Phase 2: Analysis** (4 tasks)
- Analyze colors, emotions, spatial relationships, textures

**Phase 3: Synthesis** (4 tasks)
- Synthesize characters, locations, styles, narrative

**Phase 4: Refinement** (3 tasks)
- Validate consistency, enhance descriptions, quality score

**Phase 5: Assembly** (4 tasks)
- Build character bible, location bible, style guide, master doc

---

## HOW IT WORKS

### Information Flow
```
Source Document
    ↓
Extraction Tasks (parse and understand)
    ↓
MetadataRegistry (shared entity data)
    ↓
Analysis Tasks (extract patterns)
    ↓
MetadataRegistry (updated with patterns)
    ↓
Synthesis Tasks (combine data)
    ↓
Refinement Tasks (validate and enhance)
    ↓
Assembly Tasks (build final documents)
    ↓
Output Documents
```

### Context Relay
- Each task reads previous task outputs from disk
- Each task updates the shared MetadataRegistry
- Each task writes its results to disk
- Next task reads updated registry and previous outputs

---

## DELIVERABLES

### 4 Planning Documents (Already Created)
1. **TASK_BASED_DOCUMENT_GENERATION_PLAN.md** - High-level architecture
2. **TASK_CONTEXT_TECHNICAL_SPEC.md** - Data structures and classes
3. **TASK_IMPLEMENTATION_EXAMPLES.md** - Concrete code examples
4. **CONTEXT_ENGINE_INTEGRATION_STRATEGY.md** - Integration with Prometheus Writer

### What Opus Will Build
1. **Core Classes** (TaskContext, MetadataRegistry, TaskExecutor)
2. **Task Framework** (Task base class, task execution pipeline)
3. **Context Persistence** (TaskContextStore, JSON serialization)
4. **20+ Specialized Tasks** (extraction, analysis, synthesis, refinement, assembly)
5. **Integration Module** (connect to Prometheus Writer phases)
6. **Unit Tests** (test each component)
7. **Integration Tests** (test full pipeline)

---

## EXAMPLE: STORYBOARD_PROMPTS.TXT

### Input
- 856 lines
- 4 sequences
- 40+ shots
- 3 characters, 3 locations, 2 props
- Style rules and metadata

### Processing
```
Extract Phase (5 tasks)
  ├─ Extract style rules → style_rules.json
  ├─ Extract shots → shots.json
  ├─ Extract entities → entities.json
  ├─ Extract relationships → relationships.json
  └─ Extract keywords → keywords.json

Analysis Phase (4 tasks)
  ├─ Analyze colors → color_analysis.json
  ├─ Analyze emotions → emotion_analysis.json
  ├─ Analyze spatial → spatial_analysis.json
  └─ Analyze textures → texture_analysis.json

Synthesis Phase (4 tasks)
  ├─ Synthesize characters → character_profiles.json
  ├─ Synthesize locations → location_profiles.json
  ├─ Synthesize styles → style_guide.json
  └─ Synthesize narrative → narrative_arc.json

Refinement Phase (3 tasks)
  ├─ Validate consistency → validation_report.json
  ├─ Enhance descriptions → enhanced_data.json
  └─ Quality score → quality_metrics.json

Assembly Phase (4 tasks)
  ├─ Build character bible → CHARACTER_BIBLE.md
  ├─ Build location bible → LOCATION_BIBLE.md
  ├─ Build style guide → VISUAL_STYLE_GUIDE.md
  └─ Build master doc → MASTER_DOCUMENT.md
```

### Output
- CHARACTER_BIBLE.md (detailed character profiles)
- LOCATION_BIBLE.md (detailed location descriptions)
- VISUAL_STYLE_GUIDE.md (comprehensive style guide)
- MASTER_DOCUMENT.md (complete reference)
- task_context/ (all intermediate results for debugging)

---

## KEY FEATURES

✅ **Modular** - Each task is independent and testable  
✅ **Chainable** - Tasks build on previous results  
✅ **Transparent** - See exactly what each task produces  
✅ **Debuggable** - Easy to identify where issues occur  
✅ **Reusable** - Tasks work across different documents  
✅ **Scalable** - Add new tasks without changing existing ones  
✅ **Parallel** - Independent tasks can run concurrently  
✅ **Persistent** - All intermediate results saved to disk  

---

## INTEGRATION WITH PROMETHEUS WRITER

### Current Pipeline
```
Story Development → Beat Writer → Shot List Generator → Prompt Configurator
```

### Enhanced Pipeline
```
Story Development (with task-based enrichment)
    ↓
Beat Writer (with task-based shot expansion)
    ↓
Shot List Generator (with task-based event synthesis)
    ↓
Prompt Configurator (with task-based prompt assembly)
```

Each phase uses the MetadataRegistry to access information from previous phases.

---

## NEXT STEPS FOR OPUS

1. **Review** the 4 planning documents
2. **Implement** TaskContext, MetadataRegistry, TaskExecutor
3. **Create** Task base class and execution framework
4. **Implement** 20+ specialized tasks
5. **Test** each task individually
6. **Integrate** with Prometheus Writer
7. **Test** full pipeline end-to-end
8. **Optimize** for performance

---

## ESTIMATED EFFORT

- **Foundation** (TaskContext, MetadataRegistry, TaskExecutor): 4-6 hours
- **Task Framework** (Task base class, execution pipeline): 2-3 hours
- **Extraction Tasks** (5 tasks): 3-4 hours
- **Analysis Tasks** (4 tasks): 3-4 hours
- **Synthesis Tasks** (4 tasks): 3-4 hours
- **Refinement Tasks** (3 tasks): 2-3 hours
- **Assembly Tasks** (4 tasks): 2-3 hours
- **Integration** (connect to Prometheus Writer): 3-4 hours
- **Testing** (unit + integration): 4-5 hours
- **Documentation** (code comments, guides): 2-3 hours

**Total: 28-39 hours** (3-5 days of focused development)

---

**All planning documents are ready. Opus can begin implementation immediately.**

