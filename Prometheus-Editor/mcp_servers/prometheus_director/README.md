# PROMETHEUS DIRECTOR MCP Server

Script Ingestion & Project Creation for AI Storyboard Generation using Claude Opus 4.5.

## Overview

This MCP server integrates with the PROMETHEUS DIRECTOR system to transform raw creative ideas into production-ready storyboard projects. It uses Claude Opus 4.5 for intelligent script expansion.

## Tools

### `ingest_script`
Transform a raw script/idea into a complete storyboard project.

**Input:**
- `idea` (required): The raw script, story idea, or creative concept
- `style` (optional): Visual style (e.g., "film noir", "anime", "photorealistic")

**Creates:**
- Project folder structure
- `Storyboard_Prompts.txt` - Shot-by-shot prompts for image generation
- `STORY_DOCUMENT.md` - Full narrative document
- `Character_Guide.txt` - Character descriptions with tags
- `Shot_List.txt` - Quick reference shot list

### `list_projects`
List all available projects in the workspace.

### `get_project_status`
Get detailed status of a specific project including asset counts, shot counts, and generation progress.

### `create_empty_project`
Create an empty project with folder structure (without AI script expansion).

### `parse_existing_script`
Parse an existing script file into structured scenes/shots.

## Installation

1. Install dependencies:
```bash
pip install mcp anthropic
```

2. Set your Anthropic API key:
```bash
set ANTHROPIC_API_KEY=your-key-here
```

## Claude Desktop Configuration

Add to your Claude Desktop config (`%APPDATA%\Claude\claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "prometheus-director": {
      "command": "python",
      "args": [
        "C:/Users/Nikoles/Documents/Prompt God/mcp_servers/prometheus_director/server.py"
      ],
      "env": {
        "ANTHROPIC_API_KEY": "your-anthropic-api-key"
      }
    }
  }
}
```

## Workflow

```
1. IDEA INGESTION (Claude Desktop)
   └── Use ingest_script tool with your creative idea
   └── Claude Opus 4.5 expands into full project

2. PROJECT CREATED
   └── projects/{ProjectName}/
       ├── inputs/
       │   ├── characters/
       │   ├── environment/
       │   ├── props/
       │   ├── script/
       │   │   ├── Storyboard_Prompts.txt
       │   │   ├── STORY_DOCUMENT.md
       │   │   ├── Character_Guide.txt
       │   │   └── Shot_List.txt
       │   └── style_reference_moodboard/
       ├── output/
       └── config/

3. ADD REFERENCE IMAGES
   └── Add character/environment images to inputs/

4. RUN IN AUGMENT IDE
   └── Character Labeler → Generate Storyboard
```

## Example Usage

In Claude Desktop:

> "Create a storyboard project for a film noir detective story set in 1940s Los Angeles. The main character is a cynical private eye named Jack Marlowe who gets pulled into a case involving a missing heiress and a corrupt politician."

The MCP server will:
1. Use Claude Opus 4.5 to expand this into a full screenplay structure
2. Create the project folder with all necessary files
3. Generate detailed shot prompts with character tags
4. Create a comprehensive story document

## Integration with PROMETHEUS DIRECTOR

This MCP server is part of the larger PROMETHEUS DIRECTOR system:

- **MCP Server** (this) → Initial script ingestion via Claude Desktop
- **Augment IDE** → Image generation, character labeling, scene correction
- **Nano Banana** → AI image generation (Gemini)

