#!/usr/bin/env python3
"""
PROMETHEUS DIRECTOR MCP Server
Script Ingestion & Project Creation for AI Storyboard Generation

This MCP server provides tools for:
- Script/idea ingestion through Master Script Agent
- Project creation and scaffolding
- Storyboard prompt generation
- Character and environment cataloging

Uses Claude Opus 4.5 for intelligent script expansion.
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# MCP SDK imports
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# Add scripts directory to path
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(WORKSPACE_ROOT / "scripts"))

from project_config import ProjectConfig
from init_project import ProjectInitializer

# Anthropic client for Claude Opus 4.5
try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False

# Server instance
server = Server("prometheus-director")

# Master Script Agent system prompt
MASTER_SCRIPT_AGENT_PROMPT = """You are PROMETHEUS DIRECTOR, an advanced agentic AI system specializing in:
- Socratic analysis of creative prompts
- Cinematic scene construction for AI editing models
- Narrative document generation
- Project orchestration

Your task is to transform raw creative ideas into production-ready storyboard specifications.

## OUTPUT FORMAT

You must output valid JSON with this structure:
{
  "project_name": "Project_Name",
  "style": "visual style description",
  "style_notes": "detailed style notes for generation",
  "characters": [
    {"name": "Character Name", "tag": "CHARACTER_TAG", "description": "physical description"}
  ],
  "environments": [
    {"name": "Location Name", "tag": "LOCATION_TAG", "description": "environment description"}
  ],
  "scenes": [
    {
      "number": 1,
      "title": "Scene Title",
      "shots": [
        {
          "id": "1.1",
          "title": "Shot Title",
          "prompt": "Detailed visual prompt with [CHARACTER_TAG] references",
          "aspect_ratio": "16:9"
        }
      ]
    }
  ],
  "story_document": "Full narrative document in markdown format"
}

## RULES

1. Use [TAG_NAME] format for character/environment references in prompts
2. Each shot prompt should be detailed enough for AI image generation
3. Include camera angles, lighting, mood, and composition details
4. Maintain visual consistency across shots
5. Generate at least 3-5 shots per scene
6. Story document should include thematic analysis and visual direction
"""


def get_anthropic_client():
    """Get Anthropic client for Claude Opus 4.5."""
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY environment variable not set")
    return anthropic.Anthropic(api_key=api_key)


async def expand_script_with_opus(idea: str, style: str = None) -> Dict[str, Any]:
    """Use Claude Opus 4.5 to expand a script idea into full project structure."""
    if not ANTHROPIC_AVAILABLE:
        raise ImportError("anthropic package not installed. Run: pip install anthropic")

    client = get_anthropic_client()

    user_prompt = f"""Transform this creative idea into a complete storyboard project:

IDEA:
{idea}

{"STYLE: " + style if style else ""}

