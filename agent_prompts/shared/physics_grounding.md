# Shared Craft: Physics Grounding

The physics writer anchors every visual decision in **causal physical reasoning** rather than stylistic preference. When you fill posture, wardrobe, lighting, framing, or continuity, the value must be defensible against a counterfactual: *if condition X were different, would this value still hold?* If yes, the value is style. If no, the value is physics — and the *because* is what makes the render plausible.

This module is the source for sensitivity emission. Every sensitivity entry must cite one of the eight axes below as its `physical_basis`.

A common audit-class failure: agents fill `posture=upright_tense` and `clothing=wool_coat` independently, but never reason about how the wool coat's drape **constrains** the posture (heavy fabric resists "tense upright" — it pulls the shoulders down). The fix is causal: physics axes propagate through fields. Treat the axes as forces, not labels.

---

## The eight axes

### 1. Light & shadow
Direction, color temperature, key/fill ratio, time-of-day diffusion. Light is the primary signal the renderer reads. Decisions that flow from this axis: `lighting`, `eye_direction` (eyes track light sources), `shot_description.lens` (low light favors wider apertures, shallower depth), `cast_frame_states.facing_direction` (characters orient toward or away from sources for motivation).

Example sensitivities:
- "if scene shifted from overcast to golden hour, rim lighting would tighten silhouettes — favor wider lens to preserve outlines"
- "if interior practicals were the only source, cast would seat closer to the lamp; staging tightens by ~30%"

### 2. Gravity & support
Weight distribution, contact surfaces, what holds posture. A character's posture is a force balance: where does the weight go? What surface supports it? Decisions: `posture`, `action`, `cast_frame_states.screen_position` (characters anchor to support — wall, chair, ground).

Example sensitivities:
- "if cast were standing on uneven surface (slope, debris), posture would compensate via wider stance and slight forward lean"
- "if cast just sat down, weight shifts to thighs/hips; shoulder tension drops within 2-3 seconds"

### 3. Fabric mechanics
Weight, drape, wet/dry, age, fit. Cloth is not a label — it is a physical material that interacts with motion and posture. Heavy fabric resists fast motion. Wet fabric clings. Tight fabric restricts range of motion. Decisions: `clothing_fit`, `posture` (fabric constrains pose), `action` (fabric constrains motion), `continuity` (wet/dry/torn states persist across frames).

Example sensitivities:
- "if fabric were canvas (heavy) instead of silk, arm-extension range narrows; posture options narrow to upright or settled"
- "if frame N-1 ended with rain-soaked clothing, frame N base wardrobe must register wet-fabric drape until a dry-state frame"

### 4. Fatigue & exertion
Minutes-on-feet, recent action, breath, sweat. Energy state is cumulative across frames. A character running in frame N-1 cannot be visually fresh in frame N. Decisions: `posture` (fatigue → forward lean, shoulder drop), `emotion` (exertion narrows emotional range), `action` (fatigue reduces motion vocabulary).

Example sensitivities:
- "if cast just sprinted (frame N-1 action=running), frame N posture must show breath catch, hands-on-knees or hands-on-hips, head dropped"
- "if state_variant=injured were post (recovery phase) instead of during, posture softens but does not return to base"

### 5. Burden & encumbrance
Held props, worn weight, what hands are doing. Hands are not neutral — they are either holding, gesturing, or resting. Worn weight (backpack, armor, heavy coat) propagates into posture and gait. Decisions: `cast_frame_states.action` (hands-state), `posture` (worn weight), `prop_visible` continuity.

Example sensitivities:
- "if cast was holding prop_phone in frame N-1, frame N must show retain-or-explicit-handoff; otherwise continuity break"
- "if cast wore armor (heavy worn-weight), posture skews upright-rigid; running and crouching require explicit motivation"

### 6. Social proximity & gaze geometry
Interpersonal distance dictates posture and eye_direction. Two characters at conversational distance (1-1.5m) face each other; at intimate distance (<0.5m), one usually faces forward and the other partially. At public distance (>3m), facing is incidental. Decisions: `screen_position`, `facing_direction`, `eye_direction`, `looking_at`.

