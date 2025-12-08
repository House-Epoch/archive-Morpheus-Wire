# Task-Based Document Generation System
## Comprehensive Plan for Segmented Document Building

**Status:** PLANNING PHASE  
**Target:** Opus-level implementation  
**Goal:** Break large document generation into specialized, chainable tasks

---

## 1. SYSTEM ARCHITECTURE OVERVIEW

### Core Concept
Instead of generating entire documents at once, break them into:
- **Extraction Tasks** - Parse and understand source material
- **Analysis Tasks** - Extract specific information types
- **Synthesis Tasks** - Combine analyzed data
- **Refinement Tasks** - Polish and validate output
- **Assembly Tasks** - Build final document

### Information Flow
```
Source Document → Extraction → Analysis → Synthesis → Refinement → Assembly → Output
     ↓              ↓            ↓           ↓            ↓           ↓
  Context        Metadata    Patterns    Relationships  Quality    Final Doc
  Engine         Registry    Database    Graph          Metrics    
```

---

## 2. CONTEXT ENGINE OPTIMIZATION

### Current State
- Retrieval-based (codebase-retrieval tool)
- Single-query model
- No inter-task communication

### Proposed Enhancements

#### 2.1 Task Context Store
```python
class TaskContext:
    task_id: str
    task_name: str
    input_data: Dict
    extracted_data: Dict
    metadata: Dict
    dependencies: List[str]
    status: str
    timestamp: float
```

#### 2.2 Context Relay System
- **Persistent Storage**: Save task outputs to JSON
- **Dependency Tracking**: Know which tasks feed into which
- **Data Lineage**: Track where each piece of data came from
- **Incremental Building**: Each task adds to previous work

#### 2.3 Metadata Registry
```python
class MetadataRegistry:
    entities: Dict[str, EntityMetadata]  # Characters, locations, props
    relationships: Dict[str, List[str]]  # Who appears with whom
    patterns: Dict[str, List[str]]       # Recurring themes
    statistics: Dict[str, Any]           # Counts, distributions
```

---

## 3. TASK SPECIALIZATION FRAMEWORK

### Task Categories

#### A. EXTRACTION TASKS
- **Extract Shots** - Parse shot list from document
- **Extract Metadata** - Get style rules, aspect ratios, moods
- **Extract Entities** - Identify characters, locations, props
- **Extract Relationships** - Map character-location pairs

#### B. ANALYSIS TASKS
- **Analyze Visual Patterns** - Color palettes, lighting, textures
- **Analyze Emotional Arc** - Mood progression per sequence
- **Analyze Spatial Relationships** - Where characters/objects are
- **Analyze Temporal Flow** - Shot duration, pacing

#### C. SYNTHESIS TASKS
- **Synthesize Character Profiles** - Combine all character mentions
- **Synthesize Location Descriptions** - Aggregate location details
- **Synthesize Visual Themes** - Combine style rules
- **Synthesize Narrative Arc** - Overall story progression

#### D. REFINEMENT TASKS
- **Validate Consistency** - Check for contradictions
- **Enhance Descriptions** - Add missing details
- **Optimize Language** - Improve clarity and flow
- **Quality Score** - Rate completeness and quality

#### E. ASSEMBLY TASKS
- **Build Character Bible** - Compile character document
- **Build Location Bible** - Compile location document
- **Build Visual Style Guide** - Compile style document
- **Build Master Document** - Combine all sections

---

## 4. EXAMPLE: STORYBOARD_PROMPTS.TXT PROCESSING

### Current File Structure
- Style Reference (1 section)
- Style Rules (5 rules)
- 4 Sequences with 40+ shots
- Each shot has: ID, location, characters, prompt, metadata

### Task Breakdown

**Phase 1: Extraction (5 tasks)**
1. Extract style reference and rules
2. Extract all shots with metadata
3. Extract all entities (characters, locations, props)
4. Extract all relationships
5. Extract all visual keywords

**Phase 2: Analysis (4 tasks)**
1. Analyze color palettes per location
2. Analyze character appearances and arcs
3. Analyze emotional progression
4. Analyze visual texture patterns

**Phase 3: Synthesis (4 tasks)**
1. Synthesize character profiles
2. Synthesize location descriptions
3. Synthesize visual style guide
4. Synthesize narrative structure

**Phase 4: Refinement (3 tasks)**
1. Validate consistency
2. Enhance descriptions
3. Quality scoring

**Phase 5: Assembly (4 tasks)**
1. Build character bible
2. Build location bible
3. Build visual style guide
4. Build master document

---

## 5. CONTEXT ENGINE INTEGRATION

### Data Persistence
```
projects/Tester/
├── inputs/script/
│   ├── Storyboard_Prompts.txt (source)
│   └── task_context/
│       ├── extraction_1_style.json
│       ├── extraction_2_shots.json
│       ├── analysis_1_colors.json
│       ├── synthesis_1_characters.json
│       └── assembly_1_character_bible.md
```

### Context Relay
- Each task reads previous task outputs
- Each task writes its own output
- Metadata registry updated after each task
- Dependency graph prevents out-of-order execution

### Information Sharing
- **Shared Registry**: All tasks access entity metadata
- **Shared Patterns**: All tasks see discovered patterns
- **Shared Statistics**: All tasks see aggregated data

---

## 6. IMPLEMENTATION ROADMAP

### Phase 1: Foundation (Week 1)
- [ ] Design TaskContext class
- [ ] Design MetadataRegistry class
- [ ] Create task execution framework
- [ ] Implement context persistence

### Phase 2: Extraction (Week 2)
- [ ] Implement 5 extraction tasks
- [ ] Test on Storyboard_Prompts.txt
- [ ] Validate extracted data

### Phase 3: Analysis (Week 3)
- [ ] Implement 4 analysis tasks
- [ ] Test pattern detection
- [ ] Validate analysis results

### Phase 4: Synthesis (Week 4)
- [ ] Implement 4 synthesis tasks
- [ ] Test data combination
- [ ] Validate synthesis results

### Phase 5: Refinement & Assembly (Week 5)
- [ ] Implement refinement tasks
- [ ] Implement assembly tasks
- [ ] Test full pipeline

### Phase 6: Integration (Week 6)
- [ ] Integrate with Prometheus Writer
- [ ] Test end-to-end
- [ ] Performance optimization

---

## 7. KEY BENEFITS

✅ **Modularity** - Each task is independent and testable  
✅ **Reusability** - Tasks can be reused for different documents  
✅ **Transparency** - See exactly what each task produces  
✅ **Debuggability** - Easy to identify where issues occur  
✅ **Scalability** - Add new tasks without changing existing ones  
✅ **Parallelization** - Independent tasks can run in parallel  
✅ **Incremental Building** - Build documents piece by piece  

---

**Next Step:** Detailed technical specification for TaskContext and MetadataRegistry classes

