# Enhanced Evaluation Prompts v2
## Visibility-Aware Extraction + Narrative Grounding

---

## Isaac Prompt 1: Shot Type + Visibility Extraction

```
FRAME ANALYSIS — Visibility-Aware Extraction

Frame: {frame_id}
Scene: {scene_number} | Shot: {shot_number}
Position in scene: {position} of {total}

Previous frame summary (for motion tracking):
{previous_frame_summary_or_NONE_if_first}

═══════════════════════════════════════════════════════════════════════════════
STEP 1: SHOT TYPE CLASSIFICATION
═══════════════════════════════════════════════════════════════════════════════

Classify this shot:

□ EXTREME_CLOSE — Face fills most of frame, pores/details visible
□ CLOSE — Head and shoulders, face is primary focus  
□ MEDIUM — Waist up visible, can see upper body costume
□ WIDE — Full body or multiple people, environment prominent
□ ESTABLISHING — Wide shot focused on location/environment
□ INSERT — Close-up of object/detail (hands, prop, etc.)

Your classification: _______

What percentage of a standing person would be visible? ____%

═══════════════════════════════════════════════════════════════════════════════
STEP 2: CHARACTER DETECTION
═══════════════════════════════════════════════════════════════════════════════

How many people are visible in this frame? _______

For each person, provide:
- Position label: (e.g., LEFT, CENTER, RIGHT, or FOREGROUND_LEFT, etc.)
- Estimated screen coverage: ___% of frame
- Facing: (camera / away / profile_left / profile_right / three_quarter)
- Any occlusion: (what's blocking them, if anything)

═══════════════════════════════════════════════════════════════════════════════
STEP 3: PER-CHARACTER ATTRIBUTE EXTRACTION
═══════════════════════════════════════════════════════════════════════════════

For EACH character detected, extract attributes with VISIBILITY and CONFIDENCE.

CRITICAL RULES:
• If you CANNOT see an attribute, mark visibility: 0.0 and value: "NOT_VISIBLE"
• Do NOT guess at things you cannot see
• Visibility = "Is this physically in frame and unoccluded?"
• Confidence = "Given what I can see, how certain am I?"

SCALES:
Visibility: 0.0 (not in frame) → 0.3 (mostly hidden) → 0.7 (mostly visible) → 1.0 (fully clear)
Confidence: 0.0 (pure guess) → 0.5 (uncertain) → 0.8 (fairly sure) → 1.0 (certain)

─────────────────────────────────────────────────────────────────────────────
CHARACTER: {position_label}
─────────────────────────────────────────────────────────────────────────────

FACE:
  visible: [true/false]
  skin_tone:
    value: [description or "NOT_VISIBLE"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]
  expression:
    value: [specific expression or "NOT_VISIBLE"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]
    notes: [e.g., "profile view limits expression read"]
  identity_features:
    value: [notable features or "NOT_VISIBLE"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]

HAIR:
  hair_color:
    value: [color or "NOT_VISIBLE"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]
  hair_style:
    value: [up/down/braided/etc or "NOT_VISIBLE"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]
  hair_accessory:
    value: [description or "NONE" or "NOT_VISIBLE"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]
    notes: [e.g., "partially hidden by angle"]

COSTUME:
  primary_color:
    value: [color name or "NOT_VISIBLE"]
    hex_estimate: [#XXXXXX or "N/A"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]
    region_visible: [what parts: "shoulders only", "full torso", etc.]
  secondary_color:
    value: [accent color or "NONE" or "NOT_VISIBLE"]
    hex_estimate: [#XXXXXX or "N/A"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]
  fabric:
    value: [silk/cotton/brocade/etc or "NOT_VISIBLE"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]
  style:
    value: [hanfu/robes/dress/etc or "NOT_VISIBLE"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]

ACCESSORIES:
  earrings:
    value: [description or "NONE" or "NOT_VISIBLE"]
    hex_estimate: [#XXXXXX if colored, else "N/A"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]
    notes: [e.g., "only right ear visible"]
  necklace:
    value: [description or "NONE" or "NOT_VISIBLE"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]
  other_accessories:
    value: [list any others or "NONE"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]

BODY:
  pose:
    value: [description or "NOT_VISIBLE"]
    visibility: [0.0-1.0]
    confidence: [0.0-1.0]
  hands_visible: [true/false]
  hands_position: [description if visible]
  hands_action: [what they're doing if visible]

═══════════════════════════════════════════════════════════════════════════════
STEP 4: MOTION TRACKING (skip if first frame)
═══════════════════════════════════════════════════════════════════════════════

Compare to previous frame. For each character:

MOTION:
  body:
    moved: [true/false]
    direction: [left/right/toward_camera/away/up/down/none]
    magnitude: [0.0 = static, 0.5 = moderate, 1.0 = large]
  
  head:
    turned: [true/false]
    direction: [left/right/up/down/none]
    
  hands:
    moved: [true/false/NOT_VISIBLE]
    left_hand_action: [reaching/gesturing/holding/resting/NOT_VISIBLE]
    right_hand_action: [reaching/gesturing/holding/resting/NOT_VISIBLE]
    
  gaze:
    changed: [true/false/NOT_VISIBLE]
    now_looking: [at whom/what, or direction]
    
  motion_quality:
    type: [static/smooth/sudden/frozen/impossible_jump]
    notes: [any concerns about motion continuity]

═══════════════════════════════════════════════════════════════════════════════
STEP 5: ENVIRONMENT / LIGHTING
═══════════════════════════════════════════════════════════════════════════════

LIGHTING:
  key_light:
    direction: [left/right/above/front/back]
    temperature: [warm/cool/neutral]
    quality: [soft/hard]
    source_visible: [true/false]
    source_type: [if visible: lantern/window/sun/etc]
    
  fill_light:
    present: [true/false]
    direction: [if present]
    temperature: [if present]
    source: [if identifiable: moonlight/ambient/etc]
    
  practical_lights:
    - type: [lantern/candle/lamp/etc]
      position: [where in frame]
      color: [warm orange/cool blue/etc]
    
  overall_contrast: [low/medium/high]
  overall_mood: [one phrase description]

ENVIRONMENT:
  location_type: [interior/exterior]
  time_of_day: [day/night/dawn/dusk/unclear]
  setting_description: [brief]
  
═══════════════════════════════════════════════════════════════════════════════
STEP 6: ARTIFACTS / ANOMALIES
═══════════════════════════════════════════════════════════════════════════════

Scan for any visual problems:

□ None detected

□ Text/watermark artifact
  - Location: 
  - Description:
  
□ Distortion (hands/face/limbs)
  - Location:
  - Description:
  
□ Blending/seam visible
  - Location:
  - Description:
  
□ Generation artifact
  - Location:
  - Description:
  
□ Other anomaly
  - Location:
  - Description:

For each artifact: Is this DEFINITELY an error, or POSSIBLY intentional?

═══════════════════════════════════════════════════════════════════════════════
OUTPUT: Complete YAML with all sections filled
═══════════════════════════════════════════════════════════════════════════════
```

