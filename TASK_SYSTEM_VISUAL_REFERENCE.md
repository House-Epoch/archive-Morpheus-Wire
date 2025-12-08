# Task System - Visual Reference Guide
## Quick Reference for Opus Implementation

---

## 1. SYSTEM ARCHITECTURE DIAGRAM

```
┌─────────────────────────────────────────────────────────────┐
│                    TASK EXECUTOR                            │
│  (Manages execution, dependencies, context flow)            │
└─────────────────────────────────────────────────────────────┘
                            ↓
        ┌───────────────────┼───────────────────┐
        ↓                   ↓                   ↓
   ┌─────────┐         ┌─────────┐         ┌─────────┐
   │ TASK 1  │         │ TASK 2  │         │ TASK 3  │
   │Extract  │         │Analyze  │         │Synthesize
   └─────────┘         └─────────┘         └─────────┘
        ↓                   ↓                   ↓
   ┌─────────────────────────────────────────────────┐
   │      METADATA REGISTRY (Shared State)           │
   │  - Characters, Locations, Props                 │
   │  - Relationships, Patterns                      │
   │  - Color Palettes, Moods, Textures             │
   └─────────────────────────────────────────────────┘
        ↓
   ┌─────────────────────────────────────────────────┐
   │    TASK CONTEXT STORE (Persistent Storage)      │
   │  - task_context/extraction_1.json               │
   │  - task_context/analysis_1.json                 │
   │  - task_context/synthesis_1.json                │
   └─────────────────────────────────────────────────┘
```

---

## 2. TASK EXECUTION FLOW

```
START
  ↓
[Extraction Phase]
  ├─ Extract Style Rules
  ├─ Extract Shots
  ├─ Extract Entities → Update Registry
  ├─ Extract Relationships → Update Registry
  └─ Extract Keywords → Update Registry
  ↓
[Analysis Phase] (Can parallelize)
  ├─ Analyze Colors → Update Registry
  ├─ Analyze Emotions → Update Registry
  ├─ Analyze Spatial → Update Registry
  └─ Analyze Textures → Update Registry
  ↓
[Synthesis Phase]
  ├─ Synthesize Characters → Update Registry
  ├─ Synthesize Locations → Update Registry
  ├─ Synthesize Styles → Update Registry
  └─ Synthesize Narrative → Update Registry
  ↓
[Refinement Phase]
  ├─ Validate Consistency
  ├─ Enhance Descriptions
  └─ Quality Score
  ↓
[Assembly Phase]
  ├─ Build Character Bible
  ├─ Build Location Bible
  ├─ Build Style Guide
  └─ Build Master Document
  ↓
END
```

---

## 3. DATA STRUCTURE HIERARCHY

```
TaskContext
├─ task_id: "extract_characters"
├─ task_name: "Extract Characters"
├─ task_type: "extraction"
├─ status: "completed"
├─ input_data: {
│   ├─ storyboard_text: "..."
│   └─ shots: {...}
├─ output_data: {
│   ├─ characters: {...}
│   └─ character_count: 3
├─ depends_on: []
├─ feeds_into: ["analyze_character_emotion"]
├─ quality_score: 95
└─ validation_errors: []

MetadataRegistry
├─ characters: {
│   ├─ "MEI": CharacterMetadata {...}
│   ├─ "GENERAL_ZHAO": CharacterMetadata {...}
│   └─ "LIN": CharacterMetadata {...}
├─ locations: {
│   ├─ "MEI_CHAMBERS": LocationMetadata {...}
│   ├─ "FLOWER_SHOP": LocationMetadata {...}
│   └─ "MERCHANT_STREET": LocationMetadata {...}
├─ props: {
│   ├─ "GO_BOARD": PropMetadata {...}
│   └─ "IRON_SHEARS": PropMetadata {...}
├─ character_locations: {
│   ├─ "MEI": ["MEI_CHAMBERS", "MERCHANT_STREET", "FLOWER_SHOP"]
│   └─ ...
├─ color_palettes: {
│   ├─ "MEI_CHAMBERS": ["crimson", "red", "gold"]
│   └─ ...
└─ moods: {
    ├─ "SEQUENCE_1": ["oppressive", "isolated", "tense"]
    └─ ...
```

---

## 4. TASK DEPENDENCY GRAPH

