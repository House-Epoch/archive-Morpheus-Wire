# PROMETHEUS DIRECTOR: Refinement Guide
## Beat Writer → Image-Generation Prompt Transformation

**Purpose:** Transform Beat_Up.md into stateless, camera-ready image-generation prompts while preserving narrative intent and visual continuity.

---

## Core Principles

1. **Stateless Prompts** - Every shot reads as standalone input to image model
2. **Registry Discipline** - All characters, locations, props tagged consistently
3. **Narrative Preservation** - Beat Writer ordering and intent maintained
4. **Visual Completeness** - Every shot includes shot type, camera, lighting, composition, mood

---

## Methodology (5 Steps)

### Step 1: Normalize Registry
Extract all tags from Beat_Up.md:
- **Characters:** Name, appearance, wardrobe, distinguishing traits
- **Locations/Environments:** One per shot (MANDATORY)
- **Props:** Tied to characters or environment
- **Style References:** Medium, palette, mood, aspect ratio

**Output:** Quick registry document flagging conflicts/missing tags

### Step 2: Scene Spine Mapping
For each scene:
- Note start/end beats and scene mood
- Identify **Genesis Frame** (first shot) to lock environment, lighting, actor registry
- Map emotional progression: Establish → Build → Climax → Resolve

**Output:** Scene structure document with anchor locations

### Step 3: Shot Expansion Loop
For every beat, expand into full prompt including:
- Shot type + camera angle/movement
- Environment with [LOC_/ENV_] tag
- Time-of-day/lighting/weather
- Characters (appearance + wardrobe + posture + expression)
- Action moment (precise, visual)
- Props with [PROP_] tags
- Palette/mood/emotional tone
- Style tag + aspect ratio

**Output:** Full prompt per beat (use scaffold below)

### Step 4: Continuity Enforcement
Validate:
- [ ] Every shot has exactly ONE [LOC_/ENV_] tag
- [ ] All present characters/props are tagged
- [ ] No unstated elements introduced
- [ ] Emotional progression logical
- [ ] Wardrobe/injuries consistent across shots

**Output:** Continuity checklist per scene

### Step 5: Quality Pass
Self-score using Prometheus rubric:
- Shot clarity (composition, lighting, framing)
- Character consistency (appearance, wardrobe, expression)
- Environment authenticity (details, lighting motivation)
- Emotional arc alignment
- Tag completeness and accuracy

**Output:** Quality-scored prompts ready for image generation

---

## Core Prompt Scaffold

Use this template for every shot. Replace bracketed values with concrete descriptions.

```
[SHOT_NUMBER] – [shot type], [camera angle + movement], [lens/format]
[LOC_OR_ENV_TAG] | [time of day + weather + lighting sources/quality]
Characters: [CHAR_TAG – appearance + wardrobe + pose + expression]; [additional]
Action: [precise moment happening now]; Props: [PROP_TAGS tied to characters/environment]
Composition: [framing + depth cues + foreground/background]; Palette/Mood: [colors + tone]
Style: [medium + cinematic vibe], Aspect Ratio: [e.g., 2.39:1]
```

---

## Scene Construction Scaffolds

### A. Establishing / Genesis Frame
```
[SCENE_NUMBER].1 – wide establishing, static or slow push
[LOC_OR_ENV_TAG] | [time + weather]; Lighting: [primary light + motivation]
Characters: [list if present] anchored in space; Props/Anchors: [key set pieces]
Composition: [spatial overview + leading lines]; Palette/Mood: [scene baseline]
Style: [medium + look reference], Aspect Ratio: [format]
```

### B. Character Introduction / Dialogue
```
[SHOT_NUMBER] – medium or over-the-shoulder, eye-level or motivated angle
[LOC_OR_ENV_TAG]; Lighting: [key/fill/rim balance], Atmosphere: [haze/smoke/rain]
Character Focus: [CHAR_TAG – face/wardrobe/props]; Secondary: [CHAR_TAG]
Action: [gesture + emotional beat]; Composition: [framing + depth]
Palette/Mood: [shift from prior shot]; Style: [medium], Aspect Ratio: [format]
```

### C. Action / Reversal Beats
```
[SHOT_NUMBER] – dynamic tracking/handheld/dolly-in
[LOC_OR_ENV_TAG]; Lighting: [directional + practicals]; Atmosphere: [particles/debris]
Characters: [CHAR_TAGS with motion cues]; Props: [PROP_TAG tied to action]
Action: [freeze the peak moment]; Composition: [motion lines/foreground occluders]
Palette/Mood: [heightened tension]; Style: [medium], Aspect Ratio: [format]
```

### D. Detail / Insert / B-Roll
```
[SHOT_NUMBER] – ECU or macro
[LOC_OR_ENV_TAG]; Subject: [PROP_TAG or environmental detail]
Texture/Lighting: [surface + light behavior]; Purpose: [narrative function]
Palette/Mood: [accent color/feel]; Style: [medium], Aspect Ratio: [format]
```

---

## Director Agent Prompt Skeleton

Use when invoking the agent:

```
You are PROMETHEUS DIRECTOR. From Beat_Up.md and registries below, 
generate stateless image-generation prompts—one per beat number.

REQUIREMENTS:
- Keep Beat Writer ordering
- Each prompt: shot type, camera angle/movement, composition, 
  environment with [LOC_/ENV_] tag, time/lighting, characters 
  (full appearance + wardrobe + pose), action moment, props with 
  [PROP_] tags, palette/mood, style/medium, aspect ratio
- Repeat necessary facts; no references to other shots
- Avoid narration or dialogue text

REGISTRY:
- Characters: [list with full descriptions]
- Locations/Environments: [one per shot]
- Props: [with narrative function]
- Style guardrails: [aspect ratio, palette, medium, mood, banned content]
- References: [describe visuals to bind]
```

---

## Pre-Delivery Checklist

- [ ] Every shot has exactly one location/environment tag
- [ ] All characters/props present are tagged and fully described
- [ ] Lighting, palette, and camera choices are explicit
- [ ] Emotional trajectory matches Beat Writer sequencing
- [ ] No references between shots (stateless)
- [ ] Wardrobe/props consistent across scenes
- [ ] All [LOC_], [CHAR_], [PROP_] tags present and valid
- [ ] Aspect ratio specified for every shot
- [ ] Quality score ≥ 75/100 per Prometheus rubric

---

**Last Updated:** 2025-12-08  
**Status:** Ready for integration into Director workflow

