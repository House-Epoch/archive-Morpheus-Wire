#!/usr/bin/env python3
"""Prometheus Director - Agentic Per-Shot Prompt Enhancement.

Processes each shot individually with full deliberation, expanding sparse
descriptions into comprehensive, cinematically-detailed scene specifications.

Features:
- Micro-tasking: One shot at a time with visible progress
- Single-pass processing with Gemini 3 Pro
- Context awareness: Uses style guide and character config

Usage:
    python prometheus_director.py <project_name>
    python prometheus_director.py <project_name> --shot 1.1
    python prometheus_director.py <project_name> --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# ============================================================================
#  UNICODE ENCODING FIX FOR WINDOWS CONSOLE
# ============================================================================
# Fix UnicodeEncodeError on Windows when printing Unicode characters (✓, ✗, etc.)
if sys.platform == "win32":
    # Set UTF-8 encoding for stdout/stderr on Windows
    import io
    try:
        # Use reconfigure() if available (Python 3.7+) - safer than wrapping
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        if hasattr(sys.stderr, 'reconfigure'):
            sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        # Fallback: wrap with TextIOWrapper (less safe but works)
        try:
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
            sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
        except Exception:
            pass
    # Also set environment variable for subprocess calls
    os.environ['PYTHONIOENCODING'] = 'utf-8'

sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig, find_workspace_root
from llm_selector import (
    select_llm, get_llm_by_id, get_llm_client, generate_text,
    LLMConfig, LLM_REGISTRY, list_available_llms
)
from llm_judge import LLMJudge, RubricType, JudgmentResult, format_judgment_display
from reasoning_engine import ReasoningEngine, ReasoningStep, ReasoningContext
from config_manager import ConfigManager
from json_configurator import JSONConfigurator, repair_json_response

# Import agentic components for parallel prompt generation
try:
    from agentic_agent import AgenticAgent
    from agentic_task_planner import TaskPlanner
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

MIN_WORD_COUNT = 150  # Minimum words in expanded prompt

# Concurrency settings (from ConfigManager)
MAX_CONCURRENT_SHOTS = ConfigManager.PERFORMANCE.get("max_concurrent_shots", 4)
DEFAULT_CONCURRENT_SHOTS = ConfigManager.PERFORMANCE.get("default_concurrent_shots", 2)

# Default LLM: Grok 4 (from ConfigManager)
# Can be overridden via environment variable or command-line argument
DEFAULT_LLM_ID = os.getenv("DIRECTOR_MODEL", "grok-4")
GEMINI_MODEL = ConfigManager.get_model("gemini-flash")["name"]  # Fallback for vision tasks

# Global LLM config (set in main, used by expand_shot_with_ai)
_current_llm_config: Optional[LLMConfig] = None

# Agentic mode configuration (from ConfigManager)
AGENTIC_MODE_ENABLED = ConfigManager.is_feature_enabled("agentic_mode")
CONTEXT_ENGINE_ENABLED = ConfigManager.is_feature_enabled("context_engine")
AGENTIC_VERBOSE = ConfigManager.is_feature_enabled("agentic_verbose")


# ============================================================================
#  SHOT TYPE AND SIZE CODE MAPPINGS
# ============================================================================
# These translate abbreviated codes from Beat Writer into full descriptions
# for the LLM to understand and apply in prompt expansion.

SHOT_TYPE_DESCRIPTIONS = {
    "KF": "KEYFRAME - Critical story moment requiring full visual attention, the 'poster shot' for this beat",
    "DLG": "DIALOGUE - Character speaking, focus on face, expression, and delivery",
    "RXN": "REACTION - Character responding non-verbally, processing information or emotional shift",
    "BRL": "B-ROLL - Establishing shot, atmosphere, environment, or transition moment",
    "INS": "INSERT - Detail shot focusing on object, hands, props, or texture",
    "ACT": "ACTION - Movement, physical activity, blocking change, or dynamic motion",
    "CU-EMO": "CLOSE-UP EMOTION - Tight shot to capture emotional nuance and subtle expressions",
    "OTS": "OVER-THE-SHOULDER - Dialogue coverage from behind one character looking at another",
    "2SHOT": "TWO-SHOT - Both characters in frame for relationship dynamics",
    "EST": "ESTABLISHING - Location/sequence entry shot showing geography, time, weather",
}

SHOT_SIZE_DESCRIPTIONS = {
    "ECU": "EXTREME CLOSE-UP - Eyes only, or single detail (ring, tear, lip quiver)",
    "CU": "CLOSE-UP - Face fills frame, intimate emotional connection",
    "MCU": "MEDIUM CLOSE-UP - Head and shoulders, conversational distance",
    "MS": "MEDIUM SHOT - Waist up, shows body language and gesture",
    "MLS": "MEDIUM LONG SHOT - Knees up, character in environment context",
    "LS": "LONG SHOT - Full body with surrounding environment",
    "VLS": "VERY LONG SHOT - Character small in frame, environment dominant",
    "ELS": "EXTREME LONG SHOT - Vast landscape, character as tiny figure",
}

CAMERA_MOVE_DESCRIPTIONS = {
    "STATIC": "Static camera - locked off, no movement",
    "PAN": "Pan - horizontal rotation on fixed axis",
    "TILT": "Tilt - vertical rotation on fixed axis",
    "DOLLY": "Dolly - camera moves toward or away from subject",
    "TRACK": "Track - camera moves parallel to subject",
    "CRANE": "Crane - vertical movement up or down",
    "HANDHELD": "Handheld - organic, slightly unstable movement",
    "STEADICAM": "Steadicam - smooth floating movement following action",
    "ZOOM": "Zoom - lens focal length change (not camera movement)",
    "PUSH": "Push in - slow dolly toward subject for emphasis",
    "PULL": "Pull out - slow dolly away from subject for reveal",
}


def get_shot_type_description(code: str) -> str:
    """Get full description for a shot type code."""
    return SHOT_TYPE_DESCRIPTIONS.get(code.upper(), f"Unknown shot type: {code}")


def get_shot_size_description(code: str) -> str:
    """Get full description for a shot size code."""
    return SHOT_SIZE_DESCRIPTIONS.get(code.upper(), f"Unknown shot size: {code}")


def get_camera_move_description(code: str) -> str:
    """Get full description for a camera movement code."""
    return CAMERA_MOVE_DESCRIPTIONS.get(code.upper(), f"Camera movement: {code}")


@dataclass
class Shot:
    """A single shot to be expanded."""
    id: str                          # e.g., "1.1a" or "1.1"
    title: str
    original_prompt: str
    aspect_ratio: str = "16:9"
    characters: List[str] = field(default_factory=list)
    locations: List[str] = field(default_factory=list)
    props: List[str] = field(default_factory=list)
    mood: str = ""
    style: str = "LIVE-ACTION"
    # Beat Writer v2 integration fields:
    shot_type: str = "KF"            # KF, DLG, RXN, BRL, INS, ACT
    shot_size: str = "MS"            # ECU, CU, MCU, MS, MLS, LS, VLS, ELS
    camera_move: str = "STATIC"      # Camera movement
    duration: float = 3.0            # Estimated seconds
    # Directional location tracking for visual continuity
    camera_direction: str = ""       # N, E, S, W - camera facing direction
    location_directions: Dict[str, str] = field(default_factory=dict)  # {loc_id: direction}

    def get_cinematography_description(self) -> str:
        """Get full textual description of shot cinematography for LLM context."""
        parts = []
        parts.append(f"**Shot Type:** {get_shot_type_description(self.shot_type)}")
        parts.append(f"**Shot Size:** {get_shot_size_description(self.shot_size)}")
        parts.append(f"**Camera Movement:** {get_camera_move_description(self.camera_move)}")
        if self.duration != 3.0:
            parts.append(f"**Duration:** {self.duration} seconds")
        return "\n".join(parts)

    @property
    def sequence_id(self) -> str:
        """Extract sequence number (1 from 1.1, 1.2a, etc.)."""
        match = re.match(r'(\d+)\.', self.id)
        return match.group(1) if match else "1"

    @property
    def scene_id(self) -> str:
        """Extract parent scene ID (1.1 from 1.1a)."""
        match = re.match(r'(\d+\.\d+)', self.id)
        return match.group(1) if match else self.id

    @property
    def is_subshot(self) -> bool:
        """Check if this is a sub-shot (has letter suffix)."""
        return bool(re.match(r'\d+\.\d+[a-z]$', self.id))

    @property
    def subshot_letter(self) -> str:
        """Get the sub-shot letter (a, b, c, etc.)."""
        match = re.match(r'\d+\.\d+([a-z])$', self.id)
        return match.group(1) if match else ""


@dataclass
class SequenceStyle:
    """Visual style definition for a sequence (all X.* shots share this style)."""
    sequence_id: str                 # e.g., "1", "2", "3"
    color_palette: str               # Primary colors for this sequence
    mood: str                        # Emotional tone
    lighting: str                    # Lighting approach
    style_notes: str                 # Additional style guidance
    locations: List[str] = field(default_factory=list)  # Primary locations in sequence
    characters: List[str] = field(default_factory=list)  # Characters appearing

    def to_context_string(self) -> str:
        """Format as context string for LLM prompt."""
        return f"""## SEQUENCE {self.sequence_id} STYLE (MANDATORY - Apply to ALL {self.sequence_id}.* shots)
**Color Palette:** {self.color_palette}
**Mood/Tone:** {self.mood}
**Lighting:** {self.lighting}
**Style Notes:** {self.style_notes}
**Primary Locations:** {', '.join(self.locations) if self.locations else 'Various'}
**Characters:** {', '.join(self.characters) if self.characters else 'Various'}

