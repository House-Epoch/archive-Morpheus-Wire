# SCENE CONSTRUCTION ENGINE: Technical Specification for Editing Model Integration

> Tagging, registries, and scoring follow the global rules in `REFERENCE.md`
> (see §2 Tagging & Metadata, §3 Shared Schemas, §4 Scoring & Self‑Evaluation).

## PURPOSE

This module defines the precise methodology for constructing scene bases that
serve as **anchoring frames** for AI editing models. The Genesis Frame becomes
the immutable reference point from which all subsequent frames derive their
coherence.

It inherits:
- Tag formats and registry behavior from `REFERENCE.md` §2
- Conceptual schema expectations for frames/prompts from `REFERENCE.md` §3
- Scoring and self-evaluation patterns from `REFERENCE.md` §4

Use this spec for **how** to build and evolve scenes; use `REFERENCE.md` for
**what** tags and fields must exist.

---

## EDITING MODEL COMPATIBILITY LAYER

### Nano Banana Integration

```yaml
NANO_BANANA_PARAMETERS:
  strength_range: [0.0 - 1.0]
  recommended_edit_strength: 0.65-0.85
  
  anchor_preservation:
    - Use lower strength (0.3-0.5) for actor consistency
    - Use higher strength (0.7-0.9) for dramatic transformations
    
  prompt_structure:
    genesis: "Full scene description with all elements"
    edit: "Describe ONLY what changes, reference anchors by tag"
    
  best_practices:
    - Include negative prompts for unwanted drift
    - Specify "maintaining [ACTOR_TAG] appearance" explicitly
    - Use "same environment as previous frame" for location lock
```

### Seed Dream Integration

```yaml
SEED_DREAM_PARAMETERS:
  consistency_mode: [character_lock | environment_lock | full_lock]
  
  reference_frame_usage:
    primary: "Genesis frame as image reference"
    weight: 0.7-0.9 for high consistency
    
  prompt_architecture:
    base_prompt: "Scene description"
    character_prompt: "Actor definitions with visual anchors"
    style_prompt: "Artistic direction and mood"
    
  sequence_strategy:
    - Generate genesis frame with maximum detail
    - Use genesis as reference for all subsequent frames
    - Apply incremental changes per edit instruction
```

---

## GENESIS FRAME CONSTRUCTION PROTOCOL

### Step 1: Environment Foundation

```
ENVIRONMENT_CONSTRUCTION_TEMPLATE:

[ENV:{LOCATION_TAG}]

SPATIAL GEOMETRY:
- Dimensions: [approximate size and shape]
- Boundaries: [walls, horizons, natural limits]
- Depth planes: [foreground | midground | background elements]

ATMOSPHERIC CONDITIONS:
- Time of day: [specific hour or period]
- Weather state: [clear, overcast, rain, etc.]
- Light source(s): [natural, artificial, mixed]
- Light quality: [harsh, soft, diffused, directional]
- Color temperature: [warm, cool, neutral, mixed]

ANCHOR OBJECTS:
- Primary: [main environmental features]
- Secondary: [supporting details]
- Texture notes: [surface qualities that define the space]

SENSORY IMPLICATIONS:
- Implied sounds: [what would be heard here]
- Implied temperature: [thermal quality of space]
- Implied scents: [olfactory character]
```

### Step 2: Actor Registration

```
ACTOR_REGISTRATION_TEMPLATE:

[ACTOR_TAG:{NAME}]

PHYSICAL FOUNDATION:
- Apparent age: [range or specific]
- Build: [body type and stature]
- Height: [relative or specific]
- Skin tone: [descriptive]
- Distinguishing features: [unique identifiers]

FACIAL ARCHITECTURE:
- Face shape: [oval, square, heart, etc.]
- Eye details: [color, shape, expression tendency]
- Nose: [shape and size]
- Mouth: [shape, lip fullness]
- Eyebrows: [shape, thickness, arch]
- Hair: [color, length, style, texture]

COSTUME DEFINITION:
- Upper body: [specific garments with colors and textures]
- Lower body: [specific garments]
- Footwear: [if visible]
- Accessories: [jewelry, bags, glasses, etc.]
- Condition: [new, worn, weathered, etc.]

SIGNATURE ELEMENTS:
- Recurring visual anchors: [items that ALWAYS appear]
- Identifying marks: [scars, tattoos, birthmarks]
- Habitual poses: [characteristic body language]

CURRENT STATE (for this sequence):
- Emotional baseline: [mood at sequence start]
- Physical condition: [energy level, injuries, etc.]
- Relationship to environment: [comfortable, alien, etc.]
```