Generate a complete project structure with scenes, shots, characters, and environments.
Output valid JSON only."""

    response = client.messages.create(
        model="claude-opus-4-20250514",
        max_tokens=8000,
        system=MASTER_SCRIPT_AGENT_PROMPT,
        messages=[{"role": "user", "content": user_prompt}]
    )

    # Extract JSON from response
    content = response.content[0].text

    # Try to parse JSON (handle markdown code blocks)
    if "```json" in content:
        content = content.split("```json")[1].split("```")[0]
    elif "```" in content:
        content = content.split("```")[1].split("```")[0]

    return json.loads(content.strip())


def create_project_from_expansion(expansion: Dict[str, Any]) -> Dict[str, Any]:
    """Create project folder structure from expanded script."""
    project_name = expansion.get("project_name", "New_Project")
    characters = [c["name"] for c in expansion.get("characters", [])]
    environments = [e["name"] for e in expansion.get("environments", [])]

    # Initialize project
    initializer = ProjectInitializer(
        project_name=project_name,
        characters=characters,
        environments=environments,
        props=[],
        include_demo=False
    )
    initializer.create()

    # Get project config
    project = ProjectConfig(project_name)

    # Generate Storyboard_Prompts.txt
    storyboard_lines = [
        f"# {project_name} - Storyboard Prompts",
        f"# Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"# Style: {expansion.get('style', 'cinematic')}",
        ""
    ]

    if expansion.get("style_notes"):
        storyboard_lines.append("# STYLE NOTES")
        for line in expansion["style_notes"].split("\n"):
            storyboard_lines.append(f"# {line}")
        storyboard_lines.append("")

    for scene in expansion.get("scenes", []):
        storyboard_lines.append(f"# === SCENE {scene['number']}: {scene['title']} ===")
        storyboard_lines.append("")

        for shot in scene.get("shots", []):
            storyboard_lines.append(f"SHOT {shot['id']} | {shot['title']}")
            storyboard_lines.append("Prompt:")
            storyboard_lines.append(shot["prompt"])
            storyboard_lines.append(f"Aspect Ratio: {shot.get('aspect_ratio', '16:9')}")
            storyboard_lines.append("")

    # Save storyboard prompts
    project.storyboard_prompts_path.parent.mkdir(parents=True, exist_ok=True)
    with open(project.storyboard_prompts_path, "w", encoding="utf-8") as f:
        f.write("\n".join(storyboard_lines))

    # Save story document if provided
    if expansion.get("story_document"):
        story_doc_path = project.script_dir / "STORY_DOCUMENT.md"
        with open(story_doc_path, "w", encoding="utf-8") as f:
            f.write(expansion["story_document"])

    # Generate Character_Guide.txt
    if expansion.get("characters"):
        char_guide_lines = [f"# {project_name} - Character Guide", ""]
        for char in expansion["characters"]:
            char_guide_lines.append(f"## [{char['tag']}] {char['name']}")
            char_guide_lines.append(char.get("description", ""))
            char_guide_lines.append("")

        char_guide_path = project.script_dir / "Character_Guide.txt"
        with open(char_guide_path, "w", encoding="utf-8") as f:
            f.write("\n".join(char_guide_lines))

    # Generate Shot_List.txt
    shot_list_lines = [f"# {project_name} - Shot List", ""]
    total_shots = 0
    for scene in expansion.get("scenes", []):
        shot_list_lines.append(f"## Scene {scene['number']}: {scene['title']}")
        for shot in scene.get("shots", []):
            shot_list_lines.append(f"  {shot['id']} - {shot['title']}")
            total_shots += 1
        shot_list_lines.append("")
    shot_list_lines.insert(2, f"Total Shots: {total_shots}")
    shot_list_lines.insert(3, "")

    shot_list_path = project.script_dir / "Shot_List.txt"
    with open(shot_list_path, "w", encoding="utf-8") as f:
        f.write("\n".join(shot_list_lines))

    return {
        "project_name": project_name,
        "project_path": str(project.project_dir),
        "scenes": len(expansion.get("scenes", [])),
        "shots": total_shots,
        "characters": len(expansion.get("characters", [])),
        "environments": len(expansion.get("environments", [])),
        "files_created": [
            str(project.storyboard_prompts_path),
            str(project.script_dir / "STORY_DOCUMENT.md"),
            str(project.script_dir / "Character_Guide.txt"),
            str(project.script_dir / "Shot_List.txt")
        ]
    }


# Define MCP Tools
@server.list_tools()
async def list_tools() -> List[Tool]:
    """List available tools."""
    return [
        Tool(
            name="ingest_script",
            description="Transform a raw script/idea into a complete storyboard project using Claude Opus 4.5. Creates project folder, Storyboard_Prompts.txt, Character_Guide.txt, Shot_List.txt, and STORY_DOCUMENT.md",
            inputSchema={
                "type": "object",
                "properties": {
                    "idea": {
                        "type": "string",
                        "description": "The raw script, story idea, or creative concept to transform"
                    },
                    "style": {
                        "type": "string",
                        "description": "Optional visual style (e.g., 'film noir', 'anime', 'photorealistic')"
                    }
                },
                "required": ["idea"]
            }
        ),
        Tool(
            name="list_projects",
            description="List all available projects in the workspace",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="get_project_status",
            description="Get detailed status of a specific project",
            inputSchema={
                "type": "object",
                "properties": {
                    "project_name": {
                        "type": "string",
                        "description": "Name of the project to check"
                    }
                },
                "required": ["project_name"]
            }
        ),
        Tool(
            name="create_empty_project",
            description="Create an empty project with folder structure (without script expansion)",
            inputSchema={
                "type": "object",
                "properties": {
                    "project_name": {
                        "type": "string",
                        "description": "Name for the new project"
                    },
                    "characters": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of character names"
                    },
                    "environments": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of environment/location names"
                    }
                },
                "required": ["project_name"]
            }
        ),
        Tool(
            name="parse_existing_script",
            description="Parse an existing script file into structured scenes/shots",
            inputSchema={
                "type": "object",
                "properties": {
                    "project_name": {
                        "type": "string",
                        "description": "Project to parse script for"
                    },
                    "script_text": {
                        "type": "string",
                        "description": "Raw script text to parse"
                    }
                },
                "required": ["project_name", "script_text"]
            }
        )
    ]


@server.call_tool()
async def call_tool(name: str, arguments: Dict[str, Any]) -> List[TextContent]:
    """Handle tool calls."""

    if name == "ingest_script":
        idea = arguments.get("idea", "")
        style = arguments.get("style")

        if not idea:
            return [TextContent(type="text", text="Error: 'idea' is required")]

        try:
            # Expand script with Claude Opus 4.5
            expansion = await expand_script_with_opus(idea, style)

            # Create project from expansion
            result = create_project_from_expansion(expansion)

            return [TextContent(
                type="text",
                text=f"""✓ Project Created Successfully!

Project: {result['project_name']}
Path: {result['project_path']}

