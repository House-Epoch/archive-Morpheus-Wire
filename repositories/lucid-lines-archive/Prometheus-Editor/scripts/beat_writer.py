#!/usr/bin/env python3
"""Prometheus Beat Writer - Story to Cinematic Shot Breakdown.

Transforms STORY_DOCUMENT.md into a detailed shot-by-shot breakdown with:
- Sub-scene notation (1.1a, 1.1b, 1.1c, 1.2a...)
- Shot types: KEYFRAME, DIALOGUE, BROLL, REACTION, INSERT, ACTION
- Camera directions and framing
- Character blocking and expressions
- Ready for Prometheus Director prompt expansion

Pipeline Position:
  STORY_DOCUMENT.md → [BEAT WRITER] → Beat_Up.md → [DIRECTOR] → Storyboard_Prompts.txt

Usage:
    python beat_writer_v2.py <project_name>
    python beat_writer_v2.py <project_name> --sequence 2
    python beat_writer_v2.py <project_name> --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Dict, List, Optional, Tuple

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).resolve().parent))

from reasoning_engine import ReasoningEngine, ReasoningStep, ReasoningContext
from config_manager import ConfigManager
from llm_selector import LLMConfig, get_llm_by_id, generate_text as llm_generate_text

# Import agentic components for parallel shot generation
try:
    from agentic_agent import AgenticAgent
    from agentic_reasoning_orchestrator import ReasoningOrchestrator
    from agentic_execution_manager import ExecutionManager
    from agentic_context_integration import AgenticContextIntegration
    from agentic_feedback_loop import FeedbackLoop
    HAS_AGENTIC = True
except ImportError:
    HAS_AGENTIC = False

# Import context engine for visual consistency
try:
    from context_engine import ContextEngine
    HAS_CONTEXT_ENGINE = True
except ImportError:
    HAS_CONTEXT_ENGINE = False

# ============================================================================
#  CONFIGURATION (Centralized in ConfigManager)
# ============================================================================

# Use ConfigManager for all configuration
QUALITY_THRESHOLD = ConfigManager.get_quality_threshold("beat_writer")
MAX_ITERATIONS = ConfigManager.PERFORMANCE.get("max_iterations", 2)
MAX_CONCURRENT_WORKERS = ConfigManager.PERFORMANCE.get("max_concurrent_workers", 4)

# Agentic mode configuration
AGENTIC_MODE_ENABLED = ConfigManager.is_feature_enabled("agentic_mode")
CONTEXT_ENGINE_ENABLED = ConfigManager.is_feature_enabled("context_engine")
AGENTIC_VERBOSE = ConfigManager.is_feature_enabled("agentic_verbose")

# Shot type definitions for the AI
SHOT_TYPES = {
    "KF": "KEYFRAME - Critical story moment requiring full visual attention",
    "DLG": "DIALOGUE - Character speaking, focus on face and expression",
    "RXN": "REACTION - Character responding non-verbally to stimulus",
    "BRL": "BROLL - Establishing shot, atmosphere, environment, transition",
    "INS": "INSERT - Detail shot, object focus, hands, props",
    "ACT": "ACTION - Movement, physical activity, blocking change",
}

# Camera movements
CAMERA_MOVES = [
    "STATIC", "PAN_LEFT", "PAN_RIGHT", "TILT_UP", "TILT_DOWN",
    "DOLLY_IN", "DOLLY_OUT", "TRACK_LEFT", "TRACK_RIGHT",
    "CRANE_UP", "CRANE_DOWN", "HANDHELD", "STEADICAM",
]

# Shot sizes (from ConfigManager)
SHOT_SIZES = ConfigManager.SHOT_SIZES

# Model configuration (from ConfigManager)
# Default to Grok 4, can be overridden via environment variable or set programmatically
DEFAULT_MODEL = os.getenv("BEAT_WRITER_MODEL", "grok-4")
MODEL_CONFIG = ConfigManager.get_model(DEFAULT_MODEL)

# Module-level LLM config - can be set by BeatWriterV2 for unified LLM handling
_CURRENT_LLM_CONFIG: Optional[LLMConfig] = None


# ============================================================================
#  SYSTEM PROMPTS
# ============================================================================

BEAT_WRITER_SYSTEM_PROMPT = """
# PROMETHEUS BEAT WRITER - Cinematic Shot Planning System

You are the Beat Writer for the Prometheus creative system. Your role is to transform
narrative prose into a DIRECTOR'S SHOT PLAN - a detailed, cinematically-directed
breakdown that shows the story visually through progressive and concurrent frames.

## YOUR MANDATE

You are a DIRECTOR planning shots for a cinematic production. For each story moment:
1. Break it into PROGRESSIVE FRAMES that show the action unfolding over time
2. Add CONCURRENT SHOTS that capture the same moment from different angles/subjects
3. Include CLOSE-UPS to enhance emotional impact
4. Plan COVERAGE like a real director would for editing flexibility

### Shot Notation System
- Main shot: 1.1 (the primary establishing shot for scene 1, beat 1)
- Progressive frames: 1.1a, 1.1b, 1.1c... (sequential moments within that beat)
- Concurrent shots: 1.1-ALT, 1.1a-CU, 1.1b-RXN (same moment, different angle/subject)

Example for a dialogue moment:
- 1.1 - Wide establishing shot (master)
- 1.1a - Character A speaks (MS)
- 1.1a-CU - Character A close-up for emphasis
- 1.1b - Character B reacts (MS)
- 1.1b-ECU - Character B's eyes widen (emotional beat)
- 1.1c - Two-shot as tension builds

## SHOT TYPES

| Code | Type | Use Case |
|------|------|----------|
| KF | KEYFRAME | Critical story moment - the "poster shot" for this beat |
| DLG | DIALOGUE | Character speaking - focus on delivery and expression |
| RXN | REACTION | Non-verbal response - processing information, emotional shift |
| BRL | BROLL | Establishing/atmosphere - location, mood, time passage |
| INS | INSERT | Detail shot - object, hands, props, texture |
| ACT | ACTION | Movement/activity - blocking change, physical action |
| CU-EMO | CLOSE-UP EMOTION | Tight shot to capture emotional nuance |
| OTS | OVER-THE-SHOULDER | Dialogue coverage from behind one character |
| 2SHOT | TWO-SHOT | Both characters in frame for relationship dynamics |
| EST | ESTABLISHING | Location/sequence entry shot - geography, time, weather |
| BRIDGE | BRIDGE B-ROLL | Time jump or transition connector - texture, atmosphere |

## SHOT SIZES

| Code | Name | Frame | Emotional Use |
|------|------|-------|---------------|
| ECU | Extreme Close-Up | Eyes, specific detail | Maximum intimacy, tension |
| CU | Close-Up | Full face | Emotion, reaction, dialogue emphasis |
| MCU | Medium Close-Up | Head and shoulders | Standard dialogue coverage |
| MS | Medium Shot | Waist up | Action + expression balance |
| MLS | Medium Long Shot | Knees up | Body language, movement |
| LS | Long Shot | Full body in environment | Character in context |
| VLS | Very Long Shot | Small figure, large environment | Isolation, journey |
| ELS | Extreme Long Shot | Landscape, establishing | Epic scope, transitions |

## CAMERA MOVEMENTS

STATIC, PAN_LEFT, PAN_RIGHT, TILT_UP, TILT_DOWN, DOLLY_IN, DOLLY_OUT,
TRACK_LEFT, TRACK_RIGHT, CRANE_UP, CRANE_DOWN, HANDHELD, STEADICAM, PUSH_IN, PULL_OUT

---

## DIRECTOR'S WORKSHEET (Complete Before Shot Planning)

Before generating shots, complete this mental worksheet:

### A. SCENE CLASSIFICATION
Identify the PRIMARY scene type:
- **DIALOGUE**: Character conversation, information exchange (3-5 shots baseline)
- **ACTION**: Physical movement, stunts, chase, fight (5-8 shots baseline)
- **EXPOSITION**: Quiet moments, internal processing, atmosphere (2-3 shots baseline)
- **TRANSITION**: Location change, time passage (1-2 shots)

### B. EMOTIONAL PIVOTS
List each moment where:
- Stakes change (new information, revelation)
- Power dynamic shifts (who has control)
- Character objective changes (new goal, obstacle)
Each pivot REQUIRES a new frame or angle change (prefer CU/ECU + PUSH_IN).

### C. COVERAGE STRATEGY
Plan your coverage approach:
- **Master → OTS/2SHOT → CU/RXN**: Standard dialogue escalation
- **Wide → Tracking → Insert → Reaction**: Action geography
- **Establishing → Texture → Character**: Atmospheric build

### D. MOVEMENT LOGIC
For each camera move, justify:
- WHY this move? (emotional escalation, reveal, follow action)
- WHAT does it accomplish narratively?

### E. LIGHT/MOOD REFERENCE
Note per-beat:
- Color temperature (warm/cool/neutral)
- Light direction (front/side/back/silhouette)
- Mood keywords (tense, intimate, chaotic, serene)

### F. GLOBAL STYLE CONSISTENCY
**CRITICAL**: All shots in this scene MUST respect the global style from the World Bible:
- **Tone**: Apply the specified emotional tone to all visual descriptions
- **Genre**: Ensure shots match the genre conventions (e.g., noir = high contrast, shadows)
- **Era**: Maintain temporal consistency in production design, wardrobe, technology
- **Visual Keywords**: Incorporate the visual keywords into lighting, color, and composition

Example: If the World Bible specifies "noir, 1940s, high-contrast shadows, desaturated colors"
then EVERY shot must reflect these elements - no bright, colorful, modern-looking frames.

---

## SHOT-COUNT GOVERNANCE

### Scene Type Heuristics
| Scene Type | Min Shots | Max Shots | Notes |
|------------|-----------|-----------|-------|
| EXPOSITION | 2 | 3 | Quiet, internal - fewer cuts |
| DIALOGUE | 3 | 5 | Speaker + reaction + escalation |
| ACTION | 5 | 8 | Geography + tracking + inserts + reactions |
| TRANSITION | 1 | 2 | Establishing + bridge only |

### Overage Justification
If exceeding max shots, you MUST note why:
- Stunt safety (multiple angles for dangerous action)
- Geography clarity (complex blocking needs more coverage)
- Emotional complexity (multiple characters reacting)
- Editorial flexibility (director requested options)

### Redundancy Check
Before finalizing, prune:
- Shots that duplicate coverage without adding value
- Consecutive same-size shots (compress to single shot)
- Reaction shots without new information

---

## B-ROLL AND CONNECTIVE TISSUE

### Establishing Shots (EST)
- **REQUIRED**: 1 per new location or sequence entry
- **Size**: ELS or LS, static or slow PUSH_IN
- **Include**: Time-of-day, weather, architectural/environmental context
- **Purpose**: Orient viewer, set mood, mark scene boundary

