# Rolling Context Evaluator v2 — Robust Architecture
## Addressing Scene Boundaries, Visibility, Motion, and Intent

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         ROBUST EVALUATION PIPELINE                          │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ LAYER 0: SCENE SEGMENTATION                                         │   │
│  │                                                                     │   │
│  │ Before processing, segment frames into scenes.                      │   │
│  │ Each scene = isolated consensus pool.                               │   │
│  │ Scene boundaries = context reset points.                            │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                              │                                              │
│                              ▼                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ LAYER 1: ISAAC PERCEPTION (with visibility + confidence)            │   │
│  │                                                                     │   │
│  │ Per-attribute extraction with:                                      │   │
│  │ • Visibility score (0-1): Can I actually see this?                  │   │
│  │ • Confidence score (0-1): How sure am I?                            │   │
│  │ • Shot type classification: Wide/Medium/Close/Extreme CU            │   │
│  │ • Motion delta from previous frame                                  │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                              │                                              │
│                              ▼                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ LAYER 2: GROK NARRATIVE (every 3 frames)                            │   │
│  │                                                                     │   │
│  │ • Expected changes (costume, lighting, emotion)                     │   │
│  │ • Intent classification for observed changes                        │   │
│  │ • Motion path validation                                            │   │
│  │ • Scene beat context                                                │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                              │                                              │
│                              ▼                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ LAYER 3: SCENE-SCOPED CONSENSUS                                     │   │
│  │                                                                     │   │
│  │ • Weighted voting (visibility × confidence × recency)               │   │
│  │ • Per-scene ground truth                                            │   │
│  │ • Perceptual thresholds (ΔE for color, not exact match)            │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                              │                                              │
│                              ▼                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ LAYER 4: INTENT-CLASSIFIED CONFLICT DETECTION                       │   │
│  │                                                                     │   │
│  │ • ERROR: Unintentional deviation, needs fix                         │   │
│  │ • INTENTIONAL: Narrative-motivated change, keep it                  │   │
│  │ • AMBIGUOUS: Flag for human review                                  │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Layer 0: Scene Segmentation

### Why This Matters

Without scene boundaries, the system will:
- Flag every scene transition as a "lighting error"
- Let scene 1-4 outvote scene 5's legitimate costume change
- Carry irrelevant context across dramatic shifts

### Scene Boundary Detection

```python
@dataclass
class SceneSegment:
    scene_id: str
    scene_number: int
    title: str
    
    # Frame range
    start_frame: int
    end_frame: int
    frame_ids: list[str]
    
    # Scene-specific ground truth
    expected_lighting: Optional[dict] = None
    expected_time_of_day: Optional[str] = None
    expected_location: Optional[str] = None
    
    # Character states for THIS scene
    character_costumes: dict[str, str] = field(default_factory=dict)
    # e.g., {"CHAR_MEI": "ref_mei_evening", "CHAR_ZHOA": "ref_zhoa_military"}
    
    # Consensus pools (isolated per scene)
    wardrobe_votes: dict = field(default_factory=dict)
    lighting_votes: Counter = field(default_factory=Counter)
    color_votes: Counter = field(default_factory=Counter)


class SceneSegmenter:
    """
    Segment frame sequence into scenes before processing
    """
    
    def segment_from_script(
        self, 
        script: str, 
        frames: list[Frame]
    ) -> list[SceneSegment]:
        """
        Use script to determine scene boundaries
        """
        # Parse script for scene headers
        scenes = self._parse_script_scenes(script)
        
        # Match frames to scenes based on frame_id pattern
        # Assumes frame_id format: {timestamp}_{scene}_{shot}_{variant}
        segments = []
        
        for scene in scenes:
            scene_frames = [
                f for f in frames 
                if self._frame_belongs_to_scene(f.frame_id, scene.number)
            ]
            
            if scene_frames:
                segments.append(SceneSegment(
                    scene_id=f"scene_{scene.number}",
                    scene_number=scene.number,
                    title=scene.title,
                    start_frame=0,
                    end_frame=len(scene_frames) - 1,
                    frame_ids=[f.frame_id for f in scene_frames],
                    expected_lighting=scene.lighting_notes,
                    expected_time_of_day=scene.time_of_day,
                    expected_location=scene.location,
                    character_costumes=scene.costume_notes
                ))
        
        return segments
    
    def segment_from_visual_analysis(
        self, 
        frames: list[Frame],
        analyzer
    ) -> list[SceneSegment]:
        """
        Detect scene boundaries from visual discontinuities
        when script is unavailable
        """
        boundaries = [0]  # First frame starts scene 1
        
        for i in range(1, len(frames)):
            prev_frame = frames[i-1]
            curr_frame = frames[i]
            
            # Check for major discontinuities
            discontinuity = await analyzer.detect_discontinuity(
                prev_frame, 
                curr_frame
            )
            
            if discontinuity.is_scene_break:
                boundaries.append(i)
        
        # Convert boundaries to segments
        segments = []
        for i, start in enumerate(boundaries):
            end = boundaries[i+1] - 1 if i+1 < len(boundaries) else len(frames) - 1
            segments.append(SceneSegment(
                scene_id=f"scene_{i+1}",
                scene_number=i+1,
                title=f"Scene {i+1}",
                start_frame=start,
                end_frame=end,
                frame_ids=[frames[j].frame_id for j in range(start, end+1)]
            ))
        
        return segments
```

