# Morpheus Script v2 — Complete Execution Guide

## Document Index

```
MORPHEUS SCRIPT V2 — COMPLETE SYSTEM SPECIFICATION
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

PART I:   PROJECT IDENTITY & ARCHITECTURE
PART II:  CANONICAL TAG SYSTEM (Notation Bible Integration)
PART III: DATABASE SCHEMA (Complete)
PART IV:  LENGTH TIERS & ADAPTIVE OUTPUT
PART V:   CONTEXT ENGINE & GLYPH NOTATION
PART VI:  AGENT EXECUTION LAYER
PART VII: NARRATIVE LINE SYSTEM
PART VIII: ENTITY NARRATIVE LINES & CHRONOGRAPH
PART IX:  CREATIVE MECHANICS
PART X:   API ENDPOINTS (Complete)
PART XI:  IMPLEMENTATION CHECKLIST
PART XII: FILE STRUCTURE

COMPANION DOCUMENTS:
├── MORPHEUS_AGENT_EXECUTION_LAYER.md      — Speed optimization specs
├── MORPHEUS_AGENT_ONBOARDING.md           — LLM system prompts
├── MORPHEUS_CREATIVE_MECHANICS.md         — Prompting craft specs
├── MORPHEUS_NARRATIVE_LINE_SYSTEM.md      — 500-point emotional library
└── MORPHEUS_ENTITY_NARRATIVE_CHRONOGRAPH.md — Visual editing system
```

---

# PART I: PROJECT IDENTITY & ARCHITECTURE

## 1.1 Project Identity

| Attribute | Value |
|-----------|-------|
| **Project Name** | Morpheus Script v2 |
| **Database Table** | `Morpheus_Script_Table` |
| **Supabase Instance** | User's own `.env` configured instance |
| **Core Purpose** | Context-aware narrative orchestration with World Bible integration |
| **Version** | 2.0.0 |

## 1.2 Vision Statement

Morpheus Script v2 evolves from a linear pipeline writer into a **context-aware narrative orchestration system**. The core innovations are:

1. **Morpheus Context Engine (MCE)** — Unicode-based context tracking system
2. **Entity Narrative Lines** — Per-entity emotional trajectories
3. **Chronograph** — Visual story manipulation interface
4. **Narrative Line Calculator** — Predictive emotional targeting
5. **Adaptive Output Control** — Length-tier weighted generation

**Key Differentiator:** Every entity tracks its own arc through the story, with calculated emotional states, relationship dynamics, and verbose event descriptions enabling visual editing through the Chronograph component.

## 1.3 System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                    MORPHEUS SCRIPT V2 ARCHITECTURE                  │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌─────────────┐     ┌─────────────┐     ┌─────────────┐          │
│  │   WORLD     │     │   CONTEXT   │     │  NARRATIVE  │          │
│  │   BIBLE     │────▶│   ENGINE    │────▶│    LINE     │          │
│  │  (Source)   │     │   (MCE)     │     │ CALCULATOR  │          │
│  └─────────────┘     └──────┬──────┘     └──────┬──────┘          │
│                             │                    │                  │
│                             ▼                    ▼                  │
│  ┌─────────────┐     ┌─────────────┐     ┌─────────────┐          │
│  │   ENTITY    │     │   AGENT     │     │  VERBOSE    │          │
│  │  PROFILES   │────▶│  EXECUTION  │────▶│   EVENT     │          │
│  │ (Canonical) │     │   LAYER     │     │ GENERATOR   │          │
│  └─────────────┘     └──────┬──────┘     └──────┬──────┘          │
│                             │                    │                  │
│                             ▼                    ▼                  │
│  ┌─────────────────────────────────────────────────────┐          │
│  │                    CHRONOGRAPH                       │          │
│  │              (Visual Story Editor)                   │          │
│  │  ┌─────────────────────────────────────────────┐    │          │
│  │  │ Entity Lanes │ Outline Cards │ Inference UI │    │          │
│  │  └─────────────────────────────────────────────┘    │          │
│  └─────────────────────────────────────────────────────┘          │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

## 1.4 Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | FastAPI (Python 3.10+) |
| Frontend | Next.js 15 + React 19 + TypeScript 5 |
| Database | Supabase (PostgreSQL) — `Morpheus_Script_Table` |
| State Management | Zustand |
| UI Components | Radix UI primitives |
| Styling | Tailwind CSS 4 |
| AI Providers | Anthropic Claude, Google Gemini, xAI Grok |
| Visualization | D3.js (Chronograph), Recharts (analytics) |

## 1.5 Environment Configuration

```env
# Supabase
SUPABASE_URL=https://your-instance.supabase.co
SUPABASE_ANON_KEY=your_anon_key_here
SUPABASE_SERVICE_KEY=your_service_key_here

# LLM APIs
ANTHROPIC_API_KEY=your_key_here
GOOGLE_API_KEY=your_key_here
XAI_API_KEY=your_key_here

# Model Configuration
GROK_WRITER_TEMPERATURE=0.76
OUTLINE_TEMPERATURE=0.5
HAIKU_TEMPERATURE=0.3

# Performance Targets
MAX_CONTEXT_COMPILE_MS=200
MAX_LLM_CALL_MS=3500
TARGET_TOTAL_RESPONSE_MS=4500

# Backend
DEBUG=True
HOST=0.0.0.0
PORT=8000
```

---

# PART II: CANONICAL TAG SYSTEM

## 2.1 Overview

The Canonical Tag System is the **authoritative entity reference format** used throughout Morpheus Script. All entities, from characters to locations to political factions, are referenced using standardized tags.

```
CANONICAL TAG ANATOMY
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    [CHAR_LORD_ZHANG]
     │    │    │
     │    │    └── NAME (uppercase, underscores)
     │    └─────── UNDERSCORE SEPARATOR
     └──────────── PREFIX (category identifier)

ENCLOSURE: Square brackets [ ]
CASING: ALL UPPERCASE
SEPARATOR: Single underscores between words
UNIQUENESS: Globally unique within project scope
```

## 2.2 Entity Category Prefixes

| Prefix | Category | Description | Tab Count |
|--------|----------|-------------|-----------|
| `CHAR_` | Characters | Named persons, figures, entities with agency | 6 |
| `LOC_` | Locations | Places, spaces, named areas | 6 |
| `PROP_` | Props | Objects, items, artifacts of significance | 5 |
| `POLITICAL_` | Political | Factions, nations, organizations, governments | 6 |
| `SPECIES_` | Species | Races, creatures, species, kinds | 5 |
| `BIOME_` | Biomes | Environments, ecosystems, terrain types | 5 |
| `CELESTIAL_` | Celestial | Moons, suns, planets, cosmic bodies | 4 |
| `TECH_` | Tech/Magic | Technologies, magic systems, powers | 5 |
| `STYLE_` | Styles | Aesthetic periods, design movements | 4 |
| `CULTURE_` | Cultures | Customs, religions, traditions, practices | 5 |

**Total: 10 Entity Categories**

## 2.3 Tag Format Rules

```
CANONICAL TAG RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✓ VALID TAGS:
  [CHAR_MEI]
  [CHAR_LORD_ZHANG]
  [LOC_JADE_PAVILION]
  [POLITICAL_IRON_LOTUS]
  [SPECIES_SPIRIT_FOX]

✗ INVALID TAGS:
  [char_mei]           ← Must be uppercase
  CHAR_MEI             ← Must be in brackets
  [CHAR-MEI]           ← No hyphens, use underscores
  [CHAR__MEI]          ← No double underscores
  [CHAR_MEI_]          ← Cannot end with underscore
  [INVALID_MEI]        ← Invalid prefix
  [CHAR_mei]           ← Name must be uppercase
```

## 2.4 Tag Examples by Category

