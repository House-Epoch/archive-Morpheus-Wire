# CineProAgent - Augment Notes

## Project Overview
CineProAgent transforms narrative content into production-ready creative prompts for image, video, dialogue, and sound generation.

## Architecture
- **Backend**: FastAPI + Python (cinepro package)
- **Frontend**: Next.js 15 + React 19 + Tailwind CSS
- **Database**: Supabase (PostgreSQL + Auth + Storage)
- **Models**: Claude Haiku 4.5 (staging) + Grok 4.1 Fast (generators)

## Key Files
- `cinepro/` - Core Python package
- `api/` - FastAPI application
- `frontend/` - Next.js frontend
- `database/schema.sql` - Supabase schema
- `shared/config.py` - System prompts (source of truth)

## Pipeline Flow
1. **Input** → Text prose or JSON scene graph
2. **Staging** → Claude Haiku 4.5 transforms prose to scene graph
3. **Generators** → Grok 4.1 Fast runs 4 generators in parallel
4. **Output** → JSON + Markdown for each generator type

## Cost Tracking
All API calls logged to `cinepro_api_calls` table with token counts and costs.

## Running
```bash
# Backend
pip install -r requirements.txt
uvicorn api.main:app --reload

# Frontend
cd frontend && npm install && npm run dev
```