### Scene Boundary Prompt

```
SCENE BOUNDARY DETECTION

Compare these two consecutive frames.

Frame A (previous): [image]
Frame B (current): [image]

Analyze for scene break indicators:

1. LOCATION CHANGE
   - Same location or different?
   - Interior → Exterior or vice versa?
   
2. TIME CHANGE
   - Same time of day?
   - Lighting suggests time jump? (day → night, etc.)
   
3. COSTUME CHANGE
   - Any character in significantly different clothing?
   - This suggests time has passed
   
4. DRAMATIC DISCONTINUITY
   - Completely different composition?
   - Different characters present?
   - Mood/atmosphere shift?

VERDICT:
- SAME_SCENE: Continuous action, no break
- SCENE_BREAK: Clear transition to new scene
- POSSIBLE_BREAK: Ambiguous, may be scene break
- TIME_CUT: Same scene, time has passed (costume/lighting change)

Output your verdict with reasoning.
```

---

## Layer 1: Visibility-Aware Extraction

### The Problem

```
Close-up of face:
  ✓ Expression: HIGH visibility, HIGH confidence
  ✗ Costume: ZERO visibility (not in frame)
  ✗ Full body pose: ZERO visibility

Current system: Guesses at costume, pollutes consensus
Fixed system: Reports "NOT_VISIBLE", abstains from vote
```

### Extraction Schema with Visibility

```python
@dataclass
class AttributeObservation:
    """
    Single attribute observation with visibility and confidence
    """
    attribute: str          # e.g., "costume_primary_color"
    value: Any              # e.g., "#8B0000" or "crimson"
    
    # Critical additions
    visibility: float       # 0.0 = not in frame, 1.0 = fully visible
    confidence: float       # 0.0 = guessing, 1.0 = certain
    
    # Context
    region_in_frame: Optional[str] = None  # "upper left", "center", etc.
    occluded_by: Optional[str] = None      # What's blocking it?
    
    def vote_weight(self) -> float:
        """Weight for consensus voting"""
        if self.visibility < 0.3:
            return 0.0  # Don't vote if barely visible
        return self.visibility * self.confidence


@dataclass
class CharacterObservation:
    """
    Full character observation with per-attribute visibility
    """
    character_id: str
    position_in_frame: str
    
    # Shot context
    shot_type: str          # "wide", "medium", "close", "extreme_close"
    character_coverage: float  # How much of character is visible (0-1)
    
    # Face attributes
    face: Optional[AttributeObservation] = None
    expression: Optional[AttributeObservation] = None
    skin_tone: Optional[AttributeObservation] = None
    
    # Hair attributes
    hair_color: Optional[AttributeObservation] = None
    hair_style: Optional[AttributeObservation] = None
    hair_accessory: Optional[AttributeObservation] = None
    
    # Wardrobe attributes
    costume_primary: Optional[AttributeObservation] = None
    costume_secondary: Optional[AttributeObservation] = None
    costume_fabric: Optional[AttributeObservation] = None
    
    # Accessories
    earrings: Optional[AttributeObservation] = None
    necklace: Optional[AttributeObservation] = None
    
    # Motion (delta from previous frame)
    motion: Optional[MotionObservation] = None
    
    # Identity confidence
    identity_confidence: float = 0.0  # How sure this is the same character


@dataclass 
class MotionObservation:
    """
    Motion tracking between frames
    """
    # Body position delta
    body_moved: bool
    body_direction: Optional[str] = None  # "left", "right", "forward", etc.
    body_magnitude: float = 0.0           # 0 = static, 1 = large movement
    
    # Hand tracking
    hands_visible: bool = False
    left_hand_position: Optional[str] = None
    right_hand_position: Optional[str] = None
    hand_action: Optional[str] = None     # "reaching", "gesturing", "holding", etc.
    
    # Head/gaze
    head_turned: bool = False
    gaze_direction: Optional[str] = None
    
    # Motion quality
    motion_type: str = "static"  # "static", "smooth", "sudden", "frozen"
```

