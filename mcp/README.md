# Morpheus Bidirectional LLM Driver & MCP Plugin

This package provides a bidirectional integration between Morpheus Wire and major commercial LLMs:
- **Anthropic Claude** (Claude Desktop, Claude Code, Claude Pro/Team)
- **OpenAI ChatGPT** (Custom GPTs, GPT Actions, ChatGPT Plus/Pro)
- **xAI Grok** (Grok 4.7 tool calling & SuperGrok subscription)
- **Moonshot Kimi** (Kimi K1 / Kimi Chat)

## How It Works

### Direction 1: Morpheus as MCP Server (External AI -> Morpheus)
Enables Claude Desktop, ChatGPT, Grok, or Kimi to inspect your screenplay, discover characters, direct camera lenses/lighting, and dispatch rendering stages directly in the cloud.

#### Available Tools
1. `morpheus_get_project_context`: Inspect current project state, screenplay, cast, locations, and active workers.
2. `morpheus_propose_story_delta`: Stage changes to characters, locations, dialogue, or beats.
3. `morpheus_direct_framing`: Direct cinematic shot size, camera angle, lens intent, and lighting mood.
4. `morpheus_dispatch_pipeline_stage`: Trigger `production_prepare`, `frame_generation`, or `video_generation`.
5. `morpheus_stream_realization`: Query progressive run events and entity discovery.

### Direction 2: Native Subscription as Pipeline Driver (Morpheus -> External AI)
Allows Morpheus pipeline workers to route reasoning tasks (character extraction, story bible compilation, scene decomposition) through the user's active personal subscription via MCP:
- Cost: **$0.00 in cloud API credits** (uses personal subscription).
- Fallback: Automatically falls back to Grok 4.7 API via xAI if subscription host is offline.

## Setup Instructions

### 1. Claude Desktop
Add the contents of `claude_desktop_config.json` to your Claude Desktop config file:
- **macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows**: `%APPDATA%\Claude\claude_desktop_config.json`

### 2. ChatGPT (Custom GPT / Actions)
1. Go to ChatGPT -> My GPTs -> Create a GPT.
2. Under "Actions", click "Create new action".
3. Import the OpenAPI 3.1 schema generated from `chatgpt_adapter.py`.
4. Point server URL to your Morpheus deployment.

### 3. Grok 4.7 & Kimi
Use `grok_adapter.py` or `kimi_adapter.py` to register tool calling definitions into the respective SDK client or agent environment.
