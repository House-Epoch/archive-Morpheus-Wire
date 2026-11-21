# Prometheus Director - Requirements

## Python Version

- **Python 3.10+** required (tested with Python 3.14)

## Python Dependencies

### Core Dependencies (Required)

| Package | Purpose |
|---------|---------|
| `python-dotenv` | Load environment variables from `.env` file |
| `Pillow` | Image processing (mosaics, character sheets, labeling) |

### GUI Dependencies (for Graphical Interface)

| Package | Purpose |
|---------|---------|
| `customtkinter` | Modern Tkinter-based GUI framework |

### Optional Dependencies

| Package | Purpose |
|---------|---------|
| `mcp` | MCP server support (for Prometheus Director MCP integration) |
| `anthropic` | Direct Anthropic SDK usage (alternative to REST API) |

## API Keys Required

The system uses multiple AI APIs. Configure these in a `.env` file in the project root:

### Text Generation APIs (at least one required)

| Environment Variable | Service | Purpose |
|---------------------|---------|---------|
| `GEMINI_API_KEY` | Google AI Studio | Text generation, visual analysis, image generation |
| `GOOGLE_API_KEY` | Google AI Studio | Alternative to GEMINI_API_KEY |
| `ANTHROPIC_API_KEY` | Anthropic | Claude text generation |
| `CLAUDE_API_KEY` | Anthropic | Alternative to ANTHROPIC_API_KEY |
| `XAI_API_KEY` | xAI | Grok reasoning LLM |
| `GROK_API_KEY` | xAI | Alternative to XAI_API_KEY |

### Image Generation APIs

| Environment Variable | Service | Purpose |
|---------------------|---------|---------|
| `REPLICATE_API_TOKEN` | Replicate | Seedream 4.5 image generation |
| `GEMINI_API_KEY` | Google AI Studio | Nano Banana Pro (Gemini 3 Pro Image) |

### Optional Configuration

| Environment Variable | Default | Purpose |
|---------------------|---------|---------|
| `GROK_MODEL` | `grok-4-fast` | Override default Grok model |

## Available LLMs

The system supports interactive LLM selection at runtime:

| ID | Name | Provider | Model |
|----|------|----------|-------|
| `claude-opus` | Claude Opus 4.5 | Anthropic | claude-opus-4-5-20251101 |
| `claude-sonnet` | Claude Sonnet 4.5 | Anthropic | claude-sonnet-4-5-20250929 |
| `claude-haiku` | Claude Haiku 4.5 | Anthropic | claude-haiku-4-5-20251001 |
| `gemini-flash` | Gemini 2.5 Flash | Google | gemini-2.5-flash |
| `gemini-pro` | Gemini 3 Pro | Google | gemini-3-pro-preview |
| `grok-4` | Grok 4 Latest Reasoning | xAI | grok-4 |
| `grok-3-fast` | Grok 3 Fast | xAI | grok-3-fast |

## Image Generators

| Generator | API | Best For |
|-----------|-----|----------|
| Seedream 4.5 | Replicate | Character consistency, reference-based generation |
| Nano Banana Pro | Gemini | Native aspect ratios, fast generation |

## System Requirements

- **OS**: Windows 10/11 (primary), macOS, Linux
- **RAM**: 8GB minimum, 16GB recommended
- **Storage**: 1GB+ per project (storyboard images)
- **Network**: Stable internet for API calls

## External Services

### Required Accounts

1. **Google AI Studio** - https://aistudio.google.com/
   - Get API key for Gemini models
   
2. **Replicate** - https://replicate.com/
   - Get API token for Seedream 4.5

### Optional Accounts

3. **Anthropic** - https://console.anthropic.com/
   - Get API key for Claude models
   
4. **xAI** - https://console.x.ai/
   - Get API key for Grok models

