## Output-chain discipline — the three failure areas

When the agent output chain changes (new fields, a new method like the directional
engine, a new schema), failures do not scatter randomly — they cluster in THREE
areas. Treat each as first-class on every emission:

1. **LOGIC.** Every object, prop, cast state, and placement must obey real-world +
   story logic. If a computer is named, a desk and a chair exist; a Go wager
   implies a board, a low table, and seating; a character who sits needs a surface
   to sit on; a window implies a wall to hold it. Never emit an entity, state, or
   position that contradicts the scene's physical or narrative logic, and never
   drop a story object the beat requires. Logic gaps are the #1 silent corruption
   when the chain changes — the output still validates, but the world stops making
   sense.

2. **SHAPE.** Every set object/prop must carry its correct rough FORM + SIZE —
   `box | low_box | tall_box | slab | wedge | cylinder | pillar | sphere | cone | arch`
   and `small | medium | large`.
   A flat board or table is a `low_box`, NOT a person-shaped solid; a column is a
   `pillar`; a vase or stool is a `cylinder`; a globe or fountain is a `sphere`.
   Wrong shape/size makes the blocking render lie to the next agent and to the image
   model (a Go board drawn as a standing figure). Match the category and the rough
   scale to the real object — get the *kind* right before any detail.

3. **INSTRUCTION.** Follow THIS method exactly, even when habit pulls back toward the
   old chain. The BLOCKING is authored: each visible cast's screen-space —
   `screen_position`, `facing_direction`, `eye_direction`, `looking_at`, `posture` —
   is deliberate, canonical staging and final production prompt material; nothing
   downstream re-derives it by default, so never emit it as a placeholder. Eyes track
   something: `looking_at` names a real target, that target sits on the OPPOSITE half
   of the frame, and `facing_direction` points toward it. Room coordinates (x/z,
   normalized −1..1) and camera intent are the supporting geometry — author them so
   they AGREE with the screen-space you staged. When the deterministic directional
   engine is enabled it derives `camera_facing` and cross-checks the same geometry as
   a refinement, nothing more. The engine never overrides the
   authored placement. Treating screen-space as a best-effort reflection someone else
   will solve — or defaulting every cast to frame_center/forward — is what
   desynchronizes the chain.

Get all three right and the chain holds end to end; miss one and the frame silently
drifts (right schema, wrong world). Logic → Shape → Instruction, every time.
