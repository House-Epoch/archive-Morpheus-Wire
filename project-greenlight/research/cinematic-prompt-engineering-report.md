# Cinematic Prompt Engineering Research Report

**Date:** 2026-03-13
**Sources:** 25+ web pages across Higgsfield, Midjourney, Stable Diffusion, Flux, Runway, and professional filmmaking communities.

---

## 1. Higgsfield AI

### Three-Layer Prompt Architecture

Higgsfield operates on a separation-of-concerns model with three distinct prompt layers:

1. **Image/Keyframe Layer** -- Controls framing, lighting, lens, and environment
2. **Identity Layer** -- Manages face, age, costume, and character traits
3. **Video Layer** -- Directs motion, acting, and camera movement

The critical rule: **"You only get stable video when framing, character, and motion live in separate instructions."** Mixing jobs (e.g., adding camera moves to identity edits) causes visual drift.

### Prompt Structure for Keyframes

Build keyframes using these fields:
- Shot type and subject
- Camera framing and angle
- Lighting type and behavior
- Environment and background
- Lens or film look
- Mood and tone

### Video Prompt Template

Structure motion prompts as:
- Opening action (dynamic verb)
- Camera position and movement
- Environmental interaction
- Camera effects
- End mood

### Popcorn + Recast Workflow

The production chain for coherent storytelling:
1. **Image Generation** (Higgsfield Popcorn) -- establishes tone and composition
2. **Character/Style Modification** (Seedream) -- refines identity and appearance
3. **Motion/Animation** (Veo 3.1, Seedance, Sora 2) -- adds performance and dynamics
4. **Character Replacement** (Recast) -- maintains lighting and framing while swapping subjects

### 40+ Camera Movements Available

Dolly (in, out, left, right, zoom), Crane (up, down, over head), Specialty (360 orbit, bullet time, FPV drone, Dutch angle), Dynamic (crash zoom, whip pan, handheld, snorricam).

### Visual Style Presets

- **VHS**: Grainy, 80s/90s home video aesthetic
- **Super 8MM**: Warm, nostalgic film stock look
- **Cinematic**: Professional, high-resolution polish
- **Anamorphic**: Wide format with lens flares
- **Abstract**: Surreal, unconventional imagery

### Example Prompt

> "A desperate thief darts through a rain-soaked alley, the camera positioned low and directly behind him, following every frantic stride."

### Nano Banana Pro: Advanced Techniques

Five essential variables: **Subject, Composition, Action, Location, Style**.

Advanced features:
- **Spatial anchors**: Use numerical aspect ratios (16:9, 2:3) to establish rigid canvas boundaries
- **Negative constraints**: Prohibit geometric distortion in technical imagery
- **Physics-based prompting**: Simulate physical photography through lens focal length, aperture, and shutter speed parameters
- **Reference image weighting**: Assign specific weight values to control influence retention
- **Command-line syntax**: Remove conversational filler for maximum focus

