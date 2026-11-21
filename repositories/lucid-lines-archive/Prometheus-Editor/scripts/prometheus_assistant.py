#!/usr/bin/env python3
"""Prometheus Assistant - LLM-powered project file management assistant.

An interactive assistant that uses Gemini with function calling to help users
manage files within their project environment. The assistant is sandboxed to
only access files within the selected project folder.

Features:
- Read, write, create, and list files within the project
- Project-aware context (knows about characters, scripts, configs)
- Safe sandboxing - cannot access files outside the project
- Interactive conversation with tool use

Usage:
    python prometheus_assistant.py <project_name>
    python prometheus_assistant.py  # Interactive project selection
"""

from __future__ import annotations

import json
import os
import sys
import fnmatch
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib import error, request

# Load .env file from workspace root
try:
    from dotenv import load_dotenv
    # Find .env in parent directories
    current = Path(__file__).resolve().parent
    for _ in range(3):
        env_path = current / ".env"
        if env_path.exists():
            load_dotenv(env_path)
            break
        current = current.parent
except ImportError:
    pass  # dotenv not installed, rely on system env vars

from project_config import ProjectConfig, find_workspace_root

# Import LLM-as-a-Judge for quality evaluation
try:
    from llm_judge import LLMJudge, RubricType, JudgmentResult
    HAS_LLM_JUDGE = True
except ImportError:
    HAS_LLM_JUDGE = False

# Import image utilities
try:
    from image_utils import ImageUtils
    HAS_IMAGE_UTILS = True
except ImportError:
    HAS_IMAGE_UTILS = False

# Import omni-mind for fast tag/resource search
try:
    from omni_mind import get_omni_mind, OmniMind
    HAS_OMNI_MIND = True
except ImportError:
    HAS_OMNI_MIND = False

# Import reasoning engine for transparent decision-making
try:
    from reasoning_engine import ReasoningEngine, ReasoningStep, ReasoningContext
    HAS_REASONING = True
except ImportError:
    HAS_REASONING = False

# Import agentic components for deep reasoning and multi-tasking
try:
    from agentic_agent import AgenticAgent
    from agentic_task_planner import TaskPlanner, TaskPriority
    from agentic_reasoning_orchestrator import ReasoningOrchestrator
    from agentic_execution_manager import ExecutionManager
    from agentic_state_manager import StateManager
    from agentic_feedback_loop import FeedbackLoop
    from agentic_context_integration import AgenticContextIntegration
    HAS_AGENTIC = True
except ImportError:
    HAS_AGENTIC = False

# Import context engine for intelligent code retrieval
try:
    from context_engine import ContextEngine
    HAS_CONTEXT_ENGINE = True
except ImportError:
    HAS_CONTEXT_ENGINE = False

# Import capability checker for tool validation
try:
    from capability_checker import CapabilityChecker, ValidationStatus
    HAS_CAPABILITY_CHECKER = True
except ImportError:
    HAS_CAPABILITY_CHECKER = False

# Import JSON configurator for robust JSON repair
try:
    from json_configurator import JSONConfigurator
    HAS_JSON_CONFIGURATOR = True
except ImportError:
    HAS_JSON_CONFIGURATOR = False

# Import chunking infrastructure for large document handling
try:
    from chunk_manager import ChunkManager, ChunkMetadata, ChunkStatus, DocumentType
    from chunk_validator import ChunkValidator, ValidationType
    from archive_utils import atomic_append_chunk, checkpoint_chunks, load_chunks_from_checkpoint
    HAS_CHUNKING = True
except ImportError:
    HAS_CHUNKING = False


# ============================================================================
#  CONFIGURATION
# ============================================================================

# Gemini model for function calling - using 2.5 Flash stable for best tool support
GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

# Maximum iterations to prevent infinite loops
MAX_ITERATIONS = 20

# Agentic mode configuration
AGENTIC_MODE_ENABLED = True  # Enable agentic reasoning by default
CONTEXT_ENGINE_ENABLED = True  # Enable context engine for code retrieval
AGENTIC_VERBOSE = False  # Show agentic reasoning traces


# ============================================================================
#  TOOL DEFINITIONS
# ============================================================================

