-- ═══════════════════════════════════════════════════════════════════════════
-- MORPHEUS SCRIPTS - UTILITY FUNCTIONS
-- Version: 1.0.0
-- Description: Helper functions for story generation and management
-- ═══════════════════════════════════════════════════════════════════════════

-- ═══════════════════════════════════════════════════════════════════════════
-- GET STORY WORD COUNT
-- Returns total word count across all scenes in a story
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION get_story_word_count(p_story_id UUID)
RETURNS INTEGER AS $$
DECLARE
    total_words INTEGER;
BEGIN
    SELECT COALESCE(SUM(s.word_count), 0)
    INTO total_words
    FROM morpheus_scenes s
    JOIN morpheus_acts a ON a.id = s.act_id
    WHERE a.story_id = p_story_id
    AND a.is_current = TRUE;

    RETURN total_words;
END;
$$ LANGUAGE plpgsql STABLE;

-- ═══════════════════════════════════════════════════════════════════════════
-- GET STORY PROGRESS
-- Returns completion percentage based on scene statuses
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION get_story_progress(p_story_id UUID)
RETURNS JSONB AS $$
DECLARE
    result JSONB;
BEGIN
    SELECT jsonb_build_object(
        'total_scenes', COUNT(*),
        'completed_scenes', COUNT(*) FILTER (WHERE s.status = 'complete'),
        'in_progress_scenes', COUNT(*) FILTER (WHERE s.status IN ('writing', 'review')),
        'pending_scenes', COUNT(*) FILTER (WHERE s.status = 'pending'),
        'flagged_scenes', COUNT(*) FILTER (WHERE s.status = 'flagged'),
        'completion_percentage', ROUND(
            (COUNT(*) FILTER (WHERE s.status = 'complete')::DECIMAL / NULLIF(COUNT(*), 0)) * 100,
            2
        )
    )
    INTO result
    FROM morpheus_scenes s
    JOIN morpheus_acts a ON a.id = s.act_id
    WHERE a.story_id = p_story_id
    AND a.is_current = TRUE;

    RETURN result;
END;
$$ LANGUAGE plpgsql STABLE;

-- ═══════════════════════════════════════════════════════════════════════════
-- GET ENTITY NARRATIVE LINE
-- Returns emotional journey of an entity through the story
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION get_entity_narrative_line(p_entity_profile_id UUID)
RETURNS TABLE (
    story_position DECIMAL,
    emotional_point_id TEXT,
    valence DECIMAL,
    arousal DECIMAL,
    display_color TEXT,
    event_headline TEXT
) AS $$
BEGIN
    RETURN QUERY
    SELECT
        eep.story_position,
        eep.emotional_point_id,
        eep.valence,
        eep.arousal,
        eep.display_color,
        ve.headline AS event_headline
    FROM morpheus_entity_emotional_points eep
    LEFT JOIN morpheus_verbose_events ve ON ve.id = eep.event_id
    WHERE eep.entity_profile_id = p_entity_profile_id
    ORDER BY eep.story_position;
END;
$$ LANGUAGE plpgsql STABLE;

-- ═══════════════════════════════════════════════════════════════════════════
-- GET RELATIONSHIP TRAJECTORY
-- Returns relationship evolution through the story
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION get_relationship_trajectory(p_relationship_id UUID)
RETURNS TABLE (
    story_position DECIMAL,
    valence DECIMAL,
    intensity DECIMAL,
    display_color TEXT,
    event_headline TEXT
) AS $$
BEGIN
    RETURN QUERY
    SELECT
        rp.story_position,
        rp.valence,
        rp.intensity,
        rp.display_color,
        ve.headline AS event_headline
    FROM morpheus_relationship_points rp
    LEFT JOIN morpheus_verbose_events ve ON ve.id = rp.event_id
    WHERE rp.relationship_id = p_relationship_id
    ORDER BY rp.story_position;
END;
$$ LANGUAGE plpgsql STABLE;

