-- ═══════════════════════════════════════════════════════════════════════════
-- MORPHEUS SCRIPTS - ROW LEVEL SECURITY POLICIES
-- Version: 1.0.0
-- Description: Security policies for multi-tenant access control
-- ═══════════════════════════════════════════════════════════════════════════

-- Enable RLS on all tables
ALTER TABLE morpheus_scripts_projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_stories ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_pitches ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_acts ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_scenes ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_entity_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_relationship_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_outline_cards ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_verbose_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_agent_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_emotional_library ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_relationship_points ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_entity_emotional_points ENABLE ROW LEVEL SECURITY;

-- ═══════════════════════════════════════════════════════════════════════════
-- PROJECTS POLICIES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY projects_select_own ON morpheus_scripts_projects
    FOR SELECT USING (auth.uid() = user_id);

CREATE POLICY projects_insert_own ON morpheus_scripts_projects
    FOR INSERT WITH CHECK (auth.uid() = user_id);

CREATE POLICY projects_update_own ON morpheus_scripts_projects
    FOR UPDATE USING (auth.uid() = user_id);

CREATE POLICY projects_delete_own ON morpheus_scripts_projects
    FOR DELETE USING (auth.uid() = user_id);

-- ═══════════════════════════════════════════════════════════════════════════
-- STORIES POLICIES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY stories_select_own ON morpheus_stories
    FOR SELECT USING (auth.uid() = user_id);

CREATE POLICY stories_insert_own ON morpheus_stories
    FOR INSERT WITH CHECK (auth.uid() = user_id);

CREATE POLICY stories_update_own ON morpheus_stories
    FOR UPDATE USING (auth.uid() = user_id);

CREATE POLICY stories_delete_own ON morpheus_stories
    FOR DELETE USING (auth.uid() = user_id);

-- ═══════════════════════════════════════════════════════════════════════════
-- PITCHES POLICIES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY pitches_select_own ON morpheus_pitches
    FOR SELECT USING (auth.uid() = user_id);

CREATE POLICY pitches_insert_own ON morpheus_pitches
    FOR INSERT WITH CHECK (auth.uid() = user_id);

CREATE POLICY pitches_delete_own ON morpheus_pitches
    FOR DELETE USING (auth.uid() = user_id);