⚠️ CRITICAL: All shots in sequence {self.sequence_id} MUST use this exact color palette and mood for visual consistency."""


@dataclass
class ExpandedShot:
    """Result of expanding a shot."""
    shot: Shot
    analysis: str
    expanded_prompt: str
    metadata: Dict[str, str]
    quality_score: int  # 1-5 scale (LLM-as-a-Judge)
    dimension_scores: Dict[str, int]  # Each dimension 1-5
    passed: bool
    iterations: int
    judgment: Optional[JudgmentResult] = None  # Full judgment details

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "shot_id": self.shot.id,
            "shot_title": self.shot.title,
            "analysis": self.analysis,
            "expanded_prompt": self.expanded_prompt,
            "metadata": self.metadata,
            "quality_score": self.quality_score,
            "dimension_scores": self.dimension_scores,
            "passed": self.passed,
            "iterations": self.iterations,
        }


@dataclass
class SequenceChunk:
    """A chunk representing one sequence (all X.* shots) for chunked processing."""
    sequence_id: str                          # e.g., "1", "2", "3"
    shots: List[Shot] = field(default_factory=list)
    style: Optional[SequenceStyle] = None
    status: str = "pending"                   # pending, in_progress, complete, failed
    results: List[ExpandedShot] = field(default_factory=list)
    error: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None

    @property
    def shot_count(self) -> int:
        return len(self.shots)

    @property
    def completed_count(self) -> int:
        return len(self.results)

    @property
    def is_complete(self) -> bool:
        return self.status == "complete" and len(self.results) == len(self.shots)

    def to_dict(self) -> Dict:
        """Convert to dictionary for checkpoint serialization."""
        return {
            "sequence_id": self.sequence_id,
            "shot_ids": [s.id for s in self.shots],
            "status": self.status,
            "completed_shot_ids": [r.shot.id for r in self.results],
            "error": self.error,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }


# ============================================================================
#  SHOT PARSING
# ============================================================================

def parse_beat_up(content: str) -> List[Shot]:
    """Parse Beat_Up.md into individual shots.

    Supports both legacy format (1.1, 1.2) and new sub-shot notation (1.1a, 1.1b, 1.1c).
    """
    shots = []

    # Pattern for shot headers - supports:
    # ### 1.1 | TITLE
    # ### 1.1a | TITLE
    # SHOT 1.1 | TITLE
    # SHOT 1.1a | TITLE
    shot_pattern = re.compile(
        r'(?:###\s*|SHOT\s+)(\d+\.\d+[a-z]?)\s*\|\s*(.+?)(?:\n|$)',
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

        # === EXTRACT BEAT WRITER METADATA ===

        # Shot type (KF, DLG, RXN, BRL, INS, ACT)
        shot_type = "KF"  # Default
        type_match = re.search(r'\*\*Type:\*\*\s*(\w+)', shot_content)
        if type_match:
            shot_type = type_match.group(1).split()[0]  # Get first word (code)

        # Shot size (ECU, CU, MCU, MS, MLS, LS, VLS, ELS)
        shot_size = "MS"  # Default
        size_match = re.search(r'\*\*Size:\*\*\s*(\w+)', shot_content)
        if size_match:
            shot_size = size_match.group(1)

        # Camera movement
        camera_move = "STATIC"  # Default
        camera_match = re.search(r'\*\*Camera:\*\*\s*(\w+)', shot_content)
        if camera_match:
            camera_move = camera_match.group(1)

        # Duration
        duration = 3.0  # Default
        duration_match = re.search(r'\*\*Duration:\*\*\s*(\d+(?:\.\d+)?)', shot_content)
        if duration_match:
            duration = float(duration_match.group(1))

        # === EXTRACT VISUAL DESCRIPTION ===
        # Prioritize the Visual Description section for prompt expansion
        visual_desc = ""
        visual_match = re.search(
            r'\*\*Visual Description:\*\*\s*\n(.+?)(?=\n\*\*|\n---|$)',
            shot_content,
            re.DOTALL
        )
        if visual_match:
            visual_desc = visual_match.group(1).strip()

        # === EXTRACT TAGS ===
        char_tags = re.findall(r'\[([A-Z][A-Z_]*)\](?!\s*-)', shot_content)
        loc_tags = re.findall(r'\[LOC_([A-Z_]+)\]', shot_content)
        prop_tags = re.findall(r'\[PROP_([A-Z_]+)\]', shot_content)

        # Filter out non-character tags
        char_tags = [t for t in char_tags if not t.startswith(('LOC_', 'PROP_', 'ENV_', 'BRAND_'))]

        # === EXTRACT DIRECTIONAL LOCATION TAGS ===
        # Pattern: LOC_NAME_DIR_N, LOC_NAME_DIR_E, LOC_NAME_DIR_S, LOC_NAME_DIR_W
        dir_loc_pattern = re.compile(r'\[LOC_([A-Z_]+)_DIR_([NESW])\]')
        location_directions: Dict[str, str] = {}
        camera_direction = ""

        for match in dir_loc_pattern.finditer(shot_content):
            loc_name = match.group(1).lower()
            direction = match.group(2).lower()
            location_directions[loc_name] = direction
            # Use the first directional tag as the primary camera direction
            if not camera_direction:
                camera_direction = direction

        # Also extract base location tags (without direction)
        base_loc_tags = [t for t in loc_tags if not t.endswith(('_DIR_N', '_DIR_E', '_DIR_S', '_DIR_W'))]

        # === BUILD PROMPT CONTENT ===
        # Combine visual description with full content for context
        if visual_desc:
            prompt_content = f"{visual_desc}\n\n---\n\n{shot_content}"
        else:
            prompt_content = shot_content

        shots.append(Shot(
            id=shot_id,
            title=title,
            original_prompt=prompt_content,
            characters=[t.lower() for t in char_tags],
            locations=[t.lower() for t in base_loc_tags],
            props=[t.lower() for t in prop_tags],
            shot_type=shot_type,
            shot_size=shot_size,
            camera_move=camera_move,
            duration=duration,
            camera_direction=camera_direction,
            location_directions=location_directions,
        ))

    return shots


def parse_storyboard_prompts(content: str) -> List[Shot]:
    """Parse Storyboard_Prompts.txt into individual shots.

    Format expected:
        SHOT X.Y | TITLE
        Prompt:
        [prompt text...]
        Aspect Ratio: 16:9
    """
    shots = []

    # Pattern for shot headers: SHOT 1.1 | TITLE or SHOT B1 | TITLE
    shot_pattern = re.compile(
        r'^SHOT\s+(\d+\.\d+[a-z]?|[A-Z]\d+)\s*\|\s*(.+?)$',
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

        # Extract prompt text (after "Prompt:" line)
        prompt_text = ""
        prompt_match = re.search(
            r'Prompt:\s*\n(.+?)(?=\nAspect Ratio:|\nMood:|\nColors:|\nStyle:|\n-{3,}|\n={3,}|$)',
            shot_content,
            re.DOTALL
        )
        if prompt_match:
            prompt_text = prompt_match.group(1).strip()
        else:
            # Fallback: use all content as prompt
            prompt_text = shot_content

        # Extract tags from prompt
        char_tags = re.findall(r'\[([A-Z][A-Z_]*)\](?!\s*-)', prompt_text)
        loc_tags = re.findall(r'\[LOC_([A-Z_]+)\]', prompt_text)
        prop_tags = re.findall(r'\[PROP_([A-Z_]+)\]', prompt_text)

        # Filter out non-character tags
        char_tags = [t for t in char_tags if not t.startswith(('LOC_', 'PROP_', 'ENV_', 'BRAND_'))]

        # Extract directional location tags
        dir_loc_pattern = re.compile(r'\[LOC_([A-Z_]+)_DIR_([NESW])\]')
        location_directions: Dict[str, str] = {}
        camera_direction = ""

        for dir_match in dir_loc_pattern.finditer(prompt_text):
            loc_name = dir_match.group(1).lower()
            direction = dir_match.group(2).lower()
            location_directions[loc_name] = direction
            if not camera_direction:
                camera_direction = direction

        # Filter out directional suffixes from base location tags
        base_loc_tags = [t for t in loc_tags if not t.endswith(('_DIR_N', '_DIR_E', '_DIR_S', '_DIR_W'))]

        shots.append(Shot(
            id=shot_id,
            title=title,
            original_prompt=prompt_text,
            characters=[t.lower() for t in char_tags],
            locations=[t.lower() for t in base_loc_tags],
            props=[t.lower() for t in prop_tags],
            camera_direction=camera_direction,
            location_directions=location_directions,
        ))

    return shots


# ============================================================================
#  CONTEXT LOADING
# ============================================================================

def load_project_context(project_path: Path) -> Dict:
    """Load World Bible, Beat_Up, and Story Document for full context.

    Context Sources (in order of authority):
    1. WORLD_BIBLE.json - Characters, locations, props, style, tone, era
    2. Beat_Up.md - Shot structure, sequence organization
    3. STORY_DOCUMENT.md - Full narrative for emotional/thematic context
    """
    context = {
        "characters": {},           # char_id -> {description, visual_keywords, ...}
        "environments": {},         # loc_id -> {description, visual_keywords, ...}
        "props": {},                # prop_id -> {description, ...}
        "world_bible": {},          # Full world bible dict
        "story_document": "",       # Full story text
        "beat_up": "",              # Full beat outline text
        "style": {                  # Global style settings
            "tone": [],
            "genre": [],
            "era": "",
            "visual_keywords": [],
        },
        "sequence_seeds": [],       # Sequence definitions from world bible
    }

    # -------------------------------------------------------------------------
    # 1. Load WORLD_BIBLE.json (Primary source of truth)
    # -------------------------------------------------------------------------
    world_bible_path = project_path / "inputs" / "script" / "WORLD_BIBLE.json"
    if world_bible_path.exists():
        with open(world_bible_path, 'r', encoding='utf-8') as f:
            world_bible = json.load(f)
            context["world_bible"] = world_bible

            # Extract characters with full detail
            for char in world_bible.get("characters", []):
                char_id = char.get("id", "").replace("CHAR_", "")
                if char_id:
                    context["characters"][char_id] = {
                        "id": char.get("id", ""),
                        "name": char.get("name", char_id),
                        "description": char.get("description", ""),
                        "visual_description": char.get("visual_description", ""),
                        "visual_keywords": char.get("visual_keywords", []),
                        "role": char.get("role", ""),
                    }

            # Extract locations with full detail
            for loc in world_bible.get("locations", []):
                loc_id = loc.get("id", "").replace("LOC_", "")
                if loc_id:
                    context["environments"][loc_id] = {
                        "id": loc.get("id", ""),
                        "name": loc.get("name", loc_id),
                        "description": loc.get("description", ""),
                        "visual_keywords": loc.get("visual_keywords", []),
                        "atmosphere": loc.get("atmosphere", ""),
                    }

            # Extract props
            for prop in world_bible.get("props", []):
                prop_id = prop.get("id", "").replace("PROP_", "")
                if prop_id:
                    context["props"][prop_id] = {
                        "id": prop.get("id", ""),
                        "name": prop.get("name", prop_id),
                        "description": prop.get("description", ""),
                        "visual_keywords": prop.get("visual_keywords", []),
                        "story_function": prop.get("story_function", ""),
                        "character_links": prop.get("character_links", {}),
                        "location_links": prop.get("location_links", {}),
                    }

            # Extract global style settings
            context["style"]["tone"] = world_bible.get("tone", [])
            context["style"]["genre"] = world_bible.get("genre", [])
            if world_bible.get("temporal_setting"):
                context["style"]["era"] = world_bible["temporal_setting"].get("era", "")

            # Collect all visual keywords
            all_keywords = set()
            for char in world_bible.get("characters", []):
                all_keywords.update(char.get("visual_keywords", []))
            for loc in world_bible.get("locations", []):
                all_keywords.update(loc.get("visual_keywords", []))
            context["style"]["visual_keywords"] = list(all_keywords)[:20]  # Limit

            # Extract sequence seeds for sequence-level context
            context["sequence_seeds"] = world_bible.get("sequence_seeds", [])

    # -------------------------------------------------------------------------
    # 2. Load Beat_Up.md (Shot structure and sequence organization)
    # -------------------------------------------------------------------------
    beat_up_path = project_path / "inputs" / "script" / "Beat_Up.md"
    if beat_up_path.exists():
        with open(beat_up_path, 'r', encoding='utf-8') as f:
            context["beat_up"] = f.read()

    # -------------------------------------------------------------------------
    # 3. Load STORY_DOCUMENT.md (Full narrative context)
    # -------------------------------------------------------------------------
    story_path = project_path / "inputs" / "script" / "STORY_DOCUMENT.md"
    if story_path.exists():
        with open(story_path, 'r', encoding='utf-8') as f:
            context["story_document"] = f.read()

    return context


def build_system_prompt(context: Dict) -> str:
    """Build the system prompt with full project context from World Bible, Beat_Up, and Story."""
    workspace = find_workspace_root()
    prompt_path = workspace / "Master_Script_Agent_Prompts" / "PROMETHEUS_DIRECTOR_AGENT.md"

    if prompt_path.exists():
        with open(prompt_path, 'r', encoding='utf-8') as f:
            base_prompt = f.read()
    else:
        base_prompt = "You are a visual scene expansion agent."

    # Build comprehensive context section
    context_section = "\n\n---\n\n# PROJECT CONTEXT (From World Bible, Beat_Up, Story Document)\n\n"

    # -------------------------------------------------------------------------
    # World Bible metadata (title, logline, tone, themes, era)
    # -------------------------------------------------------------------------
    world_bible = context.get("world_bible", {})
    if world_bible:
        context_section += "## Story Overview\n"
        if world_bible.get("title"):
            context_section += f"**Title:** {world_bible['title']}\n"
        if world_bible.get("logline"):
            context_section += f"**Logline:** {world_bible['logline']}\n"

        # Style settings
        style = context.get("style", {})
        if style.get("genre"):
            genres = ", ".join(style["genre"]) if isinstance(style["genre"], list) else style["genre"]
            context_section += f"**Genre:** {genres}\n"
        if style.get("tone"):
            tones = ", ".join(style["tone"]) if isinstance(style["tone"], list) else style["tone"]
            context_section += f"**Tone:** {tones}\n"
        if style.get("era"):
            context_section += f"**Era:** {style['era']}\n"
        if style.get("visual_keywords"):
            context_section += f"**Visual Keywords:** {', '.join(style['visual_keywords'][:10])}\n"

        # Key elements
        if world_bible.get("key_elements"):
            ke = world_bible["key_elements"]
            if ke.get("theme"):
                context_section += f"**Theme:** {ke['theme']}\n"
            if ke.get("central_conflict"):
                context_section += f"**Central Conflict:** {ke['central_conflict']}\n"
        context_section += "\n"

    # -------------------------------------------------------------------------
    # Characters (from World Bible)
    # -------------------------------------------------------------------------
    if context.get("characters"):
        context_section += "## Characters (MANDATORY - Use these descriptions)\n"
        for char_id, char_data in context["characters"].items():
            if isinstance(char_data, dict):
                tag = char_data.get("id", f"CHAR_{char_id.upper()}")
                name = char_data.get("name", char_id)
                desc = char_data.get("description", "")
                visual = char_data.get("visual_description", "")
                keywords = char_data.get("visual_keywords", [])

                context_section += f"### [{tag}] - {name}\n"
                if desc:
                    context_section += f"{desc}\n"
                if visual:
                    context_section += f"**Visual:** {visual}\n"
                if keywords:
                    context_section += f"**Keywords:** {', '.join(keywords)}\n"
                context_section += "\n"
            else:
                # Legacy format: char_data is just a string description
                context_section += f"- **[{char_id.upper()}]**: {char_data}\n"
        context_section += "\n"

    # -------------------------------------------------------------------------
    # Locations/Environments (from World Bible)
    # -------------------------------------------------------------------------
    if context.get("environments"):
        context_section += "## Locations (MANDATORY - Use these descriptions)\n"
        for loc_id, loc_data in context["environments"].items():
            if isinstance(loc_data, dict):
                tag = loc_data.get("id", f"LOC_{loc_id.upper()}")
                name = loc_data.get("name", loc_id)
                desc = loc_data.get("description", "")
                atmosphere = loc_data.get("atmosphere", "")
                keywords = loc_data.get("visual_keywords", [])

                context_section += f"### [{tag}] - {name}\n"
                if desc:
                    context_section += f"{desc}\n"
                if atmosphere:
                    context_section += f"**Atmosphere:** {atmosphere}\n"
                if keywords:
                    context_section += f"**Keywords:** {', '.join(keywords)}\n"
                context_section += "\n"
            else:
                context_section += f"- **[LOC_{loc_id.upper()}]**: {loc_data}\n"
        context_section += "\n"

    # -------------------------------------------------------------------------
    # Props (from World Bible)
    # -------------------------------------------------------------------------
    if context.get("props"):
        context_section += "## Props\n"
        for prop_id, prop_data in context["props"].items():
            if isinstance(prop_data, dict):
                tag = prop_data.get("id", f"PROP_{prop_id.upper()}")
                name = prop_data.get("name", prop_id)
                desc = prop_data.get("description", "")
                context_section += f"- **[{tag}]** {name}: {desc}"

                # Add visual keywords if available
                visual_kw = prop_data.get("visual_keywords", [])
                if visual_kw:
                    context_section += f" | Visual: {', '.join(visual_kw)}"

                # Add story function if available
                story_func = prop_data.get("story_function", "")
                if story_func:
                    context_section += f" | Story: {story_func}"

                context_section += "\n"
            else:
                context_section += f"- **[PROP_{prop_id.upper()}]**: {prop_data}\n"
        context_section += "\n"

    # -------------------------------------------------------------------------
    # Story Document (narrative context - truncated for token efficiency)
    # -------------------------------------------------------------------------
    if context.get("story_document"):
        story = context["story_document"]
        # Use first 4000 chars for context (enough for tone/style understanding)
        story_excerpt = story[:4000] if len(story) > 4000 else story
        context_section += "## Story Document (Excerpt for Narrative Context)\n"
        context_section += f"{story_excerpt}\n\n"
        if len(story) > 4000:
            context_section += f"*[...truncated, full document is {len(story)} chars]*\n\n"

    return base_prompt + context_section


# ============================================================================
#  API INTEGRATION
# ============================================================================

def expand_shot_with_ai(
    shot: Shot,
    system_prompt: str,
    context: Dict,
    llm_config: LLMConfig = None,
    sequence_style_context: str = "",
    prior_frames_context: str = "",
) -> Tuple[str, str, Dict[str, str]]:
    """Use the configured LLM to expand a shot into a detailed prompt.

    Single-pass processing with sequence style and prior frames context for continuity.

    Args:
        shot: The shot to expand
        system_prompt: System prompt with style guide and context
        context: Project context dict
        llm_config: LLM configuration (uses global _current_llm_config if not provided)
        sequence_style_context: Sequence-specific style requirements for visual consistency
        prior_frames_context: Previously expanded frames in this sequence for continuity
    """
    global _current_llm_config
    config = llm_config or _current_llm_config

    if not config:
        # Fallback to default
        config = get_llm_by_id(DEFAULT_LLM_ID)
        if not config:
            raise RuntimeError("No LLM configured. Please set an API key.")

    # Build cinematography description from shot codes
    cinematography_desc = shot.get_cinematography_description()

    # Build the user prompt with sequence style and prior frames context
    user_prompt = f"""
