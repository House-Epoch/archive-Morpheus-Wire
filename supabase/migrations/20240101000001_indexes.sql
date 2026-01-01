-- ═══════════════════════════════════════════════════════════════════════════
-- MORPHEUS SCRIPTS - PERFORMANCE INDEXES
-- Version: 1.0.0
-- Description: Indexes for optimal query performance
-- ═══════════════════════════════════════════════════════════════════════════

-- ═══════════════════════════════════════════════════════════════════════════
-- PROJECTS INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_projects_user_id ON morpheus_scripts_projects(user_id);
CREATE INDEX IF NOT EXISTS idx_projects_status ON morpheus_scripts_projects(status);
CREATE INDEX IF NOT EXISTS idx_projects_created_at ON morpheus_scripts_projects(created_at DESC);

-- ═══════════════════════════════════════════════════════════════════════════
-- STORIES INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_stories_user_id ON morpheus_stories(user_id);
CREATE INDEX IF NOT EXISTS idx_stories_project_id ON morpheus_stories(project_id);
CREATE INDEX IF NOT EXISTS idx_stories_status ON morpheus_stories(status);
CREATE INDEX IF NOT EXISTS idx_stories_created_at ON morpheus_stories(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_stories_title_trgm ON morpheus_stories USING gin(title gin_trgm_ops);

-- ═══════════════════════════════════════════════════════════════════════════
-- PITCHES INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_pitches_user_id ON morpheus_pitches(user_id);
CREATE INDEX IF NOT EXISTS idx_pitches_created_at ON morpheus_pitches(created_at DESC);

-- ═══════════════════════════════════════════════════════════════════════════
-- ACTS INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_acts_story_id ON morpheus_acts(story_id);
CREATE INDEX IF NOT EXISTS idx_acts_story_act_current ON morpheus_acts(story_id, act_number) WHERE is_current = TRUE;
CREATE INDEX IF NOT EXISTS idx_acts_status ON morpheus_acts(status);

-- ═══════════════════════════════════════════════════════════════════════════
-- SCENES INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_scenes_act_id ON morpheus_scenes(act_id);
CREATE INDEX IF NOT EXISTS idx_scenes_status ON morpheus_scenes(status);
CREATE INDEX IF NOT EXISTS idx_scenes_act_scene_number ON morpheus_scenes(act_id, scene_number);
CREATE INDEX IF NOT EXISTS idx_scenes_word_count ON morpheus_scenes(word_count);

-- Full-text search on prose
CREATE INDEX IF NOT EXISTS idx_scenes_prose_search ON morpheus_scenes
    USING gin(to_tsvector('english', COALESCE(prose, '')));

-- ═══════════════════════════════════════════════════════════════════════════
-- ENTITY PROFILES INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_entity_profiles_story_id ON morpheus_entity_profiles(story_id);
CREATE INDEX IF NOT EXISTS idx_entity_profiles_entity_type ON morpheus_entity_profiles(entity_type);
CREATE INDEX IF NOT EXISTS idx_entity_profiles_story_entity ON morpheus_entity_profiles(story_id, entity_id);
CREATE INDEX IF NOT EXISTS idx_entity_profiles_name_trgm ON morpheus_entity_profiles USING gin(name gin_trgm_ops);

-- ═══════════════════════════════════════════════════════════════════════════
-- RELATIONSHIP LINES INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_relationship_lines_story_id ON morpheus_relationship_lines(story_id);
CREATE INDEX IF NOT EXISTS idx_relationship_lines_entities ON morpheus_relationship_lines(entity_a_id, entity_b_id);

-- ═══════════════════════════════════════════════════════════════════════════
-- OUTLINE CARDS INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_outline_cards_story_id ON morpheus_outline_cards(story_id);
CREATE INDEX IF NOT EXISTS idx_outline_cards_scene_id ON morpheus_outline_cards(scene_id);
CREATE INDEX IF NOT EXISTS idx_outline_cards_story_position ON morpheus_outline_cards(story_id, story_position);

-- ═══════════════════════════════════════════════════════════════════════════
-- VERBOSE EVENTS INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_verbose_events_story_id ON morpheus_verbose_events(story_id);
CREATE INDEX IF NOT EXISTS idx_verbose_events_scene_id ON morpheus_verbose_events(scene_id);
CREATE INDEX IF NOT EXISTS idx_verbose_events_primary_entity ON morpheus_verbose_events(primary_entity);
CREATE INDEX IF NOT EXISTS idx_verbose_events_beat_type ON morpheus_verbose_events(beat_type);
CREATE INDEX IF NOT EXISTS idx_verbose_events_locked ON morpheus_verbose_events(story_id) WHERE is_locked = TRUE;

-- ═══════════════════════════════════════════════════════════════════════════
-- AGENT TASKS INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_agent_tasks_story_id ON morpheus_agent_tasks(story_id);
CREATE INDEX IF NOT EXISTS idx_agent_tasks_status ON morpheus_agent_tasks(status);
CREATE INDEX IF NOT EXISTS idx_agent_tasks_pending ON morpheus_agent_tasks(story_id, priority DESC)
    WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_agent_tasks_type ON morpheus_agent_tasks(task_type);

-- ═══════════════════════════════════════════════════════════════════════════
-- EMOTIONAL LIBRARY INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_emotional_library_quadrant ON morpheus_emotional_library(quadrant);
CREATE INDEX IF NOT EXISTS idx_emotional_library_valence_arousal ON morpheus_emotional_library(valence, arousal);
CREATE INDEX IF NOT EXISTS idx_emotional_library_name_trgm ON morpheus_emotional_library USING gin(emotion_name gin_trgm_ops);

-- ═══════════════════════════════════════════════════════════════════════════
-- RELATIONSHIP POINTS INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_relationship_points_relationship_id ON morpheus_relationship_points(relationship_id);
CREATE INDEX IF NOT EXISTS idx_relationship_points_position ON morpheus_relationship_points(relationship_id, story_position);

-- ═══════════════════════════════════════════════════════════════════════════
-- ENTITY EMOTIONAL POINTS INDEXES
-- ═══════════════════════════════════════════════════════════════════════════

CREATE INDEX IF NOT EXISTS idx_entity_emotional_points_entity ON morpheus_entity_emotional_points(entity_profile_id);
CREATE INDEX IF NOT EXISTS idx_entity_emotional_points_position ON morpheus_entity_emotional_points(entity_profile_id, story_position);