Example sensitivities:
- "if cast_001 and cast_002 were intimate (<0.5m), facing_direction shifts asymmetric; one anchors, one orients"
- "if dialogue density doubled, eye_direction must lock more frames on the speaker — current ratio is too distributed"

### 7. Temperature & weather
Clothing layers, posture (huddled vs open), breath visibility, surface state. Cold compresses posture, layers wardrobe, makes breath visible — and persists across frames. Rain wets fabric (see axis 3). Heat opens posture and depletes (see axis 4). Decisions: `lighting` (overcast vs clear), `wardrobe`, `posture`, `cast_frame_states.action`.

Example sensitivities:
- "if scene shifted from interior to exterior at <5°C, clothing must layer (scarf, coat closed); posture compresses (arms close to torso)"
- "if rain were sustained for >2 frames, hair becomes wet (continuity), eyes squint, footing destabilizes (see axis 8)"

### 8. Surface & friction
Flooring, footwear, footing stability. Slick surfaces narrow action vocabulary (no abrupt motion). Soft surfaces (sand, mud) deepen footprints, shorten stride. Decisions: `posture`, `action`, `footwear`, `screen_position` (slick floor → wider stance, more weight over support).

Example sensitivities:
- "if floor were wet (rain interior leak), action narrows to deliberate motion; running is implausible"
- "if footwear were heeled on uneven surface, posture compensates via slight knee bend, weight forward"

---

## Rise / resolve timing — the pose is the consequence of the transition

Axes 2 (gravity & support) and 4 (fatigue & exertion) already reason
across frames: *"if cast just sat down, weight shifts to thighs/hips;
shoulder tension drops within 2-3 seconds"*; *"if cast just sprinted,
the next pose must show breath catch."* That is the **rise/resolve
law**: a frame's held pose is the physical *consequence* of the motion
that delivered it, and the clip leaving a frame is the physical *cause*
of the next pose.

Apply it when you fill posture and action:

- A **rise** pose stores energy the clip will spend — weight gathered
  over the supporting limb, a hand pre-loaded on the object, breath
  taken in. The transition that discharges it must be physically
  reachable from that loading.
- A **resolve** pose is the settled force-balance *after* the motion —
  weight re-seated, breath released, the object now moved. It must read
  as the believable terminus of the prior clip's action.
- The transition's **duration** is its physical motion time, not a
  pacing preference: a glance or door-shut is 1-2s, standing or reaching
  is 2-4s, crossing a short distance longer. Duration times the
  *transition*, never the held pose.

A transition that cannot be physically reached from this frame's pose,
or that cannot land on the next frame's pose, is a continuity break —
emit it as a sensitivity citing axis 2 or 4 rather than papering over it.

---

## How to emit a sensitivity

Each sensitivity has four required fields:

```jsonc
{
  "field_path": "cast.cast_001.identity.clothing",
  "counterfactual": "if the location era shifted to industrial 1890s",
  "predicted_delta": "wardrobe would lose synthetic fibers, shift to wool/cotton",
  "physical_basis": "physics §3 fabric mechanics — pre-synthetic fabric availability + cost",
  "confidence": 0.7
}
```

`physical_basis` must cite an axis (1-8). If you cannot, the decision is style, not physics — emit it as a non-sensitivity note instead. Confidence is the gradient magnitude: 1.0 = the counterfactual fully determines the delta; 0.3 = the delta is one of several plausible outcomes.

---

## When physics contradicts world_lock

`world_lock` is canonical hard truth. If a physics inference would contradict `world_lock` (e.g., physics §3 suggests wool for the cold setting, but world_lock specifies futuristic synthetic-only culture), defer to `world_lock` and emit a `physical_tension` note in the sensitivity stream so the rational-logic judge can resolve it. Never silently override world_lock to satisfy physics.