```
Extract Style Rules
    ↓
Extract Shots ←─────────────────────────┐
    ↓                                   │
Extract Entities ←──────────────────────┤
    ↓                                   │
Extract Relationships ←─────────────────┤
    ↓                                   │
Extract Keywords                        │
    ↓                                   │
Analyze Colors ←────────────────────────┤
    ↓                                   │
Analyze Emotions ←──────────────────────┤
    ↓                                   │
Analyze Spatial ←───────────────────────┤
    ↓                                   │
Analyze Textures ←──────────────────────┘
    ↓
Synthesize Characters
    ↓
Synthesize Locations
    ↓
Synthesize Styles
    ↓
Synthesize Narrative
    ↓
Validate Consistency
    ↓
Enhance Descriptions
    ↓
Quality Score
    ↓
Build Character Bible
    ↓
Build Location Bible
    ↓
Build Style Guide
    ↓
Build Master Document
    ↓
END
```

---

## 5. FILE STRUCTURE

```
projects/Tester/
├─ inputs/
│   └─ script/
│       ├─ Storyboard_Prompts.txt (source)
│       └─ task_context/ (NEW)
│           ├─ extraction_1_style.json
│           ├─ extraction_2_shots.json
│           ├─ extraction_3_entities.json
│           ├─ extraction_4_relationships.json
│           ├─ extraction_5_keywords.json
│           ├─ analysis_1_colors.json
│           ├─ analysis_2_emotions.json
│           ├─ analysis_3_spatial.json
│           ├─ analysis_4_textures.json
│           ├─ synthesis_1_characters.json
│           ├─ synthesis_2_locations.json
│           ├─ synthesis_3_styles.json
│           ├─ synthesis_4_narrative.json
│           ├─ refinement_1_validation.json
│           ├─ refinement_2_enhancement.json
│           ├─ refinement_3_quality.json
│           ├─ metadata_registry.json
│           └─ execution_log.json
├─ outputs/
│   ├─ CHARACTER_BIBLE.md
│   ├─ LOCATION_BIBLE.md
│   ├─ VISUAL_STYLE_GUIDE.md
│   └─ MASTER_DOCUMENT.md
└─ config/
    └─ task_config.json
```

---

## 6. TASK TEMPLATE

```python
class MyTask(Task):
    """Description of what this task does"""
    
    def __init__(self):
        super().__init__(
            task_id="my_task_id",
            task_name="My Task Name",
            depends_on=["previous_task_id"]
        )
    
    def execute(self, context: TaskContext, registry: MetadataRegistry) -> Dict:
        """
        Main execution logic
        
        Args:
            context: TaskContext with input_data from previous tasks
            registry: MetadataRegistry with shared entity data
        
        Returns:
            Dict with output_data to be saved
        """
        # 1. Read input data
        input_data = context.input_data
        
        # 2. Process
        results = self._process(input_data, registry)
        
        # 3. Update registry
        self._update_registry(registry, results)
        
        # 4. Return output
        return results
    
    def validate(self, output: Dict) -> Tuple[bool, List[str]]:
        """
        Validate output
        
        Returns:
            (is_valid, error_list)
        """
        errors = []
        
        if not output:
            errors.append("No output generated")
        
        return len(errors) == 0, errors
    
    def _process(self, input_data: Dict, registry: MetadataRegistry) -> Dict:
        """Process logic"""
        pass
    
    def _update_registry(self, registry: MetadataRegistry, results: Dict) -> None:
        """Update shared registry"""
        pass
```

---

## 7. QUICK REFERENCE: TASK TYPES

| Phase | Task Type | Input | Output | Registry Update |
|-------|-----------|-------|--------|-----------------|
| Extract | Parse source | Raw text | Structured data | Entities |
| Analyze | Find patterns | Structured data | Patterns/stats | Relationships |
| Synthesize | Combine data | Patterns | Profiles/guides | Aggregates |
| Refine | Validate/enhance | Profiles | Enhanced data | Quality metrics |
| Assemble | Build documents | All data | Final documents | Completion |

---

## 8. EXECUTION EXAMPLE

```python
# Create executor
executor = TaskExecutor("projects/Tester")

# Register all tasks
executor.register_task(ExtractStyleTask())
executor.register_task(ExtractShotsTask())
executor.register_task(ExtractEntitiesTask())
# ... register all 20 tasks

# Execute pipeline
results = executor.execute_pipeline([
    "extract_style",
    "extract_shots",
    "extract_entities",
    # ... all task IDs in order
])

# Access results
for task_id, context in results.items():
    print(f"{task_id}: {context.status}")
    if context.status == "completed":
        print(f"  Quality: {context.quality_score}")
        print(f"  Output keys: {list(context.output_data.keys())}")
```

---

**Use this as a reference while implementing the system**