```
CHARACTERS
├── [CHAR_MEI]
├── [CHAR_LORD_ZHANG]
├── [CHAR_THE_STRANGER]
├── [CHAR_ELDER_WU]
└── [CHAR_HOUSE_ZHANG_HEIR]

LOCATIONS
├── [LOC_JADE_PAVILION]
├── [LOC_THRONE_ROOM]
├── [LOC_NORTHERN_WASTES]
├── [LOC_HIDDEN_TEMPLE]
└── [LOC_PALACE_GARDENS_FOUNTAIN]

PROPS
├── [PROP_JADE_SEAL]
├── [PROP_ANCIENT_SCROLL]
├── [PROP_SPIRIT_BLADE]
└── [PROP_GOLDEN_MASK]

POLITICAL
├── [POLITICAL_IRON_LOTUS]
├── [POLITICAL_EASTERN_EMPIRE]
├── [POLITICAL_SHADOW_COUNCIL]
└── [POLITICAL_MERCHANT_GUILD]

SPECIES
├── [SPECIES_HUMAN]
├── [SPECIES_SPIRIT_FOX]
├── [SPECIES_DRAGON_KIN]
└── [SPECIES_FOREST_DWELLER]

BIOMES
├── [BIOME_BAMBOO_FOREST]
├── [BIOME_CRIMSON_DESERT]
├── [BIOME_MIST_MOUNTAINS]
└── [BIOME_DEEP_OCEAN]

CELESTIAL
├── [CELESTIAL_TWIN_MOONS]
├── [CELESTIAL_DYING_SUN]
├── [CELESTIAL_WANDERING_STAR]
└── [CELESTIAL_VOID_BETWEEN]

TECH/MAGIC
├── [TECH_QI_CULTIVATION]
├── [TECH_SPIRIT_BINDING]
├── [TECH_ALCHEMY]
└── [TECH_VOID_WALKING]

STYLES
├── [STYLE_SONG_DYNASTY]
├── [STYLE_ART_DECO]
├── [STYLE_BRUTALIST]
└── [STYLE_NEO_BAROQUE]

CULTURES
├── [CULTURE_ANCESTOR_WORSHIP]
├── [CULTURE_TEA_CEREMONY]
├── [CULTURE_BLOOD_OATH]
└── [CULTURE_MOON_FESTIVAL]
```

## 2.5 Hierarchy Rules

Tags can express parent-child relationships through naming:

```
HIERARCHY PATTERN
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

[PREFIX_PARENT_CHILD] implies parent [PREFIX_PARENT]

LOCATION HIERARCHY:
[LOC_PALACE]                    ← Root
├── [LOC_PALACE_THRONE_ROOM]    ← Child of PALACE
├── [LOC_PALACE_GARDENS]        ← Child of PALACE
│   └── [LOC_PALACE_GARDENS_FOUNTAIN]  ← Child of PALACE_GARDENS
└── [LOC_PALACE_DUNGEONS]       ← Child of PALACE

POLITICAL HIERARCHY:
[POLITICAL_EMPIRE]              ← Root
├── [POLITICAL_EMPIRE_NORTHERN] ← Province
├── [POLITICAL_EMPIRE_SOUTHERN] ← Province
└── [POLITICAL_EMPIRE_CENTRAL]  ← Province

CHARACTER HIERARCHY (Family/Group):
[CHAR_HOUSE_ZHANG]              ← Family/Group
├── [CHAR_HOUSE_ZHANG_ELDER]    ← Member
├── [CHAR_HOUSE_ZHANG_HEIR]     ← Member
└── [CHAR_HOUSE_ZHANG_YOUNGEST] ← Member
```

## 2.6 Tag Validation Implementation

```python
import re
from typing import Optional, Tuple
from enum import Enum

class EntityCategory(Enum):
    CHARACTER = "CHAR_"
    LOCATION = "LOC_"
    PROP = "PROP_"
    POLITICAL = "POLITICAL_"
    SPECIES = "SPECIES_"
    BIOME = "BIOME_"
    CELESTIAL = "CELESTIAL_"
    TECH = "TECH_"
    STYLE = "STYLE_"
    CULTURE = "CULTURE_"

VALID_PREFIXES = [e.value for e in EntityCategory]

# Strict pattern: [PREFIX_NAME] where NAME is uppercase alphanumeric + underscores
TAG_PATTERN = re.compile(r'^\[([A-Z]+)_([A-Z0-9_]+)\]$')

# Extraction pattern: finds tags in prose
TAG_EXTRACT_PATTERN = re.compile(r'\[([A-Z]+_[A-Z0-9_]+)\]')


def validate_tag(tag: str) -> Tuple[bool, Optional[str]]:
    """
    Validate a canonical tag.
    
    Returns: (is_valid, error_message)
    
    Examples:
        validate_tag("[CHAR_MEI]")       → (True, None)
        validate_tag("[char_mei]")       → (False, "Must be uppercase")
        validate_tag("CHAR_MEI")         → (False, "Must be in brackets")
        validate_tag("[INVALID_MEI]")    → (False, "Invalid prefix")
    """
    if not tag:
        return False, "Tag is empty"
    
    if not tag.startswith('[') or not tag.endswith(']'):
        return False, "Tag must be wrapped in square brackets"
    
    match = TAG_PATTERN.match(tag)
    if not match:
        return False, "Tag must match pattern [PREFIX_NAME] with uppercase letters"
    
    prefix = match.group(1) + '_'
    if prefix not in VALID_PREFIXES:
        return False, f"Invalid prefix '{prefix}'. Valid: {VALID_PREFIXES}"
    
    name = match.group(2)
    if name.startswith('_') or name.endswith('_'):
        return False, "Name cannot start or end with underscore"
    
    if '__' in name:
        return False, "Name cannot contain double underscores"
    
    return True, None


def parse_tag(tag: str) -> Optional[dict]:
    """
    Parse a valid tag into components.
    
    Returns: {
        'tag': '[CHAR_MEI]',
        'prefix': 'CHAR_',
        'category': 'CHARACTER',
        'name': 'MEI',
        'parent_tag': None,
        'display_name': 'Mei'
    }
    """
    is_valid, _ = validate_tag(tag)
    if not is_valid:
        return None
    
    inner = tag[1:-1]
    parts = inner.split('_', 1)
    prefix = parts[0] + '_'
    name = parts[1] if len(parts) > 1 else ''
    
    return {
        'tag': tag,
        'prefix': prefix,
        'category': EntityCategory(prefix).name,
        'name': name,
        'parent_tag': get_parent_tag(tag),
        'display_name': name.replace('_', ' ').title()
    }


def get_parent_tag(tag: str) -> Optional[str]:
    """
    Extract parent tag from hierarchical tag.
    
    Examples:
        [LOC_PALACE_THRONE_ROOM] → [LOC_PALACE]
        [LOC_PALACE] → None (no parent)
        [CHAR_HOUSE_ZHANG_HEIR] → [CHAR_HOUSE_ZHANG]
    """
    inner = tag[1:-1]  # Remove brackets
    parts = inner.split('_')
    prefix = parts[0] + '_'
    name_parts = parts[1:]
    
    if len(name_parts) <= 1:
        return None
    
    parent_name = '_'.join(name_parts[:-1])
    return f"[{prefix}{parent_name}]"


def generate_tag(name: str, category: EntityCategory) -> str:
    """
    Generate a canonical tag from a human-readable name.
    
    Examples:
        ("Lord Zhang Wei", CHARACTER) → [CHAR_LORD_ZHANG_WEI]
        ("The Jade Pavilion", LOCATION) → [LOC_JADE_PAVILION]
        ("Spirit-Fox", SPECIES) → [SPECIES_SPIRIT_FOX]
    """
    # Remove articles
    cleaned = re.sub(r'^(the|a|an)\s+', '', name, flags=re.IGNORECASE)
    
    # Replace non-alphanumeric with underscore
    cleaned = re.sub(r'[^a-zA-Z0-9]+', '_', cleaned)
    
    # Uppercase and strip edge underscores
    cleaned = cleaned.upper().strip('_')
    
    # Collapse multiple underscores
    cleaned = re.sub(r'_+', '_', cleaned)
    
    return f"[{category.value}{cleaned}]"


def extract_tags_from_text(text: str) -> list[str]:
    """
    Extract all canonical tags from prose text.
    
    Example:
        "Mei walked to [LOC_JADE_PAVILION] to meet [CHAR_LORD_ZHANG]."
        → ['LOC_JADE_PAVILION', 'CHAR_LORD_ZHANG']
    """
    matches = TAG_EXTRACT_PATTERN.findall(text)
    return [f"[{m}]" for m in matches]
```

## 2.7 Confidence Tiers

When extracting or inferring tags from source material:

| Tier | Value | Description | Action |
|------|-------|-------------|--------|
| `explicit` | 1.0 | Named directly in source text | Auto-create |
| `implied` | 0.7 | Inferred from context, not named | Suggest creation |
| `speculated` | 0.4 | AI-suggested, not in source | Flag for review |
| `manual` | 1.0 | User-created manually | Auto-accept |