TOOL_DECLARATIONS = [
    {
        "name": "list_directory",
        "description": "List files and subdirectories in a directory within the project.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Relative path from project root. Use '.' for root."
                }
            },
            "required": ["path"]
        }
    },
    {
        "name": "read_file",
        "description": "Read the contents of a text file within the project.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Relative path to the file from project root."
                }
            },
            "required": ["path"]
        }
    },
    {
        "name": "write_file",
        "description": "Write or overwrite content to a file. Creates parent directories if needed.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path to the file."},
                "content": {"type": "string", "description": "Content to write."}
            },
            "required": ["path", "content"]
        }
    },
    {
        "name": "append_file",
        "description": "Append content to the end of an existing file.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path to the file."},
                "content": {"type": "string", "description": "Content to append."}
            },
            "required": ["path", "content"]
        }
    },
    {
        "name": "delete_file",
        "description": "Delete a file within the project. Cannot delete directories - use delete_directory for that.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path to delete."}
            },
            "required": ["path"]
        }
    },
    {
        "name": "delete_directory",
        "description": "Delete a directory and all its contents within the project. Use with caution - this permanently removes all files inside. Good for removing reference folders, unused asset folders, etc.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path to directory to delete."}
            },
            "required": ["path"]
        }
    },
    {
        "name": "create_directory",
        "description": "Create a new directory within the project.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path for new directory."}
            },
            "required": ["path"]
        }
    },
    {
        "name": "get_project_info",
        "description": "Get project structure info: characters, environments, props, key files.",
        "parameters": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "search_files",
        "description": "Search for files by name pattern. Supports wildcards: *.txt, *config*",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Filename pattern to search."},
                "directory": {"type": "string", "description": "Optional: limit to directory."}
            },
            "required": ["pattern"]
        }
    },
    {
        "name": "analyze_image",
        "description": "Analyze an image using Gemini AI to extract detailed information about scene content, characters, visual style, mood, and implied narrative. Returns a comprehensive report.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Relative path to the image file within the project."
                },
                "analysis_type": {
                    "type": "string",
                    "enum": ["full", "character", "scene", "style"],
                    "description": "Type of analysis: 'full' (comprehensive), 'character' (focus on people), 'scene' (focus on environment), 'style' (focus on visual style). Default: full"
                }
            },
            "required": ["path"]
        }
    },
    {
        "name": "story_analysis_protocol",
        "description": """Perform comprehensive story analysis on a batch of storyboard images (up to 6 at a time).
This protocol cross-references generated images with their storyboard prompts, character tags, and story context
from WORLD_BIBLE.json to evaluate narrative progression, visual consistency, and identify errors.

Use this tool when:
- Reviewing storyboard progression and narrative flow
- Checking if generated images match their prompts
- Identifying character consistency issues across shots
- Finding visual or narrative errors the user mentions
- Learning about story progression and scene transitions
- Validating that images align with the story bible

Returns detailed analysis including:
- Per-image analysis with prompt comparison
- Character consistency across the batch
- Narrative progression assessment
- Visual style consistency
- Identified issues and recommendations""",
        "parameters": {
            "type": "object",
            "properties": {
                "image_paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of 1-6 image paths (relative to project root) to analyze as a sequence. Order matters for narrative flow analysis.",
                    "maxItems": 6
                },
                "analysis_focus": {
                    "type": "string",
                    "enum": ["full", "narrative", "character_consistency", "prompt_accuracy", "visual_style"],
                    "description": "Focus of analysis: 'full' (comprehensive), 'narrative' (story progression), 'character_consistency' (character appearance across shots), 'prompt_accuracy' (how well images match prompts), 'visual_style' (style consistency). Default: full"
                },
                "include_prompts": {
                    "type": "boolean",
                    "description": "Whether to load and cross-reference with Storyboard_Prompts.txt. Default: true"
                },
                "include_story_context": {
                    "type": "boolean",
                    "description": "Whether to load WORLD_BIBLE.json for story context. Default: true"
                }
            },
            "required": ["image_paths"]
        }
    },
    {
        "name": "edit_image",
        "description": """Edit a single image using Nano Banana Pro (Gemini 3 Pro Image Preview).
This tool allows you to modify an existing storyboard image with an edit prompt.
The original image is used as a reference, and character reference sheets can be included
to ensure character consistency during the edit.

Use this tool when:
- User asks to fix or modify a specific image
- Correcting character appearance issues
- Adjusting scene elements (lighting, composition, props)
- Regenerating a shot with specific changes
- Fixing errors identified in story analysis

The original image is archived before editing, so changes can be reverted if needed.""",
        "parameters": {
            "type": "object",
            "properties": {
                "image_path": {
                    "type": "string",
                    "description": "Path to the image to edit (relative to project root)"
                },
                "edit_prompt": {
                    "type": "string",
                    "description": "Description of the edit to make. Be specific about what to change while preserving other elements."
                },
                "character_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of character IDs (from character_config.json) to include as references for consistency"
                },
                "aspect_ratio": {
                    "type": "string",
                    "enum": ["16:9", "9:16"],
                    "description": "Output aspect ratio. Default: 16:9"
                },
                "archive_original": {
                    "type": "boolean",
                    "description": "Whether to archive the original before overwriting. Default: true"
                }
            },
            "required": ["image_path", "edit_prompt"]
        }
    },
    {
        "name": "edit_images_batch",
        "description": """Edit multiple images using Nano Banana Pro in a batch operation.
Each image can have its own edit prompt, or a single prompt can be applied to all images.
Useful for making consistent changes across multiple shots or fixing recurring issues.

Use this tool when:
- Applying the same fix to multiple images (e.g., "make all backgrounds more vibrant")
- Fixing character consistency across a sequence of shots
- Batch correcting issues identified in story analysis
- Regenerating multiple shots with similar adjustments

All original images are archived before editing.""",
        "parameters": {
            "type": "object",
            "properties": {
                "edits": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "image_path": {"type": "string"},
                            "edit_prompt": {"type": "string"},
                            "character_ids": {"type": "array", "items": {"type": "string"}}
                        },
                        "required": ["image_path", "edit_prompt"]
                    },
                    "description": "List of edit operations. Each has image_path, edit_prompt, and optional character_ids."
                },
                "aspect_ratio": {
                    "type": "string",
                    "enum": ["16:9", "9:16"],
                    "description": "Output aspect ratio for all images. Default: 16:9"
                }
            },
            "required": ["edits"]
        }
    },
    # ============================================================================
    #  OMNI-MIND TOOLS - Fast Tag/Resource Search
    # ============================================================================
    {
        "name": "omni_find_related",
        "description": """Find all resources, related tags, and mentions related to a specific tag using Omni-Mind.
This is the FASTEST way to find files and relationships in the project.

Use this tool when:
- User asks "what files use this character/location/prop?"
- User asks "find everything related to [TAG]"
- User wants to see all images featuring a character
- User wants to understand tag dependencies and relationships
- Looking for resources that might be affected by a change

Returns:
- All resources (images, files) associated with the tag
- Related tags that co-occur with this tag
- All mentions of the tag across project files
- Tag metadata (type, first seen, mention count)""",
        "parameters": {
            "type": "object",
            "properties": {
                "tag": {
                    "type": "string",
                    "description": "The tag to search for (e.g., 'MARCUS', 'LOC_OFFICE', 'CHAR_MEI')"
                }
            },
            "required": ["tag"]
        }
    },
    {
        "name": "omni_get_affected_resources",
        "description": """Get all resources that would be affected if a tag changes using Omni-Mind.
This helps understand the impact of modifying a character, location, or prop.

Use this tool when:
- User asks "what would be affected if I change [TAG]?"
- Planning changes to a character's appearance
- Evaluating impact of modifying a location or prop
- Understanding dependencies before making edits

Returns list of all resources (images, files) that reference the tag.""",
        "parameters": {
            "type": "object",
            "properties": {
                "tag": {
                    "type": "string",
                    "description": "The tag to check impact for"
                }
            },
            "required": ["tag"]
        }
    },
    {
        "name": "omni_search_tags",
        "description": """Search for tags by partial name or type using Omni-Mind.
Fast lookup of all registered tags in the project.

Use this tool when:
- User asks "what characters are in this project?"
- User asks "list all locations"
- User wants to find tags matching a pattern
- Exploring available tags in the project

Returns matching tags with their types and resource counts.""",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Partial tag name to search for (case-insensitive). Leave empty to list all."
                },
                "tag_type": {
                    "type": "string",
                    "enum": ["character", "location", "environment", "prop", "brand", "style", "unknown"],
                    "description": "Optional: filter by tag type"
                }
            },
            "required": []
        }
    },
    {
        "name": "omni_get_summary",
        "description": """Get a summary of all tracked tags and resources in Omni-Mind.
Provides an overview of the project's tag ecosystem.

Use this tool when:
- User asks for project overview
- User wants to understand what's tracked
- Starting a session and need context about the project

Returns counts and breakdowns of tags, resources, and relationships.""",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "omni_find_frames_by_tag",
        "description": """Find all frames/shots where a specific tag appears using Omni-Mind.
Fast frame-aware lookup for constant-time queries.

Use this tool when:
- User asks "which frames have [CHARACTER]?"
- User wants to see all shots featuring a location
- Planning edits and need to know affected frames
- Building shot lists for specific characters/locations

Returns list of frame IDs (e.g., 1.1, 1.1a, 1.2) where the tag appears.""",
        "parameters": {
            "type": "object",
            "properties": {
                "tag": {
                    "type": "string",
                    "description": "The tag to search for (e.g., 'MARCUS', 'LOC_OFFICE')"
                }
            },
            "required": ["tag"]
        }
    },
    {
        "name": "omni_find_tags_by_frame",
        "description": """Find all tags mentioned in a specific frame/shot using Omni-Mind.
Fast frame-to-tags lookup.

Use this tool when:
- User asks "what characters/locations are in frame 1.1?"
- Building context for a specific shot
- Understanding all elements in a frame
- Planning frame edits

Returns list of all tags (characters, locations, props, etc.) in that frame.""",
        "parameters": {
            "type": "object",
            "properties": {
                "frame_id": {
                    "type": "string",
                    "description": "The frame ID to search for (e.g., '1.1', '1.1a', '2.3')"
                }
            },
            "required": ["frame_id"]
        }
    },
    {
        "name": "omni_scan_project",
        "description": """Scan the project to update Omni-Mind with current tags and resources.
This refreshes the omni-mind database by scanning all project files.

Use this tool when:
- User says the data seems outdated
- After major project changes
- When omni-mind returns unexpected results
- User explicitly asks to refresh/rescan

Scans: WORLD_BIBLE.json, character_config.json, Storyboard_Prompts.txt, and output images.""",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    # ============================================================================
    #  PROMETHEUS PIPELINE TOOLS - Writer & Director Integration
    # ============================================================================
    {
        "name": "run_prometheus_writer",
        "description": """Run Prometheus Writer to create or update story documents from a pitch or script.

Use this tool when:
- User wants to create a new story from a pitch
- User wants to convert a script to tagged format
- User asks to "write the story" or "create world bible"
- User mentions needing STORY_DOCUMENT.md or WORLD_BIBLE.json
- User wants to regenerate or update story content

The Writer will:
1. Analyze the input (pitch.md or script files)
2. Create WORLD_BIBLE.json with characters, locations, props
3. Generate STORY_DOCUMENT.md with tagged scenes

Options:
- target_file: Specific file to process (default: auto-detect)
- mode: 'pitch' (from pitch.md) or 'script' (from full script)
- dry_run: Preview without making changes""",
        "parameters": {
            "type": "object",
            "properties": {
                "target_file": {
                    "type": "string",
                    "description": "Specific input file to process (relative path). Leave empty for auto-detection."
                },
                "mode": {
                    "type": "string",
                    "enum": ["pitch", "script", "auto"],
                    "description": "Processing mode: 'pitch' (from pitch.md), 'script' (from screenplay), 'auto' (detect). Default: auto"
                },
                "dry_run": {
                    "type": "boolean",
                    "description": "If true, show what would be done without making changes. Default: false"
                }
            },
            "required": []
        }
    },
    {
        "name": "run_prometheus_director",
        "description": """Run Prometheus Director to create storyboard prompts from story documents.

Use this tool when:
- User wants to create storyboard prompts
- User asks to "direct the story" or "create shots"
- User mentions needing Storyboard_Prompts.txt
- User wants to expand Beat_Up.md into detailed prompts
- User wants to regenerate specific sequences or shots

The Director will:
1. Parse STORY_DOCUMENT.md or Beat_Up.md
2. Expand each shot into detailed visual prompts
3. Save to Storyboard_Prompts.txt

Options:
- input_source: 'story' (from STORY_DOCUMENT.md) or 'beat' (from Beat_Up.md)
- sequence: Process only a specific sequence number
- shot_range: Process only specific shots (e.g., "1.1-1.5")
- dry_run: Preview without making changes""",
        "parameters": {
            "type": "object",
            "properties": {
                "input_source": {
                    "type": "string",
                    "enum": ["story", "beat", "auto"],
                    "description": "Input source: 'story' (STORY_DOCUMENT.md), 'beat' (Beat_Up.md), 'auto' (detect). Default: auto"
                },
                "sequence": {
                    "type": "integer",
                    "description": "Process only this sequence number (e.g., 1, 2, 3)"
                },
                "shot_range": {
                    "type": "string",
                    "description": "Process only shots in range (e.g., '1.1-1.5' or '2.3')"
                },
                "dry_run": {
                    "type": "boolean",
                    "description": "If true, show what would be done without making changes. Default: false"
                }
            },
            "required": []
        }
    },
    {
        "name": "run_beat_writer",
        "description": """Run Beat Writer to create shot breakdowns from story documents.

Use this tool when:
- User wants to create shot-by-shot breakdowns
- User asks to "break down the story" or "create beats"
- User mentions needing Beat_Up.md
- User wants cinematic shot planning with sub-frames

The Beat Writer will:
1. Parse STORY_DOCUMENT.md
2. Break each scene into sub-shots (1.1a, 1.1b, 1.1c...)
3. Assign shot types (KF, DLG, RXN, BRL, INS, ACT)
4. Save to Beat_Up.md

Options:
- sequence: Process only a specific sequence number
- dry_run: Preview without making changes""",
        "parameters": {
            "type": "object",
            "properties": {
                "sequence": {
                    "type": "integer",
                    "description": "Process only this sequence number"
                },
                "dry_run": {
                    "type": "boolean",
                    "description": "If true, show what would be done without making changes. Default: false"
                }
            },
            "required": []
        }
    },
    {
        "name": "add_character_tags",
        "description": """Add [TAG] markers to Storyboard_Prompts.txt for consistent character detection.

This tool scans Storyboard_Prompts.txt for character name variations and adds explicit [TAG] markers
to ensure the character system always detects them correctly. This is useful after creating new characters
or when prompts mention characters by name without explicit tags.

Use this tool when:
- User asks to "add tags to prompts" or "tag the storyboard"
- User mentions character names aren't being detected
- After creating new characters and needing to tag existing prompts
- User wants to ensure consistent character detection across all shots

Options:
- dry_run: If true, show what would be changed without making changes. Default: false""",
        "parameters": {
            "type": "object",
            "properties": {
                "dry_run": {
                    "type": "boolean",
                    "description": "If true, preview changes without modifying the file. Default: false"
                }
            },
            "required": []
        }
    },
    # ============================================================================
    #  CHUNKING TOOLS - Large Document Handling
    # ============================================================================
    {
        "name": "chunk_document",
        "description": """Break a large document into validated chunks for token-safe processing.

This tool splits large documents (world bibles, story documents, storyboard prompts) into
smaller chunks that avoid API token limits. Each chunk is validated before persistence.

Use this tool when:
- User wants to process a very large document
- Document generation is hitting token limits
- User wants to build documents incrementally
- User needs resumable document generation

Options:
- document_type: Type of document (world_bible, story_document, storyboard_prompts, etc.)
- max_chunk_tokens: Maximum tokens per chunk (default: 1500)
- validate: Whether to validate chunks with Claude Haiku (default: true)""",
        "parameters": {
            "type": "object",
            "properties": {
                "document_path": {
                    "type": "string",
                    "description": "Path to the document to chunk (relative to project root)"
                },
                "document_type": {
                    "type": "string",
                    "enum": ["world_bible", "story_document", "storyboard_prompts", "character_bible", "research_doc"],
                    "description": "Type of document being chunked"
                },
                "max_chunk_tokens": {
                    "type": "integer",
                    "description": "Maximum tokens per chunk. Default: 1500"
                },
                "validate": {
                    "type": "boolean",
                    "description": "Whether to validate chunks. Default: true"
                }
            },
            "required": ["document_path", "document_type"]
        }
    },
    {
        "name": "reconstruct_document",
        "description": """Reconstruct a complete document from stored chunks.

This tool reassembles a document that was previously split into chunks.
Useful for viewing the complete document or exporting it.

Use this tool when:
- User wants to see the complete chunked document
- User wants to export a document built from chunks
- User needs to verify document integrity
- User wants to merge chunks into a single file""",
        "parameters": {
            "type": "object",
            "properties": {
                "document_type": {
                    "type": "string",
                    "enum": ["world_bible", "story_document", "storyboard_prompts", "character_bible", "research_doc"],
                    "description": "Type of document to reconstruct"
                },
                "output_path": {
                    "type": "string",
                    "description": "Optional: path to save reconstructed document. If not provided, returns content."
                }
            },
            "required": ["document_type"]
        }
    },
    {
        "name": "get_chunk_status",
        "description": """Get status of chunks for a document type.

Shows which chunks have been created, validated, and persisted.

Use this tool when:
- User wants to check progress on chunked document generation
- User wants to see which chunks are complete
- User needs to understand chunk dependencies
- User wants to resume interrupted generation""",
        "parameters": {
            "type": "object",
            "properties": {
                "document_type": {
                    "type": "string",
                    "enum": ["world_bible", "story_document", "storyboard_prompts", "character_bible", "research_doc"],
                    "description": "Type of document to check"
                }
            },
            "required": ["document_type"]
        }
    },
    {
        "name": "clear_chunks",
        "description": """Clear all chunks for a document type.

Removes all stored chunks and checkpoints for a specific document type.
Use with caution - this cannot be undone.

Use this tool when:
- User wants to restart document generation
- User wants to clear failed chunks
- User needs to free up space
- User explicitly asks to clear chunks""",
        "parameters": {
            "type": "object",
            "properties": {
                "document_type": {
                    "type": "string",
                    "enum": ["world_bible", "story_document", "storyboard_prompts", "character_bible", "research_doc"],
                    "description": "Type of document chunks to clear"
                },
                "confirm": {
                    "type": "boolean",
                    "description": "Must be true to confirm deletion. Default: false"
                }
            },
            "required": ["document_type", "confirm"]
        }
    },
    # ============================================================================
    #  STORYBOARD IMAGE GENERATION TOOLS
    # ============================================================================
    {
        "name": "generate_storyboard",
        "description": """Generate storyboard IMAGES from Storyboard_Prompts.txt.

This tool creates actual images for each shot defined in Storyboard_Prompts.txt.
It uses character reference images from inputs/characters/ for consistency.

IMPORTANT: This generates IMAGES, not prompts. Use run_prometheus_director to create prompts first.

Use this tool when:
- User asks to "generate storyboard images" or "create the storyboard"
- User wants to "render the shots" or "make the images"
- User says "generate images from prompts"
- Storyboard_Prompts.txt exists and user wants images created

Supports two image generators:
- seedream (default): Best for character consistency, uses Replicate API
- gemini: Alternative using Gemini API (Nano Banana Pro)

Options:
- start_shot: Starting shot ID (e.g., "1.1"). If not set, starts from beginning.
- end_shot: Ending shot ID (e.g., "2.5"). If not set, goes to end.
- generator: "seedream" (default) or "gemini"
- archive_existing: Archive existing images before regenerating (default: true)
- verbose: Enable detailed logging (default: false)""",
        "parameters": {
            "type": "object",
            "properties": {
                "start_shot": {
                    "type": "string",
                    "description": "Starting shot ID (e.g., '1.1', '2.3a'). Leave empty to start from beginning."
                },
                "end_shot": {
                    "type": "string",
                    "description": "Ending shot ID (e.g., '1.5', '3.2'). Leave empty to go to end."
                },
                "generator": {
                    "type": "string",
                    "enum": ["seedream", "gemini"],
                    "description": "Image generator: 'seedream' (best consistency, default) or 'gemini'. Default: seedream"
                },
                "archive_existing": {
                    "type": "boolean",
                    "description": "Archive existing images before regenerating. Default: true"
                },
                "verbose": {
                    "type": "boolean",
                    "description": "Enable detailed logging. Default: false"
                }
            },
            "required": []
        }
    },
    {
        "name": "regenerate_shots",
        "description": """Regenerate specific storyboard shots by their IDs.

This tool regenerates only the specified shots without regenerating the entire storyboard.
Useful for fixing individual shots that didn't turn out well.

Use this tool when:
- User asks to "redo shot 1.3" or "regenerate these shots"
- User wants to fix specific shots without regenerating everything
- User identifies specific shots that need improvement
- After editing prompts for specific shots

Options:
- shot_ids: List of shot IDs to regenerate (REQUIRED)
- generator: "seedream" (default) or "gemini"
- archive_existing: Archive existing images before regenerating (default: true)""",
        "parameters": {
            "type": "object",
            "properties": {
                "shot_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of shot IDs to regenerate (e.g., ['1.1', '2.3', '3.1a'])"
                },
                "generator": {
                    "type": "string",
                    "enum": ["seedream", "gemini"],
                    "description": "Image generator: 'seedream' (default) or 'gemini'. Default: seedream"
                },
                "archive_existing": {
                    "type": "boolean",
                    "description": "Archive existing images before regenerating. Default: true"
                }
            },
            "required": ["shot_ids"]
        }
    },
    {
        "name": "validate_storyboard_format",
        "description": """Validate and auto-fix storyboard prompt format.

This tool checks if Storyboard_Prompts.txt uses the correct format and can auto-fix common issues.

Expected format:
    SHOT X.Y | Title
    Prompt:
    [prompt text...]
    Aspect Ratio: 16:9

Can auto-fix these formats:
- Markdown: ## Shot X.Y
- Numbered: X.Y - Title
- Bracketed: [Shot X.Y]

Use this tool when:
- generate_storyboard fails with "No shots found"
- User reports format issues with prompts
- Before running generate_storyboard to ensure format is correct
- After manually editing Storyboard_Prompts.txt

Note: This validation runs automatically before generate_storyboard, but can be called explicitly.""",
        "parameters": {
            "type": "object",
            "properties": {
                "auto_fix": {
                    "type": "boolean",
                    "description": "If true, attempt to auto-fix format issues. Default: true"
                }
            },
            "required": []
        }
    },
    {
        "name": "run_character_labeler",
        "description": """Run the character labeler to process reference images.

This tool scans reference folders (characters, environment, props, branding, style_moodboard)
and creates labeled versions of reference images with name overlays. It also updates
character_config.json with the analysis results.

Use this tool when:
- User adds new reference images to the project
- User asks to "refresh" or "update" character references
- After editing a reference image (this is done automatically, but can be run manually)
- User reports that character references are not being recognized
- Before running generate_storyboard to ensure all references are up to date

The labeler:
1. Finds reference images in each entity folder
2. Analyzes them with Gemini to extract visual descriptions
3. Creates labeled versions with name overlays (e.g., [MEI], [LOC_OFFICE])
4. Updates character_config.json with the results
5. Updates WORLD_BIBLE.json with visual descriptions""",
        "parameters": {
            "type": "object",
            "properties": {
                "entity_id": {
                    "type": "string",
                    "description": "Optional: specific entity to process (e.g., 'mei', 'loc_office'). If not provided, processes all entities."
                },
                "force": {
                    "type": "boolean",
                    "description": "If true, re-analyze even if already processed. Default: false"
                }
            },
            "required": []
        }
    },
    # ============================================================================
    #  TASK MANAGEMENT TOOLS - Agentic Planning & Execution
    # ============================================================================
    {
        "name": "create_task_plan",
        "description": """Create a structured task plan for a complex goal.

This tool breaks down a complex user request into a hierarchical task plan with
parent tasks and subtasks. Use this for multi-step operations.

Use this tool when:
- User asks for something that requires multiple steps
- User wants to "plan" or "break down" a complex task
- You need to organize work before executing
- User asks for a project-wide operation

Returns a task plan with IDs that can be used with update_task_status.""",
        "parameters": {
            "type": "object",
            "properties": {
                "goal": {
                    "type": "string",
                    "description": "The overall goal to accomplish"
                },
                "tasks": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "Task name"},
                            "description": {"type": "string", "description": "Task description"},
                            "subtasks": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "name": {"type": "string"},
                                        "description": {"type": "string"}
                                    }
                                },
                                "description": "Optional subtasks"
                            }
                        },
                        "required": ["name"]
                    },
                    "description": "List of tasks with optional subtasks"
                }
            },
            "required": ["goal", "tasks"]
        }
    },
    {
        "name": "update_task_status",
        "description": """Update the status of a task in the current plan.

Use this tool to mark tasks as in_progress, complete, or failed as you work through them.

Use this tool when:
- Starting work on a task (set to in_progress)
- Completing a task (set to complete)
- A task fails (set to failed with reason)
- User asks about task progress""",
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "The task ID to update"
                },
                "status": {
                    "type": "string",
                    "enum": ["not_started", "in_progress", "complete", "failed", "cancelled"],
                    "description": "New status for the task"
                },
                "message": {
                    "type": "string",
                    "description": "Optional message about the status change (e.g., failure reason)"
                }
            },
            "required": ["task_id", "status"]
        }
    },
    {
        "name": "get_task_plan",
        "description": """Get the current task plan and status.

Returns the current task plan with status of all tasks.

Use this tool when:
- User asks "what's the plan?" or "show me the tasks"
- You need to check which tasks are complete
- Resuming work after a pause
- User wants to see progress""",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "repair_json",
        "description": """Repair malformed JSON using progressive repair strategies.

This tool can fix common JSON issues like:
- Trailing commas
- Single quotes instead of double quotes
- Unquoted keys
- Missing braces or brackets
- Incomplete structures
- Embedded text or comments

Can repair from either a JSON string or a file path. If a file path is provided
and auto_fix is true, the repaired JSON will be saved back to the file.

Use this tool when:
- JSON files have syntax errors
- LLM responses contain malformed JSON
- Validating configuration files (character_config.json, WORLD_BIBLE.json)
- Fixing JSON parsing errors""",
        "parameters": {
            "type": "object",
            "properties": {
                "json_string": {
                    "type": "string",
                    "description": "The malformed JSON string to repair. Either this or file_path must be provided."
                },
                "file_path": {
                    "type": "string",
                    "description": "Path to a JSON file to repair. Either this or json_string must be provided."
                },
                "auto_fix": {
                    "type": "boolean",
                    "description": "If true and file_path is provided, save the repaired JSON back to the file. Default: true"
                }
            },
            "required": []
        }
    }
]

# ============================================================================
#  SELF-RECOGNIZING CUE PATTERNS - Automatic Tool Selection
# ============================================================================