## SHOT TO EXPAND

**Shot ID:** {shot.id}
**Title:** {shot.title}

### CINEMATOGRAPHY DIRECTION (Apply these specifications):
{cinematography_desc}

**Original Description:**
{shot.original_prompt}

**Characters Present:** {', '.join([f'[{c.upper()}]' for c in shot.characters]) or 'None specified'}
**Locations:** {', '.join([f'[LOC_{l.upper()}]' for l in shot.locations]) or 'None specified'}
**Props:** {', '.join([f'[PROP_{p.upper()}]' for p in shot.props]) or 'None specified'}
**Current Aspect Ratio:** {shot.aspect_ratio}
**Current Style:** {shot.style}

{sequence_style_context}

{prior_frames_context}

## YOUR TASK

1. ANALYZE this shot's narrative intent and emotional purpose
2. **APPLY THE CINEMATOGRAPHY DIRECTION** - Use the shot type, size, and camera movement specified above
3. EXPAND into a comprehensive prompt covering ALL 12 visual dimensions
4. **CRITICAL**: Apply the SEQUENCE STYLE above - use the exact color palette, mood, and lighting
5. **CONTINUITY**: Maintain visual consistency with prior frames (character appearances, props, lighting)
6. OUTPUT in the specified format

Remember: Write flowing prose, not bullet points. Be ruthlessly specific. Minimum 150 words.
The shot type and size MUST be reflected in your composition (e.g., CU = face fills frame, LS = full body with environment).
All shots in this sequence MUST share the same color palette and visual style for consistency.
If prior frames describe a character's appearance, use the SAME description for continuity.
"""

    # Combine system prompt and user prompt for unified API call
    full_prompt = f"{system_prompt}\n\n---\n\n{user_prompt}"

    # Use llm_selector's generate_text for unified API handling
    response = generate_text(
        config,
        full_prompt,
        temperature=0.7,
        max_tokens=3000  # Increased for dual output format
    )
    result_text = response.text

    # Parse the response - now expecting dual format:
    # A) Director Prompt (flat string paragraph)
    # B) Structured Prompt Card (JSON)
    analysis = ""
    expanded_prompt = ""
    metadata = {}

    # Try to extract structured JSON first
    json_match = re.search(r'```json\s*(\{.+?\})\s*```', result_text, re.DOTALL)
    if json_match:
        try:
            structured_card = json.loads(json_match.group(1))
            # Extract metadata from structured card
            metadata = {
                "core_message": structured_card.get("core_message", ""),
                "story_beat": structured_card.get("story_beat", ""),
                "emotion": structured_card.get("emotion", ""),
                "tagline": structured_card.get("tagline", ""),
                "aspect_ratio": structured_card.get("camera", {}).get("aspect_ratio", "16:9"),
                "focal_length": structured_card.get("camera", {}).get("focal_length_mm", ""),
                "style": ", ".join(structured_card.get("style", [])),
                "negatives": ", ".join(structured_card.get("negatives", [])),
                "dominant_color": structured_card.get("color", {}).get("dominant", ""),
                "lighting_scheme": structured_card.get("lighting", {}).get("scheme", ""),
            }
            # Store full structured card for later use
            metadata["_structured_card"] = structured_card
        except json.JSONDecodeError:
            pass  # Fall back to legacy parsing

    # Extract Director Prompt (the flat paragraph)
    # Look for content before the JSON block, or after "Director Prompt:" header
    director_match = re.search(
        r'(?:Director Prompt|A\)|## Director Prompt)[:\s]*\n?(.+?)(?=```json|B\)|## Structured|$)',
        result_text, re.DOTALL | re.IGNORECASE
    )
    if director_match:
        expanded_prompt = director_match.group(1).strip()
    else:
        # Fallback: extract any substantial paragraph before JSON
        pre_json = result_text.split('```json')[0] if '```json' in result_text else result_text
        # Find the longest paragraph (likely the director prompt)
        paragraphs = [p.strip() for p in pre_json.split('\n\n') if len(p.strip()) > 100]
        if paragraphs:
            expanded_prompt = max(paragraphs, key=len)
        else:
            # Ultimate fallback: use the whole response minus JSON
            expanded_prompt = pre_json.strip()

    # Extract analysis/intent if present
    analysis_match = re.search(
        r'(?:## Intent|Core Message|Fast Intent)[:\s]*(.+?)(?=\n##|\n\n|$)',
        result_text, re.DOTALL | re.IGNORECASE
    )
    if analysis_match:
        analysis = analysis_match.group(1).strip()
    elif metadata.get("core_message"):
        analysis = f"Core: {metadata['core_message']} | Beat: {metadata.get('story_beat', '')} | Emotion: {metadata.get('emotion', '')}"

    # Legacy fallback parsing for older format responses
    if not expanded_prompt:
        prompt_match = re.search(r'## EXPANDED PROMPT\s*\n(.+?)(?=## METADATA|$)', result_text, re.DOTALL)
        if prompt_match:
            expanded_prompt = prompt_match.group(1).strip()
        else:
            expanded_prompt = result_text

    return analysis, expanded_prompt, metadata


# ============================================================================
#  MAIN PROCESSING
# ============================================================================

class PrometheusDirector:
    """Agentic director for per-shot prompt expansion with concurrent processing."""

    def __init__(self, project_path: Path, dry_run: bool = False,
                 verbose: bool = False,
                 concurrent: int = DEFAULT_CONCURRENT_SHOTS,
                 llm_config: LLMConfig = None):
        self.project_path = project_path
        self.dry_run = dry_run
        self.verbose = verbose
        self.concurrent = min(concurrent, MAX_CONCURRENT_SHOTS)
        self.context = load_project_context(project_path)
        self.system_prompt = build_system_prompt(self.context)
        self.results: List[ExpandedShot] = []
        self._results_lock = threading.Lock()  # Thread-safe results access
        self._print_lock = threading.Lock()  # Thread-safe printing

        # LLM configuration
        self.llm_config = llm_config or get_llm_by_id(DEFAULT_LLM_ID)
        if not self.llm_config:
            available = list_available_llms()
            if available:
                self.llm_config = LLMConfig.from_llm_info(available[0])
            else:
                raise RuntimeError("No LLM API keys configured.")

        # LLM-as-a-Judge for quality evaluation
        self.judge = LLMJudge(self._judge_llm_call, self.llm_config.model)
        self.enable_quality_check = True  # Can be disabled via CLI
        self.max_revisions = 2  # Maximum revision attempts

        # Reasoning engine for transparent decision-making
        self.reasoning = ReasoningEngine(self._reasoning_llm_call, component="director", verbose=verbose)
        self.enable_reasoning = True  # Can be disabled via CLI

        # Agentic components for parallel prompt generation
        self.agentic_agent = None
        self.task_planner = None
        self.execution_manager = None
        self.feedback_loop = None
        self.context_engine = None
        self.agentic_integration = None

        if HAS_AGENTIC and AGENTIC_MODE_ENABLED:
            try:
                # Initialize agentic agent
                self.agentic_agent = AgenticAgent(
                    name=f"PrometheusDirector-{project_path.name}",
                    verbose=AGENTIC_VERBOSE
                )

                # Initialize task planner for shot expansion planning
                self.task_planner = TaskPlanner(verbose=AGENTIC_VERBOSE)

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
                    print("✅ Agentic components initialized for Prometheus Director")
            except Exception as e:
                if AGENTIC_VERBOSE:
                    print(f"⚠️  Agentic initialization failed: {e}")
                self.agentic_agent = None

        # Sequence style tracking - ensures visual consistency within sequences
        self.sequence_styles: Dict[str, SequenceStyle] = {}

        # Sequence chunking - process by sequence (1.x, 2.x, etc.) with checkpointing
        self.sequence_chunks: Dict[str, SequenceChunk] = {}
        self.chunks_dir = project_path / "inputs" / "script" / ".director_chunks"
        self.checkpoint_path = self.chunks_dir / "checkpoint.json"

    def _judge_llm_call(self, system_prompt: str, user_prompt: str) -> str:
        """LLM call function for the judge."""
        response = generate_text(self.llm_config, user_prompt, system=system_prompt)
        return response.text

    def _reasoning_llm_call(self, system_prompt: str, user_prompt: str) -> str:
        """LLM call function for the reasoning engine."""
        response = generate_text(self.llm_config, user_prompt, system=system_prompt)
        return response.text

    def _safe_print(self, *args, **kwargs):
        """Thread-safe print."""
        with self._print_lock:
            print(*args, **kwargs)

    # =========================================================================
    #  SEQUENCE CHUNKING - Process by sequence (1.x, 2.x) with checkpointing
    # =========================================================================

    def _build_sequence_chunks(self, shots: List[Shot]) -> Dict[str, SequenceChunk]:
        """Group shots into sequence chunks for chunked processing.

        Each sequence (1.x, 2.x, 3.x) becomes a chunk that can be:
        - Processed independently with its own style context
        - Checkpointed for resumability
        - Run concurrently with other sequences
        """
        chunks: Dict[str, SequenceChunk] = {}

        for shot in shots:
            seq_id = shot.sequence_id
            if seq_id not in chunks:
                chunks[seq_id] = SequenceChunk(
                    sequence_id=seq_id,
                    shots=[],
                    style=self.sequence_styles.get(seq_id),
                )
            chunks[seq_id].shots.append(shot)

        # Sort shots within each chunk
        for chunk in chunks.values():
            chunk.shots.sort(key=lambda s: self._shot_sort_key(s.id))

        return chunks

    def _save_chunk_checkpoint(self):
        """Save current chunk progress to checkpoint file for resumability."""
        self.chunks_dir.mkdir(parents=True, exist_ok=True)

        checkpoint = {
            "timestamp": datetime.now().isoformat(),
            "project": self.project_path.name,
            "model": self.llm_config.model,
            "sequences": {}
        }

        for seq_id, chunk in self.sequence_chunks.items():
            checkpoint["sequences"][seq_id] = chunk.to_dict()

        self.checkpoint_path.write_text(json.dumps(checkpoint, indent=2), encoding="utf-8")

    def _load_chunk_checkpoint(self) -> Optional[Dict]:
        """Load checkpoint if exists, returns completed shot IDs per sequence."""
        if not self.checkpoint_path.exists():
            return None

        try:
            checkpoint = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
            return checkpoint
        except Exception as e:
            print(f"  ⚠ Failed to load checkpoint: {e}")
            return None

    def _save_sequence_result(self, seq_id: str, result: ExpandedShot):
        """Save individual shot result to sequence chunk file for persistence."""
        seq_file = self.chunks_dir / f"sequence_{seq_id}.json"

        # Load existing or create new
        if seq_file.exists():
            data = json.loads(seq_file.read_text(encoding="utf-8"))
        else:
            data = {"sequence_id": seq_id, "shots": []}

        # Append result
        data["shots"].append(result.to_dict())
        data["updated_at"] = datetime.now().isoformat()

        seq_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _process_sequence_chunk(self, chunk: SequenceChunk, completed_shots: set = None) -> SequenceChunk:
        """Process a single sequence chunk with all its shots.

        Args:
            chunk: The sequence chunk to process
            completed_shots: Set of shot IDs already completed (for resume)

        Returns:
            Updated chunk with results
        """
        completed_shots = completed_shots or set()
        chunk.status = "in_progress"
        chunk.started_at = datetime.now().isoformat()

        self._safe_print(f"\n  📦 Processing Sequence {chunk.sequence_id} ({chunk.shot_count} shots)")

        # Get sequence style context
        style_context = ""
        if chunk.style:
            style_context = chunk.style.to_context_string()
        elif chunk.sequence_id in self.sequence_styles:
            chunk.style = self.sequence_styles[chunk.sequence_id]
            style_context = chunk.style.to_context_string()

        for i, shot in enumerate(chunk.shots, 1):
            # Skip already completed shots (resume support)
            if shot.id in completed_shots:
                self._safe_print(f"    ⏭ Skipping {shot.id} (already complete)")
                continue

            try:
                # Calculate global index for display
                global_idx = sum(1 for c in self.sequence_chunks.values()
                                for s in c.shots
                                if self._shot_sort_key(s.id) <= self._shot_sort_key(shot.id))
                total = sum(c.shot_count for c in self.sequence_chunks.values())

                result = self.process_shot(shot, shot_index=global_idx, total_shots=total)
                chunk.results.append(result)

                # Save result immediately for persistence
                if not self.dry_run:
                    self._save_sequence_result(chunk.sequence_id, result)
                    self._save_chunk_checkpoint()

                # Small delay between API calls
                if not self.dry_run and i < len(chunk.shots):
                    time.sleep(0.5)

            except Exception as e:
                self._safe_print(f"    ✗ Shot {shot.id} FAILED: {e}")
                chunk.error = str(e)

        chunk.status = "complete" if chunk.is_complete else "partial"
        chunk.completed_at = datetime.now().isoformat()

        return chunk

    def _process_all_chunks(self, resume: bool = True):
        """Process all sequence chunks with optional resume support.

        Args:
            resume: If True, skip already completed shots from checkpoint
        """
        # Load checkpoint for resume
        completed_by_seq: Dict[str, set] = {}
        if resume:
            checkpoint = self._load_chunk_checkpoint()
            if checkpoint:
                for seq_id, seq_data in checkpoint.get("sequences", {}).items():
                    if seq_data.get("status") == "complete":
                        completed_by_seq[seq_id] = set(seq_data.get("completed_shot_ids", []))
                    elif seq_data.get("completed_shot_ids"):
                        completed_by_seq[seq_id] = set(seq_data.get("completed_shot_ids", []))

                if completed_by_seq:
                    total_completed = sum(len(s) for s in completed_by_seq.values())
                    print(f"  📂 Resuming from checkpoint: {total_completed} shots already complete")

        total_sequences = len(self.sequence_chunks)
        completed_sequences = 0

        if self.concurrent > 1 and total_sequences > 1:
            # Concurrent processing of sequences
            self._safe_print(f"\n  ⚡ Processing {total_sequences} sequences concurrently...")

            with ThreadPoolExecutor(max_workers=min(self.concurrent, total_sequences)) as executor:
                future_to_seq = {
                    executor.submit(
                        self._process_sequence_chunk,
                        chunk,
                        completed_by_seq.get(seq_id, set())
                    ): seq_id
                    for seq_id, chunk in self.sequence_chunks.items()
                }

                for future in as_completed(future_to_seq):
                    seq_id = future_to_seq[future]
                    try:
                        chunk = future.result()
                        completed_sequences += 1
                        self._safe_print(f"\n  ✓ Sequence {seq_id} complete ({completed_sequences}/{total_sequences})")
                    except Exception as e:
                        self._safe_print(f"\n  ✗ Sequence {seq_id} FAILED: {e}")
        else:
            # Sequential processing
            for seq_id in sorted(self.sequence_chunks.keys(), key=int):
                chunk = self.sequence_chunks[seq_id]
                self._process_sequence_chunk(chunk, completed_by_seq.get(seq_id, set()))
                completed_sequences += 1

        # Final checkpoint save
        if not self.dry_run:
            self._save_chunk_checkpoint()

    def _analyze_sequence_styles(self, shots: List[Shot]) -> Dict[str, SequenceStyle]:
        """Analyze shots and define consistent styles for each sequence.

        Each sequence (1.x, 2.x, 3.x) gets a unified color palette, mood, and lighting
        to ensure visual consistency when generating storyboard images.
        """
        print("\n  🎨 Analyzing sequence styles for visual consistency...")

        # Group shots by sequence
        sequences: Dict[str, List[Shot]] = {}
        for shot in shots:
            seq_id = shot.sequence_id
            if seq_id not in sequences:
                sequences[seq_id] = []
            sequences[seq_id].append(shot)

        sequence_styles = {}

        for seq_id, seq_shots in sorted(sequences.items(), key=lambda x: int(x[0])):
            # Collect all characters and locations in this sequence
            chars = set()
            locs = set()
            for shot in seq_shots:
                chars.update(shot.characters)
                locs.update(shot.locations)

            # Check if we have sequence seeds from World Bible
            seq_seed = None
            for seed in self.context.get("sequence_seeds", []):
                if seed.get("sequence_number") == int(seq_id):
                    seq_seed = seed
                    break

            # Build sequence context for LLM analysis
            seq_context = f"Sequence {seq_id}: {len(seq_shots)} shots\n"
            seq_context += f"Characters: {', '.join(chars) if chars else 'Various'}\n"
            seq_context += f"Locations: {', '.join(locs) if locs else 'Various'}\n"

            if seq_seed:
                seq_context += f"Title: {seq_seed.get('title', 'Unknown')}\n"
                seq_context += f"Summary: {seq_seed.get('summary', '')}\n"
                if seq_seed.get("production_inventory", {}).get("time_of_day"):
                    seq_context += f"Time of Day: {seq_seed['production_inventory']['time_of_day']}\n"

            # Get first shot's content for mood inference
            first_shot = seq_shots[0]
            seq_context += f"Opening shot: {first_shot.title}\n{first_shot.original_prompt[:300]}..."

            # Use LLM to define sequence style (or use defaults if dry run)
            if self.dry_run:
                style = SequenceStyle(
                    sequence_id=seq_id,
                    color_palette="[DRY RUN] Warm earth tones, amber highlights",
                    mood="[DRY RUN] Contemplative, building tension",
                    lighting="[DRY RUN] Natural daylight with warm practicals",
                    style_notes="[DRY RUN] Cinematic live-action",
                    locations=list(locs),
                    characters=list(chars)
                )
            else:
                style = self._generate_sequence_style(seq_id, seq_context, list(chars), list(locs))

            sequence_styles[seq_id] = style
            print(f"    ✓ Sequence {seq_id}: {style.mood[:40]}... | {style.color_palette[:40]}...")

        return sequence_styles

    def _generate_sequence_style(
        self,
        seq_id: str,
        seq_context: str,
        characters: List[str],
        locations: List[str]
    ) -> SequenceStyle:
        """Use LLM to generate a cohesive style definition for a sequence."""

        # Get global style from context
        global_style = self.context.get("style", {})
        tone = ", ".join(global_style.get("tone", [])) or "cinematic"
        genre = ", ".join(global_style.get("genre", [])) or "drama"
        era = global_style.get("era", "contemporary")

        prompt = f"""Define the visual style for Sequence {seq_id} of this storyboard.