### Shot Type Classification

```python
class ShotTypeClassifier:
    """
    Classify shot type to determine which attributes are votable
    """
    
    SHOT_VISIBILITY_MATRIX = {
        "extreme_close": {
            "expression": 1.0,
            "skin_tone": 1.0,
            "face": 1.0,
            "hair_style": 0.3,      # Might see some
            "hair_accessory": 0.5,
            "earrings": 0.8,
            "costume_primary": 0.0,  # Not visible
            "costume_secondary": 0.0,
            "necklace": 0.2,
            "full_body_pose": 0.0,
        },
        "close": {
            "expression": 1.0,
            "skin_tone": 1.0,
            "face": 1.0,
            "hair_style": 0.7,
            "hair_accessory": 0.8,
            "earrings": 0.9,
            "costume_primary": 0.3,  # Collar/shoulders maybe
            "costume_secondary": 0.2,
            "necklace": 0.7,
            "full_body_pose": 0.0,
        },
        "medium": {
            "expression": 0.8,
            "skin_tone": 0.8,
            "face": 0.9,
            "hair_style": 1.0,
            "hair_accessory": 1.0,
            "earrings": 0.7,
            "costume_primary": 0.8,
            "costume_secondary": 0.7,
            "necklace": 0.8,
            "full_body_pose": 0.5,
        },
        "wide": {
            "expression": 0.4,       # Hard to see detail
            "skin_tone": 0.5,
            "face": 0.6,
            "hair_style": 0.9,
            "hair_accessory": 0.6,
            "earrings": 0.3,
            "costume_primary": 1.0,
            "costume_secondary": 1.0,
            "necklace": 0.4,
            "full_body_pose": 1.0,
        },
    }
    
    def get_max_visibility(self, shot_type: str, attribute: str) -> float:
        """
        Get maximum possible visibility for attribute given shot type
        """
        return self.SHOT_VISIBILITY_MATRIX.get(shot_type, {}).get(attribute, 0.5)
    
    def should_vote(self, shot_type: str, attribute: str, observed_visibility: float) -> bool:
        """
        Determine if this observation should contribute to consensus
        """
        max_vis = self.get_max_visibility(shot_type, attribute)
        
        # If shot type makes this attribute hard to see, require high confidence
        if max_vis < 0.5:
            return observed_visibility > 0.7  # Only vote if unusually clear
        
        return observed_visibility > 0.3  # Standard threshold
```

### Extraction Prompt with Visibility

```
FRAME EXTRACTION — Visibility-Aware Analysis

Frame: {frame_id} | Scene: {scene} | Shot: {shot}

═══════════════════════════════════════════════════════════════════════════════
SHOT TYPE CLASSIFICATION
═══════════════════════════════════════════════════════════════════════════════

First, classify the shot type:
- EXTREME_CLOSE: Face fills frame, features are primary subject
- CLOSE: Head and shoulders, face clearly visible
- MEDIUM: Waist up, full upper body visible
- WIDE: Full body or multiple people, environment visible
- OTHER: Describe if none of above

Shot type: [your classification]

═══════════════════════════════════════════════════════════════════════════════
CHARACTER EXTRACTION (for each person visible)
═══════════════════════════════════════════════════════════════════════════════

For each character, extract attributes WITH visibility and confidence scores.

VISIBILITY SCALE:
0.0 = Not in frame / completely occluded
0.3 = Partially visible / mostly blocked
0.5 = Half visible / significant occlusion
0.7 = Mostly visible / minor occlusion
1.0 = Fully visible / clear view

CONFIDENCE SCALE:
0.0 = Pure guess
0.3 = Uncertain, limited information
0.5 = Moderate confidence
0.7 = Fairly confident
1.0 = Certain

FORMAT for each attribute:
attribute:
  value: [what you observe]
  visibility: [0.0-1.0]
  confidence: [0.0-1.0]
  notes: [any relevant context]

If an attribute is NOT VISIBLE (visibility < 0.3), still report it as:
attribute:
  value: NOT_VISIBLE
  visibility: 0.0
  confidence: N/A
  notes: "[why not visible - e.g., 'not in frame', 'back to camera', 'occluded by table']"

═══════════════════════════════════════════════════════════════════════════════
MOTION TRACKING (compared to previous frame context)
═══════════════════════════════════════════════════════════════════════════════

Previous frame context: {previous_frame_summary}

For each character, describe motion since previous frame:

motion:
  body_moved: [true/false]
  body_direction: [left/right/forward/back/up/down/none]
  body_magnitude: [0.0 = static, 1.0 = large movement]
  
  hands_visible: [true/false]
  left_hand: [position or action if visible]
  right_hand: [position or action if visible]
  
  head_turned: [true/false]
  gaze_direction: [where looking]
  
  motion_quality: [static/smooth/sudden/frozen/jump]
  notes: [describe the motion or lack thereof]

═══════════════════════════════════════════════════════════════════════════════
OUTPUT: Structured YAML with visibility scores for all attributes
═══════════════════════════════════════════════════════════════════════════════
```

