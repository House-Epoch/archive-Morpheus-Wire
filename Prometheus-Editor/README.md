# Prometheus Director

A comprehensive cinematic storyboard generation and visual storytelling platform powered by AI. Prometheus Director combines advanced LLM reasoning with state-of-the-art image generation to create detailed shot lists, beat breakdowns, and photorealistic storyboards.

## Features

- **Beat Writer**: Expands story scenes into progressive cinematic shots with emotional close-ups
- **Shot List Generator**: Parses beat breakdowns to create detailed storyboard prompts
- **Prometheus Writer**: Iterative script refinement using multi-authority reasoning
- **Prometheus Director**: Unified pipeline orchestration with real-time progress tracking
- **Storyboard Generation**: Creates photorealistic images using Seedream 4.5 and Gemini 3 Pro
- **Character Management**: Consistent character rendering with reference images and style guides
- **GUI Interface**: CustomTkinter-based interface with real-time chat, task planning, and verbose output

## Supported LLM Models

- **Claude**: Opus 4.5, Sonnet 4.5, Haiku 4.5
- **Gemini**: 2.5 Flash, 3 Pro
- **Grok**: 4, 3-Fast

## Image Generation

- **Seedream 4.5**: High-quality cinematic images via Replicate API
- **Gemini 3 Pro Image Preview**: Fast image generation with reference support

## Installation

1. Clone the repository:
```bash
git clone https://github.com/YellowjacketXVI/Prometheus-Editor.git
cd Prometheus-Editor
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Set up environment variables:
```bash
# Create .env file with your API keys
ANTHROPIC_API_KEY=your_key_here
GOOGLE_API_KEY=your_key_here
REPLICATE_API_TOKEN=your_token_here
GROK_API_KEY=your_key_here
```

## Quick Start

### GUI Mode
```bash
python scripts/prometheus_ui.py
```

### Command Line
```bash
# Generate beat breakdown
python scripts/beat_writer.py "MyProject"

# Generate storyboard
python scripts/generate_storyboard.py "MyProject"

# Run full pipeline
python scripts/prometheus_director.py "MyProject"
```

## Project Structure

```
scripts/
├── prometheus_ui.py           # Main GUI application
├── prometheus_director.py      # Pipeline orchestrator
├── beat_writer.py             # Scene-to-shots expansion
├── shot_list_generator.py      # Prompt generation
├── prometheus_writer.py        # Script refinement
├── generate_storyboard.py      # Image generation
├── character_manager.py        # Character system
├── llm_selector.py            # LLM configuration
└── gui/                       # GUI components
    ├── views/                 # Dialog windows
    ├── controllers/           # Business logic
    └── models/                # Data models
```

## Testing

Run the test suite:
```bash
python -m pytest scripts/test_*.py
```

## License

MIT License - See LICENSE file for details

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

