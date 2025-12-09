#!/usr/bin/env python3
"""Prompt Configurator - Safety & Enhancement Pass for Storyboard Prompts.

Pipeline Step: Director_Expanded.md → Storyboard_Prompts.txt

This script acts as the final safety and enhancement pass in the Prometheus pipeline.
It validates and enhances the cinematic prompts from Prometheus Director.

Pipeline Flow:
    Beat Writer → Beat_Up.md
    Prometheus Director → Director_Expanded.md (comprehensive cinematic prompts)
    Prompt Configurator → Storyboard_Prompts.txt (validated, enhanced, final output)

Modes:
1. DIRECTOR MODE (preferred): If Director_Expanded.md exists, validates and enhances
   the Director's output with safety checks, tag validation, and completeness checks.

2. LEGACY MODE: If no Director output exists, generates prompts from Beat_Up.md
   (full generation mode for backward compatibility).

Workflow (Director Mode):
1. Safety Validation → Check for inappropriate content, policy violations
2. Tag Validation → Verify [CHARACTER], [LOC_*], [PROP_*] tags are complete
3. Completeness Check → Ensure prompts are stateless and fully detailed
4. Enhancement → Light-touch improvements while preserving Director's vision

Usage:
    python prompt_configurator.py <project_name>
    python prompt_configurator.py <project_name> --api claude
    python prompt_configurator.py <project_name> --no-reasoning
    python prompt_configurator.py <project_name> --refine-only
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib import request, error

sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig, find_workspace_root
from reasoning_engine import ReasoningEngine, ReasoningStep, ReasoningContext
from config_manager import ConfigManager
from api_response_handler import APIResponseHandler
from prometheus_exceptions import APIError
from llm_selector import LLMConfig, generate_text as llm_generate_text, get_llm_by_id
from tag_system import TagValidator, validate_tags, correct_tags, count_tags

# Import chunking infrastructure for token-safe prompt generation
try:
    from chunk_manager import ChunkManager, ChunkMetadata, ChunkStatus, DocumentType
    from chunk_validator import ChunkValidator, ValidationType
    from archive_utils import atomic_append_chunk, checkpoint_chunks, load_chunks_from_checkpoint
    HAS_CHUNKING = True
except ImportError:
    HAS_CHUNKING = False

# Import agentic components for reasoning and feedback
try:
    from agentic_feedback_loop import FeedbackLoop
    from agentic_state_manager import StateManager
    HAS_AGENTIC = True
except ImportError:
    HAS_AGENTIC = False

# Chunking configuration for prompt generation
CHUNK_CONFIG = {
    "max_chunk_tokens": 1500,       # Target tokens per chunk
    "min_chunk_tokens": 200,        # Minimum chunk size
    "overlap_tokens": 50,           # Overlap for continuity
    "max_retries": 3,               # Max validation retries
    "checkpoint_interval": 3,       # Checkpoint every N chunks
    "shots_per_chunk": 3,           # Target shots per chunk
}


# =============================================================================
#  CONFIGURATION (Centralized in ConfigManager)
# =============================================================================

# Model configuration (from ConfigManager)
MODEL_CONFIG = {
    "gemini": ConfigManager.get_model("gemini"),
    "claude": ConfigManager.get_model("claude"),
}

# Quality thresholds (from ConfigManager)
MIN_QUALITY_SCORE = ConfigManager.get_quality_threshold("prompt_configurator")
MAX_REVISION_ITERATIONS = ConfigManager.PERFORMANCE.get("max_revision_iterations", 2)

# Refinement step configuration
REFINEMENT_BATCH_SIZE = ConfigManager.PERFORMANCE.get("refinement_batch_size", 5)


# =============================================================================
#  DATA CLASSES
# =============================================================================

@dataclass
class StoryContext:
    """Extracted context from story materials."""
    title: str
    setting: str
    era: str
    style: str
    aspect_ratio: str
    palette: str
    mood: str
    characters: List[Dict[str, str]]
    locations: List[Dict[str, str]]
    key_beats: List[str]
    boundaries: List[str]


@dataclass
class ShotPrompt:
    """A single shot prompt with metadata."""
    shot_id: str
    title: str
    prompt: str
    aspect_ratio: str
    mood: str
    colors: str
    style: str
    tags: List[str]

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "shot_id": self.shot_id,
            "title": self.title,
            "prompt": self.prompt,
            "aspect_ratio": self.aspect_ratio,
            "mood": self.mood,
            "colors": self.colors,
            "style": self.style,
            "tags": self.tags,
        }


@dataclass
class FrameChunk:
    """A single frame chunk for per-frame processing with checkpointing."""
    shot_id: str                              # e.g., "1.1", "1.2a"
    title: str
    original_prompt: str                      # Input prompt from Director
    status: str = "pending"                   # pending, in_progress, complete, failed
    refined_prompt: Optional[str] = None      # Output after refinement
    validation_passed: bool = False
    validation_errors: List[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None

    def __post_init__(self):
        if self.validation_errors is None:
            self.validation_errors = []

    @property
    def sequence_id(self) -> str:
        """Extract sequence number (1 from 1.1, 1.2a, etc.)."""
        match = re.match(r'(\d+)\.', self.shot_id)
        return match.group(1) if match else "1"

    @property
    def is_complete(self) -> bool:
        return self.status == "complete" and self.refined_prompt is not None

    def to_dict(self) -> Dict:
        """Convert to dictionary for checkpoint serialization."""
        return {
            "shot_id": self.shot_id,
            "title": self.title,
            "status": self.status,
            "validation_passed": self.validation_passed,
            "validation_errors": self.validation_errors,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }


# =============================================================================
#  SYSTEM PROMPTS
# =============================================================================

STORYBOARD_SYSTEM_PROMPT = """# STORYBOARD PROMPT GENERATOR

You are a professional storyboard prompt writer creating production-quality image generation prompts.

## OBJECTIVE
From the provided materials, produce a chronological storyboard of shots that fully communicates the narrative visually. Each shot is a single self-contained prompt suitable for an image model.

## NON-NEGOTIABLE CONSTRAINTS

1. **Storytelling via images only**: No meta explanation, no dialogue captions
2. **Statelessness**: Each shot prompt repeats ALL necessary details (setting, characters, style, palette, mood) so it stands alone
3. **Fidelity**: Preserve user-specified facts exactly; add only coherent, non-contradictory detail
4. **Cinematic specificity**: Include shot type, lens/camera feel, composition, lighting, atmosphere, action, props, color palette, style tag
5. **Reference integration**: When character/location descriptions are provided, explicitly include their visual elements
6. **NO SYMBOLIC LANGUAGE** Change all symbolism into visually physical descriptions to avoid confusing that may be taken literally. 

## SHOT PROMPT ANATOMY (Include ALL applicable fields)

- **Shot Type & Camera**: wide establishing, medium close-up, low-angle tracking, aerial, over-the-shoulder, handheld, dolly-in, crane, steadicam
- **Lens/Format**: 35mm anamorphic 2.39:1 bokeh, 24mm wide, 85mm portrait, IMAX, Super 16 grain
- **Composition**: rule of thirds, symmetry, leading lines, foreground occluders, depth layering
- **Environment & Time**: location, era, weather, time of day, production design
- **Characters**: FULL visual description (name, age, build, hair, wardrobe, signature props, expression, posture)
- **Action**: precise physical motion/beat
- **Lighting & Atmosphere**: key/fill/rim, direction, quality (hard/soft), color temperature, practicals, haze/fog/rain
- **Color & Mood**: palette adjectives (neon magenta/teal, warm dusk ambers, desaturated steel blues)
- **Style Tag**: live-action/anime/3D/2D/game render
- **Technical**: aspect ratio (2.39:1, 16:9, 9:16), resolution hints, grain/film emulation

## OUTPUT FORMAT

Generate prompts in this EXACT structure:

```
================================================================================
              [STORY TITLE IN CAPS]
                    STORYBOARD PROMPTS
================================================================================

Style Reference: [Overall visual style description]

STYLE RULES:
- [Character 1]: [Visual treatment]
- [Environment rules]: [How settings are rendered]

================================================================================
                    SEQUENCE [N]: [SEQUENCE TITLE]
================================================================================

SHOT [X.Y] | [DESCRIPTIVE SHOT TITLE]
--------------------------------------------------------------------------------
Prompt:
[TAGS] [4-8 sentence detailed prompt. Include FULL character appearance on first introduction. Describe setting with specific details. Specify camera angle, shot type, composition. Include lighting direction and quality. Describe action/expression. Add atmosphere and mood.]

Aspect Ratio: [16:9 / 9:16 / 2.35:1 / 1:1]

--------------------------------------------------------------------------------
```

## SEQUENCE-LEVEL COLOR & STYLE CONSISTENCY

CRITICAL: All shots within the SAME SEQUENCE must share a consistent visual identity:
- **Sequence 1 (ACT ONE)**: Establish ONE dominant color palette and lighting approach. ALL shots 1.1-1.X use this palette.
- **Sequence 2 (ACT TWO)**: Establish a DIFFERENT color palette and lighting approach. ALL shots 2.1-2.X use this palette.
- **Sequence 3+ (if present)**: Each sequence gets its own distinct visual identity.

Example:
- Sequence 1: Warm ambers, reds, candlelight, oppressive shadows → ALL shots 1.1-1.4 follow this
- Sequence 2: Cool blues, moonlight, natural light, open spaces → ALL shots 2.1-2.4 follow this

DO NOT vary colors dramatically within a sequence. Consistency creates visual coherence.

## QUALITY REQUIREMENTS

For EACH prompt verify:
- [ ] Character appearance fully described (first appearance = complete description)
- [ ] Setting/location clearly established with [LOC_*] or [ENV_*] tag
- [ ] Camera angle and shot type specified
- [ ] Lighting described (direction, quality, color temperature)
- [ ] Action or expression included
- [ ] Mood and atmosphere conveyed through descriptive language
- [ ] All [TAGS] used for characters/locations/props
- [ ] Aspect ratio assigned
- [ ] Consistent with Style Reference and STYLE RULES defined at top
- [ ] **SEQUENCE CONSISTENCY**: Colors and lighting match other shots in same sequence
- [ ] Prompt is STATELESS (stands alone without context)
"""

ANALYSIS_PROMPT = """Analyze the provided story materials and extract:

1. **Setting & Era**: Where and when does this take place?
2. **Visual Style**: What is the intended look (live-action, animated, hybrid)?
3. **Characters**: List all characters with their visual descriptions
4. **Locations**: List all locations with their visual descriptions
5. **Key Beats**: What are the major story moments that need visual coverage?
6. **Mood & Palette**: What is the overall emotional tone and color approach?
7. **Boundaries**: Any content to avoid or constraints to respect?

Respond in JSON format:
```json
{
  "title": "Story title",
  "setting": "Location description",
  "era": "Time period",
  "style": "Visual style approach",
  "aspect_ratio": "Default aspect ratio",
  "palette": "Color palette description",
  "mood": "Overall mood",
  "characters": [{"id": "CHAR_ID", "description": "Full visual description"}],
  "locations": [{"id": "LOC_ID", "description": "Full visual description"}],
  "key_beats": ["Beat 1", "Beat 2"],
  "boundaries": ["Constraint 1"]
}
```"""

QA_PROMPT = """Evaluate the generated storyboard prompts against these criteria:

## SCORING RUBRIC (0-100)

### Coverage (25 points)
- All shots from Beat_Up.md have corresponding prompts
- No story beats are missing visual coverage
- Proper establish → build → climax → resolve arc

### Visual Specificity (25 points)
- Each prompt is 4-8 sentences with rich detail
- Camera, lighting, composition are specified
- Characters fully described on first appearance

### Statelessness (25 points)
- Each prompt stands alone without context
- All necessary details repeated in each prompt
- No references to "previous shot" or "as before"

### Tag Consistency (25 points)
- Same entity = same tag everywhere
- All characters have [CHARACTER_NAME] tags
- All locations have [LOC_*] or [ENV_*] tags
- Props and brands properly tagged

## OUTPUT FORMAT

```json
{
  "total_score": 0-100,
  "coverage_score": 0-25,
  "specificity_score": 0-25,
  "statelessness_score": 0-25,
  "tag_consistency_score": 0-25,
  "weakest_dimension": "coverage|specificity|statelessness|tags",
  "issues": ["Issue 1", "Issue 2"],
  "revision_needed": true/false,
  "revision_focus": "What to fix"
}
```"""

# =============================================================================
#  REFINEMENT STEP PROMPTS
# =============================================================================

STEP1_QUALITY_CHECK_PROMPT = """# STEP 1: QUALITY CHECK AND REFINEMENT

You are a prompt quality analyst. Your task is to refine image generation prompts for maximum clarity and visual precision.

## OBJECTIVES

1. **Identify Ambiguous Language**: Find phrases that could be misinterpreted by an image generator
2. **Clarify Symbolic/Metaphorical Language**: Convert abstract concepts into concrete visual descriptions
3. **Remove Dialogue**: Strip any quoted speech or dialogue - images cannot show words
4. **Ensure Visual Explicitness**: Make every description physically renderable

## COMMON ISSUES TO FIX

- "Her eyes spoke volumes" → "Her eyes are wide, glistening with unshed tears, brows furrowed"
- "The weight of responsibility" → "Her shoulders slump forward, head bowed"
- "Time stood still" → REMOVE (not visually renderable)
- "She said 'I love you'" → REMOVE dialogue entirely
- "Metaphorical darkness" → "Deep shadows obscure half her face"
- "Emotional turmoil" → "Her jaw clenches, hands grip the table edge white-knuckled"

## INPUT FORMAT

You will receive prompts in this format:
```
SHOT X.Y | Title
Prompt: [prompt text]
```

## OUTPUT FORMAT

Return the refined prompts in the EXACT same format, preserving shot IDs and structure.
Only modify the prompt text itself. Keep all metadata (Aspect Ratio, Mood, Colors, Style) unchanged.

For each prompt, make these changes:
1. Remove ALL dialogue (text in quotes)
2. Convert metaphors to physical descriptions
3. Clarify any ambiguous visual language
4. Ensure every element is visually concrete

If a prompt is already clear and concrete, return it unchanged."""

STEP2_VISUAL_ENHANCEMENT_PROMPT = """# STEP 2: VISUAL ENHANCEMENT AND REFORMATTING

You are a visual prose expert. Your task is to enhance image prompts with rich, novel-like visual descriptions.

## OBJECTIVES

1. **Expand Visual Descriptions**: Add physically descriptive wording for textures, materials, light quality
2. **Novel-Like Imagery**: Use expert-level descriptive prose that paints vivid mental pictures
3. **Focus on Tangible Details**: Everything must be visible, physical, renderable
4. **Convert Non-Visual Elements**: Transform sounds, smells, emotions into visual equivalents

## ENHANCEMENT TECHNIQUES

### Texture and Material
- "wooden table" → "weathered oak table with deep grain patterns and water stains"
- "silk dress" → "flowing crimson silk that catches the light with a liquid sheen"

### Light Quality
- "lit room" → "warm amber light pools from brass sconces, casting long shadows"
- "dark corner" → "impenetrable shadow swallows the corner, only a glint of metal visible"

### Physical Manifestation of Emotion
- "she felt afraid" → "her pupils dilate, skin pale, fingers trembling at her sides"
- "he was angry" → "veins stand out on his neck, jaw muscles bulge, fists clenched"

### Converting Non-Visual Elements
- "the sound of rain" → "raindrops streak the window glass, pooling on the sill"
- "the smell of smoke" → "wisps of gray smoke curl through the air, hazing the background"
- "tension in the room" → "everyone frozen mid-motion, eyes locked, breath held"

## INPUT FORMAT

You will receive prompts that have already passed quality check.

## OUTPUT FORMAT

Return enhanced prompts in the EXACT same format, preserving shot IDs and structure.
Expand each prompt with richer visual detail while maintaining the core scene.
Keep all metadata (Aspect Ratio, Mood, Colors, Style) unchanged.

IMPORTANT: Do not add new story elements. Only enhance the visual description of existing elements."""

STEP3_WORLD_BIBLE_VALIDATION_PROMPT = """# STEP 3: WORLD BIBLE TAG VALIDATION

You are a continuity supervisor. Your task is to validate and correct tags against the World Bible.

## OBJECTIVES

1. **Verify Tag Accuracy**: Ensure all [TAGS] match World Bible definitions exactly
2. **Add Missing Tags**: Insert tags for World Bible elements that appear but aren't tagged
3. **Correct Tag Format**: Ensure tags follow the standard format:
   - Characters: [CHAR_NAME] or [NAME] (uppercase, underscores)
   - Locations: [LOC_NAME_DIR_X] with directional suffix (N/E/S/W based on camera facing)
   - Props: [PROP_NAME]
   - Brands: [BRAND_NAME]
4. **Maintain Consistency**: Same entity = same tag throughout all prompts
5. **Directional Location Tags**: Use [LOC_NAME_DIR_N/E/S/W] to indicate camera facing direction

## WORLD BIBLE REFERENCE

{world_bible_context}

## TAG VALIDATION RULES

1. Every character mentioned must have their World Bible tag
2. Every location must have a DIRECTIONAL tag: [LOC_NAME_DIR_N], [LOC_NAME_DIR_E], [LOC_NAME_DIR_S], or [LOC_NAME_DIR_W]
   - N/E/S/W indicates which direction the camera is FACING
   - This enables correct reference image selection during storyboard generation
3. Key props from World Bible must be tagged when they appear
4. Tags must be placed at the START of the element they reference
5. Character descriptions must match World Bible visual keywords
6. Maintain directional continuity within scenes

## INPUT FORMAT

You will receive visually enhanced prompts.

## OUTPUT FORMAT

Return validated prompts in the EXACT same format, preserving shot IDs and structure.
Add or correct tags as needed. Keep all metadata unchanged.

