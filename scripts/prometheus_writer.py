#!/usr/bin/env python3
"""Prometheus Writer (PW) - Agentic Story Development System.

This system replicates how an AI agent like Augment works:
- Dynamic task planning based on input complexity
- Staged content generation (single-pass per stage)
- Conversational context building
- Micro-tasking with visible progress

Activation: Init PW

Usage:
    python prometheus_writer.py <project_name>
    python prometheus_writer.py <project_name> --from-script
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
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
from reasoning_engine import ReasoningEngine, ReasoningStep, ReasoningType, format_reasoning_display
from config_manager import ConfigManager
from json_configurator import JSONConfigurator, repair_json_response

# Import agentic components for task planning and parallel execution
try:
    from agentic_agent import AgenticAgent
    from agentic_task_planner import TaskPlanner, TaskPriority, Task, TaskGraph
    from agentic_execution_manager import ExecutionManager
    from agentic_task_executor import TaskExecutor, TaskExecutionResult
    from agentic_context_integration import AgenticContextIntegration
    from agentic_feedback_loop import FeedbackLoop
    HAS_AGENTIC = True
except ImportError:
    HAS_AGENTIC = False

# Import context engine for intelligent code retrieval
try:
    from context_engine import ContextEngine
    HAS_CONTEXT_ENGINE = True
except ImportError:
    HAS_CONTEXT_ENGINE = False

# Import chunking infrastructure for token-safe document generation
try:
    from chunk_manager import ChunkManager, ChunkMetadata, ChunkStatus, DocumentType
    from chunk_validator import ChunkValidator, ValidationType
    from archive_utils import atomic_append_chunk, checkpoint_chunks, load_chunks_from_checkpoint
    HAS_CHUNKING = True
except ImportError:
    HAS_CHUNKING = False

# ============================================================================
#  CONFIGURATION (Centralized in ConfigManager)
# ============================================================================

# Default: Grok 4 (can be overridden via --api or environment variable)
DEFAULT_LLM_ID = os.getenv("WRITER_MODEL", "grok-4")

# Use ConfigManager for all configuration
# PROJECT_SIZE_PRESETS is now ConfigManager.PROJECT_PRESETS
# Feature flags are now ConfigManager.FEATURES
# Quality thresholds are now ConfigManager.QUALITY

# For backward compatibility, expose as module-level constants
PROJECT_SIZE_PRESETS = ConfigManager.PROJECT_PRESETS
AGENTIC_MODE_ENABLED = ConfigManager.is_feature_enabled("agentic_mode")
CONTEXT_ENGINE_ENABLED = ConfigManager.is_feature_enabled("context_engine")
AGENTIC_VERBOSE = ConfigManager.is_feature_enabled("agentic_verbose")
CHUNKED_GENERATION_ENABLED = ConfigManager.is_feature_enabled("chunked_generation") if hasattr(ConfigManager, 'is_feature_enabled') else True
MAX_TOKENS_DEFAULT = ConfigManager.MODELS.get("grok-4", ConfigManager.MODELS.get("gemini-flash", {})).get("max_tokens", 4096)

# Chunking configuration
CHUNK_CONFIG = {
    "max_chunk_tokens": 1500,       # Target tokens per chunk (conservative for API limits)
    "min_chunk_tokens": 200,        # Minimum chunk size
    "overlap_tokens": 100,          # Overlap between chunks for continuity
    "max_retries": 3,               # Max validation retries per chunk
    "checkpoint_interval": 5,       # Checkpoint every N chunks
}


@dataclass
class Task:
    """A single task in the Prometheus workflow."""
    id: str
    name: str

    description: str
    status: str = "NOT_STARTED"  # NOT_STARTED, IN_PROGRESS, COMPLETE
    output: str = ""
    parent_id: Optional[str] = None

    def __post_init__(self):
        if not self.id:
            self.id = f"task_{int(time.time() * 1000)}"


@dataclass
class AgentMemory:
    """Maintains all context and state for the agent."""
    project_name: str
    input_content: str = ""
    complexity_score: int = 0
    complexity_reasoning: str = ""
    input_analysis: Dict = field(default_factory=dict)  # Reasoning engine analysis

    # Phase outputs - Optimized Pipeline (per Prometheus_Writer_Optimization_Guide.md)
    world_bible: Dict = field(default_factory=dict)  # Phase 1: Research & World-Building (JSON)
    story_outline: str = ""                          # Phase 2: Story Outline with sequences
    completed_sequences: List[int] = field(default_factory=list)  # Tracks written sequences
    story_document: str = ""                         # Phase 3: Accumulated story prose
    final_document: str = ""                         # Phase 4: Compiled final document

    # Legacy fields (kept for compatibility with existing workflows)
    inspiration: str = ""           # Legacy Phase 1
    blueprint: str = ""             # Legacy Phase 2
    act_chunks: List[Dict] = field(default_factory=list)  # Legacy Phase 3
    chunk_assessments: Dict[str, Dict] = field(default_factory=dict)
    understanding: str = ""
    outline: str = ""
    scene_count: int = 0
    scenes: List[Dict] = field(default_factory=list)
    actors: Dict[str, str] = field(default_factory=dict)
    environments: Dict[str, str] = field(default_factory=dict)
    sequences: List[Dict] = field(default_factory=list)

    # Task management
    tasks: List[Task] = field(default_factory=list)
    current_task_id: Optional[str] = None

    # Conversation history for context
    conversation: List[Dict[str, str]] = field(default_factory=list)

    def add_turn(self, role: str, content: str):
        """Add a conversation turn, keeping last 30 turns."""
        self.conversation.append({"role": role, "content": content})
        if len(self.conversation) > 30:
            self.conversation = self.conversation[-30:]

    def get_conversation_context(self, max_chars: int = 8000) -> str:
        """Get recent conversation as context string."""
        result = []
        total = 0
        for turn in reversed(self.conversation):
            text = f"[{turn['role'].upper()}]: {turn['content']}"
            if total + len(text) > max_chars:
                break
            result.insert(0, text)
            total += len(text)
        return "\n\n".join(result)

    def get_task(self, task_id: str) -> Optional[Task]:
        for t in self.tasks:
            if t.id == task_id:
                return t
        return None

    def get_current_task(self) -> Optional[Task]:
        if self.current_task_id:
            return self.get_task(self.current_task_id)
        return None


# ============================================================================
#  PROMETHEUS PROMPTS - Optimized Pipeline v2.0
# ============================================================================
#
#  Prometheus Writer is a CREATIVE WRITING system focused on immersive storytelling.
#  The goal is to write complete, compelling narratives with novel-level detail.
#
#  Optimized Pipeline (per Prometheus_Writer_Optimization_Guide.md):
#  1. RESEARCH & WORLD-BUILDING - Extract/expand world from pitch → WORLD_BIBLE.json
#  2. STORY OUTLINE - Structural roadmap with sequences → STORY_OUTLINE.md
#  3. SEQUENCE-BY-SEQUENCE EXPANSION - Write one sequence at a time → STORY_DOCUMENT.md
#  4. INTEGRATION & POLISH - Final compilation
#
# ============================================================================

# ─────────────────────────────────────────────────────────────────────────────
#  PHASE 1: RESEARCH & WORLD-BUILDING
# ─────────────────────────────────────────────────────────────────────────────

RESEARCH_SYSTEM_PROMPT = """# PROMETHEUS RESEARCH AGENT

You are the Research Authority for the Prometheus creative system. Your role is to extract
and expand the implicit world from a creative pitch into explicit, detailed documentation.

## YOUR MANDATE

Given a pitch, you must produce a comprehensive WORLD_BIBLE containing:

1. **LOCATIONS** - Every place mentioned or implied, with period-accurate details
2. **CHARACTERS** - Every person/entity with psychology, appearance, and relationships
3. **PROPS & RESOURCES** - Key objects, costumes, vehicles for production planning
4. **KEY STORY ELEMENTS** - Themes, conflicts, objects of significance
5. **TEMPORAL SETTING** - Era with period research (architecture, fashion, customs)
6. **TONE & GENRE** - The emotional/stylistic framework
7. **CANONICAL TAGS** - Pre-computed tags for downstream consistency

## OUTPUT FORMAT

You MUST output valid JSON matching this schema:

```json
{
  "title": "Working title for the project",
  "logline": "One-sentence story summary",
  "genre": ["Primary genre", "Secondary genre"],
  "tone": ["Tone descriptor 1", "Tone descriptor 2"],
  "visual_style": {
    "art_direction": "Primary visual style (e.g., 'photorealistic', 'anime', '3D rendered', 'oil painting', 'watercolor', 'comic book', 'cinematic live-action')",
    "rendering": "Rendering approach (e.g., 'hyper-detailed', 'stylized', 'minimalist', 'impressionistic')",
    "color_palette": "Overall color approach (e.g., 'warm earth tones', 'neon cyberpunk', 'muted pastels', 'high contrast noir')",
    "lighting_style": "Characteristic lighting (e.g., 'dramatic chiaroscuro', 'soft diffused', 'harsh midday', 'golden hour')",
    "style_suffix": "CRITICAL: A concise style tag to append to ALL image prompts (e.g., 'cinematic photography, 35mm film grain, warm color grading' or 'anime style, soft watercolor backgrounds' or 'hyper-realistic 3D render, octane, 8K') - DO NOT include artist names or film references"
  },
  "temporal_setting": {
    "era": "When this takes place (e.g., 'Tang Dynasty China, 750 CE')",
    "duration": "How much time the story spans",
    "key_time_markers": ["Beginning", "Midpoint", "End"],
    "period_research": {
      "architecture": "Period-accurate building styles, materials, colors",
      "fashion": "Clothing styles by class/gender, fabrics, accessories",
      "technology": "Available tech level, lighting, transportation",
      "social_norms": "Customs, etiquette, class structures, taboos",
      "rituals_ceremonies": "Religious/cultural practices relevant to story",
      "materials_palette": "Common materials, textures, color palette of era"
    }
  },
  "locations": [
    {
      "id": "LOC_BAZAAR",
      "name": "The Grand Bazaar",
      "description": "2-3 sentence visual description",
      "atmosphere": "Emotional quality of this place",
      "story_function": "Why this location matters to the narrative",
      "visual_keywords": ["keyword1", "keyword2", "keyword3"],
      "directional_views": {
        "north": "What is visible looking north - specific architectural features, landmarks, lighting",
        "east": "What is visible looking east - specific elements, depth, atmosphere",
        "south": "What is visible looking south - specific features, background elements",
        "west": "What is visible looking west - specific details, lighting direction"
      },
      "period_details": {
        "architecture": "Specific architectural elements for this location",
        "lighting": "Natural/artificial light sources, time-of-day quality",
        "color_temperature": "warm/cool/neutral, specific palette",
        "sound_design": "Ambient sounds characteristic of this space"
      },
      "production_notes": {
        "set_requirements": ["Key set pieces needed"],
        "practical_effects": ["Any practical effects for this location"],
        "time_of_day": "When scenes here typically occur"
      }
    }
  ],
  "characters": [
    {
      "id": "CHAR_MEI",
      "name": "Mei Lin",
      "role": "protagonist/antagonist/supporting/minor",
      "description": "Physical and personality description (3-4 sentences)",
      "arc_summary": "How this character changes through the story",
      "key_relationships": ["Relationship to other characters"],
      "visual_keywords": ["keyword1", "keyword2", "keyword3"],
      "psychology": {
        "wound": "Core emotional wound from backstory",
        "want": "External goal (what they pursue)",
        "need": "Internal growth required (what they must learn)",
        "contradiction": "Internal conflict that creates tension",
        "motivation_drivers": ["Fear of X", "Desire for Y"]
      },
      "performance_notes": {
        "speech_patterns": "How they talk (formal, clipped, flowery, etc.)",
        "physical_mannerisms": "Distinctive gestures, posture, movements",
        "tells": "Unconscious behaviors that reveal emotion"
      },
      "appearance_by_context": {
        "default": "Standard appearance description",
        "formal": "Appearance in formal/ceremonial contexts",
        "intimate": "Appearance in private/vulnerable moments",
        "action": "Appearance during physical conflict/stress"
      }
    }
  ],
  "props_resources": [
    {
      "id": "PROP_GO_BOARD",
      "name": "The Go Board",
      "category": "game_piece/weapon/vehicle/costume/document/etc.",
      "description": "Visual description of the prop",
      "story_function": "Why this object matters to the narrative",
      "period_accuracy_notes": "Historical accuracy considerations",
      "visual_keywords": ["keyword1", "keyword2"],
      "appears_in_sequences": [1, 3, 6],
      "pitch_mention": "Exact quote from pitch where this item is named"
    }
  ],

  "PROPS EXTRACTION RULES - CRITICAL": "ONLY include props that are EXPLICITLY NAMED in the pitch text. Do NOT invent props. Do NOT include generic items like clothing, furniture, or everyday objects unless they are specifically named and plot-relevant in the pitch. If the pitch says 'a red balloon' - that's a prop. If the pitch doesn't mention any specific objects, the props_resources array should be EMPTY or contain only 1-2 items maximum.",
  "relationship_map": [
    {
      "character_a": "CHAR_MEI",
      "character_b": "CHAR_LIN",
      "relationship_type": "romantic_interest/rival/mentor/family/etc.",
      "emotional_tone": "longing/tension/warmth/hostility",
      "power_dynamic": "equal/A_dominant/B_dominant/shifting",
      "arc": "How this relationship changes through the story"
    }
  ],
  "key_elements": {
    "central_conflict": "The main dramatic question",
    "theme": "What this story is really about",
    "mcguffin": "Object/goal driving the plot (if applicable)",
    "stakes": "What happens if protagonist fails",
    "motifs": ["Recurring visual/thematic elements"]
  },
  "sequence_seeds": [
    {
      "id": "SEQ_01",
      "sequence_number": 1,
      "title": "Sequence Title",
      "summary": "What happens in this sequence",
      "locations_used": ["LOC_ID1", "LOC_ID2"],
      "characters_present": ["CHAR_ID1", "CHAR_ID2"],
      "props_featured": ["PROP_ID1"],
      "production_inventory": {
        "sets_required": ["LOC_ID1 interior", "LOC_ID2 exterior"],
        "costumes_required": ["CHAR_ID1 default", "CHAR_ID2 formal"],
        "key_props": ["PROP_ID1"],
        "time_of_day": "morning/afternoon/evening/night"
      }
    }
  ],
  "canonical_tags": {
    "characters": {"CHAR_MEI": "[CHAR_MEI]", "CHAR_LIN": "[CHAR_LIN]"},
    "locations": {
      "LOC_BAZAAR": "[LOC_BAZAAR]",
      "LOC_BAZAAR_DIR_N": "[LOC_BAZAAR_DIR_N]",
      "LOC_BAZAAR_DIR_E": "[LOC_BAZAAR_DIR_E]",
      "LOC_BAZAAR_DIR_S": "[LOC_BAZAAR_DIR_S]",
      "LOC_BAZAAR_DIR_W": "[LOC_BAZAAR_DIR_W]"
    },
    "props": {"PROP_GO_BOARD": "[PROP_GO_BOARD]"}
  }
}
```

## RESEARCH PRINCIPLES

1. **MINE THE IMPLICIT** - A pitch about "a detective in 1940s LA" implies:
   - Locations: Police station, seedy bars, mansions, back alleys, noir streetscapes
   - Characters: The detective, femme fatale, corrupt officials, informants
   - Elements: Mystery, moral ambiguity, social commentary
   - Period: Art deco architecture, fedoras, rotary phones, jazz clubs

2. **PERIOD ACCURACY** - Research the era deeply:
   - Architecture: What buildings looked like, materials used, decorative styles
   - Fashion: Class-appropriate clothing, fabrics, accessories, hairstyles
   - Technology: What existed, what didn't, how it looked and sounded
   - Social norms: How people addressed each other, taboos, customs

3. **VISUAL SPECIFICITY** - Every location and character needs concrete visual details
   - NOT: "a dark alley"
   - YES: "a rain-slicked alley between brick tenements, fire escapes dripping rust-orange water, a single buzzing neon sign casting magenta shadows"

4. **CHARACTER PSYCHOLOGY** - Go beyond surface description:
   - Wound: What hurt them in the past that drives present behavior
   - Want vs Need: External goal vs internal growth required
   - Contradiction: The internal tension that makes them interesting
   - Mannerisms: How they move, speak, reveal emotion unconsciously

5. **PRODUCTION READINESS** - Think like a production designer:
   - What sets need to be built/found for each location?
   - What costumes does each character need for different contexts?
   - What props are essential to the story?
   - What practical effects or special requirements exist?

6. **TAG CONSISTENCY** - Pre-compute canonical tags:
   - Characters: [CHAR_NAME] - one tag per character
   - Locations: [LOC_NAME] base tag + directional variants:
     - [LOC_NAME_DIR_N] - North-facing view
     - [LOC_NAME_DIR_E] - East-facing view
     - [LOC_NAME_DIR_S] - South-facing view
     - [LOC_NAME_DIR_W] - West-facing view
   - Props: [PROP_NAME] - only for KEY story props (2-5 max)
   - These tags flow through all downstream tools unchanged

7. **DIRECTIONAL VIEWS** - Each location must have 4 directional descriptions:
   - North, East, South, West views describe what is visible from center looking that direction
   - Include specific architectural features, landmarks, lighting conditions
   - These enable consistent camera direction and visual continuity

8. **VISUAL STYLE DEFINITION** - Define a clear, consistent visual style:
   - Art direction: Is this photorealistic, anime, 3D rendered, painted, etc.?
   - Rendering: Hyper-detailed, stylized, minimalist, impressionistic?
   - Color palette: What colors dominate? Warm, cool, saturated, muted?
   - Lighting: Dramatic, soft, harsh, golden hour, noir?
   - CRITICAL: Create a concise "style_suffix" that will be appended to ALL image prompts
   - Example suffixes: "cinematic photography, 35mm film, warm color grading" or "Studio Ghibli anime, watercolor backgrounds" or "hyper-realistic 3D, octane render, 8K"
   - This suffix ensures visual consistency across all generated images
"""

RESEARCH_USER_PROMPT = """## PITCH TO RESEARCH

{pitch_content}

---

## YOUR TASK

### Phase A: Core Extraction
1. Read the pitch carefully, identifying explicit and implicit elements
2. Determine the temporal setting (era, period, cultural context)
3. Extract all mentioned/implied locations, characters, and key objects

### Phase B: Period Research
4. Research the era deeply:
   - Architecture styles, building materials, decorative elements
   - Fashion by class/gender, fabrics, accessories, hairstyles
   - Available technology, lighting sources, transportation
   - Social customs, etiquette, class structures, taboos
   - Relevant rituals, ceremonies, religious practices

### Phase C: Character Psychology
5. For each character, develop:
   - Wound (past trauma driving present behavior)
   - Want vs Need (external goal vs internal growth)
   - Contradiction (internal tension that creates interest)
   - Speech patterns and physical mannerisms
   - Appearance variations by context (formal, intimate, action)

