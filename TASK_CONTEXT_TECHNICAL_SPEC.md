# Task Context System - Technical Specification
## For Opus Implementation

---

## 1. CORE DATA STRUCTURES

### TaskContext Class
```python
@dataclass
class TaskContext:
    """Encapsulates all data for a single task"""
    task_id: str                    # Unique identifier
    task_name: str                  # Human-readable name
    task_type: str                  # extraction|analysis|synthesis|refinement|assembly
    status: str                     # pending|running|completed|failed
    
    # Input/Output
    input_data: Dict[str, Any]      # Data from previous tasks
    output_data: Dict[str, Any]     # This task's results
    
    # Metadata
    created_at: float               # Timestamp
    completed_at: Optional[float]   # Completion timestamp
    duration_ms: Optional[float]    # Execution time
    
    # Dependencies
    depends_on: List[str]           # Task IDs this depends on
    feeds_into: List[str]           # Task IDs that depend on this
    
    # Quality
    quality_score: Optional[float]  # 0-100
    validation_errors: List[str]    # Any issues found
    
    # Lineage
    source_file: str                # Original document
    version: int                    # Document version
```

### MetadataRegistry Class
```python
@dataclass
class MetadataRegistry:
    """Shared registry of discovered entities and patterns"""
    
    # Entities
    characters: Dict[str, CharacterMetadata]
    locations: Dict[str, LocationMetadata]
    props: Dict[str, PropMetadata]
    
    # Relationships
    character_locations: Dict[str, List[str]]  # char_id → [loc_ids]
    character_props: Dict[str, List[str]]      # char_id → [prop_ids]
    location_props: Dict[str, List[str]]       # loc_id → [prop_ids]
    
    # Patterns
    color_palettes: Dict[str, List[str]]       # location → colors
    moods: Dict[str, List[str]]                # sequence → moods
    textures: Dict[str, List[str]]             # character → textures
    
    # Statistics
    shot_count: int
    sequence_count: int
    character_count: int
    location_count: int
    prop_count: int
    
    # Timestamps
    created_at: float
    last_updated: float
```

### Entity Metadata Classes
```python
@dataclass
class CharacterMetadata:
    id: str
    name: str
    appearances: List[Dict]         # {shot_id, sequence, mood}
    color_palette: List[str]
    textures: List[str]
    emotional_arc: List[str]        # Mood progression
    relationships: Dict[str, str]   # Other char_id → relationship type

@dataclass
class LocationMetadata:
    id: str
    name: str
    appearances: List[Dict]
    color_palette: List[str]
    atmosphere: str
    characters_present: List[str]
    props_present: List[str]

@dataclass
class PropMetadata:
    id: str
    name: str
    appearances: List[Dict]
    significance: str               # Symbolic meaning
    characters_interact: List[str]
```

---

## 2. TASK EXECUTION FRAMEWORK

### TaskExecutor Class
```python
class TaskExecutor:
    """Manages task execution and context flow"""
    
    def __init__(self, project_dir: str):
        self.project_dir = project_dir
        self.context_store = TaskContextStore(project_dir)
        self.registry = MetadataRegistry()
        self.task_queue = []
        self.completed_tasks = {}
    
    def register_task(self, task: Task) -> None:
        """Register a task to be executed"""
        
    def execute_task(self, task_id: str) -> TaskContext:
        """Execute single task with dependency checking"""
        
    def execute_pipeline(self, tasks: List[Task]) -> Dict[str, TaskContext]:
        """Execute all tasks in dependency order"""
        
    def get_task_output(self, task_id: str) -> Dict[str, Any]:
        """Retrieve output from completed task"""
        
    def validate_dependencies(self, task_id: str) -> bool:
        """Check if all dependencies are met"""
```

### Task Base Class
```python
class Task(ABC):
    """Base class for all tasks"""
    
    def __init__(self, task_id: str, task_name: str, depends_on: List[str] = None):
        self.task_id = task_id
        self.task_name = task_name
        self.depends_on = depends_on or []
    
    @abstractmethod
    def execute(self, context: TaskContext, registry: MetadataRegistry) -> Dict[str, Any]:
        """Execute the task and return results"""
        pass
    
    @abstractmethod
    def validate(self, output: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """Validate task output"""
        pass
```

---

## 3. CONTEXT PERSISTENCE

### TaskContextStore Class
```python
class TaskContextStore:
    """Persists task contexts to disk"""
    
    def __init__(self, project_dir: str):
        self.context_dir = f"{project_dir}/task_context"
        self._ensure_dir()
    
    def save_context(self, context: TaskContext) -> None:
        """Save task context to JSON"""
        
    def load_context(self, task_id: str) -> TaskContext:
        """Load task context from JSON"""
        
    def save_registry(self, registry: MetadataRegistry) -> None:
        """Save metadata registry"""
        
    def load_registry(self) -> MetadataRegistry:
        """Load metadata registry"""
        
    def list_completed_tasks(self) -> List[str]:
        """Get all completed task IDs"""
```

---

## 4. CONTEXT RELAY MECHANISM

### Information Flow
1. **Task Reads** - Load previous task outputs from store
2. **Task Processes** - Analyze and transform data
3. **Task Writes** - Save results to store
4. **Registry Updates** - Update shared metadata
5. **Next Task Reads** - Access updated registry

### Example: Character Extraction → Character Profile
```
Task 1: Extract Characters
  ├─ Input: Storyboard_Prompts.txt
  ├─ Output: character_list.json
  └─ Registry: characters dict populated

Task 2: Analyze Character Appearances
  ├─ Input: character_list.json (from Task 1)
  ├─ Registry: Read characters dict
  ├─ Process: Count appearances, track moods
  └─ Output: character_analysis.json

Task 3: Synthesize Character Profiles
  ├─ Input: character_analysis.json (from Task 2)
  ├─ Registry: Read all character data
  ├─ Process: Build detailed profiles
  └─ Output: character_profiles.md
```

---

## 5. DEPENDENCY GRAPH

### Execution Order Enforcement
```
Extraction Phase (Sequential)
├─ Extract Style Rules
├─ Extract Shots
├─ Extract Entities
├─ Extract Relationships
└─ Extract Keywords

Analysis Phase (Can Parallelize)
├─ Analyze Colors (depends on Extract Entities)
├─ Analyze Emotions (depends on Extract Shots)
├─ Analyze Spatial (depends on Extract Relationships)
└─ Analyze Textures (depends on Extract Keywords)

Synthesis Phase (Sequential)
├─ Synthesize Characters (depends on Analyze Emotions)
├─ Synthesize Locations (depends on Analyze Colors)
├─ Synthesize Styles (depends on Analyze Textures)
└─ Synthesize Narrative (depends on all Analysis)

Refinement Phase (Sequential)
├─ Validate Consistency
├─ Enhance Descriptions
└─ Quality Score

Assembly Phase (Sequential)
├─ Build Character Bible
├─ Build Location Bible
├─ Build Style Guide
└─ Build Master Document
```

---

## 6. IMPLEMENTATION CHECKLIST

- [ ] Define TaskContext dataclass
- [ ] Define MetadataRegistry dataclass
- [ ] Define Entity metadata classes
- [ ] Implement TaskExecutor class
- [ ] Implement Task base class
- [ ] Implement TaskContextStore class
- [ ] Create JSON serialization/deserialization
- [ ] Implement dependency validation
- [ ] Create task execution pipeline
- [ ] Add error handling and logging
- [ ] Write unit tests for each component
- [ ] Integration test with Storyboard_Prompts.txt

---

**Ready for Opus Implementation**