---

## Layer 2: Narrative Grounding (Enhanced)

### Expected Change Signals

Grok doesn't just describe what SHOULD happen — it signals what changes are EXPECTED so the conflict detector knows not to flag them.

```python
@dataclass
class NarrativeCheckpoint:
    """
    Grok's narrative grounding for a frame window
    """
    frame_range: tuple[int, int]  # (start, end)
    scene_id: str
    beat_description: str
    
    # EXPECTED CHANGES — These are NOT errors
    expected_changes: list[ExpectedChange]
    
    # REQUIRED CONTINUITY — These MUST match
    required_continuity: list[ContinuityRequirement]
    
    # Emotional arc
    emotional_trajectory: EmotionalArc
    
    # Motion expectations
    expected_motion: list[MotionExpectation]


@dataclass
class ExpectedChange:
    """
    A change that SHOULD happen (not an error)
    """
    entity: str               # "CHAR_MEI", "LIGHTING", etc.
    attribute: str            # "expression", "costume", "lighting_direction"
    change_type: str          # "gradual", "sudden", "subtle"
    
    from_value: Optional[str] = None
    to_value: Optional[str] = None
    
    narrative_reason: str = ""  # Why this change happens
    
    # Which frames this applies to
    applies_to_frames: list[str] = field(default_factory=list)


@dataclass
class MotionExpectation:
    """
    Expected motion based on script action
    """
    character: str
    action: str               # "reaches for stone", "turns away", "stands up"
    
    start_frame: str
    end_frame: str
    
    body_parts_involved: list[str]  # ["right_hand", "torso"]
    expected_trajectory: str        # "smooth", "sudden", "hesitant"
    
    # If motion should be visible
    should_be_visible: bool = True
```

### Narrative Checkpoint Prompt (Enhanced)

```
NARRATIVE CHECKPOINT — Frames {start} to {end}

═══════════════════════════════════════════════════════════════════════════════
SCRIPT CONTEXT
═══════════════════════════════════════════════════════════════════════════════

Scene: {scene_number} — {scene_title}
Location: {location}
Time: {time_of_day}

Script excerpt:
"""
{relevant_script_lines}
"""

Character objectives:
{character_objectives}

═══════════════════════════════════════════════════════════════════════════════
ISAAC OBSERVATIONS (last 3 frames)
═══════════════════════════════════════════════════════════════════════════════

{isaac_observations_summary}

═══════════════════════════════════════════════════════════════════════════════
YOUR ANALYSIS
═══════════════════════════════════════════════════════════════════════════════

1. EXPECTED CHANGES
   
   What changes SHOULD occur in these frames based on the script?
   These are NOT errors — they are intentional.
   
   For each expected change:
   - Entity: [who/what changes]
   - Attribute: [what changes]
   - From: [starting state]
   - To: [ending state]
   - Type: [gradual/sudden/subtle]
   - Reason: [narrative purpose]
   - Frames: [which frames show this change]

2. REQUIRED CONTINUITY
   
   What MUST stay consistent across these frames?
   Changes to these ARE errors.
   
   For each requirement:
   - Entity: [who/what]
   - Attribute: [what must stay same]
   - Required value: [what it should be]
   - Reason: [why it must be consistent]

3. EMOTIONAL ARC
   
   What emotional journey happens in these 3 frames?
   - Frame {start}: [emotional state]
   - Frame {start+1}: [emotional state]
   - Frame {end}: [emotional state]
   - Trajectory: [building/releasing/steady/shifting]
   - Key moment: [if any]

4. MOTION EXPECTATIONS
   
   Based on the script action, what motion should we see?
   
   For each expected motion:
   - Character: [who moves]
   - Action: [what they do]
   - Body parts: [what moves]
   - Trajectory: [smooth/sudden/hesitant]
   - Frames: [start to end]
   
   FROZEN MOTION CHECK:
   - Is any character suspiciously static when they should be moving?
   - Is motion continuous or does it jump?

5. INTENT CLASSIFICATION
   
   For any changes Isaac observed, classify:
   
   Change: [description]
   Classification: 
     - INTENTIONAL: Matches script/narrative purpose
     - ERROR: Should not happen, needs fix
     - AMBIGUOUS: Unclear, flag for review
   Reasoning: [why this classification]

═══════════════════════════════════════════════════════════════════════════════
OUTPUT: Structured YAML with expected_changes, required_continuity, 
        emotional_arc, motion_expectations, intent_classifications
═══════════════════════════════════════════════════════════════════════════════
```