---

## Isaac Prompt 2: Scene Boundary Detection

```
SCENE BOUNDARY CHECK

Compare these two consecutive frames to determine if there's a scene break.

FRAME A (previous): {frame_a_id}
FRAME B (current): {frame_b_id}

═══════════════════════════════════════════════════════════════════════════════
DISCONTINUITY ANALYSIS
═══════════════════════════════════════════════════════════════════════════════

1. LOCATION
   Frame A location: [describe]
   Frame B location: [describe]
   Same location? [YES / NO / DIFFERENT_ANGLE_SAME_PLACE]

2. TIME OF DAY
   Frame A time: [day/night/dawn/dusk]
   Frame B time: [day/night/dawn/dusk]
   Time consistent? [YES / NO / UNCLEAR]

3. LIGHTING SETUP
   Frame A lighting: [describe key/fill/practicals]
   Frame B lighting: [describe key/fill/practicals]
   Lighting continuous? [YES / NO / MINOR_SHIFT]

4. CHARACTERS PRESENT
   Frame A characters: [list positions]
   Frame B characters: [list positions]
   Same characters? [YES / NO / PARTIALLY]

5. COSTUME CONTINUITY
   Any character in significantly different costume? [YES / NO]
   If YES, who and what changed?

6. COMPOSITION CONTINUITY
   Frame A composition: [describe]
   Frame B composition: [describe]
   Continuous action? [YES / NO / UNCLEAR]

7. EMOTIONAL/TONAL CONTINUITY
   Frame A mood: [describe]
   Frame B mood: [describe]
   Dramatic shift? [YES / NO]

═══════════════════════════════════════════════════════════════════════════════
VERDICT
═══════════════════════════════════════════════════════════════════════════════

Classification:
□ CONTINUOUS — Same scene, continuous action
□ CUT_SAME_SCENE — Same scene, time/angle cut but continuous
□ TIME_CUT — Same location, time has passed
□ SCENE_BREAK — New scene, location/time change
□ UNCLEAR — Cannot determine

Confidence: [low/medium/high]

Reasoning: [explain your verdict]

If SCENE_BREAK or TIME_CUT:
  What changed: [list major discontinuities]
  This is: [EXPECTED if story motivated / UNEXPECTED if seems like error]
```

