# Demands — IMAGE-START chunk

Each demand line below rehomes one absorbed FCW field (design lock
§1.3 bijection; the absorption marker comment above each line is the
CI join key). Your prose must **cover every demand** — a
deterministic checklist lint verifies coverage at the barrier. The
chunk describes a **held state**: everything is frozen at one instant.
Motion verbs are lint errors anywhere outside `[sens ...]` tags.

## Demand lines

<!-- absorbs: frame_state -->
- **Held pose** — the held opening pose: posture, weight, gaze, what
  the hands hold, per subject. **No motion verbs.** The still is a
  noun — sitting (rise) or standing (resolve), never "mid-rise,
  blurred"; a blurred verb has stolen the clip's job.

<!-- absorbs: environment.lighting.direction -->
- **Light direction** — where the light strikes from: top, side_left,
  side_right, side_raking, back, rim, under, ambient, or split.

<!-- absorbs: environment.lighting.quality -->
- **Light quality** — harsh, soft, diffused, dappled, volumetric, or
  flickering. Lighting is a character beat: match the scene's mood,
  never default to ambient-diffused-neutral.

<!-- absorbs: environment.lighting.color_temp -->
- **Color temperature** — warm_golden, cool_steel, neutral,
  fluorescent, firelight, moonlight, or the era's equivalent.

<!-- absorbs: environment.lighting.motivated_source -->
- **Motivated source** — NAME the source the light comes from: sun,
  window, practical, key light, firelight. The coverage lint requires
  a motivated light source in every IMAGE-START; unmotivated light
  fails the chunk.

<!-- absorbs: environment.atmosphere.weather -->
- **Weather** — the atmosphere state: clear, overcast, rain, snow,
  fog, or indeterminate — described as a held condition, not weather
  in motion.

<!-- absorbs: environment.materials_present -->
- **Materials** — the concrete era-true materials visible in frame;
  era-specific over generic (lacquered cypress, not "wood"; hammered
  bronze, not "metal").

<!-- absorbs: environment.foreground_objects -->
- **Foreground** — what sits between lens and subject. A frame with
  foreground reads three-dimensional; shoot through doorways, over
  shoulders, past objects when the staging offers them.

<!-- absorbs: environment.midground_detail -->
- **Midground** — the subject plane's supporting detail.

<!-- absorbs: environment.background_depth -->
- **Background depth** — how the space recedes behind the subject.

<!-- absorbs: background.visible_description -->
- **Locked view** — what is seen behind the staged action, restated
  FROM the Camera-facing location view (LOCKED) block: describe what
  that directional view actually shows. Never invent a different
  wall, vista, or orientation.

<!-- absorbs: background.background_action -->
- **Frozen background life** — the background life caught still: the
  vendor frozen mid-transaction, steam hanging over the pot — visible
  instants, stated without motion verbs.

<!-- absorbs: background.depth_layers -->
- **Layer order** — the foreground/midground/background relation in
  one line.

<!-- absorbs: directing.background_life -->
- **Ambient population** — who and what populates the background.
  True crowds live here (and only here) — never as cast ids.

<!-- absorbs: cast.emotion -->
- **Expression per cast** — the visible emotional state on each cast
  id, as what a viewer sees on face and body at this instant.

<!-- absorbs: cast.action -->
- **Held action per cast** — what each cast id is doing, frozen: the
  hands on the letter, the weight over the left foot. State, not
  motion.

<!-- absorbs: prop.condition_or_action -->
- **Prop state** — each visible prop's condition as a visible state
  phrase (lit, cracked, tea steaming in the cup), per prop id. This
  line merges the legacy `condition` + `condition_or_action` pair —
  one state statement covers both.

## Coverage lint

At the barrier: IMAGE-START must name a **motivated light source** and
contain **zero motion verbs** (text inside `[sens ...]` tags is exempt
— counterfactuals legitimately name motion).