---

## Layer 3: Scene-Scoped Weighted Consensus

### The Problem with Global Voting

```
SCENE 1-4 (100 frames): MEI in blue
SCENE 5-8 (50 frames): MEI in crimson (legitimate costume change)

GLOBAL VOTE: Blue wins (100 vs 50)
RESULT: All of Scene 5-8 flagged as errors ← WRONG
```

### Scene-Scoped Consensus

```python
class SceneScopedConsensus:
    """
    Consensus computed within scene boundaries only
    """
    
    def __init__(self, scene: SceneSegment, reference_sheets: dict):
        self.scene = scene
        self.references = reference_sheets
        
        # Vote pools (isolated to this scene)
        self.wardrobe_votes: dict[str, WeightedVotePool] = defaultdict(WeightedVotePool)
        self.lighting_votes = WeightedVotePool()
        self.color_votes = WeightedVotePool()
        
        # Seed with reference if available for this scene
        self._seed_from_reference()
    
    def _seed_from_reference(self):
        """
        If reference sheet exists for this scene's costumes, seed as high-weight vote
        """
        for char_id, ref_id in self.scene.character_costumes.items():
            if ref_id in self.references:
                ref = self.references[ref_id]
                
                # Add reference as a "super vote" with weight 10
                self.wardrobe_votes[char_id].add_vote(
                    attribute="costume_primary",
                    value=ref.costume_primary_hex,
                    weight=10.0,  # Reference counts as 10 regular votes
                    source="reference_sheet"
                )
    
    def add_observation(
        self, 
        frame_id: str,
        observation: CharacterObservation,
        frame_position: int,  # Position within scene
        total_frames: int     # Total frames in scene
    ):
        """
        Add observation with computed weight
        """
        char_id = observation.character_id
        
        for attr_name, attr_obs in observation.get_visible_attributes():
            # Compute vote weight
            weight = self._compute_weight(
                attr_obs,
                frame_position,
                total_frames
            )
            
            if weight > 0:
                self.wardrobe_votes[char_id].add_vote(
                    attribute=attr_name,
                    value=attr_obs.value,
                    weight=weight,
                    source=frame_id
                )
    
    def _compute_weight(
        self,
        obs: AttributeObservation,
        position: int,
        total: int
    ) -> float:
        """
        Compute vote weight based on:
        - Visibility
        - Confidence  
        - Recency (later frames slightly favored)
        """
        # Base weight from visibility × confidence
        base = obs.visibility * obs.confidence
        
        if base < 0.3:
            return 0.0  # Don't vote if too uncertain
        
        # Recency factor (frames later in scene get slight boost)
        # This prevents early frames from dominating if there's a mid-scene change
        recency = 0.8 + (0.4 * position / total)  # 0.8 to 1.2
        
        return base * recency
    
    def get_consensus(self, char_id: str, attribute: str) -> ConsensusResult:
        """
        Get consensus for a specific attribute
        """
        pool = self.wardrobe_votes[char_id]
        return pool.compute_consensus(attribute)


class WeightedVotePool:
    """
    Weighted voting with perceptual thresholds
    """
    
    def __init__(self):
        self.votes: dict[str, list[Vote]] = defaultdict(list)
    
    def add_vote(self, attribute: str, value: Any, weight: float, source: str):
        self.votes[attribute].append(Vote(value, weight, source))
    
    def compute_consensus(self, attribute: str) -> ConsensusResult:
        votes = self.votes.get(attribute, [])
        
        if not votes:
            return ConsensusResult(value=None, confidence=0, source="none")
        
        # Group votes by VALUE (using perceptual similarity for colors)
        value_groups = self._group_by_similarity(votes)
        
        # Find winning group
        best_group = max(value_groups, key=lambda g: g.total_weight)
        
        total_weight = sum(v.weight for v in votes)
        confidence = best_group.total_weight / total_weight if total_weight > 0 else 0
        
        return ConsensusResult(
            value=best_group.canonical_value,
            confidence=confidence,
            vote_count=len(best_group.votes),
            total_votes=len(votes),
            dissenting_sources=[v.source for v in votes if v not in best_group.votes]
        )
    
    def _group_by_similarity(self, votes: list[Vote]) -> list[VoteGroup]:
        """
        Group votes that are perceptually similar
        (e.g., #5B7A8A and #5C7B8B are "same" color)
        """
        groups = []
        
        for vote in votes:
            matched = False
            
            for group in groups:
                if self._is_similar(vote.value, group.canonical_value):
                    group.add(vote)
                    matched = True
                    break
            
            if not matched:
                groups.append(VoteGroup(vote))
        
        return groups
    
    def _is_similar(self, value1: Any, value2: Any) -> bool:
        """
        Perceptual similarity check
        """
        # For hex colors, use Delta E
        if self._is_hex_color(value1) and self._is_hex_color(value2):
            delta_e = self._compute_delta_e(value1, value2)
            return delta_e < 15  # Within perceptual threshold
        
        # For strings, exact match (could add fuzzy matching)
        return value1 == value2
    
    def _compute_delta_e(self, hex1: str, hex2: str) -> float:
        """
        Compute perceptual color difference (CIE Delta E)
        """
        # Convert hex to LAB color space
        lab1 = self._hex_to_lab(hex1)
        lab2 = self._hex_to_lab(hex2)
        
        # Euclidean distance in LAB space
        return math.sqrt(
            (lab1[0] - lab2[0])**2 +
            (lab1[1] - lab2[1])**2 +
            (lab1[2] - lab2[2])**2
        )
```