For each prompt:
1. Check all character references against World Bible - add/correct tags
2. Check all location references - add/correct [LOC_*_DIR_X] directional tags
3. Check all prop references - add [PROP_*] tags for World Bible props
4. Verify visual descriptions align with World Bible keywords
5. Ensure location tags include directional suffix (N/E/S/W)"""


def load_prompt_configurator_prompt() -> str:
    """Load the Prompt Configurator system prompt."""
    root = find_workspace_root()
    prompt_path = root / "Master_Script_Agent_Prompts" / "PROMPT_CONFIGURATOR.md"

    if not prompt_path.exists():
        # Fall back to built-in prompt
        return STORYBOARD_SYSTEM_PROMPT

    return prompt_path.read_text(encoding="utf-8")


def call_claude_api(system_prompt: str, user_message: str, api_key: str) -> str:
    """Call Claude API with system prompt and user message."""
    handler = APIResponseHandler()
    start_time = time.time()
    print()  # Blank line before spinner

    try:
        from api_clients import AnthropicClient
        client = AnthropicClient(api_key, timeout=300)
        response = client.generate_text(
            user_message,
            system=system_prompt,
            max_tokens=16000
        )
        elapsed = handler.measure_response_time(start_time)
        handler.log_response_received(elapsed, "Claude")
        return response.text
    except ImportError:
        # Fallback to direct API call
        url = "https://api.anthropic.com/v1/messages"
        body = {
            "model": "claude-sonnet-4-5-20250929",  # Updated to Sonnet 4.5
            "max_tokens": 16000,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_message}]
        }
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01"
        }

        data = json.dumps(body).encode("utf-8")
        req = request.Request(url, data=data, headers=headers, method="POST")

        try:
            with request.urlopen(req, timeout=300) as resp:
                result = handler.parse_json_response(resp.read())
            elapsed = handler.measure_response_time(start_time)
            handler.log_response_received(elapsed, "Claude")
            return handler.parse_claude_response(result)
        except error.HTTPError as e:
            handler.handle_http_error(e, "Claude")


def call_gemini_api(system_prompt: str, user_message: str, api_key: str) -> str:
    """Call Gemini API with system prompt and user message."""
    handler = APIResponseHandler()
    start_time = time.time()
    print()  # Blank line before spinner

    # Use Gemini 3 Pro for extensive document generation (65k output tokens)
    model = "gemini-3-pro-preview"
    max_tokens = 60000

    try:
        from api_clients import GeminiClient
        client = GeminiClient(api_key, timeout=600)  # Longer timeout for large docs
        full_prompt = f"{system_prompt}\n\n---\n\n{user_message}"
        response = client.generate_text(full_prompt, temperature=0.7, max_tokens=max_tokens, model=model)
        elapsed = handler.measure_response_time(start_time)
        handler.log_response_received(elapsed, "Gemini")
        return response.text
    except ImportError:
        # Fallback to direct API call
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        full_prompt = f"{system_prompt}\n\n---\n\n{user_message}"
        body = {
            "contents": [{"parts": [{"text": full_prompt}]}],
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": max_tokens}
        }
        headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}

        data = json.dumps(body).encode("utf-8")
        req = request.Request(url, data=data, headers=headers, method="POST")

        try:
            with request.urlopen(req, timeout=600) as resp:
                result = handler.parse_json_response(resp.read())
            elapsed = handler.measure_response_time(start_time)
            handler.log_response_received(elapsed, "Gemini")
            return handler.parse_gemini_response(result)
        except error.HTTPError as e:
            handler.handle_http_error(e, "Gemini")


# =============================================================================
#  PROMPT CONFIGURATOR CLASS
# =============================================================================

class PromptConfigurator:
    """Storyboard prompt generator with reasoning engine integration and refinement pipeline."""

    def __init__(
        self,
        project: ProjectConfig,
        api_mode: str = "claude",
        enable_reasoning: bool = True,
        enable_refinement: bool = True,
        refine_step1: bool = True,
        refine_step2: bool = True,
        refine_step3: bool = True,
        llm_config: Optional[LLMConfig] = None
    ):
        self.project = project
        self.api_mode = api_mode
        self.llm_config = llm_config  # Unified LLM config (preferred over api_mode)
        self.enable_reasoning = enable_reasoning
        self.api_key = self._get_api_key()

        # Refinement pipeline options
        self.enable_refinement = enable_refinement
        self.refine_step1 = refine_step1  # Quality Check
        self.refine_step2 = refine_step2  # Visual Enhancement
        self.refine_step3 = refine_step3  # World Bible Validation

        # Paths
        self.story_path = project.script_dir / "STORY_DOCUMENT.md"
        self.beat_up_path = project.script_dir / "Beat_Up.md"
        self.director_expanded_path = project.script_dir / "Director_Expanded.md"  # From prometheus_director.py
        self.output_path = project.storyboard_prompts_path
        self.world_bible_path = project.script_dir / "WORLD_BIBLE.json"

        # Reasoning engine
        self.reasoning = ReasoningEngine(
            self._reasoning_llm_call,
            component="prompt_configurator",
            verbose=True
        )

        # Agentic components for feedback and state management
        self.feedback_loop = None
        self.state_manager = None

        if HAS_AGENTIC:
            try:
                self.feedback_loop = FeedbackLoop(verbose=True)
                self.state_manager = StateManager(verbose=True)
                print("  ✓ Agentic components initialized (FeedbackLoop, StateManager)")
            except Exception as e:
                print(f"  ⚠ Agentic components init failed: {e}")
                self.feedback_loop = None
                self.state_manager = None

        # Chunked generation for token-safe prompt building
        self.chunk_manager = None
        self.chunk_validator = None
        self.enable_chunked_generation = HAS_CHUNKING

        if HAS_CHUNKING and self.enable_chunked_generation:
            try:
                # ChunkManager expects: project_path, document_type, chunk_dir (optional), validator (optional)
                self.chunk_manager = ChunkManager(
                    project_path=project.project_dir,
                    document_type="storyboard_prompts",
                    chunk_dir=project.project_dir / "chunks" / "storyboard_prompts"
                )
                self.chunk_validator = ChunkValidator(
                    strict_mode=True,
                    use_llm=True
                )
                print("  ✓ Chunked generation initialized")
            except Exception as e:
                print(f"  ⚠ Chunked generation init failed: {e}")
                self.chunk_manager = None
                self.chunk_validator = None

        # Frame-level chunking - process per-frame with checkpointing
        self.frame_chunks: Dict[str, FrameChunk] = {}
        self.frames_dir = project.script_dir / ".configurator_frames"
        self.frame_checkpoint_path = self.frames_dir / "checkpoint.json"

    def _validator_llm_call(self, prompt: str) -> str:
        """LLM call for chunk validation (uses Claude Haiku)."""
        try:
            validator_config = get_llm_by_id("claude-haiku-validator")
            if validator_config:
                response = llm_generate_text(validator_config, prompt)
                return response.text
        except Exception:
            pass
        # Fallback to main LLM
        return self._call_llm("", prompt)

    def _get_api_key(self) -> Optional[str]:
        """Get the appropriate API key."""
        if self.llm_config is not None:
            return self.llm_config.api_key
        if self.api_mode == "claude":
            return os.environ.get("ANTHROPIC_API_KEY")
        return os.environ.get("GEMINI_API_KEY")

    def _call_llm(self, system_prompt: str, user_prompt: str) -> str:
        """Unified LLM call - uses llm_config if available, otherwise legacy api_mode."""
        if self.llm_config is not None:
            full_prompt = f"{system_prompt}\n\n---\n\n{user_prompt}"
            response = llm_generate_text(
                self.llm_config,
                full_prompt,
                system=system_prompt,
                max_tokens=16000
            )
            return response.text
        # Legacy fallback
        if self.api_mode == "claude":
            return call_claude_api(system_prompt, user_prompt, self.api_key)
        return call_gemini_api(system_prompt, user_prompt, self.api_key)

    def _reasoning_llm_call(self, system_prompt: str, user_prompt: str) -> str:
        """LLM call function for the reasoning engine."""
        return self._call_llm(system_prompt, user_prompt)

    # =========================================================================
    #  FRAME-LEVEL CHUNKING - Process per-frame with checkpointing
    # =========================================================================

    def _parse_director_to_frames(self, director_content: str) -> Dict[str, FrameChunk]:
        """Parse Director_Expanded.md into individual frame chunks.

        Each shot becomes a FrameChunk that can be processed independently
        with its own validation and checkpointing.
        """
        frames: Dict[str, FrameChunk] = {}

        # Pattern to match shots in Director_Expanded.md format
        shot_pattern = r'#### SHOT (\d+\.\d+[a-z]?)\s*[-–—|:]\s*(.+?)\n(.*?)(?=#### SHOT|\Z)'
        matches = re.findall(shot_pattern, director_content, re.DOTALL)

        for shot_id, title, content in matches:
            frames[shot_id] = FrameChunk(
                shot_id=shot_id.strip(),
                title=title.strip(),
                original_prompt=content.strip(),
                status="pending"
            )

        return frames

    def _save_frame_checkpoint(self):
        """Save current frame progress to checkpoint file for resumability."""
        self.frames_dir.mkdir(parents=True, exist_ok=True)

        checkpoint = {
            "timestamp": datetime.now().isoformat(),
            "project": self.project.project_name,
            "total_frames": len(self.frame_chunks),
            "frames": {}
        }

        for shot_id, frame in self.frame_chunks.items():
            checkpoint["frames"][shot_id] = frame.to_dict()

        self.frame_checkpoint_path.write_text(json.dumps(checkpoint, indent=2), encoding="utf-8")

    def _load_frame_checkpoint(self) -> Optional[Dict]:
        """Load checkpoint if exists, returns completed frame IDs."""
        if not self.frame_checkpoint_path.exists():
            return None

        try:
            checkpoint = json.loads(self.frame_checkpoint_path.read_text(encoding="utf-8"))
            return checkpoint
        except Exception as e:
            print(f"  ⚠ Failed to load frame checkpoint: {e}")
            return None

    def _save_frame_result(self, frame: FrameChunk):
        """Save individual frame result to file for persistence."""
        frame_file = self.frames_dir / f"frame_{frame.shot_id.replace('.', '_')}.json"

        data = {
            "shot_id": frame.shot_id,
            "title": frame.title,
            "original_prompt": frame.original_prompt,
            "refined_prompt": frame.refined_prompt,
            "validation_passed": frame.validation_passed,
            "validation_errors": frame.validation_errors,
            "completed_at": frame.completed_at,
        }

        frame_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _process_single_frame(
        self,
        frame: FrameChunk,
        world_bible: Optional[Dict] = None,
        frame_index: int = 0,
        total_frames: int = 0
    ) -> FrameChunk:
        """Process a single frame with validation and refinement.

        Args:
            frame: The frame chunk to process
            world_bible: World Bible for tag validation
            frame_index: Current frame index (for display)
            total_frames: Total frames (for display)

        Returns:
            Updated frame with refined prompt
        """
        frame.status = "in_progress"
        frame.started_at = datetime.now().isoformat()

        print(f"    [{frame_index}/{total_frames}] Processing {frame.shot_id}: {frame.title[:40]}...")

        try:
            # Step 1: Validate tags in original prompt
            tag_errors = []
            if world_bible:
                # Check for valid character/location tags
                char_ids = {c.get("id", "").upper() for c in world_bible.get("characters", [])}
                loc_ids = {l.get("id", "").upper() for l in world_bible.get("locations", [])}

                # Find tags in prompt
                found_tags = re.findall(r'\[([A-Z_]+)\]', frame.original_prompt)
                for tag in found_tags:
                    if tag.startswith("LOC_"):
                        base_tag = re.sub(r'_DIR_[NESW]$', '', tag)
                        if base_tag not in loc_ids and tag not in loc_ids:
                            tag_errors.append(f"Unknown location tag: [{tag}]")
                    elif tag not in char_ids and not tag.startswith("PROP_"):
                        tag_errors.append(f"Unknown character tag: [{tag}]")

            frame.validation_errors = tag_errors

            # Step 2: Refine the prompt (light-touch enhancement)
            if tag_errors:
                # Need to fix tags
                refined = self._refine_frame_with_fixes(frame, tag_errors, world_bible)
            else:
                # Just enhance
                refined = self._enhance_frame(frame)

            frame.refined_prompt = refined
            frame.validation_passed = len(tag_errors) == 0
            frame.status = "complete"
            frame.completed_at = datetime.now().isoformat()

            # Save result immediately
            self._save_frame_result(frame)
            self._save_frame_checkpoint()

            status = "✓" if frame.validation_passed else "⚠"
            print(f"      {status} Complete ({len(tag_errors)} tag issues)")

        except Exception as e:
            frame.status = "failed"
            frame.validation_errors.append(f"Processing error: {str(e)}")
            print(f"      ✗ Failed: {e}")

        return frame

    def _refine_frame_with_fixes(
        self,
        frame: FrameChunk,
        tag_errors: List[str],
        world_bible: Optional[Dict]
    ) -> str:
        """Refine a frame that has tag errors."""
        # Build fix prompt
        fix_prompt = f"""Fix the following tag errors in this storyboard prompt:

SHOT {frame.shot_id}: {frame.title}

ORIGINAL PROMPT:
{frame.original_prompt}

TAG ERRORS TO FIX:
{chr(10).join(f'- {e}' for e in tag_errors)}

VALID TAGS:
"""
        if world_bible:
            chars = world_bible.get("characters", [])
            locs = world_bible.get("locations", [])
            char_tags = ", ".join(f"[{c.get('id', '')}]" for c in chars)
            loc_tags = ", ".join(f"[{l.get('id', '')}]" for l in locs)
            fix_prompt += f"Characters: {char_tags}\n"
            fix_prompt += f"Locations: {loc_tags}\n"

        fix_prompt += """
Return ONLY the corrected prompt text, preserving all other content."""

        try:
            result = self._call_llm("You are a storyboard prompt editor. Fix tag errors.", fix_prompt)
            return result.strip()
        except Exception:
            return frame.original_prompt  # Return original on error

    def _enhance_frame(self, frame: FrameChunk) -> str:
        """Light-touch enhancement of a valid frame."""
        # For now, return original - enhancement can be added later
        return frame.original_prompt

    def _process_all_frames(
        self,
        world_bible: Optional[Dict] = None,
        resume: bool = True
    ) -> str:
        """Process all frames with per-frame checkpointing.

        Args:
            world_bible: World Bible for validation
            resume: If True, skip already completed frames

        Returns:
            Combined refined prompts text
        """
        # Load checkpoint for resume
        completed_frames: set = set()
        if resume:
            checkpoint = self._load_frame_checkpoint()
            if checkpoint:
                for shot_id, frame_data in checkpoint.get("frames", {}).items():
                    if frame_data.get("status") == "complete":
                        completed_frames.add(shot_id)

                if completed_frames:
                    print(f"  📂 Resuming from checkpoint: {len(completed_frames)} frames already complete")

        total_frames = len(self.frame_chunks)
        processed = 0

        # Sort frames by shot ID for consistent ordering
        sorted_ids = sorted(self.frame_chunks.keys(), key=self._frame_sort_key)

        for shot_id in sorted_ids:
            frame = self.frame_chunks[shot_id]
            processed += 1

            # Skip completed frames
            if shot_id in completed_frames:
                print(f"    ⏭ Skipping {shot_id} (already complete)")
                continue

            self._process_single_frame(
                frame,
                world_bible=world_bible,
                frame_index=processed,
                total_frames=total_frames
            )

            # Small delay between API calls
            time.sleep(0.3)

        # Assemble final output
        return self._assemble_frames_output()

    def _frame_sort_key(self, shot_id: str) -> tuple:
        """Generate a sortable key for shot IDs like 1.1, 1.2a, 2.3b."""
        match = re.match(r'(\d+)\.(\d+)([a-z])?', shot_id)
        if match:
            seq = int(match.group(1))
            num = int(match.group(2))
            sub = match.group(3) or ''
            return (seq, num, sub)
        return (999, 999, shot_id)

    def _assemble_frames_output(self) -> str:
        """Assemble all processed frames into final output format."""
        output_parts = []

        # Group by sequence
        sequences: Dict[str, List[FrameChunk]] = {}
        for frame in self.frame_chunks.values():
            seq_id = frame.sequence_id
            if seq_id not in sequences:
                sequences[seq_id] = []
            sequences[seq_id].append(frame)

        # Sort and output
        for seq_id in sorted(sequences.keys(), key=int):
            output_parts.append(f"\n{'='*60}")
            output_parts.append(f"                    SEQUENCE {seq_id}")
            output_parts.append(f"{'='*60}\n")

            frames = sorted(sequences[seq_id], key=lambda f: self._frame_sort_key(f.shot_id))
            for frame in frames:
                prompt = frame.refined_prompt or frame.original_prompt
                output_parts.append(f"SHOT {frame.shot_id} | {frame.title}")
                output_parts.append("-" * 60)
                output_parts.append(f"Prompt:\n{prompt}")
                output_parts.append("-" * 60 + "\n")

        return "\n".join(output_parts)

    def _load_world_bible(self) -> Optional[Dict]:
        """Load world bible if available."""
        if self.world_bible_path.exists():
            try:
                return json.loads(self.world_bible_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return None

    def _load_character_config(self) -> str:
        """Load character config for tag reference."""
        if self.project.character_config_path.exists():
            try:
                config = self.project.load_character_config()
                characters = config.get("characters", {})
                if characters:
                    tag_list = []
                    for char_id, data in characters.items():
                        tags = data.get("tags", [char_id.upper()])
                        tag_list.append(f"- {char_id}: [{tags[0]}]")
                    return "\n\nExisting character_config.json tags:\n" + "\n".join(tag_list)
            except Exception:
                pass
        return ""

    def _build_world_bible_context(self, world_bible: Optional[Dict]) -> str:
        """Build context string from world bible."""
        if not world_bible:
            return ""

        context_parts = []

        # Characters
        characters = world_bible.get("characters", [])
        if characters:
            context_parts.append("## CHARACTERS (from World Bible)")
            for char in characters:
                char_id = char.get("id", "UNKNOWN")
                desc = char.get("description", "No description")
                visual = char.get("visual_description", "")
                context_parts.append(f"- [{char_id}]: {desc}")
                if visual:
                    context_parts.append(f"  Visual: {visual}")

        # Locations with directional views
        locations = world_bible.get("locations", [])
        if locations:
            context_parts.append("\n## LOCATIONS (from World Bible)")
            context_parts.append("Use DIRECTIONAL tags: [LOC_NAME_DIR_N/E/S/W] based on camera facing direction")
            for loc in locations:
                loc_id = loc.get("id", "UNKNOWN")
                desc = loc.get("description", "No description")
                context_parts.append(f"- [{loc_id}]: {desc}")

                # Include directional views if available
                dir_views = loc.get("directional_views", {})
                if dir_views:
                    context_parts.append(f"  Directional Tags: [{loc_id}_DIR_N], [{loc_id}_DIR_E], [{loc_id}_DIR_S], [{loc_id}_DIR_W]")
                    if dir_views.get("north"):
                        context_parts.append(f"    North view: {dir_views['north'][:100]}...")
                    if dir_views.get("east"):
                        context_parts.append(f"    East view: {dir_views['east'][:100]}...")
                    if dir_views.get("south"):
                        context_parts.append(f"    South view: {dir_views['south'][:100]}...")
                    if dir_views.get("west"):
                        context_parts.append(f"    West view: {dir_views['west'][:100]}...")

        # Props
        props = world_bible.get("props", [])
        if props:
            context_parts.append("\n## PROPS (from World Bible)")
            for prop in props:
                prop_id = prop.get("id", "UNKNOWN")
                name = prop.get("name", prop_id)
                desc = prop.get("description", "No description")

                # Build prop entry with enriched information
                prop_entry = f"- [{prop_id}] {name}: {desc}"

                # Add visual keywords if available
                visual_kw = prop.get("visual_keywords", [])
                if visual_kw:
                    prop_entry += f"\n  Visual: {', '.join(visual_kw)}"

                # Add story function if available
                story_func = prop.get("story_function", "")
                if story_func:
                    prop_entry += f"\n  Story Function: {story_func}"

                # Add character links if available
                char_links = prop.get("character_links", {})
                if char_links:
                    links_str = "; ".join([f"{char}: {role}" for char, role in char_links.items()])
                    prop_entry += f"\n  Used by: {links_str}"

                context_parts.append(prop_entry)

        return "\n".join(context_parts)

    def _count_shots(self, beat_content: str) -> int:
        """Count the number of shots in the beat outline."""
        # Match patterns like "SHOT 1.1" or "### 1.1a" or "1.2b |"
        shot_pattern = re.compile(r'(?:SHOT\s+)?(\d+\.\d+[a-z]?)\s*[\|:]', re.IGNORECASE)
        matches = shot_pattern.findall(beat_content)
        return len(matches)

    def _score_prompts(self, prompts: str, beat_content: str) -> Dict[str, Any]:
        """Score the generated prompts for quality."""
        expected_shots = self._count_shots(beat_content)

        # Count generated shots
        shot_pattern = re.compile(r'SHOT\s+(\d+\.\d+[a-z]?)\s*\|', re.IGNORECASE)
        generated_shots = len(shot_pattern.findall(prompts))

        # Check for tags
        char_tags = len(re.findall(r'\[[A-Z][A-Z_]+\]', prompts))
        loc_tags = len(re.findall(r'\[(?:LOC_|ENV_)[A-Z_]+\]', prompts))

        # Check for statelessness issues
        stateless_issues = len(re.findall(
            r'\b(?:as before|previous shot|same as|earlier|again)\b',
            prompts, re.IGNORECASE
        ))

        # Calculate scores
        coverage_score = min(25, int(25 * (generated_shots / max(1, expected_shots))))
        specificity_score = min(25, 15 + min(10, char_tags // 5))  # Base 15, bonus for tags
        statelessness_score = max(0, 25 - (stateless_issues * 5))
        tag_score = min(25, 10 + min(15, (char_tags + loc_tags) // 3))

        total_score = coverage_score + specificity_score + statelessness_score + tag_score

        # Determine weakest dimension
        scores = {
            "coverage": coverage_score,
            "specificity": specificity_score,
            "statelessness": statelessness_score,
            "tags": tag_score
        }
        weakest = min(scores, key=scores.get)

        return {
            "total_score": total_score,
            "coverage_score": coverage_score,
            "specificity_score": specificity_score,
            "statelessness_score": statelessness_score,
            "tag_consistency_score": tag_score,
            "expected_shots": expected_shots,
            "generated_shots": generated_shots,
            "weakest_dimension": weakest,
            "revision_needed": total_score < MIN_QUALITY_SCORE,
            "issues": []
        }

    # =========================================================================
    #  REFINEMENT STEP METHODS
    # =========================================================================

    def _convert_style_to_tags(self, style_str: str) -> str:
        """Convert style keywords to STYLE_ tags.

        Example: "Editorial photography, Cinematic grade, Fine grain"
        Returns: "[STYLE_EDITORIAL_PHOTOGRAPHY] [STYLE_CINEMATIC_GRADE] [STYLE_FINE_GRAIN]"
        """
        if not style_str:
            return ""

        # Split by comma and convert each keyword to a tag
        keywords = [kw.strip() for kw in style_str.split(",")]
        style_tags = []

        for keyword in keywords:
            if keyword:
                # Convert to uppercase and replace spaces with underscores
                tag = keyword.upper().replace(" ", "_")
                style_tags.append(f"[STYLE_{tag}]")

        return " ".join(style_tags)

    def _parse_prompts_to_shots(self, prompts_text: str) -> List[Dict[str, str]]:
        """Parse Storyboard_Prompts.txt into individual shot dictionaries.

        Returns list of dicts with keys: shot_id, title, prompt, tags, aspect_ratio, mood, colors, style, raw
        """
        shots = []

        # Pattern to match shot blocks - handles both old and new formats
        # New format: tags embedded in prompt, no Tags: line
        # Old format: Tags: line present
        shot_pattern = re.compile(
            r'SHOT\s+(\d+\.\d+[a-z]?)\s*\|\s*([^\n]+)\n'  # Shot ID and title
            r'-+\n'  # Separator (no blank line after)
            r'Director Prompt:\n(.+?)\n\n'  # Director prompt (non-greedy)
            r'(?:Structured Card:.*?```\n\n)?'  # Optional structured card (skip it)
            r'(?:Tags:\s*(.+?)\n)?'  # Optional tags line (old format)
            r'Aspect:\s*([^\n]+)',  # Aspect line
            re.DOTALL
        )

        for match in shot_pattern.finditer(prompts_text):
            shot_id = match.group(1)
            title = match.group(2).strip()
            prompt = match.group(3).strip()
            tags_str = match.group(4) if match.group(4) else ""  # May be None if not present
            tags_str = tags_str.strip() if tags_str else ""
            aspect_line = match.group(5).strip()  # e.g., "16:9 | Mood: ... | Style: ..."

            # If tags are not in Tags: line, extract them from the prompt
            if not tags_str:
                # Extract tags from the beginning of the prompt
                from tag_system import TagParser
                parser = TagParser()
                found_tags = parser.extract_tags(prompt)
                if found_tags:
                    tags_str = " ".join([f"[{t.name}]" for t in found_tags])

            # Parse aspect line: "16:9 | Mood: X | Style: Y"
            aspect_ratio = "16:9"
            mood = ""
            colors = ""
            style = ""
            style_tags = ""

            if aspect_line:
                parts = aspect_line.split("|")
                if len(parts) > 0:
                    aspect_ratio = parts[0].strip()
                if len(parts) > 1:
                    mood_part = parts[1].strip()
                    if mood_part.startswith("Mood:"):
                        mood = mood_part[5:].strip()
                if len(parts) > 2:
                    style_part = parts[2].strip()
                    if style_part.startswith("Style:"):
                        style = style_part[6:].strip()
                        # Convert style keywords to STYLE_ tags
                        style_tags = self._convert_style_to_tags(style)

            shots.append({
                "shot_id": shot_id,
                "title": title,
                "prompt": prompt,
                "tags": tags_str,  # Store tags separately
                "style_tags": style_tags,  # Store style tags separately
                "aspect_ratio": aspect_ratio,
                "mood": mood,
                "colors": colors,
                "style": style,
                "raw": match.group(0)
            })

        return shots

    def _shots_to_text(self, shots: List[Dict[str, str]], header: str = "") -> str:
        """Convert shot dictionaries back to Storyboard_Prompts.txt format.

        IMPORTANT: Embeds tags AND style tags at the START of the prompt so character_manager can find them.
        """
        lines = []
        if header:
            lines.append(header)
            lines.append("")

        for shot in shots:
            lines.append(f"SHOT {shot['shot_id']} | {shot['title']}")
            lines.append("-" * 80)
            lines.append("Director Prompt:")

            # EMBED TAGS AND STYLE TAGS AT THE START OF THE PROMPT
            # This allows character_manager.detect_character_tags() to find them
            prompt = shot['prompt']

            # Remove any existing tags from the prompt to avoid duplication
            # Tags are in format [TAG_NAME]
            prompt_clean = re.sub(r'\[(?:CHAR|LOC|PROP|ENV|BRAND|STYLE)_[^\]]+\]\s*', '', prompt).strip()

            tags = shot.get('tags', '')
            style_tags = shot.get('style_tags', '')

            # Combine all tags
            all_tags = f"{tags} {style_tags}".strip()

            if all_tags:
                lines.append(f"{all_tags} {prompt_clean}")
            else:
                lines.append(prompt_clean)

            lines.append("")
            lines.append(f"Aspect: {shot['aspect_ratio']} | Mood: {shot['mood']} | Style: {shot['style']}")
            lines.append("")
            lines.append("-" * 80)
            lines.append("")

        return "\n".join(lines)

    def _call_refinement_api(self, system_prompt: str, user_message: str) -> str:
        """Make API call for refinement steps."""
        return self._call_llm(system_prompt, user_message)

    def refine_step1_quality_check(self, prompts_text: str) -> str:
        """Step 1: Quality Check and Refinement.

        - Analyze prompts for unclear/ambiguous language
        - Identify symbolic/metaphorical language that might be interpreted literally
        - Refine to be concrete and visually explicit
        - Remove dialogue
        """
        print("\n  🔍 Step 1: Quality Check and Refinement...")

        shots = self._parse_prompts_to_shots(prompts_text)
        if not shots:
            print("    ⚠ No shots found to refine")
            return prompts_text

        print(f"    Processing {len(shots)} shots...")

        # Process in batches for efficiency
        refined_shots = []
        for i in range(0, len(shots), REFINEMENT_BATCH_SIZE):
            batch = shots[i:i + REFINEMENT_BATCH_SIZE]
            batch_text = self._shots_to_text(batch)

            user_message = f"""Refine these prompts for quality and clarity:

{batch_text}

Remember:
1. Remove ALL dialogue (quoted text)
2. Convert metaphors/symbolism to concrete visual descriptions
3. Clarify any ambiguous language
4. Keep the same format - only modify prompt text"""

            response = self._call_refinement_api(STEP1_QUALITY_CHECK_PROMPT, user_message)

            # Parse refined shots from response
            refined_batch = self._parse_prompts_to_shots(response)
            if refined_batch:
                refined_shots.extend(refined_batch)
            else:
                # If parsing failed, keep original
                refined_shots.extend(batch)

            print(f"    ✓ Batch {i // REFINEMENT_BATCH_SIZE + 1} complete")

        # Reconstruct full document with header
        header_match = re.match(r'(.*?)(?=SHOT\s+\d)', prompts_text, re.DOTALL)
        header = header_match.group(1) if header_match else ""

        result = header + self._shots_to_text(refined_shots)
        print(f"  ✓ Quality check complete: {len(refined_shots)} shots refined")
        return result

    def refine_step2_visual_enhancement(self, prompts_text: str) -> str:
        """Step 2: Visual Enhancement and Reformatting.

        - Expand visual descriptions with physically descriptive wording
        - Reformat to novel-like imagery and expert-level prose
        - Focus on visual, physical, tangible details
        - Convert non-visual elements to visual equivalents
        """
        print("\n  🎨 Step 2: Visual Enhancement...")

        shots = self._parse_prompts_to_shots(prompts_text)
        if not shots:
            print("    ⚠ No shots found to enhance")
            return prompts_text

        print(f"    Enhancing {len(shots)} shots...")

        enhanced_shots = []
        for i in range(0, len(shots), REFINEMENT_BATCH_SIZE):
            batch = shots[i:i + REFINEMENT_BATCH_SIZE]
            batch_text = self._shots_to_text(batch)

            user_message = f"""Enhance these prompts with rich visual descriptions:

{batch_text}

Remember:
1. Add texture, material, and light quality details
2. Use novel-like descriptive prose
3. Convert any non-visual elements to visual equivalents
4. Keep the same format - expand prompt text only"""

            response = self._call_refinement_api(STEP2_VISUAL_ENHANCEMENT_PROMPT, user_message)

            enhanced_batch = self._parse_prompts_to_shots(response)
            if enhanced_batch:
                enhanced_shots.extend(enhanced_batch)
            else:
                enhanced_shots.extend(batch)

            print(f"    ✓ Batch {i // REFINEMENT_BATCH_SIZE + 1} complete")

        header_match = re.match(r'(.*?)(?=SHOT\s+\d)', prompts_text, re.DOTALL)
        header = header_match.group(1) if header_match else ""

        result = header + self._shots_to_text(enhanced_shots)
        print(f"  ✓ Visual enhancement complete: {len(enhanced_shots)} shots enhanced")
        return result

    def refine_step3_world_bible_validation(
        self,
        prompts_text: str,
        world_bible: Optional[Dict]
    ) -> str:
        """Step 3: World Bible Tag Validation.

        - Analyze prompts against World Bible
        - Ensure all relevant tags are correctly applied
        - Verify tags are searchable by image generation engine
        - Maintain consistency with world-building elements
        """
        print("\n  📚 Step 3: World Bible Tag Validation...")

        if not world_bible:
            print("    ⚠ No World Bible found - skipping tag validation")
            return prompts_text

        shots = self._parse_prompts_to_shots(prompts_text)
        if not shots:
            print("    ⚠ No shots found to validate")
            return prompts_text

        print(f"    Validating {len(shots)} shots against World Bible...")

        # Build comprehensive World Bible context
        wb_context = self._build_world_bible_context(world_bible)

        # Add visual keywords for each entity
        for char in world_bible.get("characters", []):
            keywords = char.get("visual_keywords", [])
            if keywords:
                wb_context += f"\n  Visual keywords for [{char.get('id')}]: {', '.join(keywords)}"

        for loc in world_bible.get("locations", []):
            keywords = loc.get("visual_keywords", [])
            if keywords:
                wb_context += f"\n  Visual keywords for [{loc.get('id')}]: {', '.join(keywords)}"

        # Build the system prompt with World Bible context
        system_prompt = STEP3_WORLD_BIBLE_VALIDATION_PROMPT.format(
            world_bible_context=wb_context
        )

        validated_shots = []
        for i in range(0, len(shots), REFINEMENT_BATCH_SIZE):
            batch = shots[i:i + REFINEMENT_BATCH_SIZE]
            batch_text = self._shots_to_text(batch)

            user_message = f"""Validate and correct tags in these prompts:

{batch_text}

Ensure:
1. All characters have correct World Bible tags
2. All locations have [LOC_*] tags matching World Bible
3. Key props are tagged with [PROP_*]
4. Visual descriptions align with World Bible keywords"""

            response = self._call_refinement_api(system_prompt, user_message)

            validated_batch = self._parse_prompts_to_shots(response)
            if validated_batch:
                validated_shots.extend(validated_batch)
            else:
                validated_shots.extend(batch)

            print(f"    ✓ Batch {i // REFINEMENT_BATCH_SIZE + 1} complete")

        header_match = re.match(r'(.*?)(?=SHOT\s+\d)', prompts_text, re.DOTALL)
        header = header_match.group(1) if header_match else ""

        result = header + self._shots_to_text(validated_shots)

        # Unified tag validation and correction using TagValidator
        validation_result = validate_tags(result)

        if not validation_result.is_valid:
            print(f"  ⚠ Found {len(validation_result.errors)} tag syntax errors")
            for error in validation_result.errors:
                print(f"    - {error}")

            # Auto-correct malformed tags
            if validation_result.corrections:
                print(f"  ✓ Auto-correcting {len(validation_result.corrections)} tags...")
                result = correct_tags(result)

        # Count tags by type using unified validator
        tag_counts = count_tags(result)
        char_count = tag_counts.get('character', 0)
        loc_count = tag_counts.get('location', 0)
        prop_count = tag_counts.get('prop', 0)

        print(f"  ✓ Tag validation complete: {char_count} character tags, "
              f"{loc_count} location tags, {prop_count} prop tags")
        return result

    def run_refinement_pipeline(
        self,
        prompts_text: str,
        world_bible: Optional[Dict] = None,
        enable_step1: bool = True,
        enable_step2: bool = True,
        enable_step3: bool = True
    ) -> str:
        """Run the full three-step refinement pipeline.

        Args:
            prompts_text: Raw Storyboard_Prompts.txt content
            world_bible: World Bible dict for tag validation
            enable_step1: Enable quality check and refinement
            enable_step2: Enable visual enhancement
            enable_step3: Enable World Bible tag validation

        Returns:
            Refined prompts text
        """
        print("\n" + "=" * 60)
        print("  PROMPT REFINEMENT PIPELINE")
        print("=" * 60)

        result = prompts_text

        if enable_step1:
            result = self.refine_step1_quality_check(result)
        else:
            print("\n  ⏭ Step 1: Quality Check - SKIPPED")

        if enable_step2:
            result = self.refine_step2_visual_enhancement(result)
        else:
            print("\n  ⏭ Step 2: Visual Enhancement - SKIPPED")

        if enable_step3:
            result = self.refine_step3_world_bible_validation(result, world_bible)
        else:
            print("\n  ⏭ Step 3: World Bible Validation - SKIPPED")

        print("\n" + "=" * 60)
        print("  ✅ REFINEMENT PIPELINE COMPLETE")
        print("=" * 60)

        return result

    def _generate_prompts_chunked(
        self,
        system_prompt: str,
        story_content: str,
        beat_content: str,
        wb_context: str,
        char_config: str
    ) -> str:
        """Generate storyboard prompts in validated chunks to avoid API token limits.

        Processes shots in small batches (3-5 shots per chunk) with validation
        and checkpoint support for recovery.

        Args:
            system_prompt: The system prompt for prompt generation
            story_content: Full story document content
            beat_content: Beat outline with shot list
            wb_context: World bible context string
            char_config: Character config string

        Returns:
            Complete Storyboard_Prompts.txt content
        """
        if not self.chunk_manager or not self.chunk_validator:
            print("  ⚠ Chunking not available, falling back to standard generation")
            return ""

        print("\n  📦 Using chunked generation for token safety...")

        # Parse shots from beat content
        shot_pattern = r'(\d+\.\d+[a-z]?)\s*[-–—:]\s*(.+?)(?=\n\d+\.\d+|\n##|\Z)'
        shots = re.findall(shot_pattern, beat_content, re.DOTALL)

        if not shots:
            print("  ⚠ Could not parse shots from beat content")
            return ""

        total_shots = len(shots)
        shots_per_chunk = CHUNK_CONFIG["shots_per_chunk"]
        num_chunks = (total_shots + shots_per_chunk - 1) // shots_per_chunk

        print(f"  → {total_shots} shots → {num_chunks} chunks ({shots_per_chunk} shots/chunk)")

        # Build sequence context (for color/style consistency)
        sequence_context = self._extract_sequence_context(beat_content)

        all_prompts = []
        previous_prompts = ""

        for chunk_idx in range(num_chunks):
            start_idx = chunk_idx * shots_per_chunk
            end_idx = min(start_idx + shots_per_chunk, total_shots)
            chunk_shots = shots[start_idx:end_idx]

            chunk_id = f"prompts_chunk_{chunk_idx:03d}"
            print(f"\n  📝 Chunk {chunk_idx + 1}/{num_chunks}: Shots {start_idx + 1}-{end_idx}...")

            # Build chunk-specific prompt
            shots_text = "\n".join([f"{s[0]}: {s[1].strip()}" for s in chunk_shots])

            chunk_user_prompt = f"""Generate storyboard prompts for shots {start_idx + 1} to {end_idx} only.

## SHOTS TO PROCESS:
{shots_text}

## SEQUENCE CONTEXT (for color/style consistency):
{sequence_context}

## WORLD BIBLE CONTEXT:
{wb_context[:2000]}

{char_config}

## PREVIOUS PROMPTS (for continuity reference only):
{previous_prompts[-1500:] if previous_prompts else "None - this is the first chunk"}

## STORY CONTEXT (excerpt):
{story_content[:3000]}