-- ═══════════════════════════════════════════════════════════════════════════
-- CALCULATE VALENCE AROUSAL COLOR
-- Converts valence/arousal to hex color
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION valence_arousal_to_color(
    p_valence DECIMAL,
    p_arousal DECIMAL,
    p_stakes DECIMAL DEFAULT 0.5
)
RETURNS TEXT AS $$
DECLARE
    hue INTEGER;
    saturation INTEGER;
    lightness INTEGER;
BEGIN
    -- Map valence to hue (negative = blue/purple, positive = yellow/green)
    hue := FLOOR(((p_valence + 1) / 2) * 120 + 180)::INTEGER % 360;

    -- Map arousal to saturation (higher arousal = more saturated)
    saturation := FLOOR(40 + (p_arousal * 50))::INTEGER;

    -- Map stakes to lightness (higher stakes = darker)
    lightness := FLOOR(70 - (p_stakes * 30))::INTEGER;

    RETURN FORMAT('hsl(%s, %s%%, %s%%)', hue, saturation, lightness);
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- ═══════════════════════════════════════════════════════════════════════════
-- GET PENDING TASKS COUNT
-- Returns count of pending tasks for a story
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION get_pending_tasks_count(p_story_id UUID)
RETURNS INTEGER AS $$
BEGIN
    RETURN (
        SELECT COUNT(*)::INTEGER
        FROM morpheus_agent_tasks
        WHERE story_id = p_story_id
        AND status = 'pending'
    );
END;
$$ LANGUAGE plpgsql STABLE;

-- ═══════════════════════════════════════════════════════════════════════════
-- GET STORY CONFLICTS
-- Returns all unresolved conflicts for a story
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION get_story_conflicts(p_story_id UUID)
RETURNS TABLE (
    scene_id UUID,
    scene_number INTEGER,
    act_number INTEGER,
    conflict_type TEXT,
    description TEXT,
    severity TEXT
) AS $$
BEGIN
    RETURN QUERY
    SELECT
        s.id AS scene_id,
        s.scene_number,
        a.act_number,
        (cf->>'type')::TEXT AS conflict_type,
        (cf->>'description')::TEXT AS description,
        (cf->>'severity')::TEXT AS severity
    FROM morpheus_scenes s
    JOIN morpheus_acts a ON a.id = s.act_id
    CROSS JOIN LATERAL unnest(s.conflict_flags) AS cf
    WHERE a.story_id = p_story_id
    AND a.is_current = TRUE
    AND s.status = 'flagged'
    AND (cf->>'resolved')::BOOLEAN IS NOT TRUE;
END;
$$ LANGUAGE plpgsql STABLE;

-- ═══════════════════════════════════════════════════════════════════════════
-- CLONE STORY
-- Creates a complete copy of a story with all related data
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION clone_story(
    p_story_id UUID,
    p_new_title TEXT DEFAULT NULL
)
RETURNS UUID AS $$
DECLARE
    v_new_story_id UUID;
    v_old_story RECORD;
    v_act_record RECORD;
    v_new_act_id UUID;
    v_act_mapping JSONB := '{}'::JSONB;
    v_scene_mapping JSONB := '{}'::JSONB;
    v_entity_mapping JSONB := '{}'::JSONB;
    v_relationship_mapping JSONB := '{}'::JSONB;