```python
class ConfidenceTier(Enum):
    EXPLICIT = ("explicit", 1.0)      # "Mei walked to the Jade Pavilion"
    IMPLIED = ("implied", 0.7)        # Throne room mentioned but unnamed
    SPECULATED = ("speculated", 0.4)  # AI suggests entity might exist
    MANUAL = ("manual", 1.0)          # User created manually
    
    def __init__(self, tier_name: str, weight: float):
        self.tier_name = tier_name
        self.weight = weight
```

## 2.8 Tag Display in UI

```python
def get_tag_display_color(category: str) -> str:
    """Get UI color for tag category."""
    CATEGORY_COLORS = {
        "CHAR_": "#4A90D9",      # Blue - Characters
        "LOC_": "#7CB342",       # Green - Locations
        "PROP_": "#FFB300",      # Amber - Props
        "POLITICAL_": "#E53935", # Red - Political
        "SPECIES_": "#8E24AA",   # Purple - Species
        "BIOME_": "#00897B",     # Teal - Biomes
        "CELESTIAL_": "#3949AB", # Indigo - Celestial
        "TECH_": "#F4511E",      # Deep Orange - Tech
        "STYLE_": "#D81B60",     # Pink - Styles
        "CULTURE_": "#6D4C41",   # Brown - Cultures
    }
    return CATEGORY_COLORS.get(category, "#757575")


def render_tag_badge(tag: str) -> dict:
    """Generate render data for a tag badge."""
    parsed = parse_tag(tag)
    if not parsed:
        return {"error": "Invalid tag"}
    
    return {
        "tag": tag,
        "displayName": parsed["display_name"],
        "category": parsed["category"],
        "color": get_tag_display_color(parsed["prefix"]),
        "icon": get_category_icon(parsed["category"]),
        "hasParent": parsed["parent_tag"] is not None
    }
```

---

# PART III: DATABASE SCHEMA

## 3.1 Core Tables

```sql
-- ═══════════════════════════════════════════════════════════════════
-- USER STORIES
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_stories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    prompt TEXT,
    genre TEXT,
    length_tier TEXT CHECK (length_tier IN (
        'short_form', 'short_story', 'medium_production', 
        'full_production', 'feature_length'
    )),
    status TEXT DEFAULT 'draft' CHECK (status IN (
        'draft', 'outlining', 'writing', 'completed', 'archived'
    )),
    world_config JSONB,
    active_entities TEXT[],           -- Array of canonical tags
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- ═══════════════════════════════════════════════════════════════════
-- SAVED PITCHES
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_pitches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    prompt TEXT NOT NULL,
    genre TEXT,
    source_program TEXT,              -- 'world_bible', 'manual', 'ai_generated'
    source_color TEXT,                -- Hex color for UI
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ═══════════════════════════════════════════════════════════════════
-- ACT-LEVEL OUTLINES
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_acts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    story_id UUID REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    act_number INTEGER NOT NULL,
    version INTEGER DEFAULT 1,
    content JSONB NOT NULL,           -- {title, summary, scenes[], tensions[], context_vectors}
    status TEXT DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    user_guidance TEXT,               -- @idea annotations
    operator_mode TEXT CHECK (operator_mode IN ('add_context', 'restrict_context', 'neutral')),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    is_current BOOLEAN DEFAULT TRUE
);

-- ═══════════════════════════════════════════════════════════════════
-- SCENE CARDS
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_scenes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    act_id UUID REFERENCES morpheus_acts(id) ON DELETE CASCADE,
    scene_number INTEGER NOT NULL,
    location_tag TEXT,                -- [LOC_JADE_PAVILION]
    time_of_day TEXT,
    pov_character TEXT,               -- [CHAR_MEI]
    characters TEXT[],                -- Array of [CHAR_*] tags
    beats TEXT[],
    purpose TEXT,
    context_vectors JSONB,            -- Calculated CVA
    conflict_flags JSONB,             -- [{type, description, severity, resolved}]
    
    -- Emotional targeting
    target_emotional_point TEXT,      -- "E_1510"
    target_stakes FLOAT,
    
    -- Output
    prose TEXT,
    word_count INTEGER DEFAULT 0,
    status TEXT DEFAULT 'pending' CHECK (status IN (
        'pending', 'writing', 'complete', 'flagged'
    )),
    auto_accepted BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ═══════════════════════════════════════════════════════════════════
-- CONTEXT VERIFICATION
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_context_verification (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scene_id UUID REFERENCES morpheus_scenes(id) ON DELETE CASCADE,
    tags_embedded TEXT[],
    voice_adherence JSONB,            -- {character_tag: score}
    sensory_details TEXT[],
    tension_dramatized BOOLEAN,
    core_tension_expressed BOOLEAN,
    emotional_accuracy FLOAT,         -- Did generated prose hit target emotion?
    overall_score FLOAT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ═══════════════════════════════════════════════════════════════════
-- ROLLING CONTEXT
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_rolling_context (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    story_id UUID REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    scene_id UUID REFERENCES morpheus_scenes(id),
    context_item TEXT NOT NULL,
    weight FLOAT DEFAULT 0.85,
    staleness FLOAT DEFAULT 0.0,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ═══════════════════════════════════════════════════════════════════
-- COST TRACKING
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_cost_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    story_id UUID REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    operation TEXT NOT NULL,          -- 'outline_spin', 'scene_write', etc.
    model_used TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cost_usd FLOAT,
    latency_ms INTEGER,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ═══════════════════════════════════════════════════════════════════
-- AGENT TASK QUEUE
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_agent_tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    story_id UUID REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    task_type TEXT NOT NULL,          -- 'context_adaptation', 'conflict_resolution', etc.
    target_entity TEXT,               -- Canonical tag
    target_scene_id UUID,
    description TEXT,
    priority INTEGER DEFAULT 5,
    status TEXT DEFAULT 'pending' CHECK (status IN (
        'pending', 'in_progress', 'completed', 'dismissed'
    )),
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

## 3.2 Entity Narrative Tables

```sql
-- ═══════════════════════════════════════════════════════════════════
-- ENTITY NARRATIVE PROFILES
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_entity_profiles (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    story_id UUID REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    entity_id TEXT NOT NULL,          -- "[CHAR_MEI]"
    entity_type TEXT NOT NULL,        -- "character", "location", etc.
    name TEXT NOT NULL,
    
    -- Visual Identity
    symbol TEXT NOT NULL,             -- "◆"
    symbol_color TEXT NOT NULL,       -- "#4A90D9"
    
    -- Arc Configuration
    arc_type TEXT NOT NULL,           -- "transformation", "fall", etc.
    arc_template JSONB NOT NULL,      -- Serialized ArcTemplate
    
    -- Current State
    current_emotional_point TEXT,     -- "E_1510"
    current_stakes FLOAT DEFAULT 0.5,
    current_arc_position FLOAT DEFAULT 0.0,
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(story_id, entity_id)
);