Generate ONLY the prompts for shots {start_idx + 1} to {end_idx}. Each prompt must be stateless and self-contained.
Use the sequence color palette consistently. Include full character descriptions."""

            # Generate chunk
            try:
                chunk_response = self._call_llm(system_prompt, chunk_user_prompt)
            except Exception as e:
                print(f"    ⚠ Chunk generation failed: {e}")
                continue

            if not chunk_response:
                print(f"    ⚠ Empty response for chunk {chunk_idx + 1}")
                continue

            # Validate chunk - create a Chunk object for the validator
            from chunk_manager import Chunk, ChunkMetadata
            chunk_obj = Chunk(
                metadata=ChunkMetadata(
                    section="storyboard_prompts",
                    document_type="storyboard"
                ),
                content=chunk_response
            )
            validation_result = self.chunk_validator.validate(
                chunk_obj,
                validation_types=[ValidationType.REFERENCE_TAGS]
            )

            if validation_result.is_valid:
                print(f"    ✓ Chunk validated")
            else:
                issues = validation_result.errors + validation_result.warnings
                issues_str = "; ".join(issues[:3]) if issues else "Unknown issues"
                print(f"    ⚠ Validation issues: {issues_str[:100]}...")
                # Attempt fix
                fix_prompt = f"{chunk_user_prompt}\n\nVALIDATION ISSUES:\n{issues_str}\n\nPlease fix these issues."
                try:
                    chunk_response = self._call_llm(system_prompt, fix_prompt)
                except Exception:
                    pass

            # Persist chunk
            chunk_data = {
                "chunk_id": chunk_id,
                "chunk_order": chunk_idx,
                "shots": [s[0] for s in chunk_shots],
                "content": chunk_response,
                "validation": {
                    "is_valid": validation_result.is_valid,
                    "errors": validation_result.errors,
                    "warnings": validation_result.warnings
                }
            }

            chunks_file = self.chunk_manager.chunk_dir / "storyboard_prompts.jsonl"
            atomic_append_chunk(chunks_file, chunk_data, verbose=False)

            all_prompts.append(chunk_response)
            previous_prompts = chunk_response

            # Checkpoint periodically
            if (chunk_idx + 1) % CHUNK_CONFIG["checkpoint_interval"] == 0:
                checkpoint_id = f"prompts_{chunk_idx}"
                chunk_ids = [f"prompts_chunk_{i:03d}" for i in range(chunk_idx + 1)]
                checkpoint_chunks(
                    self.chunk_manager.chunk_dir,
                    checkpoint_id,
                    chunk_ids,
                    metadata={"progress": f"{chunk_idx + 1}/{num_chunks}"},
                    verbose=False
                )
                print(f"    💾 Checkpoint saved")

        # Combine all chunks
        combined = "\n\n---\n\n".join(all_prompts)
        print(f"\n  ✓ Generated {len(all_prompts)} chunks, {len(combined)} chars total")

        return combined

    def _extract_sequence_context(self, beat_content: str) -> str:
        """Extract sequence-level context for color/style consistency."""
        # Look for sequence headers
        seq_pattern = r'##\s*SEQUENCE\s*(\d+)[:\s]*([^\n]+)?'
        sequences = re.findall(seq_pattern, beat_content, re.IGNORECASE)

        if not sequences:
            return "No explicit sequences found. Maintain consistent visual style throughout."

        context_parts = ["Sequence visual identities:"]
        for seq_num, seq_title in sequences:
            context_parts.append(f"- Sequence {seq_num}: {seq_title.strip() if seq_title else 'Untitled'}")

        return "\n".join(context_parts)

    def run(self) -> bool:
        """Run the prompt configurator pipeline.

        Pipeline modes:
        1. If Director_Expanded.md exists: Safety/enhancement pass on Director output
        2. If no Director output: Full generation from Beat_Up.md (legacy mode)
        """
        # Check if Director output exists (preferred pipeline)
        has_director_output = self.director_expanded_path.exists()

        print("\n" + "=" * 60)
        print("  PROMPT CONFIGURATOR")
        if has_director_output:
            print("  Director_Expanded.md → Storyboard_Prompts.txt")
            print("  Mode: SAFETY & ENHANCEMENT PASS")
        else:
            print("  Beat_Up.md → Storyboard_Prompts.txt")
            print("  Mode: FULL GENERATION (no Director output found)")
        print("=" * 60)

        # Validate inputs
        if not self.story_path.exists():
            print("  ❌ ERROR: No STORY_DOCUMENT.md found.")
            return False

        if not has_director_output and not self.beat_up_path.exists():
            print("  ❌ ERROR: No Beat_Up.md or Director_Expanded.md found.")
            print("  Run Beat Writer (Step 2) or Prometheus Director first.")
            return False

        if not self.api_key:
            key_name = "ANTHROPIC_API_KEY" if self.api_mode == "claude" else "GEMINI_API_KEY"
            print(f"  ❌ ERROR: {key_name} not set.")
            return False

        # Load inputs
        print("\n  📖 Loading inputs...")
        story_content = self.story_path.read_text(encoding="utf-8")
        world_bible = self._load_world_bible()
        char_config = self._load_character_config()

        # Load Director output if available, otherwise use Beat_Up
        if has_director_output:
            director_content = self.director_expanded_path.read_text(encoding="utf-8")
            print(f"  ✓ Director Expanded loaded ({len(director_content)} chars)")
            # Count shots from director output
            shot_count = len(re.findall(r'#### SHOT \d+\.\d+', director_content))
            beat_content = ""  # Not needed when using Director output
        else:
            beat_content = self.beat_up_path.read_text(encoding="utf-8")
            director_content = ""
            shot_count = self._count_shots(beat_content)
            print(f"  ✓ Beat outline loaded ({shot_count} shots)")

        print(f"  ✓ Story document loaded")
        if world_bible:
            print(f"  ✓ World bible loaded")

        # Build world bible context
        wb_context = self._build_world_bible_context(world_bible)

        # Start reasoning session
        if self.enable_reasoning:
            print("\n  🧠 Starting reasoning session...")
            goal = (f"Enhance and validate {shot_count} Director prompts" if has_director_output
                    else f"Generate {shot_count} production-quality storyboard prompts")
            self.reasoning.start_session(
                goal=goal,
                constraints=[
                    "Each prompt must be stateless (standalone)",
                    "Include full character descriptions on first appearance",
                    "Use consistent [TAGS] for all entities",
                    "4-8 sentences per prompt minimum",
                    "Include camera, lighting, composition, mood"
                ]
            )

            # Step 1: Analyze inputs
            print("\n  📊 Step 1: Analyzing story materials...")
            input_desc = (f"Director output: {len(director_content)} chars, {shot_count} shots" if has_director_output
                          else f"Story: {len(story_content)} chars, Beat outline: {shot_count} shots")
            analysis = self.reasoning.analyze(
                f"{input_desc}, World Bible: {'Yes' if world_bible else 'No'}",
                goal="Extract visual style, characters, locations, and key beats"
            )
            print(f"  ✓ Analysis: {analysis.conclusion[:80]}...")

            # Step 2: Plan prompt generation/enhancement
            print("\n  📋 Step 2: Planning prompt enhancement...")
            plan = self.reasoning.plan(
                analysis,
                constraints=[
                    f"Process all {shot_count} shots",
                    "Validate safety and content guidelines",
                    "Ensure tag consistency and completeness"
                ]
            )
            print(f"  ✓ Plan: {plan.conclusion[:80]}...")

        # Load system prompt
        print("\n  📝 Loading system prompt...")
        system_prompt = load_prompt_configurator_prompt()

        # Build user message based on input mode
        if has_director_output:
            # SAFETY/ENHANCEMENT MODE: Process Director output
            user_message = f"""## PROMPT CONFIGURATOR - SAFETY & ENHANCEMENT PASS

You are receiving pre-expanded cinematic prompts from Prometheus Director.
Your role is to VALIDATE and ENHANCE, not regenerate from scratch.

## DIRECTOR EXPANDED OUTPUT:

{director_content}

---

## WORLD BIBLE CONTEXT:

{wb_context}

---

## YOUR TASKS:

### 1. SAFETY VALIDATION
- Check for inappropriate content, violence levels, or policy violations
- Flag or modify any problematic elements
- Ensure prompts are suitable for image generation APIs

### 2. TAG VALIDATION
- Verify all characters have [CHARACTER_NAME] tags
- Verify all locations have [LOC_*] or [ENV_*] tags
- Verify all props have [PROP_*] tags
- Add missing tags based on World Bible entities

### 3. COMPLETENESS CHECK
- Ensure each prompt is stateless (fully self-contained)
- Verify camera, lighting, composition are specified
- Check that character appearances are complete (not "same as before")

### 4. ENHANCEMENT (Light Touch)
- Add missing visual details if prompts are sparse
- Ensure sequence color/style consistency is maintained
- Do NOT dramatically rewrite prompts - preserve Director's vision

## OUTPUT FORMAT:

Generate the final Storyboard_Prompts.txt in this format:

```
================================================================================
              [STORY TITLE]
                    STORYBOARD PROMPTS
================================================================================

SHOT X.Y | TITLE
--------------------------------------------------------------------------------
Prompt:
[Enhanced prompt with all tags and details]

Aspect Ratio: [ratio]
Mood: [mood]
Colors: [palette]
Style: [style]

--------------------------------------------------------------------------------
```