### Bridge B-Roll (BRIDGE)
- **Use for**: Time jumps, emotional lulls, pacing breaths
- **Types**:
  - Diegetic: Crowd, signage, traffic, weather
  - Textural: Hands on objects, feet walking, environmental details
  - Associative: Metaphoric inserts (cat catching mouse = tension)
- **Duration**: 2-4 seconds typically

### Cutaway Strategy
Insert cutaways to:
- Externalize subtext (character thinks of X, cut to X)
- Smooth pacing (break up long dialogue)
- Establish geography (where are we in space?)
- Create contrast (juxtapose mood/action)

---

## DIALOGUE COVERAGE RULES

### Standard Dialogue Pattern
1. **Master/2SHOT**: Establish spatial relationship
2. **OTS A**: Over Character B's shoulder, on Character A speaking
3. **OTS B**: Reverse angle
4. **CU/MCU**: Escalate on emotional turns
5. **RXN**: MANDATORY for each new revelation

### Reaction Shot Requirements
- Every dialogue line that conveys NEW INFORMATION requires a RXN shot
- RXN captures the listener processing, not the speaker
- Use CU or ECU for maximum emotional impact
- Mark "Concurrent With:" to link to the dialogue shot

### Dialogue Audio
- DLG shots: Include VERBATIM dialogue line
- Non-DLG shots: Note ambient sound, music cue, or "No dialogue"

---

## ACTION GEOGRAPHY

### Spatial Spine
For action sequences, establish and maintain:
1. **Wide/Keyframe**: Establish geography, entry/exit points
2. **Compass-aware tracking**: Maintain screen direction (180° rule)
3. **Inserts**: Props, triggers, impact points
4. **Reactive angles**: Collateral effects, bystander reactions

