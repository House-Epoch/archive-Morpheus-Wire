Board as:Director
A self-contained, single-image cinematic production specification that combines sequential storytelling, spatial choreography, camera direction, character continuity, environmental geometry, and visual styling into one unified reference for AI video generation.

Its purpose is to communicate not just what a scene looks like, but what happens, where it happens, when it happens, and how the camera captures it.
Unlike a conventional storyboard, the Director Board combines multiple production documents into one coordinated visual system.
1. Core Characteristics
Characteristic	Specification
Format	One composite image
Orientation	Landscape, preferably 16:9
Resolution	3840 × 2160 minimum recommended
Structure	Modular, labeled production panels
Storyboard	Minimum six sequential frames
Timeline	Explicit timestamps and shot durations
Spatial reference	Top-down environment map
Character reference	Front, side, rear, and expression views
Camera choreography	Start/end positions, movement arrows, framing
Character choreography	Positions, movement paths, facing directions
Environment	Establishing perspective and spatial layout
Props	Visual inventory and interaction references
Lighting	Direction, intensity, color, and atmosphere
Text	Concise descriptions accompanying each shot
Primary output	A visual prompt for generative video
Secondary output	A human-readable directing reference


2. Required Visual Components
A. Sequential Storyboard (Six Anchoring Moments)
Six sequential frames arranged chronologically in a 3×2 grid, ideally spanning a full 30-second scene unit (~5 seconds per anchoring moment):
- Frame 1 (S01 — 1. ESTABLISHING SHOT / Cam A): Wide angle establishing the environment, lighting, and initial character positions.
- Frame 2 (S02 — 2. APPROACH / MOVEMENT / Cam B): Medium tracking shot following the primary movement or entrance across the floor plan.
- Frame 3 (S03 — 3. DIALOGUE / ACTION - PART 1 / Cam C): Over-the-shoulder (OTS) or medium close-up capturing the opening exchange or action beat.
- Frame 4 (S04 — 4. ESCALATION / SHIFT / Cam D): Low-angle or dynamic medium shot capturing the physical turn, prop interaction, or shift in tension.
- Frame 5 (S05 — 5. CLIMAX / DIALOGUE - PART 2 / Cam E): Reverse OTS or close-up on the responder delivering the key line or decisive action.
- Frame 6 (S06 — 6. REACTION / LANDING / Cam F): Extreme close-up (ECU) or landing shot holding the final expression and spatial state that hands off to the next board.

Each frame must contain:
1. Shot ID & Anchoring Role Banner: Unique identifier and dramatic role at the top of the cell (e.g., `1. ESTABLISHING SHOT`, `S01`).
2. Timestamp: Beginning and ending time within the board's duration (up to 30.0s).
3. Visual composition: What the camera sees.
4. Shot type: Wide, medium, OTS, close-up, ECU, etc.
5. Camera angle & ID: Eye-level, overhead, low-angle, with camera label (`Cam A`–`Cam F` / `C1`–`C6`).
6. Camera movement: Static, dolly, pan, orbit, tracking.
7. Character action: What each character does.
8. Character expression: Emotional state and visible reaction.
9. Dialogue: Spoken words in quotes when applicable.
10. Continuity state: Positions and conditions carried into the next frame.
Every frame includes a structured `Camera:` and `Action:` caption strip immediately underneath.
Important: Storyboard frames represent anchoring moments in one continuous scene, not independent compositions.
B. Spatial Choreography Map
A top-down diagram representing the physical environment.
Required elements:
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
Symbol	Meaning
A1, A2, A3	Character A positions over time
B1, B2, B3	Character B positions over time
C1, C2, C3	Camera positions
Solid arrow	Character movement
Dashed arrow	Camera movement
Viewing cone	Camera field of view
Numbered marker	Corresponding storyboard event
Dotted outline	Previous or future position


