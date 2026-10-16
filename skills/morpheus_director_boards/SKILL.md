# Morpheus Director Boards — storyboard-to-video skill

## Purpose and activation
Activate after creator intent is defined, the six-level Story Atom Vault is verified, the project visual style is established, and all base/state references required for the chosen time range have been approved. A **Director Board** is one self-contained landscape composite image describing a continuous timed sequence through six chronological cinematic anchor frames, a spatial choreography map, character reference views, environment perspective, prop inventory and lighting/mood. It is both a human-readable directing plan and a primary visual ingredient for later video generation.

## 1. Choose story coverage before composing any board
- Start with the creator's requested deliverable, target duration, aspect ratio, pace, intended audience experience, and what the scene should reveal versus withhold.
- Select explicit start and end story graph point(s) and the events/expressions between them. For a trailer, cover chosen noncontiguous story ranges as separately identifiable segments; never falsely depict those as continuous action in a single scene.
- Walk relevant story nodes and graph edges up through chronology, character relationships, expression, dialogue, places, props, states and authored continuity at the selected time. Establish each board's scope, entry/exit conditions, timing and information revealed to the viewer.
- Split the full requested output into an ordered coverage plan of boards. **Six frames are six anchor moments per board**, not necessarily six video clips; allocate as many boards as needed to cover the full intended result without skipping key actions or rushing a complex beat.

## 2. Build a single authoritative board specification
Before image synthesis, record scene ID, ordered point/CHR cids, graph/source revisions, target duration, style, cast, environment, approved media asset IDs/revisions and shot continuity. Establish initial room geometry, doors/windows/furniture, prop locations, character positions and facing, camera positions/facing/lenses/fields of view, movement paths and timings, expressions, dialogue and intended delivery. Graph facts are canonical; shots and staging are directed proposals, never new story canon.
- Six shots S01–S06 ordered in scene time, each with explicit start/end timestamp, shot size, camera angle/height, movement, subject composition/focus, action, expression, optional spoken words with speaker, and a short explanatory caption directly beneath its image.
- Use consistent character positions (A1, A2...), camera positions (C1, C2...), direction arrows and viewing cones. Transitions must explain a move or intentional cut; never teleport characters, furniture or props.
- Floor plan with approximate scale and scene boundaries matching all six shots. Define camera start/end positions and motion paths, character choreography, fixed geography, prop start/end states and interaction points.
- Character continuity section with front, three-quarter, profile, rear and relevant expression views, using approved state plates for exactly the states present. Environment wide establishing perspective and architectural geometry. Prop breakdown with interaction and position. Lighting/mood palette and key light directions.
- Small global-constraints panel: target duration, aspect, intended frame rate, style envelope and depth cues. Layout may vary but core information sections must remain.

## 3. Compose through the existing preset and model route
- Load the existing `director_board` preset and `planBoard` planning/coverage contract from `src/core/execution/plates.js` (and the pinned `skills/frame_director/director_board_preset.md` where exposed). Preserve the six-cell layout, scene-map and ingredient rules.
- Use all **relevant approved** character state/base sheets, environment/prop references and the approved style moodboard. Bundle in the model's actual supported multi-image input order, with the style reference last when prescribed. These are real asset ingredients, not verbal proxies.
- One Director Board is planned as **one high-resolution composite image request** using the existing GPT Image 2.5 / Flare route with the configured Nano Banana fallback, not six independent replacement images. Include the full coherent prompt with selected graph scope, timeline, six moments, staging, scene map, and the template's visual labels. Prefer landscape 16:9; the existing route specifies 4K.
- Never substitute fabricated or web-search reference images. Use the service's approval and budget path before model execution. If an ingredient or required provider route is unavailable, return the specific blocker.

## 4. Validate before treating it as a directing contract
Inspection against the **structured board specification**, not merely visual appeal, must verify: (1) all six moments form the intended progression, (2) shot timestamps are monotonic and cover the board's duration, (3) character face/outfit/state match approved plates, (4) spatial map positions correspond to visual shots and camera trajectories are plausible, (5) architecture, props, and lighting stay coherent, (6) dialogue belongs to its correct speaker/point, (7) identifiers/captions are readable, and (8) the aggregate boards cover the intended video without unwanted story disclosure. Image models may hallucinate maps, text, or arrows: flag discrepancies rather than claiming fidelity. Fix the underlying board spec or rendered board as appropriate, revalidate, and seek creator inspection and approval.
- Persist the asset, source graph range and revision, board spec, approved reference IDs, prompt/model/settings and approval state. Maintain each of the six anchor cells as individually indexed visual moments associated with the parent board and appropriate timeline nodes; do not claim individual cell crops are persisted unless a real tool stores them.
- Show the actual completed board to the creator, not a stand-in. Do not promote a rejected board.

## 5. Handoff to video and revisions
After approval, treat the board as **leading visual ingredient** for the corresponding video segment, accompanied by supporting approved reference images and a text prompt describing motion between the six anchors, who speaks each line, voice character and delivery, environmental sound, and camera choreography. Align segment duration and shot coverage with the selected graph points and actual provider limits.
On a revision, trace the creator's instruction to the authoritative graph fact, approved base/state plate or authored board direction; update only the owner of the changed information. Mark affected boards/video stale, preserve history, regenerate and reinspect only downstream dependents. Never assume that changing a board changes story canon.

## Example and precedence
The creator-supplied composite Director Board example establishes the intended layout and information density. The graph, approved asset revisions, concrete shot data and connected service contracts override decorative examples. This cloud MCP skill does not authorize local Electron code changes or delete cloud infrastructure.