---

## Grok Prompt 1: Narrative Checkpoint (Every 3 Frames)

```
NARRATIVE CHECKPOINT — Frames {start} to {end}

You are the story supervisor validating visual continuity against narrative intent.

═══════════════════════════════════════════════════════════════════════════════
SCRIPT CONTEXT
═══════════════════════════════════════════════════════════════════════════════

SCENE: {scene_number} — "{scene_title}"
LOCATION: {location}
TIME: {time_of_day}
BEAT: {beat_number} of {total_beats}

Script excerpt for this beat:
"""
{script_lines}
"""

Character objectives this beat:
- {CHAR_1}: {objective}
- {CHAR_2}: {objective}

What SHOULD happen in these frames:
{beat_description}

═══════════════════════════════════════════════════════════════════════════════
ISAAC OBSERVATIONS — FRAMES {start}-{end}
═══════════════════════════════════════════════════════════════════════════════

FRAME {start}:
{isaac_extraction_summary_1}

FRAME {start+1}:
{isaac_extraction_summary_2}

FRAME {end}:
{isaac_extraction_summary_3}

═══════════════════════════════════════════════════════════════════════════════
ANALYSIS REQUIRED
═══════════════════════════════════════════════════════════════════════════════

1. EXPECTED CHANGES
   
   Based on the script, what changes SHOULD occur in these frames?
   These are intentional — NOT errors.
   
   List each expected change:
   
   - entity: [CHAR_MEI / LIGHTING / etc.]
     attribute: [expression / costume / etc.]
     from_value: [starting state]
     to_value: [ending state]
     change_type: [gradual / sudden / subtle]
     applies_to_frames: [which specific frames]
     narrative_reason: [why this happens in the story]
   
   If NO changes expected, state: "STATIC BEAT — all elements should remain consistent"

2. REQUIRED CONTINUITY
   
   What MUST stay the same across these frames?
   Changes to these ARE errors.
   
   List each continuity requirement:
   
   - entity: [who/what]
     attribute: [what must stay same]
     required_value: [what it should be]
     reason: [why this must be consistent]

3. EMOTIONAL ARC VALIDATION
   
   Script emotional trajectory:
   - Frame {start}: [expected emotion]
   - Frame {start+1}: [expected emotion]  
   - Frame {end}: [expected emotion]
   - Arc type: [building / releasing / peak / steady / shifting]
   
   Observed emotional trajectory (from Isaac):
   - Frame {start}: [what Isaac reported]
   - Frame {start+1}: [what Isaac reported]
   - Frame {end}: [what Isaac reported]
   
   MATCH: [YES / PARTIAL / NO]
   
   If NO or PARTIAL:
   - What's wrong: [describe mismatch]
   - Is this an ERROR or valid INTERPRETATION?
   - Reasoning:

4. MOTION EXPECTATIONS
   
   Based on script action, what motion should occur?
   
   Expected motions:
   - character: [who]
     action: [what they do: "reaches for stone", "turns away", etc.]
     body_parts: [what moves: "right hand", "full body", etc.]
     trajectory: [smooth / hesitant / sudden]
     frames: [{start} to {end}]
   
   Motion check against Isaac observations:
   - Expected motion observed? [YES / NO / PARTIAL]
   - Any FROZEN motion? (character should move but doesn't)
   - Any IMPOSSIBLE motion? (physics-defying position changes)
   - Any MISSING motion? (action described but not shown)

5. INTENT CLASSIFICATION
   
   For each DIFFERENCE Isaac detected between frames, classify:
   
   Difference: [describe what changed]
   Entity: [who/what]
   Attribute: [what changed]
   
   Classification:
   □ INTENTIONAL — This change serves the narrative
     Reasoning: [how it serves the story]
     
   □ ERROR — This should NOT have changed
     Reasoning: [why it's wrong]
     Severity: [critical / high / medium / low]
     
   □ AMBIGUOUS — Cannot determine from script
     Reasoning: [why it's unclear]
     Suggest: [what human should check]

6. COMPOSITION CHECK
   
   For this beat, the camera should show:
   - Key visual information needed: [what we need to see for story]
   - Emotional focus: [where audience attention should be]
   
   Is the composition achieving this?
   - [YES / PARTIAL / NO]
   - If not: What's missing or wrong?

7. GROUNDING FOR NEXT CHECKPOINT
   
   What should the NEXT 3 frames contain?
   - Expected emotional direction: [where we're heading]
   - Expected actions: [what should happen]
   - Watch for: [specific things to validate]

═══════════════════════════════════════════════════════════════════════════════
OUTPUT FORMAT
═══════════════════════════════════════════════════════════════════════════════

narrative_checkpoint:
  frame_range: [{start}, {end}]
  scene_id: "{scene_id}"
  beat: {beat_number}
  
  expected_changes:
    - entity: ""
      attribute: ""
      from_value: ""
      to_value: ""
      change_type: ""
      applies_to_frames: []
      narrative_reason: ""
  
  required_continuity:
    - entity: ""
      attribute: ""
      required_value: ""
      reason: ""
  
  emotional_arc:
    expected: ["", "", ""]
    observed: ["", "", ""]
    match: true/false
    issues: ""
  
  motion_validation:
    expected_motions: []
    frozen_detected: []
    impossible_detected: []
    missing_detected: []
  
  intent_classifications:
    - difference: ""
      entity: ""
      attribute: ""
      intent: "INTENTIONAL/ERROR/AMBIGUOUS"
      reasoning: ""
      severity: ""  # if ERROR
  
  composition_check:
    achieves_goal: true/false
    issues: ""
  
  next_checkpoint_guidance:
    emotional_direction: ""
    expected_actions: []
    watch_for: []
```