GLOBAL STYLE CONTEXT:
- Genre: {genre}
- Tone: {tone}
- Era: {era}

SEQUENCE CONTEXT:
{seq_context}

Define a CONSISTENT visual style that ALL shots in this sequence must follow.
This ensures visual coherence when images are generated.

Respond in this EXACT format:
COLOR_PALETTE: [Specific colors - e.g., "Deep teals and warm ambers with desaturated backgrounds"]
MOOD: [Emotional tone - e.g., "Tense anticipation building to revelation"]
LIGHTING: [Lighting approach - e.g., "Low-key with strong rim lights, practical sources"]
STYLE_NOTES: [Additional visual guidance - e.g., "Shallow depth of field, anamorphic lens flares"]

Be specific and cinematic. These will be used for AI image generation."""

        try:
            response = generate_text(
                self.llm_config,
                prompt,
                temperature=0.6,
                max_tokens=500
            )
            text = response.text

            # Parse response
            color = re.search(r'COLOR_PALETTE:\s*(.+?)(?=\n[A-Z_]+:|$)', text, re.DOTALL)
            mood = re.search(r'MOOD:\s*(.+?)(?=\n[A-Z_]+:|$)', text, re.DOTALL)
            lighting = re.search(r'LIGHTING:\s*(.+?)(?=\n[A-Z_]+:|$)', text, re.DOTALL)
            style_notes = re.search(r'STYLE_NOTES:\s*(.+?)(?=\n[A-Z_]+:|$)', text, re.DOTALL)

            return SequenceStyle(
                sequence_id=seq_id,
                color_palette=color.group(1).strip() if color else "Cinematic natural tones",
                mood=mood.group(1).strip() if mood else "Dramatic tension",
                lighting=lighting.group(1).strip() if lighting else "Natural with motivated practicals",
                style_notes=style_notes.group(1).strip() if style_notes else "Cinematic live-action",
                locations=locations,
                characters=characters
            )
        except Exception as e:
            print(f"    ⚠ Style generation failed for sequence {seq_id}: {e}")
            return SequenceStyle(
                sequence_id=seq_id,
                color_palette="Cinematic natural tones with motivated color accents",
                mood="Dramatic, emotionally grounded",
                lighting="Natural daylight or motivated practical sources",
                style_notes="Cinematic live-action, shallow depth of field",
                locations=locations,
                characters=characters
            )

    def _get_sequence_style_context(self, shot: Shot) -> str:
        """Get the sequence style context string for a shot."""
        seq_id = shot.sequence_id
        if seq_id in self.sequence_styles:
            return self.sequence_styles[seq_id].to_context_string()
        return ""

    def _get_prior_frames_context(self, shot: Shot, max_prior_frames: int = 3) -> str:
        """Get context from previously expanded frames in the same sequence.

        This enables continuity - each shot knows what came before it in the sequence,
        ensuring consistent character appearances, props, and visual details.

        Args:
            shot: Current shot being processed
            max_prior_frames: Maximum number of prior frames to include (default 3)

        Returns:
            Formatted context string with prior frame summaries
        """
        seq_id = shot.sequence_id

        # Find all completed results in this sequence that come before this shot
        prior_frames = []
        with self._results_lock:
            for result in self.results:
                if result.shot.sequence_id == seq_id:
                    # Check if this result comes before the current shot
                    # Compare shot IDs: 1.1 < 1.2 < 1.2a < 1.2b < 1.3
                    if self._shot_comes_before(result.shot.id, shot.id):
                        prior_frames.append(result)

        if not prior_frames:
            return ""

        # Sort by shot ID and take the most recent ones
        prior_frames.sort(key=lambda r: self._shot_sort_key(r.shot.id))
        recent_frames = prior_frames[-max_prior_frames:]

        # Build context string
        context_parts = [
            "## PRIOR FRAMES IN THIS SEQUENCE (For Continuity)",
            "Use these as reference for consistent character appearances, props, and visual style:",
            ""
        ]

        for result in recent_frames:
            # Extract key visual details from the expanded prompt (first 400 chars)
            prompt_excerpt = result.expanded_prompt[:400]
            if len(result.expanded_prompt) > 400:
                prompt_excerpt += "..."

            context_parts.append(f"### Shot {result.shot.id} | {result.shot.title}")
            context_parts.append(prompt_excerpt)
            context_parts.append("")

        context_parts.append("⚠️ MAINTAIN CONTINUITY: Character appearances, clothing, props, and lighting should match the prior frames.")

        return "\n".join(context_parts)

    def _shot_comes_before(self, shot_a: str, shot_b: str) -> bool:
        """Check if shot_a comes before shot_b in sequence order."""
        return self._shot_sort_key(shot_a) < self._shot_sort_key(shot_b)

    def _shot_sort_key(self, shot_id: str) -> tuple:
        """Generate a sortable key for shot IDs like 1.1, 1.2a, 2.3b."""
        match = re.match(r'(\d+)\.(\d+)([a-z])?', shot_id)
        if match:
            seq = int(match.group(1))
            num = int(match.group(2))
            sub = match.group(3) or ''
            return (seq, num, sub)
        return (999, 999, shot_id)  # Fallback for non-standard IDs

    def process_shot(self, shot: Shot, shot_index: int = 0, total_shots: int = 0) -> ExpandedShot:
        """Process a single shot with LLM-as-a-Judge quality evaluation.

        Thread-safe for concurrent processing.
        """
        prefix = f"[{shot_index}/{total_shots}] " if total_shots > 0 else ""

        self._safe_print(f"\n{'='*60}")
        self._safe_print(f"{prefix}PROCESSING SHOT {shot.id} | {shot.title}")
        self._safe_print(f"{'='*60}")

        # Show shot metadata if available (from Beat Writer v2)
        if shot.shot_type != "KF" or shot.shot_size != "MS":
            self._safe_print(f"  Shot Type: {shot.shot_type} | Size: {shot.shot_size} | Camera: {shot.camera_move}")

        # Reasoning: Analyze shot intent and plan expansion
        if self.enable_reasoning and self.reasoning.context:
            shot_context = f"Shot {shot.id}: {shot.title}\nType: {shot.shot_type}, Size: {shot.shot_size}\nCharacters: {shot.characters}\nOriginal: {shot.original_prompt[:200]}..."

            # Decide on visual approach for this shot type
            decision = self.reasoning.decide(
                options=[
                    "Emphasize emotional close-up details",
                    "Focus on environmental context",
                    "Balance subject and background equally",
                    "Dynamic action-oriented composition"
                ],
                criteria=[
                    f"Shot type is {shot.shot_type}",
                    f"Shot size is {shot.shot_size}",
                    "Narrative intent of the scene",
                    "Visual storytelling impact"
                ],
                goal=f"Choose optimal visual approach for {shot.shot_type} shot",
                context=shot_context
            )
            self._safe_print(f"  🎬 Visual Approach: {decision.conclusion}")

        self._safe_print(f"  → Analyzing narrative intent...")
        self._safe_print(f"  → Expanding visual dimensions...")

        # Get sequence style context for visual consistency
        sequence_style_context = self._get_sequence_style_context(shot)

        if self.dry_run:
            # Dry run: generate placeholder
            analysis = "DRY RUN - No API call made"
            expanded_prompt = f"[DRY RUN] Expanded prompt for shot {shot.id}"
            metadata = {"aspect_ratio": shot.aspect_ratio, "style": shot.style}
            judgment = None
            passed = True
            iterations = 1
        else:
            # Get prior frames context for continuity within sequence
            prior_frames_context = self._get_prior_frames_context(shot)

            analysis, expanded_prompt, metadata = expand_shot_with_ai(
                shot, self.system_prompt, self.context, self.llm_config,
                sequence_style_context=sequence_style_context,
                prior_frames_context=prior_frames_context
            )

            # LLM-as-a-Judge quality evaluation
            judgment = None
            passed = True
            iterations = 1

            if self.enable_quality_check:
                self._safe_print(f"  → Evaluating quality (LLM-as-a-Judge)...")

                # Build context for evaluation
                eval_context = f"Shot ID: {shot.id}\nTitle: {shot.title}\nOriginal: {shot.description}"

                for attempt in range(1, self.max_revisions + 2):
                    iterations = attempt
                    try:
                        judgment = self.judge.evaluate(
                            expanded_prompt,
                            RubricType.SHOT_EXPANSION,
                            context=eval_context
                        )
                        passed = judgment.passed

                        # Display judgment summary
                        status = "✓ PASSED" if passed else "✗ NEEDS REVISION"
                        self._safe_print(f"  → Quality: {status} (Score: {judgment.overall_score}/5)")

                        if self.verbose:
                            # Show dimension scores
                            for dim, score in judgment.dimension_scores.items():
                                bar = "█" * score + "░" * (5 - score)
                                self._safe_print(f"      {dim}: {bar} {score}/5")
                            if judgment.concerns:
                                self._safe_print(f"      ⚠ Concerns: {', '.join(judgment.concerns[:2])}")

                        if passed or attempt > self.max_revisions:
                            break

                        # Revision needed
                        self._safe_print(f"  → Revising based on feedback (attempt {attempt + 1})...")
                        revision_prompt = self._build_revision_prompt(
                            shot, expanded_prompt, judgment
                        )
                        # Include sequence style and prior frames in revision
                        prior_frames_context = self._get_prior_frames_context(shot)
                        analysis, expanded_prompt, metadata = expand_shot_with_ai(
                            shot, revision_prompt, self.context, self.llm_config,
                            sequence_style_context=sequence_style_context,
                            prior_frames_context=prior_frames_context
                        )

                    except Exception as e:
                        self._safe_print(f"  ⚠ Quality check failed: {e}")
                        break

        # Show LLM response in verbose mode
        if self.verbose and not self.dry_run:
            self._safe_print(f"\n  {'─'*56}")
            self._safe_print(f"  LLM RESPONSE (Shot {shot.id}):")
            self._safe_print(f"  {'─'*56}")
            if analysis:
                self._safe_print(f"\n  [ANALYSIS]")
                for line in analysis.split('\n')[:10]:  # First 10 lines
                    self._safe_print(f"    {line[:70]}")
                if len(analysis.split('\n')) > 10:
                    self._safe_print(f"    ... ({len(analysis.split(chr(10))) - 10} more lines)")
            self._safe_print(f"\n  [EXPANDED PROMPT]")
            # Show first 15 lines of expanded prompt
            prompt_lines = expanded_prompt.split('\n')
            for line in prompt_lines[:15]:
                self._safe_print(f"    {line[:70]}")
            if len(prompt_lines) > 15:
                self._safe_print(f"    ... ({len(prompt_lines) - 15} more lines)")
            if metadata:
                self._safe_print(f"\n  [METADATA]")
                for k, v in list(metadata.items())[:5]:
                    self._safe_print(f"    {k}: {v[:50] if len(str(v)) > 50 else v}")
            self._safe_print(f"  {'─'*56}")

        # Reasoning: Reflect on the expansion quality
        if self.enable_reasoning and self.reasoning.context and not self.dry_run:
            word_count = len(expanded_prompt.split())
            reflection = self.reasoning.reflect(
                f"Expanded prompt: {word_count} words, Score: {judgment.overall_score if judgment else 'N/A'}/5",
                goal=f"Evaluate expansion quality for {shot.shot_type} shot",
                criteria=["visual clarity", "cinematic detail", "tag preservation", "composition"]
            )
            if reflection.confidence < 0.7:
                self._safe_print(f"  ⚠️ Low confidence: {reflection.metadata.get('recommendations', ['Review manually'])[:1]}")

        self._safe_print(f"  ✓ Shot {shot.id} complete ({iterations} iteration{'s' if iterations > 1 else ''})")

        result = ExpandedShot(
            shot=shot,
            analysis=analysis,
            expanded_prompt=expanded_prompt,
            metadata=metadata,
            quality_score=judgment.overall_score if judgment else 5,
            dimension_scores=judgment.dimension_scores if judgment else {},
            passed=passed,
            iterations=iterations,
            judgment=judgment,
        )

        # Thread-safe append to results
        with self._results_lock:
            self.results.append(result)

        return result

    def _build_revision_prompt(self, shot: Shot, current_prompt: str, judgment: JudgmentResult) -> str:
        """Build a revision prompt based on judge feedback."""
        feedback_items = "\n".join([f"- {fb}" for fb in judgment.detailed_feedback])
        concerns = "\n".join([f"- {c}" for c in judgment.concerns]) if judgment.concerns else "None"

        return f"""{self.system_prompt}

