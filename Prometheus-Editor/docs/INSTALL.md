# Prometheus Director - Installation Guide

## Quick Start

### 1. Install Python

Download and install Python 3.10 or higher from https://python.org

Verify installation:
```bash
python --version
```

### 2. Install Dependencies

```bash
pip install python-dotenv Pillow customtkinter
```

> **Note:** `customtkinter` is required for the GUI. If you only want the terminal UI, you can skip it.

### 3. Configure API Keys

Create a `.env` file in the project root:

```env
# Required: At least one text generation API
GEMINI_API_KEY=your_gemini_api_key_here

# Required for image generation (choose one or both)
REPLICATE_API_TOKEN=your_replicate_token_here

# Optional: Additional LLM providers
ANTHROPIC_API_KEY=your_anthropic_key_here
XAI_API_KEY=your_xai_key_here
```

### 4. Launch Prometheus Director

**GUI Mode (Recommended):**
```batch
launch_gui.bat
```
Or directly:
```bash
python scripts/gui/main.py
```

**Terminal Mode:**
```batch
launch.bat
```
Or directly:
```bash
python scripts/prometheus_ui.py
```

---

## Detailed Setup

### Getting API Keys

#### Google AI Studio (Gemini)
1. Go to https://aistudio.google.com/
2. Sign in with Google account
3. Click "Get API Key" → "Create API Key"
4. Copy the key to your `.env` as `GEMINI_API_KEY`

#### Replicate (Seedream 4.5)
1. Go to https://replicate.com/
2. Create account or sign in
3. Go to Account Settings → API Tokens
4. Create new token
5. Copy to your `.env` as `REPLICATE_API_TOKEN`

#### Anthropic (Claude) - Optional
1. Go to https://console.anthropic.com/
2. Create account or sign in
3. Go to API Keys
4. Create new key
5. Copy to your `.env` as `ANTHROPIC_API_KEY`

#### xAI (Grok) - Optional
1. Go to https://console.x.ai/
2. Create account or sign in
3. Generate API key
4. Copy to your `.env` as `XAI_API_KEY`

---

## Project Structure

After installation, your workspace should look like:

```
Prometheus Director/
├── .env                    # Your API keys (create this)
├── launch_gui.bat          # GUI launcher (recommended)
├── launch.bat              # Terminal UI launcher
├── scripts/                # Python scripts
│   ├── gui/                # GUI application
│   │   ├── main.py         # GUI entry point
│   │   ├── views/          # UI components
│   │   └── controllers/    # Business logic
│   ├── prometheus_ui.py    # Terminal UI
│   ├── prometheus_writer.py
│   ├── generate_storyboard.py
│   └── ...
├── projects/               # Your projects
│   └── My_Project/
│       ├── inputs/
│       │   ├── characters/
│       │   ├── environment/
│       │   └── style_moodboard/
│       ├── script/
│       ├── output/
│       └── config/
└── docs/                   # Documentation
```

---

## Verify Installation

Run the following to verify your setup:

```bash
python -c "from dotenv import load_dotenv; print('dotenv OK')"
python -c "from PIL import Image; print('Pillow OK')"
python scripts/prometheus_ui.py --help
```

---

## Troubleshooting

### "No module named 'dotenv'"
```bash
pip install python-dotenv
```

### "No module named 'PIL'"
```bash
pip install Pillow
```

### "No module named 'customtkinter'" (GUI only)
```bash
pip install customtkinter
```

### "No LLM API keys configured"
Ensure your `.env` file exists in the project root and contains at least one valid API key.

### Python not found on Windows
Update `launch.bat` line 17 to point to your Python installation:
```batch
set "PYTHON=C:\Path\To\Your\python.exe"
```

---

## MCP Server Setup (Optional)

For Claude Desktop or Augment integration:

```bash
cd mcp_servers/prometheus_director
pip install -e .
```

See `mcp_servers/prometheus_director/README.md` for configuration details.