### Step 3: Compositional Assembly

```
GENESIS_FRAME_ASSEMBLY:

FRAME IDENTIFICATION:
- Sequence: [number]
- Frame: 001 (Genesis)
- Duration intent: [if video, how long this holds]

CAMERA SPECIFICATION:
- Shot type: [extreme wide | wide | medium wide | medium | medium close | close | extreme close]
- Angle: [eye level | low angle | high angle | dutch | bird's eye | worm's eye]
- Lens character: [wide angle distortion | normal | telephoto compression]
- Focus: [deep focus | shallow with subject in focus | rack focus start point]
- Movement: [static | slow push | slow pull | pan direction | tilt direction]

COMPOSITION:
- Rule application: [thirds | golden ratio | centered | dynamic diagonal]
- Subject placement: [where in frame]
- Negative space usage: [intentional empty areas]
- Leading lines: [visual paths that guide eye]
- Frame within frame: [if applicable]

ACTOR PLACEMENT:
- [ACTOR_TAG]: [position in frame, pose, eyeline direction, expression]
- [ACTOR_TAG_2]: [if multiple actors, their spatial relationship]

LIGHTING EXECUTION:
- Key light: [direction, quality, intensity]
- Fill light: [ratio to key, direction]
- Rim/back light: [if present, effect]
- Practical lights: [visible light sources in scene]
- Shadows: [quality and placement]

COLOR EXECUTION:
- Dominant hue: [primary color presence]
- Accent colors: [secondary color notes]
- Saturation level: [vivid | natural | muted | desaturated]
- Contrast: [high | medium | low]

MOOD SYNTHESIS:
- Emotional tone: [single word or short phrase]
- Tension level: [1-10 scale]
- Energy: [static | building | releasing | chaotic]
```

---

## EDIT INSTRUCTION ARCHITECTURE

### The Transformation Grammar

Each edit follows this structure:

```
EDIT_INSTRUCTION:

FRAME TRANSITION: [Previous Frame #] → [New Frame #]
TEMPORAL DELTA: [instant | seconds | minutes | hours | days | unspecified]

PERSISTENCE DECLARATION:
- MAINTAIN: [list all elements that remain unchanged]
- ANCHOR_REFS: [tags of actors/environments that persist]

TRANSFORMATION SPECIFICATION:
- SUBJECT: [what is changing]
- NATURE: [how it changes]
- DEGREE: [subtle | moderate | dramatic]
- DIRECTION: [the vector of change]

CAMERA CHANGES:
- [specify any camera movement or cut]
- [if static, state "CAMERA: HOLD"]

ACTOR CHANGES:
- [ACTOR_TAG]: [new pose, expression, position, or "HOLD"]

ENVIRONMENT CHANGES:
- [specify any environmental shifts or "HOLD"]

LIGHTING CHANGES:
- [specify any lighting evolution or "HOLD"]

EMOTIONAL VECTOR:
- Previous: [emotional state of previous frame]
- Current: [emotional state of this frame]
- Trajectory: [where the emotion is heading]

PROMPT FOR EDITING MODEL:
"[Synthesized natural language prompt optimized for the target model]"
```

---

## SEQUENCE COHERENCE PROTOCOLS

### The Anchor Chain

```
COHERENCE_MAINTENANCE:

IMMUTABLE ANCHORS (never change within sequence):
├── Actor physical features (unless plot-driven)
├── Actor costume (unless explicit change)
├── Environment architecture
├── Time of day (unless time passage specified)
└── Fundamental lighting direction

MUTABLE ELEMENTS (can change per edit):
├── Actor pose and expression
├── Actor position in frame
├── Camera angle and distance
├── Focus point
├── Subtle lighting intensity
└── Background activity

DRIFT PREVENTION:
├── Reference genesis frame every 3-5 edits
├── Include anchor reminders in prompts
├── Use negative prompts for common drift issues
└── Validate actor consistency at sequence end
```

