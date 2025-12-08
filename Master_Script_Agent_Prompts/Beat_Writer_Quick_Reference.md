# PROMETHEUS BEAT WRITER - Quick Reference

## Pipeline Position
```
STORY_DOCUMENT.md → [BEAT WRITER] → Beat_Up.md → [DIRECTOR] → Storyboard_Prompts.txt
```

---

## Shot Notation System

### Scene ID Format
```
{Sequence}.{Scene}{Letter}

Examples:
1.1a  →  Sequence 1, Scene 1, Shot A
1.1b  →  Sequence 1, Scene 1, Shot B  
2.3f  →  Sequence 2, Scene 3, Shot F
```

### Shot Types

| Code | Name | Purpose | Typical Size |
|------|------|---------|--------------|
| **KF** | KEYFRAME | Critical story moment, emotional peak, poster shot | MS-LS |
| **DLG** | DIALOGUE | Character speaking, delivery focus | MCU-MS |
| **RXN** | REACTION | Non-verbal response, processing | CU-MCU |
| **BRL** | BROLL | Establishing, atmosphere, transition | VLS-ELS |
| **INS** | INSERT | Object detail, hands, props | ECU-CU |
| **ACT** | ACTION | Movement, blocking change, physical activity | MLS-LS |

### Shot Sizes

| Code | Name | Frame Coverage |
|------|------|----------------|
| **ECU** | Extreme Close-Up | Eyes, specific detail |
| **CU** | Close-Up | Full face |
| **MCU** | Medium Close-Up | Head and shoulders |
| **MS** | Medium Shot | Waist up |
| **MLS** | Medium Long Shot | Knees up |
| **LS** | Long Shot | Full body |
| **VLS** | Very Long Shot | Small figure, big environment |
| **ELS** | Extreme Long Shot | Landscape dominant |

### Camera Movements

| Static | Pan/Tilt | Dolly/Track | Special |
|--------|----------|-------------|---------|
| STATIC | PAN_LEFT | DOLLY_IN | HANDHELD |
| | PAN_RIGHT | DOLLY_OUT | STEADICAM |
| | TILT_UP | TRACK_LEFT | CRANE_UP |
| | TILT_DOWN | TRACK_RIGHT | CRANE_DOWN |

---

## Shot Patterns

### Dialogue Exchange
```
1.1a  BRL   - Establish space
1.1b  DLG   - Speaker A delivers line
1.1c  RXN   - Speaker B reacts
1.1d  DLG   - Speaker B responds
1.1e  KF    - Emotional peak / decision
```

### Action Sequence
```
2.1a  BRL   - Establish geography
2.1b  ACT   - Action begins
2.1c  INS   - Detail of action
2.1d  RXN   - Character response
2.1e  KF    - Climactic moment
```

### Contemplative Scene
```
3.1a  BRL   - Environment + mood
3.1b  MS    - Character in space
3.1c  INS   - Meaningful object
3.1d  KF    - Internal decision visible
```

### Transition Scene
```
4.1a  BRL   - New location establish
4.1b  ACT   - Character entering
4.1c  RXN   - Taking in environment
```

---

## Output Format Template

```markdown
### {SCENE_ID}{LETTER} | {SHOT_TITLE}
**Type:** {CODE} - {FULL_NAME}
**Size:** {SHOT_SIZE}
**Camera:** {CAMERA_MOVEMENT}
**Duration:** {SECONDS}s

[LOC_{LOCATION_ID}]
[{CHARACTER_IDS}]

**Visual Description:**
{2-4 sentences: positions, expressions, lighting, composition, atmosphere}

**Audio/Dialogue:**
{Exact line if DLG, ambient description if other}

**Story Beat:**
{One sentence: narrative purpose}

**Transition:**
{CUT TO / DISSOLVE TO / MATCH CUT TO} - {next shot}

---
```

---

## Duration Guidelines

| Shot Type | Duration | Reason |
|-----------|----------|--------|
| KF | 3-5s | Let emotional moments breathe |
| DLG | Match dialogue | Speech determines length |
| RXN | 1-3s | Quick read, processing time |
| BRL | 3-8s | Establish mood, geography |
| INS | 1-2s | Punctuation, emphasis |
| ACT | 2-4s | Action needs space to read |

---

## Keyframe Rules

1. **Density**: 1-2 KF shots per scene maximum
2. **Purpose**: The image that would work as a movie poster for this scene
3. **Quality**: KF shots get the most detailed visual descriptions
4. **Impact**: Reserve for emotional peaks, revelations, decisions

---

## Tag Requirements

Every shot MUST include:
- `[LOC_{ID}]` - Location tag at start
- `[{CHARACTER}]` - Every visible character
- Preserve exact tags from source material

---

## Visual Variety Checklist

- [ ] No 3+ consecutive same shot sizes
- [ ] Mix static and moving camera
- [ ] Balance character focus with environment
- [ ] Use INS shots to break up dialogue
- [ ] Include at least one wide for geography

---

## CLI Usage

```bash
# Process all scenes
python beat_writer_v2.py my_project

# Process specific sequence
python beat_writer_v2.py my_project --sequence 2

# Dry run (no API calls)
python beat_writer_v2.py my_project --dry-run

# Show Director patch code
python beat_writer_v2.py my_project --show-patch
```

---

## Integration with Director

After Beat_Up.md is generated:

```bash
python prometheus_director.py my_project --input beat
```

The Director will:
1. Parse sub-shot notation (1.1a, 1.1b)
2. Extract shot type metadata
3. Weight quality scoring by shot type
4. Expand visual descriptions accordingly

---

## Quality Scoring (75/100 threshold)

| Dimension | Points | Check |
|-----------|--------|-------|
| Shot count | 25 | Meets scene needs |
| Keyframes | 15 | At least 1 per scene |
| Type variety | 15 | Multiple types used |
| Character tags | 15 | All preserved |
| Location tags | 10 | All preserved |
| Visual quality | 10 | 30+ words average |
| Format | 10 | All fields present |

---

## Common Patterns by Scene Type

### HIGH EMOTION (breakup, revelation, death)
- Lead with BRL to set atmosphere
- Build through DLG/RXN exchanges
- Climax on KF at emotional peak
- End with BRL showing aftermath

### HIGH ACTION (chase, fight, escape)
- Quick BRL for geography
- Rapid ACT/ACT/INS rhythm
- RXN for stakes/reaction
- KF at turning point

### DIALOGUE-HEAVY (negotiation, exposition)
- BRL establish
- DLG/RXN ping-pong
- INS for meaningful objects
- KF for decision moment
- BRL for resolution

### ATMOSPHERIC (mood, transition, montage)
- BRL dominant
- Occasional INS for texture
- Minimal dialogue
- One KF for theme image