-- ═══════════════════════════════════════════════════════════════════════════
-- ACTS POLICIES (Access via story ownership)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY acts_select_via_story ON morpheus_acts
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_acts.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY acts_insert_via_story ON morpheus_acts
    FOR INSERT WITH CHECK (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_acts.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY acts_update_via_story ON morpheus_acts
    FOR UPDATE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_acts.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY acts_delete_via_story ON morpheus_acts
    FOR DELETE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_acts.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

-- ═══════════════════════════════════════════════════════════════════════════
-- SCENES POLICIES (Access via act -> story ownership)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY scenes_select_via_story ON morpheus_scenes
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM morpheus_acts
            JOIN morpheus_stories ON morpheus_stories.id = morpheus_acts.story_id
            WHERE morpheus_acts.id = morpheus_scenes.act_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY scenes_insert_via_story ON morpheus_scenes
    FOR INSERT WITH CHECK (
        EXISTS (
            SELECT 1 FROM morpheus_acts
            JOIN morpheus_stories ON morpheus_stories.id = morpheus_acts.story_id
            WHERE morpheus_acts.id = morpheus_scenes.act_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY scenes_update_via_story ON morpheus_scenes
    FOR UPDATE USING (
        EXISTS (
            SELECT 1 FROM morpheus_acts
            JOIN morpheus_stories ON morpheus_stories.id = morpheus_acts.story_id
            WHERE morpheus_acts.id = morpheus_scenes.act_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY scenes_delete_via_story ON morpheus_scenes
    FOR DELETE USING (
        EXISTS (
            SELECT 1 FROM morpheus_acts
            JOIN morpheus_stories ON morpheus_stories.id = morpheus_acts.story_id
            WHERE morpheus_acts.id = morpheus_scenes.act_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

-- ═══════════════════════════════════════════════════════════════════════════
-- ENTITY PROFILES POLICIES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY entity_profiles_select_via_story ON morpheus_entity_profiles
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_entity_profiles.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY entity_profiles_insert_via_story ON morpheus_entity_profiles
    FOR INSERT WITH CHECK (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_entity_profiles.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY entity_profiles_update_via_story ON morpheus_entity_profiles
    FOR UPDATE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_entity_profiles.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY entity_profiles_delete_via_story ON morpheus_entity_profiles
    FOR DELETE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_entity_profiles.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

-- ═══════════════════════════════════════════════════════════════════════════
-- RELATIONSHIP LINES POLICIES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY relationship_lines_select_via_story ON morpheus_relationship_lines
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_relationship_lines.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY relationship_lines_insert_via_story ON morpheus_relationship_lines
    FOR INSERT WITH CHECK (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_relationship_lines.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY relationship_lines_update_via_story ON morpheus_relationship_lines
    FOR UPDATE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_relationship_lines.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY relationship_lines_delete_via_story ON morpheus_relationship_lines
    FOR DELETE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_relationship_lines.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

-- ═══════════════════════════════════════════════════════════════════════════
-- OUTLINE CARDS POLICIES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY outline_cards_select_via_story ON morpheus_outline_cards
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_outline_cards.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY outline_cards_insert_via_story ON morpheus_outline_cards
    FOR INSERT WITH CHECK (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_outline_cards.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY outline_cards_update_via_story ON morpheus_outline_cards
    FOR UPDATE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_outline_cards.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY outline_cards_delete_via_story ON morpheus_outline_cards
    FOR DELETE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_outline_cards.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

-- ═══════════════════════════════════════════════════════════════════════════
-- VERBOSE EVENTS POLICIES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY verbose_events_select_via_story ON morpheus_verbose_events
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_verbose_events.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY verbose_events_insert_via_story ON morpheus_verbose_events
    FOR INSERT WITH CHECK (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_verbose_events.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY verbose_events_update_via_story ON morpheus_verbose_events
    FOR UPDATE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_verbose_events.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY verbose_events_delete_via_story ON morpheus_verbose_events
    FOR DELETE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_verbose_events.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

-- ═══════════════════════════════════════════════════════════════════════════
-- AGENT TASKS POLICIES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY agent_tasks_select_via_story ON morpheus_agent_tasks
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_agent_tasks.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY agent_tasks_insert_via_story ON morpheus_agent_tasks
    FOR INSERT WITH CHECK (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_agent_tasks.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY agent_tasks_update_via_story ON morpheus_agent_tasks
    FOR UPDATE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_agent_tasks.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

CREATE POLICY agent_tasks_delete_via_story ON morpheus_agent_tasks
    FOR DELETE USING (
        EXISTS (
            SELECT 1 FROM morpheus_stories
            WHERE morpheus_stories.id = morpheus_agent_tasks.story_id
            AND morpheus_stories.user_id = auth.uid()
        )
    );

-- ═══════════════════════════════════════════════════════════════════════════
-- EMOTIONAL LIBRARY POLICIES (Public read-only)
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY emotional_library_select_all ON morpheus_emotional_library
    FOR SELECT USING (TRUE);

-- ═══════════════════════════════════════════════════════════════════════════
-- RELATIONSHIP POINTS POLICIES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY relationship_points_select_via_story ON morpheus_relationship_points
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM morpheus_relationship_lines rl
            JOIN morpheus_stories s ON s.id = rl.story_id
            WHERE rl.id = morpheus_relationship_points.relationship_id
            AND s.user_id = auth.uid()
        )
    );

CREATE POLICY relationship_points_insert_via_story ON morpheus_relationship_points
    FOR INSERT WITH CHECK (
        EXISTS (
            SELECT 1 FROM morpheus_relationship_lines rl
            JOIN morpheus_stories s ON s.id = rl.story_id
            WHERE rl.id = morpheus_relationship_points.relationship_id
            AND s.user_id = auth.uid()
        )
    );

CREATE POLICY relationship_points_delete_via_story ON morpheus_relationship_points
    FOR DELETE USING (
        EXISTS (
            SELECT 1 FROM morpheus_relationship_lines rl
            JOIN morpheus_stories s ON s.id = rl.story_id
            WHERE rl.id = morpheus_relationship_points.relationship_id
            AND s.user_id = auth.uid()
        )
    );

-- ═══════════════════════════════════════════════════════════════════════════
-- ENTITY EMOTIONAL POINTS POLICIES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE POLICY entity_emotional_points_select_via_story ON morpheus_entity_emotional_points
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM morpheus_entity_profiles ep
            JOIN morpheus_stories s ON s.id = ep.story_id
            WHERE ep.id = morpheus_entity_emotional_points.entity_profile_id
            AND s.user_id = auth.uid()
        )
    );

CREATE POLICY entity_emotional_points_insert_via_story ON morpheus_entity_emotional_points
    FOR INSERT WITH CHECK (
        EXISTS (
            SELECT 1 FROM morpheus_entity_profiles ep
            JOIN morpheus_stories s ON s.id = ep.story_id
            WHERE ep.id = morpheus_entity_emotional_points.entity_profile_id
            AND s.user_id = auth.uid()
        )
    );

CREATE POLICY entity_emotional_points_delete_via_story ON morpheus_entity_emotional_points
    FOR DELETE USING (
        EXISTS (
            SELECT 1 FROM morpheus_entity_profiles ep
            JOIN morpheus_stories s ON s.id = ep.story_id
            WHERE ep.id = morpheus_entity_emotional_points.entity_profile_id
            AND s.user_id = auth.uid()
        )
    );