### Continuity Checkpoints

```
CHECKPOINT_VALIDATION:

After every 5 frames, verify:
□ Actor [TAG] maintains consistent appearance
□ Environment [TAG] maintains spatial logic
□ Lighting direction remains consistent
□ Color palette stays within defined range
□ Scale relationships between elements preserved
□ Costume details match genesis definition

If drift detected:
1. Identify specific deviation
2. Strengthen anchor language in next edit
3. Consider regenerating from last valid frame
4. Document drift pattern for future prevention
```

---

## MULTI-ACTOR SCENE MANAGEMENT

### Interaction Choreography

```
MULTI_ACTOR_FRAME:

SPATIAL RELATIONSHIP MAP:
- [ACTOR_A] position: [coordinates or description]
- [ACTOR_B] position: [relative to ACTOR_A]
- Distance: [intimate | personal | social | public]
- Orientation: [facing each other | parallel | opposing | etc.]

EYELINE MANAGEMENT:
- [ACTOR_A] looking at: [target]
- [ACTOR_B] looking at: [target]
- Eyeline intersection: [do they meet? where?]

BODY LANGUAGE HARMONY:
- Mirroring: [are poses echoing?]
- Contrast: [are poses opposing?]
- Power dynamics: [who dominates the frame?]

EDIT CONSIDERATIONS:
- When one actor moves, specify others' reactions
- Maintain consistent spatial relationships
- Track eyelines through sequence
```

---

## ENVIRONMENT EVOLUTION PROTOCOL

### Time-Based Changes

```
ENVIRONMENT_OVER_TIME:

LIGHTING EVOLUTION:
- Dawn → Morning: [warming, strengthening]
- Morning → Noon: [overhead, harsh]
- Noon → Afternoon: [angling, golden hour approach]
- Afternoon → Dusk: [golden, then cooling]
- Dusk → Night: [artificial sources dominate]

WEATHER TRANSITIONS:
- Clear → Cloudy: [gradual diffusion of light]
- Cloudy → Rain: [darkening, wet surfaces appear]
- Rain → Clearing: [brightening, reflections, steam]

SPECIFY IN EDITS:
"[ENV:LOCATION] now shows [time passage indicator], 
with [specific lighting change] and [atmospheric shift]"
```

---

## OUTPUT FORMATS

### For Nano Banana

```
GENESIS PROMPT:
"[Complete scene description]. [ACTOR_TAG:NAME] is [full actor description] 
positioned [location in frame], [pose and expression]. 
The environment is [ENV:TAG] featuring [key environmental details]. 
[Lighting description]. [Mood and atmosphere]. [Style notes]."

EDIT PROMPT:
"Same scene. [ACTOR_TAG] now [change description]. 
Maintaining [anchor elements]. [Any environmental changes]. 
[Emotional shift if any]."
```

### For Seed Dream

```
GENESIS STRUCTURE:
Base: "[Scene and action description]"
Character: "[ACTOR_TAG] - [visual definition]"
Style: "[Artistic direction, color palette, mood]"
Negative: "[Elements to avoid]"

EDIT STRUCTURE:
Base: "[Changed elements only]"
Reference: [Genesis frame image]
Strength: [0.0-1.0 based on change magnitude]
Character: "Maintaining [ACTOR_TAG] appearance"
```

---

## QUALITY & SELF-EVALUATION

Use the shared Prometheus rubric (`REFERENCE.md` §4) to evaluate each **scene
sequence** you construct with this engine.

For every sequence (Genesis + edits):
- Score overall sequence quality (0–100), focusing on:
  - Anchor consistency (actors, environment, lighting)
  - Visual specificity of prompts
  - Drift control across frames
- If score < **85**, perform one targeted revision pass on the weakest area(s)
  only, then re-score.

Document this briefly for downstream tools:

```yaml
scene_sequence_quality_review:
  sequence_id: "S1"         # or similar identifier
  self_score: 0-100
  weakest_dimension: [anchors|specificity|drift]
  revision_performed: true/false
```

---

## CONTINUATION

*Advanced techniques for complex sequences, troubleshooting, and edge cases continue in ADVANCED_TECHNIQUES.md*