**Sources:**
- [Prompt Guide to Cinematic AI Videos with Higgsfield Popcorn & Recast](https://higgsfield.ai/blog/Prompt-Guide-to-Cinematic-AI-Videos)
- [Higgsfield AI Prompt Format Guide](https://blog.segmind.com/higgsfield-ai-prompt-guide-video-creation/)
- [Nano Banana Pro Prompt Guide](https://higgsfield.ai/nano-banana-pro-prompt-guide)
- [Ultimate Higgsfield AI Guide](https://filmart.ai/higgsfield-ai-guide-higgsfield-ai-prompts/)

---

## 2. Diffusion Model Techniques (SD, Flux, Midjourney)

### Stable Diffusion

**Keyword Priority Rule**: SD gives more weight to words that appear earlier in the prompt. Structure as a priority list: main subject first, then style/composition, then lighting/perspective/detail.

**Model Differences**:
- SDXL prefers natural language prompts (full sentences)
- SD 1.5 responds better to compressed, keyword-driven prompts (tags and bullet points)

**Prompt Weighting**: Use `( )` and `[ ]` to control keyword importance -- `(keyword:1.3)` increases emphasis, `[keyword]` reduces it.

**Prompt Structure Formula**: `Subject -> Environment -> Lighting style -> Quality descriptors`

**Cinematic Lighting Keywords**:
| Technique | Keywords | Effect |
|-----------|----------|--------|
| Low-key | `deep shadows, chiaroscuro, moody atmosphere` | Detective noir, thriller |
| Rim lighting | `rim lighting, volumetric fog, soft backlight` | Mystical subject separation |
| Golden hour | `warm sunlight, soft shadows, glowing sky, dreamy` | Romantic, warm scenes |
| Rembrandt | `triangle of light on cheek, rich textures` | Classical portrait elegance |
| High-key | `soft diffused light, bright background` | Commercial, clean |

### Flux (FLUX.1 and FLUX.2)

**Natural Language First**: FLUX excels with instructions written as if communicating with a human. No prompt weight syntax (`++`) is supported -- instead use phrases like "with emphasis on" or "with a focus on."

**Four-Pillar Structure**:
1. **Subject**: Core entity
2. **Action**: Pose or state
3. **Style**: Artistic or photographic aesthetic
4. **Context**: Environment, lighting, mood, composition

**Subject-First Hierarchy**: The model weights earlier information more heavily. Lead with your primary subject.

**Layered Composition**: Organize spatial descriptions hierarchically:
> "In the foreground, [object]. Behind it, [scene]. In the background, [setting]."

**HEX Color Codes**: FLUX.2 interprets HEX values directly for brand consistency:
> "Product photography of running shoe, primary color #FF6B35, secondary accents #004E89"

**JSON Structured Prompting** (FLUX.2):
```json
{
  "scene": "Modern minimalist kitchen",
  "subjects": [{
    "type": "ceramic coffee mug",
    "description": "matte black finish, gold interior, steam rising",
    "position": "foreground"
  }],
  "style": "lifestyle photography",
  "color_palette": ["black", "gold", "white"],
  "lighting": "soft morning sunlight from left",
  "mood": "calm and sophisticated",
  "camera": {
    "angle": "slightly low",
    "lens": "50mm",
    "f-number": "f/2.8"
  }
}
```

**Three-Pass Iterative Refinement**:
1. Foundation Pass: Basic prompt with core requirements
2. Refinement Pass: Add style, lighting, mood
3. Polish Pass: Fine-tune with Flux 2 Pro for production quality

**Common Mistakes**:
- "White background" causes fuzzy outputs in FLUX.1 [dev] -- simply omit it
- Contradictory descriptors confuse the model ("bright sunny day with moody dramatic shadows")
- Burying primary requirements at the prompt's end

### Midjourney V6/V7

**Core Template**:
> `cinematic still of [subject] in/on/by/within/around [background and environment] film style of [cinematic film] [Parameters]`

**The FRAME Method**:
- **F**ocus and Shot: Main character/object, their action, angle, shot type
- **R**esolution: Camera type and lens to mimic film quality
- **A**mbience: Scene location and time
- **M**ood/Palette: Overall mood and color scheme
- **E**xtras: Additional stylistic parameters

**V6 vs V7 Differences**:
- V6 responds well to natural language; no longer needs "word salad" keyword style
- V7 weights early tokens heavily -- lead with what you want to see
- V7 prefers short, high-signal phrases with reference images

**Key Parameters**:
- Aspect ratio `--ar 2:1` for wide cinematic shots
- Character reference `--oref <image>` with `--ow 200-300` for consistency
- Style weight and chaos for variation control

**Sources:**
- [Stable Diffusion Art Prompt Guide](https://stable-diffusion-art.com/prompt-guide/)
- [Stable Diffusion Lighting Guide 2026](https://filmora.wondershare.com/ai-prompt/stable-diffusion-lighting-prompts.html)
- [FLUX.1 Prompt Guide (getimg.ai)](https://getimg.ai/blog/flux-1-prompt-guide-pro-tips-and-common-mistakes-to-avoid)
- [Flux 2 Prompt Guide (fal.ai)](https://fal.ai/learn/devs/flux-2-prompt-guide)
- [Cinematic Images Using Midjourney V6](https://midjourneyv6.org/cinematic-images-using-midjourney-v6/)
- [Midjourney Prompts Guide 2026](https://printify.com/blog/midjourney-prompts/)

---

## 3. Video Generation Prompts (Runway, Sora, Kling, Veo)

### Runway Gen-3 Alpha

**Prompt Structure**: `[camera movement]: [establishing scene]. [additional details].`

**Key Principles**:
- Visual detail over conversational language -- Gen-3 thrives on visual detail
- **No negative prompts** -- including them may cause the opposite to happen
- Reinforce key ideas by mentioning them in different sections (e.g., mention important colors in both subject and background descriptions)
- Ensure all prompt elements are cohesive within the scene context

**Camera Movement Keywords**: `zoom`, `pan`, `FPV`, `wide-angle`, `tracking`, `dolly`, `crane`

### Sora 2 (Temporal Coherence)

**"Shot Stacks" Strategy**: Break long sequences into temporal beats (entry/reaction/exit).

Example: "Maintain fluid dynamics of the silk saree as the character turns; lock seed for wardrobe consistency"

Best for character identity consistency across extended sequences.

### Google Veo 3 (Camera Arcs & Audio Sync)

**Template**: `[Camera Arc] + [Subject Blocking] + [Audio Cue]`

Example: "Camera arcs 180-degrees around a Lucknow artisan; footsteps on stone floor synced to visual beat; 2.39:1 aspect ratio"

Supports JSON-formatted precision control for commercial projects.

### Kling 2.5/2.6 (Physical Action & Micro-Expression)

**Avatar Direction**: "Presenter maintains confident gaze; subtle brow knit at 4-second mark to emphasize problem; relax shoulders and deliver warm cheek-raise smile during solution reveal"

Superior for athletic movement, physical action with anatomical consistency, and micro-expression control.

### The Universal Six-Layer Framework

Works across all video models:
1. **Subject and Action** -- Define focus, movement, emotional energy
2. **Shot Type and Framing** -- Wide, medium, close-up with specific angles
3. **Camera Movement** -- Static, tracking, panning, dolly
4. **Lighting and Atmosphere** -- Cinematography terms (golden hour, blue hour)
5. **Technical Specs** -- Lens types (35mm, 50mm, 85mm) and film aesthetics
6. **Duration and Pacing** -- 3-10 second scenes with slow motion or time-lapse

### The 5-10-1 Cost Rule

Generate 5 variations on budget models, refine 10 iterations, then 1 premium render -- reduces experimentation costs significantly.

**Sources:**
- [Gen-3 Alpha Prompting Guide (Runway)](https://help.runwayml.com/hc/en-us/articles/30586818553107-Gen-3-Alpha-Prompting-Guide)
- [Master Cinematic AI Video Prompts 2026](https://www.truefan.ai/blogs/cinematic-ai-video-prompts-2026)
- [Complete Guide to AI Video Prompt Engineering (Venice.ai)](https://venice.ai/blog/the-complete-guide-to-ai-video-prompt-engineering)
- [Runway Gen-3 Prompting Guide (FilmArt)](https://filmart.ai/runway-gen-3-prompting/)

---

## 4. Camera & Lighting Terminology That Works

### Shot Types by Distance

| Shot | Prompt Keywords | Cinematic Effect |
|------|----------------|-----------------|
| Extreme Wide (ELS) | `vast landscape, establishing shot, panoramic view` | Scale, atmosphere |
| Long Shot (LS) | `full body in environment` | Character + context |
| Full Shot (FS) | `head-to-toe framing` | Character design, outfit |
| Medium Long (MLS) | `knees-up framing` | Body language + face |
| Cowboy Shot | `mid-thigh up` | Action-ready, western genre |
| Medium Shot (MS) | `waist-up portrait` | Business, dialogue |
| Medium Close-Up (MCU) | `chest-up portrait, emotional expression` | Facial detail + body |
| Close-Up (CU) | `face and neck detail` | Emotional emphasis |
| Extreme Close-Up (ECU) | `macro detail` | Dramatic intensity |

### Camera Angles

| Angle | Prompt Keywords | Psychological Effect |
|-------|----------------|---------------------|
| Eye Level | `eye-level shot, direct engagement` | Neutral, relatable |
| Low Angle | `upward 30 degrees, heroic framing` | Power, authority, dominance |
| High Angle | `45-degree downward angle` | Vulnerability, inferiority |
| Dutch Angle | `15-degree rotation, psychological unease` | Tension, discomfort |
| Bird's-Eye | `overhead view, 90-degree down angle` | Patterns, spatial layout |
| Ground Level | `6-inch height, upward angle` | Monumentality |
| Over-the-Shoulder | `OTS framing` | Dialogue, intimacy |

### Combining Shot + Angle

The most effective prompts combine both shot type and angle simultaneously:
- `low angle medium close-up` -- conveys dominance with facial detail
- `high angle wide establishing shot` -- vulnerability in grand setting
- `Dutch angle extreme close-up` -- psychological tension on specific feature
- `eye-level cowboy shot` -- neutral action-ready stance

### Lighting Terminology

| Term | Prompt Keywords | Effect |
|------|----------------|-------|
| Three-Point | `key light, fill light, rim light` | Standard professional setup |
| Rembrandt | `triangle of light on cheek, side lighting` | Classic portrait drama |
| Chiaroscuro | `strong contrast, deep shadows, selective illumination` | Renaissance drama |
| Rim/Edge | `backlit silhouette, rim lighting, edge glow` | Subject separation |
| Volumetric | `volumetric fog, god rays, light shafts, dust motes` | Atmospheric depth |
| Golden Hour | `warm sunset light, long shadows, amber tones` | Romance, nostalgia |
| Blue Hour | `cool twilight, soft blue ambient, pre-dawn` | Mystery, tranquility |
| Neon/Practical | `neon glow, practical lights, sodium vapor` | Urban, cyberpunk |
| Low-Key | `minimal fill, deep blacks, dramatic contrast` | Noir, thriller |
| High-Key | `bright, even lighting, soft shadows, clean` | Commercial, cheerful |

### Color Temperature

- **3200K** (tungsten/warm) -- indoor warmth, intimate scenes
- **5600K** (daylight) -- neutral, outdoor natural light
- Specifying exact Kelvin values produces more precise results in advanced models

### Lens Focal Lengths

| Range | Character | Best For |
|-------|-----------|----------|
| 14-24mm | Wide, dramatic distortion | Landscapes, architecture, establishing shots |
| 35mm | Slightly wide, natural | Street photography, environmental portraits |
| 50mm | Human eye equivalent | Natural perspective, versatile |
| 70-85mm | Portrait compression | Flattering portraits, medium close-ups |
| 100mm+ | Telephoto compression | Distant subjects, background compression |

### Depth of Field

- `f/1.4 - f/2.8` -- Shallow, blurred background (subject isolation, cinematic)
- `f/4 - f/5.6` -- Moderate (balanced)
- `f/8 - f/16` -- Deep focus (everything sharp, landscape)

**Sources:**
- [Camera Angles & Shot Types for AI Generation (MimicPC)](https://www.mimicpc.com/learn/master-guide-to-camera-angles-and-shot-types-for-AI-image-and-video-generation)
- [Camera Angle Position Prompts (ColorBliss)](https://colorbliss.com/blog/ai-image-generator-camera-position-prompts)
- [AI Filmmaking Prompts and Tokens (MetricsMule)](https://metricsmule.com/ai/ai-filmmaking-prompts/)

---

## 5. Character Consistency Techniques

### Reference-Based Approaches

The dominant method in 2025-2026 is **reference image anchoring**: upload a character portrait, sketch, or render, then pair it with a prompt that says "look like this, but do this." The image acts as a visual anchor while the prompt guides pose, style, and narrative.

### Detailed Prompt Template Method

Create a reusable character description that includes:
- **Signature features**: Distinctive traits (scar, tattoo, hairstyle)
- **Physical attributes**: Height, build, skin tone, eye color, hair color/style
- **Clothing/Style**: Consistent wardrobe elements
- **Facial structure**: Bone structure, expression tendencies

Consistently reinforce the same visual anchors in every generation.

### Platform-Specific Tools

- **Midjourney**: `--oref <image>` with `--ow 200-300` for character reference consistency
- **Leonardo AI**: Character Reference feature with uploaded reference images
- **Ideogram**: Character feature for maintaining identity
- **getimg.ai Elements**: Upload images, name the character, reuse via `@ElementName`
- **Flux/SD**: IP-Adapter, ControlNet, and reference image conditioning

### Continuity Lock Sheet

For multi-shot productions, maintain a document specifying:
- Time of day
- Weather conditions
- Wardrobe constants (fabric, color, texture)
- Props and accessories
- Exact descriptor tokens to reuse across all shots

### Best Practices

- Generate establishing wide shots first, then tighter compositions
- Keep character descriptions consistent across prompts -- do not paraphrase
- Adjust clothing for environment but maintain signature elements
- Do not contradict the reference image (e.g., don't say "ponytail" if the reference has a braid)
- Lock seeds for consistency across an image series
- Use identical descriptor tokens across all shots in a sequence

**Sources:**
- [Character Consistency with Leonardo AI](https://leonardo.ai/news/character-consistency-with-leonardo-character-reference-6-examples/)
- [How to Design Consistent AI Characters (Medium)](https://medium.com/design-bootcamp/how-to-design-consistent-ai-characters-with-prompts-diffusion-reference-control-2025-a1bf1757655d)
- [Character Consistency in AI (Lovart)](https://www.lovart.ai/blog/ai-character-consistency)

---

## 6. Negative Prompting for Cinematic Quality

### Core Philosophy: Surgical Over Broad

The professional approach is **single-issue targeting** rather than long exclusion lists. There is a 94% human preference correlation for videos where specific artifacts are targeted rather than generic "bad quality" terms.

### The Iterative Negative Prompt Framework

1. **Baseline render** with positive prompt only
2. **Identify one dominant unwanted trait** (the "viral" artifact)
3. **Apply surgical negative correction** targeting only that trait
4. **Refine positive motion descriptors** if the negative dampens desired motion
5. **Reroll 2-3 variations** to find optimal balance

### Specific Negative Prompts by Issue

**Oversaturation:**
```
-v oversaturated, neon, high contrast
```

**Plastic/Artificial Textures:**
```
-v plastic, shiny, artificial reflections
```

**Motion Artifacts (Video):**
```
-v jitter, morphing, distortion, warping, flicker, stutter, shaky camera, erratic motion, temporal artifacts, frame blending
```

**Background Issues:**
```
-v background warping
```

**Lighting Continuity (Image-to-Video):**
```
-v bright, sun-drenched, vibrant
```
(Use when anchoring to moody references)

### Common Negative Prompts for Cinematic Stills

```
blurry, low resolution, oversaturated, cartoon, anime, illustration, painting, watermark, text, logo, extra fingers, deformed hands, bad anatomy, disfigured, poorly drawn face, mutation, extra limbs
```

### Key Rules

- **Never contradict your positive prompt** -- requesting slow camera movement while negating motion entirely causes outputs to cancel each other out
- **Avoid broad vague negatives** like "bad quality" which can confuse the AI
- **Leave room for creativity** -- too many negative prompts over-restrict the AI and make visuals stiff
- **Video needs more negatives than images** -- the model invents motion if not constrained
- **Platform awareness**: Runway Gen-3 does NOT support negative prompts (including them may cause the opposite)

**Sources:**
- [Negative Prompts: Cinematic AI Video (Hailuo)](https://hailuoai.video/pages/knowledge/negative-prompts-cinematic-ai-video)
- [How to Use Negative Prompts (Stable Diffusion Art)](https://stable-diffusion-art.com/how-to-use-negative-prompts/)
- [Negative Prompts Guide (LTX Studio)](https://ltx.studio/blog/negative-prompts)

---

## 7. Professional Workflow Patterns

### The 8-Point Shot Grammar Scaffold

A structured approach for professional-grade outputs across all platforms:

1. **Subject and Action** -- Who and physics-based behavior
2. **Emotional Energy** -- Target performance (micro-expressions)
3. **Camera Optics** -- Lens type, depth of field, focus racks
4. **Motion** -- Camera moves and subject blocking
5. **Lighting Physics** -- Key, fill, rim lights; color temperature; volumetrics
6. **Style & Color Science** -- Film stock references or LUT choices
7. **Audio Targets** -- Ambient bed, foley cues, on-beat transitions (video)
8. **Continuity Constraints** -- Wardrobe, props, time-of-day tokens

### Multi-Agent Production Pipeline

Professional workflows now use agent-based orchestration:
- **Planner Agent**: Script generation for target audience
- **Director Agent**: Script-to-shot-list conversion with lens/motion specs
- **QA Agent**: Physics validation and brand compliance checks

### Prompt Chaining Workflow

1. Define a "Continuity Lock Sheet" (time, weather, wardrobe constants)
2. Chain shots sequentially: Shot A output informs Shot B parameters
3. Use identical descriptor tokens across all shots
4. Lock seeds where consistency is required

### Model Selection Strategy

| Model | Best For |
|-------|----------|
| Sora 2 | Character identity consistency, temporal coherence |
| Veo 3 | Camera arcs, audio sync, JSON precision control |
| Kling 2.5/2.6 | Athletic movement, micro-expressions, physical action |
| WAN 2.5 | Cost-efficient, superior lip-sync for dialogue |
| Runway Gen-4 | Reference-led continuity, brand aesthetics |
| Flux 2 Pro | High-fidelity stills, text integration, structured prompts |
| Midjourney V7 | Short high-signal phrases, reference images, style |

### Professional Film Terminology That Triggers Quality

Terms that leverage training data from actual film productions:
- `shot on 35mm film` / `shot on ARRI Alexa`
- `anamorphic lens flare`
- `shallow depth of field`
- `color graded` / `film grain`
- `Roger Deakins cinematography`
- `Denis Villeneuve style`
- `Kodak Portra 400 film stock`
- `desaturated warm tones`

### Micro-Imperfections for Realism

Add these for naturalism and to avoid the "AI look":
- `subtle film grain`
- `lens flare`
- `dust particles`
- `chromatic aberration`
- `light film noise`
- `flyaway hair`
- `skin texture detail`

**Sources:**
- [Cinematic AI Video Prompts 2026 Expert Playbook](https://www.truefan.ai/blogs/cinematic-ai-video-prompts-2026)
- [AI Filmmaking Prompts (MetricsMule)](https://metricsmule.com/ai/ai-filmmaking-prompts/)
- [Complete Guide to AI Video Prompt Engineering (Venice.ai)](https://venice.ai/blog/the-complete-guide-to-ai-video-prompt-engineering)

---

## 8. Synthesized Best Practices

### Universal Principles (All Models)

1. **Lead with the subject** -- Every model weights early tokens more heavily. Put what matters most first.

2. **Be specific, not vague** -- "Medium tracking shot, 35mm lens, golden hour" beats "cinematic lighting, beautiful scene" every time.

3. **Use real cinematography terminology** -- Models are trained on film data and understand professional terms better than casual descriptions.

4. **Separate concerns** -- Keep identity, framing, and motion in distinct prompt sections (especially for video).

5. **Specify lens and aperture** -- "Shot on 85mm at f/2.0" produces markedly different results than "Shot on 24mm at f/11."

6. **Include emotional direction** -- Describe internal states and micro-expressions, not just physical actions.

7. **Add micro-imperfections** -- Film grain, dust, chromatic aberration, and skin texture prevent the uncanny "AI look."

8. **Iterate systematically** -- Use the three-pass approach: foundation, refinement, polish.

9. **Maintain continuity tokens** -- Reuse exact descriptor strings across shots in a sequence.

10. **Negative prompts are surgical, not shotguns** -- Target one specific artifact per iteration.

### Prompt Architecture Template

```
[SUBJECT]: [Specific description with physical details]
[ACTION]: [What they're doing, emotional state, micro-expressions]
[SETTING]: [Location, time of day, atmospheric details]
[CAMERA]: [Shot type + angle, lens focal length, aperture]
[LIGHTING]: [Key light type, color temperature, atmospheric effects]
[STYLE]: [Film stock reference, color grading, genre]
[MOOD]: [Emotional tone, sensory details beyond visual]
```

### Model-Specific Optimization

| Model Family | Prompt Style | Key Differentiator |
|-------------|-------------|-------------------|
| Stable Diffusion | Keyword-weighted, comma-separated | `( )` weighting syntax |
| FLUX | Natural language, layered composition | HEX colors, JSON structure |
| Midjourney | Short, high-signal phrases | Film style references, parameters |
| Runway Gen-3 | Visual detail, no negatives | Reinforce key ideas in multiple sections |
| Sora 2 | Temporal beat structure | Shot stacks, seed locking |
| Higgsfield | Three-layer separation | Separate identity/framing/motion prompts |

---

## 9. Example Professional Prompts

### Example 1: Cinematic Portrait (Stable Diffusion / Flux)

> A weathered detective in a dimly lit office, 1940s noir aesthetic. Close-up portrait, shot on 85mm lens at f/1.8. Rembrandt lighting with a single desk lamp casting a triangle of light across his scarred left cheek. Smoke curls from a cigarette, volumetric haze catching the light. Desaturated warm tones, Kodak Tri-X 400 film grain, shallow depth of field. Expression of quiet determination, jaw clenched, eyes narrowed with suspicion.

### Example 2: Action Sequence (Runway / Sora 2)

> Medium tracking shot: A woman in a flowing red dress sprints through monsoon-soaked Mumbai streets at blue hour. 35mm anamorphic lens with shallow depth of field. Slow dolly-in with slight parallax following her from the right side. Sodium-vapor rim lighting from street lamps, soft key at 5600K. Water splashes with each footstep, neon shop signs reflecting in wet asphalt. Documentary realism style. Her expression shifts from determination to relief as she spots the doorway.

### Example 3: Establishing Shot (Midjourney V6)

> cinematic still of an abandoned cathedral within a fog-filled valley at dawn, film style of The Revenant --ar 21:9

### Example 4: Product/Commercial (Flux 2 JSON)

```json
{
  "scene": "Luxury watch on dark marble surface",
  "subjects": [{
    "type": "mechanical chronograph",
    "description": "rose gold case, midnight blue dial, visible movement through caseback",
    "position": "center, slightly angled"
  }],
  "style": "editorial product photography",
  "color_palette": ["#B76E79", "#191970", "#1a1a1a"],
  "lighting": "single hard light from upper left, subtle rim light from behind",
  "mood": "sophisticated, aspirational",
  "camera": {
    "angle": "slightly elevated, 15 degrees",
    "lens": "100mm macro",
    "f-number": "f/4"
  }
}
```

### Example 5: Horror Scene (Higgsfield Video)

> A woman sits behind the steering wheel, camera positioned through the windshield. Warm afternoon light filters through dusty glass, 75mm lens with shallow depth of field. She drives calmly for the first two seconds, humming. Suddenly, a figure appears in the road. Her eyes widen, color drains from her face, lips trembling. She jerks the steering wheel violently. Camera captures every trembling detail. Muted color tones shift from warm to cold and haunting. 35mm film grain, handheld realism with subtle shake.

### Example 6: Micro-Expression Direction (Kling 2.6)

> Presenter maintains confident gaze at camera, medium close-up framing. Subtle brow knit at 4-second mark to emphasize the problem statement. Shoulders relax at 7-second mark as the solution is introduced, delivering a warm cheek-raise smile. Soft key light at 5600K from upper right, gentle fill from left. Clean studio background with subtle depth.

### Example 7: Character Consistency Template (Multi-Shot)

> CONTINUITY LOCK: Female protagonist, age 28, East Asian, shoulder-length black hair with subtle auburn highlights, angular jawline, dark brown eyes, wearing a faded olive military jacket over white tee, silver pendant necklace, small scar above right eyebrow.
>
> SHOT 3: Medium close-up, eye level. She leans against a rain-streaked window, looking out. Expression of quiet longing, lips slightly parted. Natural overcast light from window, cool blue ambient fill. Shot on 50mm at f/2.0. Muted teal and grey color palette. Subtle film grain.

### Example 8: Landscape/Environment (Stable Diffusion XL)

> Vast ancient forest at golden hour, extreme wide establishing shot. Towering redwood trees with shafts of warm amber light cutting through volumetric mist. A narrow dirt path winds into the distance. Foreground: ferns and moss-covered fallen log. Middle ground: cathedral-like tree canopy. Background: mountain peaks catching last light. Shot on 24mm wide-angle lens at f/11 for deep focus. National Geographic style, rich earth tones, 8K resolution, photorealistic.

### Example 9: Sci-Fi Cinematic (Midjourney V7)

> Lone astronaut standing on the edge of a crystalline alien cliff, overlooking a bioluminescent ocean under twin moons. Low angle shot, 35mm anamorphic lens. Cyan and magenta rim lighting from the alien flora. Volumetric atmosphere with floating luminous particles. Denis Villeneuve cinematography, desaturated cool tones with selective warm highlights on the visor reflection. --ar 21:9 --style raw

### Example 10: The "Dabbawala" Full-Stack Prompt (Multi-Layer)

> A Mumbai Dabbawala cycles through monsoon-soaked lanes at blue hour; 35mm anamorphic lens with shallow DoF; slow dolly-in with slight parallax; sodium-vapor rim lighting + soft key 5600K; documentary realism style, light drizzle foley with bicycle bell chime; wearing a white Gandhi topi and Nehru jacket.

---

## Appendix: Quick-Reference Cheat Sheet

### Words That Upgrade Any Prompt

**Quality**: `masterpiece, award-winning, professional, 8K, ultra-detailed, photorealistic`
**Film**: `cinematic, movie still, film grain, color graded, anamorphic`
**Lighting**: `volumetric, rim lighting, golden hour, chiaroscuro, backlit`
**Texture**: `skin pores, fabric weave, dust particles, lens flare, bokeh`
**Mood**: `atmospheric, moody, ethereal, dramatic, intimate`

### Words to Avoid (Generic/Counterproductive)

- `beautiful` (too vague, adds nothing)
- `good quality` (no visual information)
- `realistic` (use specific camera/lens specs instead)
- `cinematic` alone (pair with specific techniques)
- `HD` or `4K` alone (specify resolution context)

### Aspect Ratios for Cinematic Work

| Ratio | Use Case |
|-------|----------|
| 16:9 | Standard widescreen, most video content |
| 21:9 / 2.39:1 | Ultra-wide cinematic, epic scope |
| 2:1 | Wide cinematic with balanced framing |
| 4:5 | Cinematic portraits (surprisingly effective) |
| 1:1 | Social media, symmetrical compositions |
| 9:16 | Vertical video, mobile-first content |