## REVISION REQUIRED

The previous expansion scored {judgment.overall_score}/5 and needs improvement.

### Feedback to Address:
{feedback_items}

### Critical Concerns:
{concerns}

### Previous Expansion (to improve):
{current_prompt}

Please generate an improved expansion that addresses all feedback points.
Focus especially on the lowest-scoring dimensions.
"""

    def process_all_shots(self, shots: List[Shot], target_shot_id: Optional[str] = None, resume: bool = True):
        """Process all shots or a specific shot using sequence-level chunking.

        Uses sequence-level chunking (1.x, 2.x, 3.x):
        - Each sequence is a chunk with shared style context
        - Sequences can run concurrently (different visual styles)
        - Shots within a sequence run sequentially (continuity)
        - Checkpointing enables resume on interruption

        Args:
            shots: List of shots to process
            target_shot_id: Optional specific shot to process
            resume: If True, resume from checkpoint if available
        """
        if target_shot_id:
            shots = [s for s in shots if s.id == target_shot_id]
            if not shots:
                print(f"Shot {target_shot_id} not found!")
                return

        print(f"\n{'#'*60}")
        print(f"  PROMETHEUS DIRECTOR - Sequence Chunking Mode")
        print(f"{'#'*60}")
        print(f"  Project: {self.project_path.name}")
        print(f"  Total Shots: {len(shots)}")
        print(f"  Model: {self.llm_config.model}")
        print(f"  Concurrency: {self.concurrent} parallel sequences")
        print(f"  Dry Run: {self.dry_run}")
        print(f"  Resume: {resume}")
        print(f"  Reasoning: {'ENABLED' if self.enable_reasoning else 'DISABLED'}")

        start_time = time.time()

        # PHASE 1: Analyze sequence styles for visual consistency
        print(f"\n  📊 Phase 1: Analyzing sequence styles...")
        self.sequence_styles = self._analyze_sequence_styles(shots)
        print(f"    ✓ Defined styles for {len(self.sequence_styles)} sequences")

        # PHASE 2: Build sequence chunks
        print(f"\n  📦 Phase 2: Building sequence chunks...")
        self.sequence_chunks = self._build_sequence_chunks(shots)
        for seq_id, chunk in sorted(self.sequence_chunks.items(), key=lambda x: int(x[0])):
            print(f"    Sequence {seq_id}: {chunk.shot_count} shots")

        # Start reasoning session for the batch
        if self.enable_reasoning:
            shot_types = {}
            for s in shots:
                shot_types[s.shot_type] = shot_types.get(s.shot_type, 0) + 1
            shot_summary = ", ".join([f"{v} {k}" for k, v in shot_types.items()])

            self.reasoning.start_session(
                goal=f"Expand {len(shots)} shots into detailed storyboard prompts",
                constraints=[
                    "Maintain visual consistency across shots",
                    "Preserve character and location tags",
                    "Ensure cinematic quality in each prompt",
                    f"Shot composition: {shot_summary}",
                    f"Sequences: {len(self.sequence_chunks)} chunks"
                ]
            )

        # Responsive reasoning
        if self.enable_reasoning:
            self._reason_batch_responsive(shots)

        # Agentic planning
        if self.agentic_agent and self.task_planner:
            result = self._plan_shot_expansion_agentic(shots)
            if result.get("success") and self.verbose:
                print(f"\n  🔍 Agentic planning complete")

        # PHASE 3: Process sequence chunks with checkpointing
        print(f"\n  🎬 Phase 3: Processing sequence chunks...")
        self._process_all_chunks(resume=resume)

        elapsed = time.time() - start_time
        self.print_summary(elapsed)

    def _reason_batch_responsive(self, shots: List[Shot]) -> Dict:
        """Responsive reasoning: Analyze shot batch for expansion strategy.

        Called before processing to understand shot distribution and plan approach.
        """
        if not self.enable_reasoning or not self.reasoning.context:
            return {}

        try:
            # Analyze shot composition
            shot_types = {}
            sequences = set()
            for s in shots:
                shot_types[s.shot_type] = shot_types.get(s.shot_type, 0) + 1
                sequences.add(s.sequence_id)

            shot_summary = ", ".join([f"{v} {k}" for k, v in shot_types.items()])

            analysis = self.reasoning.analyze(
                f"Batch of {len(shots)} shots: {shot_summary} across {len(sequences)} sequences",
                goal="Understand shot distribution and plan expansion strategy"
            )

            if self.verbose:
                print(f"\n  💭 Reasoning for shot batch:")
                print(f"     ✅ Analysis complete - Confidence: {analysis.confidence:.0%}")
                print(f"     Shot types: {shot_summary}")
                print(f"     Sequences: {len(sequences)}")

            return {"analysis": analysis, "success": True}
        except Exception as e:
            if self.verbose:
                print(f"  ⚠️  Batch reasoning failed: {e}")
            return {"success": False}

    def _plan_shot_expansion_agentic(self, shots: List[Shot]) -> Dict:
        """Agentic planning: Plan shot expansion strategy based on batch composition."""
        if not self.agentic_agent or not self.task_planner:
            return {}

        try:
            # Analyze shot composition for planning
            shot_types = {}
            for s in shots:
                shot_types[s.shot_type] = shot_types.get(s.shot_type, 0) + 1

            goal = f"Expand {len(shots)} shots into detailed storyboard prompts"

            task_graph = self.task_planner.plan_goal(goal=goal, context={
                "num_shots": len(shots),
                "shot_types": shot_types,
                "project": self.project_path.name
            })

            if self.verbose:
                print(f"\n  🧠 Agentic planning for shot expansion:")
                print(f"     ✅ Task graph created with {len(task_graph.tasks)} tasks")
                for task in list(task_graph.tasks.values())[:3]:
                    print(f"     • {task.name}")

            return {"task_graph": task_graph, "success": True}
        except Exception as e:
            if self.verbose:
                print(f"  ⚠️  Shot expansion planning failed: {e}")
            return {"success": False}

    def _process_shots_sequential(self, shots: List[Shot], total_shots: int):
        """Process shots one at a time with prior frame context for continuity."""
        # Sort shots by sequence and shot number for proper ordering
        sorted_shots = sorted(shots, key=lambda s: self._shot_sort_key(s.id))

        for i, shot in enumerate(sorted_shots, 1):
            self.process_shot(shot, shot_index=i, total_shots=total_shots)

            # Small delay between API calls
            if not self.dry_run and i < len(sorted_shots):
                time.sleep(1)

    def _process_sequences_concurrent(self, shots: List[Shot], total_shots: int):
        """Process sequences concurrently, but shots within each sequence sequentially.

        This enables:
        - Parallel processing across different sequences (they have different styles)
        - Sequential processing within a sequence (for continuity with prior frames)
        - Context-aware chunking where each shot knows what came before it
        """
        # Group shots by sequence
        sequences: Dict[str, List[Shot]] = {}
        for shot in shots:
            seq_id = shot.sequence_id
            if seq_id not in sequences:
                sequences[seq_id] = []
            sequences[seq_id].append(shot)

        # Sort shots within each sequence
        for seq_id in sequences:
            sequences[seq_id].sort(key=lambda s: self._shot_sort_key(s.id))

        print(f"\n  ⚡ Processing {len(sequences)} sequences concurrently...")
        print(f"    Sequences: {', '.join(f'Seq {k} ({len(v)} shots)' for k, v in sorted(sequences.items()))}")

        completed_sequences = 0
        failed_shots = []

        def process_sequence(seq_id: str, seq_shots: List[Shot]) -> List[Tuple[str, Optional[str]]]:
            """Process all shots in a sequence sequentially for continuity."""
            results = []
            for shot in seq_shots:
                try:
                    # Calculate global shot index for display
                    global_idx = sum(1 for s in shots if self._shot_sort_key(s.id) <= self._shot_sort_key(shot.id))
                    self.process_shot(shot, shot_index=global_idx, total_shots=total_shots)
                    results.append((shot.id, None))

                    # Small delay between API calls within sequence
                    if not self.dry_run:
                        time.sleep(0.5)
                except Exception as e:
                    results.append((shot.id, str(e)))
            return results

        with ThreadPoolExecutor(max_workers=min(self.concurrent, len(sequences))) as executor:
            # Submit each sequence as a unit
            future_to_seq = {
                executor.submit(process_sequence, seq_id, seq_shots): seq_id
                for seq_id, seq_shots in sequences.items()
            }

            # Process as sequences complete
            for future in as_completed(future_to_seq):
                seq_id = future_to_seq[future]
                try:
                    results = future.result()
                    completed_sequences += 1

                    # Check for failures within the sequence
                    seq_failures = [(shot_id, err) for shot_id, err in results if err]
                    if seq_failures:
                        failed_shots.extend(seq_failures)
                        self._safe_print(f"\n  ⚠ Sequence {seq_id} complete with {len(seq_failures)} failures")
                    else:
                        self._safe_print(f"\n  ✓ Sequence {seq_id} complete ({completed_sequences}/{len(sequences)})")

                except Exception as e:
                    self._safe_print(f"\n  ✗ Sequence {seq_id} FAILED: {e}")
                    # Mark all shots in sequence as failed
                    for shot in sequences[seq_id]:
                        failed_shots.append((shot.id, str(e)))

        if failed_shots:
            print(f"\n  ⚠ {len(failed_shots)} shot(s) failed during processing:")
            for shot_id, error in failed_shots[:10]:  # Show first 10
                print(f"    - {shot_id}: {error}")
            if len(failed_shots) > 10:
                print(f"    ... and {len(failed_shots) - 10} more")

    def _process_shots_concurrent(self, shots: List[Shot], total_shots: int):
        """Process shots concurrently using ThreadPoolExecutor."""
        print(f"\n  ⚡ Starting concurrent processing ({self.concurrent} workers)...")

        completed = 0
        failed_shots = []

        with ThreadPoolExecutor(max_workers=self.concurrent) as executor:
            # Submit all shots
            future_to_shot = {
                executor.submit(
                    self.process_shot, shot, i, total_shots
                ): (i, shot)
                for i, shot in enumerate(shots, 1)
            }

            # Process as they complete
            for future in as_completed(future_to_shot):
                idx, shot = future_to_shot[future]
                try:
                    result = future.result()
                    completed += 1
                    self._safe_print(f"\n  ✓ Shot {shot.id} complete ({completed}/{total_shots})")
                except Exception as e:
                    failed_shots.append((shot.id, str(e)))
                    self._safe_print(f"\n  ✗ Shot {shot.id} FAILED: {e}")

        if failed_shots:
            print(f"\n  ⚠ {len(failed_shots)} shot(s) failed during processing:")
            for shot_id, error in failed_shots:
                print(f"    - {shot_id}: {error}")

    def print_summary(self, elapsed_seconds: float = 0):
        """Print processing summary."""
        print(f"\n{'='*60}")
        print("  🎬 PROMETHEUS DIRECTOR COMPLETE")
        print(f"{'='*60}")

        print(f"  Total Shots: {len(self.results)}")

        # Quality stats
        if self.results:
            passed = sum(1 for r in self.results if r.passed)
            avg_score = sum(r.quality_score for r in self.results) / len(self.results)
            print(f"  Quality: {passed}/{len(self.results)} passed (avg {avg_score:.1f}/5)")

        if elapsed_seconds > 0:
            minutes = int(elapsed_seconds // 60)
            seconds = int(elapsed_seconds % 60)
            avg_per_shot = elapsed_seconds / len(self.results) if self.results else 0
            print(f"  Total Time: {minutes}m {seconds}s")
            print(f"  Avg per Shot: {avg_per_shot:.1f}s")
            if self.concurrent > 1:
                print(f"  Concurrency: {self.concurrent}x parallel")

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
                    print(f"      ✓ DIRECTOR_REASONING JSON validated")
            except (TypeError, ValueError) as e:
                if self.verbose:
                    print(f"      ⚠ DIRECTOR_REASONING validation failed: {e}")
                    print(f"        Attempting repair...")
                from json_configurator import JSONConfigurator
                configurator = JSONConfigurator(verbose=self.verbose)
                result = configurator.repair_and_parse(json_str)
                if result.success:
                    reasoning_data = result.data

            reasoning_path = self.project_path / "inputs" / "script" / "DIRECTOR_REASONING.json"
            reasoning_path.parent.mkdir(parents=True, exist_ok=True)
            reasoning_path.write_text(json.dumps(reasoning_data, indent=2), encoding="utf-8")
            print(f"  💾 Reasoning saved: DIRECTOR_REASONING.json")

        print(f"{'='*60}")

    def save_results(self, output_path: Path = None):
        """Save expanded prompts to Director_Expanded.md format.

        This is the intermediate output that feeds into prompt_configurator.py
        for the final safety/enhancement pass.
        """
        if output_path is None:
            output_path = self.project_path / "inputs" / "script" / "Director_Expanded.md"

        if self.dry_run:
            print("\n[DRY RUN] Would save to:", output_path)
            return

        with open(output_path, 'w', encoding='utf-8') as f:
            # Header
            f.write("# DIRECTOR EXPANDED OUTPUT\n")
            f.write("## Prometheus Director → Prompt Configurator Pipeline\n\n")
            f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Shots Processed: {len(self.results)}\n")
            f.write(f"Model: {self.llm_config.model}\n\n")

            # Sequence Styles Summary
            if self.sequence_styles:
                f.write("---\n\n")
                f.write("## SEQUENCE STYLES (Visual Consistency)\n\n")
                for seq_id, style in sorted(self.sequence_styles.items()):
                    f.write(f"### Sequence {seq_id}\n")
                    f.write(f"- **Color Palette:** {style.color_palette}\n")
                    f.write(f"- **Mood:** {style.mood}\n")
                    f.write(f"- **Lighting:** {style.lighting}\n")
                    f.write(f"- **Style Notes:** {style.style_notes}\n\n")

            # World Bible Context Summary
            world_bible = self.context.get("world_bible", {})
            if world_bible:
                f.write("---\n\n")
                f.write("## WORLD BIBLE CONTEXT\n\n")
                if world_bible.get("title"):
                    f.write(f"**Title:** {world_bible['title']}\n")
                if world_bible.get("logline"):
                    f.write(f"**Logline:** {world_bible['logline']}\n")
                style = self.context.get("style", {})
                if style.get("genre"):
                    f.write(f"**Genre:** {', '.join(style['genre']) if isinstance(style['genre'], list) else style['genre']}\n")
                if style.get("tone"):
                    f.write(f"**Tone:** {', '.join(style['tone']) if isinstance(style['tone'], list) else style['tone']}\n")
                f.write("\n")

            f.write("---\n\n")
            f.write("## EXPANDED SHOTS\n\n")

            # Group results by sequence
            sequences: Dict[str, List] = {}
            for result in self.results:
                seq_id = result.shot.sequence_id
                if seq_id not in sequences:
                    sequences[seq_id] = []
                sequences[seq_id].append(result)

            # Sort sequences and shots within each
            for seq_id in sorted(sequences.keys(), key=int):
                seq_results = sorted(sequences[seq_id], key=lambda r: self._shot_sort_key(r.shot.id))

                # Sequence header
                f.write(f"### SEQUENCE {seq_id}\n\n")
                if seq_id in self.sequence_styles:
                    style = self.sequence_styles[seq_id]
                    f.write(f"*Style: {style.mood} | {style.color_palette[:50]}...*\n\n")

                for result in seq_results:
                    f.write(f"#### SHOT {result.shot.id} | {result.shot.title}\n\n")

                    # Director Prompt (the main output)
                    f.write("**Director Prompt:**\n\n")
                    f.write(result.expanded_prompt + "\n\n")

                    # Metadata
                    f.write("**Metadata:**\n")
                    f.write(f"- Aspect Ratio: {result.metadata.get('aspect_ratio', result.shot.aspect_ratio)}\n")
                    f.write(f"- Core Message: {result.metadata.get('core_message', 'N/A')}\n")
                    f.write(f"- Story Beat: {result.metadata.get('story_beat', 'N/A')}\n")
                    f.write(f"- Emotion: {result.metadata.get('emotion', 'N/A')}\n")
                    f.write(f"- Dominant Color: {result.metadata.get('dominant_color', 'N/A')}\n")
                    f.write(f"- Lighting: {result.metadata.get('lighting_scheme', 'N/A')}\n")
                    f.write(f"- Style: {result.metadata.get('style', result.shot.style)}\n")

                    # Negatives if present
                    if result.metadata.get('negatives'):
                        f.write(f"- Negatives: {result.metadata['negatives']}\n")

                    # Quality judgment if available
                    if result.judgment:
                        f.write(f"\n**Quality:** Score {result.quality_score}/5 | ")
                        f.write(f"{'✓ PASSED' if result.passed else '⚠ NEEDS REVISION'} | ")
                        f.write(f"Iterations: {result.iterations}\n")

                    # Structured JSON Card if available
                    structured_card = result.metadata.get('_structured_card')
                    if structured_card:
                        f.write("\n**Structured Card:**\n```json\n")
                        f.write(json.dumps(structured_card, indent=2))
                        f.write("\n```\n")

                    f.write("\n---\n\n")

        print(f"\n✓ Saved Director Expanded to: {output_path}")
        print(f"  → Next step: Run prompt_configurator.py for safety/enhancement pass")


# ============================================================================
#  MAIN ENTRY POINT
# ============================================================================

def main():
    """Main entry point."""
    from dotenv import load_dotenv
    load_dotenv()

    # Build list of available LLM IDs for help text
    llm_ids = list(LLM_REGISTRY.keys())
    llm_help = f"LLM to use: {', '.join(llm_ids)}, or 'select' for interactive selection"

    parser = argparse.ArgumentParser(
        description="Prometheus Director - Agentic Per-Shot Prompt Enhancement"
    )
    parser.add_argument("project", help="Project name (folder in projects/)")
    parser.add_argument("--shot", help="Process only this shot ID (e.g., 1.1)")
    parser.add_argument("--dry-run", action="store_true", help="Run without API calls")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show LLM responses")
    parser.add_argument("--concurrent", "-c", type=int, default=DEFAULT_CONCURRENT_SHOTS,
                       help=f"Number of parallel shots (1-{MAX_CONCURRENT_SHOTS}, default: {DEFAULT_CONCURRENT_SHOTS})")
    parser.add_argument("--input", choices=["beat", "prompts"], default="beat",
                       help="Input source: 'beat' for Beat_Up.md (default), 'prompts' for Storyboard_Prompts.txt")
    parser.add_argument("--output", help="Output file path (default: Director_Expanded.md)")
    parser.add_argument("--api", default=DEFAULT_LLM_ID, help=llm_help)
    parser.add_argument("--no-quality-check", action="store_true",
                       help="Disable LLM-as-a-Judge quality evaluation (faster, single-pass)")
    parser.add_argument("--max-revisions", type=int, default=2,
                       help="Maximum revision attempts if quality check fails (default: 2)")
    parser.add_argument("--no-reasoning", action="store_true",
                       help="Disable reasoning engine (faster, less transparent)")
    parser.add_argument("--no-agentic", action="store_true",
                       help="Disable agentic reasoning (use standard prompt expansion only)")

    args = parser.parse_args()

    # Handle LLM selection
    if args.api.lower() == "select":
        llm_config = select_llm(default=DEFAULT_LLM_ID, prompt_text="Select which LLM to use for shot expansion:")
    else:
        llm_config = get_llm_by_id(args.api)
        if not llm_config:
            print(f"Error: LLM '{args.api}' not found or not configured.")
            print(f"Available LLMs: {', '.join(llm_ids)}")
            print("Use --api select for interactive selection.")
            sys.exit(1)

    # Validate concurrency
    concurrent = max(1, min(args.concurrent, MAX_CONCURRENT_SHOTS))

    # Find project
    workspace = find_workspace_root()
    project_path = workspace / "projects" / args.project

    if not project_path.exists():
        print(f"Error: Project not found: {project_path}")
        sys.exit(1)

    # Load input
    if args.input == "beat":
        input_file = project_path / "inputs" / "script" / "Beat_Up.md"
        if not input_file.exists():
            print(f"Error: Beat_Up.md not found: {input_file}")
            sys.exit(1)
        with open(input_file, 'r', encoding='utf-8') as f:
            shots = parse_beat_up(f.read())
    else:
        input_file = project_path / "inputs" / "script" / "Storyboard_Prompts.txt"
        if not input_file.exists():
            print(f"Error: Storyboard_Prompts.txt not found: {input_file}")
            sys.exit(1)
        with open(input_file, 'r', encoding='utf-8') as f:
            shots = parse_storyboard_prompts(f.read())

    if not shots:
        print("Error: No shots found in input file")
        sys.exit(1)

    print(f"Loaded {len(shots)} shots from {input_file.name}")
    print(f"Using LLM: {llm_config.model}")

    # Print mode summary
    modes = []
    if not args.no_quality_check:
        modes.append(f"Quality check (max {args.max_revisions} revisions)")
    if not args.no_reasoning:
        modes.append("Reasoning engine")
    if modes:
        print(f"Enabled: {', '.join(modes)}")
    else:
        print("Mode: Fast single-pass (no quality check or reasoning)")

    # Process
    director = PrometheusDirector(project_path, dry_run=args.dry_run,
                                   verbose=args.verbose,
                                   concurrent=concurrent,
                                   llm_config=llm_config)
    director.enable_quality_check = not args.no_quality_check
    director.max_revisions = args.max_revisions
    director.enable_reasoning = not args.no_reasoning
    director.process_all_shots(shots, target_shot_id=args.shot)

    # Save results - default outputs to Director_Expanded.md (intermediate file)
    # This feeds into prompt_configurator.py for the final safety/enhancement pass
    output_path = Path(args.output) if args.output else None  # None uses default Director_Expanded.md
    director.save_results(output_path)


if __name__ == "__main__":
    main()
