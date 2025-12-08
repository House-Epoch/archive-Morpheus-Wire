# Task Implementation Examples
## Concrete Code Examples for Opus

---

## 1. EXTRACTION TASK EXAMPLE

### Task: Extract Characters from Storyboard

```python
class ExtractCharactersTask(Task):
    """Extract all character mentions from storyboard"""
    
    def __init__(self):
        super().__init__(
            task_id="extract_characters",
            task_name="Extract Characters",
            depends_on=[]
        )
    
    def execute(self, context: TaskContext, registry: MetadataRegistry) -> Dict:
        """Parse storyboard and extract characters"""
        
        # Read source file
        storyboard_text = context.input_data['storyboard_text']
        
        # Extract character tags like [CHAR_MEI], [CHAR_GENERAL_ZHAO]
        char_pattern = r'\[CHAR_([A-Z_]+)\]'
        matches = re.findall(char_pattern, storyboard_text)
        
        characters = {}
        for char_id in set(matches):
            characters[char_id] = {
                'id': char_id,
                'tag': f'[CHAR_{char_id}]',
                'appearances': [],
                'first_appearance': None,
                'last_appearance': None
            }
        
        # Track appearances
        for shot_id, shot_text in context.input_data['shots'].items():
            for char_id in characters:
                if f'[CHAR_{char_id}]' in shot_text:
                    characters[char_id]['appearances'].append(shot_id)
                    if not characters[char_id]['first_appearance']:
                        characters[char_id]['first_appearance'] = shot_id
                    characters[char_id]['last_appearance'] = shot_id
        
        # Update registry
        for char_id, char_data in characters.items():
            registry.characters[char_id] = CharacterMetadata(
                id=char_id,
                name=self._humanize_name(char_id),
                appearances=char_data['appearances'],
                color_palette=[],
                textures=[],
                emotional_arc=[],
                relationships={}
            )
        
        return {
            'characters': characters,
            'character_count': len(characters),
            'total_appearances': sum(len(c['appearances']) for c in characters.values())
        }
    
    def validate(self, output: Dict) -> Tuple[bool, List[str]]:
        """Validate extraction results"""
        errors = []
        
        if not output.get('characters'):
            errors.append("No characters extracted")
        
        if output.get('character_count', 0) < 2:
            errors.append("Expected at least 2 characters")
        
        return len(errors) == 0, errors
    
    def _humanize_name(self, char_id: str) -> str:
        """Convert CHAR_MEI to Mei"""
        return char_id.replace('CHAR_', '').replace('_', ' ').title()
```

---

## 2. ANALYSIS TASK EXAMPLE

### Task: Analyze Character Emotional Arc

```python
class AnalyzeCharacterEmotionTask(Task):
    """Analyze emotional progression of characters"""
    
    def __init__(self):
        super().__init__(
            task_id="analyze_character_emotion",
            task_name="Analyze Character Emotions",
            depends_on=["extract_characters", "extract_shots"]
        )
    
    def execute(self, context: TaskContext, registry: MetadataRegistry) -> Dict:
        """Analyze emotional arc from shot moods"""
        
        character_emotions = {}
        
        # For each character in registry
        for char_id, char_meta in registry.characters.items():
            emotions = []
            
            # For each appearance
            for shot_id in char_meta.appearances:
                shot_data = context.input_data['shots'][shot_id]
                mood = shot_data.get('mood', 'neutral')
                
                emotions.append({
                    'shot_id': shot_id,
                    'mood': mood,
                    'sequence': self._get_sequence(shot_id)
                })
            
            # Analyze progression
            character_emotions[char_id] = {
                'emotions': emotions,
                'arc': self._compute_arc(emotions),
                'dominant_mood': self._get_dominant_mood(emotions),
                'mood_changes': self._count_mood_changes(emotions)
            }
            
            # Update registry
            registry.characters[char_id].emotional_arc = [e['mood'] for e in emotions]
        
        return character_emotions
    
    def validate(self, output: Dict) -> Tuple[bool, List[str]]:
        """Validate analysis"""
        errors = []
        
        if not output:
            errors.append("No emotional data analyzed")
        
        return len(errors) == 0, errors
    
    def _compute_arc(self, emotions: List[Dict]) -> str:
        """Compute emotional arc type"""
        moods = [e['mood'] for e in emotions]
        # Logic to determine arc: rising, falling, cyclical, etc.
        return "rising"  # Simplified
    
    def _get_dominant_mood(self, emotions: List[Dict]) -> str:
        """Get most common mood"""
        moods = [e['mood'] for e in emotions]
        return max(set(moods), key=moods.count)
    
    def _count_mood_changes(self, emotions: List[Dict]) -> int:
        """Count transitions between different moods"""
        moods = [e['mood'] for e in emotions]
        changes = sum(1 for i in range(len(moods)-1) if moods[i] != moods[i+1])
        return changes
    
    def _get_sequence(self, shot_id: str) -> int:
        """Extract sequence number from shot ID"""
        return int(shot_id.split('.')[0])
```

