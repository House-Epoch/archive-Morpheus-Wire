-- World Bible Builder Database Schema
-- Migration 003: Row Level Security Policies

-- ============================================
-- ENABLE RLS ON ALL TABLES
-- ============================================
ALTER TABLE gaia_bible_projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaia_bible_entities ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaia_bible_entity_fields ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaia_bible_foundation_proposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaia_bible_extraction_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaia_bible_cascade_notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaia_bible_field_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaia_bible_rolling_context ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaia_bible_entity_relationships ENABLE ROW LEVEL SECURITY;

-- ============================================
-- PROJECTS POLICIES
-- ============================================
-- Users can only see their own projects
CREATE POLICY "Users can view own projects"
    ON gaia_bible_projects FOR SELECT
    USING (auth.uid() = user_id);

-- Users can create projects for themselves
CREATE POLICY "Users can create own projects"
    ON gaia_bible_projects FOR INSERT
    WITH CHECK (auth.uid() = user_id);

-- Users can update their own projects
CREATE POLICY "Users can update own projects"
    ON gaia_bible_projects FOR UPDATE
    USING (auth.uid() = user_id);

-- Users can delete their own projects
CREATE POLICY "Users can delete own projects"
    ON gaia_bible_projects FOR DELETE
    USING (auth.uid() = user_id);

-- ============================================
-- ENTITIES POLICIES
-- ============================================
-- Users can view entities in their projects
CREATE POLICY "Users can view entities in own projects"
    ON gaia_bible_entities FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM gaia_bible_projects
            WHERE gaia_bible_projects.id = gaia_bible_entities.project_id
            AND gaia_bible_projects.user_id = auth.uid()
        )
    );

-- Users can create entities in their projects
CREATE POLICY "Users can create entities in own projects"
    ON gaia_bible_entities FOR INSERT
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM gaia_bible_projects
            WHERE gaia_bible_projects.id = project_id
            AND gaia_bible_projects.user_id = auth.uid()
        )
    );

-- Users can update entities in their projects
CREATE POLICY "Users can update entities in own projects"
    ON gaia_bible_entities FOR UPDATE
    USING (
        EXISTS (
            SELECT 1 FROM gaia_bible_projects
            WHERE gaia_bible_projects.id = gaia_bible_entities.project_id
            AND gaia_bible_projects.user_id = auth.uid()
        )
    );

-- Users can delete entities in their projects
CREATE POLICY "Users can delete entities in own projects"
    ON gaia_bible_entities FOR DELETE
    USING (
        EXISTS (
            SELECT 1 FROM gaia_bible_projects
            WHERE gaia_bible_projects.id = gaia_bible_entities.project_id
            AND gaia_bible_projects.user_id = auth.uid()
        )
    );

-- ============================================
-- ENTITY FIELDS POLICIES
-- ============================================
CREATE POLICY "Users can view fields in own entities"
    ON gaia_bible_entity_fields FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM gaia_bible_entities e
            JOIN gaia_bible_projects p ON p.id = e.project_id
            WHERE e.id = gaia_bible_entity_fields.entity_id
            AND p.user_id = auth.uid()
        )
    );

CREATE POLICY "Users can manage fields in own entities"
    ON gaia_bible_entity_fields FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM gaia_bible_entities e
            JOIN gaia_bible_projects p ON p.id = e.project_id
            WHERE e.id = gaia_bible_entity_fields.entity_id
            AND p.user_id = auth.uid()
        )
    );

-- ============================================
-- PROPOSALS POLICIES
-- ============================================
CREATE POLICY "Users can manage proposals in own entities"
    ON gaia_bible_foundation_proposals FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM gaia_bible_entities e
            JOIN gaia_bible_projects p ON p.id = e.project_id
            WHERE e.id = gaia_bible_foundation_proposals.entity_id
            AND p.user_id = auth.uid()
        )
    );

-- ============================================
-- EXTRACTION RESULTS POLICIES
-- ============================================
CREATE POLICY "Users can manage extractions in own projects"
    ON gaia_bible_extraction_results FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM gaia_bible_projects
            WHERE gaia_bible_projects.id = gaia_bible_extraction_results.project_id
            AND gaia_bible_projects.user_id = auth.uid()
        )
    );

-- ============================================
-- CASCADE NOTIFICATIONS POLICIES
-- ============================================
CREATE POLICY "Users can manage cascades in own projects"
    ON gaia_bible_cascade_notifications FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM gaia_bible_projects
            WHERE gaia_bible_projects.id = gaia_bible_cascade_notifications.project_id
            AND gaia_bible_projects.user_id = auth.uid()
        )
    );

-- ============================================
-- FIELD VERSIONS POLICIES
-- ============================================
CREATE POLICY "Users can view versions in own entities"
    ON gaia_bible_field_versions FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM gaia_bible_entities e
            JOIN gaia_bible_projects p ON p.id = e.project_id
            WHERE e.id = gaia_bible_field_versions.entity_id
            AND p.user_id = auth.uid()
        )
    );

CREATE POLICY "Users can create versions in own entities"
    ON gaia_bible_field_versions FOR INSERT
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM gaia_bible_entities e
            JOIN gaia_bible_projects p ON p.id = e.project_id
            WHERE e.id = entity_id
            AND p.user_id = auth.uid()
        )
    );

