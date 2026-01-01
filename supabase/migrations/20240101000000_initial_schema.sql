-- ═══════════════════════════════════════════════════════════════════════════
-- MORPHEUS SCRIPTS - INITIAL DATABASE SCHEMA
-- Version: 1.0.0
-- Description: Core tables for AI-powered story generation platform
-- ═══════════════════════════════════════════════════════════════════════════

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

-- ═══════════════════════════════════════════════════════════════════════════
-- PROJECTS TABLE (Standalone project management)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_scripts_projects (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'completed', 'archived')),
    world_config JSONB NOT NULL DEFAULT '{}',
    settings JSONB NOT NULL DEFAULT '{}',
    metadata JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE morpheus_scripts_projects IS 'Standalone projects for Morpheus Scripts';

-- ═══════════════════════════════════════════════════════════════════════════
-- STORIES TABLE
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_stories (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    project_id UUID REFERENCES morpheus_scripts_projects(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    prompt TEXT,
    genre TEXT,
    length_tier TEXT DEFAULT 'medium_production' CHECK (length_tier IN (
        'short_form', 'short_story', 'medium_production',
        'full_production', 'feature_length'
    )),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN (
        'draft', 'outlining', 'writing', 'completed', 'archived'
    )),
    world_config JSONB DEFAULT '{}',
    active_entities TEXT[] DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE morpheus_stories IS 'Main stories container';

-- ═══════════════════════════════════════════════════════════════════════════
-- PITCHES TABLE (Story ideas/prompts)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_pitches (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    prompt TEXT NOT NULL,
    genre TEXT,
    source_program TEXT,
    source_color TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE morpheus_pitches IS 'Story pitches and ideas';

-- ═══════════════════════════════════════════════════════════════════════════
-- ACTS TABLE (Story structure)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_acts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    story_id UUID NOT NULL REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    act_number INTEGER NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    content JSONB NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    user_guidance TEXT,
    operator_mode TEXT CHECK (operator_mode IN ('add_context', 'restrict_context', 'neutral')),
    is_current BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(story_id, act_number, version)
);

COMMENT ON TABLE morpheus_acts IS 'Story acts with versioning support';

-- ═══════════════════════════════════════════════════════════════════════════
-- SCENES TABLE
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_scenes (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    act_id UUID NOT NULL REFERENCES morpheus_acts(id) ON DELETE CASCADE,
    scene_number INTEGER NOT NULL,
    location_tag TEXT,
    time_tag TEXT,
    time_of_day TEXT,
    pov_character TEXT,
    characters TEXT[] DEFAULT '{}',
    entities_present TEXT[] DEFAULT '{}',
    beats TEXT[] DEFAULT '{}',
    purpose TEXT,
    context_vectors JSONB DEFAULT '{}',
    conflict_flags JSONB[] DEFAULT '{}',
    target_emotional_point TEXT,
    target_stakes DECIMAL(3,2) DEFAULT 0.5,
    prose TEXT,
    prose_text TEXT,
    word_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN (
        'pending', 'writing', 'review', 'complete', 'flagged'
    )),
    auto_accepted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE morpheus_scenes IS 'Individual scenes within acts';

-- ═══════════════════════════════════════════════════════════════════════════
-- ENTITY PROFILES TABLE
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_entity_profiles (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    story_id UUID NOT NULL REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    entity_id TEXT NOT NULL,
    entity_type TEXT NOT NULL CHECK (entity_type IN (
        'character', 'location', 'object', 'concept', 'faction'
    )),
    name TEXT NOT NULL,
    symbol TEXT NOT NULL,
    symbol_color TEXT NOT NULL,
    arc_type TEXT NOT NULL,
    arc_template JSONB NOT NULL DEFAULT '{}',
    current_emotional_point TEXT,
    current_stakes DECIMAL(3,2) NOT NULL DEFAULT 0.5,
    current_arc_position DECIMAL(3,2) NOT NULL DEFAULT 0.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(story_id, entity_id)
);

COMMENT ON TABLE morpheus_entity_profiles IS 'Character and entity tracking with emotional arcs';

-- ═══════════════════════════════════════════════════════════════════════════
-- RELATIONSHIP LINES TABLE
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_relationship_lines (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    story_id UUID NOT NULL REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    entity_a_id TEXT NOT NULL,
    entity_b_id TEXT NOT NULL,
    relationship_symbol TEXT NOT NULL,
    relationship_color TEXT NOT NULL,
    relationship_type TEXT NOT NULL,
    current_valence DECIMAL(3,2) NOT NULL DEFAULT 0.0,
    current_intensity DECIMAL(3,2) NOT NULL DEFAULT 0.5,
    current_power_balance DECIMAL(3,2) NOT NULL DEFAULT 0.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(story_id, entity_a_id, entity_b_id)
);

COMMENT ON TABLE morpheus_relationship_lines IS 'Relationship dynamics between entities';

-- ═══════════════════════════════════════════════════════════════════════════
-- OUTLINE CARDS TABLE (Visual representation)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_outline_cards (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    story_id UUID NOT NULL REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    scene_id UUID NOT NULL REFERENCES morpheus_scenes(id) ON DELETE CASCADE,
    act INTEGER NOT NULL,
    scene_number INTEGER NOT NULL,
    story_position DECIMAL(5,3) NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    primary_color TEXT NOT NULL,
    color_vector_valence DECIMAL(3,2) NOT NULL,
    color_vector_arousal DECIMAL(3,2) NOT NULL,
    color_gradient TEXT[] DEFAULT '{}',
    stakes_level DECIMAL(3,2) NOT NULL DEFAULT 0.5,
    stakes_color TEXT NOT NULL,
    entity_symbols TEXT[] DEFAULT '{}',
    active_relationships TEXT[] DEFAULT '{}',
    inbound_connections TEXT[] DEFAULT '{}',
    outbound_connections TEXT[] DEFAULT '{}',
    user_modifications JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE morpheus_outline_cards IS 'Visual outline cards for story structure';

-- ═══════════════════════════════════════════════════════════════════════════
-- VERBOSE EVENTS TABLE
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_verbose_events (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    story_id UUID NOT NULL REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    scene_id UUID NOT NULL REFERENCES morpheus_scenes(id) ON DELETE CASCADE,
    primary_entity TEXT NOT NULL,
    secondary_entities TEXT[] DEFAULT '{}',
    headline TEXT NOT NULL,
    summary TEXT NOT NULL,
    beat_type TEXT NOT NULL CHECK (beat_type IN (
        'opening', 'rising', 'falling', 'climax', 'resolution', 'transition'
    )),
    emotional_point_id TEXT NOT NULL,
    color_vector_valence DECIMAL(3,2) NOT NULL DEFAULT 0.0,
    color_vector_arousal DECIMAL(3,2) NOT NULL DEFAULT 0.5,
    display_color TEXT NOT NULL DEFAULT '#808080',
    arc_significance DECIMAL(3,2) NOT NULL DEFAULT 0.5,
    relationship_impacts JSONB[] DEFAULT '{}',
    preconditions TEXT[] DEFAULT '{}',
    consequences TEXT[] DEFAULT '{}',
    is_locked BOOLEAN NOT NULL DEFAULT FALSE,
    user_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE morpheus_verbose_events IS 'Detailed story events with emotional tracking';

-- ═══════════════════════════════════════════════════════════════════════════
-- AGENT TASKS TABLE
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_agent_tasks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    story_id UUID NOT NULL REFERENCES morpheus_stories(id) ON DELETE CASCADE,
    task_type TEXT NOT NULL CHECK (task_type IN (
        'write_scene', 'generate_outline', 'resolve_conflict',
        'generate_events', 'update_entity', 'spin_act'
    )),
    target_entity TEXT,
    target_scene_id UUID REFERENCES morpheus_scenes(id) ON DELETE CASCADE,
    description TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 5 CHECK (priority >= 1 AND priority <= 10),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN (
        'pending', 'in_progress', 'completed', 'failed', 'dismissed'
    )),
    result JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE morpheus_agent_tasks IS 'AI agent task queue';

-- ═══════════════════════════════════════════════════════════════════════════
-- EMOTIONAL LIBRARY TABLE (Reference data)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_emotional_library (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    point_id TEXT UNIQUE NOT NULL,
    emotion_name TEXT NOT NULL,
    valence DECIMAL(3,2) NOT NULL CHECK (valence >= -1 AND valence <= 1),
    arousal DECIMAL(3,2) NOT NULL CHECK (arousal >= 0 AND arousal <= 1),
    synonyms TEXT[] DEFAULT '{}',
    narrative_uses TEXT[] DEFAULT '{}',
    transitions TEXT[] DEFAULT '{}',
    display_color TEXT NOT NULL,
    quadrant TEXT NOT NULL CHECK (quadrant IN (
        'high_positive', 'high_negative', 'low_positive', 'low_negative'
    )),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE morpheus_emotional_library IS 'Reference library of emotional points';

-- ═══════════════════════════════════════════════════════════════════════════
-- RELATIONSHIP POINTS TABLE (Historical tracking)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_relationship_points (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    relationship_id UUID NOT NULL REFERENCES morpheus_relationship_lines(id) ON DELETE CASCADE,
    story_position DECIMAL(5,3) NOT NULL,
    valence DECIMAL(3,2) NOT NULL,
    intensity DECIMAL(3,2) NOT NULL,
    display_color TEXT NOT NULL,
    event_id UUID REFERENCES morpheus_verbose_events(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE morpheus_relationship_points IS 'Historical relationship state at story positions';

-- ═══════════════════════════════════════════════════════════════════════════
-- ENTITY EMOTIONAL POINTS TABLE (Historical tracking)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_entity_emotional_points (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    entity_profile_id UUID NOT NULL REFERENCES morpheus_entity_profiles(id) ON DELETE CASCADE,
    story_position DECIMAL(5,3) NOT NULL,
    emotional_point_id TEXT NOT NULL,
    valence DECIMAL(3,2) NOT NULL,
    arousal DECIMAL(3,2) NOT NULL,
    display_color TEXT NOT NULL,
    event_id UUID REFERENCES morpheus_verbose_events(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE morpheus_entity_emotional_points IS 'Historical entity emotional states';

-- ═══════════════════════════════════════════════════════════════════════════
-- UPDATED_AT TRIGGER FUNCTION
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Apply updated_at triggers
CREATE TRIGGER update_morpheus_scripts_projects_updated_at
    BEFORE UPDATE ON morpheus_scripts_projects
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_morpheus_stories_updated_at
    BEFORE UPDATE ON morpheus_stories
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_morpheus_entity_profiles_updated_at
    BEFORE UPDATE ON morpheus_entity_profiles
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_morpheus_relationship_lines_updated_at
    BEFORE UPDATE ON morpheus_relationship_lines
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_morpheus_outline_cards_updated_at
    BEFORE UPDATE ON morpheus_outline_cards
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_morpheus_verbose_events_updated_at
    BEFORE UPDATE ON morpheus_verbose_events
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_morpheus_agent_tasks_updated_at
    BEFORE UPDATE ON morpheus_agent_tasks
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
