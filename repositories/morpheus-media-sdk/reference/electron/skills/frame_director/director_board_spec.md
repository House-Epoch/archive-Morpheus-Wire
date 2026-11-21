# Universal Visual-to-Video Production Specification

Version 1.0 | Reusable Template

A **Director Board** is a self-contained, single-image cinematic production specification that combines
sequential storytelling, spatial choreography, camera direction, character continuity, environmental
geometry, and visual styling into one unified reference for AI video generation.

Its purpose is to communicate not just what a scene looks like, but **what happens, where it happens,
when it happens, and how the camera captures it**. Unlike a conventional storyboard, the Director Board
combines multiple production documents into one coordinated visual system.

## 1. Core Characteristics

| Characteristic | Specification |
|---|---|
| Format | One composite image |
| Orientation | Landscape, preferably 16:9 |
| Resolution | 3840 × 2160 minimum recommended |
| Structure | Modular, labeled production panels |
| Storyboard | Minimum six sequential frames |
| Timeline | Explicit timestamps and shot durations |
| Spatial reference | Top-down environment map |
| Character reference | Front, side, rear, and expression views |
| Camera choreography | Start/end positions, movement arrows, framing |
| Character choreography | Positions, movement paths, facing directions |
| Environment | Establishing perspective and spatial layout |
| Props | Visual inventory and interaction references |
| Lighting | Direction, intensity, color, and atmosphere |
| Text | Concise descriptions accompanying each shot |
| Primary output | A visual prompt for generative video |
| Secondary output | A human-readable directing reference |

## 2. Required Visual Components

### A. Sequential Storyboard

Minimum six frames arranged chronologically. Each frame must contain:

1. **Shot ID**: Unique identifier, such as S01.
2. **Timestamp**: Beginning and ending time.
3. **Visual composition**: What the camera sees.
4. **Shot type**: Wide, medium, close-up, etc.
5. **Camera angle**: Eye-level, overhead, low-angle, etc.
6. **Camera movement**: Static, dolly, pan, orbit, tracking.
7. **Character action**: What each character does.
8. **Character expression**: Emotional state and visible reaction.
9. **Dialogue**: Spoken words, when applicable.
10. **Continuity state**: Positions and conditions carried into the next frame.

Every frame includes a text description immediately underneath.

**Important:** Storyboard frames represent moments in one continuous scene, not independent compositions.

### B. Spatial Choreography Map

A top-down diagram representing the physical environment. Required elements:

- Room boundaries and approximate dimensions.
- Doors, windows, walls, and fixed architecture.
- Furniture and significant props.
- Character starting positions.
- Character ending positions.
- Numbered intermediate positions.
- Directional movement arrows.
- Character facing directions.
- Camera starting positions.
- Camera ending positions.
- Camera movement trajectories.
- Camera viewing directions and approximate fields of view.
- Consistent identifiers connecting map positions to storyboard frames.

Visual notation:

| Symbol | Meaning |
|---|---|
| A1, A2, A3 | Character A positions over time |
| B1, B2, B3 | Character B positions over time |
| C1, C2, C3 | Camera positions |
| Solid arrow | Character movement |
| Dashed arrow | Camera movement |
| Viewing cone | Camera field of view |
| Numbered marker | Corresponding storyboard event |
| Dotted outline | Previous or future position |

The map must describe the same physical scene depicted in the storyboard.

### C. Character Continuity Sheet

Every significant character receives a reference section. Required views: front, three-quarter, profile,
rear. Additional characteristics:

- Facial expressions.
- Clothing and accessories.
- Hair and distinctive physical features.
- Approximate height and body proportions.
- Character identifier.
- Relevant interaction poses.

Characters must remain visually consistent throughout all storyboard frames.

### D. Environmental Reference

At least one perspective establishing shot showing the complete environment. Ideally include:

- Wide-angle room perspective.
- Major architectural features.
- Furniture placement.
- Relative scale.
- Lighting sources.
- Material and color references.

The environment reference and top-down map must describe the same geometry.

### E. Prop and Interaction Reference

Every important object that characters touch, carry, move, or manipulate must be identified. Each prop
includes:

- Unique identifier.
- Visual appearance.
- Approximate size.
- Initial location.
- Character interaction.
- Relevant storyboard frames.
- Final location, if moved.

This prevents props from appearing, disappearing, or changing unexpectedly between shots.

### F. Cinematography Specification

Each camera shot must define:

**Composition** — shot size; camera angle; subject placement; foreground and background relationships.

**Camera behavior** — starting position; ending position; movement direction; movement duration;
approximate lens or field of view; focus target.

**Temporal behavior** — shot start; shot end; transition type; movement synchronization with character
actions.

For a moving camera, the trajectory must appear on the spatial map.

### G. Lighting and Mood

A dedicated visual reference describing: time of day; primary light direction; secondary illumination;
color temperature; contrast; shadow softness; atmosphere; overall visual style.

Lighting should remain consistent unless a deliberate change is specified.

## 3. Temporal and Spatial Continuity

This is what makes the Director Board fundamentally different from a traditional moodboard. Every visual
panel must reference one shared scene state. For example:

- Shot S01: Character A at A1. Character B at B1. Camera at C1.
- Shot S02: Character A moves A1 → A2. Character B remains B1. Camera moves C1 → C2.
- Shot S03: Character A remains A2. Character B turns toward A. Camera changes to C3.