---

## 3. SYNTHESIS TASK EXAMPLE

### Task: Synthesize Character Profile

```python
class SynthesizeCharacterProfileTask(Task):
    """Build detailed character profiles from analysis"""
    
    def __init__(self):
        super().__init__(
            task_id="synthesize_character_profile",
            task_name="Synthesize Character Profiles",
            depends_on=["analyze_character_emotion", "extract_relationships"]
        )
    
    def execute(self, context: TaskContext, registry: MetadataRegistry) -> Dict:
        """Create comprehensive character profiles"""
        
        profiles = {}
        
        for char_id, char_meta in registry.characters.items():
            # Gather all data
            emotion_data = context.input_data['character_emotions'][char_id]
            relationships = context.input_data['relationships'].get(char_id, {})
            
            # Build profile
            profile = {
                'id': char_id,
                'name': char_meta.name,
                'appearances': len(char_meta.appearances),
                'first_appearance': char_meta.appearances[0] if char_meta.appearances else None,
                'emotional_arc': emotion_data['arc'],
                'dominant_mood': emotion_data['dominant_mood'],
                'relationships': relationships,
                'color_palette': char_meta.color_palette,
                'textures': char_meta.textures,
                'role': self._determine_role(char_id, relationships),
                'character_summary': self._generate_summary(char_id, emotion_data, relationships)
            }
            
            profiles[char_id] = profile
        
        return {'character_profiles': profiles}
    
    def validate(self, output: Dict) -> Tuple[bool, List[str]]:
        """Validate profiles"""
        errors = []
        
        profiles = output.get('character_profiles', {})
        if not profiles:
            errors.append("No profiles generated")
        
        for char_id, profile in profiles.items():
            if not profile.get('character_summary'):
                errors.append(f"Missing summary for {char_id}")
        
        return len(errors) == 0, errors
    
    def _determine_role(self, char_id: str, relationships: Dict) -> str:
        """Determine character role: protagonist, antagonist, etc."""
        if 'MEI' in char_id:
            return 'protagonist'
        elif 'GENERAL' in char_id:
            return 'antagonist'
        else:
            return 'supporting'
    
    def _generate_summary(self, char_id: str, emotion_data: Dict, relationships: Dict) -> str:
        """Generate character summary"""
        return f"{char_id} undergoes a {emotion_data['arc']} emotional arc with {len(relationships)} key relationships."
```

---

## 4. ASSEMBLY TASK EXAMPLE

### Task: Build Character Bible Document

```python
class BuildCharacterBibleTask(Task):
    """Assemble character profiles into markdown document"""
    
    def __init__(self):
        super().__init__(
            task_id="build_character_bible",
            task_name="Build Character Bible",
            depends_on=["synthesize_character_profile"]
        )
    
    def execute(self, context: TaskContext, registry: MetadataRegistry) -> Dict:
        """Generate character bible markdown"""
        
        profiles = context.input_data['character_profiles']
        
        # Build markdown
        md = "# CHARACTER BIBLE\n\n"
        
        for char_id, profile in profiles.items():
            md += f"## {profile['name']}\n\n"
            md += f"**Role:** {profile['role']}\n"
            md += f"**Appearances:** {profile['appearances']} shots\n"
            md += f"**Emotional Arc:** {profile['emotional_arc']}\n"
            md += f"**Summary:** {profile['character_summary']}\n\n"
        
        # Save to file
        output_path = context.input_data['output_dir'] + '/CHARACTER_BIBLE.md'
        with open(output_path, 'w') as f:
            f.write(md)
        
        return {
            'document_path': output_path,
            'character_count': len(profiles),
            'document_size': len(md)
        }
    
    def validate(self, output: Dict) -> Tuple[bool, List[str]]:
        """Validate document creation"""
        errors = []
        
        if not os.path.exists(output['document_path']):
            errors.append("Document file not created")
        
        if output['document_size'] < 100:
            errors.append("Document too small")
        
        return len(errors) == 0, errors
```

---

## 5. USAGE EXAMPLE

```python
# Create executor
executor = TaskExecutor("projects/Tester")

# Register tasks
executor.register_task(ExtractCharactersTask())
executor.register_task(AnalyzeCharacterEmotionTask())
executor.register_task(SynthesizeCharacterProfileTask())
executor.register_task(BuildCharacterBibleTask())

# Execute pipeline
results = executor.execute_pipeline([
    "extract_characters",
    "analyze_character_emotion",
    "synthesize_character_profile",
    "build_character_bible"
])

# Access results
for task_id, context in results.items():
    print(f"{task_id}: {context.status}")
    if context.status == "completed":
        print(f"  Output: {context.output_data}")
```

---

**Ready for Opus to implement and extend**