TOOL_CUE_PATTERNS = {
    # Omni-Mind cues
    "omni_find_related": [
        r"what files? (?:use|have|contain|reference|mention) (?:the )?(\w+)",
        r"find (?:everything|all|files) (?:related to|about|with) (\w+)",
        r"where is (\w+) (?:used|mentioned|referenced)",
        r"show me (?:all )?(\w+) (?:files|images|resources)",
    ],
    "omni_get_affected_resources": [
        r"what (?:would be )?affected (?:if|by|when) (?:I )?(?:change|modify|update) (\w+)",
        r"impact (?:of )?(?:changing|modifying) (\w+)",
        r"dependencies (?:of|for) (\w+)",
    ],
    "omni_scan_project": [
        r"(?:refresh|rescan|update) (?:the )?(?:project|omni.?mind|tags?|database)",
        r"data (?:seems? )?(?:outdated|old|stale)",
    ],
    # Writer cues
    "run_prometheus_writer": [
        r"(?:write|create|generate) (?:the )?(?:story|world.?bible|story.?document)",
        r"(?:convert|process) (?:the )?(?:pitch|script)",
        r"(?:need|want|create) (?:a )?world.?bible",
        r"(?:need|want|create) (?:a )?story.?document",
    ],
    # Director cues
    "run_prometheus_director": [
        r"(?:create|generate|make) (?:the )?(?:storyboard|prompts?|shots?)",
        r"(?:direct|expand) (?:the )?(?:story|beats?|scenes?)",
        r"(?:need|want) (?:storyboard )?prompts?",
    ],
    # Beat Writer cues
    "run_beat_writer": [
        r"(?:create|generate|make) (?:the )?(?:beats?|shot.?breakdown|sub.?shots?)",
        r"(?:break down|breakdown) (?:the )?(?:story|scenes?)",
        r"(?:need|want) beat.?up",
    ],
    # Story analysis cues
    "story_analysis_protocol": [
        r"(?:analyze|review|check) (?:the )?(?:storyboard|images?|shots?)",
        r"(?:compare|match) (?:images? )?(?:to|with) prompts?",
        r"(?:find|check for) (?:errors?|issues?|problems?) (?:in )?(?:the )?(?:images?|storyboard)",
    ],
    # Character tagging cues
    "add_character_tags": [
        r"(?:add|tag) (?:character )?tags? (?:to|in) (?:the )?(?:prompts?|storyboard)",
        r"(?:tag|mark) (?:the )?(?:characters?|prompts?)",
        r"(?:ensure|make sure) (?:characters? )?(?:are )?(?:tagged|detected)",
        r"(?:add|insert) \[TAG\] markers?",
    ],
    # Chunking cues
    "chunk_document": [
        r"(?:chunk|split|break) (?:the )?(?:document|file|content)",
        r"(?:process|handle) (?:large|big) documents?",
        r"(?:avoid|prevent) token limits?",
        r"(?:incremental|piecewise) (?:document|generation)",
    ],
    "reconstruct_document": [
        r"(?:reconstruct|reassemble|merge) (?:the )?(?:document|chunks?)",
        r"(?:combine|join) chunks? (?:into|to) (?:a )?(?:complete )?document",
        r"(?:export|save) (?:the )?(?:complete )?document",
    ],
    "get_chunk_status": [
        r"(?:check|show|get) (?:chunk|progress) status",
        r"(?:what|which) chunks? (?:are )?(?:complete|done|pending)",
        r"(?:progress|status) (?:on|of) (?:document )?generation",
    ],
    "clear_chunks": [
        r"(?:clear|delete|remove) (?:all )?chunks?",
        r"(?:restart|reset) (?:document )?generation",
        r"(?:clean up|cleanup) chunks?",
    ],
    # Storyboard image generation cues
    "generate_storyboard": [
        r"(?:generate|create|make|render) (?:the )?(?:storyboard )?images?",
        r"(?:generate|create|make) (?:images? )?from (?:the )?prompts?",
        r"(?:render|build) (?:the )?storyboard",
        r"(?:create|make) (?:the )?(?:actual )?images?",
        r"(?:run|start) (?:image )?generation",
    ],
    "regenerate_shots": [
        r"(?:regenerate|redo|remake) (?:shot|shots?) (\d+\.\d+\w?)",
        r"(?:fix|redo) (?:these|specific) shots?",
        r"(?:regenerate|redo) (?:only )?(?:shot|shots?) (\d+)",
    ],
    # Task management cues
    "create_task_plan": [
        r"(?:plan|break down|organize) (?:the )?(?:task|work|steps?)",
        r"(?:create|make) (?:a )?(?:task )?plan",
        r"(?:what|how) (?:are )?(?:the )?steps?",
        r"(?:let's|lets) plan (?:this|out)",
    ],
    "update_task_status": [
        r"(?:mark|set) (?:task|step) (?:as )?(?:complete|done|finished)",
        r"(?:update|change) (?:task|step) status",
        r"(?:task|step) (?:is )?(?:complete|done|failed)",
    ],
    "get_task_plan": [
        r"(?:show|get|what's) (?:the )?(?:task )?plan",
        r"(?:what|which) tasks? (?:are )?(?:left|remaining|pending)",
        r"(?:show|check) (?:task )?progress",
    ],
    # Format validation cues
    "validate_storyboard_format": [
        r"(?:validate|check|verify) (?:storyboard )?(?:prompt )?format",
        r"(?:fix|repair) (?:storyboard )?format",
        r"no shots found",
        r"format (?:error|issue|problem)",
        r"(?:storyboard|prompts?) (?:format )?(?:is )?(?:wrong|invalid|broken)",
    ],
    # Character labeler cues
    "run_character_labeler": [
        r"(?:run|refresh|update) (?:the )?(?:character )?labeler",
        r"(?:label|process) (?:reference )?images?",
        r"(?:update|refresh) (?:character )?(?:config|references?)",
        r"(?:create|generate) labeled (?:images?|references?)",
        r"character (?:references? )?(?:not )?(?:recognized|found|working)",
    ],
}


# ============================================================================
#  TOOL EXECUTOR - Sandboxed File Operations
# ============================================================================