The top-down map must agree with those changes. A character cannot move across the room between frames
without an explicitly described action or intentional time jump. Likewise, furniture and architecture
cannot silently change position.

## 4. Recommended Single-Image Layout

```
┌──────────────────────────────────────────────┐
│                 DIRECTOR BOARD               │
│ Scene / Duration / Style / Cast / Location   │
├──────────────┬──────────────┬────────────────┤
│ SHOT 01      │ SHOT 02      │ SHOT 03        │
│ Image        │ Image        │ Image          │
│ Time         │ Time         │ Time           │
│ Camera       │ Camera       │ Camera         │
│ Action       │ Action       │ Action         │
├──────────────┼──────────────┼────────────────┤
│ SHOT 04      │ SHOT 05      │ SHOT 06        │
│ Image        │ Image        │ Image          │
│ Time         │ Time         │ Time           │
│ Camera       │ Camera       │ Camera         │
│ Action       │ Action       │ Action         │
├──────────────────────┬───────────────────────┤
│ TOP-DOWN SCENE MAP   │ CHARACTER REFERENCES  │
│                      │                       │
│ Character positions  │ Front / Side / Rear   │
│ Movement arrows      │ Expressions           │
│ Camera trajectories  │ Wardrobe              │
│ Environment geometry │ Proportions           │
├──────────────┬───────┴───────┬───────────────┤
│ ENVIRONMENT  │ PROP INVENTORY│ LIGHTING      │
│ PERSPECTIVE  │ & INTERACTIONS│ & MOOD        │
└──────────────┴───────────────┴───────────────┘
```

The exact panel proportions may change, but the information categories remain mandatory.

Also include a small text block for **global constraints**: aspect, target duration, frame rate, style
notes, and depth cues.

## 5. Reusable Generation Template

The following is the core instruction for replicating a Director Board:

> Generate a comprehensive cinematic DIRECTOR BOARD as one unified high-resolution landscape image.
> Use the provided scene description and visual references to construct a complete, spatially coherent,
> temporally ordered video-production specification.
> Include at least six sequential cinematic storyboard frames with timestamps, shot identifiers, camera
> descriptions, character actions, expressions, and concise explanatory captions beneath each frame.
> Include a detailed top-down architectural scene map identifying all significant characters, furniture,
> props, entrances, and environmental features.
> Represent character movements with numbered positions and directional arrows. Represent camera
> positions, viewing directions, and movement trajectories with distinct symbols and arrows.
> Ensure every storyboard shot corresponds to identifiable character and camera positions on the spatial
> map.
> Include character reference sheets showing multiple viewing angles, consistent clothing, facial
> features, proportions, and relevant expressions.
> Include at least one wide environmental perspective demonstrating room geometry, furniture placement,
> depth, and relative scale.
> Include a visual prop inventory identifying significant interactive objects.
> Include a lighting and mood reference establishing the scene's cinematic appearance.
> Maintain strict visual, spatial, temporal, character, and prop continuity throughout the entire
> composition.
> Use professional production-design typography, readable annotations, consistent identifiers, and
> clearly separated visual sections.
> The final result must function as a standalone visual specification that communicates the intended
> video sequence without requiring an additional lengthy written prompt.

## 6. Quality and Validation Requirements

A completed Director Board should pass six tests:

| Test | Acceptance criterion |
|---|---|
| Story continuity | All six shots form a coherent sequence |
| Spatial consistency | Storyboard positions match the map |
| Character consistency | Characters retain recognizable identities |
| Camera consistency | Camera positions and movements are physically plausible |
| Environmental consistency | Architecture and props remain stable |
| Instruction completeness | A viewer can reconstruct the intended action |

**Important technical limitation:** An image-generation model can produce convincing diagrams containing
inaccurate labels, contradictory geometry, or inconsistent movement arrows. Therefore, a visually
impressive Director Board is not automatically a validated directing specification. For reliable
production, define the scene's canonical geometry, timeline, and movement data first, then render the
Director Board from that information. This becomes particularly important when using the board as an
input to generative video models.

## 7. The Defining Principle

The Director Board combines three forms of information:

- **Visual information**: What everything looks like.
- **Spatial information**: Where everything exists and how it moves.
- **Temporal information**: What happens, in what order, and for how long.

Together, they create a unified visual representation of a cinematic event.

**Formal definition.** Director Board: A single-image, multimodal cinematic instruction format that
integrates temporal storyboarding, spatial scene mapping, camera choreography, character and prop
continuity, and environmental art direction to communicate a complete video sequence to human or AI
production systems.

The Director Board is a visual interchange format between scene-authoring systems and generative video
models:

```
Scene description → Spatial specification → Director Board → AI video generation
```

The Director Board serves as the visual contract connecting the intended scene to the generated footage.

## 8. Morpheus production rules

- **One board is one clip.** One ChatGPT Image 2.5 Flare generation (4K; Nano Banana 2.1 if it fails) carries every reference its clip
  uses: the cast in the wardrobe state each moment calls for, the place, its six-view tour and
  sublocations, prop modes, and the moodboard. The board's six frames are cut out as the storyboard cells.
- **Final check — enforce temporal and spatial invariants:** no character jumps, no prop or layout drift,
  and keep all IDs consistent across panels.
