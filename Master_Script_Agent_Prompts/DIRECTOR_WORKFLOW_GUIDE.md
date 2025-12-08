# PROMETHEUS DIRECTOR: Practical Workflow Guide
## Using the Refinement Pipeline in Production

---

## Quick Start (5 Minutes)

### 1. Prepare Beat_Up.md
Ensure your Beat_Up.md has:
- Scene headers: `## Scene 1: Location`
- Shot numbers: `### 1.1`, `### 1.2`, etc.
- Tags: `[CHAR_NAME]`, `[LOC_PLACE]`, `[PROP_ITEM]`
- Shot types: "wide establishing", "medium close-up", "tracking shot", etc.

### 2. Run Refinement Engine
```bash
python scripts/director_refinement_engine.py <project_name>
```

### 3. Review Registry Report
Check generated `REGISTRY_REPORT.md`:
- All characters listed with first appearance
- All locations/environments identified
- All props catalogued
- Conflicts flagged

### 4. Generate Prompts
Use the scaffolds in `DIRECTOR_REFINEMENT_GUIDE.md` to expand each beat into a full prompt.

---

## Detailed Workflow (30 Minutes)

### Phase 1: Registry Normalization (5 min)

**Input:** Beat_Up.md  
**Output:** Registry document

```
CHARACTERS:
- [CHAR_ALICE] – First appears shot 1.1
- [CHAR_BOB] – First appears shot 2.1

LOCATIONS:
- [LOC_KITCHEN] – Scenes 1, 3
- [LOC_GARDEN] – Scene 2

PROPS:
- [PROP_COFFEE_MUG] – Used in scene 1
- [PROP_LETTER] – Key plot item, scenes 2-3
```

**Validation:**
- [ ] No duplicate tags
- [ ] All tags follow naming convention
- [ ] First appearance noted for each element

### Phase 2: Scene Spine Mapping (5 min)

**Input:** Beat_Up.md + Registry  
**Output:** Scene structure document

For each scene, identify:
1. **Genesis Frame** (first shot) - locks environment, lighting, actor registry
2. **Emotional Arc** - Establish → Build → Climax → Resolve
3. **Anchor Location** - primary [LOC_] tag for scene

Example:
```
SCENE 1: Kitchen
- Genesis Frame: 1.1 (wide establishing)
- Anchor Location: [LOC_KITCHEN]
- Emotional Arc: Establish routine → Build tension → Resolve with decision
- Mood: Domestic, slightly anxious
```

### Phase 3: Shot Expansion (15 min)

**Input:** Beat_Up.md + Scene Spines  
**Output:** Full prompts per beat

For each beat, use appropriate scaffold:

**Establishing Shot (1.1):**
```
1.1 – Wide establishing, static camera, 35mm lens
[LOC_KITCHEN] | Morning light, soft shadows, warm color temperature
Characters: [CHAR_ALICE] in pajamas, standing at counter, contemplative
Action: Pouring coffee into [PROP_COFFEE_MUG]; Props: Coffee maker, newspaper
Composition: Rule of thirds, kitchen window as background, depth through foreground counter
Palette/Mood: Warm golds and creams, peaceful but slightly melancholic
Style: Naturalistic, soft focus background, Aspect Ratio: 2.39:1
```

**Dialogue Shot (1.2):**
```
1.2 – Medium close-up, eye-level, slight push-in
[LOC_KITCHEN] | Same morning light, key light from window, fill from walls
Character Focus: [CHAR_ALICE] – concerned expression, hands wrapped around mug
Secondary: [CHAR_BOB] entering frame left
Action: Alice looks up, recognition and worry cross her face
Composition: Alice center-frame, Bob entering from left, window light on her face
Palette/Mood: Shift to cooler tones as tension rises
Style: Naturalistic, Aspect Ratio: 2.39:1
```

### Phase 4: Continuity Enforcement (3 min)

**Validation Checklist:**
- [ ] Every shot has exactly ONE [LOC_] or [ENV_] tag
- [ ] All characters present are tagged
- [ ] All props mentioned are tagged
- [ ] Wardrobe consistent across scene
- [ ] Lighting motivation clear
- [ ] No unstated elements introduced

**Common Issues:**
- Missing location tags → Add [LOC_] to every shot
- Inconsistent character appearance → Restate full description
- Lighting jumps → Explain transition (time skip, light source change)

### Phase 5: Quality Pass (2 min)

**Self-Score Using Rubric:**

| Dimension | Points | Check |
|-----------|--------|-------|
| Shot clarity | 20 | Composition, lighting, framing clear? |
| Character consistency | 20 | Appearance, wardrobe, expression consistent? |
| Environment authenticity | 20 | Details, lighting motivation, atmosphere? |
| Emotional arc | 20 | Progression logical? Mood shifts justified? |
| Tag completeness | 20 | All [LOC_], [CHAR_], [PROP_] present? |

**Target:** ≥75/100 per shot

---

## Common Patterns

### Pattern A: Establishing → Dialogue → Action
```
1.1 Wide establishing [LOC_KITCHEN]
1.2 Medium close-up [CHAR_ALICE]
1.3 Over-the-shoulder [CHAR_BOB]
1.4 Wide action shot [LOC_KITCHEN]
```

### Pattern B: Parallel Action (Concurrent Shots)
```
2.1 [LOC_KITCHEN] – Alice reacts
2.1a [LOC_GARDEN] – Bob arrives (concurrent)
2.2 [LOC_KITCHEN] – Alice moves to door
```

### Pattern C: Detail/Insert Shots
```
3.1 Wide [LOC_OFFICE]
3.1a ECU [PROP_LETTER] – Close-up of text
3.2 Medium [CHAR_ALICE] – Reading letter
```

---

## Troubleshooting

**Problem:** Missing location tags  
**Solution:** Add [LOC_] or [ENV_] to every shot header

**Problem:** Character appearance inconsistent  
**Solution:** Restate full description in every shot (stateless principle)

**Problem:** Lighting jumps unexplained  
**Solution:** Add time-of-day or light source change explanation

**Problem:** Quality score < 75  
**Solution:** Add more specific details (colors, textures, expressions)

---

## Output Checklist

Before delivering prompts:
- [ ] All 5 pipeline steps completed
- [ ] Registry report generated
- [ ] Scene spines documented
- [ ] Every shot has full prompt
- [ ] Continuity validated
- [ ] Quality score ≥ 75/100
- [ ] All tags present and consistent
- [ ] Aspect ratios specified
- [ ] Emotional arc clear

---

**Next Step:** Feed prompts to image generation model or Prompt Configurator