BEGIN
    -- Get original story
    SELECT * INTO v_old_story FROM morpheus_stories WHERE id = p_story_id;

    IF v_old_story IS NULL THEN
        RAISE EXCEPTION 'Story not found';
    END IF;

    -- Create new story
    INSERT INTO morpheus_stories (
        user_id, title, prompt, genre, length_tier, status, world_config, active_entities
    )
    VALUES (
        v_old_story.user_id,
        COALESCE(p_new_title, v_old_story.title || ' (Copy)'),
        v_old_story.prompt,
        v_old_story.genre,
        v_old_story.length_tier,
        'draft',
        v_old_story.world_config,
        v_old_story.active_entities
    )
    RETURNING id INTO v_new_story_id;

    -- Clone acts (only current versions)
    FOR v_act_record IN
        SELECT * FROM morpheus_acts WHERE story_id = p_story_id AND is_current = TRUE
    LOOP
        INSERT INTO morpheus_acts (story_id, act_number, content, status, user_guidance, operator_mode)
        VALUES (v_new_story_id, v_act_record.act_number, v_act_record.content, 'pending', v_act_record.user_guidance, v_act_record.operator_mode)
        RETURNING id INTO v_new_act_id;

        v_act_mapping := v_act_mapping || jsonb_build_object(v_act_record.id::TEXT, v_new_act_id::TEXT);
    END LOOP;

    -- Clone entity profiles
    INSERT INTO morpheus_entity_profiles (
        story_id, entity_id, entity_type, name, symbol, symbol_color, arc_type, arc_template
    )
    SELECT
        v_new_story_id, entity_id, entity_type, name, symbol, symbol_color, arc_type, arc_template
    FROM morpheus_entity_profiles
    WHERE story_id = p_story_id;

    -- Clone relationship lines
    INSERT INTO morpheus_relationship_lines (
        story_id, entity_a_id, entity_b_id, relationship_symbol, relationship_color, relationship_type
    )
    SELECT
        v_new_story_id, entity_a_id, entity_b_id, relationship_symbol, relationship_color, relationship_type
    FROM morpheus_relationship_lines
    WHERE story_id = p_story_id;

    RETURN v_new_story_id;
END;
$$ LANGUAGE plpgsql;

-- ═══════════════════════════════════════════════════════════════════════════
-- ARCHIVE STORY
-- Moves story to archived status and cleans up tasks
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION archive_story(p_story_id UUID)
RETURNS VOID AS $$
BEGIN
    -- Update story status
    UPDATE morpheus_stories
    SET status = 'archived', updated_at = NOW()
    WHERE id = p_story_id;

    -- Dismiss all pending tasks
    UPDATE morpheus_agent_tasks
    SET status = 'dismissed', updated_at = NOW()
    WHERE story_id = p_story_id
    AND status = 'pending';
END;
$$ LANGUAGE plpgsql;

-- ═══════════════════════════════════════════════════════════════════════════
-- GET CHRONOGRAPH DATA
-- Returns all data needed for the chronograph visualization
-- ═══════════════════════════════════════════════════════════════════════════

CREATE OR REPLACE FUNCTION get_chronograph_data(p_story_id UUID)
RETURNS JSONB AS $$
DECLARE
    result JSONB;
BEGIN
    SELECT jsonb_build_object(
        'story', (
            SELECT row_to_json(s.*)
            FROM morpheus_stories s
            WHERE s.id = p_story_id
        ),
        'entity_lanes', (
            SELECT jsonb_agg(jsonb_build_object(
                'entity', row_to_json(ep.*),
                'points', (
                    SELECT jsonb_agg(row_to_json(eep.*) ORDER BY eep.story_position)
                    FROM morpheus_entity_emotional_points eep
                    WHERE eep.entity_profile_id = ep.id
                )
            ))
            FROM morpheus_entity_profiles ep
            WHERE ep.story_id = p_story_id
        ),
        'relationship_lanes', (
            SELECT jsonb_agg(jsonb_build_object(
                'relationship', row_to_json(rl.*),
                'points', (
                    SELECT jsonb_agg(row_to_json(rp.*) ORDER BY rp.story_position)
                    FROM morpheus_relationship_points rp
                    WHERE rp.relationship_id = rl.id
                )
            ))
            FROM morpheus_relationship_lines rl
            WHERE rl.story_id = p_story_id
        ),
        'outline_cards', (
            SELECT jsonb_agg(row_to_json(oc.*) ORDER BY oc.story_position)
            FROM morpheus_outline_cards oc
            WHERE oc.story_id = p_story_id
        )
    )
    INTO result;

    RETURN result;
END;
$$ LANGUAGE plpgsql STABLE;