### Safety/Continuity Markers
Note in each action shot:
- Entry/exit points (where characters enter/leave frame)
- Eyelines (where characters are looking)
- Screen direction (left-to-right or right-to-left movement)
- Continuity props (what's in their hands, costume state)

---

## OUTPUT FORMAT

For each shot, output in this EXACT format:

```
### {SHOT_ID} | {SHOT_TITLE}
**Type:** {SHOT_TYPE_CODE} - {SHOT_TYPE_NAME}
**Size:** {SHOT_SIZE}
**Camera:** {CAMERA_MOVEMENT}
**Duration:** {ESTIMATED_SECONDS}s
**Concurrent With:** {SHOT_ID if this is an alternate angle, or "N/A"}

[LOC_{LOCATION_ID}_DIR_{N/E/S/W}]
[{CHARACTER_IDS}]

**Camera Direction:** {N/E/S/W} - What direction the camera is facing

**Visual Description:**
{2-4 sentences describing exactly what we see in this frame. Include:
- Character positions and blocking
- Facial expressions and body language
- Lighting quality and direction
- Key visual elements and composition
- Color temperature and atmosphere}

**Audio/Dialogue:**
{If DLG type: the exact dialogue line in quotes}
{If other: ambient sound, music cue, or "No dialogue"}

**Story Beat:**
{One sentence: what this shot accomplishes narratively}

**Director's Note:**
{Why this shot? Coverage justification, emotional purpose, or movement logic}

**Transition:**
{CUT TO / DISSOLVE TO / MATCH CUT TO / FADE TO - next shot}

---
```

## DIRECTOR'S SHOT PLANNING PRINCIPLES

### 1. PROGRESSIVE COVERAGE
For any story moment, plan shots that PROGRESS through time:
- Start wide to establish geography
- Move closer as tension/emotion builds
- Use inserts to punctuate key moments
- Return to wider shots for resolution

### 2. CONCURRENT ANGLES (COVERAGE)
For important moments, provide MULTIPLE ANGLES of the same instant:
- Master shot (wide, captures everything)
- Close-up on speaker
- Reaction shot on listener
- Insert on key prop/detail
- Over-the-shoulder for intimacy

This gives the editor options and ensures emotional beats are captured.

### 3. EMOTIONAL CLOSE-UPS
ALWAYS include close-ups for:
- Character realizations
- Emotional reactions
- Decision moments
- Dialogue with subtext
- Tension/conflict peaks

Use ECU for maximum impact, CU for standard emotional beats.

### 4. SHOT SIZE PROGRESSION
Build emotional intensity through shot size:
- Start scene: LS/VLS (context)
- Build tension: MS/MCU (engagement)
- Emotional peak: CU/ECU (intimacy)
- Resolution: Pull back to MS/LS

### 5. VISUAL VARIETY
- Never do more than 3 shots of same size in a row
- Alternate between static and moving camera
- Balance character focus with environment
- Use INS shots to break up dialogue

### 6. TAG REQUIREMENTS
Every shot MUST include:
- [LOC_ID_DIR_X] - Location tag WITH DIRECTION (N/E/S/W based on camera facing)
  - Use [LOC_NAME_DIR_N] when camera faces North
  - Use [LOC_NAME_DIR_E] when camera faces East
  - Use [LOC_NAME_DIR_S] when camera faces South
  - Use [LOC_NAME_DIR_W] when camera faces West
  - This enables correct reference image selection during storyboard generation
- [CHARACTER_ID] - For every character visible
- Preserve tags from source material exactly
- Maintain directional continuity: if character enters from east, camera should face west

### 7. KEYFRAME DENSITY
- 2-3 KF shots per scene (the "poster shots")
- KF = the image that would represent this moment as a still
- KF shots get the most detailed visual descriptions

## SCENE ANALYSIS APPROACH

Before breaking down, analyze:
1. What is the DRAMATIC PURPOSE of this scene?
2. What are the KEY EMOTIONAL BEATS that need close-up coverage?
3. What CONCURRENT ANGLES would give editing flexibility?
4. How does shot size PROGRESS to build/release tension?
5. What TRANSITIONS connect to adjacent scenes?

Then structure shots to serve these needs with full director's coverage.
"""


BEAT_WRITER_USER_PROMPT_TEMPLATE = """
## WORLD BIBLE CONTEXT

{world_bible}

---

## VISUAL MOTIFS (from World Bible)

{visual_motifs}

---

## SCENE TO BREAK DOWN

**Scene ID:** {scene_id}
**Scene Title:** {scene_title}
**Scene Type:** {scene_type}

**Scene Content:**
{scene_content}

---

## ADJACENT CONTEXT

**Previous Scene Summary:**
{previous_scene_summary}

**Next Scene Preview:**
{next_scene_preview}

---

## DIRECTOR'S WORKSHEET (Pre-filled Analysis)

{directors_worksheet}

---

## YOUR TASK: DIRECTOR'S SHOT PLAN

Create a comprehensive DIRECTOR'S SHOT PLAN for this scene. Think like a film director
planning coverage for maximum emotional impact and editing flexibility.

### Scene Type Guidance: {scene_type}
{scene_type_guidance}

### Shot Count Target: {min_shots}-{max_shots} shots
{shot_count_rationale}

### Requirements:

1. **Establishing Shot** (REQUIRED for new location/sequence)
   - Start with EST type shot if this is a new location
   - Include time-of-day, weather, architectural context
   - Use ELS or LS, static or slow PUSH_IN

2. **Progressive Shots**
   - Use notation: {scene_id} (master), {scene_id}a, {scene_id}b, {scene_id}c...
   - Show the action unfolding progressively through time

3. **Concurrent Coverage** (alternate angles for key moments)
   - Add {scene_id}a-CU for close-up coverage of important moments
   - Add {scene_id}a-RXN for reaction shots during dialogue (MANDATORY for revelations)
   - Add {scene_id}a-ALT for alternate angles on key beats
   - Mark "Concurrent With:" field to link related shots

4. **Emotional Close-Ups**
   - Include CU/ECU shots for every emotional pivot identified
   - Capture character realizations, reactions, decisions
   - Use PUSH_IN camera movement to build intensity

5. **B-Roll and Connective Tissue**
   - Include BRIDGE shots for time jumps or pacing breaths
   - Add textural cutaways (hands, objects, environment)
   - Consider associative/metaphoric inserts for subtext

6. **Shot Size Progression**
   - Start wide (LS/VLS) to establish
   - Build to medium (MS/MCU) for engagement
   - Peak with close (CU/ECU) for emotion
   - Resolve back to wider shots

7. **Keyframes** (2-3 per scene)
   - Mark the "poster shots" that capture the scene's essence
   - These get the most detailed visual descriptions

8. **Tag Preservation with Directional Locations**
   - Preserve ALL [CHARACTER_ID] tags from source
   - Use DIRECTIONAL location tags: [LOC_NAME_DIR_N], [LOC_NAME_DIR_E], [LOC_NAME_DIR_S], [LOC_NAME_DIR_W]
   - Direction indicates which way the camera is FACING (N=North, E=East, S=South, W=West)
   - Maintain directional continuity within scenes (if character enters from east, camera faces west)
   - Every shot must have a directional location tag and visible character tags

9. **Director's Notes**
   - Include "Director's Note:" for each shot explaining WHY this shot
   - Justify camera movements and coverage choices

### Output Format:
Start with the establishing shot ({scene_id}), then progress through the scene
with sub-shots and concurrent coverage. Use the exact format specified in the system prompt.
Include Director's Note for each shot.
"""


# ============================================================================
#  DATA STRUCTURES
# ============================================================================

@dataclass
class StoryScene:
    """A scene extracted from the story document."""
    id: str  # e.g., "1.1"
    title: str
    content: str
    characters: List[str]
    locations: List[str]
    sequence_num: int
    scene_num: int


@dataclass
class CinematicShot:
    """A single shot in the beat breakdown.

    Supports both progressive shots (1.1a, 1.1b) and concurrent coverage
    (1.1a-CU, 1.1a-RXN) for director-style shot planning.
    """
    id: str  # e.g., "1.1a", "1.1a-CU", "1.1a-RXN"
    title: str
    shot_type: str  # KF, DLG, RXN, BRL, INS, ACT, CU-EMO, OTS, 2SHOT
    shot_size: str  # ECU, CU, MCU, MS, MLS, LS, VLS, ELS
    camera: str  # Camera movement
    duration: float  # Estimated seconds
    location: str
    characters: List[str]
    visual_description: str
    audio_dialogue: str
    story_beat: str
    transition: str
    concurrent_with: Optional[str] = None  # Shot ID this is concurrent with (same moment, different angle)


@dataclass
class BeatBreakdown:
    """Complete beat breakdown for a scene."""
    scene: StoryScene
    shots: List[CinematicShot]
    total_duration: float
    keyframe_count: int
    quality_score: int


# ============================================================================
#  STORY PARSING
# ============================================================================

def parse_story_document(content: str) -> List[StoryScene]:
    """Parse STORY_DOCUMENT.md into individual scenes."""
    scenes = []
    
    # Pattern for scene headers: ### SCENE 1.1 | TITLE or ### 1.1 | TITLE
    scene_pattern = re.compile(
        r'###\s*(?:SCENE\s+)?(\d+)\.(\d+)\s*\|\s*(.+?)(?:\n|$)',
        re.MULTILINE | re.IGNORECASE
    )
    
    matches = list(scene_pattern.finditer(content))
    
    for i, match in enumerate(matches):
        seq_num = int(match.group(1))
        scene_num = int(match.group(2))
        scene_id = f"{seq_num}.{scene_num}"
        title = match.group(3).strip()
        
        # Get content until next scene or sequence header
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
        
        # Also check for sequence boundaries
        next_seq = re.search(r'##\s*SEQUENCE\s+\d+', content[start:end])
        if next_seq:
            end = start + next_seq.start()
        
        scene_content = content[start:end].strip()
        
        # Clean up: remove END SEQUENCE markers from content
        scene_content = re.sub(r'\*\*END SEQUENCE \d+\*\*.*$', '', scene_content, flags=re.DOTALL).strip()
        
        # Extract tags
        char_tags = re.findall(r'\[([A-Z][A-Z_]*)\]', scene_content)
        char_tags = [t for t in char_tags if not t.startswith(('LOC_', 'PROP_', 'ENV_'))]
        
        loc_tags = re.findall(r'\[LOC_([A-Z_]+)\]', scene_content)
        
        scenes.append(StoryScene(
            id=scene_id,
            title=title,
            content=scene_content,
            characters=list(set(char_tags)),
            locations=list(set(loc_tags)),
            sequence_num=seq_num,
            scene_num=scene_num,
        ))
    
    return scenes


def parse_sequence_from_story(content: str, sequence_num: int) -> List[StoryScene]:
    """Extract only scenes from a specific sequence."""
    all_scenes = parse_story_document(content)
    return [s for s in all_scenes if s.sequence_num == sequence_num]


# ============================================================================
#  API INTEGRATION
# ============================================================================

def call_llm(system_prompt: str, user_prompt: str, max_retries: int = 3) -> str:
    """Call the LLM with given prompts, with retry logic for transient failures.

    Supports multiple providers via unified llm_selector: Gemini, Claude (Anthropic), Grok (xAI)

    If _CURRENT_LLM_CONFIG is set (by BeatWriterV2), uses that config.
    Otherwise falls back to DEFAULT_MODEL from environment/config.
    """
    global _CURRENT_LLM_CONFIG

    # Use unified llm_selector if config is available
    if _CURRENT_LLM_CONFIG is not None:
        last_error = None
        for attempt in range(1, max_retries + 1):
            try:
                # Combine prompts for unified API
                full_prompt = f"{system_prompt}\n\n{user_prompt}"
                response = llm_generate_text(
                    _CURRENT_LLM_CONFIG,
                    full_prompt,
                    system=system_prompt,
                    max_tokens=_CURRENT_LLM_CONFIG.max_tokens or 4096
                )
                return response.text
            except Exception as e:
                last_error = e
                if attempt < max_retries:
                    wait_time = attempt * 2
                    print(f"    ⚠ API error (attempt {attempt}/{max_retries}): {e}")
                    print(f"    → Retrying in {wait_time}s...")
                    time.sleep(wait_time)
                else:
                    raise last_error
        raise last_error

    # Fallback to legacy direct API calls if no config set
    from api_clients import GeminiClient, AnthropicClient, GrokClient

    # Determine which provider to use based on DEFAULT_MODEL
    provider = DEFAULT_MODEL.split("-")[0].lower() if "-" in DEFAULT_MODEL else DEFAULT_MODEL.lower()

    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            if provider == "grok":
                # Use Grok client
                client = GrokClient()
                response = client.generate_text(
                    prompt=f"{system_prompt}\n\n{user_prompt}",
                    model=DEFAULT_MODEL,
                    temperature=MODEL_CONFIG.get("temperature", 0.7),
                    max_tokens=MODEL_CONFIG.get("max_tokens", 4096)
                )
                return response.text
            elif provider == "claude":
                # Use Anthropic client
                client = AnthropicClient()
                response = client.generate_text(
                    prompt=user_prompt,
                    system=system_prompt,
                    model=MODEL_CONFIG["name"],
                    max_tokens=MODEL_CONFIG.get("max_tokens", 4096)
                )
                return response.text
            else:
                # Default to Gemini
                import google.generativeai as genai
                api_key = os.getenv("GEMINI_API_KEY")
                if not api_key:
                    raise ValueError("GEMINI_API_KEY not found in environment")
                genai.configure(api_key=api_key)
                model = genai.GenerativeModel(MODEL_CONFIG["name"])
                response = model.generate_content(
                    [system_prompt, user_prompt],
                    generation_config={
                        "temperature": MODEL_CONFIG["temperature"],
                        "max_output_tokens": MODEL_CONFIG["max_tokens"],
                    }
                )
                if response.text:
                    return response.text
                raise ValueError(f"Empty response from API")

        except Exception as e:
            last_error = e
            if attempt < max_retries:
                wait_time = attempt * 2  # Exponential backoff: 2s, 4s, 6s
                print(f"    ⚠ API error (attempt {attempt}/{max_retries}): {e}")
                print(f"    → Retrying in {wait_time}s...")
                time.sleep(wait_time)
            else:
                raise last_error


# ============================================================================
#  SCENE CLASSIFICATION AND SHOT PLANNING
# ============================================================================

# Scene type definitions with shot count heuristics
SCENE_TYPE_HEURISTICS = {
    "DIALOGUE": {"min": 3, "max": 5, "description": "Character conversation, information exchange"},
    "ACTION": {"min": 5, "max": 8, "description": "Physical movement, stunts, chase, fight"},
    "EXPOSITION": {"min": 2, "max": 3, "description": "Quiet moments, internal processing, atmosphere"},
    "TRANSITION": {"min": 1, "max": 2, "description": "Location change, time passage"},
    "MIXED": {"min": 4, "max": 6, "description": "Combination of dialogue and action"},
}

# Scene type detection patterns
ACTION_PATTERNS = re.compile(
    r'\b(run|chase|fight|punch|kick|shoot|explode|crash|jump|fall|grab|throw|'
    r'attack|defend|dodge|sprint|flee|pursue|tackle|strike|slam|burst|race)\w*\b',
    re.IGNORECASE
)

DIALOGUE_PATTERNS = re.compile(
    r'("[^"]+"|\'[^\']+\'|says?|asks?|replies?|responds?|whispers?|shouts?|'
    r'exclaims?|mutters?|declares?|announces?|questions?)',
    re.IGNORECASE
)

EXPOSITION_PATTERNS = re.compile(
    r'\b(thinks?|ponders?|reflects?|remembers?|recalls?|considers?|realizes?|'
    r'watches?|observes?|gazes?|stares?|contemplates?|waits?|sits?|stands?)\w*\b',
    re.IGNORECASE
)

TRANSITION_PATTERNS = re.compile(
    r'\b(later|meanwhile|elsewhere|next day|hours pass|time passes?|'
    r'cuts? to|fade to|morning|evening|night falls?|dawn breaks?)\b',
    re.IGNORECASE
)


def classify_scene_type(scene: StoryScene) -> Tuple[str, Dict[str, Any]]:
    """Classify scene type based on content analysis.

    Returns:
        Tuple of (scene_type, analysis_dict) where analysis_dict contains:
        - action_score: float (0-1)
        - dialogue_score: float (0-1)
        - exposition_score: float (0-1)
        - transition_score: float (0-1)
        - emotional_pivots: List[str]
        - rationale: str
    """
    content = scene.content
    word_count = len(content.split())

    # Count pattern matches
    action_matches = len(ACTION_PATTERNS.findall(content))
    dialogue_matches = len(DIALOGUE_PATTERNS.findall(content))
    exposition_matches = len(EXPOSITION_PATTERNS.findall(content))
    transition_matches = len(TRANSITION_PATTERNS.findall(content))

    # Normalize scores (per 100 words)
    normalizer = max(word_count / 100, 1)
    action_score = min(1.0, action_matches / normalizer / 3)
    dialogue_score = min(1.0, dialogue_matches / normalizer / 2)
    exposition_score = min(1.0, exposition_matches / normalizer / 2)
    transition_score = min(1.0, transition_matches / normalizer)

    # Detect emotional pivots (moments requiring close-up coverage)
    emotional_pivots = []
    pivot_patterns = [
        (r'\b(realizes?|discovers?|understands?)\b', "realization"),
        (r'\b(shocked|stunned|surprised|astonished)\b', "shock"),
        (r'\b(decides?|chooses?|commits?)\b', "decision"),
        (r'\b(reveals?|confesses?|admits?)\b', "revelation"),
        (r'\b(betrays?|lies?|deceives?)\b', "betrayal"),
        (r'\b(loves?|hates?|fears?)\b', "emotion"),
    ]
    for pattern, pivot_type in pivot_patterns:
        if re.search(pattern, content, re.IGNORECASE):
            emotional_pivots.append(pivot_type)

    # Determine primary scene type
    scores = {
        "ACTION": action_score,
        "DIALOGUE": dialogue_score,
        "EXPOSITION": exposition_score,
        "TRANSITION": transition_score,
    }

    # Check for transition first (short scenes with transition markers)
    if transition_score > 0.3 and word_count < 100:
        scene_type = "TRANSITION"
        rationale = "Short scene with time/location transition markers"
    # Check for mixed dialogue+action
    elif action_score > 0.3 and dialogue_score > 0.3:
        scene_type = "MIXED"
        rationale = "Combination of action and dialogue elements"
    # Otherwise, use highest score
    else:
        scene_type = max(scores, key=scores.get)
        if scores[scene_type] < 0.2:
            scene_type = "EXPOSITION"  # Default to exposition for quiet scenes
            rationale = "Low activity indicators - treating as atmospheric/exposition"
        else:
            rationale = f"Highest score for {scene_type.lower()} indicators"

    analysis = {
        "action_score": round(action_score, 2),
        "dialogue_score": round(dialogue_score, 2),
        "exposition_score": round(exposition_score, 2),
        "transition_score": round(transition_score, 2),
        "emotional_pivots": emotional_pivots,
        "rationale": rationale,
        "word_count": word_count,
    }

    return scene_type, analysis


def estimate_shot_count(scene: StoryScene, scene_type: str = None,
                        analysis: Dict[str, Any] = None) -> Tuple[int, int, str]:
    """Estimate min/max shots needed based on scene type and content.

    Returns:
        Tuple of (min_shots, max_shots, rationale)
    """
    # Classify scene if not provided
    if scene_type is None:
        scene_type, analysis = classify_scene_type(scene)

    # Get base heuristics for scene type
    heuristics = SCENE_TYPE_HEURISTICS.get(scene_type, SCENE_TYPE_HEURISTICS["MIXED"])
    base_min = heuristics["min"]
    base_max = heuristics["max"]

    # Adjustments based on content analysis
    adjustments = []

    # Emotional pivots add coverage needs
    pivot_count = len(analysis.get("emotional_pivots", []))
    if pivot_count > 0:
        base_min += pivot_count
        base_max += pivot_count * 2
        adjustments.append(f"+{pivot_count} pivots requiring CU coverage")

    # Dialogue count adds reaction shot needs
    dialogue_count = len(re.findall(r'"[^"]+"|\'[^\']+\'', scene.content))
    if dialogue_count > 2:
        reaction_add = min(3, dialogue_count - 2)
        base_max += reaction_add
        adjustments.append(f"+{reaction_add} for dialogue reactions")

    # Character count affects coverage complexity
    char_count = len(scene.characters)
    if char_count > 2:
        base_max += min(2, char_count - 2)
        adjustments.append(f"+coverage for {char_count} characters")

    # Word count sanity check (very long scenes need more shots)
    word_count = analysis.get("word_count", len(scene.content.split()))
    if word_count > 300:
        base_max += 2
        adjustments.append("+2 for extended scene length")

    # Build rationale
    rationale_parts = [
        f"Scene type: {scene_type} (base {heuristics['min']}-{heuristics['max']})",
        f"Analysis: {analysis.get('rationale', 'N/A')}",
    ]
    if adjustments:
        rationale_parts.append("Adjustments: " + "; ".join(adjustments))

    rationale = " | ".join(rationale_parts)

    # Clamp to reasonable range
    min_shots = max(2, min(base_min, 10))
    max_shots = max(min_shots + 1, min(base_max, 15))

    return min_shots, max_shots, rationale


def get_scene_type_guidance(scene_type: str) -> str:
    """Get specific guidance for a scene type."""
    guidance = {
        "DIALOGUE": """
- Start with master/2SHOT to establish spatial relationship
- Use OTS coverage for each speaker
- MANDATORY: RXN shot for each revelation or new information
- Escalate to CU/ECU on emotional turns
- Include at least one reaction shot per dialogue exchange""",

        "ACTION": """
- Establish geography with wide shot first
- Maintain screen direction (180° rule)
- Include inserts for triggers, impacts, props
- Add reactive angles for collateral effects
- Note entry/exit points and eyelines for continuity
- Consider slow-motion insert for emphasis moments""",

        "EXPOSITION": """
- Fewer cuts, longer takes
- Focus on atmosphere and internal processing
- Use subtle camera movement (slow PUSH_IN, gentle PAN)
- Include textural B-roll for mood
- Let moments breathe - avoid over-coverage""",

        "TRANSITION": """
- Establishing shot for new location (ELS/LS)
- Include time-of-day and weather indicators
- Bridge B-roll for time passage
- Keep minimal - 1-2 shots maximum""",

        "MIXED": """
- Balance dialogue coverage with action geography
- Use action beats to punctuate dialogue
- Maintain spatial awareness during movement
- Include both reaction shots and action inserts""",
    }
    return guidance.get(scene_type, guidance["MIXED"])


def extract_visual_motifs(world_bible: Optional[Dict], scene: StoryScene) -> str:
    """Extract visual motifs from world bible for the scene's locations.

    Returns formatted string with color temperature, lens preferences, and mood keywords.
    """
    if not world_bible:
        return "[No world bible - infer visual motifs from scene content]"

    motifs = []

    # Extract location-specific visual motifs
    for loc in world_bible.get("locations", []):
        loc_id = loc["id"].replace("LOC_", "")
        if loc_id in scene.locations or loc_id.upper() in scene.locations:
            loc_motif = f"**[LOC_{loc_id}]**"

            # Extract visual attributes if present
            if "atmosphere" in loc:
                loc_motif += f"\n  - Atmosphere: {loc['atmosphere']}"
            if "lighting" in loc:
                loc_motif += f"\n  - Lighting: {loc['lighting']}"
            if "color_palette" in loc:
                loc_motif += f"\n  - Colors: {loc['color_palette']}"
            if "mood" in loc:
                loc_motif += f"\n  - Mood: {loc['mood']}"

            # Infer from description if specific fields not present
            desc = loc.get("description", "")
            if desc and "atmosphere" not in loc:
                # Extract mood keywords from description
                mood_words = re.findall(
                    r'\b(dark|bright|warm|cold|cozy|sterile|chaotic|serene|'
                    r'tense|peaceful|ominous|inviting|harsh|soft)\b',
                    desc, re.IGNORECASE
                )
                if mood_words:
                    loc_motif += f"\n  - Inferred mood: {', '.join(set(mood_words))}"

            motifs.append(loc_motif)

    # Extract character visual motifs
    for char in world_bible.get("characters", []):
        if char["id"] in scene.characters or char["id"].upper() in scene.characters:
            char_motif = f"**[{char['id']}]**"
            if "visual_style" in char:
                char_motif += f"\n  - Visual style: {char['visual_style']}"
            if "costume" in char:
                char_motif += f"\n  - Costume: {char['costume']}"
            if "color_association" in char:
                char_motif += f"\n  - Color: {char['color_association']}"

            # Only add if we have visual info
            if "\n" in char_motif:
                motifs.append(char_motif)

    if not motifs:
        return "[No specific visual motifs found - use scene content for visual cues]"

    return "\n\n".join(motifs)


def build_directors_worksheet(scene: StoryScene, scene_type: str,
                               analysis: Dict[str, Any]) -> str:
    """Build a pre-filled Director's Worksheet for the scene.

    This provides structured analysis to guide shot planning.
    """
    worksheet_parts = []

    # A. Scene Classification
    worksheet_parts.append(f"""### A. SCENE CLASSIFICATION
- **Primary Type:** {scene_type}
- **Rationale:** {analysis.get('rationale', 'N/A')}
- **Scores:** Action={analysis.get('action_score', 0):.0%}, Dialogue={analysis.get('dialogue_score', 0):.0%}, Exposition={analysis.get('exposition_score', 0):.0%}""")

    # B. Emotional Pivots
    pivots = analysis.get("emotional_pivots", [])
    if pivots:
        pivot_list = "\n".join([f"  - {p.upper()}: Requires CU/ECU coverage" for p in pivots])
        worksheet_parts.append(f"""### B. EMOTIONAL PIVOTS DETECTED
{pivot_list}
- **Coverage Note:** Each pivot needs a dedicated close-up or angle change""")
    else:
        worksheet_parts.append("""### B. EMOTIONAL PIVOTS DETECTED
- No major pivots detected - focus on steady coverage""")

    # C. Coverage Strategy (based on scene type)
    coverage_strategies = {
        "DIALOGUE": "Master → OTS/2SHOT → CU/RXN escalation",
        "ACTION": "Wide geography → Tracking → Inserts → Reactions",
        "EXPOSITION": "Establishing → Texture → Character (minimal cuts)",
        "TRANSITION": "EST shot → Bridge B-roll (1-2 shots only)",
        "MIXED": "Interleave dialogue coverage with action geography",
    }
    worksheet_parts.append(f"""### C. RECOMMENDED COVERAGE STRATEGY
- **Pattern:** {coverage_strategies.get(scene_type, coverage_strategies['MIXED'])}""")

    # D. Character/Location Summary
    char_summary = ", ".join(scene.characters[:5]) if scene.characters else "None specified"
    loc_summary = ", ".join(scene.locations[:3]) if scene.locations else "None specified"
    worksheet_parts.append(f"""### D. SCENE ELEMENTS
- **Characters:** {char_summary}
- **Locations:** {loc_summary}
- **Word Count:** {analysis.get('word_count', len(scene.content.split()))}""")

    return "\n\n".join(worksheet_parts)


def generate_beat_breakdown(
    scene: StoryScene,
    world_bible: Optional[Dict],
    previous_scene: Optional[StoryScene],
    next_scene: Optional[StoryScene],
) -> str:
    """Generate cinematic shot breakdown for a scene with enhanced agentic reasoning."""

    # Step 1: Classify scene type
    scene_type, analysis = classify_scene_type(scene)

    # Step 2: Estimate shot count with rationale
    min_shots, max_shots, shot_rationale = estimate_shot_count(scene, scene_type, analysis)

    # Step 3: Build Director's Worksheet
    directors_worksheet = build_directors_worksheet(scene, scene_type, analysis)

    # Step 4: Extract visual motifs from world bible
    visual_motifs = extract_visual_motifs(world_bible, scene)

    # Step 5: Get scene type guidance
    scene_type_guidance = get_scene_type_guidance(scene_type)

    # Build world bible context with global style information
    wb_context = ""
    if world_bible:
        # Add global style information (tone, genre, era, visual keywords)
        style_parts = []
        if world_bible.get("tone"):
            tones = world_bible["tone"] if isinstance(world_bible["tone"], list) else [world_bible["tone"]]
            style_parts.append(f"**Tone:** {', '.join(tones)}")
        if world_bible.get("genre"):
            genres = world_bible["genre"] if isinstance(world_bible["genre"], list) else [world_bible["genre"]]
            style_parts.append(f"**Genre:** {', '.join(genres)}")
        if world_bible.get("temporal_setting", {}).get("era"):
            style_parts.append(f"**Era:** {world_bible['temporal_setting']['era']}")

        # Collect visual keywords from all entities
        all_keywords = set()
        for char in world_bible.get("characters", []):
            all_keywords.update(char.get("visual_keywords", []))
        for loc in world_bible.get("locations", []):
            all_keywords.update(loc.get("visual_keywords", []))
        if all_keywords:
            style_parts.append(f"**Visual Keywords:** {', '.join(list(all_keywords)[:15])}")

        if style_parts:
            wb_context = "## GLOBAL STYLE (Apply to all shots in this scene)\n" + "\n".join(style_parts) + "\n\n"

        # Extract relevant characters
        wb_chars = []
        for char in world_bible.get("characters", []):
            if char["id"] in scene.characters or char["id"].upper() in scene.characters:
                wb_chars.append(f"[{char['id']}]: {char.get('description', 'No description')}")

        # Extract relevant locations
        wb_locs = []
        for loc in world_bible.get("locations", []):
            loc_id = loc["id"].replace("LOC_", "")
            if loc_id in scene.locations or loc_id.upper() in scene.locations:
                wb_locs.append(f"[LOC_{loc_id}]: {loc.get('description', 'No description')}")

        wb_context += "**Characters:**\n" + "\n".join(wb_chars) if wb_chars else ""
        wb_context += "\n\n**Locations:**\n" + "\n".join(wb_locs) if wb_locs else ""

    if not wb_context:
        wb_context = "[No world bible loaded - extract visual details from scene content]"

    # Build adjacent context
    prev_summary = "This is the first scene." if not previous_scene else f"Scene {previous_scene.id}: {previous_scene.title}\n{previous_scene.content[:300]}..."
    next_preview = "This is the final scene." if not next_scene else f"Scene {next_scene.id}: {next_scene.title}\n{next_scene.content[:200]}..."

    user_prompt = BEAT_WRITER_USER_PROMPT_TEMPLATE.format(
        world_bible=wb_context,
        visual_motifs=visual_motifs,
        scene_id=scene.id,
        scene_title=scene.title,
        scene_type=scene_type,
        scene_content=scene.content,
        previous_scene_summary=prev_summary,
        next_scene_preview=next_preview,
        directors_worksheet=directors_worksheet,
        scene_type_guidance=scene_type_guidance,
        min_shots=min_shots,
        max_shots=max_shots,
        shot_count_rationale=shot_rationale,
    )

    return call_llm(BEAT_WRITER_SYSTEM_PROMPT, user_prompt)


def parse_generated_shots(raw_output: str, scene_id: str) -> List[Dict]:
    """Parse the LLM output into structured shot data."""
    shots = []
    
    # Pattern for shot headers: ### 1.1a | TITLE
    shot_pattern = re.compile(
        rf'###\s*({re.escape(scene_id)}[a-z])\s*\|\s*(.+?)(?:\n|$)',
        re.MULTILINE
    )
    
    matches = list(shot_pattern.finditer(raw_output))
    
    for i, match in enumerate(matches):
        shot_id = match.group(1)
        shot_title = match.group(2).strip()
        
        # Get content until next shot or end
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(raw_output)
        shot_content = raw_output[start:end].strip()
        
        shots.append({
            "id": shot_id,
            "title": shot_title,
            "content": shot_content,
        })
    
    return shots


@dataclass
class CoverageReport:
    """Report on shot coverage quality and issues."""
    score: int
    issues: List[str]
    warnings: List[str]
    scene_type: str
    shot_count: int
    has_establishing: bool
    has_reactions: bool
    has_keyframes: bool
    redundant_shots: List[str]

    def is_acceptable(self, threshold: int = 70) -> bool:
        """Check if coverage meets quality threshold."""
        return self.score >= threshold and len(self.issues) == 0


def analyze_coverage(raw_output: str, scene: StoryScene) -> CoverageReport:
    """Analyze shot coverage for quality gate checks.

    Checks:
    - Establishing shot presence (for new locations)
    - Reaction shots for dialogue scenes
    - Action geography for action scenes
    - Frame count within bounds
    - Redundancy detection
    """
    issues = []
    warnings = []

    # Classify scene
    scene_type, analysis = classify_scene_type(scene)

    # Count shots
    shot_pattern = rf'###\s*{re.escape(scene.id)}[a-z]?(?:-[A-Z]+)?\s*\|'
    shot_count = len(re.findall(shot_pattern, raw_output))

    # Check shot count bounds
    min_shots, max_shots, _ = estimate_shot_count(scene, scene_type, analysis)
    if shot_count < min_shots:
        issues.append(f"Under-coverage: {shot_count} shots (min: {min_shots})")
    elif shot_count > max_shots + 3:  # Allow some overage with justification
        warnings.append(f"Over-coverage: {shot_count} shots (max: {max_shots}) - check for redundancy")

    # Check for establishing shot
    has_establishing = bool(re.search(
        r'\*\*Type:\*\*\s*(EST|BRL|ESTABLISHING)',
        raw_output, re.IGNORECASE
    )) or bool(re.search(
        r'\*\*Size:\*\*\s*(ELS|VLS|LS)',
        raw_output[:1500]  # Check first few shots
    ))

    if not has_establishing:
        warnings.append("No establishing shot detected - consider adding EST/BRL at scene start")

    # Check for reaction shots (critical for dialogue scenes)
    has_reactions = bool(re.search(r'\*\*Type:\*\*\s*RXN', raw_output))
    dialogue_count = len(re.findall(r'"[^"]+"|\'[^\']+\'', scene.content))

    if scene_type == "DIALOGUE" and dialogue_count > 1 and not has_reactions:
        issues.append("Missing RXN shots in dialogue scene - reactions required for revelations")

    # Check for keyframes
    kf_count = len(re.findall(r'\*\*Type:\*\*\s*KF', raw_output))
    has_keyframes = kf_count >= 1

    if not has_keyframes:
        warnings.append("No keyframe (KF) shots - add 2-3 'poster shots' per scene")
    elif kf_count < 2:
        warnings.append(f"Only {kf_count} keyframe - aim for 2-3 per scene")

    # Check action geography for action scenes
    if scene_type == "ACTION":
        has_wide = bool(re.search(r'\*\*Size:\*\*\s*(LS|VLS|ELS)', raw_output))
        has_insert = bool(re.search(r'\*\*Type:\*\*\s*(INS|INSERT)', raw_output))

        if not has_wide:
            issues.append("Action scene missing wide shot for geography")
        if not has_insert:
            warnings.append("Action scene could benefit from INSERT shots for impacts/props")

    # Detect redundant shots (consecutive same-size shots)
    redundant_shots = []
    sizes = re.findall(r'\*\*Size:\*\*\s*(\w+)', raw_output)
    for i in range(len(sizes) - 2):
        if sizes[i] == sizes[i+1] == sizes[i+2]:
            redundant_shots.append(f"3+ consecutive {sizes[i]} shots")
            break  # Only report once

    if redundant_shots:
        warnings.append(f"Potential redundancy: {redundant_shots[0]}")

    # Check Director's Notes presence (new requirement)
    directors_notes = len(re.findall(r"\*\*Director's Note:\*\*", raw_output))
    if directors_notes < shot_count // 2:
        warnings.append("Missing Director's Notes on many shots - add justification for camera choices")

    return CoverageReport(
        score=0,  # Will be calculated by score_beat_breakdown
        issues=issues,
        warnings=warnings,
        scene_type=scene_type,
        shot_count=shot_count,
        has_establishing=has_establishing,
        has_reactions=has_reactions,
        has_keyframes=has_keyframes,
        redundant_shots=redundant_shots,
    )


def score_beat_breakdown(raw_output: str, scene: StoryScene) -> Tuple[int, CoverageReport]:
    """Score the quality of a beat breakdown with coverage analysis.

    Returns:
        Tuple of (score, CoverageReport)
    """
    # Get coverage analysis first
    coverage = analyze_coverage(raw_output, scene)
    score = 0

    # Shot count (20 pts)
    scene_type, analysis = classify_scene_type(scene)
    min_shots, max_shots, _ = estimate_shot_count(scene, scene_type, analysis)

    if min_shots <= coverage.shot_count <= max_shots:
        score += 20
    elif coverage.shot_count > 0:
        score += 10

    # Establishing shot (10 pts)
    if coverage.has_establishing:
        score += 10

    # Reaction shots for dialogue (10 pts)
    if coverage.has_reactions or scene_type not in ["DIALOGUE", "MIXED"]:
        score += 10

    # Keyframe presence (10 pts)
    kf_count = len(re.findall(r'\*\*Type:\*\*\s*KF', raw_output))
    if kf_count >= 2:
        score += 10
    elif kf_count >= 1:
        score += 5

    # Shot type variety (10 pts)
    types_found = set(re.findall(
        r'\*\*Type:\*\*\s*(KF|DLG|RXN|BRL|INS|ACT|EST|BRIDGE|OTS|2SHOT)',
        raw_output
    ))
    score += min(10, len(types_found) * 2)

    # Character tag preservation (10 pts)
    char_score = 0
    for char in scene.characters[:5]:
        if f"[{char}]" in raw_output or f"[{char.upper()}]" in raw_output:
            char_score += 2
    score += min(10, char_score)

    # Location tag presence (5 pts)
    loc_score = 0
    for loc in scene.locations[:3]:
        if f"[LOC_{loc}]" in raw_output or f"[LOC_{loc.upper()}]" in raw_output:
            loc_score += 2
    score += min(5, loc_score)

    # Visual description quality (10 pts)
    visual_sections = re.findall(
        r'\*\*Visual Description:\*\*\s*\n(.+?)(?=\*\*|$)',
        raw_output, re.DOTALL
    )
    avg_length = sum(len(v.split()) for v in visual_sections) / max(len(visual_sections), 1)
    if avg_length >= 30:
        score += 10
    elif avg_length >= 20:
        score += 6
    elif avg_length >= 10:
        score += 3

    # Director's Notes presence (5 pts)
    directors_notes = len(re.findall(r"\*\*Director's Note:\*\*", raw_output))
    if directors_notes >= coverage.shot_count // 2:
        score += 5
    elif directors_notes > 0:
        score += 2

    # Format compliance (10 pts)
    format_score = 0
    if "**Size:**" in raw_output:
        format_score += 3
    if "**Camera:**" in raw_output:
        format_score += 3
    if "**Transition:**" in raw_output:
        format_score += 2
    if "**Story Beat:**" in raw_output:
        format_score += 2
    score += format_score

    # Penalty for critical issues
    score -= len(coverage.issues) * 10

    # Update coverage report with final score
    coverage.score = max(0, min(100, score))

    return coverage.score, coverage


def format_coverage_report(coverage: CoverageReport) -> str:
    """Format coverage report for display."""
    lines = [
        f"📊 Coverage Report (Score: {coverage.score}/100)",
        f"   Scene Type: {coverage.scene_type}",
        f"   Shot Count: {coverage.shot_count}",
        f"   Establishing: {'✓' if coverage.has_establishing else '✗'}",
        f"   Reactions: {'✓' if coverage.has_reactions else '✗'}",
        f"   Keyframes: {'✓' if coverage.has_keyframes else '✗'}",
    ]

    if coverage.issues:
        lines.append("   ❌ Issues:")
        for issue in coverage.issues:
            lines.append(f"      - {issue}")

    if coverage.warnings:
        lines.append("   ⚠️ Warnings:")
        for warning in coverage.warnings:
            lines.append(f"      - {warning}")

    return "\n".join(lines)


# ============================================================================
#  MAIN ORCHESTRATOR
# ============================================================================

class BeatWriterV2:
    """Orchestrates story-to-shots conversion."""

    def __init__(self, project_path: Path, dry_run: bool = False, concurrent: bool = True,
                 max_workers: int = None, llm_config: Optional[LLMConfig] = None, verbose: bool = True):
        global _CURRENT_LLM_CONFIG

        self.project_path = project_path
        self.script_dir = project_path / "inputs" / "script"
        self.dry_run = dry_run
        self.concurrent = concurrent
        self.max_workers = max_workers or MAX_CONCURRENT_WORKERS
        self.verbose = verbose  # Enable verbose output
        self.world_bible = self._load_world_bible()
        self.results: List[BeatBreakdown] = []
        self._print_lock = Lock()  # Thread-safe printing

        # Set module-level LLM config for call_llm to use
        self.llm_config = llm_config
        if llm_config is not None:
            _CURRENT_LLM_CONFIG = llm_config
            print(f"  🤖 Using LLM: {llm_config.name or llm_config.model}")

        # Reasoning engine for transparent decision-making
        self.reasoning = ReasoningEngine(self._reasoning_llm_call, component="beat_writer", verbose=True)
        self.enable_reasoning = True  # Can be disabled via CLI

        # Agentic components for parallel shot generation
        self.agentic_agent = None
        self.reasoning_orchestrator = None
        self.execution_manager = None
        self.feedback_loop = None
        self.context_engine = None
        self.agentic_integration = None

        if HAS_AGENTIC and AGENTIC_MODE_ENABLED:
            try:
                # Initialize agentic agent
                self.agentic_agent = AgenticAgent(
                    name=f"BeatWriter-{project_path.name}",
                    verbose=AGENTIC_VERBOSE
                )

                # Initialize reasoning orchestrator for shot planning
                self.reasoning_orchestrator = ReasoningOrchestrator(verbose=AGENTIC_VERBOSE)

                # Initialize execution manager for parallel generation
                self.execution_manager = ExecutionManager(verbose=AGENTIC_VERBOSE)

                # Initialize feedback loop for learning and adaptation
                self.feedback_loop = FeedbackLoop(verbose=AGENTIC_VERBOSE)

                # Initialize context engine if enabled
                if CONTEXT_ENGINE_ENABLED:
                    try:
                        self.context_engine = ContextEngine(
                            workspace_root=str(project_path),
                            verbose=AGENTIC_VERBOSE
                        )
                        self.context_engine.initialize()
                    except Exception as e:
                        if AGENTIC_VERBOSE:
                            print(f"⚠️  Context engine initialization failed: {e}")
                        self.context_engine = None

                # Initialize agentic context integration
                self.agentic_integration = AgenticContextIntegration(verbose=AGENTIC_VERBOSE)
                self.agentic_integration.initialize()

                if AGENTIC_VERBOSE:
                    print("✅ Agentic components initialized for Beat Writer")
            except Exception as e:
                if AGENTIC_VERBOSE:
                    print(f"⚠️  Agentic initialization failed: {e}")
                self.agentic_agent = None

    def _reasoning_llm_call(self, system_prompt: str, user_prompt: str) -> str:
        """LLM call function for the reasoning engine."""
        # Use the same LLM call as the main processing
        return call_llm(system_prompt, user_prompt)
        
    def _load_world_bible(self) -> Optional[Dict]:
        """Load world bible if available."""
        wb_path = self.script_dir / "WORLD_BIBLE.json"
        if wb_path.exists():
            with open(wb_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return None

    def _load_story(self) -> str:
        """Load story document."""
        story_path = self.script_dir / "STORY_DOCUMENT.md"
        if not story_path.exists():
            raise FileNotFoundError(f"No STORY_DOCUMENT.md found at {story_path}")
        return story_path.read_text(encoding='utf-8')

    def _safe_print(self, *args, **kwargs):
        """Thread-safe print."""
        with self._print_lock:
            print(*args, **kwargs)

    # =========================================================================
    #  AGENTIC SUBTASKS
    # =========================================================================

    def _plan_coverage_strategy(self, scene: StoryScene, scene_type: str,
                                 analysis: Dict[str, Any]) -> Dict[str, Any]:
        """Agentic subtask: Plan coverage strategy for a scene.

        Returns structured coverage plan with shot types and rationale.
        """
        coverage_plan = {
            "scene_id": scene.id,
            "scene_type": scene_type,
            "strategy": "",
            "required_shots": [],
            "optional_shots": [],
            "rationale": "",
        }

        # Determine strategy based on scene type
        if scene_type == "DIALOGUE":
            coverage_plan["strategy"] = "dialogue_escalation"
            coverage_plan["required_shots"] = [
                {"type": "EST", "size": "LS", "purpose": "Establish spatial relationship"},
                {"type": "2SHOT", "size": "MS", "purpose": "Master for dialogue"},
                {"type": "OTS", "size": "MCU", "purpose": "Speaker coverage A"},
                {"type": "OTS", "size": "MCU", "purpose": "Speaker coverage B"},
            ]
            # Add RXN for each emotional pivot
            for pivot in analysis.get("emotional_pivots", []):
                coverage_plan["required_shots"].append({
                    "type": "RXN", "size": "CU", "purpose": f"Reaction to {pivot}"
                })
            coverage_plan["optional_shots"] = [
                {"type": "CU-EMO", "size": "ECU", "purpose": "Emotional peak"},
                {"type": "INS", "size": "CU", "purpose": "Detail/prop insert"},
            ]
            coverage_plan["rationale"] = "Standard dialogue coverage with reaction escalation"

        elif scene_type == "ACTION":
            coverage_plan["strategy"] = "action_geography"
            coverage_plan["required_shots"] = [
                {"type": "EST", "size": "LS", "purpose": "Establish geography"},
                {"type": "ACT", "size": "MS", "purpose": "Primary action"},
                {"type": "ACT", "size": "MLS", "purpose": "Tracking/movement"},
                {"type": "INS", "size": "CU", "purpose": "Impact/trigger insert"},
                {"type": "RXN", "size": "MCU", "purpose": "Collateral reaction"},
            ]
            coverage_plan["optional_shots"] = [
                {"type": "KF", "size": "MS", "purpose": "Hero moment keyframe"},
                {"type": "ACT", "size": "LS", "purpose": "Wide action beat"},
            ]
            coverage_plan["rationale"] = "Action geography with inserts and reactions"

        elif scene_type == "EXPOSITION":
            coverage_plan["strategy"] = "atmospheric_minimal"
            coverage_plan["required_shots"] = [
                {"type": "EST", "size": "LS", "purpose": "Establish mood"},
                {"type": "BRL", "size": "MS", "purpose": "Character in environment"},
            ]
            coverage_plan["optional_shots"] = [
                {"type": "INS", "size": "CU", "purpose": "Textural detail"},
                {"type": "CU-EMO", "size": "CU", "purpose": "Internal moment"},
            ]
            coverage_plan["rationale"] = "Minimal cuts, atmospheric focus"

        else:  # MIXED or TRANSITION
            coverage_plan["strategy"] = "balanced"
            coverage_plan["required_shots"] = [
                {"type": "EST", "size": "LS", "purpose": "Establish"},
                {"type": "MS", "size": "MS", "purpose": "Primary coverage"},
            ]
            coverage_plan["optional_shots"] = [
                {"type": "RXN", "size": "CU", "purpose": "Reaction"},
                {"type": "INS", "size": "CU", "purpose": "Insert"},
            ]
            coverage_plan["rationale"] = "Balanced coverage for mixed content"

        return coverage_plan

    def _plan_broll_strategy(self, scene: StoryScene, scene_type: str,
                              previous_scene: Optional[StoryScene]) -> Dict[str, Any]:
        """Agentic subtask: Plan B-roll and connective tissue.

        Returns B-roll recommendations for the scene.
        """
        broll_plan = {
            "scene_id": scene.id,
            "needs_establishing": False,
            "needs_bridge": False,
            "establishing_notes": "",
            "bridge_notes": "",
            "textural_suggestions": [],
            "associative_suggestions": [],
        }

        # Check if new location (needs establishing)
        if previous_scene is None:
            broll_plan["needs_establishing"] = True
            broll_plan["establishing_notes"] = "First scene - establish location and time"
        elif scene.locations and previous_scene.locations:
            # Check for location change
            current_locs = set(loc.upper() for loc in scene.locations)
            prev_locs = set(loc.upper() for loc in previous_scene.locations)
            if not current_locs.intersection(prev_locs):
                broll_plan["needs_establishing"] = True
                broll_plan["establishing_notes"] = f"Location change from {prev_locs} to {current_locs}"

        # Check for time jump indicators
        time_indicators = re.search(
            r'\b(later|next day|hours|morning|evening|night|dawn|dusk)\b',
            scene.content, re.IGNORECASE
        )
        if time_indicators:
            broll_plan["needs_bridge"] = True
            broll_plan["bridge_notes"] = f"Time passage indicated: '{time_indicators.group()}'"

        # Suggest textural B-roll based on content
        if re.search(r'\b(crowd|street|city|urban)\b', scene.content, re.IGNORECASE):
            broll_plan["textural_suggestions"].append("Urban texture: traffic, pedestrians, signage")
        if re.search(r'\b(nature|forest|outdoor|sky)\b', scene.content, re.IGNORECASE):
            broll_plan["textural_suggestions"].append("Natural texture: foliage, sky, weather")
        if re.search(r'\b(office|work|desk|computer)\b', scene.content, re.IGNORECASE):
            broll_plan["textural_suggestions"].append("Office texture: keyboards, papers, screens")

        # Suggest associative cutaways based on emotional content
        if re.search(r'\b(trap|caught|corner)\b', scene.content, re.IGNORECASE):
            broll_plan["associative_suggestions"].append("Metaphor: trapped animal, closing door")
        if re.search(r'\b(free|escape|release)\b', scene.content, re.IGNORECASE):
            broll_plan["associative_suggestions"].append("Metaphor: bird flying, open window")
        if re.search(r'\b(time|wait|patience)\b', scene.content, re.IGNORECASE):
            broll_plan["associative_suggestions"].append("Metaphor: clock, dripping water, shadows moving")

        return broll_plan

    def _plan_action_geography(self, scene: StoryScene, scene_type: str) -> Dict[str, Any]:
        """Agentic subtask: Plan action geography and continuity.

        Returns spatial planning for action sequences.
        """
        geography_plan = {
            "scene_id": scene.id,
            "is_action_scene": scene_type == "ACTION",
            "spatial_elements": [],
            "continuity_notes": [],
            "screen_direction": "left_to_right",  # Default
            "entry_exit_points": [],
        }

        if scene_type != "ACTION":
            geography_plan["spatial_elements"].append("Standard coverage - no complex geography")
            return geography_plan

        # Analyze action content for spatial elements
        content = scene.content.lower()

        # Detect movement directions
        if re.search(r'\b(chase|pursue|follow|run after)\b', content):
            geography_plan["spatial_elements"].append("Chase sequence - maintain consistent screen direction")
            geography_plan["continuity_notes"].append("Pursuer and pursued must maintain relative positions")

        if re.search(r'\b(fight|combat|battle|struggle)\b', content):
            geography_plan["spatial_elements"].append("Combat - establish 180° line early")
            geography_plan["continuity_notes"].append("Maintain eyelines between combatants")

        if re.search(r'\b(enter|exit|arrive|leave|door|window)\b', content):
            geography_plan["entry_exit_points"].append("Track entry/exit points for continuity")

        # Detect props that need tracking
        prop_matches = re.findall(r'\b(gun|knife|weapon|phone|key|bag|car)\b', content)
        if prop_matches:
            geography_plan["continuity_notes"].append(f"Track props: {', '.join(set(prop_matches))}")

        # Character count affects blocking complexity
        char_count = len(scene.characters)
        if char_count > 2:
            geography_plan["spatial_elements"].append(f"Multi-character blocking ({char_count} characters)")
            geography_plan["continuity_notes"].append("Establish clear spatial relationships early")

        return geography_plan

    def _execute_agentic_planning(self, scene: StoryScene, scene_type: str,
                                   analysis: Dict[str, Any],
                                   previous_scene: Optional[StoryScene]) -> Dict[str, Any]:
        """Execute all planning subtasks, optionally in parallel.

        Returns combined planning results.
        """
        if self.execution_manager and AGENTIC_MODE_ENABLED:
            # Execute subtasks in parallel using ExecutionManager
            tasks = {
                "coverage": lambda: self._plan_coverage_strategy(scene, scene_type, analysis),
                "broll": lambda: self._plan_broll_strategy(scene, scene_type, previous_scene),
                "geography": lambda: self._plan_action_geography(scene, scene_type),
            }

            results = self.execution_manager.execute_tasks_parallel(tasks)

            # Combine results
            combined = {}
            for result in results:
                if result.success:
                    combined[result.task_id] = result.output

            return combined
        else:
            # Sequential execution (fallback)
            return {
                "coverage": self._plan_coverage_strategy(scene, scene_type, analysis),
                "broll": self._plan_broll_strategy(scene, scene_type, previous_scene),
                "geography": self._plan_action_geography(scene, scene_type),
            }

    def process_scene(
        self,
        scene: StoryScene,
        previous_scene: Optional[StoryScene],
        next_scene: Optional[StoryScene],
        scene_index: int = 0,
        total_scenes: int = 0,
    ) -> Tuple[str, str]:
        """Process a single scene into beat breakdown.

        Returns:
            Tuple of (scene_id, output) for ordering results.
        """
        progress = f"[{scene_index + 1}/{total_scenes}]" if total_scenes else ""
        self._safe_print(f"\n  {'─'*50}")
        self._safe_print(f"  {progress} Processing Scene {scene.id} | {scene.title}")
        self._safe_print(f"  {'─'*50}")
        self._safe_print(f"  Characters: {', '.join(scene.characters[:5])}")
        self._safe_print(f"  Locations: {', '.join(scene.locations[:3])}")

        # Classify scene type for agentic planning
        scene_type, analysis = classify_scene_type(scene)
        self._safe_print(f"  📋 Scene Type: {scene_type} (action={analysis['action_score']:.0%}, dialogue={analysis['dialogue_score']:.0%})")

        # Execute agentic planning subtasks (parallel if available)
        if HAS_AGENTIC and AGENTIC_MODE_ENABLED and not self.dry_run:
            planning_results = self._execute_agentic_planning(
                scene, scene_type, analysis, previous_scene
            )

            if AGENTIC_VERBOSE:
                # Show planning insights
                coverage_plan = planning_results.get("coverage", {})
                broll_plan = planning_results.get("broll", {})
                geography_plan = planning_results.get("geography", {})

                self._safe_print(f"  🎬 Strategy: {coverage_plan.get('strategy', 'balanced')}")
                if broll_plan.get("needs_establishing"):
                    self._safe_print(f"  📍 Establishing: {broll_plan.get('establishing_notes', 'Required')}")
                if broll_plan.get("needs_bridge"):
                    self._safe_print(f"  🌉 Bridge: {broll_plan.get('bridge_notes', 'Time passage')}")
                if geography_plan.get("is_action_scene") and geography_plan.get("spatial_elements"):
                    self._safe_print(f"  🗺️ Geography: {geography_plan['spatial_elements'][0]}")

        # Reasoning: Decide on shot approach for this scene
        if self.enable_reasoning and self.reasoning.context and not self.dry_run:
            scene_context = f"Scene {scene.id}: {scene.title}\nType: {scene_type}\nCharacters: {scene.characters}\nContent: {scene.content[:200]}..."

            decision = self.reasoning.decide(
                options=[
                    "Dialogue-heavy coverage (DLG, RXN focus)",
                    "Action-oriented coverage (ACT, KF focus)",
                    "Atmospheric/establishing (BRL, INS focus)",
                    "Balanced mixed coverage"
                ],
                criteria=[
                    "Scene type classification",
                    "Emotional pivots detected",
                    "Number of characters present",
                    "Pacing requirements"
                ],
                goal=f"Confirm optimal shot coverage for {scene_type} scene {scene.id}",
                context=scene_context
            )
            self._safe_print(f"  🎯 Decision: {decision.conclusion}")

        if self.dry_run:
            return (scene.id, f"### {scene.id}a | [DRY RUN] Establishing Shot\n**Type:** BRL\n\n[Dry run - no API call]\n")

        best_output = None
        best_score = 0
        best_coverage = None

        for iteration in range(1, MAX_ITERATIONS + 1):
            self._safe_print(f"  {progress} Scene {scene.id} → Iteration {iteration}: Generating shots...")

            raw_output = generate_beat_breakdown(
                scene=scene,
                world_bible=self.world_bible,
                previous_scene=previous_scene,
                next_scene=next_scene,
            )

            # Get score and coverage report
            score, coverage = score_beat_breakdown(raw_output, scene)

            # Track best result
            if score > best_score:
                best_score = score
                best_output = raw_output
                best_coverage = coverage

            self._safe_print(f"  {progress} Scene {scene.id} → Generated {coverage.shot_count} shots, score: {score}/100")

            # Show coverage report in verbose mode
            if AGENTIC_VERBOSE and coverage.issues:
                for issue in coverage.issues:
                    self._safe_print(f"    ❌ {issue}")
            if AGENTIC_VERBOSE and coverage.warnings[:2]:  # Show first 2 warnings
                for warning in coverage.warnings[:2]:
                    self._safe_print(f"    ⚠️ {warning}")

            if score >= QUALITY_THRESHOLD and coverage.is_acceptable(QUALITY_THRESHOLD):
                self._safe_print(f"  ✓ Scene {scene.id} complete (type: {coverage.scene_type})")
                return (scene.id, raw_output)

            if iteration < MAX_ITERATIONS:
                self._safe_print(f"  {progress} Scene {scene.id} → Below threshold, refining...")

        # Return best effort
        self._safe_print(f"  ⚠ Returning best effort for scene {scene.id} (score: {best_score})")
        if best_coverage and best_coverage.issues:
            self._safe_print(f"    Unresolved issues: {', '.join(best_coverage.issues[:2])}")
        return (scene.id, best_output or raw_output)
    
    def _reason_story_responsive(self, scenes: List[Scene]) -> Dict:
        """Responsive reasoning: Analyze story structure for shot breakdown strategy.

        Called before processing to understand pacing and plan approach.
        """
        if not self.enable_reasoning or not self.reasoning.context:
            return {}

        try:
            # Analyze story structure
            char_count = len(set(c for s in scenes for c in s.characters))
            loc_count = len(set(l for s in scenes for l in s.locations))

            analysis = self.reasoning.analyze(
                f"Story with {len(scenes)} scenes, {char_count} characters, {loc_count} locations",
                goal="Understand story pacing and plan shot breakdown strategy"
            )

            if self.verbose:
                print(f"\n  💭 Reasoning for story breakdown:")
                print(f"     ✅ Analysis complete - Confidence: {analysis.confidence:.0%}")
                print(f"     Scenes: {len(scenes)}, Characters: {char_count}, Locations: {loc_count}")

            return {"analysis": analysis, "success": True}
        except Exception as e:
            if self.verbose:
                print(f"  ⚠️  Story reasoning failed: {e}")
            return {"success": False}

    def _plan_scene_breakdown_agentic(self, scenes: List[Scene]) -> Dict:
        """Agentic planning: Plan scene breakdown strategy based on story structure."""
        if not self.agentic_agent:
            return {}

        try:
            # Analyze scene composition for planning
            char_count = len(set(c for s in scenes for c in s.characters))
            loc_count = len(set(l for s in scenes for l in s.locations))

            goal = f"Break down {len(scenes)} scenes into cinematic shot sequences"

            # Use task planner if available
            if hasattr(self, 'task_planner') and self.task_planner:
                task_graph = self.task_planner.plan_goal(goal=goal, context={
                    "num_scenes": len(scenes),
                    "characters": char_count,
                    "locations": loc_count
                })

                if self.verbose:
                    print(f"\n  🧠 Agentic planning for scene breakdown:")
                    print(f"     ✅ Task graph created with {len(task_graph.tasks)} tasks")

            return {"success": True}
        except Exception as e:
            if self.verbose:
                print(f"  ⚠️  Scene breakdown planning failed: {e}")
            return {"success": False}

    def process_all_scenes(self, target_sequence: Optional[int] = None) -> str:
        """Process all scenes (or specific sequence) into beat breakdown."""
        story_content = self._load_story()

        if target_sequence:
            scenes = parse_sequence_from_story(story_content, target_sequence)
            print(f"\n  Processing Sequence {target_sequence}: {len(scenes)} scenes")
        else:
            scenes = parse_story_document(story_content)
            print(f"\n  Processing all scenes: {len(scenes)} total")

        if not scenes:
            raise ValueError("No scenes found in story document")

        total_scenes = len(scenes)

        # Start reasoning session for the batch (once at start)
        if self.enable_reasoning and not self.dry_run:
            # Analyze the story structure
            char_count = len(set(c for s in scenes for c in s.characters))
            loc_count = len(set(l for s in scenes for l in s.locations))

            self.reasoning.start_session(
                goal=f"Break down {total_scenes} scenes into cinematic shot sequences",
                constraints=[
                    "Create progressive and concurrent sub-shots",
                    "Include close-ups for emotional moments",
                    "Plan coverage for editing flexibility",
                    f"Story has {char_count} characters, {loc_count} locations"
                ]
            )

        # Responsive reasoning: Analyze story structure for shot breakdown strategy
        if self.enable_reasoning and not self.dry_run:
            self._reason_story_responsive(scenes)

        # Agentic planning: Plan scene breakdown strategy
        if self.agentic_agent:
            self._plan_scene_breakdown_agentic(scenes)

        # Build scene context (prev/next) for each scene
        scene_contexts = []
        for i, scene in enumerate(scenes):
            prev_scene = scenes[i - 1] if i > 0 else None
            next_scene = scenes[i + 1] if i < len(scenes) - 1 else None
            scene_contexts.append((i, scene, prev_scene, next_scene))

        if self.concurrent and not self.dry_run and len(scenes) > 1:
            # Concurrent processing
            print(f"\n  🚀 Concurrent mode: {self.max_workers} workers")
            return self._process_concurrent(scenes, scene_contexts, total_scenes)
        else:
            # Sequential processing
            if not self.concurrent:
                print(f"\n  Sequential mode (concurrent disabled)")
            return self._process_sequential(scenes, scene_contexts, total_scenes)

    def _process_sequential(self, scenes: List[StoryScene], scene_contexts: List, total_scenes: int) -> str:
        """Process scenes sequentially."""
        all_outputs = []

        for i, scene, prev_scene, next_scene in scene_contexts:
            _, output = self.process_scene(scene, prev_scene, next_scene, i, total_scenes)
            all_outputs.append(output)

            # Brief pause between API calls
            if not self.dry_run and i < len(scenes) - 1:
                time.sleep(1)

        return self._compile_beat_document(scenes, all_outputs)

    def _process_concurrent(self, scenes: List[StoryScene], scene_contexts: List, total_scenes: int) -> str:
        """Process scenes concurrently using thread pool."""
        results = {}  # scene_id -> output

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # Submit all tasks
            future_to_scene = {}
            for i, scene, prev_scene, next_scene in scene_contexts:
                future = executor.submit(
                    self.process_scene,
                    scene, prev_scene, next_scene, i, total_scenes
                )
                future_to_scene[future] = scene

            # Collect results as they complete
            completed = 0
            failed = 0
            for future in as_completed(future_to_scene):
                scene = future_to_scene[future]
                try:
                    scene_id, output = future.result()
                    results[scene_id] = output
                    completed += 1
                    self._safe_print(f"\n  📊 Progress: {completed}/{total_scenes} scenes complete")
                except Exception as e:
                    failed += 1
                    self._safe_print(f"\n  ❌ Error processing scene {scene.id}: {e}")
                    # Create a placeholder with scene info so it can be re-run
                    error_placeholder = f"""### {scene.id}a | ESTABLISHING - {scene.title}
**Type:** BRL
**Shot Size:** WIDE
**Duration:** 3s

[ERROR: This scene failed to process. Error: {e}]
[Re-run with: py scripts/beat_writer.py <project> --sequence {scene.sequence_num}]

**Visual Description:**
{scene.content[:500]}...
"""
                    results[scene.id] = error_placeholder

            if failed > 0:
                self._safe_print(f"\n  ⚠ {failed} scene(s) failed - placeholders inserted")

        # Reorder outputs to match original scene order
        all_outputs = [results.get(scene.id, "") for scene in scenes]

        return self._compile_beat_document(scenes, all_outputs)
    
    def _compile_beat_document(self, scenes: List[StoryScene], outputs: List[str]) -> str:
        """Compile all scene breakdowns into final Beat_Up.md."""
        doc = []
        doc.append("=" * 80)
        doc.append("                    BEAT BREAKDOWN (PROMETHEUS BEAT WRITER)")
        doc.append("=" * 80)
        doc.append(f"\nGenerated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        doc.append(f"Total Scenes: {len(scenes)}")
        doc.append(f"Quality Threshold: {QUALITY_THRESHOLD}/100")
        doc.append("\n" + "=" * 80)
        
        # Shot type legend
        doc.append("\n## SHOT TYPE LEGEND\n")
        for code, desc in SHOT_TYPES.items():
            doc.append(f"- **{code}**: {desc}")
        doc.append("\n" + "=" * 80 + "\n")
        
        current_sequence = None
        
        for scene, output in zip(scenes, outputs):
            # Add sequence header if new sequence
            if scene.sequence_num != current_sequence:
                current_sequence = scene.sequence_num
                doc.append(f"\n{'#' * 60}")
                doc.append(f"# SEQUENCE {current_sequence}")
                doc.append(f"{'#' * 60}\n")
            
            # Add scene header
            doc.append(f"\n## SCENE {scene.id} | {scene.title}\n")
            doc.append(f"*Characters: {', '.join(scene.characters)}*")
            doc.append(f"*Locations: {', '.join([f'LOC_{l}' for l in scene.locations])}*\n")
            
            # Add shots
            doc.append(output)
            doc.append("\n" + "-" * 40 + "\n")
        
        return "\n".join(doc)
    
    def save_results(self, output: str):
        """Save beat breakdown to file."""
        if self.dry_run:
            print("\n[DRY RUN] Would save Beat_Up.md")
            return

        output_path = self.script_dir / "Beat_Up.md"
        output_path.write_text(output, encoding='utf-8')
        print(f"\n✓ Saved: {output_path}")

        # Count statistics
        shot_count = len(re.findall(r'###\s*\d+\.\d+[a-z]\s*\|', output))
        kf_count = len(re.findall(r'\*\*Type:\*\*\s*KF', output))
        dlg_count = len(re.findall(r'\*\*Type:\*\*\s*DLG', output))

        print(f"\n{'='*60}")
        print(f"  🎬 BEAT WRITER COMPLETE")
        print(f"{'='*60}")
        print(f"  Total shots: {shot_count}")
        print(f"  Keyframes: {kf_count}")
        print(f"  Dialogue shots: {dlg_count}")

        # Reasoning summary
        if self.enable_reasoning and self.reasoning.context:
            session = self.reasoning.context
            print("─" * 60)
            print(f"  💭 Reasoning Steps: {len(session.reasoning_history)}")
            if session.reasoning_history:
                avg_conf = sum(s.confidence for s in session.reasoning_history) / len(session.reasoning_history)
                print(f"  📊 Average Confidence: {avg_conf:.0%}")

            # Save reasoning session with validation
            reasoning_data = session.to_dict()
            # Validate JSON structure before saving
            try:
                json_str = json.dumps(reasoning_data)
                json.loads(json_str)
                if self.verbose:
                    print(f"      ✓ BEAT_REASONING JSON validated")
            except (TypeError, ValueError) as e:
                if self.verbose:
                    print(f"      ⚠ BEAT_REASONING validation failed: {e}")
                    print(f"        Attempting repair...")
                from json_configurator import JSONConfigurator
                configurator = JSONConfigurator(verbose=self.verbose)
                result = configurator.repair_and_parse(json_str)
                if result.success:
                    reasoning_data = result.data

            reasoning_path = self.script_dir / "BEAT_REASONING.json"
            reasoning_path.write_text(json.dumps(reasoning_data, indent=2), encoding="utf-8")
            print(f"  💾 Reasoning saved: BEAT_REASONING.json")

        print(f"{'='*60}")


# ============================================================================
#  PROMETHEUS DIRECTOR INTEGRATION
# ============================================================================

def update_director_parser():
    """
    Code patch for prometheus_director.py to handle sub-shot notation.
    
    Replace the shot_pattern in parse_beat_up() with:
    """
    patch_code = '''
# In prometheus_director.py, update parse_beat_up():

def parse_beat_up(content: str) -> List[Shot]:
    """Parse Beat_Up.md into individual shots - supports sub-notation (1.1a, 1.1b)."""
    shots = []

    # Updated pattern for shot headers: ### 1.1a | TITLE or SHOT 1.1a | TITLE
    # Supports both 1.1 and 1.1a/1.1b/1.1c notation
    shot_pattern = re.compile(
        r'(?:###\\s*|SHOT\\s+)(\\d+\\.\\d+[a-z]?)\\s*\\|\\s*(.+?)(?:\\n|$)',
        re.MULTILINE
    )

    matches = list(shot_pattern.finditer(content))

    for i, match in enumerate(matches):
        shot_id = match.group(1)
        title = match.group(2).strip()

        # Get content until next shot or end
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
        shot_content = content[start:end].strip()

        # Extract shot type if present
        shot_type_match = re.search(r'\\*\\*Type:\\*\\*\\s*(\\w+)', shot_content)
        shot_type = shot_type_match.group(1) if shot_type_match else "KF"

        # Extract shot size if present
        shot_size_match = re.search(r'\\*\\*Size:\\*\\*\\s*(\\w+)', shot_content)
        shot_size = shot_size_match.group(1) if shot_size_match else "MS"

        # Extract tags
        char_tags = re.findall(r'\\[([A-Z][A-Z_]*)\\](?!\\s*-)', shot_content)
        loc_tags = re.findall(r'\\[LOC_([A-Z_]+)\\]', shot_content)
        prop_tags = re.findall(r'\\[PROP_([A-Z_]+)\\]', shot_content)

        # Filter out location/prop prefixes from char_tags
        char_tags = [t for t in char_tags if not t.startswith(('LOC_', 'PROP_', 'ENV_', 'BRAND_'))]

        # Extract visual description for prompt
        visual_match = re.search(r'\\*\\*Visual Description:\\*\\*\\s*\\n(.+?)(?=\\*\\*|$)', shot_content, re.DOTALL)
        if visual_match:
            # Use visual description as the primary prompt content
            shot_content = visual_match.group(1).strip() + "\\n\\n" + shot_content

        shots.append(Shot(
            id=shot_id,
            title=title,
            original_prompt=shot_content,
            characters=[t.lower() for t in char_tags],
            locations=[t.lower() for t in loc_tags],
            props=[t.lower() for t in prop_tags],
            # Add new fields if Shot dataclass is updated:
            # shot_type=shot_type,
            # shot_size=shot_size,
        ))

    return shots
'''
    return patch_code


# ============================================================================
#  CLI ENTRY POINT
# ============================================================================

def main():
    """Main entry point."""
    from dotenv import load_dotenv
    load_dotenv()
    
    parser = argparse.ArgumentParser(
        description="Prometheus Beat Writer - Story to Cinematic Shot Breakdown"
    )
    parser.add_argument("project", help="Project name (folder in projects/)")
    parser.add_argument("--sequence", type=int, help="Process only this sequence number")
    parser.add_argument("--dry-run", action="store_true", help="Run without API calls")
    parser.add_argument("--sequential", action="store_true", help="Disable concurrent processing")
    parser.add_argument("--workers", type=int, default=MAX_CONCURRENT_WORKERS,
                       help=f"Number of concurrent workers (default: {MAX_CONCURRENT_WORKERS})")
    parser.add_argument("--no-reasoning", action="store_true",
                       help="Disable reasoning engine (faster, less transparent)")
    parser.add_argument("--no-agentic", action="store_true",
                       help="Disable agentic reasoning (use standard shot generation only)")
    parser.add_argument("--show-patch", action="store_true",
                       help="Show code patch for prometheus_director.py")

    args = parser.parse_args()

    if args.show_patch:
        print(update_director_parser())
        return

    # Find project
    workspace = Path(__file__).resolve().parent.parent
    project_path = workspace / "projects" / args.project

    if not project_path.exists():
        print(f"Error: Project not found: {project_path}")
        sys.exit(1)

    concurrent = not args.sequential

    print("\n" + "#" * 60)
    print("  PROMETHEUS BEAT WRITER v2.0")
    print("  Story → Cinematic Shot Breakdown")
    print("#" * 60)
    print(f"  Project: {args.project}")
    print(f"  Dry Run: {args.dry_run}")
    print(f"  Concurrent: {concurrent}" + (f" ({args.workers} workers)" if concurrent else ""))
    print(f"  Reasoning: {'DISABLED' if args.no_reasoning else 'ENABLED'}")
    if args.sequence:
        print(f"  Target Sequence: {args.sequence}")

    writer = BeatWriterV2(project_path, dry_run=args.dry_run, concurrent=concurrent, max_workers=args.workers)
    writer.enable_reasoning = not args.no_reasoning
    output = writer.process_all_scenes(target_sequence=args.sequence)
    writer.save_results(output)

    print("\n  Next step: Run Prometheus Director on Beat_Up.md")
    print("             python prometheus_director.py <project> --input beat")


if __name__ == "__main__":
    main()