---

## Grok Prompt 2: Conflict Resolution

```
CONFLICT RESOLUTION — Final Classification

Review this detected conflict and provide final classification.

═══════════════════════════════════════════════════════════════════════════════
CONFLICT DETAILS
═══════════════════════════════════════════════════════════════════════════════

Frame: {frame_id}
Scene: {scene_number}
Entity: {entity}
Attribute: {attribute}

Expected value: {expected}
Observed value: {observed}

Source of expectation:
□ Reference sheet
□ Scene consensus ({n} of {total} frames agreed)
□ Previous frame continuity
□ Script description

═══════════════════════════════════════════════════════════════════════════════
NARRATIVE CONTEXT
═══════════════════════════════════════════════════════════════════════════════

Script context for this frame:
"""
{relevant_script}
"""

Narrative checkpoint said:
- Expected changes: {expected_changes}
- Required continuity: {required_continuity}

═══════════════════════════════════════════════════════════════════════════════
CLASSIFICATION DECISION
═══════════════════════════════════════════════════════════════════════════════

Consider:
1. Does the script justify this difference?
2. Is this within perceptual threshold? (minor color variance, etc.)
3. Would fixing this serve or harm the story?
4. Is there any valid creative interpretation that explains this?

FINAL CLASSIFICATION:

□ ERROR — Must be fixed
  Severity: [critical / high / medium / low]
  Reasoning: [why this is definitely wrong]
  Edit instruction: [what needs to change]

□ INTENTIONAL — Keep as-is
  Reasoning: [why this is correct/valid]
  Story purpose: [how it serves narrative]

□ ACCEPTABLE_VARIANCE — Minor difference, not worth editing
  Reasoning: [why it's within tolerance]
  Note: [any caveats]

□ AMBIGUOUS — Escalate to human
  Reasoning: [why you can't decide]
  Question for human: [what they should evaluate]

═══════════════════════════════════════════════════════════════════════════════
IF CLASSIFIED AS ERROR — EDIT GUIDANCE
═══════════════════════════════════════════════════════════════════════════════

Seedream prompt suggestion:
"""
[Natural language edit instruction that would fix this]
"""

Reference to use: {reference_filename}
Priority: [1-5, where 1 is highest]
```

