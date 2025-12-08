# Prometheus Director - Setup Guide

## Prerequisites

- Python 3.10+
- Git
- API Keys for:
  - Anthropic (Claude)
  - Google (Gemini)
  - Replicate (Seedream)
  - Grok (optional)

## Installation Steps

### 1. Clone Repository
```bash
git clone https://github.com/YellowjacketXVI/Prometheus-Editor.git
cd Prometheus-Editor
```

### 2. Create Virtual Environment
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure API Keys

Create a `.env` file in the root directory:
```
ANTHROPIC_API_KEY=sk-ant-...
GOOGLE_API_KEY=AIza...
REPLICATE_API_TOKEN=r8_...
GROK_API_KEY=xai-...
```

### 5. Launch GUI
```bash
python scripts/prometheus_ui.py
```

## Project Structure

Each project folder contains:
```
MyProject/
├── inputs/
│   ├── script/
│   │   └── story.md          # Main story document
│   └── config/
│       ├── characters.json   # Character definitions
│       ├── world_bible.json  # World settings
│       └── style_guide.txt   # Visual style guide
├── output/
│   ├── beat_breakdown.md     # Scene-to-shots expansion
│   ├── storyboard_prompts.md # Image generation prompts
│   ├── storyboard_images/    # Generated images
│   └── script.md             # Refined script
└── config/
    └── chat_history.json     # GUI chat history
```

## Creating a New Project

1. Open Prometheus Director GUI
2. Click "New Project"
3. Enter project name and story file path
4. Configure characters and world settings
5. Run Beat Writer to expand scenes
6. Run Shot List Generator for prompts
7. Run Storyboard Generator for images

## Troubleshooting

### API Errors
- Verify API keys in `.env` file
- Check API rate limits and quotas
- Review error logs in `scripts/logs/`

### Image Generation Issues
- Ensure reference images are in correct format (PNG/JPG)
- Check aspect ratio settings (default: 16:9)
- Verify Replicate API token has sufficient credits

### GUI Issues
- Update CustomTkinter: `pip install --upgrade customtkinter`
- Check Python version (3.10+ required)
- Review GUI logs in verbose output panel

## Performance Tips

- Use Claude Haiku for faster, cheaper LLM calls
- Batch image generation for multiple shots
- Enable concurrent processing for large projects
- Monitor API usage in the GUI dashboard

## Support

For issues and questions:
1. Check existing GitHub issues
2. Review documentation in scripts/
3. Enable verbose logging for debugging