### Perceptual Thresholds

```python
PERCEPTUAL_THRESHOLDS = {
    "color": {
        "exact_match": 5,      # ΔE < 5: Same color
        "close_match": 15,     # ΔE < 15: Very similar, acceptable
        "noticeable": 30,      # ΔE < 30: Noticeable but minor
        "significant": 50,     # ΔE >= 30: Clearly different
    },
    "position": {
        "static": 0.02,        # < 2% frame movement = static
        "minor": 0.05,         # < 5% = minor adjustment
        "moderate": 0.15,      # < 15% = moderate movement
        "major": 0.15,         # >= 15% = major movement
    },
    "expression": {
        "same": ["serene", "calm", "neutral"],  # Grouped as similar
        "positive": ["smiling", "happy", "amused"],
        "negative": ["frowning", "sad", "angry"],
        "intense": ["shocked", "terrified", "ecstatic"],
    }
}

def is_perceptually_same(attr_type: str, value1: Any, value2: Any) -> bool:
    """
    Determine if two values are perceptually the same
    """
    thresholds = PERCEPTUAL_THRESHOLDS.get(attr_type)
    
    if attr_type == "color":
        delta_e = compute_delta_e(value1, value2)
        return delta_e < thresholds["close_match"]
    
    elif attr_type == "expression":
        # Check if both in same expression group
        for group_name, group_values in thresholds.items():
            if value1 in group_values and value2 in group_values:
                return True
        return value1 == value2
    
    else:
        return value1 == value2
```

---

## Layer 4: Intent-Classified Conflicts

### Conflict Classification

```python
@dataclass
class IntentClassifiedConflict:
    """
    Conflict with intent classification
    """
    frame_id: str
    entity: str
    attribute: str
    
    expected: Any
    observed: Any
    
    # The key addition
    intent: str  # "ERROR", "INTENTIONAL", "AMBIGUOUS"
    intent_reasoning: str
    
    # Severity (only matters if intent == ERROR)
    severity: Optional[str] = None  # "critical", "high", "medium", "low"
    
    # Edit guidance
    edit_required: bool = False
    edit_suggestion: Optional[str] = None
    
    # Source of classification
    classified_by: str = "system"  # "system", "narrative_checkpoint", "human"


class IntentClassifier:
    """
    Classify conflicts as errors vs intentional changes
    """
    
    def classify(
        self,
        conflict: RawConflict,
        narrative_context: NarrativeCheckpoint,
        scene_context: SceneSegment
    ) -> IntentClassifiedConflict:
        """
        Determine if a detected difference is an error or intentional
        """
        
        # Check 1: Is this an expected change from narrative checkpoint?
        for expected in narrative_context.expected_changes:
            if self._matches_expected_change(conflict, expected):
                return IntentClassifiedConflict(
                    **conflict.to_dict(),
                    intent="INTENTIONAL",
                    intent_reasoning=expected.narrative_reason,
                    edit_required=False
                )
        
        # Check 2: Is this a scene boundary change?
        if self._is_scene_boundary_change(conflict, scene_context):
            return IntentClassifiedConflict(
                **conflict.to_dict(),
                intent="INTENTIONAL",
                intent_reasoning="Scene transition - new scene context",
                edit_required=False
            )
        
        # Check 3: Is this within perceptual threshold?
        if self._within_perceptual_threshold(conflict):
            return IntentClassifiedConflict(
                **conflict.to_dict(),
                intent="INTENTIONAL",  # Or could be "ACCEPTABLE"
                intent_reasoning="Within perceptual tolerance",
                edit_required=False
            )
        
        # Check 4: Is this a required continuity violation?
        for required in narrative_context.required_continuity:
            if self._violates_requirement(conflict, required):
                return IntentClassifiedConflict(
                    **conflict.to_dict(),
                    intent="ERROR",
                    intent_reasoning=f"Violates required continuity: {required.reason}",
                    severity=self._compute_severity(conflict),
                    edit_required=True,
                    edit_suggestion=self._generate_edit_suggestion(conflict, required)
                )
        
        # Check 5: Does this contradict reference sheet?
        if self._contradicts_reference(conflict):
            return IntentClassifiedConflict(
                **conflict.to_dict(),
                intent="ERROR",
                intent_reasoning="Does not match character reference sheet",
                severity="critical",
                edit_required=True
            )
        
        # Default: Flag as ambiguous for human review
        return IntentClassifiedConflict(
            **conflict.to_dict(),
            intent="AMBIGUOUS",
            intent_reasoning="Unable to determine intent - requires human review",
            edit_required=False  # Don't auto-edit ambiguous cases
        )
    
    def _within_perceptual_threshold(self, conflict: RawConflict) -> bool:
        """
        Check if difference is too small to matter
        """
        if conflict.attribute.endswith("_color") or conflict.attribute.endswith("_hex"):
            delta_e = compute_delta_e(conflict.expected, conflict.observed)
            return delta_e < 15
        
        return False
```