-- ═══════════════════════════════════════════════════════════════════
-- ENTITY NARRATIVE POINTS
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_entity_narrative_points (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    entity_profile_id UUID REFERENCES morpheus_entity_profiles(id) ON DELETE CASCADE,
    scene_id UUID REFERENCES morpheus_scenes(id) ON DELETE CASCADE,
    
    -- Position
    story_position FLOAT NOT NULL,
    arc_position FLOAT NOT NULL,
    
    -- Emotional State
    emotional_point_id TEXT NOT NULL, -- "E_1510"
    valence FLOAT NOT NULL,
    arousal FLOAT NOT NULL,
    stakes FLOAT NOT NULL,
    
    -- Visual
    display_color TEXT NOT NULL,
    
    -- Verbose Event
    event_summary TEXT NOT NULL,
    event_type TEXT NOT NULL,
    arc_beat TEXT NOT NULL,
    
    -- Causality
    caused_by TEXT[] DEFAULT '{}',
    causes TEXT[] DEFAULT '{}',
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ═══════════════════════════════════════════════════════════════════
-- RELATIONSHIP LINES
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_relationship_lines (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    story_id UUID REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    entity_a_id TEXT NOT NULL,        -- "[CHAR_MEI]"
    entity_b_id TEXT NOT NULL,        -- "[CHAR_EMPEROR]"
    
    -- Visual Identity
    relationship_symbol TEXT NOT NULL, -- "◆⇄■"
    relationship_color TEXT NOT NULL,
    
    -- Relationship Configuration
    relationship_type TEXT NOT NULL,  -- "allies_to_lovers", "enemies_to_allies", etc.
    
    -- Current State
    current_valence FLOAT DEFAULT 0.0,
    current_intensity FLOAT DEFAULT 0.5,
    current_power_balance FLOAT DEFAULT 0.0,
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(story_id, entity_a_id, entity_b_id)
);

-- ═══════════════════════════════════════════════════════════════════
-- RELATIONSHIP POINTS
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_relationship_points (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    relationship_line_id UUID REFERENCES morpheus_relationship_lines(id) ON DELETE CASCADE,
    scene_id UUID REFERENCES morpheus_scenes(id) ON DELETE CASCADE,
    
    -- Position
    story_position FLOAT NOT NULL,
    
    -- Relationship Metrics
    valence FLOAT NOT NULL,
    intensity FLOAT NOT NULL,
    power_balance FLOAT NOT NULL,
    
    -- Derived Emotional Point
    emotional_point_id TEXT NOT NULL,
    display_color TEXT NOT NULL,
    
    -- Verbose Description
    relationship_state TEXT NOT NULL,
    key_moment TEXT NOT NULL,
    tension_type TEXT NOT NULL,
    tension_level FLOAT NOT NULL,
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ═══════════════════════════════════════════════════════════════════
-- VERBOSE EVENTS
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_verbose_events (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    story_id UUID REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    scene_id UUID REFERENCES morpheus_scenes(id) ON DELETE CASCADE,
    
    -- Entity
    primary_entity TEXT NOT NULL,     -- "[CHAR_MEI]"
    secondary_entities TEXT[] DEFAULT '{}',
    
    -- Event Content
    headline TEXT NOT NULL,           -- "Mei's walls begin to crumble"
    summary TEXT NOT NULL,
    beat_type TEXT NOT NULL,          -- "revelation", "decision", etc.
    
    -- Emotional Data
    emotional_point_id TEXT NOT NULL,
    color_vector_valence FLOAT NOT NULL,
    color_vector_arousal FLOAT NOT NULL,
    display_color TEXT NOT NULL,
    
    -- Arc Data
    arc_significance FLOAT NOT NULL,
    
    -- Relationships Affected
    relationship_impacts JSONB DEFAULT '[]',
    
    -- Editing
    is_locked BOOLEAN DEFAULT FALSE,
    user_notes TEXT DEFAULT '',
    
    -- Causality
    preconditions TEXT[] DEFAULT '{}',
    consequences TEXT[] DEFAULT '{}',
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- ═══════════════════════════════════════════════════════════════════
-- OUTLINE CARDS (CHRONOGRAPH)
-- ═══════════════════════════════════════════════════════════════════

CREATE TABLE morpheus_outline_cards (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    story_id UUID REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    scene_id UUID REFERENCES morpheus_scenes(id) ON DELETE CASCADE,
    
    -- Position
    act INTEGER NOT NULL,
    scene_number INTEGER NOT NULL,
    story_position FLOAT NOT NULL,
    
    -- Content
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    
    -- Visual
    primary_color TEXT NOT NULL,
    color_vector_valence FLOAT NOT NULL,
    color_vector_arousal FLOAT NOT NULL,
    color_gradient TEXT[] DEFAULT '{}',
    stakes_level FLOAT NOT NULL,
    stakes_color TEXT NOT NULL,
    
    -- Entities
    entity_symbols TEXT[] DEFAULT '{}',
    active_relationships TEXT[] DEFAULT '{}',
    
    -- Connections
    inbound_connections TEXT[] DEFAULT '{}',
    outbound_connections TEXT[] DEFAULT '{}',
    
    -- User Modifications
    user_modifications JSONB DEFAULT '{}',
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
```

## 3.3 Indexes

```sql
-- Performance indexes
CREATE INDEX idx_stories_user ON morpheus_stories(user_id);
CREATE INDEX idx_stories_status ON morpheus_stories(status);
CREATE INDEX idx_acts_story ON morpheus_acts(story_id);
CREATE INDEX idx_scenes_act ON morpheus_scenes(act_id);
CREATE INDEX idx_scenes_status ON morpheus_scenes(status);
CREATE INDEX idx_entity_profiles_story ON morpheus_entity_profiles(story_id);
CREATE INDEX idx_entity_narrative_points_profile ON morpheus_entity_narrative_points(entity_profile_id);
CREATE INDEX idx_entity_narrative_points_scene ON morpheus_entity_narrative_points(scene_id);
CREATE INDEX idx_relationship_lines_story ON morpheus_relationship_lines(story_id);
CREATE INDEX idx_relationship_points_line ON morpheus_relationship_points(relationship_line_id);
CREATE INDEX idx_verbose_events_story ON morpheus_verbose_events(story_id);
CREATE INDEX idx_verbose_events_scene ON morpheus_verbose_events(scene_id);
CREATE INDEX idx_outline_cards_story ON morpheus_outline_cards(story_id);
CREATE INDEX idx_cost_log_story ON morpheus_cost_log(story_id);
CREATE INDEX idx_agent_tasks_story ON morpheus_agent_tasks(story_id);
CREATE INDEX idx_agent_tasks_status ON morpheus_agent_tasks(status);

-- Tag search indexes (GIN for array columns)
CREATE INDEX idx_stories_entities ON morpheus_stories USING GIN(active_entities);
CREATE INDEX idx_scenes_characters ON morpheus_scenes USING GIN(characters);
```

## 3.4 Row Level Security

```sql
-- Enable RLS on all tables
ALTER TABLE morpheus_stories ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_pitches ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_acts ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_scenes ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_entity_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_entity_narrative_points ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_relationship_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_relationship_points ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_verbose_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_outline_cards ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_context_verification ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_rolling_context ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_cost_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_agent_tasks ENABLE ROW LEVEL SECURITY;

-- User access policies
CREATE POLICY "Users access own stories"
ON morpheus_stories FOR ALL
USING (auth.uid() = user_id);

CREATE POLICY "Users access own pitches"
ON morpheus_pitches FOR ALL
USING (auth.uid() = user_id);

-- Cascade policies for child tables
CREATE POLICY "Users access own acts"
ON morpheus_acts FOR ALL
USING (story_id IN (SELECT id FROM morpheus_stories WHERE user_id = auth.uid()));

CREATE POLICY "Users access own scenes"
ON morpheus_scenes FOR ALL
USING (act_id IN (
    SELECT a.id FROM morpheus_acts a
    JOIN morpheus_stories s ON a.story_id = s.id
    WHERE s.user_id = auth.uid()
));

-- Apply similar policies to all child tables...
```

---

# PART IV: LENGTH TIERS & ADAPTIVE OUTPUT

## 4.1 Tier Definitions

| Tier | Name | Duration | Word Count | Use Case |
|------|------|----------|------------|----------|
| `short_form` | Short Form | < 3 min | 500-1,500 | TikTok, social media, micro-content |
| `short_story` | Short Story | 3-10 min | 1,500-5,000 | Blog posts, flash fiction, vignettes |
| `medium_production` | Medium Production | 12-15 min | 5,000-8,000 | YouTube episodes, podcast scripts |
| `full_production` | Full Production | 30-45 min | 15,000-25,000 | TV pilot, long-form content |
| `feature_length` | Feature Length | 90-210 min | 60,000-120,000 | Full screenplay, novel |

## 4.2 Adaptive Weights

```python
LENGTH_TIER_WEIGHTS = {
    "short_form": {
        "acts": 1,
        "scenes_per_act": 2,
        "beats_per_scene": 2,
        "description_weight": 0.2,
        "dialogue_weight": 0.6,
        "action_weight": 0.2,
        "character_depth": 0.3,
        "world_building": 0.1,
        "subplot_allowed": False,
        "max_characters": 3,
        "target_words_per_scene": 400,
        "context_scope": 0.3,          # Minimal context needed
        "entity_arcs": False           # No individual arcs
    },
    "short_story": {
        "acts": 3,
        "scenes_per_act": 2,
        "beats_per_scene": 3,
        "description_weight": 0.3,
        "dialogue_weight": 0.5,
        "action_weight": 0.2,
        "character_depth": 0.5,
        "world_building": 0.3,
        "subplot_allowed": False,
        "max_characters": 5,
        "target_words_per_scene": 600,
        "context_scope": 0.5,
        "entity_arcs": True            # Simplified arcs
    },
    "medium_production": {
        "acts": 3,
        "scenes_per_act": 4,
        "beats_per_scene": 4,
        "description_weight": 0.35,
        "dialogue_weight": 0.45,
        "action_weight": 0.2,
        "character_depth": 0.7,
        "world_building": 0.5,
        "subplot_allowed": True,
        "max_subplots": 1,
        "max_characters": 8,
        "target_words_per_scene": 800,
        "context_scope": 0.7,
        "entity_arcs": True,
        "relationship_lines": True     # Track key relationships
    },
    "full_production": {
        "acts": 3,
        "scenes_per_act": 8,
        "beats_per_scene": 5,
        "description_weight": 0.4,
        "dialogue_weight": 0.4,
        "action_weight": 0.2,
        "character_depth": 0.85,
        "world_building": 0.7,
        "subplot_allowed": True,
        "max_subplots": 2,
        "max_characters": 12,
        "target_words_per_scene": 1000,
        "context_scope": 0.85,
        "entity_arcs": True,
        "relationship_lines": True,
        "chronograph_enabled": True    # Full visual editing
    },
    "feature_length": {
        "acts": 3,
        "scenes_per_act": 15,
        "beats_per_scene": 6,
        "description_weight": 0.45,
        "dialogue_weight": 0.35,
        "action_weight": 0.2,
        "character_depth": 1.0,
        "world_building": 0.9,
        "subplot_allowed": True,
        "max_subplots": 4,
        "max_characters": 20,
        "target_words_per_scene": 1200,
        "context_scope": 1.0,
        "entity_arcs": True,
        "relationship_lines": True,
        "chronograph_enabled": True,
        "full_emotional_library": True  # All 500 emotional points
    }
}
```

---

# PART V: CONTEXT ENGINE & GLYPH NOTATION

## 5.1 Glyph Systems Overview

```
MORPHEUS GLYPH NOTATION SYSTEMS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. TAB GLYPHS          ①②③④⑤⑥     Section markers
2. FIELD TYPE GLYPHS   ◉○◇□△▽     Field classification
3. DEPENDENCY GLYPHS   ⇒→⇄⊳⊲     Relationship operators
4. STATUS GLYPHS       ✓✗◐◑●     Completion states
5. SEMANTIC GLYPHS     Unicode concept compression
```

## 5.2 Tab Glyphs (Section Markers)

```python
TAB_GLYPHS = {
    1: '①',  # ESSENCE
    2: '②',  # HISTORY
    3: '③',  # EXTERNAL
    4: '④',  # VOICE
    5: '⑤',  # PSYCHE
    6: '⑥',  # EMOTIONAL
}

# Tab definitions by category
CATEGORY_TABS = {
    "CHAR_": ["essence", "history", "external", "voice", "psyche", "emotional"],
    "LOC_":  ["essence", "history", "external", "atmosphere", "function", "secrets"],
    "PROP_": ["essence", "history", "physical", "power", "ownership"],
    "POLITICAL_": ["essence", "history", "structure", "goals", "methods", "relationships"],
    "SPECIES_": ["essence", "biology", "culture", "abilities", "weaknesses"],
    "BIOME_": ["essence", "geography", "flora", "fauna", "hazards"],
    "CELESTIAL_": ["essence", "properties", "influence", "mythology"],
    "TECH_": ["essence", "mechanics", "requirements", "applications", "limitations"],
    "STYLE_": ["essence", "visual", "materials", "motifs"],
    "CULTURE_": ["essence", "beliefs", "practices", "taboos", "artifacts"],
}
```

## 5.3 Field Type Glyphs

```python
FIELD_GLYPHS = {
    'core': '◉',       # MUST USE - Central to entity identity
    'standard': '○',   # SHOULD USE - Important when relevant
    'derived': '◇',    # MAY USE - Inferred from other fields
    'reference': '□',  # Links to another entity
    'aggregate': '△',  # Collection field (pick relevant items)
    'inherited': '▽',  # Value comes from parent entity
}

PRIORITY_WEIGHTS = {
    '◉': 1.0,   # Core - Always include
    '○': 0.8,   # Standard - Include when relevant
    '◇': 0.6,   # Derived - Include if space allows
    '□': 0.7,   # Reference - Include entity name
    '△': 0.5,   # Aggregate - Pick 1-3 items
    '▽': 0.4,   # Inherited - Usually implicit
}
```

## 5.4 Dependency Glyphs

```python
DEPENDENCY_GLYPHS = {
    'causes': '⇒',        # Strong dependency (auto-cascade)
    'references': '→',    # Soft reference (suggest update)
    'tension': '⇄',       # Bidirectional tension
    'inherits': '⊳',      # Inherits from (parent → child)
    'inherited_by': '⊲',  # Inherited by (child ← parent)
}

# Cascade action thresholds
CASCADE_THRESHOLDS = {
    'auto_reinfer': 0.8,      # Weight ≥ 0.8: Auto-update
    'suggest_reinfer': 0.6,   # Weight ≥ 0.6: Suggest update
    'flag_review': 0.4,       # Weight ≥ 0.4: Flag for review
    'note_only': 0.2,         # Weight ≥ 0.2: Note change
}
```

## 5.5 Context Vector Array (CVA)

```python
@dataclass
class ContextVectorArray:
    """Compiled context for a scene or generation."""
    
    # Entity context (weighted by priority)
    entities: Dict[str, EntityContext]  # tag -> context
    
    # Relationship context
    relationships: List[RelationshipContext]
    
    # Scene-specific
    location_context: str
    time_context: str
    pov_character: str
    
    # Emotional targeting
    target_emotional_point: Optional[str]
    target_stakes: float
    
    # Rolling context from previous scenes
    rolling_context: List[str]
    
    # Token budget allocation
    total_tokens: int
    allocation: Dict[str, int]  # category -> tokens


@dataclass
class EntityContext:
    """Context for a single entity."""
    
    tag: str
    priority: float              # 0.0 to 1.0
    fields: Dict[str, str]       # field_name -> value
    field_priorities: Dict[str, float]  # field_name -> weight
    compressed: str              # Glyph-compressed representation
```

---

# PART VI: AGENT EXECUTION LAYER

## 6.1 Speed Targets

```
PERFORMANCE TARGETS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

TOTAL TARGET: 4.5 seconds for 3 outline options

BREAKDOWN:
├── Context extraction:     200ms (pre-cached)
├── Rubric calculation:      50ms
├── Prompt assembly:        100ms
├── LLM call (parallel):  3,500ms
└── Output sanitization:     50ms
                           ─────────
TOTAL:                    3,900ms (with buffer to 4,500ms)
```

## 6.2 Context Cache Strategy

```python
class ContextCache:
    """Pre-computed context for speed."""
    
    def __init__(self, story_id: str):
        self.story_id = story_id
        self.entity_summaries: Dict[str, str] = {}
        self.tension_matrix: Dict[str, Dict[str, float]] = {}
        self.voice_signatures: Dict[str, str] = {}
        self.relationship_states: Dict[str, RelationshipState] = {}
        self.built_at: datetime = None
    
    async def build(self, db: Database):
        """Build cache in background (<500ms target)."""
        start = time.time()
        
        # Parallel fetch
        entities, relationships, scenes = await asyncio.gather(
            db.get_story_entities(self.story_id),
            db.get_story_relationships(self.story_id),
            db.get_recent_scenes(self.story_id, limit=5)
        )
        
        # Pre-compute summaries (no glyphs - clean text)
        for entity in entities:
            self.entity_summaries[entity.tag] = self._summarize_entity(entity)
            self.voice_signatures[entity.tag] = self._extract_voice(entity)
        
        # Build tension matrix
        for rel in relationships:
            self._update_tension_matrix(rel)
        
        self.built_at = datetime.now()
        
        elapsed = (time.time() - start) * 1000
        logger.info(f"Cache built in {elapsed:.0f}ms")
```

## 6.3 Rubric System

```python
class ScopeRubric:
    """Calculates scope (detail level) for operations."""
    
    def calculate(
        self,
        length_tier: str,
        operation_type: str,
        story_position: float,
        is_climax: bool
    ) -> float:
        """
        Returns scope score 0.1 (telescopic) to 1.0 (molecular).
        """
        base = self.TIER_BASE[length_tier]
        modifier = self.OPERATION_MODIFIERS[operation_type]
        position_boost = 0.1 if story_position > 0.7 else 0
        climax_boost = 0.15 if is_climax else 0
        
        return min(1.0, base * modifier + position_boost + climax_boost)


class FocusRubric:
    """Determines WHAT to include at each scope level."""
    
    FOCUS_LEVELS = {
        1.0: "molecular",   # Full voice, appearance, emotional state
        0.7: "focused",     # Motivation, goal, scene purpose
        0.5: "standard",    # Arc progression, key events
        0.1: "telescopic",  # Core conflict only
    }
```

## 6.4 Output Sanitization

```python
class OutputSanitizer:
    """Strips all notation from user-facing output."""
    
    GLYPH_PATTERN = re.compile(r'[◉○◇□△▽●⇒→⇄⬡◈⚑①②③④⑤⑥✓✗◐◑]')
    TAG_PATTERN = re.compile(r'\[([A-Z]+_[A-Z0-9_]+)\]')
    WEIGHT_PATTERN = re.compile(r'\(\d+\.\d+\)')
    CVA_PATTERN = re.compile(r'CVA\{[^}]+\}')
    
    def sanitize(self, text: str, entity_names: Dict[str, str]) -> str:
        """
        Transform:
            "[CHAR_MEI] walked to [LOC_JADE_PAVILION]"
        Into:
            "Mei walked to the Jade Pavilion"
        """
        # Remove glyphs
        text = self.GLYPH_PATTERN.sub('', text)
        
        # Replace tags with names
        for tag, name in entity_names.items():
            text = text.replace(tag, name)
        
        # Remove weights and CVA notation
        text = self.WEIGHT_PATTERN.sub('', text)
        text = self.CVA_PATTERN.sub('', text)
        
        # Clean up whitespace
        text = re.sub(r'\s+', ' ', text).strip()
        
        return text
```

---

# PART VII: NARRATIVE LINE SYSTEM

## 7.1 Valence-Arousal Model

```
NARRATIVE LINE DIMENSIONAL MODEL
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

                    HIGH AROUSAL (1.0)
                         ↑
                    [alarmed]
                    [excited]
         NEGATIVE ←───────────→ POSITIVE
         (-1.0)      [calm]      (+1.0)
                    [relaxed]
                         ↓
                    LOW AROUSAL (0.0)

Z-AXIS (Color Depth): STAKES
├── 0.0 = Dark/Desaturated (low consequence)
├── 0.5 = Medium saturation (building)
└── 1.0 = Bright/Vivid (maximum consequence)
```

## 7.2 500-Point Emotional Library

```
GRID STRUCTURE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

VALENCE: 25 columns (-1.0 to +1.0)
AROUSAL: 20 rows (0.0 to 1.0)
TOTAL: 500 unique emotional coordinates

POINT ID FORMAT: E_{V}{A}
Example: E_1510 = Valence idx 15, Arousal idx 10

QUADRANTS:
├── Q1 (Positive + High): Excited, Elated, Triumphant
├── Q2 (Negative + High): Angry, Afraid, Alarmed
├── Q3 (Negative + Low): Sad, Depressed, Tired
└── Q4 (Positive + Low): Calm, Content, Peaceful
```

## 7.3 Color Mapping

```python
def calculate_narrative_color(
    valence: float,
    arousal: float,
    stakes: float
) -> str:
    """Calculate display color for narrative point."""
    
    # Hue from valence
    hue = valence_to_hue(valence)
    
    # Saturation from arousal
    saturation = int(20 + arousal * 80)
    
    # Lightness from stakes
    lightness = int(30 + stakes * 40)
    
    return f"hsl({hue}, {saturation}%, {lightness}%)"


def valence_to_hue(valence: float) -> int:
    """Map valence to hue."""
    if valence <= -0.5:
        return 240 + int((valence + 1.0) / 0.5 * 40)  # Blue to Purple
    elif valence <= 0.0:
        return 280 - int((valence + 0.5) / 0.5 * 100)  # Purple to Cyan
    elif valence <= 0.5:
        return 180 - int(valence / 0.5 * 120)  # Cyan to Yellow
    else:
        return 60 - int((valence - 0.5) / 0.5 * 60)  # Yellow to Red
```

## 7.4 Genre Templates

```python
GENRE_TEMPLATES = {
    "thriller": {
        "valence_curve": lambda t: -0.3 + 0.2 * sin(t * 6) + 0.5 * t,
        "arousal_curve": lambda t: 0.4 + 0.45 * t + 0.15 * sin(t * 8),
        "stakes_curve": lambda t: 0.2 + 0.75 * t,
        "climax_position": 0.85,
        "signature": "High arousal, negative-leaning until resolution"
    },
    "romance": {
        "valence_curve": lambda t: -0.1 + 0.7 * t - 0.25 * sin(t * 4),
        "arousal_curve": lambda t: 0.5 + 0.25 * sin(t * 3),
        "stakes_curve": lambda t: 0.3 + 0.35 * sin(t * pi),
        "climax_position": 0.75,
        "signature": "Positive trend with emotional reveal peaks"
    },
    "tragedy": {
        "valence_curve": lambda t: 0.4 - 0.9 * t,
        "arousal_curve": lambda t: 0.35 + 0.5 * t,
        "stakes_curve": lambda t: 0.3 + 0.65 * t,
        "climax_position": 0.9,
        "signature": "Downward spiral toward inevitable end"
    },
    # ... additional genres
}
```

---

# PART VIII: ENTITY NARRATIVE LINES & CHRONOGRAPH

## 8.1 Entity Narrative Profiles

Each entity receives:

```python
@dataclass
class EntityNarrativeProfile:
    """Extended entity profile with narrative tracking."""
    
    # Identity
    entity_id: str              # "[CHAR_MEI]"
    entity_type: str            # "character"
    name: str                   # "Mei"
    
    # Visual Identity
    symbol: str                 # "◆" (unique from pool)
    symbol_color: str           # "#4A90D9"
    
    # Arc Configuration
    arc_type: str               # "transformation"
    arc_template: ArcTemplate
    
    # Current State
    current_emotional_point: str  # "E_1510"
    current_stakes: float
    current_arc_position: float
    
    # Relationships
    relationships: Dict[str, RelationshipLine]
    
    # Full trajectory
    narrative_line: EntityNarrativeLine
```

## 8.2 Symbol Pool

```python
ENTITY_SYMBOL_POOLS = {
    "character": [
        "◆", "◇", "■", "□", "▲", "△", "▼", "▽", "●", "○",
        "◈", "◉", "◊", "◐", "◑", "◒", "◓", "◔", "◕", "◖",
        "★", "☆", "✦", "✧", "✩", "✪", "✫", "✬", "✭"
    ],
    "location": [
        "⬡", "⬢", "⬣", "⬤", "⬥", "⬦", "⬧", "⬨", "⬩", "⬪",
        "⌂", "⌘", "⌬", "⏣", "⏥"
    ],
    "political": [
        "⚑", "⚐", "⛳", "☭", "☮", "☯", "⚖", "⚔", "⚕", "⚗"
    ],
    "relationship": [
        "⟷", "⟺", "⇄", "⇆", "⇋", "⇌", "↔", "↭"
    ]
}
```

## 8.3 Arc Templates

```python
ARC_TEMPLATES = {
    "transformation": {
        "description": "Character starts flawed, transforms through struggle",
        "inciting_position": 0.1,
        "crisis_position": 0.6,
        "climax_position": 0.85,
        "resolution_position": 0.95
    },
    "fall": {
        "description": "Character starts high, falls through choices/fate",
        "inciting_position": 0.15,
        "crisis_position": 0.75,
        "climax_position": 0.9,
        "resolution_position": 0.98
    },
    "rise": {
        "description": "Character rises from low position to triumph",
        "inciting_position": 0.1,
        "crisis_position": 0.5,
        "climax_position": 0.8,
        "resolution_position": 0.95
    },
    "flat": {
        "description": "Character remains true, changes the world",
        "inciting_position": 0.1,
        "crisis_position": 0.6,
        "climax_position": 0.85,
        "resolution_position": 0.95
    },
    "test": {
        "description": "Character is tested, returns transformed",
        "inciting_position": 0.1,
        "crisis_position": 0.5,
        "climax_position": 0.75,
        "resolution_position": 0.9
    },
    "corruption": {
        "description": "Character starts good, becomes corrupted",
        "inciting_position": 0.2,
        "crisis_position": 0.7,
        "climax_position": 0.9,
        "resolution_position": 0.95
    },
    "redemption": {
        "description": "Character starts fallen, achieves redemption",
        "inciting_position": 0.15,
        "crisis_position": 0.55,
        "climax_position": 0.8,
        "resolution_position": 0.95
    }
}
```

## 8.4 Chronograph Component

```
CHRONOGRAPH — VISUAL STORY EDITOR
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

┌─ ENTITY LANES ─────────────────────────────────────┐
│  ◆ MEI      ●━━━●━━━━●━━●━━━━━━●━━━━●━━━━●━━●━━━━● │
│  ■ EMPEROR  ●━━━━━●━━━━━━●━━━●━━━━━━━●━━━━━━●━━━━● │
│  ▲ LIN      ●━━━━━━━●━━━━━━━●━━━━━●━━━━━━━━●━━━━━● │
│                                                     │
│  ⇄ MEI-EMP  ◇━━◇━━━◇━━━━◇━━◇━━━━━◇━━━━◇━━━━━◇     │
│  ⇄ MEI-LIN  ◈━━━━◈━━━━━━◈━━━━━◈━━━━━━━◈━━━━◈       │
└─────────────────────────────────────────────────────┘

┌─ OUTLINE CARDS ────────────────────────────────────┐
│  ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐  │
│  │ 1.1 │ │ 1.2 │ │ 1.3 │ │ 2.1 │ │ 2.2 │ │ 2.3 │  │
│  │ ◆■  │ │ ◆▲  │ │ ■   │ │◆■▲  │ │ ◆■  │ │ ◆▲  │  │
│  └─────┘ └─────┘ └─────┘ └─────┘ └─────┘ └─────┘  │
│  Act 1             │      Act 2           │ Act 3  │
└─────────────────────────────────────────────────────┘

VIEW MODES:
├── Timeline View:     Horizontal lanes + cards
├── Entity Focus:      Single character deep dive
├── Graph View:        Relationship network
└── Card Editor:       Modify events with inference preview
```

## 8.5 Verbose Event Generation

```python
BEAT_TYPE_TEMPLATES = {
    "revelation": {
        "headline": "{entity} discovers {object}",
        "summary": "{entity} learns {revelation}, shifting their understanding."
    },
    "decision": {
        "headline": "{entity} chooses {choice}",
        "summary": "{entity} faces a crossroads and makes a defining choice."
    },
    "confrontation": {
        "headline": "{entity} confronts {target}",
        "summary": "{entity} and {target} clash over {conflict}."
    },
    "transformation": {
        "headline": "{entity}'s turning point",
        "summary": "{entity} undergoes a fundamental shift."
    },
    "setback": {
        "headline": "{entity} faces defeat",
        "summary": "{entity}'s attempt fails, but seeds future success."
    },
    "victory": {
        "headline": "{entity} achieves {goal}",
        "summary": "Against odds, {entity} succeeds."
    },
    "connection": {
        "headline": "{entity} bonds with {target}",
        "summary": "Their relationship deepens through shared experience."
    },
    "betrayal": {
        "headline": "{entity} betrays {target}",
        "summary": "Loyalty breaks under pressure."
    }
}
```

## 8.6 Inference Engine

```python
class CardInferenceEngine:
    """Predicts ripple effects of outline modifications."""
    
    def infer_changes(
        self,
        modified_card: OutlineCard,
        modification: dict,
        all_cards: List[OutlineCard]
    ) -> InferenceResult:
        """
        Calculate downstream effects.
        
        Returns affected cards and suggested changes.
        """
        affected = []
        
        if "emotional_point" in modification:
            affected.extend(self._infer_emotional_ripple(
                modified_card, modification, all_cards
            ))
        
        if "entity_added" in modification:
            affected.extend(self._infer_entity_addition(
                modified_card, modification, all_cards
            ))
        
        if "stakes_changed" in modification:
            affected.extend(self._infer_stakes_ripple(
                modified_card, modification, all_cards
            ))
        
        return InferenceResult(
            source_card=modified_card.card_id,
            affected_cards=affected,
            requires_regeneration=len(affected) > 3
        )
```

---

# PART IX: CREATIVE MECHANICS

## 9.1 The Four Questions

Every generation starts by asking:

```
1. What does the character WANT? (visceral, immediate)
2. What's STOPPING them? (obstacle that matters most)
3. What's the WORST that could happen? (stakes)
4. What would be SURPRISING but INEVITABLE? (earned surprise)
```

## 9.2 Three Lenses for Variance

```python
CREATIVE_LENSES = {
    "A": {
        "name": "Expected Path",
        "temperature": 0.4,
        "focus": "structure",
        "description": "Competent, satisfying, meets expectations"
    },
    "B": {
        "name": "Character Lens",
        "temperature": 0.6,
        "focus": "character",
        "description": "Emotional truth over plot mechanics"
    },
    "C": {
        "name": "Unexpected Angle",
        "temperature": 0.8,
        "focus": "surprise",
        "description": "Subvert one expectation meaningfully"
    }
}
```

## 9.3 Creative Quality Scoring

```python
class CreativeQualityScorer:
    """Measures generation quality across dimensions."""
    
    DIMENSIONS = {
        "voice_variance": 0.15,      # Characters sound different?
        "sensory_density": 0.15,     # 2-5% optimal
        "verb_strength": 0.15,       # Strong verbs vs weak+adverb
        "rhythm_variance": 0.15,     # Sentence length variation
        "subtext_presence": 0.20,    # Unspoken meaning
        "specificity": 0.20          # Concrete details
    }
    
    def score(self, text: str) -> float:
        """Return 0.0-1.0 quality score."""
        scores = {}
        for dim, weight in self.DIMENSIONS.items():
            scores[dim] = self._score_dimension(text, dim)
        
        return sum(s * self.DIMENSIONS[d] for d, s in scores.items())
    
    # If overall score < 0.6 → Auto-regenerate with recovery prompt
```

---

# PART X: API ENDPOINTS

## 10.1 Stories

```
POST   /api/stories                     Create new story
GET    /api/stories                     List user's stories
GET    /api/stories/{id}                Get story details
PUT    /api/stories/{id}                Update story
DELETE /api/stories/{id}                Delete story

POST   /api/stories/{id}/generate-outline    Generate outline
POST   /api/stories/{id}/acts/{act}/approve  Approve act
POST   /api/stories/{id}/acts/{act}/spin     Respin act options
POST   /api/stories/{id}/scenes/{id}/write   Write scene
POST   /api/stories/{id}/scenes/{id}/accept  Accept scene
```

## 10.2 Conflicts & Tasks

```
GET    /api/stories/{id}/conflicts      Get all conflict flags
POST   /api/stories/{id}/conflicts/{id}/resolve  Auto-resolve
POST   /api/stories/{id}/conflicts/{id}/dismiss  Dismiss flag

GET    /api/stories/{id}/tasks          Get agent task queue
POST   /api/stories/{id}/tasks/{id}/run Run task
POST   /api/stories/{id}/tasks/run-all  Run all pending tasks
```

## 10.3 Entity Profiles & Narrative Lines

```
GET    /api/stories/{id}/entity-profiles
POST   /api/stories/{id}/entity-profiles
GET    /api/stories/{id}/entity-profiles/{entity_id}
PUT    /api/stories/{id}/entity-profiles/{entity_id}
DELETE /api/stories/{id}/entity-profiles/{entity_id}

GET    /api/stories/{id}/entity-profiles/{entity_id}/narrative-line
POST   /api/stories/{id}/entity-profiles/{entity_id}/narrative-points
GET    /api/stories/{id}/entity-profiles/{entity_id}/projected-arc
```

## 10.4 Relationship Lines

```
GET    /api/stories/{id}/relationship-lines
POST   /api/stories/{id}/relationship-lines
GET    /api/stories/{id}/relationship-lines/{rel_id}
PUT    /api/stories/{id}/relationship-lines/{rel_id}
GET    /api/stories/{id}/relationship-lines/{rel_id}/points
```

## 10.5 Verbose Events & Outline Cards

```
GET    /api/stories/{id}/verbose-events
GET    /api/stories/{id}/scenes/{scene_id}/verbose-events
POST   /api/stories/{id}/verbose-events/generate
PUT    /api/stories/{id}/verbose-events/{event_id}

GET    /api/stories/{id}/outline-cards
GET    /api/stories/{id}/outline-cards/{card_id}
PUT    /api/stories/{id}/outline-cards/{card_id}
POST   /api/stories/{id}/outline-cards/{card_id}/infer-changes
```

## 10.6 Chronograph

```
GET    /api/stories/{id}/chronograph/data      Full chronograph data
POST   /api/stories/{id}/chronograph/export    Export chronograph
GET    /api/stories/{id}/chronograph/entity/{entity_id}  Entity focus view
POST   /api/stories/{id}/chronograph/preview-modification
```

## 10.7 Emotional Library

```
GET    /api/emotional-library                  Get all 500 points
GET    /api/emotional-library/{point_id}       Get single point
GET    /api/emotional-library/search?q=        Search by term
POST   /api/emotional-library/recognize        Recognize emotion in text
GET    /api/emotional-library/suggest-transition?from={id}
```

---

# PART XI: IMPLEMENTATION CHECKLIST

## Phase 1: Core Infrastructure
- [ ] Set up Supabase tables (all schemas)
- [ ] Implement authentication flow
- [ ] Create base API routes
- [ ] Build dashboard UI
- [ ] Implement canonical tag validation

## Phase 2: Story Creation Flow
- [ ] Pitch management (save, load, delete)
- [ ] Story setup form with length tiers
- [ ] World Bible import (optional)
- [ ] Cast selection with tag assignment
- [ ] Symbol pool assignment

## Phase 3: Outline Pipeline
- [ ] 3-option generation per act
- [ ] Tab-based act navigation
- [ ] Synthesis panel with operator modes
- [ ] Version history with rollback
- [ ] Cost tracking per spin

## Phase 4: Scene Management
- [ ] Scene card components
- [ ] Conflict flag detection
- [ ] Operator mode inputs
- [ ] Tiered exit points (auto-accept)
- [ ] Scene writing with CVA

## Phase 5: Context Engine
- [ ] Glyph parser implementation
- [ ] Weight calculator
- [ ] CVA serialization
- [ ] Rolling context accumulator
- [ ] Tension axis detection
- [ ] Output sanitization

## Phase 6: Narrative Line System
- [ ] 500-point emotional library
- [ ] Color mapping implementation
- [ ] Genre template curves
- [ ] Prediction engine
- [ ] RAG integration for emotion recognition

## Phase 7: Entity Narrative Lines
- [ ] Entity profile with symbol assignment
- [ ] Arc template selection
- [ ] Narrative point calculation
- [ ] Verbose event generation
- [ ] Relationship line tracking

## Phase 8: Chronograph
- [ ] Timeline view component
- [ ] Entity focus view
- [ ] Outline card rendering
- [ ] Card editor modal
- [ ] Inference engine
- [ ] Modification preview

## Phase 9: Creative Mechanics
- [ ] Four Questions framework
- [ ] Three Lenses implementation
- [ ] Creative constraints library
- [ ] Quality scoring
- [ ] Dynamic temperature control

## Phase 10: Export & Polish
- [ ] Multiple export formats
- [ ] Cost summary dashboard
- [ ] Performance optimization
- [ ] Error handling
- [ ] Documentation

---

# PART XII: FILE STRUCTURE

```
morpheus-script-v2/
├── backend/
│   ├── api/
│   │   ├── stories.py
│   │   ├── pitches.py
│   │   ├── scenes.py
│   │   ├── conflicts.py
│   │   ├── tasks.py
│   │   ├── entity_profiles.py
│   │   ├── relationship_lines.py
│   │   ├── verbose_events.py
│   │   ├── outline_cards.py
│   │   ├── chronograph.py
│   │   └── emotional_library.py
│   │
│   ├── core/
│   │   ├── config.py
│   │   ├── supabase.py
│   │   ├── models.py
│   │   ├── notation.py           # Canonical tag system
│   │   ├── tags.py               # Tag validation/generation
│   │   └── glyphs.py             # Glyph encoding/decoding
│   │
│   ├── context/
│   │   ├── engine.py
│   │   ├── glyph_parser.py
│   │   ├── weight_calculator.py
│   │   ├── vector_array.py
│   │   ├── cache.py
│   │   └── conflict_detector.py
│   │
│   ├── narrative/
│   │   ├── emotional_library.py  # 500-point library
│   │   ├── narrative_line.py     # Core calculations
│   │   ├── entity_narrative.py   # Entity arcs
│   │   ├── relationship_line.py  # Relationship tracking
│   │   ├── arc_templates.py
│   │   ├── genre_templates.py
│   │   └── prediction.py
│   │
│   ├── pipelines/
│   │   ├── outline.py
│   │   ├── scene_writer.py
│   │   ├── synthesis.py
│   │   └── verbose_generator.py
│   │
│   ├── creative/
│   │   ├── four_questions.py
│   │   ├── lenses.py
│   │   ├── constraints.py
│   │   ├── quality_scorer.py
│   │   └── temperature_control.py
│   │
│   ├── agents/
│   │   ├── base_agent.py
│   │   ├── outline_agent.py
│   │   ├── scene_agent.py
│   │   ├── dialogue_agent.py
│   │   ├── continuity_agent.py
│   │   └── sanitizer.py
│   │
│   └── main.py
│
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   │   ├── page.tsx              # Landing
│   │   │   ├── dashboard/
│   │   │   ├── stories/
│   │   │   │   ├── new/
│   │   │   │   └── [id]/
│   │   │   │       ├── outline/
│   │   │   │       ├── scenes/
│   │   │   │       ├── overview/
│   │   │   │       └── chronograph/  # Visual editor
│   │   │   └── pitches/
│   │   │
│   │   ├── components/
│   │   │   ├── ui/
│   │   │   ├── story/
│   │   │   │   ├── ActTabs.tsx
│   │   │   │   ├── SceneCard.tsx
│   │   │   │   ├── ConflictFlag.tsx
│   │   │   │   ├── OperatorPanel.tsx
│   │   │   │   └── RelationGraph.tsx
│   │   │   ├── chronograph/
│   │   │   │   ├── Chronograph.tsx
│   │   │   │   ├── TimelineView.tsx
│   │   │   │   ├── EntityFocusView.tsx
│   │   │   │   ├── OutlineCard.tsx
│   │   │   │   ├── CardEditor.tsx
│   │   │   │   ├── EntityLane.tsx
│   │   │   │   ├── RelationshipLane.tsx
│   │   │   │   ├── InferencePreview.tsx
│   │   │   │   └── ColorLegend.tsx
│   │   │   ├── context/
│   │   │   │   └── CVAPreview.tsx
│   │   │   └── tags/
│   │   │       ├── TagBadge.tsx
│   │   │       └── TagInput.tsx
│   │   │
│   │   ├── lib/
│   │   │   ├── supabase.ts
│   │   │   ├── api.ts
│   │   │   ├── tags.ts               # Tag utilities
│   │   │   └── colors.ts             # Color calculations
│   │   │
│   │   └── store/
│   │       ├── storyStore.ts
│   │       ├── contextStore.ts
│   │       ├── chronographStore.ts
│   │       └── entityStore.ts
│   │
│   └── package.json
│
├── docs/
│   ├── MORPHEUS_SCRIPT_V2_EXECUTION_GUIDE.md     # This document
│   ├── MORPHEUS_AGENT_EXECUTION_LAYER.md
│   ├── MORPHEUS_AGENT_ONBOARDING.md
│   ├── MORPHEUS_CREATIVE_MECHANICS.md
│   ├── MORPHEUS_NARRATIVE_LINE_SYSTEM.md
│   └── MORPHEUS_ENTITY_NARRATIVE_CHRONOGRAPH.md
│
├── .env.example
├── requirements.txt
└── README.md
```

---

# SUMMARY

Morpheus Script v2 is a comprehensive narrative orchestration system featuring:

| System | Purpose |
|--------|---------|
| **Canonical Tags** | Standardized entity references `[PREFIX_NAME]` |
| **Context Engine** | Unicode-based context compression with glyph notation |
| **Narrative Lines** | 500-point emotional library with genre templates |
| **Entity Arcs** | Per-entity trajectory tracking with arc templates |
| **Relationship Lines** | Dynamic relationship state over time |
| **Chronograph** | Visual story manipulation interface |
| **Creative Mechanics** | Quality assurance and variance injection |
| **Agent Layer** | Sub-5-second optimized LLM orchestration |

The system maintains human control while leveraging AI for consistency, creativity, and scale through calculated emotional targeting and comprehensive context management.

---

```
Document Version: 2.0.0
Last Updated: 2025-01-01
Status: CANONICAL — Implementation reference
```