---

## Grok Prompt 3: Motion Continuity Deep Check

```
MOTION CONTINUITY ANALYSIS

Analyze the motion path across these frames.

═══════════════════════════════════════════════════════════════════════════════
FRAMES TO ANALYZE
═══════════════════════════════════════════════════════════════════════════════

Frame sequence: {frame_ids}
Character focus: {character_id}

Isaac motion observations:
{motion_observations_per_frame}

Script action:
"""
{script_action_description}
"""

═══════════════════════════════════════════════════════════════════════════════
MOTION PATH VALIDATION
═══════════════════════════════════════════════════════════════════════════════

1. EXPECTED MOTION ARC
   
   Based on script, trace expected motion:
   - Start position: [where character begins]
   - End position: [where character ends]
   - Key poses: [important intermediate positions]
   - Timing: [should this be fast/slow/hesitant]

2. OBSERVED MOTION ARC
   
   From Isaac's observations:
   - Frame {1}: [position/pose]
   - Frame {2}: [position/pose]
   - Frame {3}: [position/pose]
   ...

3. MOTION QUALITY CHECK

   □ SMOOTH — Motion flows naturally between frames
   □ FROZEN — Character should move but is static
     - Which frames: 
     - What should move:
   □ JUMP — Position changes impossibly between frames
     - Between frames:
     - What jumped:
   □ MISSING — Action described but not shown
     - What's missing:
   □ EXTRA — Motion occurs that shouldn't
     - What's wrong:

4. HAND TRACKING (if applicable)

   Script says hands should: [action]
   
   Observed hand positions:
   - Frame {1}: L:[pos] R:[pos]
   - Frame {2}: L:[pos] R:[pos]
   - Frame {3}: L:[pos] R:[pos]
   
   Continuous? [YES / NO]
   If NO, where does it break:

5. GAZE TRACKING (if applicable)

   Script says character looks at: [target]
   
   Observed gaze:
   - Frame {1}: [direction]
   - Frame {2}: [direction]
   - Frame {3}: [direction]
   
   Makes sense? [YES / NO]
   If NO, what's wrong:

6. PHYSICS CHECK

   Does the motion obey basic physics?
   □ YES — Motion is plausible
   □ NO — Motion is impossible
     - What's wrong:
     - Severity: [minor / major / breaks immersion]

═══════════════════════════════════════════════════════════════════════════════
VERDICT
═══════════════════════════════════════════════════════════════════════════════

Motion continuity: [PASS / ISSUES_FOUND / MAJOR_PROBLEMS]

Issues to flag:
- [list each issue with frame reference]

Suggested fixes:
- [if any frames need regeneration or editing]
```