---

## Full Pipeline Integration

```python
async def run_robust_evaluation(
    frames: list[Frame],
    script: str,
    reference_sheets: dict,
    analyzer  # Isaac
    narrator  # Grok
) -> EvaluationResult:
    """
    Complete robust evaluation pipeline
    """
    
    # ═══════════════════════════════════════════════════════════════
    # PHASE 0: SCENE SEGMENTATION
    # ═══════════════════════════════════════════════════════════════
    
    segmenter = SceneSegmenter()
    scenes = segmenter.segment_from_script(script, frames)
    
    print(f"Segmented into {len(scenes)} scenes")
    
    # ═══════════════════════════════════════════════════════════════
    # PHASE 1: FORWARD PASS (per scene)
    # ═══════════════════════════════════════════════════════════════
    
    all_analyses = {}
    all_checkpoints = {}
    
    for scene in scenes:
        scene_frames = [f for f in frames if f.frame_id in scene.frame_ids]
        
        # Initialize scene-scoped consensus
        consensus = SceneScopedConsensus(scene, reference_sheets)
        
        analyses = []
        checkpoints = []
        
        for i, frame in enumerate(scene_frames):
            # Get previous frame for motion tracking
            prev_frame = scene_frames[i-1] if i > 0 else None
            
            # Isaac extraction with visibility
            analysis = await analyzer.extract_with_visibility(
                frame=frame,
                previous_frame=prev_frame,
                shot_type_hint=None  # Isaac will classify
            )
            analyses.append(analysis)
            
            # Add to scene consensus
            for char_obs in analysis.characters:
                consensus.add_observation(
                    frame_id=frame.frame_id,
                    observation=char_obs,
                    frame_position=i,
                    total_frames=len(scene_frames)
                )
            
            # Narrative checkpoint every 3 frames
            if (i + 1) % 3 == 0 or i == len(scene_frames) - 1:
                window_start = max(0, i - 2)
                window_analyses = analyses[window_start:i+1]
                
                checkpoint = await narrator.generate_checkpoint(
                    scene=scene,
                    script=script,
                    frame_analyses=window_analyses,
                    frame_range=(window_start, i)
                )
                checkpoints.append(checkpoint)
        
        all_analyses[scene.scene_id] = {
            "analyses": analyses,
            "consensus": consensus
        }
        all_checkpoints[scene.scene_id] = checkpoints
    
    # ═══════════════════════════════════════════════════════════════
    # PHASE 2: BACKWARD PASS + CONFLICT DETECTION
    # ═══════════════════════════════════════════════════════════════
    
    classifier = IntentClassifier()
    all_conflicts = []
    
    for scene in reversed(scenes):
        scene_data = all_analyses[scene.scene_id]
        consensus = scene_data["consensus"]
        analyses = scene_data["analyses"]
        checkpoints = all_checkpoints[scene.scene_id]
        
        for i in range(len(analyses) - 1, -1, -1):
            analysis = analyses[i]
            
            # Find applicable narrative checkpoint
            checkpoint = find_checkpoint_for_frame(checkpoints, i)
            
            # Detect conflicts against scene consensus
            raw_conflicts = detect_conflicts(
                analysis,
                consensus,
                reference_sheets
            )
            
            # Classify each conflict
            for conflict in raw_conflicts:
                classified = classifier.classify(
                    conflict=conflict,
                    narrative_context=checkpoint,
                    scene_context=scene
                )
                all_conflicts.append(classified)
    
    # ═══════════════════════════════════════════════════════════════
    # PHASE 3: GENERATE OUTPUTS
    # ═══════════════════════════════════════════════════════════════
    
    # Filter to only errors (not intentional or ambiguous)
    errors = [c for c in all_conflicts if c.intent == "ERROR"]
    ambiguous = [c for c in all_conflicts if c.intent == "AMBIGUOUS"]
    intentional = [c for c in all_conflicts if c.intent == "INTENTIONAL"]
    
    # Generate edit manifest for errors only
    edit_manifest = generate_edit_manifest(errors)
    
    # Generate review queue for ambiguous
    review_queue = generate_review_queue(ambiguous)
    
    return EvaluationResult(
        scenes=scenes,
        total_frames=len(frames),
        conflicts={
            "errors": errors,
            "ambiguous": ambiguous,
            "intentional": intentional
        },
        edit_manifest=edit_manifest,
        review_queue=review_queue,
        summary=generate_summary(errors, ambiguous, intentional)
    )
```