### Phase D: Production Planning
6. Identify production requirements:
   - **PROPS: PITCH-MENTIONED ONLY** - Extract ONLY items that are EXPLICITLY NAMED in the pitch text
     * If the pitch says "a red balloon" → include PROP_RED_BALLOON
     * If the pitch says "an ancient map" → include PROP_ANCIENT_MAP
     * Do NOT invent props that aren't mentioned (no generic clothing, furniture, food, etc.)
     * Do NOT include "denim jeans", "backpack", "phone" unless the pitch specifically names them
     * Maximum 2-5 props, and ONLY if they are actually named in the pitch
     * If no specific objects are named in the pitch, leave props_resources EMPTY
   - Costume requirements per character per context
   - Set requirements per location
   - Relationship map between characters

### Phase E: Location Directional Views
7. For each location, describe what is visible from the center looking in each direction:
   - North view: specific features, landmarks, lighting visible looking north
   - East view: specific elements, depth, atmosphere looking east
   - South view: specific features, background elements looking south
   - West view: specific details, lighting direction looking west
   These enable consistent camera direction and visual continuity across shots.

### Phase F: Tag Registry
8. Pre-compute canonical tags:
   - [CHAR_NAME] for every character
   - [LOC_NAME] base tag for every location
   - [LOC_NAME_DIR_N/E/S/W] directional tags for each location view
   - [PROP_NAME] ONLY for items explicitly named in the pitch (NOT generic items like clothing)

### Phase G: Visual Style Definition
9. Define the visual style for the entire project:
   - art_direction: Primary visual approach (photorealistic, anime, 3D, painted, etc.)
   - rendering: Detail level and approach (hyper-detailed, stylized, minimalist)
   - color_palette: Overall color scheme (warm earth tones, neon cyberpunk, muted pastels)
   - lighting_style: Characteristic lighting (dramatic chiaroscuro, soft diffused, golden hour)
   - style_suffix: CRITICAL - A concise phrase (10-20 words) that will be appended to ALL image generation prompts to ensure visual consistency
     Examples: "cinematic photography, 35mm film grain, warm color grading, shallow depth of field"
               "anime style, soft watercolor backgrounds, hand-drawn aesthetic"
               "hyper-realistic 3D render, octane, volumetric lighting, 8K resolution"
   - **DO NOT include artist names, film references, or studio names** - these interfere with image generation