---

## Output Format: Complete Evaluation Report

```yaml
evaluation_report:
  metadata:
    production: "{production_name}"
    evaluated_at: "{timestamp}"
    total_frames: {n}
    total_scenes: {n}
    analyzer_model: "isaac-0.1"
    narrator_model: "grok-4.1-fast"
    
  scene_breakdown:
    - scene_id: "scene_4"
      title: "The Go Game"
      frames: ["4_1", "4_2", "4_3", "4_7", "4_8"]
      consensus_computed: true
      
    - scene_id: "scene_5"
      title: "The Seduction"
      frames: ["5_2", "5_3", "5_4"]
      consensus_computed: true
  
  ground_truth:
    characters:
      CHAR_MEI:
        source: "reference_sheet"
        costume:
          primary: "#5B7A8A"
          secondary: "#E8B4B8"
        earrings: "#4A6B7C"
        hair_variants:
          - style: "updo"
            valid_in_scenes: [4]
          - style: "loose"
            valid_in_scenes: [5]  # After seduction beat
            
    lighting:
      scene_4:
        source: "consensus"
        setup: "warm key left, cool fill right"
        confidence: 0.85
        
  conflicts:
    errors:
      count: 12
      items:
        - frame: "4_2"
          entity: "CHAR_MEI"
          attribute: "costume_primary"
          expected: "#5B7A8A"
          observed: "#8B0000"
          severity: "critical"
          intent: "ERROR"
          reasoning: "Contradicts reference sheet"
          edit_required: true
          
    intentional:
      count: 8
      items:
        - frame: "5_3"
          entity: "CHAR_MEI"
          attribute: "expression"
          expected: "composed"
          observed: "distressed"
          intent: "INTENTIONAL"
          reasoning: "Script beat calls for emotional breakdown"
          
    ambiguous:
      count: 4
      items:
        - frame: "4_8"
          entity: "CHAR_MEI"
          attribute: "lip_area"
          issue: "possible artifact vs beauty mark"
          intent: "AMBIGUOUS"
          needs_human_review: true
  
  motion_issues:
    frozen:
      - frames: ["5_2", "5_3"]
        character: "CHAR_MIN_ZHU"
        issue: "Hand position identical despite script action"
        
    jumps:
      - frames: ["4_7", "4_8"]
        character: "CHAR_MEI"
        issue: "Head angle changes 45° without transition"
  
  edit_manifest:
    total_edits_required: 12
    by_priority:
      critical: 5
      high: 4
      medium: 2
      low: 1
      
    edits:
      - frame_id: "4_2"
        reference: "CHAR_MEI_reference.png"
        seedream_prompt: |
          Transform the woman in Figure 1 to match Figure 2.
          
          CHANGES:
          1. COSTUME: Change crimson (#8B0000) to dusty blue-teal (#5B7A8A)
          2. EARRINGS: Replace green jade (#50C878) with blue teardrop (#4A6B7C)
          
          PRESERVE: Face, pose, hair, background, lighting
        priority: 1
        
  review_queue:
    - frame_id: "4_8"
      issue: "Possible artifact on lip"
      question: "Is this a generation artifact or intentional?"
      
  summary:
    frames_clean: 1
    frames_with_errors: 6
    frames_with_intentional_changes: 3
    frames_needing_review: 2
    
    estimated_edit_cost: "$3.20"
    estimated_verification_cost: "$0.50"
```

---

This gives you the complete prompt suite for the robust evaluation system. The key improvements:

1. **Visibility-aware extraction** — Isaac reports what it can/can't see
2. **Motion tracking** — Detects frozen/jumping movement
3. **Narrative checkpoints** — Grok signals what SHOULD change
4. **Intent classification** — Every conflict labeled ERROR/INTENTIONAL/AMBIGUOUS
5. **Scene boundaries** — Context resets between scenes
6. **Perceptual thresholds** — Close enough = match