---

## Output: Intent-Classified Conflict Log

```yaml
conflict_log:
  production: "Beta Test"
  scenes_analyzed: 2
  total_frames: 8
  
  summary:
    total_differences_detected: 24
    classified_as_error: 12
    classified_as_intentional: 8
    classified_as_ambiguous: 4
    
  # These need fixing
  errors:
    - frame_id: "4_2"
      entity: "CHAR_MEI"
      attribute: "costume_primary_color"
      expected: "#5B7A8A"
      observed: "#8B0000"
      intent: "ERROR"
      intent_reasoning: "Does not match character reference sheet"
      severity: "critical"
      edit_required: true
      
    - frame_id: "4_2"
      entity: "CHAR_MEI"
      attribute: "earrings"
      expected: "blue teardrop #4A6B7C"
      observed: "green jade #50C878"
      intent: "ERROR"
      intent_reasoning: "Does not match character reference sheet"
      severity: "high"
      edit_required: true
  
  # These are fine — intentional changes
  intentional:
    - frame_id: "5_3"
      entity: "CHAR_MEI"
      attribute: "expression"
      expected: "composed"
      observed: "distressed"
      intent: "INTENTIONAL"
      intent_reasoning: "Script indicates emotional breakdown in this beat"
      edit_required: false
      
    - frame_id: "5_2"
      entity: "CHAR_MEI"
      attribute: "hair_style"
      expected: "updo"
      observed: "loose"
      intent: "INTENTIONAL"
      intent_reasoning: "Script describes hair coming down during seduction scene"
      edit_required: false
  
  # Need human review
  ambiguous:
    - frame_id: "4_8"
      entity: "CHAR_MEI"
      attribute: "lip_artifact"
      expected: "clean"
      observed: "possible text overlay"
      intent: "AMBIGUOUS"
      intent_reasoning: "Could be artifact or intentional beauty mark"
      edit_required: false
      review_note: "Human should verify if this is a generation artifact"
```

---

## Cost Update

```
ROBUST SYSTEM:
────────────────────────────────────────────────────
Scene segmentation (1 call)                    $0.02
Isaac extraction (200 × visibility-aware)      $0.40
Grok narrative (66 checkpoints)                $0.25
Conflict detection + classification            $0.20
Backward pass refinement                       $0.40
Edit manifest generation                       $0.10
Seedream edits (~80 actual errors)             $3.20  ← FEWER because we filter intentional
Verification                                   $0.50
Reserve                                        $0.93
                                    ──────────────
                                    Total:    $6.00

SAVINGS vs naive system: ~$4.00 (fewer false positive edits)
```

---

This is the robust version. The key additions:

1. **Scene boundaries** — Context resets between scenes
2. **Visibility scoring** — Only vote on what you can actually see
3. **Shot type awareness** — Close-ups don't vote on costume
4. **Perceptual thresholds** — Close enough = match
5. **Scene-scoped consensus** — Don't let scene 1 outvote scene 5
6. **Narrative checkpoints** — Know what SHOULD change
7. **Intent classification** — ERROR vs INTENTIONAL vs AMBIGUOUS
8. **Motion tracking** — Detect frozen or jumping motion

Want me to write out the actual prompts for the enhanced Isaac extraction and Grok narrative checkpoints?