The map must describe the same physical scene depicted in the storyboard.
C. Character Continuity Sheet
Every significant character receives a reference section.
Required views:
- Front
- Three-quarter
- Profile
- Rear
Additional characteristics:
- Facial expressions.
- Clothing and accessories.
- Hair and distinctive physical features.
- Approximate height and body proportions.
- Character identifier.
- Relevant interaction poses.
Characters must remain visually consistent throughout all storyboard frames.
D. Environmental Reference
At least one perspective establishing shot showing the complete environment.
Ideally include:
- Wide-angle room perspective.
- Major architectural features.
- Furniture placement.
- Relative scale.
- Lighting sources.
- Material and color references.
The environment reference and top-down map must describe the same geometry.
E. Prop and Interaction Reference
Every important object that characters touch, carry, move, or manipulate must be identified.
Each prop includes:
- Unique identifier.
- Visual appearance.
- Approximate size.
- Initial location.
- Character interaction.
- Relevant storyboard frames.
- Final location, if moved.
This prevents props from appearing, disappearing, or changing unexpectedly between shots.
F. Cinematography Specification
Each camera shot must define:
Composition
- Shot size.
- Camera angle.
- Subject placement.
- Foreground and background relationships.
Camera behavior
- Starting position.
- Ending position.
- Movement direction.
- Movement duration.
- Approximate lens or field of view.
- Focus target.
Temporal behavior
- Shot start.
- Shot end.
- Transition type.
- Movement synchronization with character actions.
For a moving camera, the trajectory must appear on the spatial map.
G. Lighting and Mood
A dedicated visual reference describing:
- Time of day.
- Primary light direction.
- Secondary illumination.
- Color temperature.
- Contrast.
- Shadow softness.
- Atmosphere.
- Overall visual style.
Lighting should remain consistent unless a deliberate change is specified.
3. Temporal and Spatial Continuity
This is what makes the Director Board fundamentally different from a traditional moodboard.
Every visual panel must reference one shared scene state.
For example:
Shot S01
- Character A at A1.
- Character B at B1.
- Camera at C1.
Shot S02
- Character A moves A1 → A2.
- Character B remains B1.
- Camera moves C1 → C2.
Shot S03
- Character A remains A2.
- Character B turns toward A.
- Camera changes to C3.
The top-down map must agree with those changes.
A character cannot move across the room between frames without an explicitly described action or intentional time jump.
Likewise, furniture and architecture cannot silently change position.
4. Recommended Single-Image Layout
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

The exact panel proportions may change, but the information categories remain mandatory.
5. Reusable Generation Template
The following is the core instruction for replicating a Director Board:
Generate a comprehensive cinematic DIRECTOR BOARD as one unified high-resolution landscape image.
Use the provided scene description and visual references to construct a complete, spatially coherent, temporally ordered video-production specification.
Include at least six sequential cinematic storyboard frames with timestamps, shot identifiers, camera descriptions, character actions, expressions, and concise explanatory captions beneath each frame.
Include a detailed top-down architectural scene map identifying all significant characters, furniture, props, entrances, and environmental features.
Represent character movements with numbered positions and directional arrows. Represent camera positions, viewing directions, and movement trajectories with distinct symbols and arrows.
Ensure every storyboard shot corresponds to identifiable character and camera positions on the spatial map.
Include character reference sheets showing multiple viewing angles, consistent clothing, facial features, proportions, and relevant expressions.
Include at least one wide environmental perspective demonstrating room geometry, furniture placement, depth, and relative scale.
Include a visual prop inventory identifying significant interactive objects.
Include a lighting and mood reference establishing the scene's cinematic appearance.
Maintain strict visual, spatial, temporal, character, and prop continuity throughout the entire composition.
Use professional production-design typography, readable annotations, consistent identifiers, and clearly separated visual sections.
The final result must function as a standalone visual specification that communicates the intended video sequence without requiring an additional lengthy written prompt.

6. Quality and Validation Requirements
A completed Director Board should pass six tests:
Test	Acceptance criterion
Story continuity	All six shots form a coherent sequence
Spatial consistency	Storyboard positions match the map
Character consistency	Characters retain recognizable identities
Camera consistency	Camera positions and movements are physically plausible
Environmental consistency	Architecture and props remain stable
Instruction completeness	A viewer can reconstruct the intended action
