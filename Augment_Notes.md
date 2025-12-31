# Image Continuity Blender (ICB) - Project Notes

## Architecture Overview
- **Backend**: FastAPI + Uvicorn (Python 3.11+)
- **Frontend**: Next.js 15 + React 19 + TypeScript + Zustand + Tailwind CSS
- **AI Models**: Grok 4.1 Fast (analysis), Isaac 0.1/Gemini (verification), Nano Banana Pro (editing)

## Project Structure
```
backend/
├── app/
│   ├── api/routers/          # FastAPI route handlers
│   ├── clients/              # AI client wrappers (grok, isaac, nano_banana)
│   ├── core/                 # Config, dependencies
│   ├── models/               # Pydantic schemas (entities, analysis, prompts)
│   └── services/             # Business logic services
frontend/
├── src/
│   ├── app/                  # Next.js App Router pages
│   ├── components/           # React components (ui, layout, frames, analysis, references)
│   ├── lib/                  # API client, utilities
│   ├── stores/               # Zustand state stores
│   └── types/                # TypeScript type definitions
```

## Key Services
1. **ScriptParser**: Parses markdown scripts → scenes, characters, props, continuity notes
2. **ReferenceProcessor**: Extracts visual attributes from reference sheets using AI
3. **FrameIngestionService**: Handles frame uploads with filename parsing (scene.frame.suffix.png)
4. **RollingWindowAnalyzer**: Dual-model analysis with 3-frame rolling window
5. **DiscrepancyDetector**: Compares frame analysis against references
6. **PromptGenerator**: Creates arrow-notation edit prompts for Nano Banana Pro
7. **EditExecutor**: Executes single-pass edits with retry logic
8. **VerificationLoop**: Verifies edits using Isaac 0.1
9. **ExportService**: Packages corrected frames with manifest

## API Endpoints
- `POST /api/productions` - Create production with optional script
- `POST /api/frames/upload` - Upload frames (batch)
- `POST /api/references/upload` - Upload reference sheets
- `POST /api/analysis/start` - Start dual-model analysis
- `GET /api/analysis/progress/{id}` - Get analysis progress
- `POST /api/execution/generate` - Generate edit prompts
- `POST /api/execution/execute` - Execute edits
- `GET /api/exports/{production_id}` - List/download exports

## Filename Conventions
- Frames: `scene.frame.suffix.png` (e.g., `4.1.cA.png`)
- References: `entity_id.png` (e.g., `char_alice.png`, `prop_sword.png`)

## Environment Variables
```
GROK_API_KEY=           # Grok 4.1 Fast API key
GEMINI_API_KEY=         # Isaac 0.1 (Gemini) API key
NANO_BANANA_API_KEY=    # Nano Banana Pro API key
UPLOAD_DIR=./uploads    # File storage directory
```

## Running the Project
```bash
# Backend
cd backend && pip install -r requirements.txt && uvicorn app.main:app --reload

# Frontend
cd frontend && npm install && npm run dev
```

## Workflow
1. **Upload**: Script (markdown) + Reference sheets + Frames
2. **Analyze**: Dual-model comparison (Grok + Isaac) with rolling window
3. **Review**: Discrepancy detection with severity levels (critical/high/medium/low)
4. **Execute**: Single-pass editing via Nano Banana Pro with verification loop
5. **Export**: Package corrected frames with manifest JSON

