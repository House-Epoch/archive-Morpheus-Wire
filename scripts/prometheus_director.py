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

sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig, find_workspace_root
from llm_selector import (
    select_llm, get_llm_by_id, get_llm_client, generate_text,
    LLMConfig, LLM_REGISTRY, list_available_llms
)
from llm_judge import LLMJudge, RubricType, JudgmentResult, format_judgment_display
from reasoning_engine import ReasoningEngine, ReasoningStep, ReasoningContext
from config_manager import ConfigManager

# Import agentic components for parallel prompt generation
try:
    from agentic_agent import AgenticAgent
    from agentic_task_planner import TaskPlanner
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
            locations=[t.lower() for t in loc_tags],
            props=[t.lower() for t in prop_tags],
            shot_type=shot_type,
            shot_size=shot_size,
            camera_move=camera_move,
            duration=duration,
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

        shots.append(Shot(
            id=shot_id,
            title=title,
            original_prompt=prompt_text,
            characters=[t.lower() for t in char_tags],
            locations=[t.lower() for t in loc_tags],
            props=[t.lower() for t in prop_tags],
        ))

    return shots


# ============================================================================
#  CONTEXT LOADING
# ============================================================================

def load_project_context(project_path: Path) -> Dict:
    """Load character config, world bible, and story document for context."""
    context = {
        "style_guide": "",
        "characters": {},
        "environments": {},
        "props": {},
        "world_bible": {},
        "story_summary": "",
    }

    # Load character config
    config_path = project_path / "config" / "character_config.json"
    if config_path.exists():
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)

        context["style_guide"] = config.get("style_guide", "")

        # Extract character descriptions
        for char_id, char_data in config.items():
            if isinstance(char_data, dict) and "description" in char_data:
                char_type = char_data.get("type", "character")
                if char_type == "character":
                    context["characters"][char_id] = char_data.get("description", "")
                elif char_type == "environment":
                    context["environments"][char_id] = char_data.get("description", "")
                elif char_type == "prop":
                    context["props"][char_id] = char_data.get("description", "")

    # Load WORLD_BIBLE.json for rich world-building context
    world_bible_path = project_path / "inputs" / "script" / "WORLD_BIBLE.json"
    if world_bible_path.exists():
        with open(world_bible_path, 'r', encoding='utf-8') as f:
            world_bible = json.load(f)
            context["world_bible"] = world_bible

            # Extract characters from world bible if not already in character_config
            for char in world_bible.get("characters", []):
                char_id = char.get("id", "").replace("CHAR_", "")
                if char_id and char_id not in context["characters"]:
                    context["characters"][char_id] = char.get("description", "")

            # Extract locations from world bible
            for loc in world_bible.get("locations", []):
                loc_id = loc.get("id", "").replace("LOC_", "")
                if loc_id and loc_id not in context["environments"]:
                    context["environments"][loc_id] = loc.get("description", "")

    # Load STORY_DOCUMENT.md for narrative context (first 3000 chars as summary)
    story_path = project_path / "inputs" / "script" / "STORY_DOCUMENT.md"
    if story_path.exists():
        with open(story_path, 'r', encoding='utf-8') as f:
            story_content = f.read()
            # Store truncated version for context (avoid token bloat)
            context["story_summary"] = story_content[:3000] if len(story_content) > 3000 else story_content

    return context


def build_system_prompt(context: Dict) -> str:
    """Build the system prompt with project context."""
    workspace = find_workspace_root()
    prompt_path = workspace / "Master_Script_Agent_Prompts" / "PROMETHEUS_DIRECTOR_AGENT.md"

    if prompt_path.exists():
        with open(prompt_path, 'r', encoding='utf-8') as f:
            base_prompt = f.read()
    else:
        base_prompt = "You are a visual scene expansion agent."

    # Append context
    context_section = "\n\n---\n\n# PROJECT CONTEXT\n\n"

    # World Bible metadata (title, logline, tone, themes)
    world_bible = context.get("world_bible", {})
    if world_bible:
        context_section += "## Story Overview\n"
        if world_bible.get("title"):
            context_section += f"**Title:** {world_bible['title']}\n"
        if world_bible.get("logline"):
            context_section += f"**Logline:** {world_bible['logline']}\n"
        if world_bible.get("genre"):
            genres = ", ".join(world_bible["genre"]) if isinstance(world_bible["genre"], list) else world_bible["genre"]
            context_section += f"**Genre:** {genres}\n"
        if world_bible.get("tone"):
            tones = ", ".join(world_bible["tone"]) if isinstance(world_bible["tone"], list) else world_bible["tone"]
            context_section += f"**Tone:** {tones}\n"
        if world_bible.get("temporal_setting"):
            ts = world_bible["temporal_setting"]
            context_section += f"**Era:** {ts.get('era', 'Unknown')}\n"
        if world_bible.get("key_elements"):
            ke = world_bible["key_elements"]
            if ke.get("theme"):
                context_section += f"**Theme:** {ke['theme']}\n"
            if ke.get("central_conflict"):
                context_section += f"**Central Conflict:** {ke['central_conflict']}\n"
        context_section += "\n"

    if context["style_guide"]:
        context_section += f"## Style Guide\n{context['style_guide']}\n\n"

    if context["characters"]:
        context_section += "## Character Descriptions\n"
        for char_id, desc in context["characters"].items():
            context_section += f"- **[{char_id.upper()}]**: {desc}\n"
        context_section += "\n"

    if context["environments"]:
        context_section += "## Environment Descriptions\n"
        for env_id, desc in context["environments"].items():
            context_section += f"- **[LOC_{env_id.upper()}]**: {desc}\n"
        context_section += "\n"

    # Story summary for narrative context
    if context.get("story_summary"):
        context_section += "## Story Context (Excerpt)\n"
        context_section += f"{context['story_summary']}\n\n"

    return base_prompt + context_section


