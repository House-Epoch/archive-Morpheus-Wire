-- World Bible Builder Database Schema
-- Migration 001: Initial Schema

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================
-- PROJECTS TABLE
-- ============================================
CREATE TABLE gaia_bible_projects (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    input_type VARCHAR(50), -- synopsis, script, import, file
    original_input TEXT,
    richness_score DECIMAL(3,2) DEFAULT 0.00,
    world_config JSONB DEFAULT '{}',
    status VARCHAR(50) DEFAULT 'input', -- input, extracting, discovery, building, complete
    overall_completion DECIMAL(5,2) DEFAULT 0.00,
    entity_count INTEGER DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for user queries
CREATE INDEX idx_projects_user_id ON gaia_bible_projects(user_id);
CREATE INDEX idx_projects_status ON gaia_bible_projects(status);

-- ============================================
-- ENTITIES TABLE
-- ============================================
CREATE TABLE gaia_bible_entities (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID NOT NULL REFERENCES gaia_bible_projects(id) ON DELETE CASCADE,
    tag TEXT NOT NULL,  -- Canonical format: [PREFIX_NAME]
    category_prefix TEXT NOT NULL, -- CHAR_, LOC_, PROP_, POLITICAL_, SPECIES_, etc.
    name TEXT NOT NULL,
    parent_tag TEXT,
    foundation_complete BOOLEAN DEFAULT FALSE,
    foundation_data JSONB DEFAULT '{}',
    profile_data JSONB DEFAULT '{}',
    completion_percent DOUBLE PRECISION DEFAULT 0.00,
    status TEXT DEFAULT 'pending', -- pending, foundation, building, complete, needs_review
    tab_completion JSONB DEFAULT '{}',
    extraction_confidence TEXT, -- explicit, implied, manual
    extraction_source TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),

    CONSTRAINT unique_tag_per_project UNIQUE(project_id, tag)
);

-- Indexes for entity queries
CREATE INDEX idx_entities_project_id ON gaia_bible_entities(project_id);
CREATE INDEX idx_entities_category ON gaia_bible_entities(category_prefix);
CREATE INDEX idx_entities_status ON gaia_bible_entities(status);
CREATE INDEX idx_entities_tag ON gaia_bible_entities(tag);

-- ============================================
-- ENTITY FIELDS TABLE
-- ============================================
CREATE TABLE gaia_bible_entity_fields (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    entity_id UUID NOT NULL REFERENCES gaia_bible_entities(id) ON DELETE CASCADE,
    tab_number INTEGER NOT NULL,
    field_path VARCHAR(255) NOT NULL,
    field_value TEXT,
    field_value_json JSONB,
    source VARCHAR(50) DEFAULT 'empty', -- empty, extracted, ai_generated, user_edited, inherited
    confidence DECIMAL(3,2) DEFAULT 0.00,
    stale BOOLEAN DEFAULT FALSE,
    inherited_from VARCHAR(100),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    
    CONSTRAINT unique_field_per_entity UNIQUE(entity_id, tab_number, field_path)
);

-- Indexes for field queries
CREATE INDEX idx_fields_entity_id ON gaia_bible_entity_fields(entity_id);
CREATE INDEX idx_fields_tab ON gaia_bible_entity_fields(tab_number);
CREATE INDEX idx_fields_stale ON gaia_bible_entity_fields(stale) WHERE stale = TRUE;

-- ============================================
-- FOUNDATION PROPOSALS TABLE
-- ============================================
CREATE TABLE gaia_bible_foundation_proposals (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    entity_id UUID NOT NULL REFERENCES gaia_bible_entities(id) ON DELETE CASCADE,
    proposals JSONB NOT NULL, -- Array of {id, fields, reasoning}
    user_guidance TEXT,
    generation_context JSONB,
    selected_proposal_id VARCHAR(1), -- A, B, or C
    selection_type VARCHAR(20), -- select, merge, custom
    merged_from JSONB,
    custom_input TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for proposal queries
CREATE INDEX idx_proposals_entity_id ON gaia_bible_foundation_proposals(entity_id);

-- ============================================
-- EXTRACTION RESULTS TABLE
-- ============================================
CREATE TABLE gaia_bible_extraction_results (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID NOT NULL REFERENCES gaia_bible_projects(id) ON DELETE CASCADE,
    extraction_run_id UUID NOT NULL,
    suggested_tag TEXT NOT NULL,  -- Canonical format: [PREFIX_NAME]
    category_prefix TEXT NOT NULL,  -- e.g., CHAR_, LOC_, PROP_, POLITICAL_
    suggested_name TEXT NOT NULL,
    confidence_tier TEXT NOT NULL, -- explicit, implied
    confidence_score DOUBLE PRECISION,
    source_quote TEXT,
    status TEXT DEFAULT 'pending', -- pending, accepted, rejected, merged
    merged_into_tag TEXT,
    -- Verbose extraction fields
    description TEXT,  -- Full narrative description
    inferred_details JSONB DEFAULT '{}',  -- Structured inferred data
    relationships JSONB DEFAULT '[]',  -- Array of relationship strings
    narrative_role TEXT,  -- Story function
    visual_details TEXT,  -- Visual description
    emotional_tone TEXT,  -- Mood/atmosphere
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes for extraction queries
CREATE INDEX idx_extractions_project_id ON gaia_bible_extraction_results(project_id);
CREATE INDEX idx_extractions_run_id ON gaia_bible_extraction_results(extraction_run_id);
CREATE INDEX idx_extractions_status ON gaia_bible_extraction_results(status);

