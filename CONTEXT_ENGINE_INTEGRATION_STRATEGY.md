# Context Engine Integration Strategy
## How to Connect Task System with Prometheus Director

---

## 1. INTEGRATION POINTS

### Current Prometheus Director Architecture
```
Prometheus Writer Pipeline:
├─ Phase 1: Story Development (narrative analysis)
├─ Phase 2: Beat Writer (shot expansion)
├─ Phase 3: Shot List Generator (event details)
└─ Phase 4: Prompt Configurator (final prompts)
```

### New Task-Based System Integration
```
Prometheus Writer Pipeline:
├─ Phase 1: Story Development
│   └─ NEW: Task-based enrichment passes
├─ Phase 2: Beat Writer
│   └─ NEW: Task-based shot expansion
├─ Phase 3: Shot List Generator
│   └─ NEW: Task-based event synthesis
└─ Phase 4: Prompt Configurator
    └─ NEW: Task-based prompt assembly
```

---

## 2. CONTEXT ENGINE ENHANCEMENTS

### Current Context Engine (codebase-retrieval)
- Retrieval-based information gathering
- Single-query model
- No persistent state between queries

### Enhanced Context Engine
```python
class EnhancedContextEngine:
    """Extends codebase-retrieval with task-aware context"""
    
    def __init__(self):
        self.task_executor = TaskExecutor()
        self.metadata_registry = MetadataRegistry()
        self.context_store = TaskContextStore()
    
    def retrieve_with_context(self, query: str, task_id: str) -> Dict:
        """Retrieve information with task context"""
        # Get task's previous outputs
        previous_outputs = self.context_store.get_task_outputs(task_id)
        
        # Enhance query with context
        enhanced_query = self._enhance_query(query, previous_outputs)
        
        # Retrieve information
        results = codebase_retrieval(enhanced_query)
        
        # Annotate with metadata
        annotated_results = self._annotate_results(results, self.metadata_registry)
        
        return annotated_results
    
    def get_entity_context(self, entity_id: str) -> Dict:
        """Get all context about an entity"""
        return self.metadata_registry.get_entity_full_context(entity_id)
    
    def get_relationship_context(self, entity1_id: str, entity2_id: str) -> Dict:
        """Get context about relationship between entities"""
        return self.metadata_registry.get_relationship_context(entity1_id, entity2_id)
```

---

## 3. TASK INTEGRATION WITH PROMETHEUS WRITER

### Phase 1: Story Development Enhancement

**Current:** Single LLM call for world bible generation

**New:** Task-based enrichment
```python
class StoryDevelopmentPhase:
    def execute(self, pitch: str) -> Dict:
        # Original world bible generation
        world_bible = self._generate_world_bible(pitch)
        
        # NEW: Task-based enrichment
        executor = TaskExecutor()
        executor.register_task(ExtractEntitiesTask())
        executor.register_task(AnalyzeRelationshipsTask())
        executor.register_task(SynthesizeWorldBibleTask())
        
        results = executor.execute_pipeline([
            "extract_entities",
            "analyze_relationships",
            "synthesize_world_bible"
        ])
        
        # Merge results
        enriched_bible = self._merge_results(world_bible, results)
        return enriched_bible
```

### Phase 2: Beat Writer Enhancement

**Current:** Expand main shots into sub-frames

**New:** Task-based shot expansion
```python
class BeatWriterPhase:
    def execute(self, world_bible: Dict, main_shots: List[str]) -> Dict:
        executor = TaskExecutor()
        
        # Register shot expansion tasks
        for shot_id in main_shots:
            executor.register_task(
                ExpandShotTask(shot_id, world_bible)
            )
        
        # Execute in parallel
        results = executor.execute_pipeline_parallel(main_shots)
        
        return results
```

### Phase 3: Shot List Generator Enhancement

**Current:** Parse story for event details

**New:** Task-based event synthesis
```python
class ShotListGeneratorPhase:
    def execute(self, expanded_shots: Dict) -> Dict:
        executor = TaskExecutor()
        
        # Register event synthesis tasks
        executor.register_task(ExtractEventsTask())
        executor.register_task(AnalyzeEventSequenceTask())
        executor.register_task(SynthesizeEventDetailsTask())
        
        results = executor.execute_pipeline([
            "extract_events",
            "analyze_event_sequence",
            "synthesize_event_details"
        ])
        
        return results
```