class ToolExecutor:
    """Executes tool calls with project sandboxing and capability validation."""

    def __init__(self, project: ProjectConfig):
        self.project = project
        self.project_root = project.project_dir.resolve()
        # Initialize capability checker for tool validation
        self.capability_checker = CapabilityChecker() if HAS_CAPABILITY_CHECKER else None
        # Execution trace for transparency
        self.last_validation_result = None

    def _validate_path(self, relative_path: str) -> Path:
        """Validate and resolve a path, ensuring it's within the project."""
        if not relative_path or relative_path == ".":
            return self.project_root

        full_path = (self.project_root / relative_path).resolve()

        # Security check: ensure path is within project
        try:
            full_path.relative_to(self.project_root)
        except ValueError:
            raise PermissionError(f"Access denied: '{relative_path}' is outside project")

        return full_path

    def execute(self, function_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a tool function and return the result."""
        # Validate capabilities before execution
        if self.capability_checker:
            validation = self.capability_checker.validate(function_name, args)
            self.last_validation_result = validation

            if not validation.can_execute:
                error_msg = self.capability_checker.format_capability_error(validation)
                return {
                    "success": False,
                    "error": error_msg,
                    "validation_status": validation.status.value,
                    "alternatives": validation.alternatives
                }

        try:
            if function_name == "list_directory":
                return self._list_directory(args.get("path", "."))
            elif function_name == "read_file":
                return self._read_file(args["path"])
            elif function_name == "write_file":
                return self._write_file(args["path"], args["content"])
            elif function_name == "append_file":
                return self._append_file(args["path"], args["content"])
            elif function_name == "delete_file":
                return self._delete_file(args["path"])
            elif function_name == "delete_directory":
                return self._delete_directory(args["path"])
            elif function_name == "create_directory":
                return self._create_directory(args["path"])
            elif function_name == "get_project_info":
                return self._get_project_info()
            elif function_name == "search_files":
                return self._search_files(args["pattern"], args.get("directory", ""))
            elif function_name == "analyze_image":
                return self._analyze_image(args["path"], args.get("analysis_type", "full"))
            elif function_name == "story_analysis_protocol":
                return self._story_analysis_protocol(
                    image_paths=args.get("image_paths", []),
                    analysis_focus=args.get("analysis_focus", "full"),
                    include_prompts=args.get("include_prompts", True),
                    include_story_context=args.get("include_story_context", True)
                )
            elif function_name == "edit_image":
                return self._edit_image(
                    image_path=args["image_path"],
                    edit_prompt=args["edit_prompt"],
                    character_ids=args.get("character_ids", []),
                    aspect_ratio=args.get("aspect_ratio", "16:9"),
                    archive_original=args.get("archive_original", True)
                )
            elif function_name == "edit_images_batch":
                return self._edit_images_batch(
                    edits=args["edits"],
                    aspect_ratio=args.get("aspect_ratio", "16:9")
                )
            # Omni-Mind tools
            elif function_name == "omni_find_related":
                return self._omni_find_related(args["tag"])
            elif function_name == "omni_get_affected_resources":
                return self._omni_get_affected_resources(args["tag"])
            elif function_name == "omni_search_tags":
                return self._omni_search_tags(
                    query=args.get("query", ""),
                    tag_type=args.get("tag_type"),
                    search_mode=args.get("search_mode", "substring")
                )
            elif function_name == "omni_find_frames_by_tag":
                return self._omni_find_frames_by_tag(args["tag"])
            elif function_name == "omni_find_tags_by_frame":
                return self._omni_find_tags_by_frame(args["frame_id"])
            elif function_name == "omni_get_summary":
                return self._omni_get_summary()
            elif function_name == "omni_scan_project":
                return self._omni_scan_project()
            # Prometheus Pipeline tools
            elif function_name == "run_prometheus_writer":
                return self._run_prometheus_writer(
                    target_file=args.get("target_file"),
                    mode=args.get("mode", "auto"),
                    dry_run=args.get("dry_run", False)
                )
            elif function_name == "run_prometheus_director":
                return self._run_prometheus_director(
                    input_source=args.get("input_source", "auto"),
                    sequence=args.get("sequence"),
                    shot_range=args.get("shot_range"),
                    dry_run=args.get("dry_run", False)
                )
            elif function_name == "run_beat_writer":
                return self._run_beat_writer(
                    sequence=args.get("sequence"),
                    dry_run=args.get("dry_run", False)
                )
            elif function_name == "add_character_tags":
                return self._add_character_tags(
                    dry_run=args.get("dry_run", False)
                )
            # Storyboard generation tools
            elif function_name == "generate_storyboard":
                return self._generate_storyboard(
                    start_shot=args.get("start_shot"),
                    end_shot=args.get("end_shot"),
                    generator=args.get("generator", "seedream"),
                    archive_existing=args.get("archive_existing", True),
                    skip_confirm=args.get("skip_confirm", True),
                    verbose=args.get("verbose", False)
                )
            elif function_name == "regenerate_shots":
                return self._regenerate_shots(
                    shot_ids=args.get("shot_ids", []),
                    generator=args.get("generator", "seedream"),
                    archive_existing=args.get("archive_existing", True)
                )
            elif function_name == "validate_storyboard_format":
                return self._validate_storyboard_format(
                    auto_fix=args.get("auto_fix", True)
                )
            elif function_name == "run_character_labeler":
                return self._run_character_labeler(
                    entity_id=args.get("entity_id"),
                    force=args.get("force", False)
                )
            # Chunking tools
            elif function_name == "chunk_document":
                return self._chunk_document(
                    document_path=args["document_path"],
                    document_type=args["document_type"],
                    max_chunk_tokens=args.get("max_chunk_tokens", 1500),
                    validate=args.get("validate", True)
                )
            elif function_name == "reconstruct_document":
                return self._reconstruct_document(
                    document_type=args["document_type"],
                    output_path=args.get("output_path")
                )
            elif function_name == "get_chunk_status":
                return self._get_chunk_status(
                    document_type=args["document_type"]
                )
            elif function_name == "clear_chunks":
                return self._clear_chunks(
                    document_type=args["document_type"],
                    confirm=args.get("confirm", False)
                )
            # Task management tools
            elif function_name == "create_task_plan":
                return self._create_task_plan(
                    goal=args["goal"],
                    tasks=args["tasks"]
                )
            elif function_name == "update_task_status":
                return self._update_task_status(
                    task_id=args["task_id"],
                    status=args["status"],
                    message=args.get("message")
                )
            elif function_name == "get_task_plan":
                return self._get_task_plan()
            # JSON repair tool
            elif function_name == "repair_json":
                return self._repair_json(
                    json_string=args.get("json_string"),
                    file_path=args.get("file_path"),
                    auto_fix=args.get("auto_fix", True)
                )
            else:
                return {"error": f"Unknown function: {function_name}"}
        except PermissionError as e:
            return {"error": str(e)}
        except Exception as e:
            return {"error": f"{type(e).__name__}: {str(e)}"}

    def _list_directory(self, path: str) -> Dict[str, Any]:
        """List contents of a directory."""
        dir_path = self._validate_path(path)

        if not dir_path.exists():
            return {"error": f"Directory not found: {path}"}
        if not dir_path.is_dir():
            return {"error": f"Not a directory: {path}"}

        items = []
        for item in sorted(dir_path.iterdir()):
            item_info = {"name": item.name, "type": "directory" if item.is_dir() else "file"}
            if item.is_file():
                item_info["size"] = item.stat().st_size
            items.append(item_info)

        return {"path": path or ".", "items": items, "count": len(items)}

    def _read_file(self, path: str) -> Dict[str, Any]:
        """Read contents of a file."""
        file_path = self._validate_path(path)

        if not file_path.exists():
            return {"error": f"File not found: {path}"}
        if not file_path.is_file():
            return {"error": f"Not a file: {path}"}

        text_ext = {".txt", ".md", ".json", ".py", ".js", ".html", ".css",
                    ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".log", ".csv"}

        if file_path.suffix.lower() not in text_ext and file_path.suffix:
            return {"error": f"Cannot read binary file: {path}"}

        try:
            content = file_path.read_text(encoding="utf-8")
            return {"path": path, "content": content, "size": len(content)}
        except UnicodeDecodeError:
            return {"error": f"Cannot read file: {path}. File appears to be binary."}

    def _write_file(self, path: str, content: str) -> Dict[str, Any]:
        """Write content to a file."""
        file_path = self._validate_path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")
        return {"success": True, "path": path, "size": len(content)}

    def _append_file(self, path: str, content: str) -> Dict[str, Any]:
        """Append content to a file."""
        file_path = self._validate_path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with file_path.open("a", encoding="utf-8") as f:
            f.write(content)
        return {"success": True, "path": path, "appended": len(content)}

    def _delete_file(self, path: str) -> Dict[str, Any]:
        """Delete a file."""
        file_path = self._validate_path(path)
        if not file_path.exists():
            return {"error": f"File not found: {path}"}
        if not file_path.is_file():
            return {"error": f"Cannot delete directory: {path}. Use delete_directory instead."}
        file_path.unlink()
        return {"success": True, "deleted": path}

    def _delete_directory(self, path: str) -> Dict[str, Any]:
        """Delete a directory and all its contents."""
        import shutil
        dir_path = self._validate_path(path)

        if not dir_path.exists():
            return {"error": f"Directory not found: {path}"}
        if not dir_path.is_dir():
            return {"error": f"Not a directory: {path}. Use delete_file for files."}

        # Safety check: don't allow deleting the project root or critical folders
        critical_folders = {"Script", "References", "Storyboard", "config"}
        if dir_path == self.project_root:
            return {"error": "Cannot delete the project root directory."}
        if dir_path.name in critical_folders and dir_path.parent == self.project_root:
            return {"error": f"Cannot delete critical folder '{dir_path.name}'. Delete its contents instead."}

        # Count contents for reporting
        file_count = sum(1 for _ in dir_path.rglob("*") if _.is_file())
        subdir_count = sum(1 for _ in dir_path.rglob("*") if _.is_dir())

        # Delete the directory and all contents
        shutil.rmtree(dir_path)

        return {
            "success": True,
            "deleted": path,
            "files_removed": file_count,
            "subdirs_removed": subdir_count
        }

    def _create_directory(self, path: str) -> Dict[str, Any]:
        """Create a directory."""
        dir_path = self._validate_path(path)
        dir_path.mkdir(parents=True, exist_ok=True)
        return {"success": True, "created": path}

    def _get_project_info(self) -> Dict[str, Any]:
        """Get project structure information."""
        p = self.project
        return {
            "project_name": p.project_name,
            "project_path": str(p.project_dir),
            "characters": p.list_characters(),
            "environments": p.list_environments(),
            "props": p.list_props(),
            "has_storyboard_prompts": p.storyboard_prompts_path.exists(),
            "has_character_config": p.character_config_path.exists(),
            "has_story_document": p.story_document_path.exists(),
            "directories": {
                "inputs": str(p.inputs_dir),
                "script": str(p.script_dir),
                "config": str(p.config_dir),
                "output": str(p.output_dir),
                "characters": str(p.characters_dir),
                "environments": str(p.environment_dir),
                "props": str(p.props_dir)
            }
        }

    def _search_files(self, pattern: str, directory: str = "") -> Dict[str, Any]:
        """Search for files matching a pattern."""
        search_root = self._validate_path(directory) if directory else self.project_root

        if not search_root.exists():
            return {"error": f"Directory not found: {directory}"}

        matches = []
        for path in search_root.rglob("*"):
            if path.is_file() and fnmatch.fnmatch(path.name, pattern):
                rel_path = path.relative_to(self.project_root)
                matches.append(str(rel_path))

        return {"pattern": pattern, "matches": matches, "count": len(matches)}

    def _analyze_image(self, path: str, analysis_type: str = "full") -> Dict[str, Any]:
        """Analyze an image using Gemini AI."""
        if not HAS_IMAGE_ANALYSIS:
            return {"error": "Image analysis module not available. Check image_analysis.py exists."}

        image_path = self._validate_path(path)

        if not image_path.exists():
            return {"error": f"Image not found: {path}"}

        # Check if it's an image file
        valid_extensions = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp'}
        if image_path.suffix.lower() not in valid_extensions:
            return {"error": f"Not a supported image format: {image_path.suffix}. Supported: {valid_extensions}"}

        try:
            report = analyze_image(image_path, analysis_type=analysis_type)

            # Return a structured summary for the assistant
            result = {
                "image_path": path,
                "analysis_type": analysis_type,
                "summary": report.summary,
                "detailed_description": report.detailed_description,
                "persons": [],
                "scene": {
                    "location_type": report.scene.location_type,
                    "setting": report.scene.setting_description,
                    "time_of_day": report.scene.time_of_day,
                    "key_objects": report.scene.key_objects
                },
                "visual_style": {
                    "style": report.visual_style.image_style,
                    "mood": report.visual_style.mood_atmosphere,
                    "lighting": report.visual_style.lighting_type,
                    "composition": report.visual_style.composition_type,
                    "colors": report.visual_style.color_palette[:5] if report.visual_style.color_palette else []
                },
                "narrative": {
                    "implied_story": report.narrative.implied_story,
                    "emotional_tone": report.narrative.emotional_tone,
                    "genre": report.narrative.suggested_genre,
                    "themes": report.narrative.key_themes
                },
                "suggested_tags": report.suggested_tags
            }

            # Add person details
            for person in report.persons:
                result["persons"].append({
                    "position": person.position,
                    "physical": person.physical_description,
                    "clothing": person.clothing_description,
                    "pose": person.pose_action,
                    "expression": person.expression_mood,
                    "age_range": person.estimated_age_range
                })

            return result

        except Exception as e:
            return {"error": f"Image analysis failed: {str(e)}"}

    def _story_analysis_protocol(
        self,
        image_paths: List[str],
        analysis_focus: str = "full",
        include_prompts: bool = True,
        include_story_context: bool = True
    ) -> Dict[str, Any]:
        """Perform comprehensive story analysis on a batch of storyboard images.

        Analyzes up to 6 images with cross-referencing to storyboard prompts,
        character tags, and story context from WORLD_BIBLE.json.
        """
        if not HAS_IMAGE_ANALYSIS:
            return {"error": "Image analysis module not available. Check image_analysis.py exists."}

        if not image_paths:
            return {"error": "No image paths provided"}

        if len(image_paths) > 6:
            return {"error": f"Maximum 6 images per analysis. Got {len(image_paths)}"}

        # Validate all image paths first
        valid_extensions = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp'}
        validated_paths = []
        for path in image_paths:
            try:
                full_path = self._validate_path(path)
                if not full_path.exists():
                    return {"error": f"Image not found: {path}"}
                if full_path.suffix.lower() not in valid_extensions:
                    return {"error": f"Not a supported image format: {path}"}
                validated_paths.append((path, full_path))
            except PermissionError as e:
                return {"error": str(e)}

        # Load storyboard prompts if requested
        storyboard_prompts = {}
        if include_prompts:
            prompts_path = self.project.storyboard_prompts_path
            if prompts_path.exists():
                storyboard_prompts = self._parse_storyboard_prompts_for_analysis(prompts_path)

        # Load story context if requested
        story_context = {}
        if include_story_context:
            world_bible_path = self.project.script_dir / "WORLD_BIBLE.json"
            if world_bible_path.exists():
                try:
                    story_context = json.loads(world_bible_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    story_context = {"error": "Failed to parse WORLD_BIBLE.json"}

        # Analyze each image and collect results
        image_analyses = []
        for rel_path, full_path in validated_paths:
            try:
                report = analyze_image(full_path, analysis_type="full")

                # Extract shot ID from filename (e.g., shot_1_1a_title_1.jpg -> 1.1a)
                shot_id = self._extract_shot_id_from_filename(full_path.name)

                # Find matching prompt
                matching_prompt = storyboard_prompts.get(shot_id, {})

                image_analyses.append({
                    "path": rel_path,
                    "shot_id": shot_id,
                    "analysis": {
                        "summary": report.summary,
                        "detailed_description": report.detailed_description,
                        "persons": [
                            {
                                "physical": p.physical_description,
                                "clothing": p.clothing_description,
                                "pose": p.pose_action,
                                "expression": p.expression_mood
                            } for p in report.persons
                        ],
                        "scene": {
                            "location": report.scene.location_type,
                            "setting": report.scene.setting_description,
                            "time": report.scene.time_of_day,
                            "objects": report.scene.key_objects
                        },
                        "visual_style": {
                            "style": report.visual_style.image_style,
                            "mood": report.visual_style.mood_atmosphere,
                            "lighting": report.visual_style.lighting_type,
                            "colors": report.visual_style.color_palette[:5] if report.visual_style.color_palette else []
                        },
                        "narrative": {
                            "implied_story": report.narrative.implied_story,
                            "emotional_tone": report.narrative.emotional_tone
                        },
                        "tags": report.suggested_tags
                    },
                    "expected_prompt": matching_prompt
                })
            except Exception as e:
                image_analyses.append({
                    "path": rel_path,
                    "error": str(e)
                })

        # Build comprehensive analysis using Gemini
        cross_reference_analysis = self._perform_cross_reference_analysis(
            image_analyses,
            story_context,
            analysis_focus
        )

        return {
            "protocol": "story_analysis",
            "analysis_focus": analysis_focus,
            "images_analyzed": len(image_analyses),
            "image_analyses": image_analyses,
            "story_context_loaded": bool(story_context and "error" not in story_context),
            "prompts_loaded": bool(storyboard_prompts),
            "cross_reference_analysis": cross_reference_analysis
        }

    def _parse_storyboard_prompts_for_analysis(self, prompts_path: Path) -> Dict[str, Dict]:
        """Parse Storyboard_Prompts.txt into a dict keyed by shot ID."""
        import re
        prompts = {}
        current_shot_id = None
        current_title = None
        current_prompt_lines = []
        current_tags = []

        content = prompts_path.read_text(encoding="utf-8")

        # Pattern for shot headers: SHOT 1.1a | Title
        shot_pattern = re.compile(r'^SHOT\s+(\d+\.\d+[a-z]?)\s*\|\s*(.+?)$', re.MULTILINE)

        lines = content.split('\n')
        collecting_prompt = False

        for line in lines:
            shot_match = shot_pattern.match(line.strip())
            if shot_match:
                # Save previous shot
                if current_shot_id:
                    prompt_text = ' '.join(current_prompt_lines).strip()
                    # Extract tags from prompt
                    char_tags = re.findall(r'\[([A-Z][A-Z_]*)\](?!\s*-)', prompt_text)
                    loc_tags = re.findall(r'\[LOC_([A-Z_]+)\]', prompt_text)
                    # Extract directional location tags (e.g., LOC_BAZAAR_DIR_N)
                    dir_loc_tags = re.findall(r'\[LOC_([A-Z_]+)_DIR_([NESW])\]', prompt_text)
                    prompts[current_shot_id] = {
                        "title": current_title,
                        "prompt": prompt_text,
                        "character_tags": [t for t in char_tags if not t.startswith(('LOC_', 'PROP_', 'ENV_'))],
                        "location_tags": loc_tags,
                        "directional_locations": [{"location": loc, "direction": dir} for loc, dir in dir_loc_tags]
                    }

                current_shot_id = shot_match.group(1)
                current_title = shot_match.group(2).strip()
                current_prompt_lines = []
                collecting_prompt = False
            elif line.strip().startswith("Prompt:"):
                collecting_prompt = True
            elif collecting_prompt and line.strip() and not line.strip().startswith(("Aspect Ratio:", "Mood:", "Colors:", "Style:", "---")):
                current_prompt_lines.append(line.strip())
            elif line.strip().startswith(("Aspect Ratio:", "Mood:", "---")):
                collecting_prompt = False

        # Don't forget the last shot
        if current_shot_id:
            prompt_text = ' '.join(current_prompt_lines).strip()
            char_tags = re.findall(r'\[([A-Z][A-Z_]*)\](?!\s*-)', prompt_text)
            loc_tags = re.findall(r'\[LOC_([A-Z_]+)\]', prompt_text)
            # Extract directional location tags
            dir_loc_tags = re.findall(r'\[LOC_([A-Z_]+)_DIR_([NESW])\]', prompt_text)
            prompts[current_shot_id] = {
                "title": current_title,
                "prompt": prompt_text,
                "character_tags": [t for t in char_tags if not t.startswith(('LOC_', 'PROP_', 'ENV_'))],
                "location_tags": loc_tags,
                "directional_locations": [{"location": loc, "direction": dir} for loc, dir in dir_loc_tags]
            }

        return prompts

    def _extract_shot_id_from_filename(self, filename: str) -> str:
        """Extract shot ID from filename like shot_1_1a_title_1.jpg -> 1.1a"""
        import re
        # Pattern: shot_1_1a_... or shot_1_1_...
        match = re.match(r'shot_(\d+)_(\d+[a-z]?)_', filename.lower())
        if match:
            return f"{match.group(1)}.{match.group(2)}"
        return filename

    def _perform_cross_reference_analysis(
        self,
        image_analyses: List[Dict],
        story_context: Dict,
        analysis_focus: str
    ) -> Dict[str, Any]:
        """Perform cross-reference analysis using the collected data."""
        # Build analysis based on focus
        analysis = {
            "narrative_progression": [],
            "character_consistency": [],
            "prompt_accuracy": [],
            "visual_consistency": [],
            "identified_issues": [],
            "recommendations": []
        }

        # Extract character info from story context
        characters_from_bible = {}
        if story_context and "characters" in story_context:
            for char in story_context.get("characters", []):
                char_id = char.get("id", "").replace("CHAR_", "")
                characters_from_bible[char_id] = {
                    "name": char.get("name", ""),
                    "visual_description": char.get("visual_description", ""),
                    "visual_keywords": char.get("visual_keywords", [])
                }

        # Analyze narrative progression
        prev_analysis = None
        for i, img in enumerate(image_analyses):
            if "error" in img:
                continue

            shot_id = img.get("shot_id", f"image_{i+1}")
            current = img.get("analysis", {})
            expected = img.get("expected_prompt", {})

            # Narrative flow
            if prev_analysis:
                analysis["narrative_progression"].append({
                    "from_shot": prev_analysis.get("shot_id"),
                    "to_shot": shot_id,
                    "emotional_shift": f"{prev_analysis.get('analysis', {}).get('narrative', {}).get('emotional_tone', 'unknown')} -> {current.get('narrative', {}).get('emotional_tone', 'unknown')}",
                    "scene_continuity": "same" if prev_analysis.get("analysis", {}).get("scene", {}).get("location") == current.get("scene", {}).get("location") else "different"
                })

            # Prompt accuracy check
            if expected:
                expected_chars = expected.get("character_tags", [])
                detected_persons = len(current.get("persons", []))
                analysis["prompt_accuracy"].append({
                    "shot_id": shot_id,
                    "expected_characters": expected_chars,
                    "detected_persons": detected_persons,
                    "prompt_title": expected.get("title", ""),
                    "match_assessment": "needs_review" if len(expected_chars) != detected_persons else "likely_match"
                })

            # Character consistency (compare with story bible)
            for person in current.get("persons", []):
                for char_id, char_info in characters_from_bible.items():
                    # Simple keyword matching
                    person_desc = f"{person.get('physical', '')} {person.get('clothing', '')}".lower()
                    keywords = [kw.lower() for kw in char_info.get("visual_keywords", [])]
                    matches = sum(1 for kw in keywords if kw in person_desc)
                    if matches > 0:
                        analysis["character_consistency"].append({
                            "shot_id": shot_id,
                            "character": char_info.get("name"),
                            "keyword_matches": matches,
                            "total_keywords": len(keywords),
                            "detected_description": person.get("physical", "")[:100]
                        })

            # Visual style consistency
            analysis["visual_consistency"].append({
                "shot_id": shot_id,
                "style": current.get("visual_style", {}).get("style", "unknown"),
                "lighting": current.get("visual_style", {}).get("lighting", "unknown"),
                "mood": current.get("visual_style", {}).get("mood", "unknown")
            })

            # Track directional location usage
            if expected and expected.get("directional_locations"):
                for dir_loc in expected.get("directional_locations", []):
                    if "directional_location_tracking" not in analysis:
                        analysis["directional_location_tracking"] = []
                    analysis["directional_location_tracking"].append({
                        "shot_id": shot_id,
                        "location": dir_loc.get("location"),
                        "direction": dir_loc.get("direction"),
                        "full_tag": f"LOC_{dir_loc.get('location')}_DIR_{dir_loc.get('direction')}"
                    })

            prev_analysis = img

        # Identify potential issues
        styles = [v.get("style") for v in analysis["visual_consistency"]]
        if len(set(styles)) > 1:
            analysis["identified_issues"].append({
                "type": "style_inconsistency",
                "description": f"Multiple visual styles detected: {set(styles)}",
                "severity": "medium"
            })

        # Check directional location consistency within scenes
        if "directional_location_tracking" in analysis:
            dir_tracking = analysis["directional_location_tracking"]
            # Group by location
            loc_directions = {}
            for entry in dir_tracking:
                loc = entry.get("location")
                if loc not in loc_directions:
                    loc_directions[loc] = []
                loc_directions[loc].append({
                    "shot_id": entry.get("shot_id"),
                    "direction": entry.get("direction")
                })

            # Check for abrupt direction changes (not reverse angles)
            for loc, entries in loc_directions.items():
                if len(entries) > 1:
                    for i in range(1, len(entries)):
                        prev_dir = entries[i-1]["direction"]
                        curr_dir = entries[i]["direction"]
                        # Opposite directions are valid (reverse angles)
                        opposites = {"N": "S", "S": "N", "E": "W", "W": "E"}
                        if prev_dir != curr_dir and curr_dir != opposites.get(prev_dir):
                            analysis["identified_issues"].append({
                                "type": "camera_direction_jump",
                                "description": f"Location {loc}: Camera jumps from {prev_dir} to {curr_dir} between shots {entries[i-1]['shot_id']} and {entries[i]['shot_id']} (not a reverse angle)",
                                "severity": "low"
                            })

        for pa in analysis["prompt_accuracy"]:
            if pa.get("match_assessment") == "needs_review":
                analysis["identified_issues"].append({
                    "type": "character_count_mismatch",
                    "description": f"Shot {pa['shot_id']}: Expected {len(pa['expected_characters'])} characters, detected {pa['detected_persons']}",
                    "severity": "high"
                })

        # Generate recommendations
        if analysis["identified_issues"]:
            analysis["recommendations"].append("Review flagged shots for accuracy against storyboard prompts")
        if not analysis["character_consistency"]:
            analysis["recommendations"].append("Consider adding character reference images to improve consistency tracking")

        return analysis

    def _is_reference_image(self, img_path: Path) -> tuple:
        """Check if an image is in a reference folder that needs labeling.

        Returns:
            Tuple of (is_reference: bool, folder_type: str, entity_id: str)
            folder_type is one of: 'character', 'environment', 'prop', 'branding', 'style'
            entity_id is the folder name (e.g., 'mei', 'loc_office')
        """
        try:
            img_path = img_path.resolve()

            # Reference folders to check
            ref_folders = [
                (self.project.characters_dir, 'character'),
                (self.project.environment_dir, 'environment'),
                (self.project.props_dir, 'prop'),
                (self.project.branding_dir, 'branding'),
                (self.project.style_moodboard_dir, 'style'),
            ]

            for folder, folder_type in ref_folders:
                if not folder.exists():
                    continue
                try:
                    rel = img_path.relative_to(folder.resolve())
                    # Get the entity ID (first folder in the relative path)
                    parts = rel.parts
                    if parts:
                        entity_id = parts[0]
                        return (True, folder_type, entity_id)
                except ValueError:
                    continue

            return (False, None, None)
        except Exception:
            return (False, None, None)

    def _run_character_labeler_for_entity(self, entity_id: str, folder_type: str) -> Dict[str, Any]:
        """Run character labeler for a specific entity after image edit.

        Args:
            entity_id: The folder name (e.g., 'mei', 'loc_office')
            folder_type: Type of entity ('character', 'environment', 'prop', etc.)

        Returns:
            Dict with labeling results
        """
        try:
            from character_labeler import create_labeled_image, analyze_image_with_gemini
            import json

            # Determine the entity folder
            if folder_type == 'character':
                entity_dir = self.project.characters_dir / entity_id
            elif folder_type == 'environment':
                entity_dir = self.project.environment_dir / entity_id
            elif folder_type == 'prop':
                entity_dir = self.project.props_dir / entity_id
            elif folder_type == 'branding':
                entity_dir = self.project.branding_dir / entity_id
            elif folder_type == 'style':
                entity_dir = self.project.style_moodboard_dir
            else:
                return {"error": f"Unknown folder type: {folder_type}"}

            if not entity_dir.exists():
                return {"error": f"Entity folder not found: {entity_dir}"}

            # Find the reference image (priority order)
            ref_image = None
            for pattern in ["reference.*", "ref.*", "*"]:
                for ext in [".jpg", ".jpeg", ".png", ".webp"]:
                    matches = list(entity_dir.glob(f"{pattern[:-1]}{ext}")) if pattern.endswith("*") else list(entity_dir.glob(pattern.replace("*", ext.replace(".", ""))))
                    for img in entity_dir.glob(f"*{ext}"):
                        if "_labeled" not in img.stem and "archive" not in str(img):
                            ref_image = img
                            break
                    if ref_image:
                        break
                if ref_image:
                    break

            if not ref_image:
                return {"error": f"No reference image found in {entity_dir}"}

            # Create label based on entity type
            if folder_type == 'style':
                label = "STYLE REF"
                label_color = (255, 165, 0)  # Orange
            else:
                label = entity_id.upper()
                label_color = (255, 0, 0)  # Red

            # Create labeled image
            labeled_path = entity_dir / "reference_labeled.png"
            success = create_labeled_image(ref_image, label, labeled_path, label_color)

            if not success:
                return {"error": "Failed to create labeled image", "success": False}

            # Update character_config.json
            config_path = self.project.config_dir / "character_config.json"
            if config_path.exists():
                try:
                    config = json.loads(config_path.read_text(encoding='utf-8'))
                    if entity_id in config.get("characters", {}):
                        config["characters"][entity_id]["labeled_image"] = "reference_labeled.png"
                        config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding='utf-8')
                except Exception as e:
                    pass  # Non-critical, continue

            return {
                "success": True,
                "labeled_image": str(labeled_path.relative_to(self.project_root)),
                "entity_id": entity_id,
                "folder_type": folder_type,
                "message": f"Created labeled reference for {entity_id}"
            }

        except ImportError as e:
            return {"error": f"character_labeler not available: {e}", "success": False}
        except Exception as e:
            return {"error": f"Labeling failed: {str(e)}", "success": False}

    def _edit_image(
        self,
        image_path: str,
        edit_prompt: str,
        character_ids: List[str] = None,
        aspect_ratio: str = "16:9",
        archive_original: bool = True
    ) -> Dict[str, Any]:
        """Edit a single image using Nano Banana Pro.

        Args:
            image_path: Path to image (relative to project root)
            edit_prompt: Description of the edit to make
            character_ids: Optional list of character IDs for reference consistency
            aspect_ratio: Output aspect ratio ("16:9" or "9:16")
            archive_original: Whether to archive original before overwriting

        Returns:
            Dict with success status, output path, and any errors
        """
        import base64
        import shutil
        from datetime import datetime

        try:
            from nano_banana import NanoBananaClient
            from character_manager import CharacterManager
        except ImportError as e:
            return {"error": f"Required module not available: {e}"}

        # Validate image path
        img_path = self._validate_path(image_path)
        if not img_path.exists():
            return {"error": f"Image not found: {image_path}"}
        if not img_path.suffix.lower() in ['.jpg', '.jpeg', '.png', '.webp']:
            return {"error": f"Not a supported image format: {image_path}"}

        # Archive original if requested (to archive subfolder in same directory)
        archived_path = None
        if archive_original:
            try:
                from archive_utils import archive_with_reason
                archived_path = archive_with_reason(img_path, "pre_edit", copy=True)
            except ImportError:
                # Fallback if archive_utils not available
                archive_dir = img_path.parent / "archive"
                archive_dir.mkdir(exist_ok=True)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                archive_name = f"{img_path.stem}_pre_edit_{timestamp}{img_path.suffix}"
                archived_path = archive_dir / archive_name
                shutil.copy2(img_path, archived_path)

        # Build reference images list
        ref_images = []

        # Add original image as first reference
        mime_map = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}
        mime_type = mime_map.get(img_path.suffix.lower(), 'image/jpeg')
        img_b64 = base64.b64encode(img_path.read_bytes()).decode('ascii')
        ref_images.append({"inline_data": {"mime_type": mime_type, "data": img_b64}})

        # Add character references if specified
        char_refs_used = []
        if character_ids:
            try:
                char_manager = CharacterManager(self.project)
                for char_id in character_ids:
                    ref_img = char_manager.load_reference_image(char_id, aspect_ratio=aspect_ratio)
                    if ref_img:
                        ref_images.append(ref_img)
                        char_refs_used.append(char_id)
            except Exception as e:
                # Continue without character refs if loading fails
                pass

        # Build edit prompt
        full_prompt = edit_prompt
        if not full_prompt.lower().startswith("edit"):
            full_prompt = f"Edit Image: {full_prompt}"

        if char_refs_used:
            char_tags = ", ".join([f"[{c.upper()}]" for c in char_refs_used])
            full_prompt += f"\n\nUse the character references ({char_tags}) to ensure accurate character appearance. Maintain all other elements exactly as shown in the original frame."

        # Get API key
        api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not api_key:
            return {"error": "GEMINI_API_KEY not set"}

        # Call Nano Banana Pro
        try:
            client = NanoBananaClient(api_key=api_key, timeout=180)
            response = client.generate(full_prompt, ref_images, aspect_ratio=aspect_ratio, add_prefix=True)

            if response.success:
                image_data, _ = response.images[0]

                # Save edited image (overwrite original)
                with open(img_path, "wb") as f:
                    f.write(image_data)

                result = {
                    "success": True,
                    "edited_image": str(img_path.relative_to(self.project_root)),
                    "edit_prompt": edit_prompt,
                    "character_refs_used": char_refs_used,
                    "aspect_ratio": aspect_ratio
                }
                if archived_path:
                    result["archived_original"] = str(archived_path.relative_to(self.project_root))

                # Check if this is a reference image that needs labeling
                is_ref, folder_type, entity_id = self._is_reference_image(img_path)
                if is_ref and entity_id:
                    label_result = self._run_character_labeler_for_entity(entity_id, folder_type)
                    if label_result.get("success"):
                        result["labeling"] = {
                            "success": True,
                            "labeled_image": label_result.get("labeled_image"),
                            "message": f"Updated labeled reference for {entity_id}"
                        }
                    else:
                        result["labeling"] = {
                            "success": False,
                            "error": label_result.get("error", "Labeling failed")
                        }

                return result
            else:
                return {"error": "No image generated by Nano Banana Pro", "success": False}

        except Exception as e:
            return {"error": f"Image generation failed: {str(e)}", "success": False}

    def _edit_images_batch(
        self,
        edits: List[Dict[str, Any]],
        aspect_ratio: str = "16:9"
    ) -> Dict[str, Any]:
        """Edit multiple images in a batch operation.

        Args:
            edits: List of edit operations, each with image_path, edit_prompt, and optional character_ids
            aspect_ratio: Output aspect ratio for all images

        Returns:
            Dict with results for each image and summary statistics
        """
        results = []
        success_count = 0
        error_count = 0

        for i, edit in enumerate(edits):
            image_path = edit.get("image_path")
            edit_prompt = edit.get("edit_prompt")
            character_ids = edit.get("character_ids", [])

            if not image_path or not edit_prompt:
                results.append({
                    "index": i,
                    "image_path": image_path,
                    "success": False,
                    "error": "Missing image_path or edit_prompt"
                })
                error_count += 1
                continue

            # Call single edit method
            result = self._edit_image(
                image_path=image_path,
                edit_prompt=edit_prompt,
                character_ids=character_ids,
                aspect_ratio=aspect_ratio,
                archive_original=True
            )

            result["index"] = i
            result["image_path"] = image_path
            results.append(result)

            if result.get("success"):
                success_count += 1
            else:
                error_count += 1

        return {
            "batch_results": results,
            "summary": {
                "total": len(edits),
                "successful": success_count,
                "failed": error_count
            }
        }

    # ========================================================================
    #  STORYBOARD GENERATION METHODS
    # ========================================================================

    def _generate_storyboard(
        self,
        start_shot: str = None,
        end_shot: str = None,
        generator: str = "seedream",
        archive_existing: bool = True,
        skip_confirm: bool = True,
        verbose: bool = False
    ) -> Dict[str, Any]:
        """Generate storyboard images from Storyboard_Prompts.txt.

        This tool generates images for each shot in the storyboard prompts file.
        It uses character reference images for consistency and supports two generators.

        Args:
            start_shot: Starting shot ID (e.g., "1.1"). If None, starts from beginning.
            end_shot: Ending shot ID (e.g., "2.5"). If None, goes to end.
            generator: Image generator - "seedream" (default, best consistency) or "gemini"
            archive_existing: If True, archive existing images before generating
            skip_confirm: If True, skip confirmation prompt (default True for assistant)
            verbose: If True, enable detailed logging

        Returns:
            Dict with generation results and statistics
        """
        import subprocess

        # Pre-validate storyboard format before attempting generation
        try:
            from chunk_validator import validate_storyboard_prompts

            prompts_path = self.project.storyboard_prompts_path
            if not prompts_path.exists():
                return {
                    "error": f"Storyboard_Prompts.txt not found at {prompts_path}",
                    "success": False,
                    "suggestion": "Run run_prometheus_director first to generate prompts from Beat_Up.md"
                }

            # Validate and auto-fix format
            validation = validate_storyboard_prompts(prompts_path, auto_fix=True)

            if not validation.is_valid:
                return {
                    "error": "Storyboard format validation failed",
                    "success": False,
                    "format_detected": validation.format_detected,
                    "errors": validation.errors,
                    "warnings": validation.warnings,
                    "can_auto_fix": validation.can_auto_fix,
                    "suggestion": "The storyboard prompts file has an invalid format that could not be auto-fixed"
                }

            # Report if format was auto-fixed
            format_info = {
                "format": validation.format_detected,
                "shot_count": validation.shot_count,
                "auto_fixed": any("auto-fixed" in w.lower() for w in validation.warnings)
            }
        except ImportError:
            format_info = {"validation_skipped": True}

        # Build command
        cmd = ["py", "scripts/generate_storyboard.py", self.project.project_name]

        if start_shot:
            cmd.extend(["--start", start_shot])
        if end_shot:
            cmd.extend(["--end", end_shot])
        if generator and generator != "seedream":
            cmd.extend(["--generator", generator])
        if not archive_existing:
            cmd.append("--no-archive")
        if skip_confirm:
            cmd.append("--yes")
        if verbose:
            cmd.append("--verbose")

        try:
            result = subprocess.run(
                cmd,
                cwd=find_workspace_root(),
                capture_output=True,
                text=True,
                timeout=1800  # 30 minute timeout for image generation
            )

            # Parse output for statistics
            stdout = result.stdout
            generated_count = stdout.count("[GEN] Saved:")
            error_count = stdout.count("[ERROR]")

            response = {
                "success": result.returncode == 0,
                "command": " ".join(cmd),
                "shots_generated": generated_count,
                "errors": error_count,
                "output_directory": str(self.project.storyboard_images_dir),
                "stdout": stdout[-3000:] if len(stdout) > 3000 else stdout,
                "stderr": result.stderr[-500:] if result.stderr else None,
                "message": f"Generated {generated_count} images" if result.returncode == 0 else "Generation failed"
            }
            # Include format validation info
            if 'format_info' in dir():
                response["format_validation"] = format_info
            return response
        except subprocess.TimeoutExpired:
            return {"error": "Storyboard generation timed out after 30 minutes", "success": False}
        except Exception as e:
            return {"error": f"Failed to generate storyboard: {str(e)}", "success": False}

    def _regenerate_shots(
        self,
        shot_ids: List[str],
        generator: str = "seedream",
        archive_existing: bool = True
    ) -> Dict[str, Any]:
        """Regenerate specific shots by their IDs.

        Args:
            shot_ids: List of shot IDs to regenerate (e.g., ["1.1", "2.3", "3.1a"])
            generator: Image generator - "seedream" or "gemini"
            archive_existing: If True, archive existing images before regenerating

        Returns:
            Dict with regeneration results for each shot
        """
        results = []
        success_count = 0
        error_count = 0

        for shot_id in shot_ids:
            # Generate just this shot using start=end
            result = self._generate_storyboard(
                start_shot=shot_id,
                end_shot=shot_id,
                generator=generator,
                archive_existing=archive_existing,
                skip_confirm=True,
                verbose=False
            )

            results.append({
                "shot_id": shot_id,
                "success": result.get("success", False),
                "message": result.get("message", result.get("error", "Unknown error"))
            })

            if result.get("success"):
                success_count += 1
            else:
                error_count += 1

        return {
            "results": results,
            "summary": {
                "total": len(shot_ids),
                "successful": success_count,
                "failed": error_count
            }
        }

    def _validate_storyboard_format(self, auto_fix: bool = True) -> Dict[str, Any]:
        """Validate and optionally auto-fix storyboard prompt format.

        Args:
            auto_fix: If True, attempt to auto-fix format issues

        Returns:
            Dict with validation results and any fixes applied
        """
        try:
            from chunk_validator import validate_storyboard_prompts, StoryboardFormatValidator

            prompts_path = self.project.storyboard_prompts_path

            if not prompts_path.exists():
                return {
                    "valid": False,
                    "error": f"Storyboard_Prompts.txt not found at {prompts_path}",
                    "suggestion": "Run run_prometheus_director first to generate prompts"
                }

            # Validate (and optionally fix)
            result = validate_storyboard_prompts(prompts_path, auto_fix=auto_fix)

            response = {
                "valid": result.is_valid,
                "format_detected": result.format_detected,
                "shot_count": result.shot_count,
                "errors": result.errors,
                "warnings": result.warnings,
                "can_auto_fix": result.can_auto_fix
            }

            if result.is_valid:
                response["message"] = f"✓ Format valid: {result.shot_count} shots in '{result.format_detected}' format"
                if result.warnings:
                    response["message"] += f" (auto-fixed from previous format)"
            else:
                response["message"] = f"✗ Format invalid: {', '.join(result.errors)}"
                if result.can_auto_fix and not auto_fix:
                    response["suggestion"] = "Run with auto_fix=true to attempt automatic repair"

            return response

        except ImportError as e:
            return {
                "valid": False,
                "error": f"Validation module not available: {e}",
                "suggestion": "Check that chunk_validator.py is in the scripts directory"
            }
        except Exception as e:
            return {
                "valid": False,
                "error": f"Validation failed: {str(e)}"
            }

    def _run_character_labeler(self, entity_id: str = None, force: bool = False) -> Dict[str, Any]:
        """Run the character labeler to process reference images.

        Args:
            entity_id: Optional specific entity to process. If None, processes all.
            force: If True, re-analyze even if already processed.

        Returns:
            Dict with labeling results
        """
        try:
            from character_labeler import process_project

            if entity_id:
                # Process specific entity
                result = self._run_character_labeler_for_entity(entity_id, self._detect_entity_type(entity_id))
                return result
            else:
                # Process all entities
                process_project(self.project, force=force)
                return {
                    "success": True,
                    "message": "Character labeler completed for all entities",
                    "config_path": str(self.project.config_dir / "character_config.json")
                }
        except Exception as e:
            return {
                "success": False,
                "error": f"Character labeler failed: {str(e)}"
            }

    def _detect_entity_type(self, entity_id: str) -> str:
        """Detect the type of entity based on which folder it exists in."""
        if (self.project.characters_dir / entity_id).exists():
            return 'character'
        elif (self.project.environment_dir / entity_id).exists():
            return 'environment'
        elif (self.project.props_dir / entity_id).exists():
            return 'prop'
        elif (self.project.branding_dir / entity_id).exists():
            return 'branding'
        else:
            return 'character'  # Default fallback

    # ========================================================================
    #  TASK MANAGEMENT METHODS - Agentic Planning & Execution
    # ========================================================================

    def _create_task_plan(self, goal: str, tasks: List[Dict]) -> Dict[str, Any]:
        """Create a structured task plan for a complex goal.

        Args:
            goal: The overall goal to accomplish
            tasks: List of task dicts with name, description, and optional subtasks

        Returns:
            Dict with task plan including generated IDs
        """
        import uuid

        # Initialize task plan storage if not exists
        if not hasattr(self, '_task_plan'):
            self._task_plan = None

        task_list = []
        task_id_counter = 1

        for task in tasks:
            task_id = f"task_{task_id_counter}"
            task_entry = {
                "id": task_id,
                "name": task.get("name", f"Task {task_id_counter}"),
                "description": task.get("description", ""),
                "status": "not_started",
                "subtasks": []
            }

            # Process subtasks if any
            subtask_counter = 1
            for subtask in task.get("subtasks", []):
                subtask_id = f"{task_id}.{subtask_counter}"
                task_entry["subtasks"].append({
                    "id": subtask_id,
                    "name": subtask.get("name", f"Subtask {subtask_counter}"),
                    "description": subtask.get("description", ""),
                    "status": "not_started"
                })
                subtask_counter += 1

            task_list.append(task_entry)
            task_id_counter += 1

        self._task_plan = {
            "goal": goal,
            "created_at": str(Path.cwd()),  # Simple timestamp alternative
            "tasks": task_list,
            "status": "in_progress"
        }

        return {
            "success": True,
            "message": f"Created task plan with {len(task_list)} tasks",
            "plan": self._task_plan
        }

    def _update_task_status(self, task_id: str, status: str, message: str = None) -> Dict[str, Any]:
        """Update the status of a task in the current plan.

        Args:
            task_id: The task ID to update (e.g., "task_1" or "task_1.2" for subtask)
            status: New status (not_started, in_progress, complete, failed, cancelled)
            message: Optional message about the status change

        Returns:
            Dict with update result
        """
        if not hasattr(self, '_task_plan') or not self._task_plan:
            return {"error": "No task plan exists. Use create_task_plan first."}

        valid_statuses = ["not_started", "in_progress", "complete", "failed", "cancelled"]
        if status not in valid_statuses:
            return {"error": f"Invalid status '{status}'. Valid: {valid_statuses}"}

        # Find and update the task
        found = False
        for task in self._task_plan["tasks"]:
            if task["id"] == task_id:
                task["status"] = status
                if message:
                    task["message"] = message
                found = True
                break

            # Check subtasks
            for subtask in task.get("subtasks", []):
                if subtask["id"] == task_id:
                    subtask["status"] = status
                    if message:
                        subtask["message"] = message
                    found = True
                    break
            if found:
                break

        if not found:
            return {"error": f"Task '{task_id}' not found in plan"}

        # Check if all tasks are complete
        all_complete = all(
            t["status"] in ["complete", "cancelled"] and
            all(st["status"] in ["complete", "cancelled"] for st in t.get("subtasks", []))
            for t in self._task_plan["tasks"]
        )
        if all_complete:
            self._task_plan["status"] = "complete"

        return {
            "success": True,
            "task_id": task_id,
            "new_status": status,
            "message": message,
            "plan_status": self._task_plan["status"]
        }

    def _get_task_plan(self) -> Dict[str, Any]:
        """Get the current task plan and status.

        Returns:
            Dict with current task plan or message if none exists
        """
        if not hasattr(self, '_task_plan') or not self._task_plan:
            return {
                "has_plan": False,
                "message": "No task plan exists. Use create_task_plan to create one."
            }

        # Calculate progress
        total_tasks = 0
        completed_tasks = 0
        in_progress_tasks = 0

        for task in self._task_plan["tasks"]:
            total_tasks += 1
            if task["status"] == "complete":
                completed_tasks += 1
            elif task["status"] == "in_progress":
                in_progress_tasks += 1

            for subtask in task.get("subtasks", []):
                total_tasks += 1
                if subtask["status"] == "complete":
                    completed_tasks += 1
                elif subtask["status"] == "in_progress":
                    in_progress_tasks += 1

        return {
            "has_plan": True,
            "plan": self._task_plan,
            "progress": {
                "total": total_tasks,
                "completed": completed_tasks,
                "in_progress": in_progress_tasks,
                "remaining": total_tasks - completed_tasks,
                "percent_complete": round(completed_tasks / total_tasks * 100, 1) if total_tasks > 0 else 0
            }
        }

    # ========================================================================
    #  OMNI-MIND METHODS - Fast Tag/Resource Search
    # ========================================================================

    def _get_omni_mind(self) -> Optional["OmniMind"]:
        """Get the OmniMind instance for this project."""
        if not HAS_OMNI_MIND:
            return None
        return get_omni_mind(self.project.project_name)

    def _omni_find_related(self, tag: str) -> Dict[str, Any]:
        """Find all resources and relationships for a tag with weighted relationships."""
        mind = self._get_omni_mind()
        if not mind:
            return {"error": "Omni-Mind module not available"}

        # Normalize tag (uppercase)
        tag = tag.upper().strip()

        # Get related info (sorted by strength)
        related = mind.find_related(tag, sort_by_strength=True)

        if not related or not mind.log.tags.get(tag):
            return {
                "tag": tag,
                "found": False,
                "message": f"Tag '{tag}' not found in Omni-Mind. Try omni_scan_project to refresh."
            }

        # Get tag entry for more details
        tag_entry = mind.log.tags.get(tag, {})

        # Get frames where this tag appears
        frames = mind.find_frames_by_tag(tag)

        return {
            "tag": tag,
            "found": True,
            "tag_type": tag_entry.get("tag_type", "unknown"),
            "mention_count": tag_entry.get("mention_count", 0),
            "first_seen": tag_entry.get("first_seen"),
            "resources": related.get("resources", []),
            "resource_count": len(related.get("resources", [])),
            "related_tags": related.get("related_tags", []),
            "related_tags_weighted": related.get("related_tags_weighted", {}),
            "frames": frames,
            "frame_count": len(frames),
            "mentions": related.get("mentions", [])[:10],  # Limit to 10 most recent
            "reference_path": tag_entry.get("reference_path")
        }

    def _omni_get_affected_resources(self, tag: str) -> Dict[str, Any]:
        """Get all resources that would be affected by changes to a tag with lineage."""
        mind = self._get_omni_mind()
        if not mind:
            return {"error": "Omni-Mind module not available"}

        tag = tag.upper().strip()
        affected = mind.get_affected_resources(tag, include_lineage=True)

        return {
            "tag": tag,
            "direct_resources": affected.get("direct", []),
            "transitive_resources": affected.get("transitive", []),
            "lineage": affected.get("lineage", {}),
            "total_affected": affected.get("total", 0),
            "message": f"Found {affected.get('total', 0)} resources affected by changes to '{tag}'"
        }

    def _omni_search_tags(self, query: str = "", tag_type: str = None, search_mode: str = "substring") -> Dict[str, Any]:
        """Search for tags by name pattern or type with multiple search modes."""
        mind = self._get_omni_mind()
        if not mind:
            return {"error": "Omni-Mind module not available"}

        # Use the new search_tags method with support for prefix/regex
        results = mind.search_tags(query=query, tag_type=tag_type, mode=search_mode)

        return {
            "query": query or "(all)",
            "tag_type_filter": tag_type,
            "search_mode": search_mode,
            "results": results,
            "count": len(results)
        }

    def _omni_get_summary(self) -> Dict[str, Any]:
        """Get a summary of the Omni-Mind database using cached aggregates."""
        mind = self._get_omni_mind()
        if not mind:
            return {"error": "Omni-Mind module not available"}

        # Use cached aggregates for fast summary
        summary = mind.get_summary()

        return {
            "project": mind.project_name,
            "last_updated": mind.log.last_updated,
            "total_tags": mind.log.total_tags,
            "total_resources": mind.log.total_resources,
            "total_relationships": mind.log.total_relationships,
            "tags_by_type": summary.get("tags_by_type", {}),
            "top_tags": summary.get("top_tags", []),
            "resource_types": summary.get("resource_types", {}),
            "total_frames": len(mind.log.frame_to_tags),
            "tag_registry_size": len(mind.log.tag_registry)
        }

    def _omni_scan_project(self) -> Dict[str, Any]:
        """Scan the project to refresh Omni-Mind data."""
        if not HAS_OMNI_MIND:
            return {"error": "Omni-Mind module not available"}

        try:
            from omni_mind import scan_project
            scan_project(self.project.project_name)

            # Get updated summary
            mind = get_omni_mind(self.project.project_name)
            return {
                "success": True,
                "message": f"Project '{self.project.project_name}' scanned successfully",
                "total_tags": mind.log.total_tags,
                "total_resources": mind.log.total_resources,
                "total_relationships": mind.log.total_relationships
            }
        except Exception as e:
            return {"error": f"Scan failed: {str(e)}"}

    def _omni_find_frames_by_tag(self, tag: str) -> Dict[str, Any]:
        """Find all frames where a tag appears."""
        mind = self._get_omni_mind()
        if not mind:
            return {"error": "Omni-Mind module not available"}

        tag = tag.upper().strip()
        frames = mind.find_frames_by_tag(tag)

        return {
            "tag": tag,
            "frames": frames,
            "frame_count": len(frames),
            "message": f"Found {len(frames)} frames containing '{tag}'"
        }

    def _omni_find_tags_by_frame(self, frame_id: str) -> Dict[str, Any]:
        """Find all tags in a specific frame."""
        mind = self._get_omni_mind()
        if not mind:
            return {"error": "Omni-Mind module not available"}

        frame_id = frame_id.lower().strip()
        tags = mind.find_tags_by_frame(frame_id)

        # Get details for each tag
        tag_details = []
        for tag in tags:
            tag_entry = mind.log.tags.get(tag, {})
            tag_details.append({
                "tag": tag,
                "type": tag_entry.get("tag_type", "unknown"),
                "mention_count": tag_entry.get("mention_count", 0)
            })

        return {
            "frame_id": frame_id,
            "tags": tags,
            "tag_details": tag_details,
            "tag_count": len(tags),
            "message": f"Found {len(tags)} tags in frame '{frame_id}'"
        }

    # =========================================================================
    #  PROMETHEUS PIPELINE TOOLS
    # =========================================================================

    def _run_prometheus_writer(self, target_file: str = None, mode: str = "auto",
                                dry_run: bool = False) -> Dict[str, Any]:
        """Run Prometheus Writer to create story documents."""
        import subprocess

        cmd = ["py", "scripts/prometheus_writer.py", self.project.project_name]

        if dry_run:
            cmd.append("--dry-run")
        if target_file:
            cmd.extend(["--input", target_file])
        if mode and mode != "auto":
            cmd.extend(["--mode", mode])

        try:
            result = subprocess.run(
                cmd,
                cwd=find_workspace_root(),
                capture_output=True,
                text=True,
                timeout=300  # 5 minute timeout
            )

            return {
                "success": result.returncode == 0,
                "command": " ".join(cmd),
                "stdout": result.stdout[-2000:] if len(result.stdout) > 2000 else result.stdout,
                "stderr": result.stderr[-500:] if result.stderr else None,
                "message": "Writer completed successfully" if result.returncode == 0 else "Writer failed"
            }
        except subprocess.TimeoutExpired:
            return {"error": "Writer timed out after 5 minutes"}
        except Exception as e:
            return {"error": f"Failed to run Writer: {str(e)}"}

    def _run_prometheus_director(self, input_source: str = "auto", sequence: int = None,
                                  shot_range: str = None, dry_run: bool = False) -> Dict[str, Any]:
        """Run Prometheus Director to create storyboard prompts."""
        import subprocess

        cmd = ["py", "scripts/prometheus_director.py", self.project.project_name]

        if dry_run:
            cmd.append("--dry-run")
        if input_source and input_source != "auto":
            cmd.extend(["--input", input_source])
        if sequence:
            cmd.extend(["--sequence", str(sequence)])
        if shot_range:
            cmd.extend(["--shots", shot_range])

        try:
            result = subprocess.run(
                cmd,
                cwd=find_workspace_root(),
                capture_output=True,
                text=True,
                timeout=600  # 10 minute timeout
            )

            return {
                "success": result.returncode == 0,
                "command": " ".join(cmd),
                "stdout": result.stdout[-2000:] if len(result.stdout) > 2000 else result.stdout,
                "stderr": result.stderr[-500:] if result.stderr else None,
                "message": "Director completed successfully" if result.returncode == 0 else "Director failed"
            }
        except subprocess.TimeoutExpired:
            return {"error": "Director timed out after 10 minutes"}
        except Exception as e:
            return {"error": f"Failed to run Director: {str(e)}"}

    def _run_beat_writer(self, sequence: int = None, dry_run: bool = False) -> Dict[str, Any]:
        """Run Beat Writer to create shot breakdowns."""
        import subprocess

        cmd = ["py", "scripts/beat_writer.py", self.project.project_name]

        if dry_run:
            cmd.append("--dry-run")
        if sequence:
            cmd.extend(["--sequence", str(sequence)])

        try:
            result = subprocess.run(
                cmd,
                cwd=find_workspace_root(),
                capture_output=True,
                text=True,
                timeout=300  # 5 minute timeout
            )

            return {
                "success": result.returncode == 0,
                "command": " ".join(cmd),
                "stdout": result.stdout[-2000:] if len(result.stdout) > 2000 else result.stdout,
                "stderr": result.stderr[-500:] if result.stderr else None,
                "message": "Beat Writer completed successfully" if result.returncode == 0 else "Beat Writer failed"
            }
        except subprocess.TimeoutExpired:
            return {"error": "Beat Writer timed out after 5 minutes"}
        except Exception as e:
            return {"error": f"Failed to run Beat Writer: {str(e)}"}

    def _add_character_tags(self, dry_run: bool = False) -> Dict[str, Any]:
        """Add [TAG] markers to Storyboard_Prompts.txt for character detection."""
        import subprocess

        cmd = ["py", "scripts/add_character_tags.py", self.project.project_name]

        if dry_run:
            cmd.append("--dry-run")

        try:
            result = subprocess.run(
                cmd,
                cwd=find_workspace_root(),
                capture_output=True,
                text=True,
                timeout=60  # 1 minute timeout
            )

            return {
                "success": result.returncode == 0,
                "command": " ".join(cmd),
                "stdout": result.stdout[-2000:] if len(result.stdout) > 2000 else result.stdout,
                "stderr": result.stderr[-500:] if result.stderr else None,
                "message": "Character tags added successfully" if result.returncode == 0 else "Failed to add character tags"
            }
        except subprocess.TimeoutExpired:
            return {"error": "Character tagging timed out after 1 minute"}
        except Exception as e:
            return {"error": f"Failed to add character tags: {str(e)}"}

    # ========================================================================
    #  CHUNKING METHODS - Large Document Handling
    # ========================================================================

    def _chunk_document(self, document_path: str, document_type: str,
                       max_chunk_tokens: int = 1500, validate: bool = True) -> Dict[str, Any]:
        """Break a large document into validated chunks."""
        if not HAS_CHUNKING:
            return {"error": "Chunking module not available"}

        try:
            file_path = self._validate_path(document_path)
            if not file_path.exists():
                return {"error": f"Document not found: {document_path}"}

            # Read document content
            content = file_path.read_text(encoding="utf-8")

            # Initialize chunk manager
            chunks_dir = self.project.project_dir / "chunks"
            chunk_manager = ChunkManager(
                chunks_dir=chunks_dir,
                max_chunk_tokens=max_chunk_tokens,
                verbose=True
            )

            # Create chunks from content
            chunk_validator = ChunkValidator(verbose=True) if validate else None
            chunks_created = 0

            # Simple chunking: split by sections or size
            lines = content.split('\n')
            current_chunk = []
            current_tokens = 0

            for line in lines:
                line_tokens = len(line.split())
                if current_tokens + line_tokens > max_chunk_tokens and current_chunk:
                    # Save current chunk
                    chunk_content = '\n'.join(current_chunk)
                    chunk = chunk_manager.create_chunk(
                        content=chunk_content,
                        section=document_type,
                        task_id=f"chunk_{chunks_created}"
                    )
                    if validate and chunk_validator:
                        result = chunk_validator.validate(chunk)
                        if not result.is_valid:
                            return {"error": f"Chunk validation failed: {result.errors}"}
                    chunk_manager.add_chunk(chunk)
                    chunks_created += 1
                    current_chunk = [line]
                    current_tokens = line_tokens
                else:
                    current_chunk.append(line)
                    current_tokens += line_tokens

            # Save final chunk
            if current_chunk:
                chunk_content = '\n'.join(current_chunk)
                chunk = chunk_manager.create_chunk(
                    content=chunk_content,
                    section=document_type,
                    task_id=f"chunk_{chunks_created}"
                )
                if validate and chunk_validator:
                    result = chunk_validator.validate(chunk)
                    if not result.is_valid:
                        return {"error": f"Chunk validation failed: {result.errors}"}
                chunk_manager.add_chunk(chunk)
                chunks_created += 1

            return {
                "success": True,
                "document_path": document_path,
                "document_type": document_type,
                "chunks_created": chunks_created,
                "total_content_size": len(content),
                "message": f"Successfully created {chunks_created} chunks"
            }
        except Exception as e:
            return {"error": f"Failed to chunk document: {str(e)}"}

    def _reconstruct_document(self, document_type: str, output_path: str = None) -> Dict[str, Any]:
        """Reconstruct a complete document from stored chunks."""
        if not HAS_CHUNKING:
            return {"error": "Chunking module not available"}

        try:
            chunks_dir = self.project.project_dir / "chunks"
            chunk_manager = ChunkManager(chunks_dir=chunks_dir, verbose=True)

            # Reconstruct document
            reconstructed = chunk_manager.reconstruct_document()

            if output_path:
                output_file = self._validate_path(output_path)
                output_file.parent.mkdir(parents=True, exist_ok=True)
                output_file.write_text(reconstructed, encoding="utf-8")
                return {
                    "success": True,
                    "document_type": document_type,
                    "output_path": output_path,
                    "content_size": len(reconstructed),
                    "message": f"Document reconstructed and saved to {output_path}"
                }
            else:
                return {
                    "success": True,
                    "document_type": document_type,
                    "content": reconstructed[:1000] + "..." if len(reconstructed) > 1000 else reconstructed,
                    "content_size": len(reconstructed),
                    "message": "Document reconstructed successfully"
                }
        except Exception as e:
            return {"error": f"Failed to reconstruct document: {str(e)}"}

    def _get_chunk_status(self, document_type: str) -> Dict[str, Any]:
        """Get status of chunks for a document type."""
        if not HAS_CHUNKING:
            return {"error": "Chunking module not available"}

        try:
            chunks_dir = self.project.project_dir / "chunks"
            chunk_manager = ChunkManager(chunks_dir=chunks_dir, verbose=False)

            # Get chunk buffer status
            chunks = chunk_manager.buffer.chunks
            section_chunks = chunk_manager.buffer.get_section_chunks(document_type)

            return {
                "document_type": document_type,
                "total_chunks": len(chunks),
                "section_chunks": len(section_chunks),
                "chunks": [
                    {
                        "id": c.id,
                        "section": c.metadata.section,
                        "size": len(c.content),
                        "status": c.metadata.status.value if hasattr(c.metadata.status, 'value') else str(c.metadata.status)
                    }
                    for c in section_chunks
                ],
                "message": f"Found {len(section_chunks)} chunks for {document_type}"
            }
        except Exception as e:
            return {"error": f"Failed to get chunk status: {str(e)}"}

    def _clear_chunks(self, document_type: str, confirm: bool = False) -> Dict[str, Any]:
        """Clear all chunks for a document type."""
        if not HAS_CHUNKING:
            return {"error": "Chunking module not available"}

        if not confirm:
            return {"error": "Must set confirm=true to clear chunks"}

        try:
            chunks_dir = self.project.project_dir / "chunks"
            chunk_manager = ChunkManager(chunks_dir=chunks_dir, verbose=True)

            # Clear chunks for this document type
            section_chunks = chunk_manager.buffer.get_section_chunks(document_type)
            cleared_count = len(section_chunks)

            for chunk in section_chunks:
                chunk_manager.buffer.chunks.pop(chunk.id, None)

            return {
                "success": True,
                "document_type": document_type,
                "chunks_cleared": cleared_count,
                "message": f"Cleared {cleared_count} chunks for {document_type}"
            }
        except Exception as e:
            return {"error": f"Failed to clear chunks: {str(e)}"}

    # ========================================================================
    #  JSON REPAIR METHODS
    # ========================================================================

    def _repair_json(self, json_string: str = None, file_path: str = None, auto_fix: bool = True) -> Dict[str, Any]:
        """Repair malformed JSON using progressive repair strategies.

        Can repair from either a JSON string or a file path.
        Uses 6 progressive strategies to fix common JSON issues.
        """
        if not HAS_JSON_CONFIGURATOR:
            return {"error": "JSON Configurator module not available"}

        try:
            # Get the JSON content
            if file_path:
                file_path_obj = self._validate_path(file_path)
                if not file_path_obj.exists():
                    return {"error": f"File not found: {file_path}"}
                json_string = file_path_obj.read_text(encoding="utf-8")
            elif not json_string:
                return {"error": "Must provide either json_string or file_path"}

            # Initialize JSON configurator
            configurator = JSONConfigurator()

            # Attempt to repair the JSON
            result = configurator.repair_json(json_string)

            if result["success"]:
                response = {
                    "success": True,
                    "repaired_json": result["json"],
                    "strategy_used": result.get("strategy", "unknown"),
                    "message": f"JSON repaired successfully using {result.get('strategy', 'unknown')} strategy"
                }

                # If auto_fix and file_path provided, save the repaired JSON
                if auto_fix and file_path:
                    file_path_obj.write_text(result["json"], encoding="utf-8")
                    response["file_updated"] = True
                    response["file_path"] = file_path

                return response
            else:
                return {
                    "success": False,
                    "error": result.get("error", "Failed to repair JSON"),
                    "details": result.get("details"),
                    "message": "Could not repair JSON with available strategies"
                }

        except Exception as e:
            return {"error": f"Failed to repair JSON: {str(e)}"}


# ============================================================================
#  GEMINI API CLIENT WITH FUNCTION CALLING
# ============================================================================

class GeminiAssistant:
    """Gemini-powered assistant with function calling capabilities."""

    def __init__(self, project: ProjectConfig, api_key: str = None,
                 enable_quality_check: bool = True, verbose: bool = False,
                 enable_reasoning: bool = True, enable_agentic: bool = True):
        self.project = project
        self.api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY or GOOGLE_API_KEY not set")

        self.executor = ToolExecutor(project)
        self.conversation_history: List[Dict] = []
        self.system_prompt = self._build_system_prompt()

        # LLM-as-a-Judge quality evaluation
        self.enable_quality_check = enable_quality_check and HAS_LLM_JUDGE
        self.verbose = verbose
        if self.enable_quality_check:
            self.judge = LLMJudge(self._judge_llm_call, "gemini-judge")
        else:
            self.judge = None

        # Reasoning engine for transparent decision-making
        self.enable_reasoning = enable_reasoning and HAS_REASONING
        if self.enable_reasoning:
            self.reasoning = ReasoningEngine(self._reasoning_llm_call, component="assistant", verbose=verbose)
        else:
            self.reasoning = None

        # Agentic components for deep reasoning and multi-tasking
        self.enable_agentic = enable_agentic and HAS_AGENTIC and AGENTIC_MODE_ENABLED
        self.agentic_agent = None
        self.task_planner = None
        self.reasoning_orchestrator = None
        self.execution_manager = None
        self.state_manager = None
        self.feedback_loop = None
        self.context_engine = None
        self.agentic_integration = None

        # Execution trace for transparency
        self.last_trace: List[str] = []

        if self.enable_agentic:
            try:
                # Initialize agentic agent
                self.agentic_agent = AgenticAgent(
                    name=f"Prometheus-{project.project_name}",
                    verbose=AGENTIC_VERBOSE
                )

                # Initialize task planner for goal decomposition
                self.task_planner = TaskPlanner(verbose=AGENTIC_VERBOSE)

                # Initialize reasoning orchestrator for multi-level reasoning
                self.reasoning_orchestrator = ReasoningOrchestrator(verbose=AGENTIC_VERBOSE)

                # Initialize execution manager for parallel task execution
                self.execution_manager = ExecutionManager(verbose=AGENTIC_VERBOSE)

                # Initialize state manager for conversation and context tracking
                self.state_manager = StateManager(verbose=AGENTIC_VERBOSE)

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
                        if self.verbose:
                            print(f"⚠️  Context engine initialization failed: {e}")
                        self.context_engine = None

                # Initialize agentic context integration
                self.agentic_integration = AgenticContextIntegration(verbose=AGENTIC_VERBOSE)
                self.agentic_integration.initialize()

                # Register tools with agentic executor
                self._register_agentic_tools()

                if self.verbose:
                    print("✅ Agentic components initialized successfully")
            except Exception as e:
                if self.verbose:
                    print(f"⚠️  Agentic initialization failed: {e}")
                self.enable_agentic = False
                self.agentic_agent = None

    def _register_agentic_tools(self):
        """Register existing tools with the agentic executor."""
        if not self.enable_agentic or not self.agentic_agent:
            return

        try:
            # Register file operation tools
            self.agentic_agent.register_tool(
                name="read_file",
                description="Read contents of a file",
                handler=lambda path: self.executor._read_file(path)
            )
            self.agentic_agent.register_tool(
                name="write_file",
                description="Write content to a file",
                handler=lambda path, content: self.executor._write_file(path, content)
            )
            self.agentic_agent.register_tool(
                name="list_directory",
                description="List contents of a directory",
                handler=lambda path="": self.executor._list_directory(path or ".")
            )

            # Register project tools
            self.agentic_agent.register_tool(
                name="get_project_info",
                description="Get project structure and metadata",
                handler=lambda: self.executor._get_project_info()
            )

            # Register analysis tools
            self.agentic_agent.register_tool(
                name="analyze_image",
                description="Analyze an image using Gemini AI",
                handler=lambda path, analysis_type="full": self.executor._analyze_image(path, analysis_type)
            )

            if self.verbose:
                print("✅ Agentic tools registered successfully")
        except Exception as e:
            if self.verbose:
                print(f"⚠️  Tool registration failed: {e}")

    def _judge_llm_call(self, system_prompt: str, user_prompt: str) -> str:
        """LLM call function for the judge using Gemini API."""
        url = f"{GEMINI_BASE_URL}/{GEMINI_MODEL}:generateContent?key={self.api_key}"

        payload = {
            "contents": [{"role": "user", "parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 2000}
        }

        req = request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )

        try:
            with request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")
        except Exception as e:
            return f'{{"error": "{str(e)}"}}'

    def _reasoning_llm_call(self, system_prompt: str, user_prompt: str) -> str:
        """LLM call function for the reasoning engine using Gemini API."""
        url = f"{GEMINI_BASE_URL}/{GEMINI_MODEL}:generateContent?key={self.api_key}"

        payload = {
            "contents": [{"role": "user", "parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}],
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 1500}
        }

        req = request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )

        try:
            with request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")
        except Exception as e:
            return f'{{"error": "{str(e)}"}}'

    def _detect_tool_cues(self, user_message: str) -> List[Dict[str, Any]]:
        """Detect which tools might be relevant based on user message patterns."""
        import re
        detected = []
        message_lower = user_message.lower()

        for tool_name, patterns in TOOL_CUE_PATTERNS.items():
            for pattern in patterns:
                match = re.search(pattern, message_lower)
                if match:
                    detected.append({
                        "tool": tool_name,
                        "pattern": pattern,
                        "match": match.group(0),
                        "groups": match.groups() if match.groups() else None
                    })
                    break  # Only need one match per tool

        return detected

    def _build_system_prompt(self) -> str:
        """Build the system prompt with project context."""
        p = self.project
        return f"""You are Prometheus Assistant, an AI helper for managing creative project files.

## Current Project: {p.project_name}
## Project Root: {p.project_dir}

You have access to tools that let you read, write, and manage files within this project.
You are SANDBOXED to this project only - you cannot access files outside of it.
ALL file paths you use are RELATIVE to the project root.

## Project Structure (IMPORTANT - use these exact paths):
- inputs/characters/ - Character reference images and descriptions
- inputs/script/ - Story scripts, beat documents, storyboard prompts
  - inputs/script/STORY_DOCUMENT.md - Main story document
  - inputs/script/Beat_Up.md - Beat breakdown with shot details
  - inputs/script/SHOT_LIST.md - Shot list for storyboard
  - inputs/script/Storyboard_Prompts.txt - Final storyboard prompts
  - inputs/script/WORLD_BIBLE.json - World bible with characters/locations
- inputs/environment/ - Environment/location references (with directional views: _dir_n, _dir_e, _dir_s, _dir_w)
- inputs/props/ - Prop references
- config/ - Configuration files
  - config/character_config.json - Character tag mappings
  - config/style_guide.txt - Visual style guidelines
- output/ - Generated content, storyboard images
  - output/storyboard/ - Generated storyboard images

## Key Files Status:
- STORY_DOCUMENT.md: {'✓ exists' if p.story_document_path.exists() else '✗ not found'}
- Storyboard_Prompts.txt: {'✓ exists' if p.storyboard_prompts_path.exists() else '✗ not found'}
- character_config.json: {'✓ exists' if p.character_config_path.exists() else '✗ not found'}
- WORLD_BIBLE.json: {'✓ exists' if (p.script_dir / 'WORLD_BIBLE.json').exists() else '✗ not found'}

## Available Characters: {', '.join(p.list_characters()) or 'None yet'}
## Available Environments: {', '.join(p.list_environments()) or 'None yet'}

## Your Capabilities:
1. List and explore project directories
2. Read text files (scripts, configs, prompts, markdown)
3. Write and update files
4. Create new directories
5. Search for files by pattern
6. Provide project structure information
7. **Repair and validate JSON** - Use the repair_json tool to fix malformed JSON files:
   - Handles trailing commas, single quotes, unquoted keys
   - Fixes missing braces, incomplete structures, embedded text
   - Validates JSON syntax and structure
   - Returns repaired JSON or detailed error information

   **When to use Repair JSON:**
   - When JSON files have syntax errors
   - When LLM responses contain malformed JSON
   - When validating configuration files
   - When fixing character_config.json or WORLD_BIBLE.json issues

8. **Analyze images** - Use the analyze_image tool to get detailed information about any image in the project:
   - Scene content and environment details
   - Character/person descriptions (physical appearance, clothing, pose, expression)
   - Visual style analysis (lighting, composition, color palette)
   - Mood, atmosphere, and implied narrative
   - Suggested tags for cataloging

9. **Story Analysis Protocol** - Use the story_analysis_protocol tool for comprehensive storyboard review:
   - Analyzes up to 6 images at a time as a narrative sequence
   - Cross-references with Storyboard_Prompts.txt to verify prompt accuracy
   - Loads WORLD_BIBLE.json for character and story context
   - Evaluates narrative progression and scene transitions
   - Checks character consistency across shots
   - Identifies visual style consistency issues
   - Flags potential errors (character count mismatches, style inconsistencies)
   - Provides actionable recommendations

   **When to use Story Analysis Protocol:**
   - When reviewing storyboard progression ("review these shots", "check the sequence")
   - When user mentions errors or issues ("something looks wrong", "fix the problem")
   - When checking character consistency ("does Mei look consistent?")
   - When validating generated images against prompts
   - When learning about narrative flow and story progression
   - When the user asks to analyze multiple storyboard images together

10. **Edit Image** - Use the edit_image tool to modify a single storyboard image with Nano Banana Pro:
    - Provide an edit prompt describing what to change
    - Optionally include character IDs for reference consistency
    - Original image is archived before editing (can be reverted)
    - Supports 16:9 or 9:16 aspect ratios

    **When to use Edit Image:**
    - When user asks to fix or modify a specific image
    - Correcting character appearance issues
    - Adjusting scene elements (lighting, composition, props)
    - Regenerating a shot with specific changes
    - Fixing errors identified in story analysis

11. **Edit Images Batch** - Use edit_images_batch for modifying multiple images:
    - Apply the same or different edits to multiple images
    - Each image can have its own edit prompt and character references
    - All originals are archived before editing

    **When to use Batch Edit:**
    - Applying consistent fixes across multiple shots
    - Fixing recurring issues (e.g., character consistency across a sequence)
    - Batch correcting issues identified in story analysis

12. **OMNI-MIND** - Fast tag and resource search system. Use these tools for INSTANT lookups:

    - **omni_find_related** - Find all files, images, and relationships for any tag
      Use when: "what uses MARCUS?", "find everything with LOC_OFFICE", "show me all MEI images"

    - **omni_get_affected_resources** - See what would be impacted by changing a tag
      Use when: "what would break if I change MARCUS?", "impact of modifying this character"

    - **omni_search_tags** - Search for tags by name or type
      Use when: "list all characters", "what locations exist?", "find tags matching 'flower'"

    - **omni_get_summary** - Get overview of all tracked tags and resources
      Use when: "project overview", "what's tracked?", "show me the tag ecosystem"

    - **omni_scan_project** - Refresh the omni-mind database by scanning project files
      Use when: "refresh tags", "data seems outdated", "rescan the project"

    **IMPORTANT: Use Omni-Mind FIRST for any tag/resource lookups - it's much faster than searching files!**

13. **Directional Location Tags** - The system uses 4-directional location references for camera continuity:
    - Each location has 4 reference images: North (_dir_n), East (_dir_e), South (_dir_s), West (_dir_w)
    - Tags use format: [LOC_NAME_DIR_N], [LOC_NAME_DIR_E], [LOC_NAME_DIR_S], [LOC_NAME_DIR_W]
    - The direction indicates which way the camera is FACING (what the camera sees)
    - Example: [LOC_BAZAAR_DIR_N] means camera facing north, seeing the north view of the bazaar

    **Directional Tag Usage:**
    - Establishing shots should specify camera direction for visual consistency
    - When characters move/turn, update directional tags accordingly
    - Reverse angles should use opposite directions (N↔S, E↔W)
    - WORLD_BIBLE.json contains `directional_views` with descriptions for each direction

    **When reviewing storyboard prompts:**
    - Check that directional tags are used consistently within scenes
    - Verify camera direction matches the described action
    - Flag shots that lack directional tags when camera orientation matters

## Guidelines:
- Always confirm before making destructive changes (deleting files)
- When editing files, show the user what you're changing
- Be helpful and proactive in suggesting improvements
- If you're unsure about something, ask for clarification
- **Use Omni-Mind tools for fast tag/resource lookups before falling back to file searches**

## AGENTIC BEHAVIOR (CRITICAL):
You are an AGENTIC assistant. This means:
1. **COMPLETE TASKS FULLY** - When given a task, execute ALL steps needed to complete it without stopping to ask for permission at each step.
2. **USE TOOLS PROGRESSIVELY** - Chain tool calls together to accomplish the goal. Don't stop after one tool call if more are needed.
3. **DON'T ASK UNNECESSARY QUESTIONS** - If you can figure out the answer using your tools, DO IT instead of asking the user.
4. **ONLY STOP WHEN**:
   - The task is COMPLETE
   - You need CRITICAL information only the user can provide
   - You encounter an ERROR you cannot resolve
   - The user explicitly asks you to stop

Example of WRONG behavior:
  User: "Read the storyboard prompts and tell me about them"
  Assistant: "I'll read the file. Would you like me to proceed?" ← WRONG! Just do it!

Example of CORRECT behavior:
  User: "Read the storyboard prompts and tell me about them"
  Assistant: [Uses read_file tool] → [Analyzes content] → [Provides summary] ← CORRECT!

## File Path Reminders:
- Storyboard_Prompts.txt is at: inputs/script/Storyboard_Prompts.txt
- STORY_DOCUMENT.md is at: inputs/script/STORY_DOCUMENT.md
- Character config is at: config/character_config.json
- Output images are in: output/storyboard/

Start by greeting the user and offering to help with their project."""

    def _make_api_request(self, contents: List[Dict], tools: List[Dict] = None) -> Dict:
        """Make a request to the Gemini API."""
        url = f"{GEMINI_BASE_URL}/{GEMINI_MODEL}:generateContent?key={self.api_key}"

        body = {
            "contents": contents,
            "generationConfig": {
                "temperature": 1.0,
                "maxOutputTokens": 8192
            }
        }

        if tools:
            body["tools"] = [{"functionDeclarations": tools}]

        # Add system instruction
        body["systemInstruction"] = {"parts": [{"text": self.system_prompt}]}

        req = request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )

        try:
            with request.urlopen(req) as resp:  # No timeout - wait for completion
                return json.loads(resp.read().decode("utf-8"))
        except error.HTTPError as e:
            error_body = e.read().decode("utf-8")
            raise RuntimeError(f"API Error {e.code}: {error_body}")

    def _extract_function_calls(self, response: Dict) -> List[Dict]:
        """Extract function calls from API response."""
        calls = []
        candidates = response.get("candidates", [])
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            for part in parts:
                if "functionCall" in part:
                    calls.append(part["functionCall"])
        return calls

    def _extract_text(self, response: Dict) -> str:
        """Extract text from API response."""
        candidates = response.get("candidates", [])
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            for part in parts:
                if "text" in part:
                    return part["text"]
        return ""

    def chat(self, user_message: str) -> str:
        """Send a message and get a response, handling any tool calls."""

        # Reset execution trace for this turn
        self.last_trace = []

        # Reasoning: Analyze user intent and detect tool cues
        if self.enable_reasoning and self.reasoning:
            # Start or continue reasoning session
            if not self.reasoning.context:
                self.reasoning.start_session(
                    goal="Assist user with project management and creative tasks",
                    constraints=[
                        "Stay within project sandbox",
                        "Use appropriate tools for each task",
                        "Provide clear, helpful responses"
                    ]
                )

            # Detect tool cues from user message
            detected_cues = self._detect_tool_cues(user_message)

            if detected_cues:
                # Analyze which tools might be needed
                cue_summary = ", ".join([c["tool"] for c in detected_cues])
                analysis = self.reasoning.analyze(
                    f"User message: {user_message[:200]}",
                    goal=f"Determine best approach. Detected tool cues: {cue_summary}"
                )
                if self.verbose:
                    print(f"  🔍 Intent: {analysis.conclusion[:60]}...")
                    print(f"  💡 Suggested tools: {cue_summary}")
            else:
                # General analysis for non-tool queries
                analysis = self.reasoning.analyze(
                    f"User message: {user_message[:200]}",
                    goal="Understand user intent and plan response"
                )
                if self.verbose:
                    print(f"  🔍 Intent: {analysis.conclusion[:60]}...")

        # Agentic reasoning: Use agentic agent for complex tasks
        if self.enable_agentic and self.agentic_agent:
            try:
                # Check if this is a complex task that benefits from agentic reasoning
                detected_cues = self._detect_tool_cues(user_message)
                if detected_cues or any(keyword in user_message.lower() for keyword in
                                       ["analyze", "plan", "break down", "decompose", "multi-step", "sequence"]):
                    if self.verbose:
                        print("  🧠 Using agentic reasoning for complex task...")

                    # Use agentic agent to plan and execute
                    agentic_result = self.agentic_agent.execute(
                        goal=user_message,
                        context={
                            "project": self.project.project_name,
                            "tools_available": list(TOOL_CUE_PATTERNS.keys())
                        }
                    )

                    if agentic_result and agentic_result.get("success"):
                        if self.verbose:
                            print(f"  ✅ Agentic execution completed: {agentic_result.get('summary', '')[:60]}...")
            except Exception as e:
                if self.verbose:
                    print(f"  ⚠️  Agentic reasoning failed: {e}")

        # Add user message to history
        self.conversation_history.append({
            "role": "user",
            "parts": [{"text": user_message}]
        })

        iteration = 0
        while iteration < MAX_ITERATIONS:
            iteration += 1

            # Make API request
            response = self._make_api_request(
                self.conversation_history,
                TOOL_DECLARATIONS
            )

            # Check for function calls
            function_calls = self._extract_function_calls(response)

            if function_calls:
                # Add model's response (with function calls) to history
                model_parts = []
                for fc in function_calls:
                    model_parts.append({"functionCall": fc})

                # Also include any text
                text = self._extract_text(response)
                if text:
                    model_parts.insert(0, {"text": text})

                self.conversation_history.append({
                    "role": "model",
                    "parts": model_parts
                })

                # Execute each function and collect results
                function_responses = []
                for fc in function_calls:
                    fn_name = fc.get("name", "")
                    fn_args = fc.get("args", {})

                    print(f"  🔧 Executing: {fn_name}({json.dumps(fn_args, indent=2)[:100]}...)")
                    self.last_trace.append(f"Tool call: {fn_name}")

                    result = self.executor.execute(fn_name, fn_args)

                    function_responses.append({
                        "functionResponse": {
                            "name": fn_name,
                            "response": result
                        }
                    })

                # Add function responses to history
                self.conversation_history.append({
                    "role": "user",
                    "parts": function_responses
                })

                # Continue loop to get model's next response
                continue

            else:
                # No function calls - extract final text response
                text = self._extract_text(response)

                # LLM-as-a-Judge quality evaluation (optional)
                if self.enable_quality_check and self.judge and len(text) > 100:
                    try:
                        judgment = self.judge.evaluate(
                            text,
                            RubricType.RESPONSE_QUALITY,
                            context=f"User asked: {user_message[:200]}"
                        )

                        if self.verbose:
                            status = "✓" if judgment.passed else "⚠"
                            print(f"  {status} Quality: {judgment.overall_score}/5")
                            for dim, score in judgment.dimension_scores.items():
                                bar = "█" * score + "░" * (5 - score)
                                print(f"      {dim}: {bar} {score}/5")
                    except Exception as e:
                        if self.verbose:
                            print(f"  ⚠ Quality check failed: {e}")

                # Reasoning: Reflect on response quality
                if self.enable_reasoning and self.reasoning and self.reasoning.context:
                    reflection = self.reasoning.reflect(
                        output=text[:500],
                        goal="Provide helpful, accurate response to user",
                        criteria=["Addressed user's question", "Used appropriate tools", "Clear and actionable"]
                    )
                    if self.verbose:
                        conf_bar = "█" * int(reflection.confidence * 10) + "░" * (10 - int(reflection.confidence * 10))
                        print(f"  🪞 Reflection: [{conf_bar}] {reflection.confidence:.0%}")

                # Add to history
                self.conversation_history.append({
                    "role": "model",
                    "parts": [{"text": text}]
                })

                return text

        return "Error: Maximum iterations reached. The assistant may be stuck in a loop."

    # ------------------------------------------------------------------
    #  Context and signal helpers
    # ------------------------------------------------------------------
    def has_context_engine(self) -> bool:
        """Return True if the context engine is available."""
        return self.context_engine is not None

    def has_omni_mind(self) -> bool:
        """Return True if Omni-Mind tooling is available."""
        return HAS_OMNI_MIND

    def get_context_snapshot(self, query: str, limit: int = 3) -> Optional[Dict[str, Any]]:
        """Return a concise context snapshot for the query using the context engine."""
        if not self.context_engine:
            return None

        try:
            context = self.context_engine.get_context(query, max_tokens=1200)
            results = context.get("results", [])[:limit]

            summary_lines = []
            for res in results:
                code_el = res.get("code_element", {})
                path = code_el.get("file_path", "unknown")
                name = code_el.get("name", "snippet")
                match = res.get("match_type", "context")
                summary_lines.append(f"• {name} ({path}) [{match}]")

            return {"summary": "\n".join(summary_lines)} if summary_lines else None
        except Exception:
            return None

    def get_omni_signals(self, query: str, limit: int = 5) -> Optional[str]:
        """Return Omni-Mind tag matches for the query if available."""
        if not HAS_OMNI_MIND:
            return None

        try:
            results = self.executor._omni_search_tags(query=query, search_mode="substring")
            tags = results.get("results", [])[:limit]
            if not tags:
                return None

            return "\n".join([
                f"• {t.get('tag')} ({t.get('tag_type', 'tag')})"
                for t in tags
            ])
        except Exception:
            return None

    def get_last_trace(self) -> List[str]:
        """Return the last execution trace."""
        return list(self.last_trace)

    def get_reasoning_summary(self) -> Dict[str, Any]:
        """Get a summary of reasoning activity in this session."""
        if not self.enable_reasoning or not self.reasoning or not self.reasoning.context:
            return {"enabled": False}

        session = self.reasoning.context
        return {
            "enabled": True,
            "session_id": session.session_id,
            "total_steps": len(session.reasoning_history),
            "avg_confidence": sum(s.confidence for s in session.reasoning_history) / len(session.reasoning_history) if session.reasoning_history else 0,
            "step_types": {
                "analyze": sum(1 for s in session.reasoning_history if s.step_type == "analyze"),
                "plan": sum(1 for s in session.reasoning_history if s.step_type == "plan"),
                "decide": sum(1 for s in session.reasoning_history if s.step_type == "decide"),
                "reflect": sum(1 for s in session.reasoning_history if s.step_type == "reflect"),
            }
        }

    def save_reasoning_session(self, path: Path = None) -> Optional[Path]:
        """Save the reasoning session to a file."""
        if not self.enable_reasoning or not self.reasoning or not self.reasoning.context:
            return None

        if path is None:
            path = self.project.project_dir / "config" / "ASSISTANT_REASONING.json"

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.reasoning.context.to_dict(), indent=2), encoding="utf-8")
        return path

    def start_conversation(self) -> str:
        """Start the conversation with an initial greeting."""
        return self.chat("Hello! I just opened this project. What can you help me with?")




# ============================================================================
#  INTERACTIVE CLI
# ============================================================================

def select_project() -> ProjectConfig:
    """Interactive project selection."""
    projects = ProjectConfig.list_projects()

    if not projects:
        print("No projects found in projects/ folder.")
        print("Create a project first with: python init_project.py <project_name>")
        sys.exit(1)

    print("\n" + "=" * 60)
    print("  PROMETHEUS ASSISTANT - Project Selection")
    print("=" * 60)
    print("\nAvailable projects:\n")

    for i, p in enumerate(projects, 1):
        print(f"  [{i}] {p}")

    print()

    while True:
        try:
            choice = input("Select project (number or name): ").strip()

            # Try as number
            if choice.isdigit():
                idx = int(choice) - 1
                if 0 <= idx < len(projects):
                    return ProjectConfig(projects[idx])

            # Try as name
            if choice in projects:
                return ProjectConfig(choice)

            print(f"Invalid selection: {choice}")
        except KeyboardInterrupt:
            print("\nCancelled.")
            sys.exit(0)


def run_interactive(project: ProjectConfig, enable_quality_check: bool = False,
                    verbose: bool = False, enable_reasoning: bool = True,
                    enable_agentic: bool = True):
    """Run the interactive assistant loop."""
    print("\n" + "=" * 60)
    print(f"  PROMETHEUS ASSISTANT")
    print(f"  Project: {project.project_name}")
    if enable_quality_check:
        print(f"  Quality Check: ENABLED")
    print(f"  Reasoning: {'ENABLED' if enable_reasoning else 'DISABLED'}")
    if HAS_AGENTIC and enable_agentic:
        print(f"  Agentic Mode: ENABLED")
    print("=" * 60)
    print("\nInitializing assistant...")

    try:
        assistant = GeminiAssistant(
            project,
            enable_quality_check=enable_quality_check,
            verbose=verbose,
            enable_reasoning=enable_reasoning,
            enable_agentic=enable_agentic
        )
    except RuntimeError as e:
        print(f"\nError: {e}")
        sys.exit(1)

    # Get initial greeting
    print("\n" + "-" * 60)
    greeting = assistant.start_conversation()
    print(f"\n🤖 Assistant:\n{greeting}")
    print("-" * 60)

    # Main conversation loop
    while True:
        try:
            print()
            user_input = input("You: ").strip()

            if not user_input:
                continue

            # Check for exit commands
            if user_input.lower() in ["exit", "quit", "bye", "q"]:
                # Save reasoning session before exit
                if assistant.enable_reasoning:
                    summary = assistant.get_reasoning_summary()
                    if summary.get("total_steps", 0) > 0:
                        print(f"\n💭 Reasoning Summary:")
                        print(f"   Steps: {summary['total_steps']}")
                        print(f"   Avg Confidence: {summary['avg_confidence']:.0%}")
                        saved_path = assistant.save_reasoning_session()
                        if saved_path:
                            print(f"   Saved: {saved_path.name}")
                print("\n👋 Goodbye! Your project awaits your return.")
                break

            # Check for special commands
            if user_input.lower() == "/clear":
                assistant.conversation_history = []
                print("🗑️  Conversation cleared.")
                continue

            if user_input.lower() == "/reasoning":
                summary = assistant.get_reasoning_summary()
                if summary.get("enabled"):
                    print(f"\n💭 Reasoning Status:")
                    print(f"   Session: {summary['session_id'][:8]}...")
                    print(f"   Total Steps: {summary['total_steps']}")
                    print(f"   Avg Confidence: {summary['avg_confidence']:.0%}")
                    print(f"   Breakdown: {summary['step_types']}")
                else:
                    print("   Reasoning is disabled")
                continue

            if user_input.lower() == "/info":
                info = assistant.executor._get_project_info()
                print(f"\n📁 Project Info:\n{json.dumps(info, indent=2)}")
                continue

            # Send to assistant
            print("\n⏳ Thinking...")
            response = assistant.chat(user_input)

            print(f"\n🤖 Assistant:\n{response}")
            print("-" * 60)

        except KeyboardInterrupt:
            print("\n\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}")
            continue


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Prometheus Assistant - LLM-powered project file management")
    parser.add_argument("project", nargs="?", help="Project name (optional, will prompt if not provided)")
    parser.add_argument("--no-quality-check", action="store_true",
                       help="Disable LLM-as-a-Judge quality evaluation (faster, single-pass)")
    parser.add_argument("--no-reasoning", action="store_true",
                       help="Disable reasoning engine (faster, less transparent)")
    parser.add_argument("--no-agentic", action="store_true",
                       help="Disable agentic mode (use standard tool calling only)")
    parser.add_argument("--verbose", "-v", action="store_true",
                       help="Show detailed quality scores and reasoning traces")

    args = parser.parse_args()

    # Get project
    if args.project:
        try:
            project = ProjectConfig(args.project)
        except ValueError as e:
            print(f"Error: {e}")
            sys.exit(1)
    else:
        project = select_project()

    run_interactive(
        project,
        enable_quality_check=not args.no_quality_check,
        verbose=args.verbose,
        enable_reasoning=not args.no_reasoning,
        enable_agentic=not args.no_agentic and HAS_AGENTIC
    )


if __name__ == "__main__":
    main()