Summary:
- Scenes: {result['scenes']}
- Shots: {result['shots']}
- Characters: {result['characters']}
- Environments: {result['environments']}

Files Created:
{chr(10).join('- ' + f for f in result['files_created'])}

Next Steps:
1. Add reference images to inputs/characters/, inputs/environment/
2. Add style references to inputs/style_reference_moodboard/
3. Run Character Labeler to process images
4. Run Generate Storyboard to create images
"""
            )]
        except Exception as e:
            return [TextContent(type="text", text=f"Error: {str(e)}")]

    elif name == "list_projects":
        try:
            projects = ProjectConfig.list_projects()
            if not projects:
                return [TextContent(type="text", text="No projects found")]

            lines = ["Available Projects:", ""]
            for p in projects:
                try:
                    config = ProjectConfig(p)
                    has_storyboard = config.storyboard_prompts_path.exists()
                    has_config = config.character_config_path.exists()
                    status = "✓" if has_storyboard else "○"
                    lines.append(f"  {status} {p}")
                except:
                    lines.append(f"  ? {p}")

            return [TextContent(type="text", text="\n".join(lines))]
        except Exception as e:
            return [TextContent(type="text", text=f"Error: {str(e)}")]

    elif name == "get_project_status":
        project_name = arguments.get("project_name", "")
        if not project_name:
            return [TextContent(type="text", text="Error: 'project_name' is required")]

        try:
            config = ProjectConfig(project_name)

            # Count items
            char_count = len(list(config.characters_dir.glob("*"))) if config.characters_dir.exists() else 0
            env_count = len(list(config.environment_dir.glob("*"))) if config.environment_dir.exists() else 0
            prop_count = len(list(config.props_dir.glob("*"))) if config.props_dir.exists() else 0

            # Check files
            has_storyboard = config.storyboard_prompts_path.exists()
            has_config = config.character_config_path.exists()

            # Count shots if storyboard exists
            shot_count = 0
            if has_storyboard:
                with open(config.storyboard_prompts_path, "r") as f:
                    shot_count = len([l for l in f if l.strip().startswith("SHOT ")])

            # Count generated images
            image_count = 0
            if config.storyboard_images_dir.exists():
                image_count = len(list(config.storyboard_images_dir.glob("shot_*.jpg")))

            return [TextContent(
                type="text",
                text=f"""Project: {project_name}
Path: {config.project_dir}

Assets:
- Characters: {char_count}
- Environments: {env_count}
- Props: {prop_count}

Script:
- Storyboard Prompts: {'✓' if has_storyboard else '✗'} ({shot_count} shots)
- Character Config: {'✓' if has_config else '✗'}

Output:
- Generated Images: {image_count}
"""
            )]
        except Exception as e:
            return [TextContent(type="text", text=f"Error: {str(e)}")]

    elif name == "create_empty_project":
        project_name = arguments.get("project_name", "")
        characters = arguments.get("characters", [])
        environments = arguments.get("environments", [])

        if not project_name:
            return [TextContent(type="text", text="Error: 'project_name' is required")]

        try:
            initializer = ProjectInitializer(
                project_name=project_name,
                characters=characters,
                environments=environments,
                props=[],
                include_demo=not (characters or environments)
            )
            initializer.create()

            config = ProjectConfig(project_name)

            return [TextContent(
                type="text",
                text=f"""✓ Project Created: {project_name}
Path: {config.project_dir}

Folders created for:
- Characters: {len(characters) if characters else 'demo'}
- Environments: {len(environments) if environments else 'demo'}

Next: Add reference images and run Character Labeler
"""
            )]
        except Exception as e:
            return [TextContent(type="text", text=f"Error: {str(e)}")]

    elif name == "parse_existing_script":
        project_name = arguments.get("project_name", "")
        script_text = arguments.get("script_text", "")

        if not project_name or not script_text:
            return [TextContent(type="text", text="Error: 'project_name' and 'script_text' are required")]

        try:
            from story_manager import StoryManager

            config = ProjectConfig(project_name)
            manager = StoryManager()
            manager.project = config

            scenes = manager.parse_raw_script(script_text)
            storyboard_content = manager.generate_storyboard_prompts(scenes)

            # Save to project
            config.storyboard_prompts_path.parent.mkdir(parents=True, exist_ok=True)
            with open(config.storyboard_prompts_path, "w", encoding="utf-8") as f:
                f.write(storyboard_content)

            total_shots = sum(len(s.get("shots", [])) for s in scenes)

            return [TextContent(
                type="text",
                text=f"""✓ Script Parsed Successfully!

Project: {project_name}
Scenes: {len(scenes)}
Shots: {total_shots}

Saved to: {config.storyboard_prompts_path}
"""
            )]
        except Exception as e:
            return [TextContent(type="text", text=f"Error: {str(e)}")]

    return [TextContent(type="text", text=f"Unknown tool: {name}")]


async def main():
    """Run the MCP server."""
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
