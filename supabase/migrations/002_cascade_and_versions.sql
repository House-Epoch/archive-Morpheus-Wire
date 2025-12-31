-- World Bible Builder Database Schema
-- Migration 002: Cascade Notifications and Field Versions

-- ============================================
-- CASCADE NOTIFICATIONS TABLE
-- ============================================
CREATE TABLE gaia_bible_cascade_notifications (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID NOT NULL REFERENCES gaia_bible_projects(id) ON DELETE CASCADE,
    trigger_entity_id UUID NOT NULL REFERENCES gaia_bible_entities(id) ON DELETE CASCADE,
    trigger_field_path VARCHAR(255) NOT NULL,
    trigger_old_value TEXT,
    trigger_new_value TEXT,
    affected_entity_id UUID NOT NULL REFERENCES gaia_bible_entities(id) ON DELETE CASCADE,
    affected_field_path VARCHAR(255) NOT NULL,
    affected_current_value TEXT,
    suggested_action TEXT NOT NULL,
    weight DECIMAL(3,2) NOT NULL, -- 0.00 to 1.00
    status VARCHAR(20) DEFAULT 'pending', -- pending, applied, dismissed
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes for cascade queries
CREATE INDEX idx_cascades_project_id ON gaia_bible_cascade_notifications(project_id);
CREATE INDEX idx_cascades_status ON gaia_bible_cascade_notifications(status);
CREATE INDEX idx_cascades_affected_entity ON gaia_bible_cascade_notifications(affected_entity_id);
CREATE INDEX idx_cascades_weight ON gaia_bible_cascade_notifications(weight DESC);

-- ============================================
-- FIELD VERSIONS TABLE (History/Undo)
-- ============================================
CREATE TABLE gaia_bible_field_versions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    entity_id UUID NOT NULL REFERENCES gaia_bible_entities(id) ON DELETE CASCADE,
    field_id UUID REFERENCES gaia_bible_entity_fields(id) ON DELETE SET NULL,
    tab_number INTEGER NOT NULL,
    field_path VARCHAR(255) NOT NULL,
    old_value TEXT,
    new_value TEXT,
    change_type VARCHAR(50) NOT NULL, -- user_edit, ai_generated, cascade_applied, restored
    changed_by VARCHAR(100) DEFAULT 'user', -- user, ai, cascade, system
    version_number INTEGER NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes for version queries
CREATE INDEX idx_versions_entity_id ON gaia_bible_field_versions(entity_id);
CREATE INDEX idx_versions_field_id ON gaia_bible_field_versions(field_id);
CREATE INDEX idx_versions_version_number ON gaia_bible_field_versions(entity_id, version_number DESC);

-- ============================================
-- ROLLING CONTEXT TABLE (LLM Context Cache)
-- ============================================
CREATE TABLE gaia_bible_rolling_context (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID NOT NULL REFERENCES gaia_bible_projects(id) ON DELETE CASCADE,
    context_type VARCHAR(50) NOT NULL, -- world, entity, relationship
    context_key VARCHAR(255) NOT NULL, -- entity_id or 'global'
    context_data JSONB NOT NULL,
    token_count INTEGER,
    last_updated TIMESTAMPTZ DEFAULT NOW(),
    
    CONSTRAINT unique_context_key UNIQUE(project_id, context_type, context_key)
);

-- Index for context queries
CREATE INDEX idx_context_project_id ON gaia_bible_rolling_context(project_id);

-- ============================================
-- ENTITY RELATIONSHIPS TABLE
-- ============================================
CREATE TABLE gaia_bible_entity_relationships (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID NOT NULL REFERENCES gaia_bible_projects(id) ON DELETE CASCADE,
    source_entity_id UUID NOT NULL REFERENCES gaia_bible_entities(id) ON DELETE CASCADE,
    target_entity_id UUID NOT NULL REFERENCES gaia_bible_entities(id) ON DELETE CASCADE,
    relationship_type VARCHAR(100) NOT NULL, -- ally, enemy, parent, child, member, location, etc.
    relationship_strength DECIMAL(3,2) DEFAULT 1.00, -- 0.00 to 1.00
    bidirectional BOOLEAN DEFAULT FALSE,
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    CONSTRAINT unique_relationship UNIQUE(source_entity_id, target_entity_id, relationship_type)
);

-- Indexes for relationship queries
CREATE INDEX idx_relationships_source ON gaia_bible_entity_relationships(source_entity_id);
CREATE INDEX idx_relationships_target ON gaia_bible_entity_relationships(target_entity_id);
CREATE INDEX idx_relationships_type ON gaia_bible_entity_relationships(relationship_type);