# ============================================================================
#  API INTEGRATION
# ============================================================================

def expand_shot_with_ai(
    shot: Shot,
    system_prompt: str,
    context: Dict,
    llm_config: LLMConfig = None,
) -> Tuple[str, str, Dict[str, str]]:
    """Use the configured LLM to expand a shot into a detailed prompt.

    Single-pass processing without quality checks.

    Args:
        shot: The shot to expand
        system_prompt: System prompt with style guide and context
        context: Project context dict
        llm_config: LLM configuration (uses global _current_llm_config if not provided)
    """
    global _current_llm_config
    config = llm_config or _current_llm_config

    if not config:
        # Fallback to default
        config = get_llm_by_id(DEFAULT_LLM_ID)
        if not config:
            raise RuntimeError("No LLM configured. Please set an API key.")

    # Build the user prompt
    user_prompt = f"""
## SHOT TO EXPAND

**Shot ID:** {shot.id}
**Title:** {shot.title}
**Original Description:**
{shot.original_prompt}

**Characters Present:** {', '.join([f'[{c.upper()}]' for c in shot.characters]) or 'None specified'}
**Locations:** {', '.join([f'[LOC_{l.upper()}]' for l in shot.locations]) or 'None specified'}
**Props:** {', '.join([f'[PROP_{p.upper()}]' for p in shot.props]) or 'None specified'}
**Current Aspect Ratio:** {shot.aspect_ratio}
**Current Style:** {shot.style}

## YOUR TASK

1. ANALYZE this shot's narrative intent and emotional purpose
2. EXPAND into a comprehensive prompt covering ALL 12 visual dimensions
3. OUTPUT in the specified format

Remember: Write flowing prose, not bullet points. Be ruthlessly specific. Minimum 150 words.
"""

    # Combine system prompt and user prompt for unified API call
    full_prompt = f"{system_prompt}\n\n---\n\n{user_prompt}"

    # Use llm_selector's generate_text for unified API handling
    response = generate_text(
        config,
        full_prompt,
        temperature=0.7,
        max_tokens=2000
    )
    result_text = response.text

    # Parse the response
    analysis = ""
    expanded_prompt = ""
    metadata = {}

    # Extract analysis section
    analysis_match = re.search(r'## ANALYSIS\s*\n(.+?)(?=## EXPANDED PROMPT|$)', result_text, re.DOTALL)
    if analysis_match:
        analysis = analysis_match.group(1).strip()

    # Extract expanded prompt
    prompt_match = re.search(r'## EXPANDED PROMPT\s*\n(.+?)(?=## METADATA|$)', result_text, re.DOTALL)
    if prompt_match:
        expanded_prompt = prompt_match.group(1).strip()
    else:
        # Fallback: use most of the response as the prompt
        expanded_prompt = result_text

    # Extract metadata
    metadata_match = re.search(r'## METADATA\s*\n(.+?)(?=## QUALITY|$)', result_text, re.DOTALL)
    if metadata_match:
        metadata_text = metadata_match.group(1)
        for line in metadata_text.split('\n'):
            if ':' in line:
                key, value = line.split(':', 1)
                key = key.strip().strip('-').strip()
                metadata[key.lower().replace(' ', '_')] = value.strip()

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

        if self.dry_run:
            # Dry run: generate placeholder
            analysis = "DRY RUN - No API call made"
            expanded_prompt = f"[DRY RUN] Expanded prompt for shot {shot.id}"
            metadata = {"aspect_ratio": shot.aspect_ratio, "style": shot.style}
            judgment = None
            passed = True
            iterations = 1
        else:
            analysis, expanded_prompt, metadata = expand_shot_with_ai(
                shot, self.system_prompt, self.context, self.llm_config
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
                        analysis, expanded_prompt, metadata = expand_shot_with_ai(
                            shot, revision_prompt, self.context, self.llm_config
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

    def process_all_shots(self, shots: List[Shot], target_shot_id: Optional[str] = None):
        """Process all shots or a specific shot.

        Uses concurrent processing when self.concurrent > 1.
        """
        if target_shot_id:
            shots = [s for s in shots if s.id == target_shot_id]
            if not shots:
                print(f"Shot {target_shot_id} not found!")
                return

        print(f"\n{'#'*60}")
        print(f"  PROMETHEUS DIRECTOR - Processing {len(shots)} shot(s)")
        print(f"{'#'*60}")
        print(f"  Project: {self.project_path.name}")
        print(f"  Model: {self.llm_config.model}")
        print(f"  Concurrency: {self.concurrent} parallel shots")
        print(f"  Dry Run: {self.dry_run}")
        print(f"  Reasoning: {'ENABLED' if self.enable_reasoning else 'DISABLED'}")

        total_shots = len(shots)
        start_time = time.time()

        # Start reasoning session for the batch
        if self.enable_reasoning:
            # Analyze the shot batch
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
                    f"Shot composition: {shot_summary}"
                ]
            )

            # Analyze the batch
            analysis = self.reasoning.analyze(
                f"Batch of {len(shots)} shots: {shot_summary}",
                goal="Understand shot distribution and plan expansion strategy"
            )
            print(f"\n  🔍 Batch Analysis: {analysis.conclusion[:80]}...")

        if self.concurrent > 1 and len(shots) > 1:
            # Concurrent processing
            self._process_shots_concurrent(shots, total_shots)
        else:
            # Sequential processing (original behavior)
            self._process_shots_sequential(shots, total_shots)

        elapsed = time.time() - start_time
        self.print_summary(elapsed)

    def _process_shots_sequential(self, shots: List[Shot], total_shots: int):
        """Process shots one at a time (original behavior)."""
        for i, shot in enumerate(shots, 1):
            self.process_shot(shot, shot_index=i, total_shots=total_shots)

            # Small delay between API calls
            if not self.dry_run and i < len(shots):
                time.sleep(1)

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

            # Save reasoning session
            reasoning_path = self.project_path / "inputs" / "script" / "DIRECTOR_REASONING.json"
            reasoning_path.parent.mkdir(parents=True, exist_ok=True)
            reasoning_path.write_text(json.dumps(session.to_dict(), indent=2), encoding="utf-8")
            print(f"  💾 Reasoning saved: DIRECTOR_REASONING.json")

        print(f"{'='*60}")

    def save_results(self, output_path: Path):
        """Save expanded prompts to Storyboard_Prompts.txt format."""
        if self.dry_run:
            print("\n[DRY RUN] Would save to:", output_path)
            return

        with open(output_path, 'w', encoding='utf-8') as f:
            f.write("=" * 80 + "\n")
            f.write("              STORYBOARD PROMPTS (PROMETHEUS DIRECTOR ENHANCED)\n")
            f.write("=" * 80 + "\n\n")
            f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")

            if self.context.get("style_guide"):
                f.write(f"Style Reference: {self.context['style_guide'][:200]}...\n\n")

            f.write("=" * 80 + "\n\n")

            for result in self.results:
                f.write(f"SHOT {result.shot.id} | {result.shot.title}\n")
                f.write("-" * 80 + "\n")
                f.write("Prompt:\n")
                f.write(result.expanded_prompt + "\n\n")

                f.write(f"Aspect Ratio: {result.metadata.get('aspect_ratio', result.shot.aspect_ratio)}\n")
                f.write(f"Mood: {result.metadata.get('mood', result.shot.mood)}\n")
                f.write(f"Colors: {result.metadata.get('color_palette', 'Not specified')}\n")
                f.write(f"Style: {result.metadata.get('style', result.shot.style)}\n")

                # Include quality judgment if available
                if result.judgment:
                    f.write(f"\n[Quality Score: {result.quality_score}/5 | ")
                    f.write(f"{'PASSED' if result.passed else 'NEEDS REVISION'} | ")
                    f.write(f"Iterations: {result.iterations}]\n")
                    if result.dimension_scores:
                        dims = " | ".join([f"{k}: {v}/5" for k, v in result.dimension_scores.items()])
                        f.write(f"[Dimensions: {dims}]\n")

                f.write("\n" + "-" * 80 + "\n\n")

        print(f"\n✓ Saved to: {output_path}")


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
    parser.add_argument("--input", choices=["beat", "prompts"], default="prompts",
                       help="Input source: 'beat' for Beat_Up.md, 'prompts' for Storyboard_Prompts.txt")
    parser.add_argument("--output", help="Output file path (default: overwrites Storyboard_Prompts.txt)")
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

    # Save results - default overwrites Storyboard_Prompts.txt
    output_path = Path(args.output) if args.output else (
        project_path / "inputs" / "script" / "Storyboard_Prompts.txt"
    )
    director.save_results(output_path)


if __name__ == "__main__":
    main()