Preserve the Director's cinematic vision while ensuring safety and completeness."""
        else:
            # LEGACY MODE: Full generation from Beat_Up.md
            user_message = f"""Init PC

## STORY_DOCUMENT.md:

{story_content}

---

## Beat_Up.md (Shot Outline):

{beat_content}

---

{wb_context}

{char_config}

---

## TAG CATALOGING REQUIREMENTS:

Tags drive automatic reference folder creation. Use CONSISTENT tags throughout:
- Characters: [CHARACTER_NAME] → creates characters/character_name/ folder
- Locations: [LOC_NAME] or [ENV_NAME] → creates environment/name/ folder
- Props: [PROP_NAME] → creates props/name/ folder
- Brands: [BRAND_NAME] → creates branding/name/ folder

CRITICAL: Same entity = same tag everywhere. Never abbreviate or add suffixes.

## SEQUENCE-LEVEL COLOR & STYLE CONSISTENCY:

CRITICAL: Each SEQUENCE must have a distinct, consistent visual identity:

1. **Analyze the story structure** - Identify act/sequence boundaries
2. **Assign a color palette per sequence** - Define the dominant colors, lighting approach, and mood for each sequence
3. **Apply consistently** - ALL shots within a sequence use that palette. Do NOT vary colors dramatically within a sequence.

Example approach:
- Sequence 1 (ACT ONE): Warm, oppressive, candlelit → amber, reds, deep shadows
- Sequence 2 (ACT TWO): Cool, open, moonlit → blues, silvers, natural light
- Sequence 3 (ACT THREE): Transitional → blend of both palettes

This ensures each sequence has visual coherence and identity.

## STATELESSNESS REQUIREMENT:

Each prompt MUST be completely self-contained. Include ALL visual details in EVERY prompt:
- Full character appearance (not "same as before")
- Complete setting description
- Camera, lighting, composition
- Mood and color palette (consistent with sequence identity)

A reader should understand each shot without seeing any other prompts.

---

Generate the complete Storyboard_Prompts.txt with detailed prompts for each shot.
Remember: Sequence consistency is more important than shot-to-shot variation."""

        # Generate/enhance prompts
        llm_name = self.llm_config.name if self.llm_config else self.api_mode
        action = "Enhancing" if has_director_output else "Generating"
        print(f"\n  🎬 Step 3: {action} prompts with {llm_name}...")

        # Estimate if we need chunked generation
        content_size = len(story_content) + len(director_content if has_director_output else beat_content) + len(wb_context)

        if has_director_output:
            # FRAME-LEVEL CHUNKING: Process Director output per-frame
            print(f"\n  📦 Using frame-level chunking for Director output...")
            print(f"    → {shot_count} frames to process")

            # Parse Director output into frame chunks
            self.frame_chunks = self._parse_director_to_frames(director_content)
            print(f"    ✓ Parsed {len(self.frame_chunks)} frames")

            # Process all frames with checkpointing
            response = self._process_all_frames(world_bible=world_bible, resume=True)

        elif (self.chunk_manager is not None
              and self.chunk_validator is not None
              and (content_size > 15000 or shot_count > 15)):
            # BATCH CHUNKING: Large content without Director output
            print(f"  → Content size: {content_size} chars, {shot_count} shots - using chunked generation")
            response = self._generate_prompts_chunked(
                system_prompt,
                story_content,
                beat_content,
                wb_context,
                char_config
            )
            if not response:
                print("  ⚠ Chunked generation failed, falling back to standard...")
                response = self._call_llm(system_prompt, user_message)
        else:
            # STANDARD: Single LLM call
            response = self._call_llm(system_prompt, user_message)

        if not response:
            print("  ❌ ERROR: No response from API")
            return False

        # Step 4: QA Pass
        # For Director mode, use director_content for shot counting; otherwise use beat_content
        qa_reference = director_content if has_director_output else beat_content
        print("\n  🔍 Step 4: Quality assessment...")
        qa_result = self._score_prompts(response, qa_reference)
        print(f"  ✓ Quality Score: {qa_result['total_score']}/100")
        print(f"    - Coverage: {qa_result['coverage_score']}/25 ({qa_result['generated_shots']}/{qa_result['expected_shots']} shots)")
        print(f"    - Specificity: {qa_result['specificity_score']}/25")
        print(f"    - Statelessness: {qa_result['statelessness_score']}/25")
        print(f"    - Tag Consistency: {qa_result['tag_consistency_score']}/25")

        # Revision loop if needed (skip for Director mode - trust Director's output)
        iteration = 1
        max_revisions = 1 if has_director_output else MAX_REVISION_ITERATIONS  # Fewer revisions for Director mode
        while qa_result["revision_needed"] and iteration <= max_revisions:
            print(f"\n  🔄 Revision {iteration}: Improving {qa_result['weakest_dimension']}...")

            if self.enable_reasoning:
                # Reflect on issues
                reflection = self.reasoning.reflect(
                    f"Score: {qa_result['total_score']}/100, Weakest: {qa_result['weakest_dimension']}",
                    goal="Identify specific improvements needed",
                    criteria=[
                        f"Coverage: {qa_result['coverage_score']}/25",
                        f"Specificity: {qa_result['specificity_score']}/25",
                        f"Statelessness: {qa_result['statelessness_score']}/25",
                        f"Tags: {qa_result['tag_consistency_score']}/25"
                    ]
                )
                print(f"  ✓ Reflection: {reflection.conclusion[:80]}...")

            # Build revision prompt
            revision_prompt = f"""The previous output scored {qa_result['total_score']}/100.

ISSUES TO FIX:
- Weakest area: {qa_result['weakest_dimension']}
- Expected shots: {qa_result['expected_shots']}, Generated: {qa_result['generated_shots']}

REVISION FOCUS:
{"- Add missing shots to reach full coverage" if qa_result['weakest_dimension'] == 'coverage' else ""}
{"- Add more visual detail (4-8 sentences per prompt)" if qa_result['weakest_dimension'] == 'specificity' else ""}
{"- Remove references to 'previous shot' or 'as before' - make each prompt standalone" if qa_result['weakest_dimension'] == 'statelessness' else ""}
{"- Add [TAGS] for all characters, locations, and props" if qa_result['weakest_dimension'] == 'tags' else ""}

PREVIOUS OUTPUT:
{response[:5000]}...

Generate the COMPLETE revised Storyboard_Prompts.txt with all issues fixed."""

            response = self._call_llm(system_prompt, revision_prompt)

            if response:
                qa_result = self._score_prompts(response, qa_reference)
                print(f"  ✓ Revised Score: {qa_result['total_score']}/100")

            iteration += 1

        # Run refinement pipeline if enabled
        if self.enable_refinement:
            response = self.run_refinement_pipeline(
                prompts_text=response,
                world_bible=world_bible,
                enable_step1=self.refine_step1,
                enable_step2=self.refine_step2,
                enable_step3=self.refine_step3
            )

            # Re-score after refinement
            print("\n  🔍 Post-refinement quality assessment...")
            qa_result = self._score_prompts(response, qa_reference)
            print(f"  ✓ Refined Quality Score: {qa_result['total_score']}/100")

        # Save output
        print("\n  💾 Saving output...")
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self.output_path.write_text(response, encoding="utf-8")

        # Save reasoning session
        if self.enable_reasoning and self.reasoning.context:
            reasoning_path = self.project.script_dir / "PROMPT_REASONING.json"
            reasoning_path.write_text(
                json.dumps(self.reasoning.context.to_dict(), indent=2),
                encoding="utf-8"
            )
            print(f"  ✓ Reasoning saved: PROMPT_REASONING.json")

        # Final summary
        print("\n" + "=" * 60)
        if has_director_output:
            print(f"  ✅ Director prompts enhanced and validated!")
            print(f"  📥 Input: Director_Expanded.md")
        else:
            print(f"  ✅ Storyboard prompts generated!")
            print(f"  📥 Input: Beat_Up.md")
        print(f"  📄 Output: {self.output_path}")
        print(f"  📊 Final Score: {qa_result['total_score']}/100")
        if self.enable_refinement:
            steps_run = []
            if self.refine_step1:
                steps_run.append("Quality Check")
            if self.refine_step2:
                steps_run.append("Visual Enhancement")
            if self.refine_step3:
                steps_run.append("World Bible Validation")
            print(f"  🔧 Refinement: {', '.join(steps_run)}")
        if self.enable_reasoning and self.reasoning.context:
            steps = len(self.reasoning.context.reasoning_history)
            print(f"  🧠 Reasoning Steps: {steps}")
        print("=" * 60)

        return True


def run_prompt_configurator(
    project: ProjectConfig,
    api_mode: str = "claude",
    enable_reasoning: bool = True,
    enable_refinement: bool = False,
    refine_step1: bool = True,
    refine_step2: bool = True,
    refine_step3: bool = True,
    llm_config: Optional[LLMConfig] = None
) -> bool:
    """Run Prompt Configurator - safety/enhancement pass for storyboard prompts.

    Pipeline modes:
    1. If Director_Expanded.md exists: Validate and enhance Director output
    2. If no Director output: Full generation from Beat_Up.md (legacy mode)

    Args:
        project: Project configuration
        api_mode: Legacy API mode ('claude' or 'gemini') - used if llm_config is None
        enable_reasoning: Enable reasoning engine for generation
        enable_refinement: Enable the 3-step refinement pipeline
        refine_step1: Enable Step 1 - Quality Check and Refinement
        refine_step2: Enable Step 2 - Visual Enhancement
        refine_step3: Enable Step 3 - World Bible Tag Validation
        llm_config: Unified LLM configuration (preferred over api_mode)
    """
    configurator = PromptConfigurator(
        project=project,
        api_mode=api_mode,
        enable_reasoning=enable_reasoning,
        enable_refinement=enable_refinement,
        refine_step1=refine_step1,
        refine_step2=refine_step2,
        refine_step3=refine_step3,
        llm_config=llm_config
    )
    return configurator.run()


def run_refinement_only(
    project: ProjectConfig,
    api_mode: str = "claude",
    refine_step1: bool = True,
    refine_step2: bool = True,
    refine_step3: bool = True,
    llm_config: Optional[LLMConfig] = None
) -> bool:
    """Run only the refinement pipeline on existing Storyboard_Prompts.txt.

    This is useful for refining prompts that were already generated.
    """
    configurator = PromptConfigurator(
        project=project,
        api_mode=api_mode,
        enable_reasoning=True,
        enable_refinement=True,
        refine_step1=refine_step1,
        refine_step2=refine_step2,
        refine_step3=refine_step3,
        llm_config=llm_config
    )

    # Load existing prompts
    if not configurator.output_path.exists():
        print(f"  ❌ ERROR: No Storyboard_Prompts.txt found at {configurator.output_path}")
        return False

    prompts_text = configurator.output_path.read_text(encoding="utf-8")
    world_bible = configurator._load_world_bible()

    # Run refinement
    refined = configurator.run_refinement_pipeline(
        prompts_text=prompts_text,
        world_bible=world_bible,
        enable_step1=refine_step1,
        enable_step2=refine_step2,
        enable_step3=refine_step3
    )

    # Save refined output
    configurator.output_path.write_text(refined, encoding="utf-8")
    print(f"\n  ✅ Refined prompts saved to: {configurator.output_path}")

    return True


# ============================================================================
#  CLI ENTRY POINT
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Prompt Configurator - Generate production-quality storyboard prompts"
    )
    parser.add_argument("project", help="Project name")
    parser.add_argument("--api", choices=["gemini", "claude"], default="gemini",
                        help="API to use (default: gemini for speed)")
    parser.add_argument("--no-reasoning", action="store_true",
                        help="Disable reasoning engine (faster, less transparent)")

    # Refinement options
    refinement_group = parser.add_argument_group("Refinement Pipeline",
        "Three-step post-processing to enhance prompt quality")
    refinement_group.add_argument("--no-refine", action="store_true",
                        help="Disable the 3-step refinement pipeline (faster, single-pass)")
    refinement_group.add_argument("--refine-only", action="store_true",
                        help="Run refinement on existing Storyboard_Prompts.txt (skip generation)")
    refinement_group.add_argument("--no-step1", action="store_true",
                        help="Skip Step 1: Quality Check and Refinement")
    refinement_group.add_argument("--no-step2", action="store_true",
                        help="Skip Step 2: Visual Enhancement")
    refinement_group.add_argument("--no-step3", action="store_true",
                        help="Skip Step 3: World Bible Tag Validation")

    args = parser.parse_args()

    try:
        config = ProjectConfig(args.project)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    print("#" * 60)
    print("  PROMETHEUS PROMPT CONFIGURATOR")
    print("  Beat_Up → Storyboard Prompts")
    print("#" * 60)
    print(f"  Project: {args.project}")
    print(f"  API: {args.api}")

    if args.refine_only:
        print(f"  Mode: REFINEMENT ONLY")
        print(f"  Step 1 (Quality Check): {'SKIP' if args.no_step1 else 'ENABLED'}")
        print(f"  Step 2 (Visual Enhancement): {'SKIP' if args.no_step2 else 'ENABLED'}")
        print(f"  Step 3 (World Bible Tags): {'SKIP' if args.no_step3 else 'ENABLED'}")

        success = run_refinement_only(
            config,
            api_mode=args.api,
            refine_step1=not args.no_step1,
            refine_step2=not args.no_step2,
            refine_step3=not args.no_step3
        )
    else:
        print(f"  Reasoning: {'DISABLED' if args.no_reasoning else 'ENABLED'}")
        print(f"  Refinement: {'DISABLED' if args.no_refine else 'ENABLED'}")
        if not args.no_refine:
            print(f"    Step 1 (Quality Check): {'SKIP' if args.no_step1 else 'ENABLED'}")
            print(f"    Step 2 (Visual Enhancement): {'SKIP' if args.no_step2 else 'ENABLED'}")
            print(f"    Step 3 (World Bible Tags): {'SKIP' if args.no_step3 else 'ENABLED'}")

        success = run_prompt_configurator(
            config,
            api_mode=args.api,
            enable_reasoning=not args.no_reasoning,
            enable_refinement=not args.no_refine,
            refine_step1=not args.no_step1,
            refine_step2=not args.no_step2,
            refine_step3=not args.no_step3
        )

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

