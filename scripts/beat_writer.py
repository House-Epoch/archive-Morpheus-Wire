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

## OUTPUT FORMAT

For each shot, output in this EXACT format:

```
### {SHOT_ID} | {SHOT_TITLE}
**Type:** {SHOT_TYPE_CODE} - {SHOT_TYPE_NAME}
**Size:** {SHOT_SIZE}
**Camera:** {CAMERA_MOVEMENT}
**Duration:** {ESTIMATED_SECONDS}s
**Concurrent With:** {SHOT_ID if this is an alternate angle, or "N/A"}

[LOC_{LOCATION_ID}]
[{CHARACTER_IDS}]

**Visual Description:**
{2-4 sentences describing exactly what we see in this frame. Include:
- Character positions and blocking
- Facial expressions and body language
- Lighting quality and direction
- Key visual elements and composition
- Color temperature and atmosphere}

**Audio/Dialogue:**
{If DLG type: the exact dialogue line}
{If other: ambient sound, music cue, or "No dialogue"}

**Story Beat:**
{One sentence: what this shot accomplishes narratively}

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
- [LOC_ID] - Location tag
- [CHARACTER_ID] - For every character visible
- Preserve tags from source material exactly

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

## SCENE TO BREAK DOWN

**Scene ID:** {scene_id}
**Scene Title:** {scene_title}

**Scene Content:**
{scene_content}

---

## ADJACENT CONTEXT

**Previous Scene Summary:**
{previous_scene_summary}

**Next Scene Preview:**
{next_scene_preview}

---

## YOUR TASK: DIRECTOR'S SHOT PLAN

Create a comprehensive DIRECTOR'S SHOT PLAN for this scene. Think like a film director
planning coverage for maximum emotional impact and editing flexibility.

### Requirements:

1. **Progressive Shots** ({min_shots}-{max_shots} total shots)
   - Use notation: {scene_id} (master), {scene_id}a, {scene_id}b, {scene_id}c...
   - Show the action unfolding progressively through time

2. **Concurrent Coverage** (alternate angles for key moments)
   - Add {scene_id}a-CU for close-up coverage of important moments
   - Add {scene_id}a-RXN for reaction shots during dialogue
   - Add {scene_id}a-ALT for alternate angles on key beats
   - Mark "Concurrent With:" field to link related shots

3. **Emotional Close-Ups**
   - Include CU/ECU shots for every emotional beat
   - Capture character realizations, reactions, decisions
   - Use PUSH_IN camera movement to build intensity

4. **Shot Size Progression**
   - Start wide (LS/VLS) to establish
   - Build to medium (MS/MCU) for engagement
   - Peak with close (CU/ECU) for emotion
   - Resolve back to wider shots

5. **Keyframes** (2-3 per scene)
   - Mark the "poster shots" that capture the scene's essence
   - These get the most detailed visual descriptions

6. **Tag Preservation**
   - Preserve ALL [CHARACTER_ID] and [LOC_ID] tags from source
   - Every shot must have location and visible character tags

### Output Format:
Start with the master establishing shot ({scene_id}), then progress through the scene
with sub-shots and concurrent coverage. Use the exact format specified in the system prompt.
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
#  BEAT GENERATION
# ============================================================================

def estimate_shot_count(scene: StoryScene) -> Tuple[int, int]:
    """Estimate min/max shots needed based on scene content.

    Accounts for:
    - Progressive shots (main action flow)
    - Concurrent coverage (alternate angles, close-ups, reactions)
    - Emotional beats requiring close-up coverage
    """
    word_count = len(scene.content.split())
    dialogue_count = len(re.findall(r'"[^"]+"|\'[^\']+\'', scene.content))

    # Count emotional indicators for close-up coverage
    emotion_words = len(re.findall(
        r'\b(realize|shock|surprise|anger|fear|joy|sad|tear|cry|smile|frown|'
        r'gasp|stare|glare|whisper|scream|tremble|freeze|hesitate)\w*\b',
        scene.content, re.IGNORECASE
    ))

    # Base: 1 shot per 40-60 words (more coverage than before)
    base_min = max(6, word_count // 60)
    base_max = max(10, word_count // 40)

    # Add for dialogue (speaker + reaction + potential close-up)
    dialogue_shots = dialogue_count * 3

    # Add for emotional beats (each needs close-up coverage)
    emotion_shots = emotion_words * 2

    min_shots = base_min + (dialogue_shots // 2) + (emotion_shots // 2)
    max_shots = base_max + dialogue_shots + emotion_shots

    # Clamp to reasonable range (higher max for concurrent coverage)
    return (max(8, min(min_shots, 15)), max(12, min(max_shots, 25)))


def generate_beat_breakdown(
    scene: StoryScene,
    world_bible: Optional[Dict],
    previous_scene: Optional[StoryScene],
    next_scene: Optional[StoryScene],
) -> str:
    """Generate cinematic shot breakdown for a scene."""
    
    min_shots, max_shots = estimate_shot_count(scene)
    
    # Build world bible context
    wb_context = ""
    if world_bible:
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
        
        wb_context = "**Characters:**\n" + "\n".join(wb_chars) if wb_chars else ""
        wb_context += "\n\n**Locations:**\n" + "\n".join(wb_locs) if wb_locs else ""
    
    if not wb_context:
        wb_context = "[No world bible loaded - extract visual details from scene content]"
    
    # Build adjacent context
    prev_summary = "This is the first scene." if not previous_scene else f"Scene {previous_scene.id}: {previous_scene.title}\n{previous_scene.content[:300]}..."
    next_preview = "This is the final scene." if not next_scene else f"Scene {next_scene.id}: {next_scene.title}\n{next_scene.content[:200]}..."
    
    user_prompt = BEAT_WRITER_USER_PROMPT_TEMPLATE.format(
        world_bible=wb_context,
        scene_id=scene.id,
        scene_title=scene.title,
        scene_content=scene.content,
        previous_scene_summary=prev_summary,
        next_scene_preview=next_preview,
        min_shots=min_shots,
        max_shots=max_shots,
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


def score_beat_breakdown(raw_output: str, scene: StoryScene) -> int:
    """Score the quality of a beat breakdown."""
    score = 0
    
    # Shot count (25 pts)
    min_shots, max_shots = estimate_shot_count(scene)
    shot_count = len(re.findall(rf'###\s*{re.escape(scene.id)}[a-z]\s*\|', raw_output))
    if min_shots <= shot_count <= max_shots:
        score += 25
    elif shot_count > 0:
        score += 15
    
    # Keyframe presence (15 pts)
    kf_count = len(re.findall(r'\*\*Type:\*\*\s*KF', raw_output))
    score += min(15, kf_count * 8)
    
    # Shot type variety (15 pts)
    types_found = set(re.findall(r'\*\*Type:\*\*\s*(KF|DLG|RXN|BRL|INS|ACT)', raw_output))
    score += min(15, len(types_found) * 3)
    
    # Character tag preservation (15 pts)
    for char in scene.characters[:5]:  # Check up to 5
        if f"[{char}]" in raw_output or f"[{char.upper()}]" in raw_output:
            score += 3
    
    # Location tag presence (10 pts)
    for loc in scene.locations[:3]:  # Check up to 3
        if f"[LOC_{loc}]" in raw_output or f"[LOC_{loc.upper()}]" in raw_output:
            score += 4
    
    # Visual description quality (10 pts)
    visual_sections = re.findall(r'\*\*Visual Description:\*\*\s*\n(.+?)(?=\*\*|$)', raw_output, re.DOTALL)
    avg_length = sum(len(v.split()) for v in visual_sections) / max(len(visual_sections), 1)
    if avg_length >= 30:
        score += 10
    elif avg_length >= 20:
        score += 6
    elif avg_length >= 10:
        score += 3
    
    # Format compliance (10 pts)
    if "**Size:**" in raw_output:
        score += 3
    if "**Camera:**" in raw_output:
        score += 3
    if "**Transition:**" in raw_output:
        score += 4
    
    return min(100, score)


# ============================================================================
#  MAIN ORCHESTRATOR
# ============================================================================

class BeatWriterV2:
    """Orchestrates story-to-shots conversion."""

    def __init__(self, project_path: Path, dry_run: bool = False, concurrent: bool = True,
                 max_workers: int = None, llm_config: Optional[LLMConfig] = None):
        global _CURRENT_LLM_CONFIG

        self.project_path = project_path
        self.script_dir = project_path / "inputs" / "script"
        self.dry_run = dry_run
        self.concurrent = concurrent
        self.max_workers = max_workers or MAX_CONCURRENT_WORKERS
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

        # Reasoning: Decide on shot approach for this scene
        if self.enable_reasoning and self.reasoning.context and not self.dry_run:
            scene_context = f"Scene {scene.id}: {scene.title}\nCharacters: {scene.characters}\nContent: {scene.content[:200]}..."

            decision = self.reasoning.decide(
                options=[
                    "Dialogue-heavy coverage (DLG, RXN focus)",
                    "Action-oriented coverage (ACT, KF focus)",
                    "Atmospheric/establishing (BRL, INS focus)",
                    "Balanced mixed coverage"
                ],
                criteria=[
                    "Scene content and tone",
                    "Number of characters present",
                    "Emotional intensity",
                    "Pacing requirements"
                ],
                goal=f"Choose optimal shot coverage for scene {scene.id}",
                context=scene_context
            )
            self._safe_print(f"  🎬 Coverage: {decision.conclusion}")

        if self.dry_run:
            return (scene.id, f"### {scene.id}a | [DRY RUN] Establishing Shot\n**Type:** BRL\n\n[Dry run - no API call]\n")

        for iteration in range(1, MAX_ITERATIONS + 1):
            self._safe_print(f"  {progress} Scene {scene.id} → Iteration {iteration}: Generating shots...")

            raw_output = generate_beat_breakdown(
                scene=scene,
                world_bible=self.world_bible,
                previous_scene=previous_scene,
                next_scene=next_scene,
            )

            score = score_beat_breakdown(raw_output, scene)
            shot_count = len(re.findall(rf'###\s*{re.escape(scene.id)}[a-z]\s*\|', raw_output))

            self._safe_print(f"  {progress} Scene {scene.id} → Generated {shot_count} shots, score: {score}/100")

            if score >= QUALITY_THRESHOLD:
                self._safe_print(f"  ✓ Scene {scene.id} complete")
                return (scene.id, raw_output)

            if iteration < MAX_ITERATIONS:
                self._safe_print(f"  {progress} Scene {scene.id} → Below threshold, refining...")

        # Return best effort
        self._safe_print(f"  ⚠ Returning best effort for scene {scene.id}")
        return (scene.id, raw_output)
    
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

        # Start reasoning session for the batch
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

            # Analyze the story structure
            analysis = self.reasoning.analyze(
                f"Story with {total_scenes} scenes, {char_count} characters, {loc_count} locations",
                goal="Understand story pacing and plan shot breakdown strategy"
            )
            print(f"\n  🔍 Story Analysis: {analysis.conclusion[:80]}...")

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

            # Save reasoning session
            reasoning_path = self.script_dir / "BEAT_REASONING.json"
            reasoning_path.write_text(json.dumps(session.to_dict(), indent=2), encoding="utf-8")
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
