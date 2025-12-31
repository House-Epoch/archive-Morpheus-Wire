# World Bible Builder - Augment Notes

## Project Overview
Agentic world-building system for narrative projects. FastAPI backend with Supabase + Grok LLM.

## Test Status (2025-12-31)
- **Backend Tests**: 8/8 PASSED ✓
- **API Flow Tests**: 4/4 PASSED ✓
- **Extraction Flow Tests**: 4/4 PASSED ✓ (17 entities extracted, 100% accuracy)
- **Frontend Build**: PASSED ✓ (Next.js 16.1.1 + Turbopack)
- **Model**: grok-4-1-fast (xAI's latest fast model as of Dec 2025)
- See `dev_tests/TEST_SUMMARY.md` for full details

## Bug Fixes (2025-12-31)
- **Extraction endpoint**: Removed invalid `world_config` attribute access from ExtractionResult
- **Synthesis endpoint**: Fixed auth to verify entity access from request body instead of query param
- **Cascade endpoints**: Fixed auth to verify project access from notification_id lookup
- **Export endpoints**: Fixed auth to verify project access from request body; added `/download` endpoint
- **Export service**: Added `export_csv()` method for CSV format support
- **Code cleanup**: Replaced print() with proper logging in extraction_service.py
- **Duplicate prevention**: Added deduplication in extraction_parser.py (batch-level) and extraction_repo.py (database-level)
- **Inference endpoints**: Fixed path parameter handling, added verbose logging
- **Entity detail page**: Added "Infer All Fields" button with loading state and error handling
- **Completion calculation**: Verified schema-based field counting is working correctly

## Architecture
- **Backend**: FastAPI (Python 3.11+) - async, Pydantic validation, auto-docs
- **Database**: Supabase (PostgreSQL + Auth + RLS) - multi-tenant security
- **LLM**: Grok API (grok-3-mini for speed, grok-3 for synthesis)
- **Frontend**: Next.js 16 + TypeScript + Tailwind CSS 4 + Radix UI + Zustand

## Core Flow
1. **Input** → User provides synopsis/script
2. **Extraction** → LLM extracts entities (CHAR_, LOC_, PROP_, etc.)
3. **Discovery** → User reviews/accepts/rejects extracted entities
4. **Foundation** → 3 proposals generated, user selects, synthesis locks in
5. **Building** → Tab-by-tab field completion with AI inference
6. **Cascade** → Changes propagate to related entities

## Key Files
- `app/main.py` - FastAPI entry, CORS, middleware
- `app/config.py` - Environment settings
- `app/api/v1/` - All REST endpoints
- `app/core/` - Business logic services
- `app/db/repositories/` - Database operations
- `app/llm/` - Grok client, prompts, parsers
- `supabase/migrations/` - SQL schema (4 files)
- `docs/` - Frontend integration guides
- `dev_tests/` - Test scripts and results

## Running Backend
```bash
py -m uvicorn app.main:app --host 0.0.0.0 --port 8000
# Docs at http://localhost:8000/docs
```

## Test User
- Email: thrivingnik@gmail.com
- Password: Hava1221!

## Test Input
The Virtuous Courtesan (orchids story from CineProAgent)

## Frontend Structure (frontend/)
```
src/
├── app/                    # Next.js App Router pages
│   ├── (auth)/            # Login/Signup pages
│   ├── projects/          # Project list & detail pages
│   │   └── [id]/          # Project dashboard, input, discovery, entities, cascades, export
├── components/
│   ├── ui/                # Radix-based primitives (Button, Card, Dialog, Tabs, etc.)
│   ├── shared/            # Reusable components (LoadingSpinner, EmptyState, TagBadge)
│   ├── entity/            # Entity-specific (FoundationPanel, ProposalCard, EntityTabContent)
│   ├── layout/            # AppLayout, Header, Sidebar
│   └── providers/         # AuthProvider
├── lib/
│   ├── api/               # API client functions (projects, entities, extraction, etc.)
│   ├── supabase/          # Supabase client (browser + server)
│   ├── constants/         # Category definitions, tab configs
│   └── utils.ts           # cn(), formatDate(), parseTag()
├── stores/                # Zustand stores (auth, project, entity, cascade, inference)
└── types/                 # TypeScript interfaces
```

## Running Frontend
```bash
cd frontend
npm run dev    # Dev server at http://localhost:3000
npm run build  # Production build
```

## Canonical Tag System (from morpheus-notation-bible.md)

**Format:** `[PREFIX_NAME]`

**Rules:**
- Wrapped in square brackets `[ ]`
- Prefix + underscore + name
- ALL UPPERCASE
- Underscores separate words (no spaces, hyphens, special chars)
- Globally unique within project scope

**Categories (10 total):**
| Prefix | Category | Tab Count |
|--------|----------|-----------|
| `CHAR_` | Characters | 6 |
| `LOC_` | Locations | 6 |
| `PROP_` | Props | 5 |
| `POLITICAL_` | Political | 6 |
| `SPECIES_` | Species | 5 |
| `BIOME_` | Biomes | 5 |
| `CELESTIAL_` | Celestial | 4 |
| `TECH_` | Tech/Magic | 5 |
| `STYLE_` | Styles | 4 |
| `CULTURE_` | Cultures | 5 |

**Examples:**
- `[CHAR_MEI]`, `[CHAR_LORD_ZHANG]`, `[CHAR_THE_STRANGER]`
- `[LOC_JADE_PAVILION]`, `[LOC_THRONE_ROOM]`
- `[PROP_SPIRIT_BLADE]`, `[POLITICAL_IRON_LOTUS]`

**Relationships:** `[CHAR_MEI] -> loves -> [CHAR_LIN]`

**Validation Regex:** `^\[([A-Z]+)_([A-Z0-9_]+)\]$`

