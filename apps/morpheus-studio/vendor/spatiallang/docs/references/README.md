# References

Prototype and source material from Nik's planning (2026-10-20). **These are references, not production code.** Use them for look, feel, behavior and data shapes; build the real app to `docs/MASTER_PLAN.md`. Where a reference disagrees with the master plan, the master plan wins.

| File | What it is | Use it for |
|---|---|---|
| `building-an-ai-map-designer.pdf` | Original planning chat export (Gemini). Source of `docs/MASTER_PLAN.md`. | Ground truth if the text extraction in the master plan looks wrong. |
| `spatiallang-workbench-prototype.tsx` | Single-file React + three.js prototype of the full editor: layer panel (L0–L6), sticker registry with scale3d/sockets/halos, 5-scope demo database, scoped-JSX generator, ASCII perception grid, master-spec export. | **Primary front-end reference.** Layout, panels, layer toggles, scope navigation, perception bundle preview, and starter data shapes. |
| `animation-camera-choreography-studio.html` | Standalone page: 2D-to-3D animation and camera choreography studio (timeline scrubber, pathing, camera tracks). Opens directly in a browser. | Timeline / `<Pathing>` / `<CameraTrack>` UI and the 2D↔3D preview behavior. |
| `character-sit-walk-fridge-studio.html` | Standalone page: full-body character choreography (sit → walk → open fridge → grasp). | Pose and effector behavior over time; how the 2D board and 3D view stay in sync. |
| `SPXCharacterActor.js` | Standalone ES module: procedural 16-bone three.js humanoid with analytic 2-bone IK that reads `<Actor>` / `<Pose>` metadata (`base`, `pelvis`, `leftHand`, `rightHand`, `gaze`) and reports reach telemetry (COMFORT ≤0.70 m, AUTO_LEAN ≤0.90 m, OUT_OF_REACH). | **Reusable as-is** for the 3D greybox actor. Note: SPX is Z-up; the class maps to three.js Y-up via `spxToThree`. |
| `SPXCharacterActor-testbench.html` | Testbench page for the actor (presets: idle, walk, run, sit/type, relaxed, lie, crouch, fridge interact, auto sequence; live JSON command editor and JSX mirror). | Verifying the actor and the `<Pose>` command shape. Contains an older embedded copy of the class; `SPXCharacterActor.js` is the canonical one. |

Notes
- The two studio HTML files came out of a generator wrapped in a markdown code fence; the fence was removed so they open in a browser. Nothing else was changed.
- The testbench and studios load three.js from cdnjs (r128); the real build should pin its own three.js version.