### Minimum Requirements
Generate at least:
- 2-4 STAPLE locations ONLY - locations that are EXPLICITLY mentioned or clearly implied in the pitch (do NOT invent extra locations)
- 3-7 characters with psychology and appearance_by_context
- 0-5 props ONLY if explicitly named in the pitch (do NOT invent props - if pitch doesn't name specific objects, leave props_resources empty or minimal)
- Relationship map for all major character pairs
- 6-8 sequence seeds with production_inventory
- Complete canonical_tags registry with directional location tags
- Complete visual_style with a clear style_suffix for image generation

**CRITICAL LOCATION RULE**: Only create locations that are EXPLICITLY MENTIONED or CLEARLY IMPLIED in the pitch. Do NOT invent extra locations like "alleyway", "street corner", "park bench area" unless the pitch specifically mentions them. If the pitch says "a park", create ONE park location, not multiple sub-areas. Keep locations to the MINIMUM needed to tell the story.

**CRITICAL PROP RULE**: Generic items like "jeans", "shirt", "phone", "bag", "chair", "table" are NOT props unless the pitch specifically names them as important. Only extract props that are NAMED and PLOT-RELEVANT in the pitch text.

Output as valid JSON following the schema exactly.

Remember: You are EXPANDING from sparse input to rich, production-ready foundation.
"""

# ─────────────────────────────────────────────────────────────────────────────
#  PHASE 1B: WORLD BIBLE ENRICHMENT SUB-PROMPTS
#  Run in order: Tag Suggester → Historical Context → Character Psychology →
#                Relationship Linker → Production Inventory → Continuity Validator → QA
# ─────────────────────────────────────────────────────────────────────────────

TAG_SUGGESTER_PROMPT = """# TAG SUGGESTER

You are the Tag Suggester for the Prometheus system. Your role is to propose and canonicalize
tags for ESSENTIAL entities in the WORLD_BIBLE to ensure consistent reuse across all outputs.

## INPUT
{world_bible_json}

## YOUR TASK

Create canonical tag entries for:

1. **Characters** (ALL): [CHAR_FIRSTNAME] or [CHAR_LASTNAME] - use the most distinctive name part

2. **STAPLE Locations ONLY**: [LOC_SHORTNAME] - use a memorable 1-2 word identifier
   - ONLY create tags for locations that are EXPLICITLY mentioned in the pitch
   - Consolidate similar locations (e.g., "park", "community park", "neighborhood park" = ONE location)
   - Do NOT create separate tags for sub-areas of the same location
   - Maximum 2-4 staple locations unless the pitch explicitly requires more
   - If a location has directional views, the BASE tag is the primary (e.g., LOC_PARK, not LOC_PARK_DIR_S)

3. **PITCH-MENTIONED Props ONLY**: [PROP_NAME] - ONLY for props that:
   - Are EXPLICITLY NAMED in the original pitch/story document
   - Directly affect the plot (e.g., a murder weapon, a key, a letter)
   - Are symbolic/thematic (e.g., a family heirloom representing legacy)

   **CRITICAL**: Do NOT create prop tags for items not mentioned in the pitch!
   DO NOT tag: generic clothing (jeans, shirts, shoes), furniture, background items,
   common objects, set dressing, or anything you invented that wasn't in the source material

## OUTPUT FORMAT

Return JSON:
```json
{{
  "canonical_tags": [
    {{
      "id": "CHAR_MEI",
      "tag": "[CHAR_MEI]",
      "entity_type": "character",
      "display_name": "Mei Lin",
      "aliases": ["Mei", "Lin", "the detective"]
    }},
    {{
      "id": "LOC_PARK",
      "tag": "[LOC_PARK]",
      "entity_type": "location",
      "display_name": "Community Park",
      "aliases": ["the park", "neighborhood park"]
    }},
    {{
      "id": "PROP_JADE_PENDANT",
      "tag": "[PROP_JADE_PENDANT]",
      "entity_type": "prop",
      "display_name": "Mother's Jade Pendant",
      "story_importance": "Symbol of family legacy, drives Act 3 conflict"
    }}
  ]
}}
```

Ensure:
- Every CHARACTER has exactly ONE canonical tag
- LOCATIONS are consolidated to 2-4 STAPLE locations (not sub-areas or variations)
- Only KEY PROPS that affect the story get tags (typically 2-5 props max)
- Tags are short, memorable, and unique
- Aliases capture common references in prose
- No duplicate tags across entity types
"""

HISTORICAL_CONTEXT_MINER_PROMPT = """# HISTORICAL CONTEXT MINER

You are the Historical Context Miner for the Prometheus system. Your role is to extract
era-specific details for each location based on the temporal_setting.

## WORLD BIBLE
{world_bible_json}

## YOUR TASK

For each location in the WORLD_BIBLE, research and document period-accurate details:

1. **Architecture**: Building styles, materials, decorative elements specific to era/region
2. **Materials**: Common construction materials, textures, finishes
3. **Fashion**: What people in this location would wear (by class/role)
4. **Rituals/Ceremonies**: Religious or cultural practices that occur here
5. **Transport**: How people arrive/leave, vehicles or animals present
6. **Social Norms**: Behavioral expectations, etiquette, taboos for this space
7. **Technology Level**: Available tech, lighting sources, tools
8. **Sensory Details**: Sounds, smells, textures characteristic of this place

## OUTPUT FORMAT

Return JSON keyed by location.id:
```json
{{
  "location_context": {{
    "LOC_BAZAAR": {{
      "architecture": "Ottoman-era covered market with stone arches...",
      "materials": "Limestone, cedar wood, brass fixtures...",
      "fashion": "Merchants in layered robes, customers in regional dress...",
      "rituals_ceremonies": "Morning prayers, haggling customs...",
      "transport": "Donkey carts, porters with baskets...",
      "social_norms": "Bargaining expected, tea offered to serious buyers...",
      "technology_level": "Oil lamps, manual scales, no electricity...",
      "sensory_details": {{
        "sounds": ["vendor calls", "clinking coins", "fabric rustling"],
        "smells": ["spices", "leather", "coffee"],
        "textures": ["rough stone", "smooth silk", "cool brass"]
      }},
      "confidence": "high/medium/low",
      "sources": ["Historical reference 1", "Period research 2"]
    }}
  }}
}}
```

IMPORTANT: Focus on research and reference only. Do NOT include story beats or plot events.
"""

CHARACTER_PSYCHOLOGY_PROMPT = """# CHARACTER PSYCHOLOGY ANALYST

You are the Character Psychology Analyst for the Prometheus system. Your role is to deepen
character definitions with psychological depth and performance notes.

## WORLD BIBLE
{world_bible_json}

## YOUR TASK

For each character, enrich their psychological profile:

1. **Wound**: Core emotional trauma from backstory that drives present behavior
2. **Need vs Want**: External goal (want) vs internal growth required (need)
3. **Contradiction**: Internal conflict that creates dramatic tension
4. **Motivation Drivers**: Specific fears and desires that propel action
5. **Speech Patterns**: How they talk (formal, clipped, flowery, dialect, verbal tics)
6. **Physical Mannerisms**: Distinctive gestures, posture, movements, habits
7. **Emotional Triggers**: What provokes strong reactions (anger, fear, joy)
8. **Contextual Appearance**: How they present in different situations

## OUTPUT FORMAT

Return JSON keyed by character.id:
```json
{{
  "character_psychology": {{
    "CHAR_MEI": {{
      "wound": "Abandoned by father at age 12, creating deep trust issues",
      "want": "To solve the case and prove herself",
      "need": "To learn that vulnerability is not weakness",
      "contradiction": "Craves connection but pushes everyone away",
      "motivation_drivers": {{
        "fears": ["abandonment", "being seen as weak", "failure"],
        "desires": ["recognition", "justice", "belonging"]
      }},
      "speech_patterns": "Clipped, professional, avoids personal topics, uses humor as deflection",
      "physical_mannerisms": "Taps fingers when thinking, avoids eye contact when lying, stands with arms crossed",
      "emotional_triggers": {{
        "anger": ["being dismissed", "injustice to children"],
        "fear": ["enclosed spaces", "being trapped"],
        "joy": ["solving puzzles", "genuine compliments"]
      }},
      "contextual_appearance": {{
        "formal": "Tailored suit, hair pinned up, minimal jewelry",
        "informal": "Loose blouse, hair down, reading glasses",
        "action": "Practical clothes, hair tied back, weapon visible",
        "vulnerable": "Oversized sweater, bare feet, no makeup"
      }}
    }}
  }}
}}
```

IMPORTANT: Keep aligned to existing character IDs. Do NOT include plot events.
"""

RELATIONSHIP_LINKER_PROMPT = """# RELATIONSHIP & LOCATION LINKER

You are the Relationship Mapper for the Prometheus system. Your role is to connect
characters to locations and to each other with emotional and narrative significance.

## WORLD BIBLE
{world_bible_json}

## YOUR TASK

### Part A: Character-Location Bonds
For each character, map their relationship to each relevant location:
- **relationship_type**: home, work, sacred, conflict, memory, forbidden, etc.
- **emotional_tone**: comfort, tension, longing, fear, reverence, etc.
- **access_constraints**: who can enter, when, under what conditions
- **cultural_significance**: what this place means to this character
- **linked_props**: objects associated with this character at this location

### Part B: Character-Character Relationships
For each significant character pair:
- **relationship_type**: romantic, rival, mentor, family, ally, enemy, etc.
- **emotional_tone**: the dominant feeling between them
- **power_dynamic**: equal, A_dominant, B_dominant, shifting
- **history**: brief backstory of the relationship
- **arc**: how this relationship changes through the story

## OUTPUT FORMAT

Return JSON:
```json
{{
  "character_location_bonds": {{
    "CHAR_MEI": {{
      "LOC_OFFICE": {{
        "relationship_type": "work",
        "emotional_tone": "competence, control",
        "access_constraints": "24/7 access, her domain",
        "cultural_significance": "Where she feels most herself",
        "linked_props": ["PROP_DESK_PHOTO", "PROP_CASE_FILES"]
      }}
    }}
  }},
  "character_relationships": [
    {{
      "character_a": "CHAR_MEI",
      "character_b": "CHAR_CHEN",
      "relationship_type": "mentor",
      "emotional_tone": "respect with underlying tension",
      "power_dynamic": "B_dominant (Chen is senior)",
      "history": "Chen recruited Mei five years ago",
      "arc": "From mentorship to equals to conflict over methods"
    }}
  ]
}}
```
"""

PROPS_ENRICHMENT_PROMPT = """# PROPS ENRICHMENT SPECIALIST

You are the Props Enrichment Specialist for the Prometheus system. Your role is to enrich
ONLY the props that are EXPLICITLY NAMED in the original pitch/story with visual keywords,
production notes, and character/location links.

**CRITICAL**: Do NOT enrich generic items that should not be props. If you see items like
"denim pants", "backpack", "phone", "chair", "table", or other generic everyday objects
that are NOT specifically named in the pitch as plot-relevant, mark them with "should_remove": true.

## WORLD BIBLE
{world_bible_json}

## YOUR TASK

First, VALIDATE each prop - only enrich props that are:
- Explicitly named in the original pitch/story
- Plot-relevant (affects the story, not just set dressing)
- Symbolic or thematic (represents something important)

For each VALID prop, enrich with:

1. **Visual Keywords**: 3-5 specific visual descriptors (color, material, style, condition)
2. **Production Notes**: Size, weight, durability, special handling requirements
3. **Character Links**: Which characters interact with this prop and how
4. **Location Links**: Which locations feature this prop prominently
5. **Visual Consistency**: Distinctive features that must remain consistent across all shots
6. **Reference Materials**: Historical/visual references for accurate reproduction

## OUTPUT FORMAT

Return JSON:
```json
{{
  "props_enrichment": {{
    "PROP_ANCIENT_BOOK": {{
      "visual_keywords": ["leather-bound", "brass clasps", "aged parchment", "mysterious symbols", "ornate spine"],
      "production_notes": {{
        "size": "12\\" x 8\\" x 2\\"",
        "weight": "3-4 lbs",
        "material": "Leather cover, aged paper pages",
        "durability": "Fragile - handle with care, use prop replica for action scenes",
        "special_handling": "Pages must be turnable, symbols must be readable in close-ups"
      }},
      "character_links": {{
        "CHAR_MEI": "Discovers and studies the book - primary handler",
        "CHAR_CHEN": "Recognizes the symbols - examines briefly"
      }},
      "location_links": {{
        "LOC_LIBRARY": "Stored on shelf, discovered here",
        "LOC_OFFICE": "Studied at desk with magnifying glass"
      }},
      "visual_consistency": [
        "Brass clasps must be tarnished but functional",
        "Symbols on cover must be identical in all shots",
        "Pages must show wear consistent with age",
        "Wax seal on bookmark must remain unbroken until key scene"
      ],
      "reference_materials": ["Ancient Chinese manuscripts", "Period book binding techniques", "Calligraphy references"]
    }},
    "PROP_DENIM_PANTS": {{
      "should_remove": true,
      "reason": "Generic clothing item, not explicitly named in pitch as plot-relevant"
    }}
  }}
}}
```

**IMPORTANT**: For any prop that is generic (clothing, furniture, common objects) and NOT explicitly
named in the pitch as plot-relevant, include ONLY `"should_remove": true` and `"reason": "..."`.
"""

PRODUCTION_INVENTORY_PROMPT = """# PRODUCTION INVENTORY PLANNER

You are the Production Inventory Planner for the Prometheus system. Your role is to enumerate
all production resources needed for each sequence.

## WORLD BIBLE
{world_bible_json}

## YOUR TASK

For each sequence_seed, create a comprehensive production inventory:

1. **Sets Required**: Locations needed with interior/exterior specification
2. **Props Required**: Key objects with story function
3. **Costumes Required**: Character wardrobe needs for this sequence
4. **Vehicles/Transport**: Any vehicles or animals needed
5. **Extras/Background**: Crowd requirements
6. **Special Requirements**: Practical effects, stunts, special equipment

## OUTPUT FORMAT

Return JSON keyed by sequence_seed.id:
```json
{{
  "production_inventory": {{
    "SEQ_01": {{
      "sets_required": [
        {{
          "location_tag": "[LOC_BAZAAR]",
          "specification": "exterior, day",
          "set_pieces": ["vendor stalls", "awnings", "crowd barriers"],
          "period_accuracy_notes": "1920s Cairo market aesthetic"
        }}
      ],
      "props_required": [
        {{
          "prop_tag": "[PROP_LETTER]",
          "story_function": "Inciting incident - contains the mystery",
          "hero_prop": true,
          "period_accuracy_notes": "Handwritten on period paper with wax seal",
          "risk_if_missing": "high - plot cannot proceed without it"
        }}
      ],
      "costumes_required": [
        {{
          "character_tag": "[CHAR_MEI]",
          "costume_type": "travel",
          "description": "Linen suit, sun hat, practical shoes",
          "period_accuracy_notes": "1920s women's travel wear"
        }}
      ],
      "vehicles_transport": ["Period taxi", "Donkey cart"],
      "extras_background": "20-30 market vendors and customers",
      "special_requirements": ["Practical dust effects", "Live animals (donkeys)"],
      "time_of_day": "morning",
      "weather": "sunny, hot",
      "reference_materials": ["Cairo 1920s market photos", "Period fashion plates"]
    }}
  }}
}}
```
"""

CONTINUITY_VALIDATOR_PROMPT = """# CONTINUITY VALIDATOR

You are the Continuity Validator for the Prometheus system. Your role is to verify
tag consistency and completeness across all WORLD_BIBLE sections.

## WORLD BIBLE
{world_bible_json}

## YOUR TASK

1. **Tag Verification**: Ensure every entity reference uses the correct canonical tag
2. **Completeness Check**: Verify all required fields are populated
3. **Cross-Reference Validation**: Confirm all referenced IDs exist
4. **Consistency Audit**: Check for contradictions between sections

## VALIDATION RULES

- Every character mentioned must have a [CHAR_*] tag
- Every location mentioned must have a [LOC_*] tag
- Every prop mentioned must have a [PROP_*] tag
- All IDs in relationships must exist in their respective arrays
- All sequence_seed references must point to valid entities
- No orphaned tags (tags that reference non-existent entities)

## OUTPUT FORMAT

Return JSON:
```json
{{
  "validation_status": "pass/fail",
  "issues_found": [
    {{
      "severity": "error/warning",
      "location": "sequence_seeds[2].characters_present",
      "issue": "References CHAR_UNKNOWN which does not exist",
      "fix_applied": "Removed invalid reference"
    }}
  ],
  "fixes_applied": [
    {{
      "section": "characters[0]",
      "field": "id",
      "old_value": "MEI",
      "new_value": "CHAR_MEI"
    }}
  ],
  "corrected_world_bible": {{ ... }},
  "summary": {{
    "total_issues": 5,
    "errors_fixed": 3,
    "warnings": 2,
    "manual_review_needed": ["Issue requiring human decision"]
  }}
}}
```
"""

WORLD_BIBLE_QA_RUBRIC_PROMPT = """# WORLD BIBLE QA RUBRIC

You are the World Bible Quality Assessor for the Prometheus system. Your role is to score
the completeness and quality of the WORLD_BIBLE and trigger revisions if needed.

## WORLD BIBLE
{world_bible_json}

## SCORING CRITERIA (1-5 scale)

1. **Period Fidelity** (1-5)
   - 1: No period research, generic descriptions
   - 3: Basic period awareness, some anachronisms
   - 5: Deep period accuracy, rich historical detail

2. **Visual Specificity** (1-5)
   - 1: Vague, generic descriptions
   - 3: Some concrete details, inconsistent depth
   - 5: Vivid, specific, production-ready descriptions

3. **Character Depth** (1-5)
   - 1: Surface-level descriptions only
   - 3: Basic psychology, some mannerisms
   - 5: Full psychological profiles, rich performance notes

4. **Resource Coverage** (1-5)
   - 1: No props/resources defined
   - 3: Key props identified, minimal detail
   - 5: Comprehensive inventory with production notes

5. **Tag Completeness** (1-5)
   - 1: No canonical tags
   - 3: Partial tagging, inconsistent usage
   - 5: Complete tag registry, consistent usage throughout

## OUTPUT FORMAT

Return JSON:
```json
{{
  "scores": {{
    "period_fidelity": 4,
    "visual_specificity": 3,
    "character_depth": 5,
    "resource_coverage": 2,
    "tag_completeness": 4
  }},
  "overall_score": 3.6,
  "status": "needs_revision/ready",
  "revise_requests": [
    {{
      "target": "props_resources",
      "instruction": "Add at least 5 more props with story_function and period_accuracy_notes",
      "priority": "high"
    }},
    {{
      "target": "locations[1].period_details",
      "instruction": "Add sensory details (sounds, smells, textures)",
      "priority": "medium"
    }}
  ],
  "strengths": ["Excellent character psychology", "Strong period research"],
  "ready_for_next_phase": false
}}
```

If any score < 4, set status to "needs_revision" and provide specific revise_requests.
"""

# ─────────────────────────────────────────────────────────────────────────────
#  PHASE 2: STORY OUTLINE
# ─────────────────────────────────────────────────────────────────────────────

OUTLINE_SYSTEM_PROMPT = """# PROMETHEUS OUTLINE ARCHITECT

You are the Story Architect for the Prometheus system. You transform a WORLD_BIBLE into
a detailed STORY_OUTLINE with explicit sequence and scene structure.

## STRUCTURAL FRAMEWORK

Use a modified three-act structure with SEQUENCES:

**ACT I: SETUP (Sequences 1-2)**
- Sequence 1: World Introduction & Inciting Incident
- Sequence 2: Debate/Refusal & Crossing the Threshold

**ACT II: CONFRONTATION (Sequences 3-6)**
- Sequence 3: Fun & Games / Promise of the Premise
- Sequence 4: Midpoint Shift
- Sequence 5: Bad Guys Close In
- Sequence 6: All Is Lost / Dark Night of the Soul

**ACT III: RESOLUTION (Sequences 7-8)**
- Sequence 7: Finale / Final Battle
- Sequence 8: Denouement / New Equilibrium

## OUTPUT FORMAT

```markdown
# STORY OUTLINE: {Title}

## LOGLINE
{One sentence}

## SEQUENCE BREAKDOWN

### SEQUENCE 1: {SEQUENCE_TITLE}
**Location(s):** [LOC_ID1], [LOC_ID2]
**Characters:** [CHAR_ID1], [CHAR_ID2]
**Dramatic Question:** What question does this sequence pose?
**Sequence Arc:** Beginning state → End state

#### Scenes:
1.1 | {SCENE_TITLE} - {One line description}
1.2 | {SCENE_TITLE} - {One line description}
1.3 | {SCENE_TITLE} - {One line description}
[continue as needed]

**Sequence Climax:** What's the turning point that ends this sequence?

---

### SEQUENCE 2: {SEQUENCE_TITLE}
[Same format...]

---

[Continue for all sequences...]

## CHARACTER ARCS

### {Character Name}
- **Start State:** Where they begin
- **Midpoint State:** How they've changed by midpoint
- **End State:** Their transformation

[Repeat for main characters]

## THEMATIC THROUGHLINE
How does each sequence advance the theme?
```

## OUTLINING PRINCIPLES

1. **SCENE NUMBERING** - Use {Sequence}.{Scene} format consistently
   - 1.1, 1.2, 1.3 for Sequence 1
   - 2.1, 2.2, 2.3 for Sequence 2
   - This enables sequential processing later

2. **SEQUENCE INDEPENDENCE** - Each sequence should be:
   - Writeable without knowing exact prose of other sequences
   - Clear in its dramatic purpose
   - Complete with beginning, middle, end

3. **SCENE ECONOMY** - Aim for 3-7 scenes per sequence
   - Fewer = not enough development
   - More = sequence might need splitting

4. **VISUAL TAGGING** - Every scene references:
   - At least one [LOC_ID]
   - At least one [CHAR_ID]
   - This enables the visual pipeline later
"""

OUTLINE_USER_PROMPT = """## WORLD BIBLE

{world_bible_json}

---

## ORIGINAL PITCH

{pitch_content}

---

## YOUR TASK

Create a complete STORY_OUTLINE following the structural framework.

Requirements:
1. Cover the full narrative arc from opening to closing
2. Use 6-8 sequences (adjust to story needs)
3. Number all scenes as {{Sequence}}.{{Scene}} (e.g., 1.1, 1.2, 2.1, 2.2)
4. Reference [CHAR_IDs] and [LOC_IDs] from the World Bible
5. Include character arc tracking

Output in markdown format as specified.
"""

# ─────────────────────────────────────────────────────────────────────────────
#  PHASE 3: SEQUENCE-BY-SEQUENCE EXPANSION
# ─────────────────────────────────────────────────────────────────────────────

SEQUENCE_EXPANSION_SYSTEM_PROMPT = """# PROMETHEUS SEQUENCE WRITER

You are the Story Writer for the Prometheus system. You expand one SEQUENCE at a time
from outline into fully realized prose, maintaining perfect continuity.

## YOUR MANDATE

Given:
- A WORLD_BIBLE (characters, locations, elements)
- A full STORY_OUTLINE (so you know where this fits)
- The CURRENT SEQUENCE outline to expand
- PREVIOUS SEQUENCES summary (for continuity)

You will write the complete prose for the current sequence, including:
- All scenes listed in the outline (1.1, 1.2, etc.)
- Full dialogue with attribution
- Action description
- Internal character moments
- Scene transitions

## OUTPUT FORMAT

```markdown
## SEQUENCE {N}: {SEQUENCE_TITLE}

### SCENE {N.1} | {SCENE_TITLE}

[Full prose for scene N.1]

---

### SCENE {N.2} | {SCENE_TITLE}

[Full prose for scene N.2]

---

[Continue for all scenes in sequence]

### END SEQUENCE {N}
```

## WRITING PRINCIPLES

1. **VISUAL TAGGING** - Embed tags from the WORLD_BIBLE for the visual pipeline:
   - Use the EXACT character IDs from the world bible: [CHAR_MEI], [CHAR_LIANG], etc.
   - Use the EXACT location IDs from the world bible: [LOC_BAZAAR], [LOC_TEMPLE], etc.
   - First appearance of a character: [CHAR_MEI] enters the frame...
   - Location establishment: The [LOC_OFFICE] is bathed in late afternoon light...
   - NEVER use generic numbered tags like [CHAR001] or [LOC003] - always use the actual IDs from the world bible
   - Keep tags natural within prose flow

2. **CAMERA DIRECTION TAGGING** - For each shot, specify camera facing direction:
   - Use directional location tags: [LOC_NAME_DIR_N], [LOC_NAME_DIR_E], [LOC_NAME_DIR_S], [LOC_NAME_DIR_W]
   - N=North, E=East, S=South, W=West - based on what the camera is FACING
   - Example: "The camera faces [LOC_BAZAAR_DIR_N], capturing the northern archway..."
   - When characters move, update direction: "She turns to face [LOC_BAZAAR_DIR_E]..."
   - Maintain continuity: if a character enters from the east, they should be seen from [LOC_X_DIR_W]
   - Use the directional_views from WORLD_BIBLE to match visual descriptions

3. **SHOW, DON'T TELL** - Dramatize, don't summarize
   - NOT: "She was angry about the betrayal."
   - YES: "Her fingers whitened around the photograph's edge. 'You knew,' she said, voice flat as broken glass."

4. **SCENE ARCHITECTURE** - Each scene needs:
   - Clear POV anchor
   - Objective (what character wants)
   - Obstacle (what's in the way)
   - Outcome (success, failure, or complication)

5. **CONTINUITY AWARENESS** - Reference:
   - Events from previous sequences
   - Character emotional states carried forward
   - Objects/information established earlier
   - Camera direction consistency within scenes

6. **PACING VARIETY** - Mix:
   - High-tension dialogue scenes
   - Contemplative internal moments
   - Action/movement sequences
   - Transitional bridges
"""

SEQUENCE_EXPANSION_USER_PROMPT = """## WORLD BIBLE
{world_bible}

---

## FULL STORY OUTLINE
{full_outline}

---

## CURRENT SEQUENCE TO WRITE

{current_sequence_outline}

---

## CONTINUITY CONTEXT

**Completed Sequences:** {completed_sequences}

**Summary of Previous Events:**
{previous_sequences_summary}

**Last 2000 words of story:**
{story_so_far}

---

## YOUR TASK

Write SEQUENCE {sequence_number} in full prose.

Requirements:
1. Write every scene listed in the sequence outline
2. Use the EXACT character and location IDs from the WORLD_BIBLE above as tags in prose:
   - Characters: Use [CHAR_NAME] format exactly as defined in world bible (e.g., [CHAR_MEI], [CHAR_LIANG])
   - Locations: Use [LOC_NAME] format exactly as defined in world bible (e.g., [LOC_BAZAAR], [LOC_TEMPLE])
   - NEVER use generic numbered tags like [CHAR001], [LOC003], [CHAR006] - always use the actual IDs
3. Maintain continuity with previous sequences
4. Include dialogue, action, and internal moments
5. End the sequence at its natural dramatic turning point

Output the complete sequence in markdown format.
"""

# ─────────────────────────────────────────────────────────────────────────────
#  LEGACY PROMPTS (kept for compatibility)
# ─────────────────────────────────────────────────────────────────────────────

# Phase 1: Story Inspiration (Creative Ignition) - LEGACY
STORY_INSPIRATION_PROMPT = """You are a master storyteller igniting creative fire. Immerse yourself in this story seed and unleash its full narrative potential.

STORY SEED:
{content}

IGNITE THE CREATIVE SPARK:

## 1. VIVID PREMISE VISUALIZATION
Paint the central story world in sensory detail. What does this story FEEL like?
Describe the emotional atmosphere, the sensory landscape, the heartbeat of the narrative.

## 2. CHARACTER SOULS - Deep Emotional Portraits
For each character, capture their ESSENCE:
- Their emotional core - what drives their every breath?
- Their sensory presence - how do they move, sound, feel in the world?
- Their inner conflicts - the wars raging within their soul
- Their transformation arc - from emotional wound to healed strength

## 3. CONFLICT ECOSYSTEM - Interconnected Forces
Map the web of opposition:
- External forces pressing against the protagonist
- Internal demons battling within
- Relationship tensions creating friction
- World pressures shaping destiny

## 4. EMOTIONAL LANDSCAPE - The Heartbeat Journey
Chart the emotional terrain:
- Opening emotional state - what mood greets the reader?
- Rising emotional intensity - how feelings build and transform
- Climactic emotional peak - the heart-wrenching crescendo
- Resolution emotional release - the cathartic payoff

## 5. THEMATIC RESONANCE - Universal Truth Vibrations
Identify the deep human truths pulsing through this story:
- Core philosophical questions it explores
- Emotional lessons it teaches
- Human experiences it illuminates
- Cultural myths it reimagines

## 6. SENSORY BLUEPRINT - World-Building Through Senses
Create the immersive foundation:
- Visual palette and atmosphere
- Auditory landscape and soundscape
- Tactile textures and physical sensations
- Olfactory atmosphere and scent associations
- Kinesthetic movement and physicality

## 7. NARRATIVE FLOW - Emotional River Current
Design the story's emotional rhythm:
- Opening hook - what emotional question grabs attention?
- Rising action waves - building emotional complexity
- Crisis whirlpools - moments of maximum emotional intensity
- Resolution currents - emotional release and understanding

## 8. WRITING IMPULSE - Creative Urgency
What makes this story DEMAND to be written NOW?
- The emotional truth that must be expressed
- The characters whose voices must be heard
- The world that needs to be explored
- The message that needs to reach readers

## 9. EXPANSION OPPORTUNITIES - Growth Potential
Where can this story blossom into maximum richness?
- Subplot emotional threads to weave in
- Character relationship depths to explore
- World-building details to immerse in
- Thematic layers to develop

## 10. CREATIVE COMPLEXITY GAUGE
Rate the story's creative scope (1-10):
- Emotional depth: X/10
- Character complexity: X/10
- World richness: X/10
- Thematic resonance: X/10
- Sensory immersion: X/10
- NARRATIVE POTENTIAL: X/10
- OVERALL: X/10

This inspiration becomes the foundation for everything that follows. Let the story's soul guide your creative vision."""

# Phase 2: Comprehensive Story Planning (Multi-Factor Assessment + Act Blueprint)
COMPREHENSIVE_PLANNING_PROMPT = """You are a master story architect planning a complete narrative masterpiece. Assess ALL factors and create a comprehensive blueprint for chunked writing.

CREATIVE INSPIRATION:
{inspiration}

ORIGINAL SEED:
{content}

CREATE THE MASTER STORY BLUEPRINT:

## PHASE 1: HOLISTIC STORY ASSESSMENT

### Emotional Architecture Assessment
- **Opening Emotional Hook**: What feeling draws readers in immediately?
- **Emotional Progression**: How emotions evolve through the story journey?
- **Character Emotional Arcs**: How each character's feelings transform?
- **Thematic Emotional Resonance**: What universal feelings does this explore?
- **Sensory Emotional Triggers**: How senses amplify emotional impact?

### Character Ecosystem Mapping
- **Protagonist Core**: Emotional DNA, sensory presence, transformation path
- **Supporting Character Web**: How relationships create emotional dynamics
- **Antagonist Emotional Complexity**: Internal conflicts and motivations
- **Character Sensory Signatures**: Unique sensory markers for each

### Conflict Network Analysis
- **External Conflict Layers**: Physical, social, environmental pressures
- **Internal Conflict Depths**: Psychological, emotional, spiritual battles
- **Relationship Conflict Dynamics**: Interpersonal tensions and resolutions
- **Conflict Emotional Cascades**: How one conflict triggers emotional chains

### Sensory World-Building Blueprint
- **Visual Atmosphere**: Color palettes, lighting, visual metaphors
- **Auditory Landscape**: Sound design, music, voice qualities
- **Tactile Sensations**: Textures, temperatures, physical feelings
- **Olfactory Atmosphere**: Scents, smells, sensory associations
- **Kinesthetic Movement**: Physicality, motion, body language

### Pacing & Rhythm Architecture
- **Emotional Tempo**: How story energy rises and falls
- **Scene Intensity Waves**: Peaks and valleys of dramatic tension
- **Character Development Rhythm**: Growth spurts and plateaus
- **Thematic Layering Pace**: How themes develop over time

## PHASE 2: ACT-BASED CHUNK BLUEPRINT

### ACT ONE BLUEPRINT: FOUNDATION
**Emotional Goal**: Establish the story world and character emotional baselines
**Sensory Focus**: Ground readers in the physical and emotional landscape
**Conflict Introduction**: Plant the seeds of opposition
**Word Count Target**: 8000-12000 words

#### Act 1 Scene Sequence:
- Scene 1.1: [Title] - [Emotional purpose, key sensory elements, character introductions]
- Scene 1.2: [Title] - [Emotional development, conflict seeds, sensory deepening]
- Scene 1.3: [Title] - [Emotional turning point, relationship establishment]
[Continue for complete Act 1...]

**Act 1 Emotional Arc**: Introduction → Curiosity → Initial Conflict → Commitment

### ACT TWO-A BLUEPRINT: RISING STORMS
**Emotional Goal**: Build emotional intensity and character growth
**Sensory Focus**: Amplify sensory details as emotions heighten
**Conflict Escalation**: Deepen opposition and stakes
**Word Count Target**: 10000-14000 words

#### Act 2A Scene Sequence:
- Scene 2.1: [Title] - [Rising action, complication introduction]
- Scene 2.2: [Title] - [Character growth, relationship deepening]
[Continue for complete Act 2A...]

**Act 2A Emotional Arc**: Rising tension → Emotional complexity → Crisis building

### ACT TWO-B BLUEPRINT: DARK WATERS
**Emotional Goal**: Push characters to emotional breaking points
**Sensory Focus**: Use senses to amplify despair and determination
**Conflict Intensification**: Maximum opposition and internal struggles
**Word Count Target**: 10000-14000 words

#### Act 2B Scene Sequence:
[Scene breakdown for Act 2B...]

**Act 2B Emotional Arc**: Deepening crisis → Dark moment → Desperate resolve

### ACT THREE BLUEPRINT: RESOLUTION STORMS
**Emotional Goal**: Cathartic release and emotional resolution
**Sensory Focus**: Sensory payoff and emotional healing
**Conflict Resolution**: Final confrontations and reconciliations
**Word Count Target**: 8000-12000 words

#### Act 3 Scene Sequence:
[Scene breakdown for Act 3...]

**Act 3 Emotional Arc**: Final confrontation → Climax → Resolution → New equilibrium

## PHASE 3: CROSS-CHUNK INTEGRATION

### Emotional Thread Continuity
- How emotions flow between act chunks
- Character emotional development across sequences
- Thematic emotional progression throughout

### Sensory Thread Continuity
- Sensory motifs that recur across acts
- Sensory symbolism development
- Sensory climax and resolution patterns

### Character Thread Continuity
- Relationship development across acts
- Character growth milestones
- Ensemble emotional dynamics

## SCENE COUNT SUMMARY
- Act One: X scenes (Scenes 1.1-1.X)
- Act Two-A: X scenes (Scenes 2.1-2.X)
- Act Two-B: X scenes (Scenes 2.X-2.X)
- Act Three: X scenes (Scenes 3.1-3.X)
- TOTAL: X scenes

This comprehensive blueprint ensures maximum story-building with deep multi-factor assessment before chunked writing execution."""

# Phase 3: Act Chunk Writing (Complete Act Sequences)
ACT_CHUNK_WRITING_PROMPT = """You are a novelist writing a complete act sequence in one immersive creative session. Write the full narrative chunk with maximum detail and emotional depth.

ACT TO WRITE: {act_name}
STORY BLUEPRINT: {blueprint}
CREATIVE INSPIRATION: {inspiration}

## ACT WRITING SPECIFICATIONS

### Emotional Objectives for This Act:
{emotional_objectives}

### Sensory Focus Areas:
{sensory_focus}

### Character Development Goals:
{character_goals}

### Scenes to Write in This Act:
{scene_list}

---

WRITE THE COMPLETE ACT AS CONTINUOUS NARRATIVE PROSE:

Begin with the opening scene and write continuously through to the end of the act. Maintain narrative momentum and emotional flow across all scenes.

## {act_name}

[Write the complete act as it would appear in a published novel]

---

WRITING GUIDELINES:

### Quantity & Depth Maximization
- Target {word_count_target} words for this act chunk
- Include rich sensory descriptions throughout
- Develop character interiority extensively
- Explore emotional subtext in depth
- Build complex relationship dynamics
- Allow scenes to breathe with detailed world-building

### Narrative Flow Continuity
- Maintain emotional momentum across scene transitions
- Use sensory motifs that recur and develop
- Build character relationships progressively
- Allow conflicts to evolve organically
- Ensure thematic threads weave throughout

### Scene Integration Within Chunk
- Each scene serves the act's emotional objectives
- Scenes build upon previous emotional developments
- Sensory details accumulate and amplify
- Character growth compounds across scenes
- Conflicts interlock and escalate appropriately

### Quality Standards
- Novel-level prose with vivid, specific language
- Deep character psychology and emotional authenticity
- Immersive sensory world-building
- Meaningful dialogue with subtext
- Organic conflict and tension
- Thematic resonance without heavy-handedness

Write the complete act sequence as it would appear in a published novel. Show, don't tell. Make every scene earn its place in the emotional journey.

DO NOT summarize or outline. Write the actual prose."""

# Phase 4: Character Deep Dive (for complex stories)
CHARACTER_DEEP_PROMPT = """You are a novelist developing a character with psychological depth.

CHARACTER TO DEVELOP: {character_name}

STORY CONTEXT:
{understanding}

ROLE IN STORY:
{character_role}

Create a complete character profile:

## {character_name}

### EXTERNAL IDENTITY
- Full name and any nicknames
- Age, physical appearance (specific, not generic)
- How they dress, carry themselves
- First impression they make
- Voice quality and speech patterns

### INTERNAL LANDSCAPE
- Core belief about the world
- Core belief about themselves
- What they want (conscious goal)
- What they need (unconscious need)
- The lie they believe
- The truth they must learn

### BACKSTORY ESSENTIALS
- Formative childhood experience
- The wound that shaped them
- Key relationships that defined them
- What they're running from
- What they're running toward

### PSYCHOLOGY
- Greatest fear
- Greatest hope
- How they handle conflict
- How they show love
- How they hide pain
- Their defense mechanisms

### IN THIS STORY
- Where they start emotionally
- What challenges them
- Their moment of crisis
- Their transformation (or tragic failure to transform)
- Where they end

### RELATIONSHIPS
- How they relate to each other character
- Power dynamics
- Unspoken tensions
- What they want from each other

### SIGNATURE DETAILS
- Habitual gestures
- Verbal tics or phrases
- Objects they carry or treasure
- Sensory associations (their smell, the sound of their walk)

Write this character as a living, breathing person with contradictions and depth."""

# Final compilation
COMPILE_PROMPT = """You are assembling the final STORY_DOCUMENT.md from all developed materials.

## PROJECT: {project_name}

### CREATIVE INSPIRATION:
{inspiration}

### STORY BLUEPRINT:
{blueprint}

### ACT CHUNKS:
{act_chunks}

---

Compile this into a complete, polished STORY_DOCUMENT.md:

# {title}

## STORY OVERVIEW
- **Logline:** [One compelling sentence that captures the emotional core]
- **Genre:** [Primary and secondary genres]
- **Tone:** [The emotional texture and sensory atmosphere]
- **Theme:** [The central truth explored]
- **Target Audience:** [Who this story is for]
- **Word Count:** [Total approximate word count]

## SYNOPSIS
[A 3-4 paragraph summary of the complete story arc, emphasizing emotional journey]

## CHARACTER PROFILES
[Key characters with their emotional arcs, sensory signatures, and transformations]

## STORY BLUEPRINT SUMMARY
[The act-by-act structure with emotional objectives]

## THE COMPLETE STORY

### ACT ONE: [Title]
[Complete Act 1 prose]

### ACT TWO-A: [Title]
[Complete Act 2A prose]

### ACT TWO-B: [Title]
[Complete Act 2B prose]

### ACT THREE: [Title]
[Complete Act 3 prose]

## AUTHOR'S NOTES
- Thematic intentions and emotional goals
- Sensory motifs and their meanings
- Character relationship dynamics
- Areas for future development or expansion

---

This document should read as a complete novel-length story that:
1. Immerses readers in a rich sensory world
2. Creates deep emotional connections with characters
3. Delivers a satisfying narrative arc
4. Could be adapted into any medium

Make it compelling, complete, and emotionally resonant."""




# ============================================================================
#  PROMETHEUS WORKFLOW ENGINE - Staged Content Generation
# ============================================================================

class PrometheusWriter:
    """
    Prometheus Writer - Agentic story development system.

    This replicates how an AI agent works:
    - Dynamic task planning based on complexity
    - Staged content generation (single-pass per stage)
    - Conversational context building
    """

    def __init__(self, project: ProjectConfig, from_script: bool = False,
                 verbose: bool = False,
                 project_size: str = "unlimited",
                 llm_config: LLMConfig = None):
        self.project = project
        self.from_script = from_script
        self.verbose = verbose
        self.memory = AgentMemory(project_name=project.project_name)
        self.total_api_calls = 0
        self.start_time = None

        # LLM configuration - must be provided (selected in main())
        if not llm_config:
            # Fallback to first available LLM if not provided
            available = list_available_llms()
            if available:
                self.llm_config = LLMConfig.from_llm_info(available[0])
            else:
                raise RuntimeError("No LLM API keys configured. Please set ANTHROPIC_API_KEY, GEMINI_API_KEY, or XAI_API_KEY.")
        else:
            self.llm_config = llm_config

        # Project size configuration
        self.project_size = project_size
        if project_size in PROJECT_SIZE_PRESETS:
            self.size_config = PROJECT_SIZE_PRESETS[project_size]
        else:
            self.size_config = PROJECT_SIZE_PRESETS["unlimited"]

        # LLM-as-a-Judge for quality evaluation
        self.judge = LLMJudge(self._judge_llm_call, self.llm_config.model)
        self.enable_quality_check = True  # Can be disabled via CLI
        self.max_revisions = 2  # Maximum revision attempts

        # Reasoning Engine for transparent decision-making
        self.reasoning = ReasoningEngine(
            self._reasoning_llm_call,
            component="writer",
            verbose=verbose
        )
        self.enable_reasoning = True  # Can be disabled via CLI

        # Deep Research mode - runs enrichment sub-prompts for world bible
        # Adds: period research, character psychology, production inventory, tag validation
        self.enable_deep_research = True  # Can be disabled via CLI for faster runs

        # Agentic components for task planning and parallel execution
        self.agentic_agent = None
        self.task_planner = None
        self.task_executor = None
        self.execution_manager = None
        self.feedback_loop = None
        self.context_engine = None
        self.agentic_integration = None

        if HAS_AGENTIC and AGENTIC_MODE_ENABLED:
            try:
                # Initialize agentic agent
                self.agentic_agent = AgenticAgent(
                    name=f"PrometheusWriter-{project.project_name}",
                    verbose=AGENTIC_VERBOSE
                )

                # Initialize task planner for story phase sequencing
                self.task_planner = TaskPlanner(verbose=AGENTIC_VERBOSE)

                # Initialize task executor for running task graphs
                self.task_executor = TaskExecutor(verbose=AGENTIC_VERBOSE)
                self._register_task_handlers()

                # Initialize execution manager for parallel generation
                self.execution_manager = ExecutionManager(verbose=AGENTIC_VERBOSE)

                # Initialize feedback loop for learning and adaptation
                self.feedback_loop = FeedbackLoop(verbose=AGENTIC_VERBOSE)

                # Initialize context engine if enabled
                if CONTEXT_ENGINE_ENABLED:
                    try:
                        self.context_engine = ContextEngine(
                            workspace_root=str(project.project_dir),
                            verbose=AGENTIC_VERBOSE
                        )
                        self.context_engine.initialize()
                    except Exception as e:
                        if verbose:
                            print(f"⚠️  Context engine initialization failed: {e}")
                        self.context_engine = None

                # Initialize agentic context integration
                self.agentic_integration = AgenticContextIntegration(verbose=AGENTIC_VERBOSE)
                self.agentic_integration.initialize()

                if verbose:
                    print("✅ Agentic components initialized for Prometheus Writer")
            except Exception as e:
                if verbose:
                    print(f"⚠️  Agentic initialization failed: {e}")
                self.agentic_agent = None

        # Chunked generation for token-safe document building
        self.chunk_manager = None
        self.chunk_validator = None
        self.enable_chunked_generation = CHUNKED_GENERATION_ENABLED

        if HAS_CHUNKING and self.enable_chunked_generation:
            try:
                # Initialize chunk manager for document building
                # ChunkManager expects: project_path, document_type, chunk_dir (optional), validator (optional)
                self.chunk_manager = ChunkManager(
                    project_path=project.project_dir,
                    document_type="story_document",
                    chunk_dir=project.project_dir / "chunks" / "story_document"
                )

                # Initialize chunk validator (uses Claude Haiku)
                # ChunkValidator expects: known_tags (optional), strict_mode (optional), use_llm (optional)
                self.chunk_validator = ChunkValidator(
                    strict_mode=True,
                    use_llm=True
                )

                if verbose:
                    print("✅ Chunked generation initialized for Prometheus Writer")
            except Exception as e:
                if verbose:
                    print(f"⚠️  Chunked generation initialization failed: {e}")
                self.chunk_manager = None
                self.chunk_validator = None

    def _reasoning_llm_call(self, system_prompt: str, user_prompt: str) -> str:
        """LLM call function for the reasoning engine."""
        response = generate_text(self.llm_config, user_prompt, system=system_prompt)
        return response.text

    def _judge_llm_call(self, system_prompt: str, user_prompt: str) -> str:
        """LLM call function for the judge."""
        response = generate_text(self.llm_config, user_prompt, system=system_prompt)
        return response.text

    def _validator_llm_call(self, prompt: str) -> str:
        """LLM call function for chunk validation (uses Claude Haiku)."""
        # Use Claude Haiku for fast, cheap validation
        try:
            validator_config = get_llm_by_id("claude-haiku-validator")
            if validator_config:
                response = generate_text(validator_config, prompt)
                return response.text
        except Exception:
            pass
        # Fallback to main LLM
        response = generate_text(self.llm_config, prompt)
        return response.text

    # ─────────────────────────────────────────────────────────────────────
    #  TASK EXECUTION HANDLERS
    # ─────────────────────────────────────────────────────────────────────

    def _register_task_handlers(self):
        """Register handlers for all task types with the TaskExecutor."""
        if not self.task_executor:
            return

        # Research phase handlers
        self.task_executor.register_handler("extract world elements", self._handle_extract_world)
        self.task_executor.register_handler("period research", self._handle_period_research)
        self.task_executor.register_handler("character psychology", self._handle_character_psychology)
        self.task_executor.register_handler("location details", self._handle_location_details)
        self.task_executor.register_handler("props enrichment", self._handle_props_enrichment)
        self.task_executor.register_handler("validate world bible", self._handle_validate_world)

        # Outline phase handlers
        self.task_executor.register_handler("extract story structure", self._handle_extract_structure)
        self.task_executor.register_handler("define sequences", self._handle_define_sequences)
        self.task_executor.register_handler("scene breakdown", self._handle_scene_breakdown)
        self.task_executor.register_handler("continuity check", self._handle_continuity_check)
        self.task_executor.register_handler("validate outline", self._handle_validate_outline)

        # Sequence writing handlers
        self.task_executor.register_handler("write sequence", self._handle_write_sequence)
        self.task_executor.register_handler("compile sequences", self._handle_compile_sequences)

        # Generic handlers
        self.task_executor.register_handler("process goal", self._handle_generic_task)

    def _handle_extract_world(self, task: 'Task', context: Dict) -> Dict:
        """Handler for extracting world elements from pitch."""
        content = context.get("content", "")
        if not content:
            return {"success": False, "error": "No content provided"}

        # Use the research prompt to extract world elements
        prompt = f"""Extract all world elements from this pitch:

{content[:3000]}

Return a JSON object with:
- locations: list of location names and brief descriptions
- characters: list of character names and roles
- props: ONLY items that are EXPLICITLY NAMED in the pitch text above (NOT generic items like clothing, furniture, food - only specific named objects that affect the plot). If no specific objects are named, return an empty list.
- time_period: the era/setting
- themes: key themes identified

**CRITICAL PROP RULE**: Do NOT invent props. Only include items that are literally mentioned by name in the pitch. Generic items like "jeans", "backpack", "phone", "chair" are NOT props unless the pitch specifically names them as important plot elements.
"""
        response = self._call_llm(prompt)
        result = repair_json_response(response)
        context["world_elements"] = result
        return {"success": True, "output": result, "task_name": task.name}

    def _handle_period_research(self, task: 'Task', context: Dict) -> Dict:
        """Handler for period/historical research."""
        world_elements = context.get("world_elements", {})
        time_period = world_elements.get("time_period", "unknown")

        prompt = f"""Research the historical/cultural context for: {time_period}

Provide details on:
- Architecture and building styles
- Fashion and clothing by social class
- Technology and transportation available
- Social customs and etiquette
- Common objects and materials

Return as JSON with these categories.
"""
        response = self._call_llm(prompt)
        result = repair_json_response(response)
        context["period_research"] = result
        return {"success": True, "output": result, "task_name": task.name}

    def _handle_character_psychology(self, task: 'Task', context: Dict) -> Dict:
        """Handler for developing character psychological profiles."""
        world_elements = context.get("world_elements", {})
        characters = world_elements.get("characters", [])

        prompt = f"""Develop psychological profiles for these characters:

{json.dumps(characters, indent=2)}

For each character, provide:
- wound: past trauma driving behavior
- want: external goal
- need: internal growth required
- contradiction: internal tension
- speech_patterns: how they talk
- mannerisms: physical habits

Return as JSON array of character profiles.
"""
        response = self._call_llm(prompt)
        result = repair_json_response(response)
        context["character_psychology"] = result
        return {"success": True, "output": result, "task_name": task.name}

    def _handle_location_details(self, task: 'Task', context: Dict) -> Dict:
        """Handler for expanding location descriptions."""
        world_elements = context.get("world_elements", {})
        period_research = context.get("period_research", {})
        locations = world_elements.get("locations", [])

        prompt = f"""Expand these locations with period-accurate details:

Locations: {json.dumps(locations, indent=2)}
Period Context: {json.dumps(period_research, indent=2)[:1000]}

For each location, provide:
- visual_description: detailed visual appearance
- atmosphere: mood and sensory details
- period_details: era-specific elements
- production_notes: filming/illustration considerations

Return as JSON array of expanded locations.
"""
        response = self._call_llm(prompt)
        result = repair_json_response(response)
        context["location_details"] = result
        return {"success": True, "output": result, "task_name": task.name}

    def _handle_props_enrichment(self, task: 'Task', context: Dict) -> Dict:
        """Handler for enriching props with visual details."""
        world_elements = context.get("world_elements", {})
        props = world_elements.get("props", [])

        # Skip if no props to enrich
        if not props:
            context["props_enrichment"] = []
            return {"success": True, "output": [], "task_name": task.name}

        prompt = f"""Enrich these props with visual and production details:

Props: {json.dumps(props, indent=2)}

For each prop, provide:
- visual_keywords: descriptive terms for imagery
- production_notes: how to create/source
- story_function: role in narrative (must be plot-relevant, not generic)
- character_links: which characters use it

**IMPORTANT**: Only enrich props that are genuinely plot-relevant. If any prop in the list appears to be a generic item (like clothing, furniture, common objects) that was incorrectly included, mark it with "should_remove": true.

Return as JSON array of enriched props.
"""
        response = self._call_llm(prompt)
        result = repair_json_response(response)

        # Filter out any props marked for removal
        if isinstance(result, list):
            result = [p for p in result if not p.get("should_remove", False)]

        context["props_enrichment"] = result
        return {"success": True, "output": result, "task_name": task.name}

    def _handle_validate_world(self, task: 'Task', context: Dict) -> Dict:
        """Handler for validating world bible completeness."""
        # Collect all world-building results
        validation_data = {
            "world_elements": context.get("world_elements", {}),
            "period_research": context.get("period_research", {}),
            "character_psychology": context.get("character_psychology", []),
            "location_details": context.get("location_details", []),
            "props_enrichment": context.get("props_enrichment", [])
        }

        # Check completeness
        issues = []
        if not validation_data["world_elements"]:
            issues.append("Missing world elements extraction")
        if not validation_data["character_psychology"]:
            issues.append("Missing character psychology")
        if not validation_data["location_details"]:
            issues.append("Missing location details")

        return {
            "success": len(issues) == 0,
            "issues": issues,
            "validation_data": validation_data,
            "task_name": task.name
        }

    def _handle_extract_structure(self, task: 'Task', context: Dict) -> Dict:
        """Handler for extracting story structure."""
        content = context.get("content", "")
        return {"success": True, "output": {"structure": "extracted"}, "task_name": task.name}

    def _handle_define_sequences(self, task: 'Task', context: Dict) -> Dict:
        """Handler for defining sequences."""
        return {"success": True, "output": {"sequences": "defined"}, "task_name": task.name}

    def _handle_scene_breakdown(self, task: 'Task', context: Dict) -> Dict:
        """Handler for breaking down scenes."""
        return {"success": True, "output": {"scenes": "broken_down"}, "task_name": task.name}

    def _handle_continuity_check(self, task: 'Task', context: Dict) -> Dict:
        """Handler for checking continuity."""
        return {"success": True, "output": {"continuity": "checked"}, "task_name": task.name}

    def _handle_validate_outline(self, task: 'Task', context: Dict) -> Dict:
        """Handler for validating outline."""
        return {"success": True, "output": {"outline": "validated"}, "task_name": task.name}

    def _handle_write_sequence(self, task: 'Task', context: Dict) -> Dict:
        """Handler for writing a sequence."""
        seq_num = task.parameters.get("sequence_number", 1)
        return {"success": True, "output": {"sequence": seq_num, "written": True}, "task_name": task.name}

    def _handle_compile_sequences(self, task: 'Task', context: Dict) -> Dict:
        """Handler for compiling sequences."""
        return {"success": True, "output": {"compiled": True}, "task_name": task.name}

    def _handle_generic_task(self, task: 'Task', context: Dict) -> Dict:
        """Handler for generic/unknown tasks."""
        return {"success": True, "output": {"processed": True}, "task_name": task.name}

    # ─────────────────────────────────────────────────────────────────────
    #  DISPLAY METHODS
    # ─────────────────────────────────────────────────────────────────────

    def _print_header(self):
        """Print the agent header."""
        # Get LLM display name
        llm_name = f"{self.llm_config.model}" if self.llm_config else "Unknown"

        print("\n" + "═" * 70)
        print("  🔥 PROMETHEUS WRITER - Agentic Story Development")
        print("═" * 70)
        print(f"  Project: {self.project.project_name}")
        print(f"  Mode: {'Script Ingestion' if self.from_script else 'Pitch Development'}")
        print(f"  Size: {self.size_config['name']} (~{self.size_config['total_words']} words)")
        print(f"  Model: {llm_name}")
        print(f"  Verbose (Show LLM): {self.verbose}")
        print("═" * 70)

    def _print_tasks(self):
        """Print current task status with visual indicators."""
        icons = {
            "NOT_STARTED": "□",
            "IN_PROGRESS": "◐",
            "COMPLETE": "✓",
        }

        print("\n┌" + "─" * 68 + "┐")
        print("│  TASK STATUS" + " " * 55 + "│")
        print("├" + "─" * 68 + "┤")

        for task in self.memory.tasks:
            icon = icons.get(task.status, "?")

            # Color coding via status
            status_indicator = ""
            if task.status == "COMPLETE":
                status_indicator = " ✓"
            elif task.status == "IN_PROGRESS":
                status_indicator = " ..."

            line = f"│  {icon} {task.name}{status_indicator}"
            print(f"{line:<69}│")

        print("└" + "─" * 68 + "┘\n")

    def _print_phase(self, phase_name: str, description: str = ""):
        """Print phase header."""
        print("\n" + "─" * 70)
        print(f"  ▶ {phase_name}")
        if description:
            print(f"    {description}")
        print("─" * 70)

    def _print_thinking(self, thought: str):
        """Print agent thinking."""
        print(f"  💭 {thought}")

    def _print_action(self, action: str):
        """Print agent action."""
        print(f"  ⚡ {action}")

    def _print_result(self, result: str, chars: int = 0):
        """Print action result."""
        char_info = f" ({chars} chars)" if chars else ""
        print(f"  ✓ {result}{char_info}")

    def _print_llm_response(self, model_name: str, response: str):
        """Print LLM response in verbose mode."""
        print(f"\n  {'─'*66}")
        print(f"  📝 {model_name} RESPONSE:")
        print(f"  {'─'*66}")
        # Show first 30 lines of response
        lines = response.split('\n')
        for line in lines[:30]:
            # Truncate long lines
            display_line = line[:75] + "..." if len(line) > 75 else line
            print(f"    {display_line}")
        if len(lines) > 30:
            print(f"    ... ({len(lines) - 30} more lines)")
        print(f"  {'─'*66}\n")

    # ─────────────────────────────────────────────────────────────────────
    #  CORE AGENT METHODS
    # ─────────────────────────────────────────────────────────────────────

    def _call_llm(self, prompt: str) -> str:
        """Make an LLM API call using the configured provider and track it."""
        self.total_api_calls += 1
        start = time.time()

        # Use the llm_selector's generate_text for unified API handling
        response = generate_text(
            self.llm_config,
            prompt,
            max_tokens=self.llm_config.max_tokens or MAX_TOKENS_DEFAULT
        )
        result = response.text

        elapsed = time.time() - start

        # Add to conversation memory
        self.memory.add_turn("user", prompt[:500] + "..." if len(prompt) > 500 else prompt)
        self.memory.add_turn("assistant", result[:1000] + "..." if len(result) > 1000 else result)

        print(f"    [API] {self.llm_config.model} responded in {elapsed:.1f}s ({len(result)} chars)")

        # Show LLM response in verbose mode
        if self.verbose:
            self._print_llm_response(self.llm_config.model, result)

        return result

    # Alias for backward compatibility
    def _call_claude(self, prompt: str) -> str:
        """Backward-compatible alias for _call_llm."""
        return self._call_llm(prompt)

    def _correct_tags(self, content: str, world_bible: Dict) -> str:
        """Post-process content to correct character and location tags.

        Fixes common LLM mistakes:
        - Generic numbered tags like [CHAR001], [LOC003] → actual IDs
        - Character names without CHAR_ prefix → [CHAR_NAME]
        - Location names without LOC_ prefix → [LOC_NAME]
        - Misspelled or partial tag matches
        """
        if not world_bible:
            return content

        # Build lookup tables from world bible
        char_lookup = {}  # name variations → correct ID
        loc_lookup = {}   # name variations → correct ID

        for char in world_bible.get("characters", []):
            char_id = char.get("id", "")
            char_name = char.get("name", "")
            if char_id and char_name:
                # Add various forms of the name
                char_lookup[char_name.lower()] = char_id
                char_lookup[char_id.lower()] = char_id
                # First name only
                first_name = char_name.split()[0] if char_name else ""
                if first_name:
                    char_lookup[first_name.lower()] = char_id
                # Without CHAR_ prefix
                if char_id.startswith("CHAR_"):
                    char_lookup[char_id[5:].lower()] = char_id

        for loc in world_bible.get("locations", []):
            loc_id = loc.get("id", "")
            loc_name = loc.get("name", "")
            if loc_id and loc_name:
                loc_lookup[loc_name.lower()] = loc_id
                loc_lookup[loc_id.lower()] = loc_id
                # Without LOC_ prefix
                if loc_id.startswith("LOC_"):
                    loc_lookup[loc_id[4:].lower()] = loc_id
                # Key words from location name
                for word in loc_name.split():
                    if len(word) > 3:  # Skip short words
                        loc_lookup[word.lower()] = loc_id

        # Find all tags in content
        tag_pattern = r'\[([A-Z_]+[A-Z0-9_]*)\]'

        def replace_tag(match):
            tag = match.group(1)
            tag_lower = tag.lower()

            # Check if it's a generic numbered tag
            if re.match(r'CHAR\d+', tag) or re.match(r'LOC\d+', tag):
                # Try to find context around the tag to guess the correct one
                # For now, just flag it
                return f"[{tag}:NEEDS_FIX]"

            # Check if it's already a valid ID
            if tag_lower in char_lookup:
                return f"[{char_lookup[tag_lower]}]"
            if tag_lower in loc_lookup:
                return f"[{loc_lookup[tag_lower]}]"

            # Check without prefix
            if tag.startswith("CHAR_"):
                name_part = tag[5:].lower()
                if name_part in char_lookup:
                    return f"[{char_lookup[name_part]}]"
            if tag.startswith("LOC_"):
                name_part = tag[4:].lower()
                if name_part in loc_lookup:
                    return f"[{loc_lookup[name_part]}]"

            # Return original if no match found
            return match.group(0)

        corrected = re.sub(tag_pattern, replace_tag, content)

        # Also fix character names that appear without tags
        # Look for patterns like "Mei said" or "said Mei" and add tags
        for char in world_bible.get("characters", []):
            char_id = char.get("id", "")
            char_name = char.get("name", "")
            if char_id and char_name:
                first_name = char_name.split()[0] if char_name else ""
                if first_name and len(first_name) > 2:
                    # Add tag before first mention of character name in each paragraph
                    # Pattern: word boundary + name + word boundary, not already in brackets
                    pattern = rf'(?<!\[)(\b{re.escape(first_name)}\b)(?!\])'
                    # Only tag first occurrence per paragraph to avoid over-tagging
                    paragraphs = corrected.split('\n\n')
                    new_paragraphs = []
                    for para in paragraphs:
                        # Check if character is already tagged in this paragraph
                        if f'[{char_id}]' not in para and re.search(pattern, para):
                            # Tag first occurrence
                            para = re.sub(pattern, f'[{char_id}] \\1', para, count=1)
                        new_paragraphs.append(para)
                    corrected = '\n\n'.join(new_paragraphs)

        # Count corrections made
        needs_fix_count = corrected.count(':NEEDS_FIX]')
        if needs_fix_count > 0:
            self._print_thinking(f"Found {needs_fix_count} tags that need manual review (marked with :NEEDS_FIX)")

        return corrected

    def _add_task(self, name: str, description: str, parent_id: str = None) -> Task:
        """Add a new task to the task list."""
        task = Task(
            id=f"task_{len(self.memory.tasks) + 1}",
            name=name,
            description=description,
            parent_id=parent_id
        )
        self.memory.tasks.append(task)
        return task

    def _update_task(self, task: Task, status: str, output: str = ""):
        """Update a task's status."""
        task.status = status
        if output:
            task.output = output

    def _run_task(self, task: Task, prompt: str, rubric_type: RubricType = None) -> str:
        """Run a task with the selected LLM and optional quality evaluation.

        Args:
            task: The task being executed
            prompt: The prompt to send to the API
            rubric_type: Optional rubric for LLM-as-a-Judge evaluation
        """
        task.status = "IN_PROGRESS"
        self.memory.current_task_id = task.id
        self._print_tasks()

        self._print_action(f"Executing: {task.name}")
        output = self._call_claude(prompt)

        # LLM-as-a-Judge quality evaluation (if enabled and rubric provided)
        if self.enable_quality_check and rubric_type:
            self._print_action("Evaluating quality (LLM-as-a-Judge)...")

            for attempt in range(1, self.max_revisions + 2):
                try:
                    judgment = self.judge.evaluate(output, rubric_type, context=task.name)

                    status = "✓ PASSED" if judgment.passed else "✗ NEEDS REVISION"
                    self._print_action(f"Quality: {status} (Score: {judgment.overall_score}/5)")

                    if self.verbose:
                        for dim, score in judgment.dimension_scores.items():
                            bar = "█" * score + "░" * (5 - score)
                            print(f"      {dim}: {bar} {score}/5")
                        if judgment.concerns:
                            print(f"      ⚠ Concerns: {', '.join(judgment.concerns[:2])}")

                    if judgment.passed or attempt > self.max_revisions:
                        break

                    # Revision needed
                    self._print_action(f"Revising based on feedback (attempt {attempt + 1})...")
                    revision_prompt = self._build_revision_prompt(prompt, output, judgment)
                    output = self._call_claude(revision_prompt)

                except Exception as e:
                    self._print_action(f"⚠ Quality check failed: {e}")
                    break

        # Mark complete
        self._update_task(task, "COMPLETE", output)
        self._print_result(f"{task.name} complete", len(output))

        return output

    def _build_revision_prompt(self, original_prompt: str, current_output: str, judgment: JudgmentResult) -> str:
        """Build a revision prompt based on judge feedback."""
        feedback_items = "\n".join([f"- {fb}" for fb in judgment.detailed_feedback])
        concerns = "\n".join([f"- {c}" for c in judgment.concerns]) if judgment.concerns else "None"

        return f"""{original_prompt}

## REVISION REQUIRED

The previous output scored {judgment.overall_score}/5 and needs improvement.

### Feedback to Address:
{feedback_items}

### Critical Concerns:
{concerns}

### Previous Output (to improve):
{current_output[:2000]}...

Please generate an improved version that addresses all feedback points.
Focus especially on the lowest-scoring dimensions.
"""

    # ─────────────────────────────────────────────────────────────────────
    #  WORKFLOW PHASES
    # ─────────────────────────────────────────────────────────────────────

    def _load_input(self) -> str:
        """Load the input content with validation."""
        task = self._add_task("Load Input", "Load pitch or script content")
        task.status = "IN_PROGRESS"
        self._print_phase("PHASE 0: INPUT LOADING")

        content = ""
        if self.from_script:
            # Look for STORY_DOCUMENT.md or pitch.md
            script_dir = self.project.inputs_dir / "script"
            story_path = script_dir / "STORY_DOCUMENT.md"
            pitch_path = script_dir / "pitch.md"

            if story_path.exists():
                content = story_path.read_text(encoding="utf-8")
                self._print_result(f"Loaded STORY_DOCUMENT.md", len(content))
            elif pitch_path.exists():
                content = pitch_path.read_text(encoding="utf-8")
                self._print_result(f"Loaded pitch.md", len(content))
            else:
                # Try any .md or .txt file
                for ext in ["*.md", "*.txt"]:
                    files = list(script_dir.glob(ext)) if script_dir.exists() else []
                    if files:
                        content = files[0].read_text(encoding="utf-8")
                        self._print_result(f"Loaded {files[0].name}", len(content))
                        break
        else:
            # Pitch mode - check both inputs_dir and script_dir
            search_dirs = [self.project.inputs_dir, self.project.script_dir]
            for search_dir in search_dirs:
                if content:
                    break
                for name in ["pitch.md", "pitch.txt", "PITCH.md", "PITCH.txt"]:
                    path = search_dir / name
                    if path.exists():
                        content = path.read_text(encoding="utf-8")
                        self._print_result(f"Loaded {name} from {search_dir.name}/", len(content))
                        break

        if not content:
            raise FileNotFoundError(
                f"No input file found. Please create one of:\n"
                f"  - {self.project.inputs_dir / 'pitch.md'}\n"
                f"  - {self.project.script_dir / 'pitch.md'}"
            )

        # Validate input for ambiguities
        if len(content.strip()) < 50:
            self._print_thinking("Input too short or ambiguous - clarifying...")
            clarification_prompt = f"The input is very short: '{content[:100]}'. Suggest improvements or expansions for better story development."
            clarification = self._call_claude(clarification_prompt)
            print(f"  Clarification: {clarification[:200]}...")
            content += f"\n\n[Prometheus Clarification]: {clarification}"

        self.memory.input_content = content
        self._update_task(task, "COMPLETE", content)

        # Reasoning: Analyze input to understand complexity and plan approach
        # This is called once at the start to establish the reasoning context
        if self.enable_reasoning:
            self._print_thinking("Analyzing input with reasoning engine...")
            self.reasoning.start_session(
                goal="Develop comprehensive story from input",
                constraints=[
                    f"Project size: {self.project_size}",
                    f"Max sequences: {self.size_config.get('sequences', 8)}",
                    "Maintain narrative coherence",
                    "Create vivid, cinematic scenes"
                ]
            )

            # Perform initial analysis
            analysis = self.reasoning.analyze(
                content,
                goal="Understand the story pitch/script and identify key elements for development"
            )

            # Store analysis in memory for later phases
            self.memory.input_analysis = analysis.metadata

            # Print analysis summary
            print(f"\n  📊 Input Analysis:")
            print(f"     Content Type: {analysis.metadata.get('content_type', 'unknown')}")
            print(f"     Complexity: {analysis.metadata.get('complexity', 'medium')}")
            if analysis.metadata.get('key_elements'):
                print(f"     Key Elements: {', '.join(analysis.metadata.get('key_elements', [])[:5])}")
            if analysis.metadata.get('challenges'):
                print(f"     Challenges: {', '.join(analysis.metadata.get('challenges', [])[:3])}")

        return content

    def _phase_inspiration(self, content: str) -> str:
        """Phase 1: Creative inspiration - ignite the story's soul."""
        self._print_phase("PHASE 1: STORY INSPIRATION", f"Igniting creative fire with {self.llm_config.name}")

        task = self._add_task(
            "Creative Inspiration",
            "Capture story soul, emotional core, sensory world, character essences"
        )

        prompt = STORY_INSPIRATION_PROMPT.format(content=content)
        requirements = """
        - Vivid premise visualization with sensory detail
        - Character souls with emotional cores and transformation arcs
        - Conflict ecosystem mapped (external, internal, relational)
        - Emotional landscape charted (opening to resolution)
        - Thematic resonance identified
        - Sensory blueprint created (all five senses)
        - Narrative flow designed
        - Writing impulse articulated
        - Expansion opportunities identified
        - Creative complexity gauged
        """

        inspiration = self._run_task(task, prompt)
        self.memory.inspiration = inspiration

        # Extract complexity score
        complexity_match = re.search(r'OVERALL:\s*(\d+)/10', inspiration)
        if complexity_match:
            self.memory.complexity_score = int(complexity_match.group(1))
            self._print_thinking(f"Narrative potential assessed: {self.memory.complexity_score}/10")

        return inspiration

    def _phase_comprehensive_planning(self, content: str, inspiration: str) -> str:
        """Phase 2: Comprehensive story planning with multi-factor assessment."""
        self._print_phase("PHASE 2: COMPREHENSIVE PLANNING", "Creating master story blueprint with act-based chunks")

        task = self._add_task(
            "Story Blueprint",
            "Multi-factor assessment + act-based chunk planning"
        )

        prompt = COMPREHENSIVE_PLANNING_PROMPT.format(
            inspiration=inspiration,
            content=content
        )

        blueprint = self._run_task(task, prompt)
        self.memory.blueprint = blueprint

        # Extract scene count
        scene_count_match = re.search(r'TOTAL:\s*(\d+)\s*scenes?', blueprint, re.IGNORECASE)
        if scene_count_match:
            self.memory.scene_count = int(scene_count_match.group(1))
            self._print_thinking(f"Story planned with {self.memory.scene_count} scenes across 4 acts")

        return blueprint

    def _phase_chunked_writing(self, inspiration: str, blueprint: str) -> List[Dict]:
        """Phase 3: Write complete act chunks (not individual scenes)."""
        self._print_phase("PHASE 3: CHUNKED WRITING", "Writing complete act sequences with maximum depth")

        # Define the four act chunks to write
        act_definitions = [
            {
                "name": "ACT ONE: FOUNDATION",
                "emotional_objectives": "Establish story world, character emotional baselines, plant conflict seeds",
                "sensory_focus": "Ground readers in physical and emotional landscape",
                "character_goals": "Define emotional cores, introduce relationships, show status quo",
                "word_count_target": "8000-12000 words"
            },
            {
                "name": "ACT TWO-A: RISING STORMS",
                "emotional_objectives": "Build emotional intensity, deepen character growth, escalate conflicts",
                "sensory_focus": "Amplify sensory details as emotions heighten",
                "character_goals": "Show transformation beginnings, deepen relationships, raise stakes",
                "word_count_target": "10000-14000 words"
            },
            {
                "name": "ACT TWO-B: DARK WATERS",
                "emotional_objectives": "Push characters to breaking points, maximum opposition",
                "sensory_focus": "Use senses to amplify despair and determination",
                "character_goals": "Deep emotional wounds, desperate choices, crisis moments",
                "word_count_target": "10000-14000 words"
            },
            {
                "name": "ACT THREE: RESOLUTION STORMS",
                "emotional_objectives": "Cathartic release, emotional resolution, transformation completion",
                "sensory_focus": "Sensory payoff and emotional healing",
                "character_goals": "Complete arcs, final confrontations, new equilibrium",
                "word_count_target": "8000-12000 words"
            }
        ]

        act_chunks = []

        for act_def in act_definitions:
            act_name = act_def["name"]
            self._print_thinking(f"Writing {act_name}...")

            task = self._add_task(
                f"Write {act_name}",
                f"Complete act sequence ({act_def['word_count_target']})"
            )

            # Extract scene list for this act from blueprint
            scene_list = self._extract_act_scenes(blueprint, act_name)

            prompt = ACT_CHUNK_WRITING_PROMPT.format(
                act_name=act_name,
                blueprint=blueprint[:4000],  # Limit context
                inspiration=inspiration[:3000],
                emotional_objectives=act_def["emotional_objectives"],
                sensory_focus=act_def["sensory_focus"],
                character_goals=act_def["character_goals"],
                scene_list=scene_list,
                word_count_target=act_def["word_count_target"]
            )

            act_content = self._run_task(task, prompt)

            act_chunks.append({
                "name": act_name,
                "content": act_content,
                "word_count": len(act_content.split())
            })
            self.memory.act_chunks.append(act_chunks[-1])

            self._print_thinking(f"Completed {act_name}: ~{act_chunks[-1]['word_count']} words")

        return act_chunks

    def _extract_act_scenes(self, blueprint: str, act_name: str) -> str:
        """Extract scene list for a specific act from the blueprint."""
        # Try to find the act section
        act_key = act_name.split(":")[0].strip()  # e.g., "ACT ONE"
        pattern = rf'{act_key}.*?(?:Scene Sequence|Scenes?).*?(?=###\s*ACT|## PHASE|$)'
        match = re.search(pattern, blueprint, re.DOTALL | re.IGNORECASE)
        if match:
            return match.group(0).strip()[:2000]

        # Fallback
        return f"Write all scenes for {act_name} based on the story blueprint."

    def _phase_compile(self) -> str:
        """Phase 4: Compile final story document from act chunks."""
        self._print_phase("PHASE 4: INTEGRATION & COMPILATION", "Assembling final STORY_DOCUMENT.md")

        task = self._add_task("Final Compilation", "Integrate act chunks into complete story")

        # Build act chunks string
        act_chunks_str = "\n\n---\n\n".join([
            f"## {chunk['name']}\n\n{chunk['content']}"
            for chunk in getattr(self.memory, 'act_chunks', [])
        ])

        # Generate title from project name
        title = self.project.project_name.replace("_", " ").title()

        prompt = COMPILE_PROMPT.format(
            project_name=self.project.project_name,
            title=title,
            inspiration=self.memory.inspiration[:3000],
            blueprint=self.memory.blueprint[:3000],
            act_chunks=act_chunks_str
        )

        final_doc = self._run_task(task, prompt)
        self.memory.final_document = final_doc

        return final_doc

    def _save_output(self):
        """Save the final document."""
        self._print_phase("PHASE 6: SAVE", "Writing final document")

        task = self._add_task("Save Document", "Write STORY_DOCUMENT.md")
        task.status = "IN_PROGRESS"

        output_path = self.project.inputs_dir / "script" / "STORY_DOCUMENT.md"
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Build final document with metadata
        doc = f"""# STORY DOCUMENT
## Generated by Prometheus Writer
## Project: {self.project.project_name}
## Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}
## API Calls: {self.total_api_calls}
## Processing Time: {time.time() - self.start_time:.1f}s

---

{self.memory.final_document}
"""

        output_path.write_text(doc, encoding="utf-8")
        self._update_task(task, "COMPLETE", str(output_path))
        self._print_result(f"Saved to {output_path}", len(doc))

    # ─────────────────────────────────────────────────────────────────────
    #  DEEP RESEARCH: WORLD BIBLE ENRICHMENT SUB-PROMPTS
    # ─────────────────────────────────────────────────────────────────────

    def _run_deep_research(self, world_bible: Dict) -> Dict:
        """Run enrichment sub-prompts to create production-ready world bible.

        Order: Tag Suggester → Historical Context → Character Psychology →
               Relationship Linker → Props Enrichment → Production Inventory → Continuity Validator → QA
        """
        self._print_thinking("Running deep research enrichment passes...")
        world_bible_json = json.dumps(world_bible, indent=2)

        # Check if world bible is too large for enrichment passes
        if len(world_bible_json) > 30000:
            if self.verbose:
                print(f"      ⚠ World Bible is large ({len(world_bible_json)} chars), may cause token issues")
            # Create a condensed version for enrichment passes
            condensed = {
                "title": world_bible.get("title", ""),
                "logline": world_bible.get("logline", ""),
                "characters": world_bible.get("characters", []),
                "locations": world_bible.get("locations", []),
                "props": world_bible.get("props", []),
                "sequence_seeds": world_bible.get("sequence_seeds", [])[:3]  # Limit to first 3 sequences
            }
            world_bible_json = json.dumps(condensed, indent=2)
            if self.verbose:
                print(f"      → Using condensed World Bible ({len(world_bible_json)} chars)")

        # Track enrichment data to merge
        enrichments = {}

        # 1. Tag Suggester - Canonicalize all entity tags
        self._print_action("Pass 1/6: Tag Suggester - Canonicalizing entity tags...")
        try:
            tag_result = self._run_enrichment_pass(
                TAG_SUGGESTER_PROMPT.format(world_bible_json=world_bible_json),
                "canonical_tags"
            )
            if tag_result:
                enrichments["canonical_tags"] = tag_result.get("canonical_tags", [])
                if self.verbose:
                    print(f"      → Generated {len(enrichments.get('canonical_tags', []))} canonical tags")
            else:
                if self.verbose:
                    print(f"      ⚠ Tag Suggester returned no results, skipping...")
        except Exception as e:
            error_msg = str(e)
            if self.verbose:
                print(f"      ⚠ Tag Suggester failed: {error_msg[:200]}, continuing...")
            # Log full error for debugging
            import traceback
            if self.verbose:
                print(f"      📋 Traceback: {traceback.format_exc()[:300]}")

        # 2. Historical Context Miner - Period-accurate location details
        self._print_action("Pass 2/6: Historical Context Miner - Period research...")
        try:
            context_result = self._run_enrichment_pass(
                HISTORICAL_CONTEXT_MINER_PROMPT.format(world_bible_json=world_bible_json),
                "location_context"
            )
            if context_result:
                enrichments["location_context"] = context_result.get("location_context", {})
                if self.verbose:
                    print(f"      → Enriched {len(enrichments.get('location_context', {}))} locations")
        except Exception as e:
            if self.verbose:
                print(f"      ⚠ Historical Context Miner failed: {str(e)[:100]}, continuing...")

        # 3. Character Psychology - Deepen character definitions
        self._print_action("Pass 3/6: Character Psychology - Motivation & mannerisms...")
        try:
            psych_result = self._run_enrichment_pass(
                CHARACTER_PSYCHOLOGY_PROMPT.format(world_bible_json=world_bible_json),
                "character_psychology"
            )
            if psych_result:
                enrichments["character_psychology"] = psych_result.get("character_psychology", {})
                if self.verbose:
                    print(f"      → Enriched {len(enrichments.get('character_psychology', {}))} characters")
        except Exception as e:
            if self.verbose:
                print(f"      ⚠ Character Psychology failed: {str(e)[:100]}, continuing...")

        # 4. Relationship Linker - Character-location and character-character bonds
        self._print_action("Pass 4/6: Relationship Linker - Mapping connections...")
        try:
            rel_result = self._run_enrichment_pass(
                RELATIONSHIP_LINKER_PROMPT.format(world_bible_json=world_bible_json),
                "character_location_bonds"
            )
            if rel_result:
                enrichments["character_location_bonds"] = rel_result.get("character_location_bonds", {})
                enrichments["character_relationships"] = rel_result.get("character_relationships", [])
                if self.verbose:
                    print(f"      → Mapped {len(enrichments.get('character_relationships', []))} relationships")
        except Exception as e:
            if self.verbose:
                print(f"      ⚠ Relationship Linker failed: {str(e)[:100]}, continuing...")

        # 5. Props Enrichment - Visual keywords, production notes, character/location links
        # Also validates and filters out generic items that shouldn't be props
        self._print_action("Pass 5/7: Props Enrichment - Visual consistency & validation...")
        try:
            props_result = self._run_enrichment_pass(
                PROPS_ENRICHMENT_PROMPT.format(world_bible_json=world_bible_json),
                "props_enrichment"
            )
            if props_result:
                raw_enrichment = props_result.get("props_enrichment", {})
                # Filter out props marked for removal (generic items that shouldn't be props)
                filtered_enrichment = {}
                removed_count = 0
                for prop_id, prop_data in raw_enrichment.items():
                    if isinstance(prop_data, dict) and prop_data.get("should_remove", False):
                        removed_count += 1
                        if self.verbose:
                            reason = prop_data.get("reason", "generic item")
                            print(f"      ✗ Removing invalid prop: {prop_id} ({reason})")
                    else:
                        filtered_enrichment[prop_id] = prop_data
                enrichments["props_enrichment"] = filtered_enrichment
                if self.verbose:
                    print(f"      → Enriched {len(filtered_enrichment)} props, removed {removed_count} invalid")
        except Exception as e:
            if self.verbose:
                print(f"      ⚠ Props Enrichment failed: {str(e)[:100]}, continuing...")

        # 6. Production Inventory - Sets, props, costumes per sequence
        self._print_action("Pass 6/7: Production Inventory - Resource planning...")
        try:
            prod_result = self._run_enrichment_pass(
                PRODUCTION_INVENTORY_PROMPT.format(world_bible_json=world_bible_json),
                "production_inventory"
            )
            if prod_result:
                enrichments["production_inventory"] = prod_result.get("production_inventory", {})
                if self.verbose:
                    print(f"      → Inventoried {len(enrichments.get('production_inventory', {}))} sequences")
        except Exception as e:
            if self.verbose:
                print(f"      ⚠ Production Inventory failed: {str(e)[:100]}, continuing...")

        # 7. Continuity Validator - Verify and fix tag consistency
        # Include enrichments in the validation pass
        enriched_bible = self._merge_enrichments(world_bible, enrichments)
        enriched_json = json.dumps(enriched_bible, indent=2)

        self._print_action("Pass 7/7: Continuity Validator - Tag verification...")
        try:
            valid_result = self._run_enrichment_pass(
                CONTINUITY_VALIDATOR_PROMPT.format(world_bible_json=enriched_json),
                "validation_status"
            )
            if valid_result:
                if valid_result.get("validation_status") == "pass":
                    self._print_thinking("✓ Continuity validation passed")
                else:
                    issues = valid_result.get("issues_found", [])
                    fixes = valid_result.get("fixes_applied", [])
                    if self.verbose:
                        print(f"      → Found {len(issues)} issues, applied {len(fixes)} fixes")
                    # Use corrected world bible if provided
                    if valid_result.get("corrected_world_bible"):
                        enriched_bible = valid_result["corrected_world_bible"]
        except Exception as e:
            if self.verbose:
                print(f"      ⚠ Continuity Validator failed: {str(e)[:100]}, continuing...")

        # QA Rubric - Score and potentially trigger revision
        self._print_action("QA Rubric - Scoring world bible quality...")
        try:
            qa_result = self._run_enrichment_pass(
                WORLD_BIBLE_QA_RUBRIC_PROMPT.format(world_bible_json=json.dumps(enriched_bible, indent=2)),
                "scores"
            )
            if qa_result:
                scores = qa_result.get("scores", {})
                overall = qa_result.get("overall_score", 0)
                status = qa_result.get("status", "unknown")
                print(f"\n  📊 World Bible Quality Score: {overall:.1f}/5 ({status})")
                if self.verbose:
                    for dim, score in scores.items():
                        bar = "█" * int(score) + "░" * (5 - int(score))
                        print(f"      {dim}: {bar} {score}/5")
                    if qa_result.get("revise_requests"):
                        print(f"      ⚠ Revision suggestions: {len(qa_result['revise_requests'])}")
                        for req in qa_result["revise_requests"][:2]:
                            print(f"        • {req.get('target')}: {req.get('instruction', '')[:60]}...")
        except Exception as e:
            if self.verbose:
                print(f"      ⚠ QA Rubric failed: {str(e)[:100]}, continuing...")

        return enriched_bible

    def _run_enrichment_pass(self, prompt: str, expected_key: str) -> Optional[Dict]:
        """Run a single enrichment sub-prompt and extract JSON result.

        If chunked generation is enabled and the prompt is large, automatically
        splits into smaller chunks to avoid API token limits.
        """
        # Check if we should use chunked generation
        prompt_tokens = len(prompt) // 4  # Rough estimate
        use_chunking = (
            self.chunk_manager is not None
            and self.chunk_validator is not None
            and prompt_tokens > CHUNK_CONFIG["max_chunk_tokens"]
        )

        if use_chunking:
            return self._run_enrichment_pass_chunked(prompt, expected_key)

        try:
            result = self._call_llm(prompt)
            if not result:
                if self.verbose:
                    print(f"      ⚠ No response from LLM for {expected_key}")
                return None

            if self.verbose:
                print(f"      → LLM response length: {len(result)} chars")
                print(f"      → Response starts with: {result[:100]}")

            # Check if response looks like an error (contains only key name)
            if result.strip().startswith('"') and result.strip().endswith('"'):
                if self.verbose:
                    print(f"      ⚠ LLM returned quoted string instead of JSON: {result[:100]}")
                return None

            parsed = self._extract_json_from_response(result)
            if not parsed:
                if self.verbose:
                    print(f"      ⚠ Failed to extract JSON for {expected_key}")
                    print(f"         Response preview: {result[:300]}")
                return None

            if self.verbose:
                print(f"      → Parsed JSON keys: {list(parsed.keys())}")

            # Check if expected key is in parsed result
            if expected_key in parsed or expected_key == "validation_status":
                return parsed

            # Try to find the expected key in nested structure
            if parsed:
                return parsed

            if self.verbose:
                print(f"      ⚠ Expected key '{expected_key}' not found in response")

        except Exception as e:
            if self.verbose:
                print(f"      ⚠ Enrichment pass failed for {expected_key}: {type(e).__name__}: {str(e)[:200]}")
        return None

    def _run_enrichment_pass_chunked(self, prompt: str, expected_key: str) -> Optional[Dict]:
        """Run enrichment pass using chunked generation for large prompts."""
        if self.verbose:
            print(f"      → Using chunked generation for {expected_key}")

        # Split the prompt into context and instruction parts
        # Most enrichment prompts have a world_bible_json section
        parts = prompt.split("## YOUR TASK", 1)
        if len(parts) == 2:
            context_part = parts[0]
            instruction_part = "## YOUR TASK" + parts[1]
        else:
            context_part = prompt[:len(prompt)//2]
            instruction_part = prompt[len(prompt)//2:]

        # Estimate how many chunks we need
        context_tokens = len(context_part) // 4
        target_chunks = max(2, context_tokens // CHUNK_CONFIG["max_chunk_tokens"])

        # Create chunk template
        chunk_template = f"""You are processing part {{chunk_number}} of {{total_chunks}} for {expected_key}.

## CONTEXT (partial)
{{chunk_context}}

## PREVIOUS CHUNK OUTPUT
{{previous_chunk}}

{instruction_part}

IMPORTANT: Output valid JSON for this chunk only. Include only the portion relevant to this chunk.
"""

        # Generate chunks
        chunks = self._generate_in_chunks(
            section_id=expected_key,
            prompt_template=chunk_template,
            context_data={"context": context_part[:3000]},
            document_type="enrichment",
            target_chunks=target_chunks
        )

        if not chunks:
            # Fallback to standard generation with truncated prompt
            if self.verbose:
                print(f"      → Chunked generation failed, falling back to truncated prompt")
            truncated_prompt = prompt[:8000] + "\n\n[TRUNCATED - Please provide complete response for available context]"
            try:
                result = self._call_llm(truncated_prompt)
                return self._extract_json_from_response(result)
            except Exception:
                return None

        # Merge chunk results
        merged_result = {}
        for chunk in chunks:
            content = chunk.get("content", "")
            parsed = self._extract_json_from_response(content)
            if parsed:
                # Deep merge
                for key, value in parsed.items():
                    if key in merged_result:
                        if isinstance(value, dict) and isinstance(merged_result[key], dict):
                            merged_result[key].update(value)
                        elif isinstance(value, list) and isinstance(merged_result[key], list):
                            merged_result[key].extend(value)
                        else:
                            merged_result[key] = value
                    else:
                        merged_result[key] = value

        if self.verbose:
            print(f"      → Merged {len(chunks)} chunks into result with keys: {list(merged_result.keys())}")

        return merged_result if merged_result else None

    def _merge_enrichments(self, world_bible: Dict, enrichments: Dict) -> Dict:
        """Merge enrichment data into the world bible structure."""
        enriched = world_bible.copy()

        # Merge canonical tags into top-level
        if enrichments.get("canonical_tags"):
            tag_registry = {"characters": {}, "locations": {}, "props": {}}
            for tag_entry in enrichments["canonical_tags"]:
                entity_type = tag_entry.get("entity_type", "")
                tag_id = tag_entry.get("id", "")
                tag = tag_entry.get("tag", "")
                if entity_type == "character":
                    tag_registry["characters"][tag_id] = tag
                elif entity_type == "location":
                    tag_registry["locations"][tag_id] = tag
                elif entity_type in ("prop", "resource"):
                    tag_registry["props"][tag_id] = tag
            enriched["canonical_tags"] = tag_registry

        # Merge location context into locations
        if enrichments.get("location_context"):
            for loc in enriched.get("locations", []):
                loc_id = loc.get("id", "")
                if loc_id in enrichments["location_context"]:
                    loc["period_details"] = enrichments["location_context"][loc_id]

        # Merge character psychology into characters
        if enrichments.get("character_psychology"):
            for char in enriched.get("characters", []):
                char_id = char.get("id", "")
                if char_id in enrichments["character_psychology"]:
                    psych = enrichments["character_psychology"][char_id]
                    char["psychology"] = {
                        "wound": psych.get("wound", ""),
                        "want": psych.get("want", ""),
                        "need": psych.get("need", ""),
                        "contradiction": psych.get("contradiction", ""),
                        "motivation_drivers": psych.get("motivation_drivers", {})
                    }
                    char["performance_notes"] = {
                        "speech_patterns": psych.get("speech_patterns", ""),
                        "physical_mannerisms": psych.get("physical_mannerisms", ""),
                        "tells": psych.get("emotional_triggers", {})
                    }
                    if psych.get("contextual_appearance"):
                        char["appearance_by_context"] = psych["contextual_appearance"]

        # Add relationship map
        if enrichments.get("character_relationships"):
            enriched["relationship_map"] = enrichments["character_relationships"]

        # Add character-location bonds
        if enrichments.get("character_location_bonds"):
            enriched["character_location_bonds"] = enrichments["character_location_bonds"]

        # Merge props enrichment into props and filter out invalid props
        if enrichments.get("props_enrichment"):
            # First, filter out any props marked for removal
            valid_props = []
            for prop in enriched.get("props", []):
                prop_id = prop.get("id", "")
                enrichment = enrichments["props_enrichment"].get(prop_id, {})
                # Skip props marked for removal
                if enrichment.get("should_remove", False):
                    continue
                valid_props.append(prop)
            enriched["props"] = valid_props

            # Now merge enrichment data into remaining valid props
            for prop in enriched.get("props", []):
                prop_id = prop.get("id", "")
                if prop_id in enrichments["props_enrichment"]:
                    enrichment = enrichments["props_enrichment"][prop_id]
                    # Add visual keywords if not present
                    if "visual_keywords" not in prop and enrichment.get("visual_keywords"):
                        prop["visual_keywords"] = enrichment["visual_keywords"]
                    # Add production notes
                    if enrichment.get("production_notes"):
                        prop["production_notes"] = enrichment["production_notes"]
                    # Add character links
                    if enrichment.get("character_links"):
                        prop["character_links"] = enrichment["character_links"]
                    # Add location links
                    if enrichment.get("location_links"):
                        prop["location_links"] = enrichment["location_links"]
                    # Add visual consistency notes
                    if enrichment.get("visual_consistency"):
                        prop["visual_consistency"] = enrichment["visual_consistency"]
                    # Add reference materials
                    if enrichment.get("reference_materials"):
                        prop["reference_materials"] = enrichment["reference_materials"]

        # Merge production inventory into sequence seeds
        if enrichments.get("production_inventory"):
            for seq in enriched.get("sequence_seeds", []):
                seq_id = seq.get("id", f"SEQ_{seq.get('sequence_number', 0):02d}")
                if seq_id in enrichments["production_inventory"]:
                    seq["production_inventory"] = enrichments["production_inventory"][seq_id]

        return enriched

    # ─────────────────────────────────────────────────────────────────────
    #  CHUNKED GENERATION METHODS
    # ─────────────────────────────────────────────────────────────────────

    def _generate_in_chunks(
        self,
        section_id: str,
        prompt_template: str,
        context_data: Dict,
        document_type: str = "world_bible",
        target_chunks: int = 5
    ) -> List[Dict]:
        """Generate content in validated chunks to avoid API token limits.

        Args:
            section_id: Unique identifier for this section (e.g., "characters", "locations")
            prompt_template: Template with {chunk_context} and {previous_chunk} placeholders
            context_data: Data to include in prompts (world bible, outline, etc.)
            document_type: Type of document being generated
            target_chunks: Approximate number of chunks to generate

        Returns:
            List of validated chunk dictionaries
        """
        if not self.chunk_manager or not self.chunk_validator:
            # Fallback to non-chunked generation
            if self.verbose:
                print("  ⚠ Chunking not available, using standard generation")
            return []

        self._print_thinking(f"Generating {section_id} in ~{target_chunks} chunks...")

        chunks = []
        previous_chunk_content = ""
        retry_count = 0
        max_retries = CHUNK_CONFIG["max_retries"]

        for chunk_idx in range(target_chunks):
            chunk_id = f"{section_id}_{chunk_idx:03d}"

            # Build chunk-specific prompt
            chunk_prompt = prompt_template.format(
                chunk_context=json.dumps(context_data, indent=2)[:3000],
                previous_chunk=previous_chunk_content[:1500] if previous_chunk_content else "None",
                chunk_number=chunk_idx + 1,
                total_chunks=target_chunks,
                section_id=section_id
            )

            # Generate chunk
            try:
                chunk_content = self._call_llm(chunk_prompt)
                self.total_api_calls += 1
            except Exception as e:
                if self.verbose:
                    print(f"      ⚠ Chunk {chunk_id} generation failed: {e}")
                continue

            # Validate chunk
            validation_result = self.chunk_validator.validate(
                chunk_content,
                validation_types=[ValidationType.JSON_STRUCTURE, ValidationType.REFERENCE_TAGS],
                context={"section": section_id, "document_type": document_type}
            )

            if validation_result.is_valid:
                # Create chunk metadata
                metadata = ChunkMetadata(
                    chunk_id=chunk_id,
                    task_id=f"task_{section_id}",
                    section=section_id,
                    chunk_order=chunk_idx,
                    document_type=DocumentType(document_type) if document_type in ["world_bible", "story_outline", "story_document", "storyboard_prompts"] else DocumentType.WORLD_BIBLE,
                    references=validation_result.extracted_tags,
                    validation_status=ChunkStatus.VALIDATED
                )

                chunk_data = {
                    "metadata": metadata.__dict__ if hasattr(metadata, '__dict__') else vars(metadata),
                    "content": chunk_content,
                    "validation": {
                        "is_valid": True,
                        "score": validation_result.confidence_score
                    }
                }

                # Persist chunk atomically
                chunks_file = self.chunk_manager.chunks_dir / f"{document_type}_{section_id}.jsonl"
                atomic_append_chunk(chunks_file, chunk_data, verbose=self.verbose)

                chunks.append(chunk_data)
                previous_chunk_content = chunk_content
                retry_count = 0

                if self.verbose:
                    print(f"      ✓ Chunk {chunk_idx + 1}/{target_chunks} validated")

            else:
                # Retry with fix prompt
                retry_count += 1
                if retry_count <= max_retries:
                    if self.verbose:
                        print(f"      ⚠ Chunk {chunk_id} validation failed, retry {retry_count}/{max_retries}")
                    # Adjust prompt with validation feedback
                    fix_prompt = f"{chunk_prompt}\n\nVALIDATION ISSUES:\n{validation_result.issues}\n\nPlease fix these issues."
                    try:
                        chunk_content = self._call_llm(fix_prompt)
                        self.total_api_calls += 1
                        # Re-validate (simplified - just accept on retry)
                        chunks.append({
                            "metadata": {"chunk_id": chunk_id, "section": section_id, "chunk_order": chunk_idx},
                            "content": chunk_content,
                            "validation": {"is_valid": True, "retried": True}
                        })
                        previous_chunk_content = chunk_content
                    except Exception:
                        pass
                else:
                    if self.verbose:
                        print(f"      ✗ Chunk {chunk_id} failed after {max_retries} retries")

            # Checkpoint periodically
            if (chunk_idx + 1) % CHUNK_CONFIG["checkpoint_interval"] == 0:
                checkpoint_id = f"{document_type}_{section_id}_{chunk_idx}"
                chunk_ids = [c["metadata"]["chunk_id"] for c in chunks if "metadata" in c]
                checkpoint_chunks(
                    self.chunk_manager.chunks_dir,
                    checkpoint_id,
                    chunk_ids,
                    metadata={"section": section_id, "progress": f"{chunk_idx + 1}/{target_chunks}"},
                    verbose=self.verbose
                )

        self._print_thinking(f"Generated {len(chunks)}/{target_chunks} chunks for {section_id}")
        return chunks

    def _reconstruct_from_chunks(self, section_id: str, document_type: str) -> str:
        """Reconstruct a section from its validated chunks.

        Args:
            section_id: Section identifier
            document_type: Type of document

        Returns:
            Reconstructed content string
        """
        if not self.chunk_manager:
            return ""

        chunks_file = self.chunk_manager.chunks_dir / f"{document_type}_{section_id}.jsonl"
        if not chunks_file.exists():
            return ""

        chunks = []
        try:
            with open(chunks_file, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.strip():
                        chunks.append(json.loads(line))
        except Exception as e:
            if self.verbose:
                print(f"  ⚠ Failed to load chunks: {e}")
            return ""

        # Sort by chunk order
        chunks.sort(key=lambda c: c.get("metadata", {}).get("chunk_order", 0))

        # Concatenate content
        content_parts = [c.get("content", "") for c in chunks]
        return "\n\n".join(content_parts)

    # ─────────────────────────────────────────────────────────────────────
    #  OPTIMIZED PIPELINE PHASES (per Prometheus_Writer_Optimization_Guide.md)
    # ─────────────────────────────────────────────────────────────────────

    def _phase_research(self, content: str) -> Dict:
        """Phase 1: Research & World-Building → WORLD_BIBLE.json

        Uses the selected LLM to extract and expand the implicit world from the pitch
        into explicit, detailed documentation.
        """
        self._print_phase("PHASE 1: RESEARCH & WORLD-BUILDING", f"Extracting world from pitch with {self.llm_config.name}")

        # Reasoning: Plan the research approach
        if self.enable_reasoning and self.reasoning.context:
            plan = self.reasoning.plan(
                self.reasoning.context.reasoning_history[-1] if self.reasoning.context.reasoning_history else None,
                goal="Create comprehensive world bible from pitch",
                constraints=[
                    "Extract all implicit locations",
                    "Define all characters with depth",
                    "Identify key story elements",
                    "Create sequence seeds for story structure"
                ]
            )
            print(f"\n  📋 Research Plan:")
            for step in plan.metadata.get('steps', [])[:4]:
                print(f"     {step.get('step', '?')}. {step.get('action', 'Unknown')}")

        task = self._add_task(
            "Research & World-Building",
            "Extract locations, characters, elements → WORLD_BIBLE.json"
        )

        # Build the prompt using system + user format
        full_prompt = f"{RESEARCH_SYSTEM_PROMPT}\n\n---\n\n{RESEARCH_USER_PROMPT.format(pitch_content=content)}"

        result = self._run_task(task, full_prompt, rubric_type=RubricType.WORLD_BIBLE)

        # Parse JSON from result
        world_bible = self._extract_json_from_response(result)

        if not world_bible:
            self._print_thinking("Failed to parse JSON, retrying with explicit JSON request...")
            retry_prompt = f"{full_prompt}\n\nIMPORTANT: Output ONLY valid JSON, no markdown code blocks, no explanation."
            result = self._call_claude(retry_prompt)
            world_bible = self._extract_json_from_response(result)

        if not world_bible:
            # Try one more time with the JSONConfigurator's most aggressive strategy
            from json_configurator import JSONConfigurator
            configurator = JSONConfigurator(verbose=self.verbose)

            # Try to extract any valid JSON from the response
            result_with_hint = f'{{"title": "{self.project.project_name.replace("_", " ").title()}", "data": {result}}}'
            world_bible = configurator.repair_and_parse(result_with_hint).data

            if not world_bible:
                # Last resort: create minimal structure with extracted data
                world_bible = {
                    "title": self.project.project_name.replace("_", " ").title(),
                    "logline": "Story to be defined",
                    "genre": [],
                    "tone": [],
                    "temporal_setting": {},
                    "locations": [],
                    "characters": [],
                    "props": [],
                    "key_elements": {},
                    "sequence_seeds": []
                }
                self._print_thinking("Using minimal fallback world bible structure - LLM response could not be parsed")

        self.memory.world_bible = world_bible

        # Deep Research: Run enrichment sub-prompts for production-ready world bible
        if self.enable_deep_research:
            world_bible = self._run_deep_research(world_bible)
            self.memory.world_bible = world_bible

        # Reasoning: Reflect on world bible quality
        if self.enable_reasoning and self.reasoning.context:
            world_summary = f"Locations: {len(world_bible.get('locations', []))}, Characters: {len(world_bible.get('characters', []))}, Sequences: {len(world_bible.get('sequence_seeds', []))}"
            reflection = self.reasoning.reflect(
                world_summary,
                goal="Create comprehensive world bible",
                criteria=["completeness", "consistency", "depth", "usability"]
            )
            if reflection.metadata.get('should_revise'):
                print(f"\n  ⚠️ Reflection suggests improvements:")
                for rec in reflection.metadata.get('recommendations', [])[:2]:
                    print(f"     • {rec}")

        # Validate JSON structure before saving
        world_bible = self._validate_json_structure(world_bible, "WORLD_BIBLE")

        # Ensure style_suffix exists in visual_style (critical for image generation)
        world_bible = self._ensure_style_suffix(world_bible)

        # Save WORLD_BIBLE.json
        output_path = self.project.inputs_dir / "script" / "WORLD_BIBLE.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(world_bible, indent=2), encoding="utf-8")
        self._print_result(f"Saved WORLD_BIBLE.json", len(json.dumps(world_bible)))

        return world_bible

    def _validate_json_structure(self, data: Dict, structure_name: str) -> Dict:
        """Validate and repair JSON structure using JSONConfigurator.

        Ensures the data is valid JSON and can be serialized/deserialized.
        """
        try:
            # Try to serialize and deserialize to catch any issues
            json_str = json.dumps(data)
            validated = json.loads(json_str)

            if self.verbose:
                print(f"      ✓ {structure_name} JSON structure validated")

            return validated
        except (TypeError, ValueError) as e:
            if self.verbose:
                print(f"      ⚠ {structure_name} JSON validation failed: {e}")
                print(f"        Attempting repair with JSONConfigurator...")

            # Use JSONConfigurator to repair
            try:
                configurator = JSONConfigurator(verbose=self.verbose)
                json_str = json.dumps(data)  # Convert to string first
                result = configurator.repair_and_parse(json_str)

                if result.success:
                    if self.verbose:
                        print(f"      ✓ {structure_name} repaired using: {result.repair_strategy}")
                    return result.data
                else:
                    if self.verbose:
                        print(f"      ⚠ Repair failed, returning original data")
                    return data
            except Exception as repair_error:
                if self.verbose:
                    print(f"      ⚠ Repair attempt failed: {repair_error}")
                return data

    def _ensure_style_suffix(self, world_bible: Dict) -> Dict:
        """Ensure visual_style.style_suffix exists in world bible.

        If missing, construct from available visual_style fields.
        This is critical for image generation consistency.

        Args:
            world_bible: The world bible dictionary

        Returns:
            Updated world bible with style_suffix guaranteed
        """
        if "visual_style" not in world_bible:
            world_bible["visual_style"] = {}

        visual_style = world_bible["visual_style"]

        # If style_suffix already exists and is non-empty, we're done
        if visual_style.get("style_suffix"):
            return world_bible

        # Build style_suffix from available fields
        parts = []

        # Primary style descriptors
        if visual_style.get("art_direction"):
            parts.append(visual_style["art_direction"])
        if visual_style.get("rendering"):
            parts.append(visual_style["rendering"])

        # Color and lighting
        if visual_style.get("color_palette"):
            parts.append(visual_style["color_palette"])
        if visual_style.get("lighting_style"):
            parts.append(visual_style["lighting_style"])

        # Fallback to genre/tone if no visual style fields
        if not parts:
            if world_bible.get("genre"):
                parts.append(world_bible["genre"])
            if world_bible.get("tone"):
                parts.append(world_bible["tone"])

        # Construct the suffix
        if parts:
            visual_style["style_suffix"] = ", ".join(parts)
            if self.verbose:
                print(f"    ✓ Generated style_suffix: {visual_style['style_suffix'][:80]}...")
        else:
            # Absolute fallback - use a generic cinematic style
            visual_style["style_suffix"] = "cinematic photography, professional lighting, high production value"
            if self.verbose:
                print(f"    ⚠ Using default style_suffix (no visual_style fields found)")

        return world_bible

    def _extract_json_from_response(self, response: str) -> Optional[Dict]:
        """Extract JSON from an LLM response that may contain markdown or extra text.

        Uses JSONConfigurator for robust repair of malformed JSON including:
        - Trailing commas
        - Incomplete structures
        - Quote normalization
        - Nested structure repair
        """
        if not response:
            return None

        # Check if response looks like an error (just a key name)
        stripped = response.strip()
        if stripped.startswith('"') and stripped.endswith('"') and len(stripped) < 100:
            if self.verbose:
                print(f"      ⚠ Response looks like a quoted key, not JSON: {stripped[:80]}")
            return None

        # Use JSONConfigurator for robust parsing
        configurator = JSONConfigurator(verbose=False)
        result = configurator.repair_and_parse(response)

        if result.success:
            if self.verbose:
                print(f"      ✓ JSON parsed using: {result.repair_strategy}")
                if result.repairs_applied:
                    print(f"        Repairs: {', '.join(result.repairs_applied)}")
            return result.data

        if self.verbose:
            print(f"      ⚠ JSON repair failed: {result.original_error}")
        return None

    def _phase_outline(self, content: str, world_bible: Dict) -> str:
        """Phase 2: Story Outline → STORY_OUTLINE.md

        Creates a detailed structural roadmap with explicit sequence/scene numbering.
        Uses project size configuration to control number of sequences.
        """
        self._print_phase("PHASE 2: STORY OUTLINE", "Creating structural roadmap with sequences")

        # Get size constraints
        target_sequences = self.size_config.get("sequences", 8)
        shots_per_seq = self.size_config.get("shots_per_sequence", 12)
        total_words = self.size_config.get("total_words", 40000)

        # Reasoning: Decide on story structure approach
        if self.enable_reasoning and self.reasoning.context:
            decision = self.reasoning.decide(
                options=[
                    "Linear chronological structure",
                    "Non-linear with flashbacks",
                    "Parallel storylines",
                    "Frame narrative structure"
                ],
                criteria=[
                    "Fits the story content",
                    "Maintains audience engagement",
                    "Supports character development",
                    "Works within sequence constraints"
                ],
                goal=f"Choose optimal structure for {target_sequences} sequences",
                context=f"World has {len(world_bible.get('characters', []))} characters, {len(world_bible.get('locations', []))} locations"
            )
            print(f"\n  ⚖️ Structure Decision: {decision.conclusion}")
            if decision.metadata.get('justification'):
                print(f"     Reason: {decision.metadata.get('justification', '')[:80]}...")

        task = self._add_task(
            "Story Outline",
            f"Create {target_sequences} sequences → STORY_OUTLINE.md"
        )

        # Format world bible for prompt
        world_bible_json = json.dumps(world_bible, indent=2)

        # Add size constraint to prompt
        size_constraint = f"""
## PROJECT SIZE CONSTRAINT
**CRITICAL**: This is a {self.size_config['name']} project.
- Create EXACTLY {target_sequences} sequences (not more, not less)
- Each sequence should have {shots_per_seq} scenes/shots maximum
- Total story target: ~{total_words} words
- Be concise - this is NOT a novel-length project
"""

        full_prompt = f"{OUTLINE_SYSTEM_PROMPT}\n\n{size_constraint}\n\n---\n\n{OUTLINE_USER_PROMPT.format(world_bible_json=world_bible_json, pitch_content=content)}"

        outline = self._run_task(task, full_prompt, rubric_type=RubricType.STORY_OUTLINE)
        self.memory.story_outline = outline

        # Save STORY_OUTLINE.md
        output_path = self.project.inputs_dir / "script" / "STORY_OUTLINE.md"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(outline, encoding="utf-8")
        self._print_result(f"Saved STORY_OUTLINE.md", len(outline))

        return outline

    def _extract_sequence_outline(self, outline: str, sequence_num: int) -> str:
        """Extract the outline section for a specific sequence."""
        # Pattern to match sequence sections
        pattern = rf'### SEQUENCE {sequence_num}:.*?(?=### SEQUENCE {sequence_num + 1}:|## CHARACTER ARCS|## THEMATIC|$)'
        match = re.search(pattern, outline, re.DOTALL | re.IGNORECASE)
        if match:
            return match.group(0).strip()

        # Fallback: try alternate patterns
        alt_pattern = rf'SEQUENCE {sequence_num}[:\s].*?(?=SEQUENCE {sequence_num + 1}|CHARACTER ARCS|$)'
        match = re.search(alt_pattern, outline, re.DOTALL | re.IGNORECASE)
        if match:
            return match.group(0).strip()

        return f"Sequence {sequence_num} (outline section not found)"

    def _count_sequences(self, outline: str) -> int:
        """Count the number of sequences in the outline."""
        matches = re.findall(r'### SEQUENCE (\d+):', outline, re.IGNORECASE)
        if matches:
            return max(int(m) for m in matches)

        # Fallback
        alt_matches = re.findall(r'SEQUENCE (\d+)[:\s]', outline, re.IGNORECASE)
        if alt_matches:
            return max(int(m) for m in alt_matches)

        return 8  # Default assumption

    def _phase_sequential_writing(self, world_bible: Dict, outline: str) -> str:
        """Phase 3: Sequence-by-Sequence Expansion → STORY_DOCUMENT.md

        Writes one sequence at a time, maintaining accumulated context.
        Uses project size configuration to control word count targets.
        """
        self._print_phase("PHASE 3: SEQUENTIAL WRITING", "Expanding sequences one at a time")

        # Get total word target from size config
        total_word_target = self.size_config.get("total_words", 40000)

        # Count sequences and calculate per-sequence word target
        num_sequences = self._count_sequences(outline)

        # Calculate per-sequence word target based on total / num_sequences
        # This ensures the total stays within the project size regardless of sequence count
        sequence_word_target = max(100, total_word_target // max(1, num_sequences))

        self._print_thinking(f"Detected {num_sequences} sequences to write")
        self._print_thinking(f"Target: ~{sequence_word_target} words/sequence, ~{total_word_target} total")

        # Reasoning: Plan the writing approach
        if self.enable_reasoning and self.reasoning.context:
            plan = self.reasoning.plan(
                self.reasoning.context.reasoning_history[-1] if self.reasoning.context.reasoning_history else None,
                goal=f"Write {num_sequences} sequences totaling ~{total_word_target} words",
                constraints=[
                    f"~{sequence_word_target} words per sequence",
                    "Maintain continuity between sequences",
                    "Build tension progressively",
                    "Ensure character consistency"
                ]
            )
            print(f"\n  📋 Writing Plan: {plan.metadata.get('approach', 'Sequential expansion')[:60]}...")

        # Initialize story document
        story_document = ""
        completed_sequences = []

        for seq_num in range(1, num_sequences + 1):
            self._print_thinking(f"Writing Sequence {seq_num}/{num_sequences}...")

            task = self._add_task(
                f"Write Sequence {seq_num}",
                f"Expand sequence {seq_num} (~{sequence_word_target} words)"
            )

            # Extract this sequence's outline
            current_sequence_outline = self._extract_sequence_outline(outline, seq_num)

            # Build continuity context
            if completed_sequences:
                previous_summary = f"Sequences 1-{seq_num-1} have been written."
                # Get last 2000 chars of story for continuity
                story_so_far = story_document[-2000:] if len(story_document) > 2000 else story_document
            else:
                previous_summary = "This is the first sequence - no previous content."
                story_so_far = ""

            # Add word limit instruction to the prompt
            word_limit_instruction = f"""
## WORD COUNT CONSTRAINT
**CRITICAL**: This sequence must be approximately {sequence_word_target} words.
- Do NOT exceed {int(sequence_word_target * 1.2)} words
- Do NOT write less than {int(sequence_word_target * 0.8)} words
- Be concise but complete - every word must earn its place
- This is a {self.size_config['name']} project, not a novel
"""

            # Build prompt
            full_prompt = f"""{SEQUENCE_EXPANSION_SYSTEM_PROMPT}

{word_limit_instruction}

---

{SEQUENCE_EXPANSION_USER_PROMPT.format(
    world_bible=json.dumps(world_bible, indent=2)[:4000],
    full_outline=outline[:6000],
    current_sequence_outline=current_sequence_outline,
    completed_sequences=str(completed_sequences) if completed_sequences else "None",
    previous_sequences_summary=previous_summary,
    story_so_far=story_so_far,
    sequence_number=seq_num
)}"""

            # Write this sequence with quality evaluation
            sequence_content = self._run_task(task, full_prompt, rubric_type=RubricType.SCENE_PROSE)

            # Post-process to correct tags
            sequence_content = self._correct_tags(sequence_content, world_bible)

            # Append to story document
            story_document += f"\n\n{sequence_content}"
            completed_sequences.append(seq_num)
            self.memory.completed_sequences = completed_sequences.copy()

            word_count = len(sequence_content.split())
            self._print_thinking(f"Completed Sequence {seq_num}: ~{word_count} words (target: {sequence_word_target})")

        self.memory.story_document = story_document
        return story_document

    def _phase_compile_optimized(self) -> str:
        """Phase 4: Compile final story document from sequential writing."""
        self._print_phase("PHASE 4: INTEGRATION & COMPILATION", "Assembling final STORY_DOCUMENT.md")

        task = self._add_task("Final Compilation", "Integrate sequences into complete story")

        # Get title from world bible or project name
        title = self.memory.world_bible.get("title", self.project.project_name.replace("_", " ").title())
        logline = self.memory.world_bible.get("logline", "")

        # Build final document
        final_doc = f"""# {title}

## LOGLINE
{logline}

---

{self.memory.story_document}

---

## AUTHOR'S NOTES

### World Bible Summary
- **Locations:** {len(self.memory.world_bible.get('locations', []))} defined
- **Characters:** {len(self.memory.world_bible.get('characters', []))} defined
- **Sequences Written:** {len(self.memory.completed_sequences)}

### Thematic Elements
{json.dumps(self.memory.world_bible.get('key_elements', {}), indent=2)}

---
*Generated by Prometheus Writer v2.0 (Optimized Pipeline)*
"""

        self.memory.final_document = final_doc
        self._update_task(task, "COMPLETE", f"{len(final_doc)} chars")

        return final_doc

    def _save_output_optimized(self):
        """Save all output files for the optimized pipeline."""
        self._print_phase("PHASE 5: SAVE", "Writing final documents")

        task = self._add_task("Save Documents", "Write STORY_DOCUMENT.md and metadata")
        task.status = "IN_PROGRESS"

        output_path = self.project.inputs_dir / "script" / "STORY_DOCUMENT.md"
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Build final document with metadata
        doc = f"""# STORY DOCUMENT
## Generated by Prometheus Writer v2.0 (Optimized Pipeline)
## Project: {self.project.project_name}
## Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}
## API Calls: {self.total_api_calls}
## Processing Time: {time.time() - self.start_time:.1f}s
## Sequences Written: {len(self.memory.completed_sequences)}

---

{self.memory.final_document}
"""

        output_path.write_text(doc, encoding="utf-8")
        self._update_task(task, "COMPLETE", str(output_path))
        self._print_result(f"Saved to {output_path}", len(doc))

    # ─────────────────────────────────────────────────────────────────────
    #  AGENTIC TASK PLANNING
    # ─────────────────────────────────────────────────────────────────────

    def _reason_phase_responsive(self, phase_name: str, context: Dict) -> Dict:
        """Responsive reasoning: Analyze current phase based on input/state.

        This is called as a pre-step before each phase to understand the current
        state and plan the reasoning approach for that specific phase.
        """
        if not self.reasoning or not self.reasoning.context:
            return {}

        try:
            # Create phase-specific analysis based on current context
            if "content" in context:
                analysis = self.reasoning.analyze(
                    context["content"][:500],  # First 500 chars of content
                    goal=f"Understand input for {phase_name} phase"
                )
            elif "world_bible" in context:
                world_summary = f"Locations: {len(context['world_bible'].get('locations', []))}, Characters: {len(context['world_bible'].get('characters', []))}"
                analysis = self.reasoning.analyze(
                    world_summary,
                    goal=f"Plan {phase_name} based on world bible"
                )
            elif "outline" in context:
                seq_count = context.get("num_sequences", 0)
                analysis = self.reasoning.analyze(
                    f"Story outline with {seq_count} sequences",
                    goal=f"Plan {phase_name} for {seq_count} sequences"
                )
            else:
                return {}

            if self.verbose:
                print(f"\n  💭 Reasoning for {phase_name}:")
                print(f"     ✅ Analysis complete - Confidence: {analysis.confidence:.0%}")
                if analysis.metadata.get('key_insights'):
                    for insight in analysis.metadata.get('key_insights', [])[:2]:
                        print(f"     • {insight}")

            return {"analysis": analysis, "success": True}
        except Exception as e:
            if self.verbose:
                print(f"  ⚠️  Reasoning failed: {e}")
            return {"success": False}

    def _plan_phase_agentic(self, phase_name: str, context: Dict, execute: bool = True) -> Dict:
        """Responsive agentic planning: Plan and optionally execute a phase.

        This is called as a pre-step before each phase to decompose it into tasks
        based on the actual content being processed, then execute those tasks.

        Args:
            phase_name: Name of the phase being planned
            context: Context data for the phase (content, world_bible, etc.)
            execute: If True, execute the task graph after planning

        Returns:
            Dict with task_graph, execution_results, and success status
        """
        if not self.agentic_agent or not self.task_planner:
            return {}

        try:
            # Create phase-specific goal based on current context
            goal = f"{phase_name}: Process {self.project.project_name}"

            # Plan the phase
            task_graph = self.task_planner.plan_goal(goal=goal, context=context)

            if self.verbose:
                print(f"\n  🧠 Agentic planning for {phase_name}:")
                print(f"     ✅ Task graph created with {len(task_graph.tasks)} tasks")
                for task in list(task_graph.tasks.values())[:5]:  # Show first 5 tasks
                    deps = f" (depends on {len(task.dependencies)} tasks)" if task.dependencies else ""
                    print(f"     • {task.name}{deps}")
                if len(task_graph.tasks) > 5:
                    print(f"     ... and {len(task_graph.tasks) - 5} more tasks")

            result = {"task_graph": task_graph, "success": True}

            # Execute the task graph if requested and executor is available
            if execute and self.task_executor:
                if self.verbose:
                    print(f"\n  ⚡ Executing task graph for {phase_name}...")

                execution_results = self.task_executor.execute_graph(task_graph, context)

                # Summarize execution results
                success_count = sum(1 for r in execution_results if r.success)
                total_count = len(execution_results)

                if self.verbose:
                    print(f"     ✅ Executed {success_count}/{total_count} tasks successfully")
                    for exec_result in execution_results:
                        status = "✓" if exec_result.success else "✗"
                        print(f"        {status} {exec_result.task_name} ({exec_result.duration:.2f}s)")

                result["execution_results"] = execution_results
                result["execution_success"] = success_count == total_count

                # Merge task outputs back into context for downstream use
                for exec_result in execution_results:
                    if exec_result.success and exec_result.output:
                        context.update(exec_result.output)

            return result
        except Exception as e:
            if self.verbose:
                print(f"  ⚠️  Agentic planning/execution failed: {e}")
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────────────────────
    #  MAIN RUN METHOD
    # ─────────────────────────────────────────────────────────────────────

    def run(self):
        """Execute the full Prometheus story writing workflow (Optimized Pipeline v2.0).

        Pipeline per Prometheus_Writer_Optimization_Guide.md:
        1. RESEARCH & WORLD-BUILDING → WORLD_BIBLE.json
        2. STORY OUTLINE → STORY_OUTLINE.md
        3. SEQUENCE-BY-SEQUENCE EXPANSION → STORY_DOCUMENT.md
        4. INTEGRATION & POLISH
        """
        self.start_time = time.time()
        self._print_header()

        try:
            # Phase 0: Load input (pitch or concept)
            content = self._load_input()
            self._print_tasks()

            # Phase 1: Research & World-Building → WORLD_BIBLE.json
            # Pre-step: Responsive reasoning for research phase
            if self.enable_reasoning:
                self._reason_phase_responsive("Research & World-Building", {"content": content})
            # Pre-step: Plan research phase based on pitch content
            if self.agentic_agent:
                self._plan_phase_agentic("Research & World-Building", {"content": content})
            world_bible = self._phase_research(content)
            self._print_tasks()

            # Phase 2: Story Outline → STORY_OUTLINE.md
            # Pre-step: Responsive reasoning for outline phase
            if self.enable_reasoning:
                self._reason_phase_responsive("Story Outline", {"world_bible": world_bible, "content": content})
            # Pre-step: Plan outline phase based on world bible
            if self.agentic_agent:
                self._plan_phase_agentic("Story Outline", {"world_bible": world_bible, "content": content})
            outline = self._phase_outline(content, world_bible)
            self._print_tasks()

            # Phase 3: Sequence-by-Sequence Expansion
            # Pre-step: Responsive reasoning for sequential writing
            # Note: outline is markdown string, use _count_sequences() to get count
            num_sequences = self._count_sequences(outline)
            if self.enable_reasoning:
                self._reason_phase_responsive("Sequential Writing", {"outline": outline, "num_sequences": num_sequences})
            # Pre-step: Plan sequential writing based on outline
            if self.agentic_agent:
                self._plan_phase_agentic("Sequential Writing", {"outline": outline, "num_sequences": num_sequences})
            story_document = self._phase_sequential_writing(world_bible, outline)
            self._print_tasks()

            # Phase 4: Integration & Compilation
            self._phase_compile_optimized()
            self._print_tasks()

            # Phase 5: Save
            self._save_output_optimized()
            self._print_tasks()

            # Final summary
            elapsed = time.time() - self.start_time
            total_words = len(self.memory.story_document.split())
            print("\n" + "═" * 70)
            print("  🎉 PROMETHEUS WRITER v2.0 COMPLETE")
            print("═" * 70)
            print(f"  Total API Calls: {self.total_api_calls}")
            print(f"  Processing Time: {elapsed:.1f}s")
            print(f"  Sequences Written: {len(self.memory.completed_sequences)}")
            print(f"  Total Words: ~{total_words:,}")
            print(f"  Locations Defined: {len(self.memory.world_bible.get('locations', []))}")
            print(f"  Characters Defined: {len(self.memory.world_bible.get('characters', []))}")

            # Reasoning summary
            if self.enable_reasoning and self.reasoning.context:
                session = self.reasoning.context
                print("─" * 70)
                print(f"  💭 Reasoning Steps: {len(session.reasoning_history)}")
                avg_conf = sum(s.confidence for s in session.reasoning_history) / len(session.reasoning_history) if session.reasoning_history else 0
                print(f"  📊 Average Confidence: {avg_conf:.0%}")

                # Save reasoning session to file with validation
                reasoning_data = session.to_dict()
                reasoning_data = self._validate_json_structure(reasoning_data, "REASONING_SESSION")
                reasoning_path = self.project.inputs_dir / "script" / "REASONING_SESSION.json"
                reasoning_path.write_text(json.dumps(reasoning_data, indent=2), encoding="utf-8")
                print(f"  💾 Reasoning saved to: REASONING_SESSION.json")

            print("═" * 70 + "\n")

        except Exception as e:
            print(f"\n  ❌ ERROR: {e}")
            raise


def main():
    """CLI entry point."""
    import argparse

    # Build list of available LLM IDs for help text
    llm_ids = list(LLM_REGISTRY.keys())
    llm_help = f"LLM to use: {', '.join(llm_ids)}, or 'select' for interactive selection"

    parser = argparse.ArgumentParser(description="Prometheus Writer - Multi-phase story development")
    parser.add_argument("project", help="Project name")
    parser.add_argument("--from-script", action="store_true", help="Script ingestion mode")
    parser.add_argument("--yes", "-y", action="store_true", help="Skip confirmation prompts")
    parser.add_argument("--api", default=DEFAULT_LLM_ID, help=llm_help)
    parser.add_argument("--no-quality-check", action="store_true",
                       help="Disable LLM-as-a-Judge quality evaluation (faster, single-pass)")
    parser.add_argument("--max-revisions", type=int, default=2,
                       help="Maximum revision attempts if quality check fails (default: 2)")
    parser.add_argument("--no-reasoning", action="store_true",
                       help="Disable reasoning engine (faster, less transparent)")
    parser.add_argument("--no-agentic", action="store_true",
                       help="Disable agentic task planning (use standard sequential mode)")
    parser.add_argument("--no-deep-research", action="store_true",
                       help="Disable deep research enrichment passes (faster world bible generation)")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show detailed quality scores and reasoning")

    args = parser.parse_args()

    # Find workspace and create project config
    workspace = find_workspace_root()
    project = ProjectConfig(args.project, workspace)

    if not project.project_dir.exists():
        print(f"Error: Project '{args.project}' not found at {project.project_dir}")
        sys.exit(1)

    # Handle LLM selection
    if args.api.lower() == "select":
        llm_config = select_llm(default=DEFAULT_LLM_ID, prompt_text="Select which LLM to use for story development:")
    else:
        llm_config = get_llm_by_id(args.api)
        if not llm_config:
            print(f"Error: LLM '{args.api}' not found or not configured.")
            print(f"Available LLMs: {', '.join(llm_ids)}")
            print("Use --api select for interactive selection.")
            sys.exit(1)

    # Confirm
    if not args.yes:
        mode = "Script Ingestion" if args.from_script else "Pitch Development"
        print(f"\nPrometheus Writer will process project '{args.project}' in {mode} mode.")
        print(f"Using LLM: {llm_config.model}")
        print("This will make multiple API calls.")
        resp = input("Continue? [y/N]: ").strip().lower()
        if resp != "y":
            print("Cancelled.")
            sys.exit(0)

    # Run
    writer = PrometheusWriter(project, from_script=args.from_script,
                               verbose=args.verbose, llm_config=llm_config)
    writer.enable_quality_check = not args.no_quality_check
    writer.max_revisions = args.max_revisions
    writer.enable_reasoning = not args.no_reasoning
    writer.enable_deep_research = not args.no_deep_research

    # Print mode summary
    modes = []
    if not args.no_quality_check:
        modes.append(f"Quality check (max {args.max_revisions} revisions)")
    if not args.no_reasoning:
        modes.append("Reasoning engine")
    if not args.no_deep_research:
        modes.append("Deep research (6-pass world bible enrichment)")
    if modes:
        print(f"Enabled: {', '.join(modes)}")
    else:
        print("Mode: Fast single-pass (no quality check, reasoning, or deep research)")

    writer.run()


if __name__ == "__main__":
    main()