### Phase 4: Prompt Configurator Enhancement

**Current:** Generate final image prompts

**New:** Task-based prompt assembly
```python
class PromptConfiguratorPhase:
    def execute(self, event_details: Dict) -> Dict:
        executor = TaskExecutor()
        
        # Register prompt assembly tasks
        executor.register_task(AssembleVisualPromptTask())
        executor.register_task(AssembleStylePromptTask())
        executor.register_task(AssembleContextPromptTask())
        executor.register_task(ValidatePromptTask())
        
        results = executor.execute_pipeline([
            "assemble_visual_prompt",
            "assemble_style_prompt",
            "assemble_context_prompt",
            "validate_prompt"
        ])
        
        return results
```

---

## 4. CONTEXT RELAY BETWEEN PHASES

### Data Flow
```
Phase 1 Output (World Bible)
    ↓
    └─→ MetadataRegistry (entities, relationships)
        ↓
Phase 2 Input (uses registry for shot expansion)
    ↓
Phase 2 Output (Expanded Shots)
    ↓
    └─→ MetadataRegistry (updated with shot details)
        ↓
Phase 3 Input (uses registry for event synthesis)
    ↓
Phase 3 Output (Event Details)
    ↓
    └─→ MetadataRegistry (updated with events)
        ↓
Phase 4 Input (uses registry for prompt assembly)
    ↓
Phase 4 Output (Final Prompts)
```

---

## 5. IMPLEMENTATION ROADMAP

### Step 1: Foundation (Week 1)
- [ ] Create TaskContext and MetadataRegistry classes
- [ ] Implement TaskExecutor framework
- [ ] Create TaskContextStore for persistence
- [ ] Write unit tests

### Step 2: Extraction Tasks (Week 2)
- [ ] Extract entities (characters, locations, props)
- [ ] Extract relationships
- [ ] Extract visual keywords
- [ ] Test on Storyboard_Prompts.txt

### Step 3: Analysis Tasks (Week 3)
- [ ] Analyze visual patterns
- [ ] Analyze emotional arcs
- [ ] Analyze spatial relationships
- [ ] Test analysis accuracy

### Step 4: Synthesis Tasks (Week 4)
- [ ] Synthesize character profiles
- [ ] Synthesize location descriptions
- [ ] Synthesize visual themes
- [ ] Test synthesis quality

### Step 5: Integration (Week 5)
- [ ] Integrate with Phase 1 (Story Development)
- [ ] Integrate with Phase 2 (Beat Writer)
- [ ] Integrate with Phase 3 (Shot List Generator)
- [ ] Integrate with Phase 4 (Prompt Configurator)

### Step 6: Optimization (Week 6)
- [ ] Parallel task execution
- [ ] Context caching
- [ ] Performance tuning
- [ ] End-to-end testing

---

## 6. BENEFITS OF INTEGRATION

✅ **Modular Enrichment** - Each phase can use specialized tasks  
✅ **Persistent Context** - Information flows between phases  
✅ **Reusable Tasks** - Tasks work across different documents  
✅ **Transparent Processing** - See exactly what each task produces  
✅ **Better Error Handling** - Graceful degradation if tasks fail  
✅ **Parallel Execution** - Independent tasks run concurrently  
✅ **Incremental Building** - Build documents piece by piece  

---

## 7. EXAMPLE: STORYBOARD PROCESSING

### Input
- Storyboard_Prompts.txt (856 lines)

### Task Execution
```
1. Extract Style Rules (5 rules)
2. Extract Shots (40+ shots)
3. Extract Entities (3 chars, 3 locs, 2 props)
4. Extract Relationships (9 relationships)
5. Analyze Colors (per location)
6. Analyze Emotions (per sequence)
7. Analyze Spatial (character-location pairs)
8. Analyze Textures (per character)
9. Synthesize Characters (3 profiles)
10. Synthesize Locations (3 descriptions)
11. Synthesize Styles (1 guide)
12. Synthesize Narrative (1 arc)
13. Validate Consistency
14. Enhance Descriptions
15. Quality Score
16. Build Character Bible
17. Build Location Bible
18. Build Style Guide
19. Build Master Document
```

### Output
- CHARACTER_BIBLE.md
- LOCATION_BIBLE.md
- VISUAL_STYLE_GUIDE.md
- MASTER_DOCUMENT.md
- task_context/ (all intermediate results)

---

**Ready for Opus Implementation**

